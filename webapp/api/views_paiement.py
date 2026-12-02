"""Paiement des frais d'adhésion (F-65, F-66) : initiation, suivi et rappel serveur du fournisseur (FlexPaie).

Vues minces : les règles sont dans ``coptapp.services.paiement`` (montant calculé par le serveur, signature du rappel, revérification chez le
fournisseur, idempotence). Ordre des contrôles : verrou F-07 (503) -> clé (401) -> débit (429) -> méthode (405) -> données réelles (403 inactif)
-> F-65 éteint (403 paiement_inactif) -> corps (413, 400) -> limites par couple et par échecs (429, lues avant la recherche : voir ``views_depots``)
-> introuvable (404) -> conflits (409), téléphone (422), fournisseur (502)."""
import logging

from django.contrib.auth.decorators import login_not_required
from django.core.exceptions import RequestDataTooBig
from django.views.decorators.csrf import csrf_exempt

from api import reponses, serialiseurs
from api.decorateurs import cle_site_requise
from api.services import depots
from api.views_depots import LIMITE_ECHECS_PAR_REFERENCE, CorpsIllisible, _champ_texte, corps_json_ou_formulaire
from coptapp.services import adhesion as service_adhesion
from coptapp.services import paiement as service_paiement

logger = logging.getLogger('api.paiement')

LIMITE_PAIEMENT_PAR_HEURE = 5  # initiations par couple (référence d'adhésion, e-mail)
CORPS_PAIEMENT_MAX = 2_000
CORPS_RAPPEL_MAX = 10_000
ACCUSE_PAIEMENT = ("Demande de paiement envoyée : confirmez-la sur votre téléphone (mobile money). "
                   "Le statut est mis à jour dès la confirmation de l'opérateur.")


def _erreur_fournisseur():
    return reponses.json_prive({'statut': 'fournisseur_indisponible', 'detail': 'Le service de paiement ne répond pas : réessayez plus tard.'}, 502)


@cle_site_requise(methodes=('POST',), paiement=True, prive=True)
def paiement(request):
    """Initie le paiement des frais d'une demande d'adhésion ``{reference_adhesion, mail, telephone}``. Le MONTANT est calculé par le serveur
    (tarifs F-66) : aucun montant n'est lu dans la requête. 202 ``{statut: en_attente, reference, montant, devise, detail}`` ; 403
    ``paiement_inactif`` (F-65 éteint, avant le corps) ; 400 par champ ; 404 identique si référence inconnue ou e-mail non concordant ; 409
    déjà payé ou paiement en cours ; 422 numéro de téléphone ; 429 par couple (référence, e-mail) ou par référence après 30 échecs 404 ; 502 fournisseur ; 503 ``indisponible`` (aucun tarif fixé)."""
    try:
        donnees = corps_json_ou_formulaire(request, CORPS_PAIEMENT_MAX)
    except RequestDataTooBig:
        return reponses.erreur(413, 'Requête trop volumineuse.')
    except CorpsIllisible:
        return reponses.champs_invalides({'non_field_errors': 'Corps de requête illisible : JSON objet ou formulaire attendu.'})
    erreurs = {}
    reference = _champ_texte(donnees, 'reference_adhesion', 30, erreurs)
    mail = _champ_texte(donnees, 'mail', 254, erreurs)
    telephone = _champ_texte(donnees, 'telephone', 40, erreurs)
    if erreurs:
        return reponses.champs_invalides(erreurs)
    cle_reference = ''.join(reference.split()).upper()
    attente = depots.attente_max(depots.limiter('paiement', depots.couple(reference, mail), LIMITE_PAIEMENT_PAR_HEURE),
                                 depots.echecs_atteints('paiement-echecs', cle_reference, LIMITE_ECHECS_PAR_REFERENCE))
    if attente is not None:
        return reponses.erreur(429, 'Trop de tentatives de paiement : réessayez plus tard.', Retry_After=attente)
    try:
        initie = service_adhesion.initier_paiement_adhesion(reference, mail, telephone)
    except service_adhesion.DemandeIntrouvable:
        depots.noter_echec('paiement-echecs', cle_reference)
        return reponses.introuvable()
    except service_paiement.PaiementDesactive:  # éteint entre le contrôle du décorateur et l'initiation
        return reponses.paiement_inactif()
    except service_paiement.PaiementDejaEffectue:
        return reponses.json_prive({'statut': 'deja_paye', 'detail': 'Ces frais sont déjà payés.'}, 409)
    except service_paiement.PaiementEnCours:
        return reponses.json_prive({'statut': 'en_cours', 'detail': 'Un paiement est déjà en cours : confirmez-le sur votre téléphone '
                                                                     'ou réessayez dans une heure.'}, 409)
    except service_paiement.TelephoneInvalide as invalide:
        return reponses.json_prive({'telephone': [str(invalide)]}, 422)
    except service_paiement.TarifAbsent:
        logger.error("Paiement impossible : aucun tarif en vigueur pour les frais d'adhésion (F-66).")
        return reponses.json_prive({'statut': 'indisponible', 'detail': 'Les frais ne sont pas encore fixés : réessayez plus tard.'}, 503)
    except (service_paiement.FournisseurIndisponible, service_paiement.FournisseurNonAutorise):
        return _erreur_fournisseur()
    return reponses.json_prive({'statut': 'en_attente', 'reference': initie.reference, 'montant': initie.montant, 'devise': initie.devise,
                                'detail': ACCUSE_PAIEMENT}, 202)


@cle_site_requise(prive=True)
def paiement_statut(request, reference):
    """État d'un paiement par sa référence (aléatoire, preuve de possession) : 200 ``{reference, montant, devise, statut, confirme_le}`` (statut :
    initie, en_attente, reussi, echoue, expire) ; 404 si inconnue. Reste disponible quand F-65 est éteint ensuite : un paiement déjà lancé doit
    pouvoir être suivi. Ni téléphone, ni référence du fournisseur."""
    try:
        etat = service_paiement.consulter_paiement(reference)
    except service_paiement.PaiementIntrouvable:
        return reponses.introuvable()
    except (service_paiement.FournisseurIndisponible, service_paiement.FournisseurNonAutorise):
        return _erreur_fournisseur()
    return reponses.json_prive({'reference': etat['reference'], 'montant': etat['montant'], 'devise': etat['devise'], 'statut': etat['statut'],
                                'confirme_le': serialiseurs.date_heure(etat['confirme_le'])})


def _traiter_rappel(request):
    if request.method != 'POST':
        return reponses.erreur(405, 'Méthode non permise.', Allow='POST')
    try:
        depots.trop_gros(request, CORPS_RAPPEL_MAX)
        corps = request.body
    except RequestDataTooBig:
        return reponses.erreur(413, 'Requête trop volumineuse.')
    if len(corps) > CORPS_RAPPEL_MAX:
        return reponses.erreur(413, 'Requête trop volumineuse.')
    try:
        service_paiement.traiter_rappel(corps, request.headers, fournisseur='flexpaie')
    except service_paiement.RappelInvalide:
        logger.warning('Rappel de paiement refusé : signature absente ou fausse, ou corps illisible (adresse %s).', request.META.get('REMOTE_ADDR', '?'))
        return reponses.erreur(403, 'Signature invalide.')
    except service_paiement.PaiementIntrouvable:
        return reponses.introuvable()
    except service_paiement.FournisseurIndisponible:
        return reponses.erreur(502, 'Vérification impossible pour le moment.')
    except service_paiement.FournisseurNonAutorise:
        logger.error("Rappel de paiement reçu mais FlexPaie n'est pas configuré.")
        return reponses.json_prive({'statut': 'indisponible', 'detail': 'Fournisseur non configuré.'}, 503)
    return reponses.json_prive({'statut': 'ok'})


@login_not_required
@csrf_exempt
def rappel_flexpaie(request):
    """Rappel serveur de FlexPaie, HORS ``/site/`` : pas de clé du site (le fournisseur n'en a pas), l'authentification est la SIGNATURE du corps
    brut (HMAC-SHA256, ``X-Flexpaie-Signature``) vérifiée par le service, qui REVÉRIFIE ensuite l'état chez FlexPaie : l'état annoncé n'est jamais
    cru et la confirmation ne vient jamais du navigateur. 200 ``{"statut": "ok"}`` (rejouable sans effet) ; 403 signature absente ou fausse ou corps
    illisible (aucun effet) ; 404 paiement inconnu ; 405 ; 413 ; 502 FlexPaie injoignable (il rejouera) ; 503 FlexPaie non configuré. Le verrou
    F-07 répond 503 avant (middleware) ; la relance périodique rattrape les confirmations manquées."""
    reponse = _traiter_rappel(request)
    reponse.cookies.clear()
    reponse.headers['Cache-Control'] = 'no-store'
    return reponse
