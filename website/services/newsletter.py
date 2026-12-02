"""Lettre d'information (S-17), collecte seulement : un service testable, appelé par les vues `pages.views_newsletter`.

Le site ne garde rien : l'adresse e-mail part à l'API (`POST site/newsletter/`) qui l'enregistre. Aucun envoi de lettre ici.

Ordre des contrôles d'une inscription : mode exemple et verrou F-07, champ piège (même réponse qu'un succès), jeton
d'ouverture signé, champs (e-mail, consentement), limite par adresse IP (compteur local) puis, au-delà, captcha local
obligatoire, enfin l'API.

Confidentialité : ni l'adresse e-mail, ni l'adresse IP, ni le jeton de désinscription ne sont journalisés. La réponse de
l'API est la même que l'adresse soit nouvelle, déjà inscrite ou désinscrite : le site affiche donc toujours le même accusé.
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field

from django.conf import settings
from django.core import signing
from django.utils.translation import get_language
from django.utils.translation import gettext as _

from . import api_client, captcha, limites, site_api
from .api_client import ApiErreur, ApiInactif, ApiIndisponible, ApiSuspendu

logger = logging.getLogger(__name__)

SEL_JETON = "fenamo.newsletter.ouverture"
VALIDITE_JETON = 23 * 3600  # l'API refuse un formulaire ouvert depuis plus de 24 h
SOURCES = ("article", "communique")
MAIL = re.compile(r"^[^@\s<>\"',;]+@[^@\s<>\"',;]+\.[^@\s<>\"',;]{2,}$")
MAIL_MAX = 254
JETON_VALIDE = re.compile(r"^[A-Za-z0-9_.:=-]{8,300}$")  # forme d'un jeton de désinscription (signature incluse)
LANGUES = ("fr", "ln", "sw", "lua", "kg")
CHAMPS = ("mail", "consentement")


@dataclass
class Etat:
    """`cas` : formulaire | envoye | exemple | suspendu | indisponible."""

    cas: str = "formulaire"
    status: int = 200
    source: str = "article"
    valeurs: dict = field(default_factory=dict)
    erreurs: dict = field(default_factory=dict)
    globales: list = field(default_factory=list)
    alerte: str = ""
    detail: str = ""
    jeton: str = ""
    attente: int | None = None
    captcha: dict | None = None
    captcha_erreur: bool = False
    message_verrou: str = ""


@dataclass
class EtatDesinscription:
    """`cas` : bouton | fait | invalide | indisponible | exemple | suspendu."""

    cas: str = "bouton"
    status: int = 200
    jeton: str = ""
    attente: int | None = None


def source_valide(valeur) -> str:
    return valeur if valeur in SOURCES else "article"


def jeton_ouverture() -> str:
    return signing.TimestampSigner(salt=SEL_JETON).sign(str(int(time.time())))


def lire_jeton(jeton) -> int | None:
    try:
        return int(signing.TimestampSigner(salt=SEL_JETON).unsign(jeton or "", max_age=VALIDITE_JETON))
    except (signing.BadSignature, ValueError, TypeError):
        return None


def _hors_service(etat: Etat) -> Etat | None:
    if site_api.config()["statique"]:
        etat.cas = "exemple"  # mode exemple (F-67) : aucun formulaire, l'API n'est jamais appelée
        return etat
    if api_client.etat_service() == "suspendu":
        etat.cas, etat.status = "suspendu", 503
        etat.alerte = _("Service momentanément indisponible")
        etat.detail = _("L'inscription à la lettre d'information est suspendue pour le moment.")
        etat.message_verrou = api_client.message_verrou()
        return etat
    return None


def afficher(source: str = "article") -> Etat:
    etat = Etat(source=source_valide(source))
    return _hors_service(etat) or _neuf(etat)


def _neuf(etat: Etat) -> Etat:
    etat.jeton = jeton_ouverture()
    return etat


def _indisponible(etat: Etat) -> Etat:
    etat.cas, etat.status = "formulaire", 503
    etat.alerte = _("Service momentanément indisponible")
    etat.detail = _("Votre inscription n'a pas été enregistrée. Réessayez dans quelques minutes.")
    return etat


def _epreuve(etat: Etat, ip: str, erreur: bool = False) -> Etat:
    try:
        nouvelle = captcha.nouveau(ip)
    except captcha.CaptchaBloque as exc:
        return _bloque(etat, exc.attente)
    etat.captcha = {"jeton": nouvelle["jeton"], "image": nouvelle["image"]}  # jamais la réponse
    etat.captcha_erreur = erreur
    return etat


def _bloque(etat: Etat, attente: int | None) -> Etat:
    etat.status, etat.attente, etat.captcha = 429, attente, None
    etat.alerte = _("Trop d'essais depuis votre connexion")
    etat.detail = (_("Réessayez dans %(minutes)s minutes.") % {"minutes": -(-attente // 60)}) if attente else _("Réessayez un peu plus tard.")
    return etat


def nouvelle_epreuve(ip: str) -> Etat:
    """Fragment « Autre image »."""
    return _epreuve(Etat(), ip)


def traiter(post, ip: str) -> Etat:
    source = source_valide(post.get("source"))
    etat = Etat(source=source)
    hors = _hors_service(etat)
    if hors:
        return hors

    mail = post.get("mail", "")
    mail = mail.strip() if isinstance(mail, str) else ""
    consent = post.get("consentement") in ("oui", "on", "true")
    jeton = post.get("ouverture", "")
    jeton = jeton if isinstance(jeton, str) else ""
    etat.valeurs = {"mail": mail[:MAIL_MAX], "consentement": consent}
    etat.jeton = jeton if lire_jeton(jeton) is not None else jeton_ouverture()

    if post.get("site_web"):
        logger.info("Lettre d'information : champ piège rempli")
        return Etat(cas="envoye", source=source)  # même accusé qu'un succès : le robot ne sait pas qu'il est détecté

    ouvert_le = lire_jeton(jeton)
    if ouvert_le is None:
        etat.status = 400
        etat.alerte = _("Le formulaire est resté ouvert trop longtemps")
        etat.detail = _("Patientez un instant puis envoyez de nouveau votre inscription.")
        return etat

    if not mail:
        etat.erreurs["mail"] = [_("Saisissez votre adresse e-mail.")]
    elif len(mail) > MAIL_MAX or not MAIL.match(mail):
        etat.erreurs["mail"] = [_("Cette adresse e-mail ne semble pas valide.")]
    if not consent:
        etat.erreurs["consentement"] = [_("Cochez la case pour accepter de recevoir la lettre d'information.")]
    if etat.erreurs:
        etat.status = 400
        return etat

    passages, attente = limites.compter(ip, "newsletter", settings.NEWSLETTER_LIMITE_FENETRE)
    if passages > settings.NEWSLETTER_LIMITE_IP:
        if not post.get("captcha_jeton"):
            return _epreuve(etat, ip)
        try:
            juste = captcha.verifier(post.get("captcha_jeton", ""), post.get("captcha", ""), ip)
        except captcha.CaptchaBloque as exc:
            return _bloque(etat, exc.attente)
        if not juste:
            return _epreuve(etat, ip, erreur=True)

    langue = (get_language() or "fr")[:3]
    donnees = {"mail": mail, "consentement": "true", "langue": langue if langue in LANGUES else "fr",
               "source": source, "ouvert_le": ouvert_le, "site_web": ""}
    try:
        reponse = api_client.post("newsletter/", donnees)
    except ApiInactif:
        site_api.signaler_inactif()
        etat.cas = "exemple"
        return etat
    except ApiSuspendu:
        return _hors_service(etat) or _indisponible(etat)
    except ApiIndisponible:
        return _indisponible(etat)
    except ApiErreur as exc:
        return _erreur_api(etat, exc)
    if isinstance(reponse, dict) and reponse.get("statut") == "recu":
        return Etat(cas="envoye", source=source)
    logger.warning("Lettre d'information : réponse inattendue de l'API")
    return _indisponible(etat)


def _messages(valeur) -> list[str]:
    liste = valeur if isinstance(valeur, list) else [valeur]
    return [m.strip()[:300] for m in liste if isinstance(m, str) and m.strip()]


def _erreur_api(etat: Etat, exc: ApiErreur) -> Etat:
    if exc.status == 400:
        etat.status = 400
        for nom, valeur in exc.champs.items():
            textes = _messages(valeur)
            if not textes:
                continue
            if nom in CHAMPS:
                etat.erreurs[nom] = textes
            else:
                etat.globales += textes
        if not etat.erreurs and not etat.globales:
            etat.globales = [_("L'inscription n'a pas pu être validée. Vérifiez les champs et réessayez.")]
        return etat
    if exc.status == 429:
        etat.status, etat.attente = 429, exc.retry_after
        etat.alerte = _("Trop d'inscriptions en ce moment")
        etat.detail = (_("Réessayez dans %(minutes)s minutes.") % {"minutes": -(-exc.retry_after // 60)}) if exc.retry_after else _("Réessayez un peu plus tard.")
        return etat
    logger.warning("Lettre d'information : refus inattendu de l'API (%s)", exc.status)
    return _indisponible(etat)


# ---------- Désinscription ----------

def afficher_desinscription(jeton: str) -> EtatDesinscription:
    """GET : seulement un bouton. Rien n'est modifié, rien n'est appelé (un lien ouvert par un antivirus ne désinscrit personne)."""
    if not JETON_VALIDE.match(jeton or ""):
        return EtatDesinscription(cas="invalide", status=200)
    if site_api.config()["statique"]:
        return EtatDesinscription(cas="exemple")
    if api_client.etat_service() == "suspendu":
        return EtatDesinscription(cas="suspendu")
    return EtatDesinscription(jeton=jeton)


def desinscrire(jeton: str, ip: str = "") -> EtatDesinscription:
    """POST (CSRF) : appelle l'API. La page rend le même accusé quel que soit le cas côté API.

    Limite par adresse IP AVANT l'appel : au-delà, 429 sans toucher à l'API (un jeton ne se devine pas par essais répétés)."""
    etat = afficher_desinscription(jeton)
    if etat.cas != "bouton":
        return etat
    passages, attente = limites.compter(ip, "newsletter-desinscription", settings.FORMULAIRES_LIMITE_FENETRE)
    if passages > settings.NEWSLETTER_DESINSCRIPTION_LIMITE_IP:
        return EtatDesinscription(cas="indisponible", status=429, jeton=jeton, attente=attente)
    try:
        reponse = api_client.post("newsletter/desinscription/", {"jeton": jeton})
    except ApiInactif:
        site_api.signaler_inactif()
        return EtatDesinscription(cas="exemple")
    except ApiSuspendu:
        return EtatDesinscription(cas="suspendu")
    except ApiIndisponible:
        return EtatDesinscription(cas="indisponible", status=503, jeton=jeton)
    except ApiErreur as exc:
        if exc.status == 400:
            return EtatDesinscription(cas="invalide")
        if exc.status == 429:
            return EtatDesinscription(cas="indisponible", status=429, jeton=jeton, attente=exc.retry_after)
        logger.warning("Désinscription : refus inattendu de l'API (%s)", exc.status)
        return EtatDesinscription(cas="indisponible", status=503, jeton=jeton)
    if isinstance(reponse, dict) and reponse.get("statut") == "desinscrit":
        return EtatDesinscription(cas="fait")
    logger.warning("Désinscription : réponse inattendue de l'API")
    return EtatDesinscription(cas="indisponible", status=503, jeton=jeton)
