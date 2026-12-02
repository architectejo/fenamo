"""Dépôts du site : demande d'adhésion (F-12b), suivi public, paiement des frais (F-65) et rappel du fournisseur de paiement.

Vues minces : les règles sont dans ``coptapp.services.adhesion`` et ``coptapp.services.paiement``. Ordre des contrôles (voir ``docs/api/site.md``) :
verrou F-07 (503) -> clé (401) -> débit (429) -> méthode (405) -> données réelles (403 inactif) -> [paiement éteint : 403 paiement_inactif]
-> corps (413, 400) -> introuvable (404) -> limite par expéditeur (429). Exception documentée du suivi et du paiement : les limites sont lues
avant la recherche, sinon elles ne freineraient pas les essais d'adresses e-mail sur une référence existante. Elles sont par COUPLE
(référence, empreinte de l'e-mail), donc un tiers ne peut pas bloquer le propriétaire d'une référence ; seul un plafond d'ÉCHECS 404 par
référence (plus haut) freine les essais d'e-mails différents."""
import json
import logging

from django.conf import settings
from django.core.exceptions import RequestDataTooBig, SuspiciousMultipartForm, TooManyFieldsSent
from django.http.multipartparser import MultiPartParserError

from api import reponses, serialiseurs
from api.decorateurs import cle_site_requise
from api.services import depots
from coptapp.models import Antenne, Province, generer_reference_suivi
from coptapp.services import adhesion as service_adhesion
from virtrine.services import contact as service_contact

logger = logging.getLogger('api.depots')

ACCUSE_ADHESION = ("Votre demande d'adhésion a bien été reçue. Conservez votre référence : avec votre adresse e-mail, elle vous permet "
                   "de suivre votre demande.")
TEXTES = ('nom', 'sigle', 'num_acte', 'ville_siege', 'adresse_siege', 'nom_responsable')
BRUT_MAX = 2000  # caractères lus par champ texte avant nettoyage ; au-delà, la limite du champ le refuse
LIMITE_ADHESION_PAR_HEURE = 3  # demandes valides par e-mail et par numéro d'acte
LIMITE_SUIVI_PAR_HEURE = 10  # essais par couple (référence, e-mail)
LIMITE_ECHECS_PAR_REFERENCE = 30  # échecs 404 par référence (frein aux essais d'e-mails différents), suivi et paiement séparés
CORPS_SUIVI_MAX = 2_000
LIMITE_PIECES_GLOBALE_DEFAUT = 30  # dépôts AVEC pièces par heure, tous expéditeurs confondus (``API_DEPOTS_PIECES_PAR_HEURE`` dans .env)
TYPES_CORPS_FORMULAIRE = ('multipart/form-data', 'application/x-www-form-urlencoded')


class CorpsIllisible(Exception):
    pass


def _corps_adhesion_max():
    total_mo = float(getattr(settings, 'UPLOAD_PIECES_ASSOCIATION_TOTAL_MAX_MO', 12))
    return int((total_mo + 1) * 1024 * 1024)  # pièces + champs texte


def _code(valeur, modele):
    """Pk de l'objet de CODE `valeur` (code officiel, celui de ``coordinations/``) ; None si inconnu. Jamais de recherche par clé primaire."""
    code = (valeur or '').strip() if isinstance(valeur, str) else ''
    if not code or len(code) > 20 or not all(c.isalnum() or c in '-_' for c in code) or not code.isascii():
        return None
    code = code.upper() if modele is Province else code
    return modele.objects.filter(code=code).values_list('pk', flat=True).first()


def _donnees_adhesion(post):
    donnees = {champ: service_contact.texte_brut(str(post.get(champ, ''))[:BRUT_MAX]) for champ in TEXTES}
    donnees.update(type_acte=str(post.get('type_acte', ''))[:20], telephone=str(post.get('telephone', ''))[:40],
                   mail=str(post.get('mail', ''))[:300], charte_acceptee=depots.booleen(post.get('charte_acceptee')),
                   coordination=_code(post.get('coordination'), Province) or '', antenne=_code(post.get('antenne'), Antenne) or '')
    return donnees


@cle_site_requise(methodes=('POST',), prive=True)
def adhesion(request):
    """A3 : demande d'adhésion (multipart : champs texte et pièces ``piece_statuts``, ``piece_agrement``, ``piece_paiement``). 201
    ``{"statut": "recue", "reference", "detail"}`` sans écho des données ; 400 ``{"champ": ["message"]}`` ; 409 numéro d'acte déjà enregistré ;
    413 ; 429 (3 demandes par heure pour un même e-mail ou numéro d'acte ; plafond global de dépôts avec pièces par heure). Champ piège ``site_web`` rempli : faux 201, rien d'enregistré."""
    try:
        depots.trop_gros(request, _corps_adhesion_max())
        if request.content_type not in TYPES_CORPS_FORMULAIRE:
            raise CorpsIllisible
        post, fichiers = request.POST, request.FILES
    except (RequestDataTooBig, TooManyFieldsSent):
        return reponses.erreur(413, 'Requête trop volumineuse.')
    except (CorpsIllisible, MultiPartParserError, SuspiciousMultipartForm):
        return reponses.champs_invalides({'non_field_errors': 'Corps de requête illisible : formulaire multipart attendu.'})
    if str(post.get(depots.CHAMP_PIEGE) or '').strip():
        logger.info("Demande d'adhésion écartée : champ piège rempli.")
        return reponses.json_prive({'statut': 'recue', 'reference': generer_reference_suivi(), 'detail': ACCUSE_ADHESION}, 201)
    donnees = _donnees_adhesion(post)
    erreurs = depots.verifier_ouverture(post)
    pieces = {champ: fichiers[champ] for champ in fichiers}
    try:
        valeurs = service_adhesion.valider_demande(donnees, pieces)
    except service_adhesion.DemandeInvalide as invalide:
        return reponses.champs_invalides({**invalide.erreurs, **erreurs})
    if erreurs:
        return reponses.champs_invalides(erreurs)
    limites = [depots.limiter('adhesion-mail', valeurs['mail'].casefold(), LIMITE_ADHESION_PAR_HEURE),
               depots.limiter('adhesion-acte', ''.join(valeurs['num_acte'].split()).casefold(), LIMITE_ADHESION_PAR_HEURE)]
    if pieces:  # changer d'e-mail ou de numéro d'acte ne doit pas permettre un flot de PDF à analyser : plafond global par heure
        limites.append(depots.limiter('adhesion-pieces', 'global', int(getattr(settings, 'API_DEPOTS_PIECES_PAR_HEURE', LIMITE_PIECES_GLOBALE_DEFAUT))))
    attente = depots.attente_max(*limites)
    if attente is not None:
        return reponses.erreur(429, 'Trop de demandes envoyées : réessayez plus tard.', Retry_After=attente)
    try:
        recue = service_adhesion.recevoir_demande_adhesion(donnees, pieces)
    except service_adhesion.ActeDejaEnregistre:
        return reponses.json_prive({'num_acte': ["Ce numéro d'acte est déjà enregistré."]}, 409)
    except service_adhesion.DemandeInvalide as invalide:  # course entre la validation et l'écriture
        return reponses.champs_invalides(invalide.erreurs)
    return reponses.json_prive({'statut': 'recue', 'reference': recue.reference_suivi, 'detail': ACCUSE_ADHESION}, 201)


def corps_json_ou_formulaire(request, maximum):
    """Champs d'un petit dépôt : objet JSON ou formulaire encodé. CorpsIllisible ; RequestDataTooBig si trop gros."""
    depots.trop_gros(request, maximum)
    if request.content_type == 'application/json':
        brut = request.body
        if len(brut) > maximum:
            raise RequestDataTooBig('corps trop gros')
        try:
            donnees = json.loads(brut.decode('utf-8'))
        except (UnicodeDecodeError, ValueError) as erreur:
            raise CorpsIllisible from erreur
        if not isinstance(donnees, dict):
            raise CorpsIllisible
        return donnees
    return request.POST.dict()


def _champ_texte(donnees, champ, maximum, erreurs):
    valeur = donnees.get(champ)
    if not isinstance(valeur, str) or not valeur.strip():
        erreurs[champ] = 'Ce champ est obligatoire.'
        return ''
    if len(valeur) > maximum:
        erreurs[champ] = f'{maximum} caractères au plus.'
        return ''
    return valeur.strip()


@cle_site_requise(methodes=('POST',), prive=True)
def suivi(request):
    """A3 : suivi d'une demande ``{reference, mail}``. 200 ``{reference, etat, niveau, motif, mise_a_jour, paiement_recu}`` ; 404 IDENTIQUE si la
    référence est inconnue ou si l'e-mail ne correspond pas ; 429 par couple (référence, e-mail) : 10 essais par heure, et par référence : 30 échecs
    404 par heure (frein aux essais d'e-mails). Les deux sont lus avant la recherche ; seuls les échecs comptent pour la référence."""
    try:
        donnees = corps_json_ou_formulaire(request, CORPS_SUIVI_MAX)
    except RequestDataTooBig:
        return reponses.erreur(413, 'Requête trop volumineuse.')
    except CorpsIllisible:
        return reponses.champs_invalides({'non_field_errors': 'Corps de requête illisible : JSON objet ou formulaire attendu.'})
    erreurs = {}
    reference = _champ_texte(donnees, 'reference', 30, erreurs)
    mail = _champ_texte(donnees, 'mail', 254, erreurs)
    if erreurs:
        return reponses.champs_invalides(erreurs)
    cle_reference = ''.join(reference.split()).upper()
    attente = depots.attente_max(depots.limiter('suivi', depots.couple(reference, mail), LIMITE_SUIVI_PAR_HEURE),
                                 depots.echecs_atteints('suivi-echecs', cle_reference, LIMITE_ECHECS_PAR_REFERENCE))
    if attente is not None:
        return reponses.erreur(429, 'Trop de consultations : réessayez plus tard.', Retry_After=attente)
    try:
        resultat = service_adhesion.suivre_demande(reference, mail)
    except service_adhesion.DemandeIntrouvable:
        depots.noter_echec('suivi-echecs', cle_reference)
        return reponses.introuvable()
    return reponses.json_prive({**resultat, 'mise_a_jour': serialiseurs.date_heure(resultat['mise_a_jour'])})
