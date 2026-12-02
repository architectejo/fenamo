"""Pré-enregistrement des demandeurs de carte de membre (S-14, S-15, S-16) : un service testable, appelé par les vues
`pages.views_preinscription`.

Principes
- Le site ne garde RIEN : ni session, ni fichier, ni cache de données saisies. La photo et la pièce d'identité (facultatives,
  réduites par le navigateur) sont lues en mémoire, relayées à l'API en multipart puis oubliées. Aucun fichier temporaire
  (gestionnaire d'upload en mémoire : `pages.middleware`).
- Le récapitulatif / la convocation (S-15 a) est construit à partir de ce qui vient d'être envoyé : jamais redemandé à l'API.
- Ordre des contrôles d'un dépôt : verrou F-07 et mode exemple, champ piège, champs, jeton d'ouverture, captcha (obligatoire),
  limite par adresse IP (3 dépôts par jour, comptés AVANT l'appel à l'API pour que des envois parallèles ne la dépassent pas,
  et rendus si l'API refuse : un refus ne consomme pas ; un doublon (409) reste compté pour ne pas servir d'oracle), puis l'API.
- Suivi (S-16) : code + téléphone en POST seulement ; aucune donnée personnelle affichée ; même message pour « code inconnu »
  et « téléphone qui ne concorde pas ».
- Rien de ce qui est saisi (code de suivi, téléphone, nom…) n'est journalisé.
"""
from __future__ import annotations

import io
import logging
import random
import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import date, timedelta

from django.conf import settings
from django.core import signing
from django.urls import reverse
from django.utils import timezone
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _

from . import api_client, captcha, champs, limites, reglages, site_api
from .adhesion import type_reel
from .api_client import ApiErreur, ApiInactif, ApiIndisponible, ApiSuspendu

logger = logging.getLogger(__name__)

SEL_JETON = "fenamo.preinscription.ouverture"
VALIDITE_JETON = 23 * 3600  # l'API refuse un formulaire ouvert depuis plus de 24 h
CODE_ANCIEN = re.compile(r"^PRE-[A-HJ-NP-Z2-9]{5}-[A-HJ-NP-Z2-9]{5}$")
CODE_NOUVEAU = re.compile(r"^[A-Z][0-9]{6}$")  # première lettre du code officiel de la coordination + 6 chiffres (K482915)
CODE = re.compile(rf"^(?:{CODE_ANCIEN.pattern[1:-1]}|{CODE_NOUVEAU.pattern[1:-1]})$")  # les deux formats sont acceptés
CODE_SAISI = re.compile(r"^PRE-?([A-HJ-NP-Z2-9]{5})-?([A-HJ-NP-Z2-9]{5})$")
CODE_NOUVEAU_SAISI = re.compile(r"^([A-Z])([0-9]{3})([0-9]{3})$")
CODE_ANTENNE = re.compile(r"^[A-Za-z0-9_-]{1,20}$")
NOM_VALIDE = re.compile(r"^[^\d\x00-\x1f<>@#$%^&*=+_{}\[\]|\\/~`]+$")  # identique au contrôle de l'API (nom, postnom, prénom)
SLUG = re.compile(r"^[A-Za-z0-9_-]{1,100}$")

MAXIMA = {"nom": 40, "postnom": 40, "prenom": 40, "parking": 100, "mail": 100}
QUALITES = ("motard", "proprietaire", "les_deux")
GENRES = {"M": "homme", "F": "femme", "homme": "homme", "femme": "femme"}
IMAGES = ("photo", "piece_identite")
FORMATS_IMAGE = {"jpg": "image/jpeg", "png": "image/png"}
ETATS_SUIVI = ("programmee", "reprogrammee", "confirmee", "absente", "annulee", "expiree")
CLASSE_ETAT = {"programmee": "programme", "reprogrammee": "reprogramme", "confirmee": "confirme", "absente": "absent", "annulee": "annule", "expiree": "expire"}
AGE_MINIMUM = 18

# Champs de l'API que le formulaire sait afficher à côté d'un champ
CHAMPS_FORMULAIRE = ("nom", "postnom", "prenom", "genre", "date_naissance", "telephone", "mail", "qualite", "coordination",
                     "antenne", "association", "parking", "photo", "piece_identite", "consentement")


@dataclass
class Etat:
    """Ce que le gabarit du dépôt affiche. `cas` : formulaire | envoye | exemple | suspendu | indisponible | bloque."""

    cas: str = "formulaire"
    status: int = 200
    valeurs: dict = field(default_factory=dict)
    erreurs: dict = field(default_factory=dict)  # champ -> [messages]
    globales: list = field(default_factory=list)
    alerte: str = ""
    detail: str = ""
    niveau: str = "danger"  # danger | alerte | info
    icone: str = "triangle-alert"
    attente: int | None = None  # Retry-After, en secondes
    message_verrou: str = ""
    jeton: str = ""
    captcha: dict | None = None
    coordinations: list = field(default_factory=list)
    antennes: list = field(default_factory=list)
    antenne: dict | None = None  # antenne choisie
    associations: list = field(default_factory=list)
    conseil: dict | None = None  # antenne voisine proposée quand celle-ci est complète
    action_suivi: bool = False  # alerte « doublon » : lien vers le suivi
    recu: dict = field(default_factory=dict)
    nb_erreurs: int = 0


@dataclass
class EtatSuivi:
    """`cas` : formulaire | resultat | exemple | suspendu | indisponible."""

    cas: str = "formulaire"
    status: int = 200
    valeurs: dict = field(default_factory=dict)
    erreurs: dict = field(default_factory=dict)
    alerte: str = ""
    detail: str = ""
    niveau: str = "danger"
    icone: str = "search-x"
    attente: int | None = None
    message_verrou: str = ""
    suivi: dict = field(default_factory=dict)
    fait: str = ""  # report | annule : accusé au-dessus du résultat
    confirmer: str = ""  # annuler : demande de confirmation dans la page


# ---------- Jeton d'ouverture (ouvert_le) ----------

def jeton_ouverture() -> str:
    return signing.TimestampSigner(salt=SEL_JETON).sign(str(int(time.time())))


def lire_jeton(jeton) -> int | None:
    """Horodatage Unix signé à l'affichage, ou None (absent, falsifié, trop ancien)."""
    try:
        return int(signing.TimestampSigner(salt=SEL_JETON).unsign(jeton or "", max_age=VALIDITE_JETON))
    except (signing.BadSignature, ValueError, TypeError):
        return None


# ---------- Antennes ouvertes (lecture de l'API, cache de 5 minutes) ----------

def _texte(valeur, maxi: int) -> str:
    return " ".join(valeur.split())[:maxi] if isinstance(valeur, str) else ""


def _antenne(brut) -> dict | None:
    if not isinstance(brut, dict):
        return None
    code = brut.get("code")
    nom = _texte(brut.get("nom"), 120)
    if not isinstance(code, str) or not CODE_ANTENNE.match(code) or not nom:
        return None
    coordination = brut.get("coordination")
    coordination = (
        {"code": _texte(coordination.get("code"), 20), "nom": _texte(coordination.get("nom"), 120)}
        if isinstance(coordination, dict) and _texte(coordination.get("code"), 20) else None
    )
    return {
        "code": code,
        "nom": nom,
        "type": brut.get("type") if brut.get("type") in ("commune", "territoire") else "",
        "coordination": coordination,
        "adresse_bureau": _texte(brut.get("adresse_bureau"), 300),
        "horaires": _texte(brut.get("horaires"), 200),
        "prochaine_date": site_api.jour(brut.get("prochaine_date")),
    }


def _hors_service() -> Etat | None:
    """Mode exemple et verrou F-07 : aucun formulaire, aucun appel à l'API."""
    if site_api.config()["statique"]:
        return Etat(
            cas="exemple", niveau="info", icone="info", alerte=_("Pré-enregistrement pas encore ouvert"),
            detail=_("Le site montre des données d'exemple. Pour votre carte, présentez-vous au bureau de votre antenne avec vos pièces."),
        )
    if api_client.etat_service() == "suspendu":
        return _suspendu()
    return None


def _suspendu() -> Etat:
    return Etat(
        cas="suspendu", status=503, niveau="alerte", icone="lock", alerte=_("Pré-enregistrement suspendu"),
        detail=_("La FENAMO-RDC a suspendu ses services en ligne pour une maintenance. Les rendez-vous déjà donnés restent valables."),
        message_verrou=api_client.message_verrou(),
    )


def _indisponible(status: int = 503) -> Etat:
    return Etat(
        cas="indisponible", status=status, niveau="alerte", icone="wifi-off", alerte=_("Service momentanément indisponible"),
        detail=_("Le formulaire ne peut pas être envoyé pour l'instant. Réessayez dans quelques minutes : rien n'a été enregistré."),
    )


def lire_antennes() -> tuple[list | None, Etat | None]:
    """(antennes ouvertes, None) ou (None, état « indisponible » / « suspendu » / « exemple »).

    Mode dégradé (S-12) : une copie périmée de la liste n'ouvre pas le formulaire (« service momentanément indisponible »)."""
    hors = _hors_service()
    if hors:
        return None, hors
    try:
        reponse = api_client.get("preinscription/antennes/", ttl="preinscription")
    except ApiInactif:
        site_api.signaler_inactif()
        return None, _hors_service() or _indisponible()
    except ApiSuspendu:
        return None, _suspendu()
    except ApiIndisponible:
        return None, _indisponible()
    except ApiErreur as exc:
        logger.warning("Pré-enregistrement : refus inattendu de l'API pour la liste des antennes (%s)", exc.status)
        return None, _indisponible()
    if reponse.degrade or not isinstance(reponse.donnees, list):
        return None, _indisponible()
    if api_client.suivi()["degrade"] or api_client.suivi()["panne"]:
        # Une copie périmée a déjà servi pendant cette requête (ou l'API vient de tomber) : on n'ouvre pas le formulaire
        return None, _indisponible()
    antennes = [a for a in (_antenne(x) for x in reponse.donnees) if a]
    aujourdhui = timezone.localdate()
    for a in antennes:
        if a["prochaine_date"] and a["prochaine_date"] < aujourdhui:
            a["prochaine_date"] = None  # une date passée (copie fraîche d'hier) n'est jamais proposée
    return antennes, None


def construire_coordinations(antennes: list) -> list:
    """Toutes les coordinations (cache de 24 h) avec leurs antennes ouvertes ; une sans antenne ouverte est marquée `fermee`."""
    par_code: dict = {}
    for a in antennes:
        c = a["coordination"]
        if c:
            par_code.setdefault(c["code"], {"code": c["code"], "nom": c["nom"], "antennes": [], "fermee": False})["antennes"].append(a)
    toutes = site_api.coordinations()
    if not toutes:
        return list(par_code.values())
    resultat = []
    for c in toutes:
        ouverte = par_code.pop(c["code"], None)
        resultat.append(ouverte or {"code": c["code"], "nom": c["nom"], "antennes": [], "fermee": True})
    resultat.extend(par_code.values())
    return resultat


def antenne_de(antennes: list, code: str) -> dict | None:
    return next((a for a in antennes if a["code"] == code), None)


def antennes_de(antennes: list, coordination: str) -> list:
    """Antennes de la coordination choisie ; toutes les antennes ouvertes tant qu'aucune coordination n'est choisie."""
    if not coordination:
        return antennes
    return [a for a in antennes if a["coordination"] and a["coordination"]["code"] == coordination]


def associations_de(antenne: str) -> list:
    """Associations membres actives de l'antenne : [{slug, nom, sigle}] ; vide si l'API est absente (champ facultatif)."""
    if not antenne or not CODE_ANTENNE.match(antenne):
        return []
    resultat = []
    for page in range(1, 5):
        try:
            liste = site_api.associations(antenne=antenne, page=page, taille=50)
        except ApiErreur:
            break
        if not liste or not liste["resultats"]:
            break
        resultat += [{"slug": a["slug"], "nom": a["nom"], "sigle": a["sigle"]} for a in liste["resultats"] if SLUG.match(a["slug"])]
        if page >= liste["pages"]:
            break
    return resultat


# ---------- Formulaire (affichage) ----------

def _captcha(ip: str) -> tuple[dict | None, int | None]:
    try:
        nouvelle = captcha.nouveau(ip)
    except captcha.CaptchaBloque as exc:
        return None, exc.attente
    return {"jeton": nouvelle["jeton"], "image": nouvelle["image"]}, None  # jamais la réponse


def nouveau_captcha(ip: str) -> dict | None:
    """Fragment « Autre image » : une épreuve neuve, ou None si l'adresse est bloquée."""
    return _captcha(ip)[0]


def _bloque(attente: int) -> Etat:
    minutes = -(-attente // 60)
    return Etat(
        cas="bloque", status=429, niveau="alerte", icone="hourglass", attente=attente,
        alerte=_("Trop d'images demandées depuis votre connexion"),
        detail=_("Patientez %(minutes)s minutes avant de réessayer, ou présentez-vous au bureau de votre antenne.") % {"minutes": minutes},
    )


def _formulaire(valeurs: dict, antennes: list, ip: str, jeton: str = "", status: int = 200, **autres) -> Etat:
    """Le formulaire avec sa saisie, ses antennes et une épreuve de captcha neuve."""
    epreuve, attente = _captcha(ip)
    if attente is not None:
        return _bloque(attente)
    coordination = valeurs.get("coordination", "")
    liste = antennes_de(antennes, coordination)
    choisie = antenne_de(liste, valeurs.get("antenne", ""))
    valeurs = {**valeurs, "telephone": champs.telephone_affiche(valeurs.get("telephone", ""))}
    etat = Etat(
        valeurs=valeurs, status=status, captcha=epreuve, jeton=jeton if lire_jeton(jeton) is not None else jeton_ouverture(),
        coordinations=construire_coordinations(antennes), antennes=liste, antenne=choisie,
        associations=associations_de(choisie["code"]) if choisie else [], **autres,
    )
    etat.nb_erreurs = len(etat.erreurs)
    return etat


def afficher(ip: str) -> Etat:
    """GET : le formulaire vierge, ou une page sans formulaire (exemple, verrou, panne)."""
    antennes, hors = lire_antennes()
    if hors:
        return hors
    return _formulaire({}, antennes, ip)


# ---------- Lecture des champs ----------

def _lire_valeurs(post) -> dict:
    def t(nom: str, maxi: int) -> str:
        brut = post.get(nom, "")
        return champs.texte(brut)[: maxi + 1] if isinstance(brut, str) else ""

    valeurs = {nom: t(nom, maxi) for nom, maxi in MAXIMA.items()}
    valeurs["date_naissance"] = t("date_naissance", 12)
    valeurs["genre"] = post.get("genre", "") if post.get("genre", "") in GENRES else ""
    valeurs["qualite"] = post.get("qualite", "") if post.get("qualite", "") in QUALITES else ""
    valeurs["coordination"] = t("coordination", 20)
    valeurs["antenne"] = t("antenne", 20)
    valeurs["association"] = t("association", 100)
    saisi = t("telephone", 30)
    chiffres = champs.telephone_rdc(saisi)
    valeurs["telephone"] = chiffres or saisi
    valeurs["consentement"] = "oui" if post.get("consentement") else ""
    return valeurs


def _naissance(saisie: str) -> date | None:
    m = re.fullmatch(r"(\d{1,2})[/.\- ](\d{1,2})[/.\- ](\d{4})", saisie) or None
    try:
        if m:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", saisie)
        if m:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None
    return None


def _age(naissance: date, aujourdhui: date) -> int:
    return aujourdhui.year - naissance.year - ((aujourdhui.month, aujourdhui.day) < (naissance.month, naissance.day))


def valider(valeurs: dict, antennes: list) -> tuple[dict, dict]:
    """(erreurs par champ, champs prêts pour l'API)."""
    erreurs: dict = {}
    obligatoire = _("Ce champ est obligatoire.")
    for nom in ("nom", "prenom"):
        if not valeurs[nom]:
            erreurs[nom] = [obligatoire]
    for nom, maxi in MAXIMA.items():
        if len(valeurs[nom]) > maxi:
            erreurs[nom] = [_("Ce champ est trop long (%(maxi)s caractères au plus).") % {"maxi": maxi}]
    for nom in ("nom", "postnom", "prenom"):
        if valeurs[nom] and nom not in erreurs and not NOM_VALIDE.match(valeurs[nom]):
            erreurs[nom] = [_("Caractères non autorisés.")]
    if not valeurs["genre"]:
        erreurs["genre"] = [_("Choisissez le sexe indiqué sur votre pièce d'identité.")]
    naissance = _naissance(valeurs["date_naissance"])
    if not valeurs["date_naissance"]:
        erreurs["date_naissance"] = [obligatoire]
    elif naissance is None:
        erreurs["date_naissance"] = [_("Date non reconnue. Écrivez-la ainsi : 12/04/1996.")]
    else:
        age = _age(naissance, timezone.localdate())
        if age < 0:
            erreurs["date_naissance"] = [_("Cette date est dans le futur. Vérifiez l'année.")]
        elif age < AGE_MINIMUM:
            erreurs["date_naissance"] = [_("Il faut avoir %(n)s ans révolus. Vérifiez l'année : %(date)s donne %(age)s ans.") % {"n": AGE_MINIMUM, "date": valeurs["date_naissance"], "age": age}]
        elif age > 110:
            erreurs["date_naissance"] = [_("Vérifiez l'année de naissance.")]
    if not re.fullmatch(r"\d{9}", valeurs["telephone"]):
        erreurs["telephone"] = [_("Saisissez 9 chiffres après +243, par exemple 897 214 563.")]
    if valeurs["mail"] and "mail" not in erreurs and not champs.mail_valide(valeurs["mail"]):
        erreurs["mail"] = [_("Adresse e-mail invalide.")]
    if not valeurs["qualite"]:
        erreurs["qualite"] = [_("Choisissez votre qualité : motard, propriétaire ou les deux.")]
    if valeurs["coordination"] and not any(a["coordination"] and a["coordination"]["code"] == valeurs["coordination"] for a in antennes):
        erreurs["coordination"] = [_("Cette coordination ne reçoit pas de pré-enregistrement en ligne.")]
    if not valeurs["antenne"]:
        erreurs["antenne"] = [_("Choisissez votre antenne.")]
    else:
        choisie = antenne_de(antennes, valeurs["antenne"])
        if choisie is None:
            erreurs["antenne"] = [_("Cette antenne ne reçoit plus de pré-enregistrements en ligne. Choisissez-en une autre.")]
        elif valeurs["coordination"] and (not choisie["coordination"] or choisie["coordination"]["code"] != valeurs["coordination"]):
            erreurs["antenne"] = [_("Choisissez une antenne de cette coordination.")]
    if valeurs["association"] and not SLUG.match(valeurs["association"]):
        erreurs["association"] = [_("Association non reconnue. Laissez ce champ vide si vous ne savez pas.")]
    if not valeurs["consentement"]:
        erreurs["consentement"] = [_("Cochez la case : sans votre accord, le pré-enregistrement ne part pas.")]
    envoi = {}
    if not erreurs:
        envoi = {
            "nom": valeurs["nom"], "postnom": valeurs["postnom"], "prenom": valeurs["prenom"],
            "genre": GENRES[valeurs["genre"]], "date_naissance": naissance.isoformat(),
            "telephone": "+243" + valeurs["telephone"], "mail": valeurs["mail"], "qualite": valeurs["qualite"],
            "coordination": valeurs["coordination"], "antenne": valeurs["antenne"], "association": valeurs["association"],
            "parking": valeurs["parking"],
        }
        envoi = {k: v for k, v in envoi.items() if v}
    return erreurs, envoi


def lire_images(fichiers) -> tuple[dict, dict]:
    """(images prêtes {champ: (nom, flux en mémoire, type)}, erreurs {champ: [message]}). Le type réel est lu dans les premiers
    octets : jamais le nom ni le type annoncé par le navigateur ; le nom envoyé à l'API est fixe."""
    images, erreurs = {}, {}
    for champ in IMAGES:
        fichier = fichiers.get(champ) if fichiers is not None else None
        if fichier is None or not getattr(fichier, "size", 0):
            continue
        if fichier.size > settings.PREINSCRIPTION_PIECE_MAX:
            erreurs[champ] = [_("Ce fichier dépasse 2 Mo. Choisissez une autre image, ou laissez vide : le bureau la prendra.")]
            continue
        octets = fichier.read(settings.PREINSCRIPTION_PIECE_MAX + 1)
        reel = type_reel(octets[:16])
        if reel is None or reel[0] not in FORMATS_IMAGE:
            erreurs[champ] = [_("Format non accepté. Choisissez une image JPG ou PNG, ou laissez vide : le bureau la prendra.")]
            continue
        images[champ] = (f"{champ}.{reel[0]}", io.BytesIO(octets), FORMATS_IMAGE[reel[0]])
    return images, erreurs


# ---------- Dépôt ----------

def _code_fictif(coordination: str = "") -> str:
    """Code d'accusé du champ piège : même forme qu'un vrai code. La lettre est celle de la coordination choisie si elle est connue."""
    lettre = coordination[:1].upper() if coordination[:1].isalpha() and coordination[:1].isascii() else ""
    return (lettre or secrets.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ")) + "".join(secrets.choice("0123456789") for _i in range(6))


def _prochain_jour_ouvre() -> date:
    jour = timezone.localdate() + timedelta(days=1)
    while jour.weekday() >= 5:
        jour += timedelta(days=1)
    return jour


def _icone_piece(texte: str) -> str:
    bas = texte.lower()
    if "identité" in bas or "identite" in bas:
        return "id-card"
    if "permis" in bas:
        return "motorbike"
    if "convocation" in bas or "code" in bas:
        return "qr-code"
    return "file-text"


def _qr_suivi(code: str) -> str:
    """QR (SVG inline) du lien de suivi : le code seulement (en fragment), JAMAIS le téléphone. Vide si `segno` manque."""
    try:
        import segno
    except ImportError:
        logger.warning("segno n'est pas installé : pas de QR code sur la convocation")
        return ""
    # Le code est dans le FRAGMENT (#code=) : le navigateur ne l'envoie jamais au serveur, donc il n'entre dans aucun journal.
    adresse = settings.SITE_URL + reverse("pages:preinscription-suivi") + "#code=" + code
    svg = segno.make(adresse, error="m", micro=False).svg_inline(scale=4, border=0, dark="#000000", light=None, omitsize=True, svgclass="", lineclass="")
    svg = svg.replace("#000000", "currentColor").replace("#000", "currentColor")
    return mark_safe(svg.replace("<svg ", '<svg role="img" aria-label="%s" ' % _("QR code du lien de suivi"), 1))


def _recu(code: str, rendez_vous: date, ordre: int, antenne: dict, antennes: list, valeurs: dict, pieces: list, detail: str) -> dict:
    liste = antenne_de(antennes, antenne.get("code", ""))
    coordination = liste["coordination"]["nom"] if liste and liste["coordination"] else ""
    nom = " ".join(p for p in (valeurs.get("nom", "").upper(), valeurs.get("postnom", "").upper(), valeurs.get("prenom", "")) if p)
    return {
        "code": code, "code_lisible": code_lisible(code), "rendez_vous": rendez_vous, "ordre": ordre,
        "antenne": {
            "code": antenne.get("code", ""), "nom": _texte(antenne.get("nom"), 120),
            "adresse_bureau": _texte(antenne.get("adresse_bureau"), 300), "horaires": _texte(antenne.get("horaires"), 200),
        },
        "coordination": coordination,
        "pieces": [{"texte": p, "icone": _icone_piece(p)} for p in pieces],
        "detail": detail,
        "demandeur": nom,  # nom sans date de naissance, jamais conservé
        "depose_le": timezone.localtime(),
        "qr": _qr_suivi(code),
        "url_suivi": settings.SITE_URL + reverse("pages:preinscription-suivi"),
    }


CODE_STABLE = re.compile(r"^[a-z][a-z0-9_]{1,40}$")


def libelles_pieces() -> dict:
    """Pièces à apporter : code stable de l'API -> texte traduit (le site traduit lui-même, l'API ne rend que des codes)."""
    return {
        "piece_identite": _("Une pièce d'identité en cours de validité"),
        "jeton_residence": _("Le jeton de résidence signé par le chef d'avenue et de quartier"),
        "photo_identite": _("Une photo d'identité récente"),
        "permis_conduire": _("Le permis de conduire (pour un motard)"),
    }


def detail_accuse(brut) -> str:
    """Phrase d'accusé de réception. L'API rend un code stable (traduit ici) ; un ancien texte libre est gardé tel quel."""
    if isinstance(brut, str) and CODE_STABLE.match(brut):
        return _("Votre pré-enregistrement est enregistré. Conservez votre code de suivi : avec votre numéro de téléphone, il vous permet de consulter, reporter ou annuler votre rendez-vous.")
    return _texte(brut, 500)


def _pieces(brut, libelles=None) -> list:
    """Pièces à apporter, traduites par le site à partir des codes stables. Un code inconnu retombe sur le libellé français de
    même rang (`pieces_a_apporter_libelles`), puis, pour une ancienne API qui rendait des phrases, sur la phrase elle-même."""
    if not isinstance(brut, list):
        return []
    francais = libelles if isinstance(libelles, list) else []
    connus = libelles_pieces()
    resultat = []
    for rang, element in enumerate(brut[:10]):
        if not isinstance(element, str):
            continue
        if element in connus:
            texte = connus[element]
        elif rang < len(francais) and isinstance(francais[rang], str):
            texte = _texte(francais[rang], 200)
        elif not CODE_STABLE.match(element):
            texte = _texte(element, 200)
        else:
            texte = ""  # code inconnu sans libellé : jamais un identifiant technique à l'écran
        if texte:
            resultat.append(texte)
    return resultat


def traiter(post, fichiers, ip: str, taille_corps: int = 0) -> Etat:
    """POST du dépôt : rend l'état à afficher (formulaire corrigé, refus, ou rendez-vous obtenu)."""
    antennes, hors = lire_antennes()
    if hors:
        return hors
    valeurs = _lire_valeurs(post)
    jeton = post.get("ouverture", "") if isinstance(post.get("ouverture", ""), str) else ""

    if taille_corps > settings.PREINSCRIPTION_CORPS_MAX:
        return _formulaire(
            valeurs, antennes, ip, jeton, status=413, alerte=_("Envoi trop volumineux"), niveau="alerte", icone="triangle-alert",
            detail=_("Les images dépassent 5 Mo en tout. Retirez-les ou choisissez-en de plus légères : le bureau peut prendre la photo."),
        )

    if post.get("site_web"):
        # Champ piège rempli : accusé identique à un succès, rien n'est transmis (le robot ne sait pas qu'il est détecté)
        logger.info("Pré-enregistrement : champ piège rempli, dépôt écarté")
        choisie = antenne_de(antennes, valeurs["antenne"]) or (antennes[0] if antennes else {"code": "", "nom": "", "adresse_bureau": "", "horaires": ""})
        return Etat(cas="envoye", status=201, recu=_recu(_code_fictif(valeurs["coordination"] or ((choisie or {}).get("coordination") or {}).get("code", "")), _prochain_jour_ouvre(), random.randint(1, 30), choisie, antennes, valeurs, [], ""))

    erreurs, envoi = valider(valeurs, antennes)
    images, erreurs_images = lire_images(fichiers)
    erreurs.update(erreurs_images)
    if erreurs:
        return _formulaire(valeurs, antennes, ip, jeton, status=400, erreurs=erreurs)

    ouvert_le = lire_jeton(jeton)
    if ouvert_le is None:
        return _formulaire(
            valeurs, antennes, ip, "", status=400, niveau="alerte", icone="hourglass", alerte=_("Le formulaire est resté ouvert trop longtemps"),
            detail=_("Votre saisie est gardée. Recopiez les caractères de l'image puis envoyez de nouveau."),
        )

    # Captcha obligatoire
    try:
        juste = captcha.verifier(post.get("captcha_jeton", ""), post.get("captcha", ""), ip)
    except captcha.CaptchaBloque as exc:
        return _bloque(exc.attente)
    if not juste:
        return _formulaire(valeurs, antennes, ip, jeton, status=400, erreurs={"captcha": [_("Les caractères ne correspondent pas. Recopiez ceux de la nouvelle image.")]})

    # 3 dépôts par jour et par adresse IP : le passage est compté AVANT l'appel (atomique : des envois parallèles ne passent
    # pas tous), puis rendu si l'API refuse (sauf doublon) : un refus ne consomme pas la limite.
    deposes, attente = limites.compter(ip, "preinscription", settings.PREINSCRIPTION_LIMITE_FENETRE)
    if deposes > settings.PREINSCRIPTION_LIMITE_IP:
        limites.decompter(ip, "preinscription")
        return _limite_ip(valeurs, antennes, ip, jeton, attente)

    donnees = {**envoi, "consentement": "true", "ouvert_le": ouvert_le, "site_web": ""}
    try:
        reponse = api_client.post("preinscription/", donnees, images or None, delai=settings.API_TIMEOUT_PREINSCRIPTION)
    except ApiInactif:
        limites.decompter(ip, "preinscription")
        site_api.signaler_inactif()
        return _hors_service() or _indisponible()
    except ApiSuspendu:
        limites.decompter(ip, "preinscription")
        return _suspendu()
    except ApiIndisponible:
        limites.decompter(ip, "preinscription")
        return _formulaire(
            valeurs, antennes, ip, jeton, status=503, niveau="alerte", icone="wifi-off", alerte=_("Service momentanément indisponible"),
            detail=_("Rien n'a été enregistré. Votre saisie et vos images sont gardées : réessayez dans quelques minutes."),
        )
    except ApiErreur as exc:
        doublon = exc.status == 409 and exc.champs.get("statut") == "doublon"
        if not doublon:  # le doublon reste compté : sinon la limite servirait à sonder qui est déjà pré-enregistré
            limites.decompter(ip, "preinscription")
        return _erreur_api(exc, valeurs, antennes, ip, jeton)
    finally:
        for _nom, flux, _mime in images.values():
            flux.close()  # les images ne sont plus nulle part sur le site

    return _succes(reponse, valeurs, antennes, ip, jeton)


def _limite_ip(valeurs, antennes, ip, jeton, attente) -> Etat:
    return _formulaire(
        valeurs, antennes, ip, jeton, status=429, niveau="alerte", icone="hourglass", attente=attente,
        alerte=_("%(n)s pré-enregistrements envoyés aujourd'hui depuis cette connexion") % {"n": settings.PREINSCRIPTION_LIMITE_IP},
        detail=_("C'est le maximum par jour. Réessayez demain, ou présentez-vous au bureau de l'antenne."),
    )


def _succes(reponse, valeurs, antennes, ip, jeton) -> Etat:
    rdv = site_api.jour(reponse.get("rendez_vous")) if isinstance(reponse, dict) else None
    code = reponse.get("code") if isinstance(reponse, dict) else None
    ordre = reponse.get("ordre") if isinstance(reponse, dict) else None
    antenne = reponse.get("antenne") if isinstance(reponse, dict) else None
    if not (isinstance(reponse, dict) and reponse.get("statut") == "programmee" and isinstance(code, str) and CODE.match(code)
            and rdv and isinstance(ordre, int) and not isinstance(ordre, bool) and ordre >= 1 and isinstance(antenne, dict)):
        logger.warning("Pré-enregistrement : réponse inattendue de l'API")
        return _formulaire(
            valeurs, antennes, ip, jeton, status=503, niveau="alerte", icone="wifi-off", alerte=_("Réponse inattendue du service"),
            detail=_("Nous n'avons pas pu confirmer votre rendez-vous. Avant de renvoyer, vérifiez avec votre téléphone dans « Suivre mon pré-enregistrement », ou passez au bureau."),
        )
    # Le passage est déjà compté (avant l'appel).
    detail = detail_accuse(reponse.get("detail"))
    return Etat(cas="envoye", status=201, recu=_recu(code, rdv, ordre, antenne, antennes, valeurs, _pieces(reponse.get("pieces_a_apporter"), reponse.get("pieces_a_apporter_libelles")), detail))


def _erreur_api(exc: ApiErreur, valeurs, antennes, ip, jeton) -> Etat:
    """403, 400, 409, 413, 429 de l'API : alerte en tête ; saisie et images gardées (le navigateur garde les images)."""
    statut = exc.champs.get("statut") if isinstance(exc.champs.get("statut"), str) else ""
    choisie = antenne_de(antennes, valeurs["antenne"])
    nom_antenne = choisie["nom"] if choisie else ""
    if exc.status == 403 and statut == "preinscription_fermee":
        return _formulaire(
            valeurs, antennes, ip, jeton, status=403, niveau="alerte", icone="calendar",
            alerte=_("%(lieu)s ne reçoit plus de pré-enregistrements") % {"lieu": _majuscule(champs.libelle_antenne(nom_antenne, phrase=True))} if nom_antenne else _("Cette antenne ne reçoit plus de pré-enregistrements"),
            detail=_("Elle vient de fermer l'accueil en ligne. Choisissez une autre antenne de la coordination, ou présentez-vous au bureau. Votre saisie est gardée."),
        )
    if exc.status == 409 and statut == "doublon":
        return _formulaire(
            valeurs, antennes, ip, jeton, status=409, action_suivi=True, icone="search-x",
            alerte=_("Un pré-enregistrement est déjà en cours"),
            detail=_("Un pré-enregistrement est peut-être déjà en cours pour vous. Retrouvez-le avec votre code de suivi, ou annulez-le avant d'en faire un autre. Code perdu : présentez-vous au bureau avec votre pièce d'identité."),
        )
    if exc.status == 409 and statut == "complet":
        conseil = _voisine(antennes, choisie)
        detail = _("Les prochaines semaines sont complètes. Choisissez une autre antenne, ou présentez-vous au bureau. Votre saisie est gardée.")
        if conseil:
            detail = _("Les prochaines semaines sont complètes. Choisissez une autre antenne : %(nom)s reçoit dès le %(jour)s. Votre saisie est gardée.") % {
                "nom": conseil["nom"], "jour": _jour_long(conseil["prochaine_date"])}
        return _formulaire(
            valeurs, antennes, ip, jeton, status=409, niveau="alerte", icone="calendar", conseil=conseil,
            alerte=_("Plus de date libre à %(nom)s") % {"nom": nom_antenne} if nom_antenne else _("Plus de date libre dans cette antenne"),
            detail=detail,
        )
    if exc.status == 400:
        erreurs: dict = {}
        globales: list = []
        for nom, valeur in exc.champs.items():
            textes = _messages(valeur)
            if not textes:
                continue
            if nom in CHAMPS_FORMULAIRE:
                erreurs[nom] = textes
            else:  # non_field_errors, ouvert_le (formulaire ouvert trop vite ou trop longtemps), champ inconnu
                globales += textes
        if not erreurs and not globales:
            globales = [_("Le pré-enregistrement n'a pas pu être validé. Vérifiez les champs et réessayez.")]
        return _formulaire(valeurs, antennes, ip, "", status=400, erreurs=erreurs, globales=globales)
    if exc.status == 413:
        return _formulaire(
            valeurs, antennes, ip, jeton, status=413, niveau="alerte", alerte=_("Envoi trop volumineux"),
            detail=_("Les images dépassent la taille admise. Retirez-les : le bureau peut prendre la photo."),
        )
    if exc.status == 429:
        minutes = -(-exc.retry_after // 60) if exc.retry_after else 0
        return _formulaire(
            valeurs, antennes, ip, jeton, status=429, niveau="alerte", icone="hourglass", attente=exc.retry_after,
            alerte=_("Trop de pré-enregistrements en ce moment"),
            detail=_("Réessayez dans %(minutes)s minutes. Votre saisie est gardée.") % {"minutes": minutes} if minutes else _("Réessayez un peu plus tard. Votre saisie est gardée."),
        )
    logger.warning("Pré-enregistrement : refus inattendu de l'API (%s)", exc.status)
    return _formulaire(
        valeurs, antennes, ip, jeton, status=503, niveau="alerte", icone="wifi-off", alerte=_("Service momentanément indisponible"),
        detail=_("Rien n'a été enregistré. Réessayez dans quelques minutes."),
    )


def _majuscule(texte: str) -> str:
    return texte[:1].upper() + texte[1:]


def _messages(valeur) -> list[str]:
    liste = valeur if isinstance(valeur, list) else [valeur]
    return [m.strip()[:300] for m in liste if isinstance(m, str) and m.strip()]


def _voisine(antennes: list, choisie: dict | None) -> dict | None:
    """Autre antenne de la même coordination qui a une date libre (la plus proche), jamais une capacité."""
    if not choisie or not choisie["coordination"]:
        return None
    candidates = [a for a in antennes_de(antennes, choisie["coordination"]["code"]) if a["code"] != choisie["code"] and a["prochaine_date"]]
    return min(candidates, key=lambda a: a["prochaine_date"]) if candidates else None


def _jour_long(jour: date | None) -> str:
    return champs.jour_long(jour)


# ---------- Suivi (S-16) ----------

def code_lisible(code: str) -> str:
    """K482915 -> « K 482 915 » (lecture à voix haute, copie sur papier) ; l'ancien format est rendu tel quel."""
    m = CODE_NOUVEAU_SAISI.match(code or "")
    return f"{m.group(1)} {m.group(2)} {m.group(3)}" if m else (code or "")


def normaliser_code(brut) -> str:
    """« k 482-915 » -> « K482915 » ; « pre 7kq2m 9xhtp » -> « PRE-7KQ2M-9XHTP » (ancien format) ;
    une saisie inexploitable est rendue en majuscules, tronquée."""
    if not isinstance(brut, str):
        return ""
    compact = "".join(brut.split()).upper()
    sans_tirets = compact.replace("-", "")
    if CODE_NOUVEAU.match(sans_tirets):
        return sans_tirets
    m = CODE_SAISI.match(compact)
    return f"PRE-{m.group(1)}-{m.group(2)}" if m else compact[:20]


def _hors_service_suivi() -> EtatSuivi | None:
    hors = _hors_service()
    if hors is None:
        return None
    return EtatSuivi(
        cas=hors.cas, status=hors.status, niveau=hors.niveau, icone=hors.icone, message_verrou=hors.message_verrou,
        alerte=_("Formulaire indisponible") if hors.cas == "exemple" else _("Service momentanément indisponible"),
        detail=(_("Le site montre des données d'exemple : le suivi des pré-enregistrements n'est pas encore ouvert. Présentez-vous au bureau de votre antenne.")
                if hors.cas == "exemple" else _("Le service est suspendu pour le moment. Les rendez-vous déjà donnés restent valables.")),
    )


def afficher_suivi() -> EtatSuivi:
    """Le code n'est jamais prérempli par le serveur : le lien du QR le met dans le fragment (#code=), lu par le navigateur."""
    hors = _hors_service_suivi()
    if hors:
        return hors
    return EtatSuivi(valeurs={"code": "", "telephone": ""})


def analyser_suivi(brut) -> dict | None:
    """Réponse 200 de l'API -> état à afficher (liste blanche) ; None si hors contrat. Aucune donnée personnelle n'est lue."""
    if not isinstance(brut, dict) or brut.get("etat") not in ETATS_SUIVI:
        return None
    etat = brut["etat"]
    antenne = brut.get("antenne") if isinstance(brut.get("antenne"), dict) else {}
    ordre = brut.get("ordre")
    restants = brut.get("reports_restants")
    code = brut["code"] if isinstance(brut.get("code"), str) and CODE.match(brut["code"]) else ""
    return {
        "code": code,
        "code_lisible": code_lisible(code),
        "etat": etat,
        "classe": CLASSE_ETAT[etat],
        "rendez_vous": site_api.jour(brut.get("rendez_vous")),
        "date_initiale": site_api.jour(brut.get("date_initiale")),
        "ordre": ordre if isinstance(ordre, int) and not isinstance(ordre, bool) and ordre >= 1 else None,
        "antenne": {"nom": _texte(antenne.get("nom"), 120), "adresse_bureau": _texte(antenne.get("adresse_bureau"), 300), "horaires": _texte(antenne.get("horaires"), 200)},
        "reports_restants": restants if isinstance(restants, int) and not isinstance(restants, bool) and restants >= 0 else 0,
        "mise_a_jour": site_api._instant(brut.get("mise_a_jour")),
    }


ACTIONS = {"voir": "preinscription/suivi/", "annuler": "preinscription/annuler/", "reporter": "preinscription/reporter/"}


def traiter_suivi(post, ip: str) -> EtatSuivi:
    hors = _hors_service_suivi()
    if hors:
        return hors
    code = normaliser_code(post.get("code", ""))
    saisie_tel = champs.texte(post.get("telephone", ""), 30)
    tel = champs.telephone_rdc(saisie_tel)
    etat = EtatSuivi(valeurs={"code": code, "telephone": tel or saisie_tel})
    action = post.get("action", "voir")
    action = action if action in ("voir", "annuler", "reporter", "confirmer_annulation") else "voir"

    if post.get("site_web"):
        logger.info("Suivi du pré-enregistrement : champ piège rempli")
        return _introuvable(etat)  # même réponse qu'un code inconnu : le robot ne sait pas qu'il est détecté
    if not CODE.match(code):
        etat.status = 400
        etat.erreurs["code"] = [_("Code invalide : une lettre suivie de 6 chiffres (par exemple K 482 915), ou l'ancien code commençant par PRE-.")]
    if not tel:
        etat.status = 400
        etat.erreurs["telephone"] = [_("Saisissez 9 chiffres après +243, par exemple 897 214 563.")]
    if etat.erreurs:
        return etat

    passages, attente = limites.compter(ip, "preinscription-suivi", settings.FORMULAIRES_LIMITE_FENETRE)
    if passages > settings.PREINSCRIPTION_SUIVI_LIMITE_IP:
        return _limite_suivi_adresse(etat, attente)

    corps = {"code": code, "telephone": "+243" + tel}
    appel = "voir" if action == "confirmer_annulation" else action
    entetes = {"X-Visiteur": limites.visiteur(ip)} if limites.visiteur(ip) else None  # empreinte du visiteur (jamais son adresse)
    try:
        reponse = api_client.post(ACTIONS[appel], corps, delai=reglages.delai_api(), entetes=entetes)
    except ApiInactif:
        site_api.signaler_inactif()
        return _hors_service_suivi() or _indisponible_suivi(etat)
    except ApiSuspendu:
        return _hors_service_suivi() or _indisponible_suivi(etat)
    except ApiIndisponible:
        return _indisponible_suivi(etat)
    except ApiErreur as exc:
        return _erreur_suivi(exc, etat, corps, action, entetes)
    suivi = analyser_suivi(reponse)
    if suivi is None:
        logger.warning("Suivi du pré-enregistrement : réponse de l'API hors contrat")
        return _indisponible_suivi(etat)
    suivi["code"] = suivi["code"] or code
    suivi["code_lisible"] = code_lisible(suivi["code"])
    etat.cas, etat.suivi = "resultat", suivi
    if action == "annuler" and suivi["etat"] == "annulee":
        etat.fait = "annule"
    elif action == "reporter" and suivi["etat"] in ("programmee", "reprogrammee"):
        etat.fait = "report"
    elif action == "confirmer_annulation" and suivi["etat"] in ("programmee", "reprogrammee"):
        etat.confirmer = "annuler"
    return etat


def _erreur_suivi(exc: ApiErreur, etat: EtatSuivi, corps: dict, action: str, entetes: dict | None = None) -> EtatSuivi:
    if exc.status == 404:
        return _introuvable(etat)
    if exc.status == 429:
        return _limite_suivi(etat, exc.retry_after)
    if exc.status == 400:
        etat.status = 400
        for nom, valeur in exc.champs.items():
            textes = _messages(valeur)
            if textes and nom in ("code", "telephone"):
                etat.erreurs[nom] = textes
        if not etat.erreurs:
            etat.erreurs["code"] = [_("Le code ou le téléphone n'est pas valide.")]
        return etat
    statut = exc.champs.get("statut") if isinstance(exc.champs.get("statut"), str) else ""
    if exc.status == 409 and statut in ("non_modifiable", "reports_epuises", "complet"):
        textes = {
            "non_modifiable": (_("Ce pré-enregistrement ne peut plus être modifié"), _("Il est déjà confirmé, annulé ou expiré.")),
            "reports_epuises": (_("Plus d'autre date possible"), _("Vous avez déjà demandé deux autres dates. Présentez-vous au bureau de l'antenne avec votre code et vos pièces.")),
            "complet": (_("Plus de date libre dans cette antenne"), _("Les prochaines semaines sont complètes. Présentez-vous au bureau de l'antenne.")),
        }[statut]
        # On montre l'état réel, avec l'explication au-dessus
        try:
            suivi = analyser_suivi(api_client.post(ACTIONS["voir"], corps, delai=reglages.delai_api(), entetes=entetes))
        except (ApiErreur, ApiIndisponible, ApiSuspendu, ApiInactif):
            suivi = None
        etat.alerte, etat.detail, etat.niveau, etat.icone, etat.status = textes[0], textes[1], "alerte", "triangle-alert", 409
        if suivi:
            suivi["code"] = suivi["code"] or corps["code"]
            suivi["code_lisible"] = code_lisible(suivi["code"])
            etat.cas, etat.suivi = "resultat", suivi
        return etat
    logger.warning("Suivi du pré-enregistrement : refus inattendu de l'API (%s)", exc.status)
    return _indisponible_suivi(etat)


def _introuvable(etat: EtatSuivi) -> EtatSuivi:
    etat.cas = "formulaire"
    etat.status = 404
    etat.alerte = _("Aucun pré-enregistrement ne correspond")
    etat.detail = _("Vérifiez le code (une lettre suivie de 6 chiffres, ou l'ancien code commençant par PRE-) et le téléphone donné lors de l'envoi.")
    return etat


def _limite_suivi(etat: EtatSuivi, attente: int | None) -> EtatSuivi:
    etat.cas, etat.status, etat.attente, etat.niveau, etat.icone = "formulaire", 429, attente, "alerte", "hourglass"
    etat.alerte = _("Trop d'essais pour ce code")
    etat.detail = (_("Réessayez dans %(minutes)s minutes. ") % {"minutes": -(-attente // 60)} if attente else _("Réessayez un peu plus tard. ")) + \
        _("Code perdu : présentez-vous au bureau de l'antenne avec votre pièce d'identité.")
    return etat


def _limite_suivi_adresse(etat: EtatSuivi, attente: int | None) -> EtatSuivi:
    """Limite par adresse IP (distincte de la limite par code, rendue par l'API en 429)."""
    etat.cas, etat.status, etat.attente, etat.niveau, etat.icone = "formulaire", 429, attente, "alerte", "hourglass"
    etat.alerte = _("Trop de consultations depuis cette connexion")
    etat.detail = _("Réessayez dans %(minutes)s minutes.") % {"minutes": -(-attente // 60)} if attente else _("Réessayez plus tard.")
    return etat


def _indisponible_suivi(etat: EtatSuivi) -> EtatSuivi:
    etat.cas, etat.status, etat.niveau, etat.icone = "indisponible", 503, "alerte", "wifi-off"
    etat.alerte = _("Service momentanément indisponible")
    etat.detail = _("Le suivi ne répond pas pour le moment. Réessayez dans quelques minutes.")
    return etat
