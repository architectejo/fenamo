"""Pré-enregistrement des demandeurs de carte (F-20b à F-20e, S-14 à S-16) : antennes ouvertes, dépôt, suivi, annulation, report.

Vues minces : les règles sont dans ``coptapp.services.preinscriptions`` et ``coptapp.services.calendrier_antenne``. Ordre des contrôles
(voir ``docs/api/site.md``) : verrou F-07 (503) -> clé (401) -> débit (429) -> méthode (405) -> données réelles (403 inactif) -> corps (413, 400)
-> accueil fermé (403 ``preinscription_fermee``) -> champs (400) -> doublon d'identité (409 ``doublon``) -> plafond de dépôts de l'antenne
(409 ``complet``) -> agenda plein (409 ``complet``) -> plafond global horaire (429) ; base occupée : 503 ``Retry-After``. Pour suivi, annulation et report, les
limites (10 essais par heure et par couple code + téléphone, 30 échecs 404 par heure et par code) sont lues AVANT la recherche : sinon elles
ne freineraient pas les essais de numéros de téléphone sur un code existant. Les compteurs ne contiennent que des empreintes.

Jamais dans une réponse : nom, postnom, prénom, naissance, genre, téléphone, e-mail, association, parking, pièces, identifiants internes,
empreinte de doublon, capacité de l'antenne. Jamais de code ni de téléphone dans l'adresse (corps POST) : le journal des requêtes n'en voit pas."""
import logging
import secrets
import re
import time

from django.conf import settings
from django.core.exceptions import RequestDataTooBig, SuspiciousMultipartForm, TooManyFieldsSent
from django.http.multipartparser import MultiPartParserError

from api import reponses, serialiseurs
from api.decorateurs import cle_site_requise
from api.services import depots
from api.views_depots import CorpsIllisible, corps_json_ou_formulaire
from coptapp.models import ConfigPreinscriptionAntenne, generer_code_suivi
from coptapp.services import calendrier_antenne as calendrier
from coptapp.services import preinscriptions as service
from virtrine.services import contact as service_contact

logger = logging.getLogger('api.depots')

DETAIL_CODE_ENREGISTREE = 'preinscription_enregistree'  # code stable de l'accusé (le site le traduit) ; ``detail`` garde le texte français
ACCUSE = ("Votre pré-enregistrement est enregistré. Conservez votre code de suivi : avec votre numéro de téléphone, il vous permet "
          "de consulter, reporter ou annuler votre rendez-vous.")
TEXTES = ('nom', 'postnom', 'prenom', 'genre', 'date_naissance', 'telephone', 'mail', 'qualite', 'coordination', 'antenne', 'association', 'parking')
BRUT_MAX = 500  # caractères lus par champ avant nettoyage ; au-delà, la limite du champ le refuse
LIMITE_ESSAIS_PAR_HEURE = 10  # par couple (code, téléphone)
LIMITE_ECHECS_PAR_CODE = 30  # échecs 404 par code, suivi, annulation et report confondus
CORPS_ACTION_MAX = 2_000
CORPS_DEPOT_MAX_MO_DEFAUT = 5  # deux pièces compressées (~2 Mo au plus chacune) + champs texte
TYPES_CORPS_FORMULAIRE = ('multipart/form-data', 'application/x-www-form-urlencoded')
PORTEE_ESSAIS, PORTEE_ECHECS = 'preinscription-essais', 'preinscription-echecs'
PORTEE_TEL_HEURE, PORTEE_TEL_JOUR = 'preinscription-tel-heure', 'preinscription-tel-jour'
PORTEE_TEL_GLOBAL = 'preinscription-tel-global'
RE_VISITEUR = re.compile(r'[0-9a-f]{32}')
FENETRE_JOUR = 24 * 3600
MESSAGE_TROP_D_ESSAIS = "Trop d'essais : réessayez plus tard ou présentez-vous au bureau de l'antenne."


def _corps_depot_max():
    return int(float(getattr(settings, 'API_PREINSCRIPTION_CORPS_MAX_MO', CORPS_DEPOT_MAX_MO_DEFAUT)) * 1024 * 1024)


def _limite_telephone():
    """(échecs par heure, échecs par jour) tolérés pour un COUPLE (téléphone, visiteur), tous points d'accès confondus (suivi, annulation,
    report). Le code de suivi n'a que ~20 bits de hasard : ce plafond, pas le secret du code, rend l'énumération impraticable."""
    return (int(getattr(settings, 'PREINSCRIPTION_ECHECS_TELEPHONE_PAR_HEURE', 10)),
            int(getattr(settings, 'PREINSCRIPTION_ECHECS_TELEPHONE_PAR_JOUR', 30)))


def _limite_telephone_global():
    """Filet : échecs par jour pour un téléphone, tous visiteurs confondus (un tiers ne peut plus verrouiller le demandeur avec 10 essais)."""
    return int(getattr(settings, 'PREINSCRIPTION_ECHECS_TELEPHONE_PAR_JOUR_GLOBAL', 100))


def _visiteur(request):
    """Empreinte du visiteur (en-tête ``X-Visiteur`` posé par le site : HMAC salé du préfixe IP /24 ou /64, 32 caractères hexadécimaux) ;
    ``inconnu`` si absente ou mal formée (jamais de valeur libre dans le cache)."""
    valeur = (request.META.get('HTTP_X_VISITEUR') or '').strip().lower()
    return valeur if RE_VISITEUR.fullmatch(valeur) else 'inconnu'


def _cle_couple(cle_telephone, visiteur):
    return f'{cle_telephone}|{visiteur}'


def _attente_telephone(cle_telephone, visiteur):
    """Secondes à attendre si ce couple (téléphone, visiteur) ou ce téléphone (filet global) a atteint son plafond d'échecs, sinon None."""
    par_heure, par_jour = _limite_telephone()
    cle = _cle_couple(cle_telephone, visiteur)
    return depots.attente_max(depots.echecs_atteints(PORTEE_TEL_HEURE, cle, par_heure),
                              depots.echecs_atteints(PORTEE_TEL_JOUR, cle, par_jour, fenetre=FENETRE_JOUR),
                              depots.echecs_atteints(PORTEE_TEL_GLOBAL, cle_telephone, _limite_telephone_global(), fenetre=FENETRE_JOUR))


def _noter_echec_telephone(cle_telephone, visiteur):
    cle = _cle_couple(cle_telephone, visiteur)
    depots.noter_echec(PORTEE_TEL_HEURE, cle)
    depots.noter_echec(PORTEE_TEL_JOUR, cle, fenetre=FENETRE_JOUR)
    depots.noter_echec(PORTEE_TEL_GLOBAL, cle_telephone, fenetre=FENETRE_JOUR)


def _attente_plafond():
    """Secondes avant la prochaine heure pleine (``Retry-After`` du plafond global horaire)."""
    return max(1, 3600 - int(time.time()) % 3600)


def _antenne_publique(antenne, config):
    return {'code': antenne.code, 'nom': antenne.nom, 'adresse_bureau': config.adresse_bureau if config else '',
            'horaires': config.horaires if config else ''}


# ---------------------------------------------------------------- antennes ouvertes

@cle_site_requise()
def antennes(request):
    """Antennes dont l'accueil est ouvert : ``[{code, nom, type, coordination{code, nom}, adresse_bureau, horaires, prochaine_date}]``.
    ``prochaine_date`` est ``null`` quand l'horizon est plein (complet). La capacité n'est JAMAIS donnée."""
    sortie = []
    for ligne in calendrier.antennes_ouvertes():
        a, c, jour = ligne['antenne'], ligne['config'], ligne['prochaine_date']
        if not a.code:
            continue
        sortie.append({'code': a.code, 'nom': a.nom, 'type': a.type or None,
                       'coordination': {'code': a.coordination.code, 'nom': a.coordination.nom} if a.coordination_id else None,
                       'adresse_bureau': c.adresse_bureau, 'horaires': c.horaires, 'prochaine_date': jour.isoformat() if jour else None})
    return reponses.json_ok(sortie)


# ---------------------------------------------------------------- dépôt

def _donnees_depot(post):
    donnees = {champ: service_contact.texte_brut(str(post.get(champ, ''))[:BRUT_MAX]) for champ in TEXTES}
    donnees['consentement'] = depots.booleen(post.get('consentement'))
    return donnees


def _faux_accuse(post):
    """Réponse à un robot (champ piège rempli) : un 201 plausible, rien d'enregistré, aucun écho."""
    config = None
    code = str(post.get('antenne', ''))[:20]
    if code:
        config = ConfigPreinscriptionAntenne.objects.filter(actif=True, antenne__code=code).select_related('antenne').first()
    if config is None:
        config = ConfigPreinscriptionAntenne.objects.filter(actif=True).select_related('antenne').order_by('pk').first()
    jour = (calendrier.prochaine_date(config.antenne) if config else None) or calendrier.jour_local()
    lettre = service.lettre_code_suivi(config.antenne) if config else secrets.choice('ABCDEFGHIJKLMNOPQRSTUVWXYZ')
    corps = {'statut': 'programmee', 'code': generer_code_suivi(lettre), 'rendez_vous': jour.isoformat(),
             'ordre': secrets.randbelow(15) + 1,
             'antenne': _antenne_publique(config.antenne, config) if config else {'code': None, 'nom': None, 'adresse_bureau': '', 'horaires': ''},
             'pieces_a_apporter': service.codes_pieces_a_apporter(None), 'pieces_a_apporter_libelles': service.pieces_a_apporter(None),
             'detail': ACCUSE, 'detail_code': DETAIL_CODE_ENREGISTREE}
    return reponses.json_prive(corps, 201)


@cle_site_requise(methodes=('POST',), prive=True)
def preinscription(request):
    """S-14 : dépôt (multipart : champs, ``photo`` et ``piece_identite`` facultatives, ``consentement``, ``ouvert_le``, ``site_web`` piège).
    201 ``{statut: "programmee", code, rendez_vous, ordre, antenne{code, nom, adresse_bureau, horaires}, pieces_a_apporter[], detail}`` sans
    écho des données ; 400 ``{champ: [message]}`` ; 403 ``preinscription_fermee`` ; 409 ``doublon`` ou ``complet`` ; 413 ; 429 (plafond global
    horaire) ; 503 (base occupée).
    ``pieces_a_apporter`` : CODES stables (``piece_identite``, ``jeton_residence``, ``photo``, ``permis``) ; ``pieces_a_apporter_libelles`` : les
    mêmes pièces en français (compatibilité) ; ``detail_code`` : code de l'accusé, ``detail`` son texte français. La limite de 3 dépôts par jour et par IP, et le captcha, sont au site."""
    try:
        depots.trop_gros(request, _corps_depot_max())
        if request.content_type not in TYPES_CORPS_FORMULAIRE:
            raise CorpsIllisible
        post, fichiers = request.POST, request.FILES
    except (RequestDataTooBig, TooManyFieldsSent):
        return reponses.erreur(413, 'Requête trop volumineuse.')
    except (CorpsIllisible, MultiPartParserError, SuspiciousMultipartForm):
        return reponses.champs_invalides({'non_field_errors': 'Corps de requête illisible : formulaire multipart attendu.'})
    if str(post.get(depots.CHAMP_PIEGE) or '').strip():
        logger.info("Pré-enregistrement écarté : champ piège rempli.")
        return _faux_accuse(post)
    donnees = _donnees_depot(post)
    pieces = {champ: fichiers[champ] for champ in fichiers}
    erreurs = depots.verifier_ouverture(post)
    if erreurs:  # chemin d'erreur seulement : on fusionne avec les erreurs de champ (l'accueil fermé prime, comme le service)
        try:
            service.valider_preinscription(donnees, pieces)
        except service.PreinscriptionFermee:
            return _fermee()
        except service.PreinscriptionInvalide as invalide:
            return reponses.champs_invalides({**invalide.erreurs, **erreurs})
        return reponses.champs_invalides(erreurs)
    try:
        recue = service.recevoir_preinscription(donnees, pieces)
    except service.PreinscriptionFermee:
        return _fermee()
    except service.PreinscriptionInvalide as invalide:
        return reponses.champs_invalides(invalide.erreurs)
    except service.DoublonPreinscription:
        return reponses.json_prive({'statut': 'doublon', 'detail': 'Un pré-enregistrement existe déjà avec ces informations : '
                                    'utilisez votre code de suivi.'}, 409)
    except service.AgendaComplet:  # dont PlafondAntenneAtteint (dépôts du jour reçus par l'antenne)
        return reponses.json_prive({'statut': 'complet', 'detail': "Plus de rendez-vous disponible dans cette antenne : choisissez-en une autre."}, 409)
    except service.PlafondHoraireAtteint:
        return reponses.erreur(429, 'Trop de pré-enregistrements reçus : réessayez plus tard.', Retry_After=_attente_plafond())
    except service.ServiceOccupe:
        return reponses.erreur(503, 'Service momentanément occupé : réessayez dans quelques secondes.', Retry_After=5)
    config = calendrier.config_de(recue.antenne)
    return reponses.json_prive({'statut': 'programmee', 'code': recue.code, 'rendez_vous': recue.rendez_vous.isoformat(), 'ordre': recue.ordre,
                                'antenne': _antenne_publique(recue.antenne, config), 'pieces_a_apporter': recue.pieces_codes,
                                'pieces_a_apporter_libelles': recue.pieces_a_apporter, 'detail': ACCUSE, 'detail_code': DETAIL_CODE_ENREGISTREE}, 201)


def _fermee():
    return reponses.json_prive({'statut': 'preinscription_fermee', 'detail': "Le pré-enregistrement est fermé pour cette antenne."}, 403)


# ---------------------------------------------------------------- suivi, annulation, report

def _sortie(suivi):
    """Liste blanche explicite du suivi public (le service ne donne déjà rien d'autre, ceci le garantit)."""
    return {'code': suivi['code'], 'etat': suivi['etat'], 'rendez_vous': suivi['rendez_vous'].isoformat(), 'ordre': suivi['ordre'],
            'date_initiale': suivi['date_initiale'].isoformat() if suivi['date_initiale'] else None,
            'antenne': {c: suivi['antenne'][c] for c in ('code', 'nom', 'adresse_bureau', 'horaires')},
            'reports_restants': suivi['reports_restants'], 'mise_a_jour': serialiseurs.date_heure(suivi['mise_a_jour'])}


def _action(request, operation):
    """Corps ``{code, telephone}`` (JSON ou formulaire) puis `operation(code, telephone)` ; limites lues avant la recherche."""
    try:
        donnees = corps_json_ou_formulaire(request, CORPS_ACTION_MAX)
    except RequestDataTooBig:
        return reponses.erreur(413, 'Requête trop volumineuse.')
    except CorpsIllisible:
        return reponses.champs_invalides({'non_field_errors': 'Corps de requête illisible : JSON objet ou formulaire attendu.'})
    erreurs = {}
    for champ, maximum in (('code', 30), ('telephone', 40)):
        valeur = donnees.get(champ)
        if not isinstance(valeur, str) or not valeur.strip():
            erreurs[champ] = 'Ce champ est obligatoire.'
        elif len(valeur) > maximum:
            erreurs[champ] = f'{maximum} caractères au plus.'
    if erreurs:
        return reponses.champs_invalides(erreurs)
    code, telephone = donnees['code'], donnees['telephone']
    cle_code = service.normaliser_code(code) or ''.join(code.split()).upper()
    cle_telephone = service.normaliser_telephone(telephone) or ''.join(telephone.split())
    visiteur = _visiteur(request)
    attente_tel = _attente_telephone(cle_telephone, visiteur)
    if attente_tel is not None:  # plafond par téléphone : même réponse que le code soit connu ou non
        return reponses.erreur(429, MESSAGE_TROP_D_ESSAIS, Retry_After=attente_tel)
    attente = depots.attente_max(depots.limiter(PORTEE_ESSAIS, depots.couple(cle_code, cle_telephone), LIMITE_ESSAIS_PAR_HEURE),
                                 depots.echecs_atteints(PORTEE_ECHECS, cle_code, LIMITE_ECHECS_PAR_CODE))
    if attente is not None:
        return reponses.erreur(429, 'Trop de consultations : réessayez plus tard.', Retry_After=attente)
    try:
        resultat = operation(code, telephone)
    except service.PreinscriptionIntrouvable:
        depots.noter_echec(PORTEE_ECHECS, cle_code)
        _noter_echec_telephone(cle_telephone, visiteur)
        return reponses.introuvable()
    except service.NonModifiable as e:
        return reponses.json_prive({'statut': 'non_modifiable', 'detail': str(e)}, 409)
    except service.ReportsEpuises as e:
        return reponses.json_prive({'statut': 'reports_epuises', 'detail': str(e)}, 409)
    except service.AgendaComplet:
        return reponses.json_prive({'statut': 'complet', 'detail': "Plus de rendez-vous disponible : présentez-vous au bureau."}, 409)
    return reponses.json_prive(_sortie(resultat))


@cle_site_requise(methodes=('POST',), prive=True)
def suivi(request):
    """S-16 : ``{code, telephone}`` -> 200 ``{code, etat, rendez_vous, ordre, date_initiale, antenne{...}, reports_restants, mise_a_jour}`` ; 404 IDENTIQUE
    (code inconnu ou téléphone différent) ; 429."""
    return _action(request, service.suivre_preinscription)


@cle_site_requise(methodes=('POST',), prive=True)
def annuler(request):
    """Annulation par le demandeur : même corps, même réponse (``etat`` = ``annulee``) ; 409 ``non_modifiable``."""
    return _action(request, service.annuler_preinscription)


@cle_site_requise(methodes=('POST',), prive=True)
def reporter(request):
    """Report à la première date libre suivante (2 au plus) : même corps, même réponse ; 409 ``non_modifiable``, ``reports_epuises``, ``complet``."""
    return _action(request, service.reporter_preinscription)
