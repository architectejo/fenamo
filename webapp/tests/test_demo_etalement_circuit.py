"""Jeu de démonstration étalé sur ~6 mois : historique d'états cohérent et courbes non plates du graphique du circuit."""
import io

import pytest
from django.core.management import call_command
from django.utils import timezone

from compte.models import Compte
from coptapp.models import HistoriqueEtatMembre, Membre
from coptapp.services.serie_circuit import ETATS_SERIE, serie
from tests.test_plan_url import hachage_rapide  # noqa: F401

PETIT = ('--associations', '8', '--membres', '40', '--engins', '5')


@pytest.fixture(autouse=True)
def reglages(settings, tmp_path):
    settings.DEBUG = True
    settings.MEDIA_ROOT = tmp_path / 'media'
    settings.PRIVATE_MEDIA_ROOT = tmp_path / 'media_prive'


def _lancer(*args):
    sortie = io.StringIO()
    call_command('charger_donnees_demo', *args, stdout=sortie)
    return sortie.getvalue()


@pytest.mark.django_db
def test_F53_demo_historique_coherent_un_intervalle_ouvert_etat_final_egal_etat():
    _lancer(*PETIT)
    maintenant = timezone.now()
    for membre in Membre.objects.filter(idf__startswith='DEMO'):
        lignes = list(membre.historique_etats.order_by('depuis', 'id'))
        assert lignes and [h.jusqu_a is None for h in lignes] == [False] * (len(lignes) - 1) + [True], membre.idf
        assert lignes[-1].etat == membre.etat
        for a, b in zip(lignes, lignes[1:]):
            assert a.jusqu_a == b.depuis and a.depuis < b.depuis  # dates croissantes, sans trou ni chevauchement
        assert lignes[-1].depuis <= maintenant and lignes[0].depuis == membre.updated


@pytest.mark.django_db
def test_F53_demo_serie_montre_plusieurs_etapes_a_des_dates_differentes():
    _lancer(*PETIT)
    su = Compte.objects.create_superuser('su-demo-test', 's@example.invalid', 'x')
    r = serie(su, 'tout')
    assert len(r['dates']) >= 5  # ~6 mois : au moins 5 points mensuels
    non_nulles = [e for e in ETATS_SERIE if any(r['series'][e])]
    assert len(non_nulles) >= 4, r['series']
    assert len(set(r['series']['actif'])) > 2 and len(set(r['series']['saisi'])) > 2  # de vraies courbes, pas des lignes plates
    assert r['series']['actif'][0] <= r['series']['actif'][-1]  # les actifs s'accumulent
    r30 = serie(su, '90j')
    assert len(set(r30['series']['saisi'] + r30['series']['actif'])) > 3


@pytest.mark.django_db
def test_F53_demo_sans_etalement_garde_une_seule_ligne_recente_par_membre():
    _lancer('--sans-etalement', *PETIT)
    for membre in Membre.objects.filter(idf__startswith='DEMO'):
        assert membre.historique_etats.count() == 1 and membre.historique_etats.get().etat == membre.etat


@pytest.mark.django_db
def test_F53_demo_reinitialiser_purge_l_historique_et_garde_celui_des_autres():
    reel = Membre.objects.create(nom='Fiche non démo', idf='MBR0000001')
    _lancer(*PETIT)
    assert HistoriqueEtatMembre.objects.filter(membre__idf__startswith='DEMO').exists()
    _lancer('--reinitialiser', *PETIT)
    assert HistoriqueEtatMembre.objects.filter(membre_id=reel.pk).count() == 1  # intact
    assert HistoriqueEtatMembre.objects.exclude(membre_id=reel.pk).exclude(membre__idf__startswith='DEMO').count() == 0
    assert Membre.objects.filter(idf__startswith='DEMO').count() == HistoriqueEtatMembre.objects.filter(
        membre__idf__startswith='DEMO', jusqu_a__isnull=True).count()  # un seul intervalle ouvert par membre, après rechargement
