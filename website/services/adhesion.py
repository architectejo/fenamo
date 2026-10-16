"""Demande d'adhésion (S-04) : un service testable, appelé par les vues `pages.views_adhesion`.

Principes
- Trois étapes (l'association, les pièces, l'envoi). La saisie est conservée dans la session du visiteur (cookie technique,
  2 h au plus) ; la session ne porte que du texte et la liste des pièces déposées, jamais leur contenu.
- Pièces (art. 9) : PDF, JPG ou PNG ; le type réel est lu dans les premiers octets du fichier (jamais le nom ni le type
  annoncé par le navigateur) ; 5 Mo par fichier, 12 Mo au total. Entre les étapes, une pièce attend dans `DEPOTS_DIR`
  sous un nom aléatoire.
- À l'envoi, les pièces sont transmises à l'API puis EFFACÉES du serveur du site dans un bloc `finally` : succès, refus de
  l'API, panne ou erreur imprévue. Après un échec, le visiteur renvoie ses pièces (son texte est gardé). Les dépôts
  abandonnés sont effacés au bout de `DEPOTS_DUREE_MAX` secondes (`purger_depots`, appelée à chaque dépôt et par cron).
- Champ piège (`site_web`), jeton d'ouverture signé (`ouvert_le`, comme le contact), limite par adresse IP, CSRF (vue).
- Erreurs de l'API (400, 409, 413, 429) affichées à côté des champs ; 403 « inactif » : mode exemple.
- Aucun texte saisi n'est journalisé.
"""
from __future__ import annotations

import logging
import os
import re
import secrets
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from django.conf import settings
from django.core import signing
from django.utils.translation import gettext as _

from . import api_client, champs, limites, site_api
from .api_client import ApiErreur, ApiInactif, ApiIndisponible, ApiSuspendu

logger = logging.getLogger(__name__)

CLE_SESSION = "adhesion"
SEL_JETON = "fenamo.adhesion.ouverture"
VALIDITE_JETON = 23 * 3600  # l'API refuse un formulaire ouvert depuis plus de 24 h

# Étape 1 : champs texte, avec leur longueur maximale (celles du contrat de l'API)
MAXIMA = {"nom": 255, "sigle": 50, "num_acte": 50, "ville_siege": 100, "adresse_siege": 255, "nom_responsable": 255, "mail": 100}
CHAMPS_ETAPE1 = ("nom", "sigle", "type_acte", "num_acte", "ville_siege", "adresse_siege", "coordination", "antenne",
                 "nom_responsable", "telephone", "mail")
TYPES_ACTE = ("f92", "arrete")
PIECES = ("statuts", "agrement", "paiement")  # champs de l'API : piece_statuts, piece_agrement, piece_paiement
OBLIGATOIRES = ("statuts", "agrement")
# Champs de l'API -> étape où les corriger
ETAPE_DU_CHAMP = {**{c: 1 for c in CHAMPS_ETAPE1}, "piece_statuts": 2, "piece_agrement": 2, "piece_paiement": 2, "pieces": 2,
                  "charte_acceptee": 3}

# Type réel d'une pièce d'après ses premiers octets
SIGNATURES = (
    (b"%PDF-", "pdf", "application/pdf"),
    (b"\xff\xd8\xff", "jpg", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "png", "image/png"),
)
MIMES = {ext: mime for _s, ext, mime in SIGNATURES}
ID_DEPOT = re.compile(r"^[0-9a-f]{32}$")
REFERENCE = re.compile(r"^ADH-[A-Z0-9]{4,24}$")
ALPHABET_REFERENCE = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # sans 0, O, 1, I, L


@dataclass
class Etat:
    """Ce que le gabarit affiche. `cas` : formulaire | envoye | exemple | suspendu | indisponible."""

    cas: str = "formulaire"
    etape: int = 1
    status: int = 200
    valeurs: dict = field(default_factory=dict)
    erreurs: dict = field(default_factory=dict)  # champ -> [messages]
    globales: list = field(default_factory=list)
    alerte: str = ""
    detail: str = ""
    jeton: str = ""
    attente: int | None = None  # Retry-After, en secondes
    message_verrou: str = ""
    reference: str = ""
    mail: str = ""
    coordinations: list = field(default_factory=list)
    antennes: list = field(default_factory=list)
    pieces: list = field(default_factory=list)  # [{cle, titre, facultatif, info, erreur}]
    total_pieces: int = 0
    pieces_effacees: bool = False
    recap: dict = field(default_factory=dict)


# ---------- Jeton d'ouverture (ouvert_le) ----------

def jeton_ouverture() -> str:
    return signing.TimestampSigner(salt=SEL_JETON).sign(str(int(time.time())))


def lire_jeton(jeton) -> int | None:
    """Horodatage Unix signé à l'affichage, ou None (absent, falsifié, trop ancien)."""
    try:
        return int(signing.TimestampSigner(salt=SEL_JETON).unsign(jeton or "", max_age=VALIDITE_JETON))
    except (signing.BadSignature, ValueError, TypeError):
        return None


# ---------- Session ----------

def _charger(session) -> dict:
    brut = session.get(CLE_SESSION)
    donnees = brut if isinstance(brut, dict) else {}
    valeurs = donnees.get("valeurs") if isinstance(donnees.get("valeurs"), dict) else {}
    pieces = donnees.get("pieces") if isinstance(donnees.get("pieces"), dict) else {}
    return {
        "valeurs": {k: v for k, v in valeurs.items() if k in CHAMPS_ETAPE1 and isinstance(v, str)},
        "pieces": {k: v for k, v in pieces.items() if k in PIECES and isinstance(v, dict) and ID_DEPOT.match(str(v.get("id", "")))},
        "etape": donnees.get("etape") if donnees.get("etape") in (1, 2, 3) else 1,
        "atteint": donnees.get("atteint") if donnees.get("atteint") in (1, 2, 3) else 1,
        "ouverture": donnees.get("ouverture") if isinstance(donnees.get("ouverture"), str) else "",
    }


def _sauver(session, donnees: dict) -> None:
    session[CLE_SESSION] = donnees
    session.set_expiry(settings.SESSION_COOKIE_AGE)


def oublier(session) -> None:
    """Efface la saisie et les pièces déposées de ce visiteur (fin de la demande)."""
    donnees = _charger(session)
    for info in donnees["pieces"].values():
        _effacer(info["id"])
    session.pop(CLE_SESSION, None)


# ---------- Dépôt temporaire des pièces ----------

def _chemin(identifiant: str) -> Path:
    return Path(settings.DEPOTS_DIR) / f"{identifiant}.piece"


def _effacer(identifiant: str) -> None:
    if not ID_DEPOT.match(identifiant or ""):
        return
    try:
        _chemin(identifiant).unlink(missing_ok=True)
    except OSError:
        logger.warning("Dépôt : une pièce n'a pas pu être effacée")


def purger_depots(age_max: int | None = None) -> int:
    """Efface les pièces déposées depuis plus de `age_max` secondes (dépôts abandonnés). Rend le nombre de fichiers effacés."""
    dossier = Path(settings.DEPOTS_DIR)
    if not dossier.is_dir():
        return 0
    limite = time.time() - (settings.DEPOTS_DUREE_MAX if age_max is None else age_max)
    efface = 0
    for chemin in dossier.glob("*.piece"):
        try:
            if chemin.stat().st_mtime <= limite:
                chemin.unlink(missing_ok=True)
                efface += 1
        except OSError:
            logger.warning("Dépôt : un fichier abandonné n'a pas pu être effacé")
    return efface


def type_reel(entete: bytes) -> tuple[str, str] | None:
    """(extension, type MIME) d'après les premiers octets, ou None : jamais le nom ni le type annoncé par le navigateur."""
    for signature, extension, mime in SIGNATURES:
        if entete.startswith(signature):
            return extension, mime
    return None


def _nom_affiche(nom_origine: str, extension: str) -> str:
    base = re.sub(r"[^\w\- ]", "", os.path.splitext(os.path.basename(nom_origine or ""))[0], flags=re.UNICODE).strip()[:60]
    return f"{base or 'piece'}.{extension}"


def _total_pieces(donnees: dict, sauf: str | None = None) -> int:
    return sum(int(i.get("taille", 0)) for cle, i in donnees["pieces"].items() if cle != sauf)


def deposer(donnees: dict, cle: str, fichier) -> str | None:
    """Contrôle puis dépose une pièce. Rend un message d'erreur, ou None si la pièce est enregistrée dans `donnees`."""
    if cle not in PIECES:
        return _("Pièce inconnue.")
    taille = getattr(fichier, "size", 0) or 0
    if taille <= 0:
        return _("Ce fichier est vide.")
    if taille > settings.PIECES_TAILLE_MAX:
        return _("Ce fichier est trop lourd (5 Mo au plus). Reprenez la photo en qualité moyenne ou envoyez un PDF.")
    morceaux = fichier.chunks()
    premier = next(morceaux, b"")
    reel = type_reel(premier[:16])
    if reel is None:
        return _("Ce fichier n'est ni un PDF, ni un JPG, ni un PNG.")
    if _total_pieces(donnees, sauf=cle) + taille > settings.PIECES_TOTAL_MAX:
        return _("Le total des pièces dépasse 12 Mo. Remplacez un fichier par un plus léger.")
    extension, _mime = reel
    identifiant = uuid.uuid4().hex
    dossier = Path(settings.DEPOTS_DIR)
    dossier.mkdir(parents=True, exist_ok=True)
    ecrit = 0
    try:
        with open(_chemin(identifiant), "xb") as sortie:
            sortie.write(premier)
            ecrit = len(premier)
            for morceau in morceaux:
                ecrit += len(morceau)
                if ecrit > settings.PIECES_TAILLE_MAX:
                    raise ValueError("fichier plus grand qu'annoncé")
                sortie.write(morceau)
    except (OSError, ValueError):
        logger.warning("Dépôt : une pièce n'a pas pu être enregistrée")
        _effacer(identifiant)
        return _("Ce fichier n'a pas pu être enregistré. Réessayez.")
    ancien = donnees["pieces"].get(cle)
    if ancien:
        _effacer(ancien["id"])
    donnees["pieces"][cle] = {"id": identifiant, "nom": _nom_affiche(getattr(fichier, "name", ""), extension), "taille": ecrit, "type": extension}
    return None


def retirer(donnees: dict, cle: str) -> None:
    info = donnees["pieces"].pop(cle, None)
    if info:
        _effacer(info["id"])


# ---------- Affichage ----------

def _titres() -> dict:
    return {
        "statuts": _("Statuts notariés avec le F92, ou arrêté"),
        "agrement": _("Agrément ou certificat d'enregistrement du ministère des Transports"),
        "paiement": _("Preuve de paiement des frais"),
    }


def _vue_pieces(donnees: dict, erreurs: dict | None = None) -> list:
    titres = _titres()
    erreurs = erreurs or {}
    resultat = []
    for cle in PIECES:
        info = donnees["pieces"].get(cle)
        # Un fichier purgé du disque n'est plus une pièce
        if info and not _chemin(info["id"]).is_file():
            donnees["pieces"].pop(cle, None)
            info = None
        resultat.append({"cle": cle, "titre": titres[cle], "facultatif": cle not in OBLIGATOIRES, "info": info, "erreur": erreurs.get(cle, "")})
    return resultat


def _antennes(coordinations: list, code: str) -> list:
    return next((c["antennes"] for c in coordinations if c["code"] == code), [])


def _etat(donnees: dict, etape: int, coordinations: list, jeton: str, **autres) -> Etat:
    valeurs = donnees["valeurs"]
    affichees = {**valeurs, "telephone": champs.telephone_affiche(valeurs.get("telephone", ""))}
    etat = Etat(
        etape=etape, valeurs=affichees, jeton=jeton, coordinations=coordinations,
        antennes=_antennes(coordinations, valeurs.get("coordination", "")),
        pieces=_vue_pieces(donnees, autres.pop("erreurs_pieces", None)), total_pieces=_total_pieces(donnees), **autres,
    )
    if etape == 3:
        etat.recap = _recapitulatif(donnees, coordinations)
    return etat


def _recapitulatif(donnees: dict, coordinations: list) -> dict:
    v = donnees["valeurs"]
    coordination = next((c for c in coordinations if c["code"] == v.get("coordination")), None)
    antenne = next((a for a in (coordination["antennes"] if coordination else []) if a["code"] == v.get("antenne")), None)
    return {
        "coordination": coordination["nom"] if coordination else "",
        "antenne": antenne["nom"] if antenne else "",
        "type_acte": _("Récépissé F92") if v.get("type_acte") == "f92" else _("Arrêté ministériel"),
        "telephone": champs.telephone_affiche(v.get("telephone", "")),
    }


def _exemple() -> Etat:
    return Etat(
        cas="exemple", status=200,
        alerte=_("Formulaire indisponible"),
        detail=_("Le site montre des données d'exemple : les demandes d'adhésion ne sont pas encore reçues en ligne. Écrivez à la FENAMO-RDC ou passez au siège avec vos pièces."),
    )


def _suspendu(status: int = 503) -> Etat:
    return Etat(
        cas="suspendu", status=status, alerte=_("Service momentanément indisponible"),
        detail=_("Le service est suspendu pour le moment. Votre demande n'a pas été envoyée."),
        message_verrou=api_client.message_verrou(),
    )


def _indisponible(status: int = 503) -> Etat:
    return Etat(
        cas="indisponible", status=status, alerte=_("Service momentanément indisponible"),
        detail=_("Le formulaire ne peut pas s'afficher ou s'envoyer pour le moment. Réessayez dans quelques minutes, ou joignez la FENAMO-RDC."),
    )


def _hors_service() -> Etat | None:
    """Mode exemple et verrou F-07 : aucun formulaire, aucun appel à l'API."""
    if site_api.config()["statique"]:
        return _exemple()
    if api_client.etat_service() == "suspendu":
        return _suspendu()
    return None


def _jeton(donnees: dict, poste: str = "") -> str:
    """Jeton signé d'ouverture : celui du formulaire reçu s'il est valide, sinon celui de la session, sinon un neuf."""
    for candidat in (poste, donnees.get("ouverture", "")):
        if candidat and lire_jeton(candidat) is not None:
            donnees["ouverture"] = candidat
            return candidat
    donnees["ouverture"] = jeton_ouverture()
    return donnees["ouverture"]


def afficher(session, etape_demandee: int | None = None) -> Etat:
    """GET : le formulaire à l'étape en cours (ou à une étape déjà atteinte), ou la page sans formulaire."""
    hors = _hors_service()
    if hors:
        return hors
    coordinations = site_api.coordinations()
    if coordinations is None:
        return _indisponible()
    donnees = _charger(session)
    etape = etape_demandee if etape_demandee in (1, 2, 3) and etape_demandee <= donnees["atteint"] else donnees["etape"]
    manquantes = [p for p in _vue_pieces(donnees) if not p["facultatif"] and not p["info"]]
    if etape == 3 and manquantes:
        etape = 2  # des pièces ont été purgées entre-temps : retour à l'étape des pièces
    donnees["etape"] = etape
    jeton = _jeton(donnees)
    etat = _etat(donnees, etape, coordinations, jeton, pieces_effacees=bool(manquantes) and donnees["atteint"] >= 3)
    if CLE_SESSION in session:
        _sauver(session, donnees)  # pas de session créée pour un simple visiteur (ni pour un robot) : seulement quand une saisie existe
    return etat


# ---------- Contrôle de l'étape 1 ----------

def _lire_valeurs(post) -> dict:
    valeurs = {}
    for nom in CHAMPS_ETAPE1:
        maxi = MAXIMA.get(nom, 50)
        brut = champs.texte(post.get(nom, ""))
        valeurs[nom] = brut[: maxi + 1] if nom != "telephone" else brut[:30]
    chiffres = champs.telephone_rdc(valeurs["telephone"])
    valeurs["telephone"] = chiffres or valeurs["telephone"]
    return valeurs


def valider_etape1(valeurs: dict, coordinations: list) -> dict:
    erreurs: dict = {}
    obligatoire = _("Ce champ est obligatoire.")
    for nom, maxi in MAXIMA.items():
        valeur = valeurs.get(nom, "")
        if not valeur:
            erreurs[nom] = [obligatoire]
        elif len(valeur) > maxi:
            erreurs[nom] = [_("Ce champ est trop long (%(maxi)s caractères au plus).") % {"maxi": maxi}]
    if valeurs.get("type_acte") not in TYPES_ACTE:
        erreurs["type_acte"] = [_("Choisissez le type d'acte : récépissé F92 ou arrêté.")]
    if "mail" not in erreurs and not champs.mail_valide(valeurs.get("mail", "")):
        erreurs["mail"] = [_("Adresse e-mail invalide.")]
    if not re.fullmatch(r"\d{9}", valeurs.get("telephone", "")):
        erreurs["telephone"] = [_("Format attendu : 9 chiffres, par exemple 812 345 678.")]
    codes = {c["code"] for c in coordinations}
    if valeurs.get("coordination") not in codes:
        erreurs["coordination"] = [_("Choisissez la coordination provinciale.")]
    elif valeurs.get("antenne") not in {a["code"] for a in _antennes(coordinations, valeurs["coordination"])}:
        erreurs["antenne"] = [_("Choisissez l'antenne de cette coordination.")]
    return erreurs


# ---------- Traitement d'un envoi (POST) ----------

def traiter(session, post, fichiers, ip: str) -> Etat:
    """POST d'une étape : `post` est le QueryDict, `fichiers` le MultiValueDict des pièces. Rend l'état à afficher."""
    hors = _hors_service()
    if hors:
        return hors
    coordinations = site_api.coordinations()
    if coordinations is None:
        return _indisponible()
    donnees = _charger(session)
    jeton = _jeton(donnees, post.get("ouverture", "") if isinstance(post.get("ouverture", ""), str) else "")
    action = post.get("action", "suivant")
    try:
        etape = int(post.get("etape", donnees["etape"]))
    except (TypeError, ValueError):
        etape = donnees["etape"]
    etape = etape if etape in (1, 2, 3) else 1

    if etape == 1:
        valeurs = _lire_valeurs(post)
        donnees["valeurs"] = {**donnees["valeurs"], **valeurs}
        erreurs = valider_etape1(donnees["valeurs"], coordinations)
        if erreurs:
            donnees["etape"] = 1
            _sauver(session, donnees)
            return _etat(donnees, 1, coordinations, jeton, erreurs=erreurs, status=400)
        donnees["etape"] = 2
        donnees["atteint"] = max(donnees["atteint"], 2)
        _sauver(session, donnees)
        return _etat(donnees, 2, coordinations, jeton)

    if etape == 2:
        donnees["etape"] = 2
        donnees["atteint"] = max(donnees["atteint"], 2)
        erreurs_pieces: dict = {}
        if post.get("retirer"):
            retirer(donnees, post.get("retirer", ""))
        else:
            for cle in PIECES:
                fichier = fichiers.get(f"piece_{cle}") if fichiers is not None else None
                if fichier is not None:
                    message = _deposer_limite(donnees, cle, fichier, ip)
                    if message:
                        erreurs_pieces[cle] = message
        if action == "retour":
            donnees["etape"] = 1
        elif action == "suivant" and not erreurs_pieces:
            vues = _vue_pieces(donnees)
            manquantes = [p for p in vues if not p["facultatif"] and not p["info"]]
            for p in manquantes:
                erreurs_pieces[p["cle"]] = _("Cette pièce est obligatoire.")
            if not manquantes:
                donnees["etape"] = 3
                donnees["atteint"] = 3
        _sauver(session, donnees)
        etat = _etat(donnees, donnees["etape"], coordinations, jeton, erreurs_pieces=erreurs_pieces, status=400 if erreurs_pieces else 200)
        return etat

    # Étape 3
    if action == "retour":
        donnees["etape"] = 2
        _sauver(session, donnees)
        return _etat(donnees, 2, coordinations, jeton)
    return _envoyer(session, donnees, post, coordinations, jeton, ip)


def _deposer_limite(donnees: dict, cle: str, fichier, ip: str) -> str | None:
    """Dépôt d'une pièce après la limite par adresse IP ; les dépôts abandonnés sont purgés au passage."""
    purger_depots()
    passages, _attente = limites.compter(ip, "adhesion-depots", settings.FORMULAIRES_LIMITE_FENETRE)
    if passages > settings.ADHESION_LIMITE_DEPOTS_IP:
        return _("Trop de fichiers envoyés depuis votre connexion. Réessayez plus tard.")
    return deposer(donnees, cle, fichier)


def deposer_une_piece(session, cle: str, fichier, ip: str) -> Etat:
    """POST d'une seule pièce (envoi dès le choix du fichier, avec barre de progression) : rend l'état de l'étape 2."""
    hors = _hors_service()
    if hors:
        return hors
    coordinations = site_api.coordinations()
    if coordinations is None:
        return _indisponible()
    donnees = _charger(session)
    jeton = _jeton(donnees)
    erreurs = {}
    if cle in PIECES and fichier is not None:
        message = _deposer_limite(donnees, cle, fichier, ip)
        if message:
            erreurs[cle] = message
    donnees["etape"] = 2
    donnees["atteint"] = max(donnees["atteint"], 2)
    _sauver(session, donnees)
    return _etat(donnees, 2, coordinations, jeton, erreurs_pieces=erreurs, status=400 if erreurs else 200)


def corps_trop_gros(session) -> Etat:
    """Requête de plus de 13 Mo (12 Mo de pièces et 1 Mo de champs) : refusée avant toute lecture, l'étape des pièces est réaffichée."""
    hors = _hors_service()
    if hors:
        return hors
    coordinations = site_api.coordinations()
    if coordinations is None:
        return _indisponible()
    donnees = _charger(session)
    etat = _etat(donnees, 2, coordinations, _jeton(donnees), status=413)
    etat.alerte = _("Pièces trop volumineuses")
    etat.detail = _("L'ensemble des pièces dépasse 12 Mo. Envoyez des fichiers plus légers.")
    return etat


# ---------- Envoi à l'API ----------

def _reference_fictive() -> str:
    return "ADH-" + "".join(secrets.choice(ALPHABET_REFERENCE) for _i in range(10))


def _envoyer(session, donnees: dict, post, coordinations: list, jeton: str, ip: str) -> Etat:
    valeurs = donnees["valeurs"]
    erreurs = valider_etape1(valeurs, coordinations)
    if erreurs:  # session perdue ou saisie incomplète : retour à l'étape 1, rien n'est envoyé
        donnees["etape"] = 1
        _sauver(session, donnees)
        return _etat(donnees, 1, coordinations, jeton, erreurs=erreurs, status=400)
    vues = _vue_pieces(donnees)
    manquantes = {p["cle"]: _("Cette pièce est obligatoire.") for p in vues if not p["facultatif"] and not p["info"]}
    if manquantes:
        donnees["etape"] = 2
        _sauver(session, donnees)
        return _etat(donnees, 2, coordinations, jeton, erreurs_pieces=manquantes, status=400)
    if not post.get("charte_acceptee"):
        donnees["etape"] = 3
        _sauver(session, donnees)
        return _etat(donnees, 3, coordinations, jeton, erreurs={"charte_acceptee": [_("Cochez la case : la demande ne part pas sans l'accord de la charte.")]}, status=400)

    if post.get("site_web"):
        # Champ piège rempli : accusé identique à un succès, rien n'est transmis (le robot ne sait pas qu'il est détecté)
        logger.info("Adhésion : champ piège rempli, demande écartée")
        oublier(session)
        return Etat(cas="envoye", reference=_reference_fictive(), mail=valeurs.get("mail", ""))

    ouvert_le = lire_jeton(jeton)
    if ouvert_le is None:
        donnees["ouverture"] = ""
        _sauver(session, donnees)
        etat = _etat(donnees, 3, coordinations, _jeton(donnees), status=400)
        etat.alerte = _("Le formulaire est resté ouvert trop longtemps")
        etat.detail = _("Votre saisie est conservée. Patientez un instant puis envoyez de nouveau la demande.")
        return etat

    passages, attente = limites.compter(ip, "adhesion", settings.FORMULAIRES_LIMITE_FENETRE)
    if passages > settings.ADHESION_LIMITE_IP:
        etat = _etat(donnees, 3, coordinations, jeton, status=429, attente=attente)
        etat.alerte = _("Trop de demandes depuis votre connexion")
        etat.detail = _("Plusieurs demandes ont été envoyées en peu de temps. Votre saisie est conservée : réessayez dans %(minutes)s minutes.") % {"minutes": -(-attente // 60)}
        return etat

    envoi = {
        **{nom: valeurs[nom] for nom in ("nom", "sigle", "type_acte", "num_acte", "ville_siege", "adresse_siege", "coordination", "antenne", "nom_responsable", "mail")},
        "telephone": "+243" + valeurs["telephone"],
        "charte_acceptee": "true",
        "ouvert_le": ouvert_le,
        "site_web": "",
    }
    ouverts = []
    fichiers = {}
    a_effacer = [info["id"] for info in donnees["pieces"].values()]  # capturé avant tout : le bloc finally les efface TOUTES
    try:
        for cle in PIECES:
            info = donnees["pieces"].get(cle)
            if info:
                flux = open(_chemin(info["id"]), "rb")
                ouverts.append(flux)
                fichiers[f"piece_{cle}"] = (info["nom"], flux, MIMES[info["type"]])
        try:
            reponse = api_client.post("adhesion/", envoi, fichiers, delai=settings.API_TIMEOUT_ADHESION)
        except ApiInactif:
            site_api.signaler_inactif()
            return _exemple()
        except ApiSuspendu:
            return _apres_echec(session, donnees, coordinations, jeton, _suspendu())
        except ApiIndisponible:
            return _apres_echec(session, donnees, coordinations, jeton, _indisponible())
        except ApiErreur as exc:
            return _erreur_api(session, donnees, coordinations, jeton, exc)
    except OSError:
        logger.warning("Adhésion : une pièce déposée est illisible")
        return _apres_echec(session, donnees, coordinations, jeton, _indisponible())
    finally:
        # Les pièces ne restent JAMAIS sur le serveur du site : succès, refus, panne ou erreur imprévue
        for flux in ouverts:
            try:
                flux.close()
            except OSError:
                logger.warning("Adhésion : une pièce n'a pas pu être fermée")
        for identifiant in a_effacer:
            _effacer(identifiant)
        donnees["pieces"] = {}
        _sauver(session, donnees)

    reference = reponse.get("reference") if isinstance(reponse, dict) else None
    if isinstance(reponse, dict) and reponse.get("statut") == "recue" and isinstance(reference, str) and REFERENCE.match(reference):
        mail = valeurs.get("mail", "")
        session.pop(CLE_SESSION, None)
        return Etat(cas="envoye", reference=reference, mail=mail)
    logger.warning("Adhésion : réponse inattendue de l'API")
    return _apres_echec(session, donnees, coordinations, jeton, _indisponible())


def _apres_echec(session, donnees: dict, coordinations: list, jeton: str, etat: Etat) -> Etat:
    """Échec : les pièces sont déjà effacées ; le texte est gardé, le visiteur renvoie ses pièces à l'étape 2."""
    donnees["pieces"] = {}
    donnees["etape"] = 2
    donnees["atteint"] = max(donnees["atteint"], 2)
    _sauver(session, donnees)
    if etat.cas == "suspendu":
        return etat  # page sans formulaire, avec le message du verrou ; la saisie reste en session
    return _etat(donnees, 2, coordinations, jeton, pieces_effacees=True, status=etat.status, alerte=etat.alerte, detail=etat.detail)


def _messages(valeur) -> list[str]:
    liste = valeur if isinstance(valeur, list) else [valeur]
    return [m.strip()[:300] for m in liste if isinstance(m, str) and m.strip()]


def _erreur_api(session, donnees: dict, coordinations: list, jeton: str, exc: ApiErreur) -> Etat:
    """Traduit 400, 409, 413, 429 (et le reste) en un état d'affichage ; les pièces sont déjà effacées."""
    donnees["pieces"] = {}
    if exc.status in (400, 409):
        erreurs: dict = {}
        globales: list = []
        for nom, valeur in exc.champs.items():
            textes = _messages(valeur)
            if not textes:
                continue
            if nom in ETAPE_DU_CHAMP:
                erreurs[nom] = textes
            else:  # non_field_errors, ouvert_le, champ inconnu : message hors champ
                globales += textes
        if exc.status == 409 and "num_acte" in erreurs:
            erreurs["num_acte"] = [_("Ce numéro est déjà enregistré par une association membre. Vérifiez-le sur le récépissé ; si votre association est déjà membre, contactez votre coordination.")]
        if not erreurs and not globales:
            globales = [_("La demande n'a pas pu être validée. Vérifiez les champs et réessayez.")]
        # Les pièces sont effacées : on ne revient jamais plus loin que l'étape 2, où elles sont renvoyées
        etape = min([ETAPE_DU_CHAMP[nom] for nom in erreurs] + [2])
        donnees["etape"] = etape
        donnees["atteint"] = max(donnees["atteint"], etape)
        etat = _etat(
            donnees, etape, coordinations, jeton,
            erreurs={c: m for c, m in erreurs.items() if not c.startswith("piece_") and c not in ("pieces", "charte_acceptee")},
            globales=globales + erreurs.get("pieces", []) + erreurs.get("charte_acceptee", []),
            erreurs_pieces={c[len("piece_"):]: m[0] for c, m in erreurs.items() if c.startswith("piece_")},
            pieces_effacees=True, status=exc.status,
        )
        _sauver(session, donnees)
        return etat
    etat = _etat(donnees, 2, coordinations, jeton, pieces_effacees=True)
    donnees["etape"], donnees["atteint"] = 2, 2
    if exc.status == 413:
        etat.status = 413
        etat.alerte = _("Pièces trop volumineuses")
        etat.detail = _("L'ensemble des pièces dépasse 12 Mo. Renvoyez des fichiers plus légers.")
    elif exc.status == 429:
        etat.status = 429
        etat.attente = exc.retry_after
        etat.alerte = _("Trop de demandes envoyées")
        etat.detail = (
            _("Réessayez dans %(minutes)s minutes. Votre saisie est conservée.") % {"minutes": -(-exc.retry_after // 60)}
            if exc.retry_after else _("Réessayez un peu plus tard. Votre saisie est conservée.")
        )
    else:
        logger.warning("Adhésion : refus inattendu de l'API (%s)", exc.status)
        etat.status = 503
        etat.alerte = _("Service momentanément indisponible")
        etat.detail = _("Votre demande n'a pas été envoyée. Réessayez dans quelques minutes.")
    _sauver(session, donnees)
    return etat
