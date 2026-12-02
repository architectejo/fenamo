"""Lettre d'information, collecte seulement (S-17 côté site, F-69 côté application) : inscription et désinscription.

Mêmes contrôles et même ordre que ``contact/`` : verrou F-07 (503) -> clé (401) -> débit (429) -> méthode (405) -> données réelles (403
``inactif``) -> corps (413, 400) -> limite par e-mail (429). La réponse d'inscription est IDENTIQUE pour un nouvel abonné, un e-mail déjà inscrit
et une réactivation : aucun écho de l'e-mail, aucun identifiant, aucun indice. Jamais d'e-mail ni de jeton dans l'adresse (corps POST) ni dans
les journaux."""
import logging

from django.core.exceptions import RequestDataTooBig

from api import reponses
from api.decorateurs import cle_site_requise
from api.views_depots import CorpsIllisible, corps_json_ou_formulaire
from virtrine.services import newsletter as service

logger = logging.getLogger('api.depots')

CORPS_MAX = 4_000  # octets : un e-mail, quelques mots-clés
MESSAGE_LIMITE = 'Trop de demandes : réessayez plus tard.'


def _corps(request):
    try:
        return corps_json_ou_formulaire(request, CORPS_MAX), None
    except RequestDataTooBig:
        return None, reponses.erreur(413, 'Requête trop volumineuse.')
    except CorpsIllisible:
        return None, reponses.champs_invalides({'non_field_errors': 'Corps de requête illisible : JSON objet ou formulaire attendu.'})


def _accuse():
    return reponses.json_prive({'statut': 'recu', 'detail': service.ACCUSE_INSCRIPTION}, 201)


@cle_site_requise(methodes=('POST',), prive=True)
def inscription(request):
    """``POST newsletter/`` ``{mail, consentement: "true", langue, source: article|communique, ouvert_le, site_web: ""}`` -> 201
    ``{"statut": "recu", "detail": "Inscription enregistrée."}`` identique pour nouveau, déjà inscrit et réactivé ; 400 ``{mail, consentement,
    source, ouvert_le, non_field_errors}`` ; 413 ; 429 (clé, ou 3 inscriptions par heure pour un même e-mail). Champ piège rempli : faux 201."""
    donnees, echec = _corps(request)
    if echec is not None:
        return echec
    propres, erreurs, piege = service.valider(donnees)
    if piege:
        logger.info("Inscription à la lettre écartée : champ piège rempli.")
        return _accuse()
    if erreurs:
        return reponses.champs_invalides(erreurs)
    attente = service.limite_atteinte(propres['mail'])
    if attente is not None:
        return reponses.erreur(429, MESSAGE_LIMITE, Retry_After=attente)
    service.inscrire(propres['mail'], propres['langue'], propres['source'])
    return _accuse()


@cle_site_requise(methodes=('POST',), prive=True)
def desinscription(request):
    """``POST newsletter/desinscription/`` ``{"jeton": "<43 caractères>"}`` (jamais dans l'adresse) -> 200 ``{"statut": "desinscrit"}`` que le jeton
    soit valide, inconnu ou déjà utilisé (aucun indice) ; 400 ``{"jeton": [...]}`` si absent ou mal formé ; 413 ; 429 (clé)."""
    donnees, echec = _corps(request)
    if echec is not None:
        return echec
    jeton = donnees.get('jeton')
    if not service.jeton_bien_forme(jeton):
        return reponses.champs_invalides({'jeton': 'Lien de désinscription invalide.'})
    service.desinscrire(jeton)
    return reponses.json_prive({'statut': 'desinscrit', 'detail': 'Vous êtes désinscrit de la lettre d’information.'})
