"""Suivi d'une demande d'adhésion (S-05) : référence + e-mail, en POST seulement (jamais dans l'adresse).

- limite par adresse IP, champ piège, CSRF (vue) ; l'API limite aussi par référence (429) ;
- 404 de l'API : un seul message pour « référence inconnue » et « e-mail non concordant » ;
- aucune donnée interne : l'API ne renvoie ni nom de validateur ni note interne, et le site ne lit que la liste blanche
  {reference, etat, niveau, motif, mise_a_jour, paiement_recu} ;
- le motif d'un renvoi est du texte brut, échappé par le gabarit (`white-space: pre-line`) ;
- mode exemple et verrou F-07 : formulaire indisponible, l'API n'est pas appelée.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from django.conf import settings
from django.utils.translation import gettext as _

from . import api_client, champs, limites, site_api
from .api_client import ApiErreur, ApiInactif, ApiIndisponible, ApiSuspendu

logger = logging.getLogger(__name__)

REFERENCE = re.compile(r"^ADH-[A-Z0-9]{4,24}$")
ETATS = ("recue", "en_verification", "renvoyee", "acceptee")
NIVEAUX = ("antenne", "coordination", "national")


@dataclass
class Etat:
    """`cas` : formulaire | resultat | exemple | suspendu | indisponible."""

    cas: str = "formulaire"
    status: int = 200
    valeurs: dict = field(default_factory=dict)
    erreurs: dict = field(default_factory=dict)
    alerte: str = ""
    detail: str = ""
    attente: int | None = None
    message_verrou: str = ""
    demande: dict = field(default_factory=dict)  # résultat prêt à afficher


def normaliser_reference(brut) -> str:
    return "".join(brut.split()).upper()[:30] if isinstance(brut, str) else ""


def afficher() -> Etat:
    hors = _hors_service()
    return hors or Etat()


def _hors_service() -> Etat | None:
    if site_api.config()["statique"]:
        return Etat(
            cas="exemple", alerte=_("Formulaire indisponible"),
            detail=_("Le site montre des données d'exemple : le suivi des demandes n'est pas encore ouvert. Écrivez à la FENAMO-RDC pour connaître l'état d'une demande."),
        )
    if api_client.etat_service() == "suspendu":
        return Etat(
            cas="suspendu", status=503, alerte=_("Service momentanément indisponible"),
            detail=_("Le service est suspendu pour le moment. Le suivi des demandes reprendra à la réouverture de la plateforme."),
            message_verrou=api_client.message_verrou(),
        )
    return None


# ---------- Circuit d'une demande ----------

def _circuit(etat: str, niveau: str) -> list[dict]:
    """Trois étapes : Reçue, vérification (antenne ou coordination), comité national. `classe` : fait | courant | renvoi | (vide)."""
    verification = _("Antenne") if niveau == "antenne" else _("Coordination")
    libelles = [_("Reçue"), verification, _("Comité national")]
    # position de l'étape en cours (0, 1 ou 2) ; None quand tout est fait
    if etat == "acceptee":
        courant = None
    elif etat == "recue":
        courant = 0
    elif niveau == "national":
        courant = 2
    else:
        courant = 1
    classes = []
    for i in range(3):
        if courant is None or i < courant:
            classes.append("fait")
        elif i == courant:
            classes.append("renvoi" if etat == "renvoyee" else "courant")
        else:
            classes.append("")
    textes = {"fait": _("terminée"), "courant": _("en cours"), "renvoi": _("renvoyée"), "": _("à venir")}
    return [{"libelle": libelles[i], "classe": classes[i], "quand": textes[classes[i]]} for i in range(3)]


def _titre(etat: str, niveau: str) -> str:
    if etat == "acceptee":
        return _("Demande acceptée")
    if etat == "renvoyee":
        return _("Demande à compléter")
    if etat == "recue":
        return _("Demande reçue")
    return {
        "antenne": _("En vérification à l'antenne"),
        "coordination": _("En vérification à la coordination"),
        "national": _("En décision au comité national"),
    }.get(niveau, _("En vérification"))


def _consigne(etat: str, niveau: str) -> str:
    if etat == "acceptee":
        return _("Votre association est association membre de la FENAMO-RDC. Sa coordination vous contacte pour identifier vos membres et leurs engins.")
    if etat == "recue":
        return _("Votre demande est bien arrivée. Elle va être transmise à l'antenne pour vérification des pièces.")
    if niveau == "national":
        return _("La coordination a validé vos pièces. Le comité national prend la décision finale.")
    if niveau == "antenne":
        return _("L'antenne vérifie les pièces de l'article 9. Vous recevrez sa décision par e-mail.")
    return _("La coordination vérifie les pièces de l'article 9. Vous recevrez sa décision par e-mail.")


def analyser(brut) -> dict | None:
    """Réponse 200 de l'API -> demande prête à afficher (liste blanche) ; None si hors contrat."""
    if not isinstance(brut, dict) or brut.get("etat") not in ETATS:
        return None
    etat = brut["etat"]
    niveau = brut.get("niveau") if brut.get("niveau") in NIVEAUX else ""
    reference = brut.get("reference") if isinstance(brut.get("reference"), str) and REFERENCE.match(brut["reference"]) else ""
    motif = champs.texte(brut.get("motif"), 2000) if etat == "renvoyee" else ""
    return {
        "reference": reference,
        "etat": etat,
        "niveau": niveau,
        "titre": _titre(etat, niveau),
        "consigne": _consigne(etat, niveau),
        "circuit": _circuit(etat, niveau),
        "motif": motif,
        "mise_a_jour": site_api._instant(brut.get("mise_a_jour")),
        "paiement_recu": brut.get("paiement_recu") is True,
        "niveau_libelle": {"antenne": _("l'antenne"), "coordination": _("la coordination"), "national": _("le comité national")}.get(niveau, ""),
    }


# ---------- Traitement ----------

def traiter(post, ip: str) -> Etat:
    hors = _hors_service()
    if hors:
        return hors
    reference = normaliser_reference(post.get("reference", ""))
    mail = champs.texte(post.get("mail", ""), 254)
    etat = Etat(valeurs={"reference": reference, "mail": mail})

    if post.get("site_web"):
        logger.info("Suivi : champ piège rempli")
        return _introuvable(etat)  # même réponse qu'un numéro inconnu : le robot ne sait pas qu'il est détecté

    if not REFERENCE.match(reference):
        etat.status = 400
        etat.erreurs["reference"] = [_("Référence invalide : ADH- puis 10 caractères, sans 0, O, 1 ni I.")]
    if not champs.mail_valide(mail, 254):
        etat.status = 400
        etat.erreurs["mail"] = [_("Adresse e-mail invalide.")]
    if etat.erreurs:
        return etat

    passages, attente = limites.compter(ip, "suivi", settings.FORMULAIRES_LIMITE_FENETRE)
    if passages > settings.SUIVI_LIMITE_IP:
        return _limite(etat, attente)

    try:
        reponse = api_client.post("adhesion/suivi/", {"reference": reference, "mail": mail})
    except ApiInactif:
        site_api.signaler_inactif()
        return _hors_service() or etat
    except ApiSuspendu:
        return _hors_service() or _indisponible(etat)
    except ApiIndisponible:
        return _indisponible(etat)
    except ApiErreur as exc:
        if exc.status == 404:
            return _introuvable(etat)
        if exc.status == 429:
            return _limite(etat, exc.retry_after)
        if exc.status == 400:
            etat.status = 400
            for nom, valeur in exc.champs.items():
                textes = [m.strip()[:300] for m in (valeur if isinstance(valeur, list) else [valeur]) if isinstance(m, str) and m.strip()]
                cle = {"mail": "mail", "reference": "reference"}.get(nom)
                if textes and cle:
                    etat.erreurs[cle] = textes
            if not etat.erreurs:
                etat.erreurs["reference"] = [_("La référence ou l'e-mail n'est pas valide.")]
            return etat
        logger.warning("Suivi : refus inattendu de l'API (%s)", exc.status)
        return _indisponible(etat)
    demande = analyser(reponse)
    if demande is None:
        logger.warning("Suivi : réponse de l'API hors contrat")
        return _indisponible(etat)
    demande["reference"] = demande["reference"] or reference
    etat.cas, etat.demande = "resultat", demande
    return etat


def _introuvable(etat: Etat) -> Etat:
    etat.cas = "formulaire"
    etat.alerte = _("Aucune demande ne correspond")
    etat.detail = _("Vérifiez la référence (ADH- puis 10 caractères, sans 0, O, 1 ni I) et l'e-mail donné lors du dépôt.")
    return etat


def _limite(etat: Etat, attente: int | None) -> Etat:
    etat.status = 429
    etat.attente = attente
    etat.alerte = _("Trop de consultations")
    etat.detail = (
        _("Réessayez dans %(minutes)s minutes.") % {"minutes": -(-attente // 60)} if attente else _("Réessayez un peu plus tard.")
    )
    return etat


def _indisponible(etat: Etat) -> Etat:
    etat.cas = "indisponible"
    etat.status = 503
    etat.alerte = _("Service momentanément indisponible")
    etat.detail = _("Le suivi ne répond pas pour le moment. Vos saisies sont conservées : réessayez dans quelques minutes.")
    return etat
