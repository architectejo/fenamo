"""Alerte d'abus de la vérification publique (S-03, § 2.4) : trop de réponses « inconnu » dans l'heure (énumération d'identifiants).

Le seuil est réglé par ``VERIFICATION_ALERTE_INCONNU_PAR_HEURE`` (``.env`` ; 0 = aucune alerte). Au franchissement, UNE alerte par heure
civile : une ligne au journal ``api.verification`` et une notification sans destinataire nominatif (vue par le super-utilisateur et le
président). Elle ne contient aucune valeur saisie ni adresse : seulement le nombre. Le comptage vient de ``VerificationPublique``."""
import logging
import time
from datetime import timedelta

from django.conf import settings
from django.core.cache import caches
from django.db import DatabaseError
from django.utils import timezone

logger = logging.getLogger('api.verification')
TITRE = 'Vérification publique : trop de réponses « inconnu »'


def controler_seuil(maintenant=None):
    """Appelée après chaque réponse « inconnu ». Retourne le nombre d'« inconnu » de l'heure si une alerte vient d'être émise, sinon None."""
    from coptapp.models import Notification, VerificationPublique
    seuil = int(getattr(settings, 'VERIFICATION_ALERTE_INCONNU_PAR_HEURE', 0) or 0)
    if seuil <= 0:
        return None
    maintenant = maintenant or timezone.now()
    nombre = VerificationPublique.objects.filter(resultat='inconnu', horodatage__gte=maintenant - timedelta(hours=1)).count()
    if nombre < seuil:
        return None
    cle = f'verification-alerte:{int(time.time() // 3600)}'
    try:
        if not caches['limites'].add(cle, 1, 3600 + 5):
            return None  # déjà alertée dans cette heure
    except DatabaseError as erreur:
        logger.error("Compteur d'alerte indisponible (%s) : alerte émise sans déduplication.", erreur)
    logger.warning("Vérification publique : %s réponses « inconnu » en une heure (seuil %s) : énumération possible.", nombre, seuil)
    Notification.objects.create(titre=TITRE, description=f'{nombre} vérifications publiques sans résultat en une heure (seuil : {seuil}). '
                                                         "Possible tentative d'énumération d'identifiants ; consulter le journal « api.verification ».")
    return nombre
