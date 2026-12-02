"""Aides communes des dépôts de l'API du site (adhésion, suivi, paiement) : limites par expéditeur, lecture du corps, anti-spam.

Les limites par expéditeur (e-mail, numéro d'acte, référence) comptent dans le cache ``limites`` (partagé entre les processus) par EMPREINTE :
jamais l'adresse ni la référence elle-même dans le cache. Elles s'ajoutent à la limite de débit par clé (décorateur) ; la limite par adresse
IP reste au site, qui voit les adresses."""
import hashlib
import hmac
import logging
import time

from django.conf import settings
from django.core.cache import caches
from django.core.exceptions import RequestDataTooBig
from django.db import DatabaseError

from virtrine.services import contact as service_contact

logger = logging.getLogger('api.depots')
FENETRE = 3600
CHAMP_PIEGE = service_contact.CHAMP_PIEGE
VRAIS = ('true', '1', 'on', 'oui', 'yes')


def empreinte(valeur):
    """HMAC-SHA256 salé par SECRET_KEY (et non SHA-256 nu : un numéro de téléphone se retrouve par force brute sur une empreinte nue)."""
    return hmac.new(settings.SECRET_KEY.encode(), b'depots:' + str(valeur).encode(), hashlib.sha256).hexdigest()[:24]


def limiter(portee, valeur, maximum, fenetre=FENETRE, maintenant=None):
    """Compte un essai de `valeur` dans `portee` ; None s'il passe, sinon les secondes à attendre (``Retry-After``)."""
    maintenant = maintenant or time.time()
    cle = _cle(portee, valeur, fenetre, maintenant)
    cache = caches['limites']
    try:
        cache.add(cle, 0, fenetre + 5)
        compte = cache.incr(cle)
    except (DatabaseError, ValueError) as erreur:
        logger.error("Limite de dépôt indisponible (%s) : requête acceptée. La table cache_limites existe-t-elle ?", erreur)
        return None
    if compte > maximum:
        return max(1, int(fenetre - maintenant % fenetre) + 1)
    return None


def _cle(portee, valeur, fenetre, maintenant):
    return f'site-depot:{portee}:{empreinte(valeur)}:{int(maintenant // fenetre)}'


def couple(reference, mail):
    """Valeur de limite pour un COUPLE (référence, e-mail) : un tiers qui connaît une référence ne peut pas épuiser le compteur de son
    propriétaire, qui n'est atteint qu'avec le même e-mail."""
    return '|'.join((''.join(str(reference).split()).upper(), str(mail).strip().casefold()))


def echecs_atteints(portee, valeur, maximum, fenetre=FENETRE, maintenant=None):
    """Lecture seule : None si `valeur` a fait moins de `maximum` échecs dans `portee` ; sinon les secondes à attendre. Frein aux essais
    d'e-mails sur UNE référence existante : seuls les échecs (404) comptent, jamais les succès ni les essais d'un autre couple."""
    maintenant = maintenant or time.time()
    try:
        compte = caches['limites'].get(_cle(portee, valeur, fenetre, maintenant), 0)
    except DatabaseError as erreur:
        logger.error("Limite d'échecs indisponible (%s) : requête acceptée.", erreur)
        return None
    return max(1, int(fenetre - maintenant % fenetre) + 1) if compte >= maximum else None


def noter_echec(portee, valeur, fenetre=FENETRE, maintenant=None):
    """Compte un échec (404) de `valeur` dans `portee`."""
    maintenant = maintenant or time.time()
    cle = _cle(portee, valeur, fenetre, maintenant)
    cache = caches['limites']
    try:
        cache.add(cle, 0, fenetre + 5)
        cache.incr(cle)
    except (DatabaseError, ValueError) as erreur:
        logger.error("Limite d'échecs indisponible (%s).", erreur)


def attente_max(*attentes):
    """La plus longue des attentes (les ``None`` sont ignorées) ; None si aucune."""
    valides = [a for a in attentes if a is not None]
    return max(valides) if valides else None


def booleen(valeur):
    """Case à cocher d'un formulaire : vrai pour true, 1, on, oui, yes (ou le booléen JSON) ; tout le reste est faux."""
    if isinstance(valeur, bool):
        return valeur
    return isinstance(valeur, str) and valeur.strip().lower() in VRAIS


def verifier_ouverture(donnees, maintenant=None):
    """Erreurs de l'horodatage ``ouvert_le`` (affichage du formulaire, posé par le site) : {champ: message}, vide si tout va bien. Mêmes règles
    que le contact : absent ou illisible, expiré (plus de 24 h) ou dans le futur : ``ouvert_le`` ; moins de 3 s : ``non_field_errors``."""
    maintenant = maintenant or time.time()
    ouvert = donnees.get('ouvert_le')
    try:
        ouvert = float(ouvert) if isinstance(ouvert, (str, int, float)) and not isinstance(ouvert, bool) else None
    except ValueError:
        ouvert = None
    if ouvert is None or ouvert != ouvert or ouvert in (float('inf'), float('-inf')):
        return {'ouvert_le': "Le formulaire n'est pas valide : rechargez la page."}
    ecart = maintenant - ouvert
    if ecart < -60 or ecart > service_contact.DELAI_MAX:
        return {'ouvert_le': 'Le formulaire a expiré : rechargez la page.'}
    if ecart < service_contact.DELAI_MIN:
        return {'non_field_errors': 'Envoi trop rapide : patientez quelques secondes puis réessayez.'}
    return {}


def trop_gros(request, maximum):
    """Lève RequestDataTooBig si le corps annoncé dépasse `maximum` octets (contrôle AVANT toute lecture du corps)."""
    try:
        annonce = int(request.META.get('CONTENT_LENGTH') or 0)
    except ValueError:
        annonce = maximum + 1
    if annonce > maximum:
        raise RequestDataTooBig('corps trop gros')
