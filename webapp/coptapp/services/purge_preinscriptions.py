"""Purge RGPD des pré-enregistrements (F-20e, F-70).

Effacés, pièces comprises (photo, sa vignette et pièce d'identité du stockage privé) :
- les pré-enregistrements absents, annulés ou expirés, ``PREINSCRIPTION_CONSERVATION_CLOTURE_JOURS`` jours (90) après leur clôture ;
- les pré-enregistrements confirmés, ``PREINSCRIPTION_CONSERVATION_CONFIRMEE_JOURS`` jours (30) après la création de la fiche membre.
Jamais purgés : les pré-enregistrements programmés. La fiche du membre n'est pas touchée (ses pièces sont des copies). Durées PROPOSÉES, à
fixer par la FENAMO. Une ligne de journal par purge, SANS donnée personnelle (code de suivi aléatoire et nombre de pièces seulement).
"""
import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from compte.models import JournalAction
from compte.services.journal import journaliser
from coptapp.models import Preinscription
from coptapp.validators import nom_vignette

journal = logging.getLogger(__name__)
ETATS_CLOTURES = ('absente', 'annulee', 'expiree')


def jours_cloture():
    return int(getattr(settings, 'PREINSCRIPTION_CONSERVATION_CLOTURE_JOURS', 90))


def jours_confirmee():
    return int(getattr(settings, 'PREINSCRIPTION_CONSERVATION_CONFIRMEE_JOURS', 30))


def preinscriptions_a_purger(instant=None):
    instant = instant or timezone.now()
    from django.db.models import Q
    return Preinscription.objects.filter(
        Q(etat__in=ETATS_CLOTURES, cloturee_le__lt=instant - timedelta(days=jours_cloture()))
        | Q(etat='confirmee', traitee_le__lt=instant - timedelta(days=jours_confirmee()))).order_by('pk')


def purger_preinscriptions(simulation=False, instant=None):
    """Efface les pré-enregistrements purgeables et leurs pièces. Retourne {concernees, purgees, pieces}. `simulation` : compte sans effacer."""
    if jours_cloture() < 1 or jours_confirmee() < 1:
        raise ValueError('Les durées de conservation sont de 1 jour au moins.')
    compteurs = {'concernees': 0, 'purgees': 0, 'pieces': 0}
    for pk in list(preinscriptions_a_purger(instant).values_list('pk', flat=True)):
        compteurs['concernees'] += 1
        if simulation:
            continue
        with transaction.atomic():
            pre = Preinscription.objects.select_for_update().select_related('antenne', 'antenne__coordination').filter(pk=pk).first()
            if pre is None:
                continue
            noms = []
            if pre.photo:
                noms += [(pre.photo.storage, pre.photo.name), (pre.photo.storage, nom_vignette(pre.photo.name))]
            if pre.piece_identite:
                noms.append((pre.piece_identite.storage, pre.piece_identite.name))
            journaliser(None, JournalAction.Action.SUPPRESSION_DEFINITIVE, pre, avant={'etat': pre.etat},
                        apres={'purge': True, 'effaces': len(noms)}, libelle=pre.code_suivi, antenne=pre.antenne,
                        coordination=pre.antenne.coordination, motif='Purge RGPD : pré-enregistrement conservé au-delà de la durée prévue.')
            pre.delete()
        for stockage, nom in noms:  # après la validation de la base : une erreur de fichier ne défait pas la purge, elle est journalisée
            try:
                if stockage.exists(nom):
                    stockage.delete(nom)
                    compteurs['pieces'] += 1
            except OSError as erreur:
                journal.error('Pièce non effacée lors de la purge (%s) : %s', type(erreur).__name__, nom)
        compteurs['purgees'] += 1
    return compteurs
