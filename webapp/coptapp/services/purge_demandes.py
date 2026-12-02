"""Purge RGPD des demandes d'adhésion du site refusées ou abandonnées (F-12b, F-70).

Une demande venue du site (``origine='site'``) renvoyée au demandeur ou supprimée, sans aucun changement depuis plus longtemps que la durée de
conservation, est effacée avec ses pièces (stockage privé ``media_prive``). La durée est réglée par ``DEMANDES_ABANDONNEES_CONSERVATION_MOIS``
(.env) : la valeur par défaut, 12 mois, est une PROPOSITION que la FENAMO doit fixer (voir ``docs/decisions.md``).

Jamais purgées : les demandes en cours de circuit (saisie, validée par la coordination), les associations actives, et toute association à laquelle
un membre, un engin, un paiement ou une nomination est rattaché. Chaque purge écrit UNE ligne de journal sans donnée personnelle (la référence
de suivi, aléatoire, et l'état seulement ; ni nom, ni e-mail, ni pièce).
"""
import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import ProtectedError
from django.utils import timezone

from compte.models import JournalAction
from compte.services.journal import journaliser
from coptapp.models import AssociationMembre, Membre, Moto

journal = logging.getLogger(__name__)
ETATS_PURGEABLES = ('renvoye', 'supprime')
CHAMPS_PIECES = ('piece_statuts', 'piece_agrement', 'piece_paiement', 'capture_justice', 'preuve_de_paiement')
MOIS_PAR_DEFAUT = 12
JOURS_PAR_MOIS = 30.4375


def duree_conservation_mois():
    return int(getattr(settings, 'DEMANDES_ABANDONNEES_CONSERVATION_MOIS', MOIS_PAR_DEFAUT))


def date_limite(mois, maintenant=None):
    return (maintenant or timezone.now()) - timedelta(days=round(mois * JOURS_PAR_MOIS))


def demandes_a_purger(mois, maintenant=None):
    """Demandes du site refusées ou abandonnées depuis plus de `mois` mois."""
    return AssociationMembre.objects.filter(origine='site', etat__in=ETATS_PURGEABLES, mise_a_jour__lt=date_limite(mois, maintenant)).order_by('pk')


def _rattachee(association):
    return (Membre.objects.filter(structure=association).exists() or Moto.objects.filter(structure=association).exists()
            or association.paiements.exists())


def purger_demandes_abandonnees(mois=None, simulation=False, maintenant=None):
    """Efface les demandes purgeables et leurs pièces. Retourne {concernees, purgees, conservees, pieces}. `simulation` : compte sans rien effacer.
    Une demande rattachée à des données (membre, engin, paiement) ou protégée par une clé étrangère est conservée (``conservees``)."""
    mois = duree_conservation_mois() if mois is None else mois
    if mois < 1:
        raise ValueError('La durée de conservation est de 1 mois au moins.')
    compteurs = {'concernees': 0, 'purgees': 0, 'conservees': 0, 'pieces': 0}
    for pk in list(demandes_a_purger(mois, maintenant).values_list('pk', flat=True)):
        compteurs['concernees'] += 1
        if simulation:
            continue
        fichiers = []
        try:
            with transaction.atomic():
                association = AssociationMembre.objects.select_for_update().get(pk=pk)
                if _rattachee(association):
                    compteurs['conservees'] += 1
                    continue
                fichiers = [getattr(association, champ) for champ in CHAMPS_PIECES if getattr(association, champ)]
                noms = [(f.storage, f.name) for f in fichiers]
                journaliser(None, JournalAction.Action.SUPPRESSION, association, avant={'etat': association.etat, 'origine': 'site'},
                            apres={'purge': True, 'effaces': len(noms)}, libelle=association.reference_suivi or f'demande {pk}',
                            motif=f'Purge RGPD : demande du site non aboutie, conservée plus de {mois} mois.')
                association.delete()
        except ProtectedError:
            compteurs['conservees'] += 1
            continue
        for stockage, nom in noms:  # après la validation de la base : une erreur de fichier ne défait pas la purge, elle est journalisée
            try:
                stockage.delete(nom)
                compteurs['pieces'] += 1
            except OSError as erreur:
                journal.error('Pièce non effacée lors de la purge (%s) : %s', type(erreur).__name__, nom)
        compteurs['purgees'] += 1
    return compteurs
