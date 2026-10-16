"""Lot 3, RGPD : purge des demandes d'adhésion du site refusées ou abandonnées et de leurs pièces (F-12b, F-70). Données fictives."""
from datetime import timedelta
from io import StringIO

import pytest
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from compte.models import JournalAction
from coptapp.models import AssociationMembre, Paiement
from coptapp.services import purge_demandes as svc


@pytest.fixture
def prive(settings, tmp_path):
    settings.PRIVATE_MEDIA_ROOT = tmp_path / 'media_prive'
    return tmp_path / 'media_prive'


def demande(prive, etat='renvoye', origine='site', mois=13, sigle='AFI', **champs):
    a = AssociationMembre.objects.create(nom=f'Association {sigle}', sigle=sigle, origine=origine, etat=etat, mail_demandeur='secret@example.invalid',
                                         num_justice=f'F92-{sigle}', **champs)
    a.piece_statuts.save('statuts.pdf', ContentFile(b'%PDF-1.4 fictif'), save=False)
    a.piece_agrement.save('agrement.pdf', ContentFile(b'%PDF-1.4 fictif'), save=False)
    a.save()
    AssociationMembre.objects.filter(pk=a.pk).update(mise_a_jour=timezone.now() - timedelta(days=round(mois * 30.4375)))
    return a


def fichiers(prive):
    return sorted(p.name for p in prive.rglob('*') if p.is_file()) if prive.exists() else []


def test_purge_efface_la_demande_refusee_ancienne_et_ses_pieces(db, prive):
    a = demande(prive)
    assert len(fichiers(prive)) == 2
    r = svc.purger_demandes_abandonnees(mois=12)
    assert r == {'concernees': 1, 'purgees': 1, 'conservees': 0, 'pieces': 2}
    assert not AssociationMembre.objects.filter(pk=a.pk).exists() and fichiers(prive) == []


def test_purge_demande_supprimee_comprise_mais_pas_les_autres_etats_ni_les_internes_ni_les_recentes(db, prive):
    ancienne_supprimee = demande(prive, etat='supprime', sigle='SUP')
    gardees = [demande(prive, etat='saisi', sigle='SAI'), demande(prive, etat='valide_province', sigle='VPR'), demande(prive, etat='actif', sigle='ACT'),
               demande(prive, origine='interne', sigle='INT'), demande(prive, mois=11, sigle='REC')]
    r = svc.purger_demandes_abandonnees(mois=12)
    assert r['purgees'] == 1 and not AssociationMembre.objects.filter(pk=ancienne_supprimee.pk).exists()
    assert AssociationMembre.objects.filter(pk__in=[g.pk for g in gardees]).count() == 5
    assert len(fichiers(prive)) == 10  # les pièces des demandes conservées sont intactes


def test_duree_reglable_par_le_parametre_et_par_le_reglage(db, prive, settings):
    demande(prive, mois=7)
    assert svc.purger_demandes_abandonnees(mois=12)['purgees'] == 0
    settings.DEMANDES_ABANDONNEES_CONSERVATION_MOIS = 6
    assert svc.duree_conservation_mois() == 6 and svc.purger_demandes_abandonnees()['purgees'] == 1


def test_duree_par_defaut_proposee_12_mois(db, settings):
    del settings.DEMANDES_ABANDONNEES_CONSERVATION_MOIS
    assert svc.duree_conservation_mois() == 12


def test_une_demande_rattachee_a_un_paiement_est_conservee(db, prive):
    a = demande(prive)
    Paiement.objects.create(type='adhesion', montant=50000, association=a, fournisseur='simulation')
    r = svc.purger_demandes_abandonnees(mois=12)
    assert r['purgees'] == 0 and r['conservees'] == 1 and AssociationMembre.objects.filter(pk=a.pk).exists() and len(fichiers(prive)) == 2


def test_journal_une_ligne_sans_donnee_personnelle(db, prive):
    a = demande(prive)
    reference = a.reference_suivi
    svc.purger_demandes_abandonnees(mois=12)
    lignes = JournalAction.objects.filter(action='suppression')
    assert lignes.count() == 1
    ligne = lignes.get()
    assert ligne.objet_libelle == reference and ligne.apres == {'purge': True, 'effaces': 2} and 'RGPD' in ligne.motif
    brut = ' '.join(str(v) for v in (ligne.objet_libelle, ligne.avant, ligne.apres, ligne.motif))
    assert 'secret@example.invalid' not in brut and 'Association AFI' not in brut and 'F92-AFI' not in brut and 'statuts' not in brut


def test_simulation_ne_supprime_rien(db, prive):
    a = demande(prive)
    assert svc.purger_demandes_abandonnees(mois=12, simulation=True) == {'concernees': 1, 'purgees': 0, 'conservees': 0, 'pieces': 0}
    assert AssociationMembre.objects.filter(pk=a.pk).exists() and len(fichiers(prive)) == 2 and not JournalAction.objects.filter(action='suppression').exists()


def test_duree_inferieure_a_un_mois_refusee(db):
    with pytest.raises(ValueError):
        svc.purger_demandes_abandonnees(mois=0)


def test_commande_dry_run_puis_reelle(db, prive):
    demande(prive)
    sortie = StringIO()
    call_command('purger_demandes_abandonnees', '--dry-run', stdout=sortie)
    assert '1 demande(s) seraient purgées' in sortie.getvalue() and AssociationMembre.objects.count() == 1
    sortie = StringIO()
    call_command('purger_demandes_abandonnees', '--mois', '12', stdout=sortie)
    assert '1 demande(s) purgée(s)' in sortie.getvalue() and AssociationMembre.objects.count() == 0


def test_commande_duree_invalide(db):
    with pytest.raises(CommandError):
        call_command('purger_demandes_abandonnees', '--mois', '0', stdout=StringIO())
