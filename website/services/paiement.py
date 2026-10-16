"""Paiement des frais d'adhésion (S-06) : mobile money via l'API, jamais depuis le navigateur.

- le paiement n'est proposé que si la configuration de l'API l'active (`paiement_en_ligne`, F-65) ET fixe des frais
  (F-66) ; le montant affiché est lu dans `config/frais` (le serveur recalcule de toute façon le montant réel et le site
  n'en envoie aucun) ;
- le site ne confirme jamais un paiement : il lance la demande (POST), puis interroge l'API (GET `paiement/<ref>/`) à
  chaque affichage de la page d'attente (sondage de 10 s côté navigateur sur NOTRE adresse, jamais vers FlexPaie) ;
- états : attente, réussi, échoué (échoué ou expiré), fermé (F-65 éteint), indisponible (fournisseur, tarif, panne),
  suspendu (verrou F-07), exemple (aucun appel).
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from django.conf import settings
from django.utils.translation import gettext as _

from . import api_client, champs, limites, site_api
from .api_client import ApiErreur, ApiInactif, ApiIndisponible, ApiSuspendu
from .suivi import REFERENCE as REFERENCE_ADHESION, normaliser_reference

logger = logging.getLogger(__name__)

REFERENCE_PAIEMENT = re.compile(r"^PAY-[A-Z0-9]{4,32}$")
STATUTS_ATTENTE = ("initie", "en_attente")
STATUTS_ECHEC = ("echoue", "expire")


@dataclass
class Etat:
    """`cas` : formulaire | attente | reussi | echoue | ferme | exemple | suspendu | indisponible | introuvable | deja_paye | en_cours."""

    cas: str = "formulaire"
    status: int = 200
    valeurs: dict = field(default_factory=dict)
    erreurs: dict = field(default_factory=dict)
    alerte: str = ""
    detail: str = ""
    attente: int | None = None
    message_verrou: str = ""
    reference: str = ""  # PAY-…
    montant: int | None = None
    confirme_le: object = None
    verification_impossible: bool = False  # la page d'attente n'a pas pu interroger l'API cette fois


def _montant_config() -> int | None:
    frais = site_api.config().get("frais")
    return frais["total"] if frais else None


def _hors_service() -> Etat | None:
    """Mode exemple, verrou F-07, API absente, paiement éteint ou sans tarif : aucun formulaire."""
    config = site_api.config()
    if config["statique"]:
        return Etat(
            cas="exemple", alerte=_("Formulaire indisponible"),
            detail=_("Le site montre des données d'exemple : aucun paiement n'est possible. Rien n'est débité."),
        )
    if api_client.etat_service() == "suspendu":
        return Etat(
            cas="suspendu", status=503, alerte=_("Service momentanément indisponible"),
            detail=_("Le service est suspendu pour le moment. Aucun paiement n'est possible, rien n'est débité."),
            message_verrou=api_client.message_verrou(),
        )
    if not config["disponible"]:
        return _indisponible(Etat())
    if not config["paiement_en_ligne"]:
        return _ferme(Etat())
    if not config.get("frais"):
        return _ferme(Etat(), sans_tarif=True)
    return None


def _ferme(etat: Etat, sans_tarif: bool = False) -> Etat:
    etat.cas = "ferme"
    etat.alerte = _("Paiement en ligne fermé")
    etat.detail = (
        _("Le paiement en ligne n'est pas encore ouvert : les frais ne sont pas encore fixés. Renseignez-vous auprès de votre coordination.")
        if sans_tarif else
        _("La FENAMO-RDC n'accepte pas le paiement en ligne pour le moment. Payez les frais à votre coordination contre un reçu, puis apportez ce reçu à votre antenne.")
    )
    return etat


def _indisponible(etat: Etat, detail: str = "") -> Etat:
    etat.cas = "indisponible"
    etat.status = 503
    etat.alerte = _("Service de paiement momentanément indisponible")
    etat.detail = detail or _("Le paiement ne peut pas être lancé pour le moment. Aucun montant n'a été débité. Réessayez dans quelques minutes.")
    return etat


def afficher(valeurs: dict | None = None) -> Etat:
    hors = _hors_service()
    if hors:
        return hors
    etat = Etat(valeurs=valeurs or {})
    etat.montant = _montant_config()
    return etat


# ---------- Lancer un paiement ----------

def initier(post, ip: str) -> Etat:
    hors = _hors_service()
    if hors:
        return hors
    reference = normaliser_reference(post.get("reference", ""))
    mail = champs.texte(post.get("mail", ""), 254)
    chiffres = champs.telephone_rdc(post.get("telephone", ""))
    etat = Etat(
        valeurs={"reference": reference, "mail": mail, "telephone": champs.telephone_affiche(chiffres) if chiffres else champs.texte(post.get("telephone", ""), 30)},
        montant=_montant_config(),
    )
    if post.get("action") == "preremplir":
        return etat  # depuis une demande envoyée ou suivie : formulaire prérempli, rien n'est envoyé
    if not REFERENCE_ADHESION.match(reference):
        etat.erreurs["reference"] = [_("Référence invalide : ADH- puis 10 caractères, sans 0, O, 1 ni I.")]
    if not champs.mail_valide(mail, 254):
        etat.erreurs["mail"] = [_("Adresse e-mail invalide.")]
    if not chiffres:
        etat.erreurs["telephone"] = [_("Format attendu : 9 chiffres, par exemple 812 345 678.")]
    if etat.erreurs:
        etat.status = 400
        return etat
    passages, attente = limites.compter(ip, "paiement", settings.FORMULAIRES_LIMITE_FENETRE)
    if passages > settings.PAIEMENT_LIMITE_IP:
        return _limite(etat, attente)
    try:
        reponse = api_client.post("paiement/", {"reference_adhesion": reference, "mail": mail, "telephone": "+243" + chiffres})
    except ApiInactif:
        site_api.signaler_inactif()
        return _hors_service() or etat
    except ApiSuspendu:
        return _hors_service() or _indisponible(etat)
    except ApiIndisponible:
        return _indisponible(etat)
    except ApiErreur as exc:
        return _erreur_api(etat, exc)
    ref = reponse.get("reference") if isinstance(reponse, dict) else None
    if isinstance(reponse, dict) and reponse.get("statut") == "en_attente" and isinstance(ref, str) and REFERENCE_PAIEMENT.match(ref):
        etat.cas, etat.reference = "attente", ref
        montant = reponse.get("montant")
        etat.montant = montant if isinstance(montant, int) and not isinstance(montant, bool) else etat.montant
        return etat
    logger.warning("Paiement : réponse de l'API hors contrat")
    return _indisponible(etat)


def _limite(etat: Etat, attente: int | None) -> Etat:
    etat.status = 429
    etat.attente = attente
    etat.alerte = _("Trop de tentatives de paiement")
    etat.detail = (
        _("Réessayez dans %(minutes)s minutes. Aucun montant n'a été débité.") % {"minutes": -(-attente // 60)}
        if attente else _("Réessayez un peu plus tard. Aucun montant n'a été débité.")
    )
    return etat


def _erreur_api(etat: Etat, exc: ApiErreur) -> Etat:
    corps = exc.champs
    statut = corps.get("statut") if isinstance(corps.get("statut"), str) else ""
    if exc.status == 403 and statut == "paiement_inactif":
        api_client.purger_cache()  # la configuration change : elle est relue, le bouton disparaît
        return _ferme(etat)
    if exc.status == 409:
        etat.cas = "deja_paye" if statut == "deja_paye" else "en_cours"
        etat.status = 409
        etat.alerte = _("Frais déjà payés") if statut == "deja_paye" else _("Un paiement est déjà en cours")
        etat.detail = (
            _("Les frais de cette demande sont déjà payés. Suivez votre demande pour voir où elle en est.")
            if statut == "deja_paye" else
            _("Un paiement est en attente de confirmation sur votre téléphone. Confirmez-le, ou réessayez dans une heure.")
        )
        return etat
    if exc.status in (400, 422):
        etat.status = 400
        cartes = {"reference_adhesion": "reference", "reference": "reference", "mail": "mail", "telephone": "telephone"}
        for nom, valeur in corps.items():
            textes = [m.strip()[:300] for m in (valeur if isinstance(valeur, list) else [valeur]) if isinstance(m, str) and m.strip()]
            if textes and nom in cartes:
                etat.erreurs[cartes[nom]] = textes
        if not etat.erreurs:
            etat.erreurs["reference"] = [_("La demande de paiement n'a pas pu être validée. Vérifiez les champs.")]
        return etat
    if exc.status == 404:
        etat.alerte = _("Aucune demande ne correspond")
        etat.detail = _("Vérifiez la référence (ADH- puis 10 caractères) et l'e-mail donné lors du dépôt. Seules les demandes déposées sur ce site se paient en ligne.")
        return etat
    if exc.status == 429:
        return _limite(etat, exc.retry_after)
    if exc.status == 502 and statut == "fournisseur_indisponible":
        return _indisponible(etat, _("L'opérateur de paiement ne répond pas. Aucun montant n'a été débité. Réessayez plus tard, ou payez à votre coordination."))
    if exc.status == 503 and statut == "indisponible":
        return _ferme(etat, sans_tarif=True)
    logger.warning("Paiement : refus inattendu de l'API (%s)", exc.status)
    return _indisponible(etat)


# ---------- Suivre un paiement lancé ----------

def suivre(reference: str) -> Etat:
    """État d'un paiement lancé. Le site ne confirme rien : il lit l'API, qui revérifie chez le fournisseur."""
    if site_api.config()["statique"]:
        return _hors_service() or Etat(cas="exemple")
    etat = Etat(reference=reference)
    if not REFERENCE_PAIEMENT.match(reference):
        etat.cas, etat.status = "introuvable", 404
        return etat
    if api_client.etat_service() == "suspendu":
        etat.cas, etat.verification_impossible = "attente", True
        return etat
    try:
        brut = api_client.get(f"paiement/{reference}/").donnees
    except ApiErreur as exc:
        if exc.status == 404:
            etat.cas, etat.status = "introuvable", 404
            return etat
        logger.warning("Paiement : refus inattendu de l'API au suivi (%s)", exc.status)
        etat.cas, etat.verification_impossible = "attente", True
        return etat
    except ApiInactif:
        site_api.signaler_inactif()
        return _hors_service() or Etat(cas="exemple")
    except (ApiSuspendu, ApiIndisponible):
        etat.cas, etat.verification_impossible = "attente", True
        return etat
    if not isinstance(brut, dict):
        etat.cas, etat.verification_impossible = "attente", True
        return etat
    statut = brut.get("statut")
    montant = brut.get("montant")
    etat.montant = montant if isinstance(montant, int) and not isinstance(montant, bool) else None
    if statut == "reussi":
        etat.cas = "reussi"
        etat.confirme_le = site_api._instant(brut.get("confirme_le"))
    elif statut in STATUTS_ECHEC:
        etat.cas = "echoue"
    elif statut in STATUTS_ATTENTE:
        etat.cas = "attente"
    else:
        logger.warning("Paiement : statut inconnu de l'API")
        etat.cas, etat.verification_impossible = "attente", True
    return etat
