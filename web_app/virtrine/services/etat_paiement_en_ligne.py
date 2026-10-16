"""Lecture de l'état du paiement en ligne (F-65, écran « Paiement en ligne », super-utilisateur seul) : lecture seule, aucune écriture.

``etat_paiement_en_ligne`` rassemble ce que l'écran montre : l'interrupteur, qui l'a changé et quand (d'après le journal F-70), le montant
demandé (lu dans les tarifs, F-66), la présence du prestataire, les paiements reçus et en attente, et ce qui BLOQUE l'activation.
"""
import logging

from django.contrib.contenttypes.models import ContentType

from compte.models import JournalAction
from compte.services.journal import identifiant_affichable
from coptapp.models import Paiement
from coptapp.services.paiement import TarifAbsent, montant_du
from coptapp.services.paiement.erreurs import FournisseurNonAutorise
from coptapp.services.paiement.fournisseurs import obtenir_fournisseur
from coptapp.services.tarifs import tarif_en_vigueur
from virtrine.models import Config

journal = logging.getLogger(__name__)
CHAMP = 'paiement_en_ligne_actif'
HISTORIQUE = 5
RECHERCHE = 30


def _nom(auteur):
    return (auteur.get_full_name() or identifiant_affichable(auteur)) if auteur else ''


def _prestataire_pret():
    """Vrai si un fournisseur de paiement est utilisable (clés FlexPaie présentes, ou simulation en développement)."""
    try:
        obtenir_fournisseur()
    except FournisseurNonAutorise as erreur:
        journal.info("Prestataire de paiement non prêt : %s", erreur)
        return False
    return True


def etat_paiement_en_ligne():
    """Dictionnaire pour le gabarit : ``actif``, ``depuis``, ``par``, ``motif`` (None / '' sans trace au journal), ``historique`` (5 dernières
    bascules : ``{actif, par, date, motif}``), ``enregistrement`` et ``adhesion`` (TarifFrais en vigueur ou None), ``montant_total`` (entier ou
    None si un montant n'est pas fixé), ``prestataire_pret``, ``recus`` et ``en_attente`` (nombres), ``blocages`` (liste de codes
    ``montant`` et ``prestataire``) et ``peut_activer``. Ne crée jamais la ligne de configuration."""
    config = Config.objects.order_by('pk').first()
    actif = bool(config and config.paiement_en_ligne_actif)
    etat = {'actif': actif, 'depuis': None, 'par': '', 'motif': '', 'historique': []}
    if config is not None:
        lignes = (JournalAction.objects.filter(action=JournalAction.Action.MODIFICATION, objet_id=config.pk,
                                               objet_type=ContentType.objects.get_for_model(Config, for_concrete_model=False))
                  .select_related('auteur').order_by('-date', '-id')[:RECHERCHE])
        for ligne in lignes:
            apres = ligne.apres or {}
            if CHAMP in (apres.get('champs_modifies') or []):
                etat['historique'].append({'actif': bool(apres.get(CHAMP)), 'par': _nom(ligne.auteur), 'date': ligne.date, 'motif': ligne.motif})
                if len(etat['historique']) == HISTORIQUE:
                    break
    if etat['historique']:
        derniere = etat['historique'][0]
        etat['depuis'], etat['par'], etat['motif'] = derniere['date'], derniere['par'], derniere['motif']
    etat['enregistrement'] = tarif_en_vigueur('enregistrement')
    etat['adhesion'] = tarif_en_vigueur('adhesion')
    try:
        etat['montant_total'] = montant_du('adhesion')
    except TarifAbsent:
        etat['montant_total'] = None
    etat['prestataire_pret'] = _prestataire_pret()
    etat['recus'] = Paiement.objects.filter(statut='reussi').count()
    etat['en_attente'] = Paiement.objects.filter(statut__in=('initie', 'en_attente')).count()
    etat['blocages'] = [code for code, vrai in (('montant', etat['montant_total'] is None), ('prestataire', not etat['prestataire_pret'])) if vrai]
    etat['peut_activer'] = not etat['blocages']
    return etat
