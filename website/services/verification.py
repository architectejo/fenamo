"""Vérification publique (S-03) : un service testable, appelé par les vues `pages.views_verification`.

Règles :
- le site n'affiche QUE les champs du § 10.2 du cahier des charges : chaque réponse de l'API passe par une liste blanche
  explicite (`_membre`, `_engin`) ; tout autre champ reçu est ignoré, même si l'API en renvoie ;
- jamais de cache, jamais de repli : un résultat périmé ne doit pas être montré (`api_client.get` sans `ttl`) ;
- verdict « non valide » : le numéro saisi seul, aucun autre détail ; 404 de l'API : « inconnu » ;
- limite de 20 vérifications par heure et par adresse IP (compteur atomique, empreinte de l'IP), puis captcha local
  à usage unique ; l'image du captcha ne contient pas la réponse en texte ;
- jamais d'appel à l'API en mode exemple (le jeu d'exemple ne connaît ni membre ni engin) ;
- aucune valeur saisie n'est journalisée.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime

from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext_lazy

from . import api_client, captcha, limites, site_api
from .api_client import ApiErreur, ApiInactif, ApiIndisponible, ApiSuspendu

logger = logging.getLogger(__name__)

SAISIE_VALIDE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")  # même motif que les routes de l'API
ANCIEN_MEMBRE = re.compile(r"^MBR\d{7}$")
MEMBRE_TOLERANT = re.compile(r"^(?P<code>[A-Z]{1,3}(?:-[A-Z])?)[/-]?(?P<numero>\d{1,7})$")  # le texte commence par une lettre
SOUS_CODE = re.compile(r"^([A-Z]{1,3})[\s-]+([A-Z])(?=[\s/-]*\d)")  # même règle que l'application (code, séparateur, lettre de sous-code, chiffre)
NOUVEAU_MEMBRE =re.compile(r"^([A-Z0-9-]{1,5})/(\d{1,7})$")  # identifiant F-20 : <code de coordination>/<7 chiffres>
LONGUEUR_JETON_MIN = 16  # un jeton QR a 16 caractères au moins ; un numéro d'engin FENAMO est plus court
PHOTO = re.compile(r"^data:image/webp;base64,[A-Za-z0-9+/]{1,24000}={0,2}$")

QUALITES = {
    "motard": gettext_lazy("Conducteur"),
    "proprietaire": gettext_lazy("Propriétaire"),
    "motard_proprietaire": gettext_lazy("Conducteur et propriétaire"),
}
TYPES_ENGIN = {
    "moto": gettext_lazy("Moto (deux roues)"),
    "tricycle": gettext_lazy("Tricycle"),
}


@dataclass
class Etat:
    """Ce que le gabarit affiche. `cas` : saisie | actif | renouveler | non_valide | inconnu | captcha | bloque | indisponible | suspendu | exemple."""

    cas: str = "saisie"
    status: int = 200
    objet: str = ""  # membre | engin
    numero: str = ""  # numéro saisi (jamais le jeton d'un QR)
    donnees: dict = field(default_factory=dict)
    consulte_le: datetime | None = None
    captcha: dict | None = None  # {"jeton", "image"}
    captcha_erreur: bool = False
    attente: int | None = None  # cas "bloque" : secondes avant un nouvel essai
    message_verrou: str = ""
    par_jeton: bool = False

    @property
    def attente_minutes(self) -> int:
        return max(1, -(-(self.attente or 0) // 60))


# ---------- Valeurs saisies ----------

def normaliser(brut, par_jeton: bool = False) -> str:
    """Saisie sans espace ; un numéro est mis en majuscules (« mbr 0004127 » -> « MBR0004127 », « 00147 kn-e » -> « 00147KN-E »).

    Un jeton de QR (16 caractères ou plus) garde sa casse : c'est un code aléatoire, sensible aux majuscules.
    """
    if not isinstance(brut, str):
        return ""
    texte = "".join(brut.split())[:64]
    if par_jeton or len(texte) >= LONGUEUR_JETON_MIN:
        return texte  # jeton : casse gardée, jamais pris pour un membre (aucun identifiant de membre n'a 16 caractères)
    return normaliser_membre(brut[:64]) or texte.upper()  # brut (avec ses espaces) : « kn e 19 » se distingue de « kne19 »


def normaliser_membre(texte: str) -> str | None:
    """Même règle que `normaliser_identifiant` de l'application : forme canonique d'un identifiant de membre, ou None.

    Les règles historiques d'abord (MBR+7 chiffres ; <code>/<1 à 7 chiffres>), puis la règle tolérante
    (« bu19 », « bu-0000019 », « kn-e-19 », « mbr67 »). Un numéro d'engin (« 001KN-E ») ou 8 chiffres : None."""
    texte = SOUS_CODE.sub(r"\1-\2", str(texte or "").strip().upper())  # « kn e 19 » : sous-code séparé par un espace ou un tiret
    texte = "".join(texte.split())
    if ANCIEN_MEMBRE.match(texte):
        return texte
    trouve = NOUVEAU_MEMBRE.match(texte)
    if trouve:
        return f"{trouve.group(1)}/{trouve.group(2).zfill(7)}"
    trouve = MEMBRE_TOLERANT.match(texte)
    if trouve:
        numero = trouve.group("numero").zfill(7)
        return f"MBR{numero}" if trouve.group("code") == "MBR" else f"{trouve.group('code')}/{numero}"
    return None


def est_membre(valeur: str) -> bool:
    """Vrai pour MBR+chiffres ou pour le nouvel identifiant <code>/<7 chiffres> (jamais pour un numéro d'engin « 001KN-E »)."""
    return bool(ANCIEN_MEMBRE.match(valeur) or NOUVEAU_MEMBRE.match(valeur))


def _chemin(objet: str, valeur: str) -> str:
    """Chemin de l'API : verifier/membre/<code>/<numero>/ pour le nouvel identifiant, verifier/<objet>/<valeur>/ sinon."""
    trouve = NOUVEAU_MEMBRE.match(valeur) if objet == "membre" else None
    return f"verifier/membre/{trouve.group(1)}/{trouve.group(2)}/" if trouve else f"verifier/{objet}/{valeur}/"


# ---------- Liste blanche des champs (§ 10.2) ----------

def _txt(valeur, maxi: int = 200) -> str:
    return " ".join(valeur.split())[:maxi] if isinstance(valeur, str) else ""


def _date(valeur) -> date | None:
    return site_api.jour(valeur)


def _photo(valeur) -> str | None:
    return valeur if isinstance(valeur, str) and PHOTO.match(valeur) else None


def _membre(d: dict) -> dict:
    """Membre : photo, nom, identifiant (nouveau format ou ancien MBR), qualité, association membre, coordination, antenne, parking, état, validité."""
    qualite = _txt(d.get("qualite"), 60)
    nom = _txt(d.get("nom"))
    initiales = "".join(m[0] for m in nom.split()[:2]).upper()
    return {
        "photo": _photo(d.get("photo")),
        "initiales": initiales,
        "nom": nom,
        "identifiant": _txt(d.get("identifiant"), 24),
        "qualite": str(QUALITES.get(qualite, qualite.capitalize())),
        "association": _txt(d.get("association")),
        "coordination": _txt(d.get("coordination")),
        "antenne": _txt(d.get("antenne")),
        "parking": _txt(d.get("parking")),
        "etat": _txt(d.get("etat"), 20),
        "validite": _date(d.get("validite_carte")),
    }


def _engin(d: dict) -> dict:
    """Engin : numéro, type, marque, couleur, plaque, propriétaire, motard, état, validité de l'identification."""
    genre = _txt(d.get("type"), 40)
    return {
        "numero": _txt(d.get("numero"), 24),
        "type": str(TYPES_ENGIN.get(genre, genre.capitalize())),
        "marque": _txt(d.get("marque")),
        "couleur": _txt(d.get("couleur")),
        "plaque": _txt(d.get("plaque"), 30),
        "proprietaire": _txt(d.get("proprietaire")),
        "motard": _txt(d.get("motard")),
        "etat": _txt(d.get("etat"), 20),
        "validite": _date(d.get("validite_identification")),
    }


def _instant(brut) -> datetime:
    instant = site_api._instant(brut.get("consulte_le")) if isinstance(brut, dict) else None
    return instant if instant is not None and timezone.is_aware(instant) else timezone.now()


def analyser(brut, objet: str, numero: str, par_jeton: bool) -> Etat | None:
    """Réponse 200 de l'API -> état à afficher ; None si la réponse n'a pas la forme du contrat."""
    if not isinstance(brut, dict):
        return None
    vu_a = _instant(brut)
    resultat = brut.get("resultat")
    # L'objet vient de la requête faite, pas de la réponse
    base = {"objet": objet, "consulte_le": vu_a, "par_jeton": par_jeton}
    if resultat == "non_valide":
        # Un dossier supprimé ou une carte non valide : le numéro saisi seul, aucun autre champ n'est lu
        return Etat(cas="non_valide", numero="" if par_jeton else numero, **base)
    if resultat != "trouve" or not isinstance(brut.get("donnees"), dict):
        return None
    donnees = _membre(brut["donnees"]) if objet == "membre" else _engin(brut["donnees"])
    cas = {"actif": "actif", "a_renouveler": "renouveler"}.get(donnees["etat"])
    if cas is None:
        # État inattendu : par prudence, « non valide » sans aucun détail
        return Etat(cas="non_valide", numero="" if par_jeton else numero, **base)
    return Etat(cas=cas, numero="" if par_jeton else numero, donnees=donnees, **base)


# ---------- Limite par adresse IP puis captcha ----------

def _bloque(numero: str, attente: int, par_jeton: bool) -> Etat:
    return Etat(cas="bloque", status=429, numero=numero, attente=attente, par_jeton=par_jeton)


def _epreuve(etat: Etat, numero: str, ip: str, erreur: bool = False) -> Etat:
    """Remplace l'état par une épreuve de captcha neuve ; le numéro saisi est gardé. Adresse bloquée : état « bloque »."""
    try:
        nouvelle = captcha.nouveau(ip)
    except captcha.CaptchaBloque as exc:
        return _bloque(numero, exc.attente, etat.par_jeton)
    etat.cas = "captcha"
    etat.numero = numero
    etat.captcha = {"jeton": nouvelle["jeton"], "image": nouvelle["image"]}  # jamais la réponse
    etat.captcha_erreur = erreur
    return etat


# ---------- Cas sans consultation ----------

def exemple() -> Etat:
    return Etat(cas="exemple")


def suspendu() -> Etat:
    return Etat(cas="suspendu", status=503, message_verrou=api_client.message_verrou())


def indisponible(numero: str = "") -> Etat:
    return Etat(cas="indisponible", status=503, numero=numero)


def accueil() -> Etat:
    """GET sans numéro : page de saisie (ou page sans formulaire en mode exemple et pendant le verrou F-07)."""
    if site_api.config()["statique"]:
        return exemple()
    if api_client.etat_service() == "suspendu":
        return suspendu()
    return Etat()


# ---------- Consultation ----------

def _candidats(valeur: str, par_jeton: bool) -> tuple[str, ...]:
    if par_jeton:
        return ("membre", "engin")  # un jeton QR peut être celui d'un membre ou d'un engin
    if est_membre(valeur):
        return ("membre",)
    return ("engin",)


def verifier(valeur, ip: str, par_jeton: bool = False, jeton_captcha: str = "", saisie_captcha: str = "",
             autre_image: bool = False) -> Etat:
    """Vérifie un numéro (ou le jeton d'un QR). Compte une vérification pour `ip` ; au-delà de la limite, le captcha est exigé."""
    if site_api.config()["statique"]:
        return exemple()  # mode exemple : l'API n'est jamais appelée
    if api_client.etat_service() == "suspendu":
        return suspendu()
    valeur = normaliser(valeur, par_jeton)
    if not valeur:
        return Etat()
    numero = "" if par_jeton else valeur

    passages, _attente = limites.compter(ip, "verification", settings.VERIFICATION_LIMITE_FENETRE)
    if passages > settings.VERIFICATION_LIMITE_IP:
        base = Etat(par_jeton=par_jeton)
        if autre_image or not jeton_captcha:
            return _epreuve(base, numero, ip)
        try:
            juste = captcha.verifier(jeton_captcha, saisie_captcha, ip)
        except captcha.CaptchaBloque as exc:
            return _bloque(numero, exc.attente, par_jeton)
        if not juste:
            return _epreuve(base, numero, ip, erreur=True)

    if not (SAISIE_VALIDE.match(valeur) or NOUVEAU_MEMBRE.match(valeur)):
        # Caractères que l'API ne peut pas porter dans une adresse : aucun numéro ne ressemble à cela
        return Etat(cas="inconnu", numero=numero, consulte_le=timezone.now(), par_jeton=par_jeton)
    for objet in _candidats(valeur, par_jeton):
        try:
            brut = api_client.get(_chemin(objet, valeur)).donnees
        except ApiErreur as exc:
            if exc.status == 404:
                continue
            logger.warning("Vérification : refus inattendu de l'API (%s)", exc.status)
            return indisponible(numero)
        except ApiInactif:
            site_api.signaler_inactif()
            return exemple()
        except ApiSuspendu:
            return suspendu()
        except ApiIndisponible:
            return indisponible(numero)
        etat = analyser(brut, objet, numero, par_jeton)
        if etat is None:
            logger.warning("Vérification : réponse de l'API hors contrat")
            return indisponible(numero)
        return etat
    return Etat(cas="inconnu", numero=numero, consulte_le=timezone.now(), par_jeton=par_jeton)
