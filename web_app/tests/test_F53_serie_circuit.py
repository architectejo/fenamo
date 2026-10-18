"""Série temporelle du circuit (graphique du tableau de bord) : historique des états, service `serie`, vues, migration d'amorçage."""
import importlib
from datetime import date, datetime, time, timedelta

import pytest
from django.apps import apps as apps_django
from django.core.exceptions import PermissionDenied
from unittest import mock

from django.db import IntegrityError, connection, transaction
from django.db.models import QuerySet
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from compte import roles
from coptapp.models import HistoriqueEtatMembre, Membre
from coptapp.services import transitions as T
from coptapp.services.historique_etat import enregistrer_etat
from coptapp.services.serie_circuit import ETATS_SERIE, PeriodeInvalide, serie
from tests.conftest import forcer_etat
from tests.test_F02_droits_roles import _nommer, acteurs_roles, monde  # noqa: F401
from tests.test_plan_url import hachage_rapide, jeu  # noqa: F401


def _minuit(jour):
    return timezone.make_aware(datetime.combine(jour, time.min))


def _intervalle(membre, etat, depuis_jour, jusqu_jour=None):
    """Intervalle posé à la main : de minuit du jour `depuis_jour` (inclus) à minuit du jour `jusqu_jour` (exclu)."""
    HistoriqueEtatMembre.objects.create(
        membre=membre, etat=etat, depuis=_minuit(depuis_jour), jusqu_a=_minuit(jusqu_jour) if jusqu_jour else None)


@pytest.fixture
def histoire(monde):
    """Jeu connu : table d'historique vidée puis M (coordination P) saisi 40 j -> valide_antenne depuis 10 j ;
    P2 (P) actif depuis 100 j ; N (Q) actif depuis 50 j ; N2 (Q) renvoyé depuis 5 j."""
    aujourdhui = timezone.localdate()
    p2 = Membre.objects.create(nom='P2', province=monde['P'], antenne=monde['antenne_p'], etat='actif')
    HistoriqueEtatMembre.objects.all().delete()
    jour = lambda n: aujourdhui - timedelta(days=n)  # noqa: E731
    _intervalle(monde['M'], 'saisi', jour(40), jour(10))
    _intervalle(monde['M'], 'valide_antenne', jour(10))
    _intervalle(p2, 'actif', jour(100))
    _intervalle(monde['N'], 'actif', jour(50))
    _intervalle(monde['N2'], 'renvoye', jour(5))
    return {**monde, 'P2': p2, 'jour': jour, 'aujourdhui': aujourdhui}


def _valeur(resultat, etat, jour):
    return resultat['series'][etat][resultat['dates'].index(jour.isoformat())]


# ---------------------------------------------------------------- historique alimenté par le modèle et les transitions

def test_F53_historique_ouvert_a_la_creation_et_a_chaque_changement(monde, acteurs_roles):
    membre = Membre.objects.create(nom='Nouveau', province=monde['P'], antenne=monde['antenne_p'])
    assert [(h.etat, h.jusqu_a) for h in membre.historique_etats.order_by('id')] == [('saisi', None)]
    membre.nom = 'Nouveau 2'
    membre.save()
    assert membre.historique_etats.count() == 1  # pas de changement d'état : pas de ligne
    T.valider(acteurs_roles['VA'], membre)
    forcer_etat(membre, 'actif')  # écriture en masse (queryset.update)
    Membre.objects.filter(pk=membre.pk).update(nom='Autre nom')
    lignes = list(membre.historique_etats.order_by('id'))
    assert [h.etat for h in lignes] == ['saisi', 'valide_antenne', 'actif']
    assert [h.jusqu_a is None for h in lignes] == [False, False, True]
    assert lignes[0].jusqu_a == lignes[1].depuis  # aucun trou, aucun chevauchement


def test_F53_enregistrer_etat_est_idempotent(monde):
    n = HistoriqueEtatMembre.objects.count()
    assert enregistrer_etat([monde['M'].pk], monde['M'].etat) == 0
    assert HistoriqueEtatMembre.objects.count() == n


# ---------------------------------------------------------------- service : dates, pas, valeurs

def test_F53_serie_30_jours_pas_jour_sur_un_jeu_connu(histoire):
    r = serie(histoire['compte'], '30j')  # SU : tout
    jour, aujourdhui = histoire['jour'], histoire['aujourdhui']
    assert r['periode'] == '30j' and r['pas'] == 'jour' and len(r['dates']) == 30
    assert r['dates'][0] == jour(29).isoformat() and r['dates'][-1] == aujourdhui.isoformat()
    assert set(r['series']) == set(ETATS_SERIE) and all(len(v) == 30 for v in r['series'].values())
    assert r['derniere_mise_a_jour']
    assert _valeur(r, 'saisi', jour(29)) == 1 and _valeur(r, 'saisi', jour(11)) == 1  # M encore saisi la veille du changement
    assert _valeur(r, 'saisi', jour(10)) == 0 and _valeur(r, 'valide_antenne', jour(10)) == 1  # basculé à minuit : compté le jour même
    assert _valeur(r, 'actif', jour(29)) == 2 and _valeur(r, 'actif', aujourdhui) == 2  # P2 et N
    assert _valeur(r, 'renvoye', jour(6)) == 0 and _valeur(r, 'renvoye', jour(5)) == 1 and _valeur(r, 'renvoye', aujourdhui) == 1
    assert _valeur(r, 'valide_province', aujourdhui) == 0


def test_F53_serie_90_jours_pas_semaine(histoire):
    r = serie(histoire['compte'], '90j')
    assert r['pas'] == 'semaine' and len(r['dates']) == 13 and r['dates'][-1] == histoire['aujourdhui'].isoformat()
    jours = [date.fromisoformat(d) for d in r['dates']]
    assert {(b - a).days for a, b in zip(jours, jours[1:])} == {7}
    assert r['series']['actif'][0] == 1 and r['series']['actif'][-1] == 2  # P2 depuis 100 j ; N depuis 50 j


def test_F53_serie_12_mois_pas_mois_et_tout(histoire):
    r = serie(histoire['compte'], '12m')
    jours = [date.fromisoformat(d) for d in r['dates']]
    assert r['pas'] == 'mois' and len(jours) == 12 and jours[-1] == histoire['aujourdhui']
    assert all((j + timedelta(days=1)).day == 1 for j in jours[:-1])  # fins de mois
    assert len({(j.year, j.month) for j in jours}) == 12
    tout = serie(histoire['compte'], 'tout')  # premier historique : il y a 100 jours -> 4 ou 5 mois
    assert tout['pas'] == 'mois' and 4 <= len(tout['dates']) <= 5
    assert tout['series']['actif'][0] == 1 and tout['series']['actif'][-1] == 2


def test_F53_serie_tout_sans_historique_donne_un_point(monde):
    HistoriqueEtatMembre.objects.all().delete()
    r = serie(monde['compte'], 'tout')
    assert len(r['dates']) == 1 and all(v == [0] for v in r['series'].values())


# ---------------------------------------------------------------- droits et périmètre

def test_F53_serie_perimetre_par_role(histoire, acteurs_roles):
    aujourdhui = histoire['aujourdhui']
    va_q = _nommer(histoire, roles.VA, antenne=histoire['antenne_q'])

    def etats(compte):
        r = serie(compte, '30j')
        return [_valeur(r, e, aujourdhui) for e in ('actif', 'valide_antenne', 'renvoye')]

    assert etats(acteurs_roles['VA']) == [1, 1, 0]  # antenne P : M et P2, jamais Q
    assert etats(va_q) == [1, 0, 1]  # antenne Q : N et N2
    assert etats(acteurs_roles['VP']) == [1, 1, 0]  # coordination P
    for role in ('PR', 'VN'):
        assert etats(acteurs_roles[role]) == [2, 1, 1]  # national
    assert etats(histoire['compte']) == [2, 1, 1]  # SU


def test_F53_serie_refusee_a_ed_et_aux_comptes_inactifs(histoire, acteurs_roles):
    with pytest.raises(PermissionDenied):
        serie(acteurs_roles['ED'], '30j')
    inactif = acteurs_roles['VA']
    inactif.is_active = False
    with pytest.raises(PermissionDenied):
        serie(inactif, '30j')


def test_F53_serie_periode_invalide(histoire):
    for periode in ('', '7j', '30J', None, '1an'):
        with pytest.raises(PeriodeInvalide):
            serie(histoire['compte'], periode)


# ---------------------------------------------------------------- requêtes bornées

def test_F53_serie_requetes_bornees_quel_que_soit_le_nombre_de_membres(monde, acteurs_roles):
    def nombre(periode):
        with CaptureQueriesContext(connection) as c:
            serie(acteurs_roles['SU'] if 'SU' in acteurs_roles else monde['compte'], periode)
        return len(c)

    avant = {p: nombre(p) for p in ('30j', '90j', '12m', 'tout')}
    for i in range(40):
        m = Membre.objects.create(nom=f'Lot {i}', province=monde['P'], antenne=monde['antenne_p'])
        T.valider(acteurs_roles['VA'], m)
    apres = {p: nombre(p) for p in avant}
    assert apres == avant and max(avant.values()) <= 3, (avant, apres)


def test_F53_serie_va_requetes_bornees(monde, acteurs_roles):
    va = acteurs_roles['VA']
    for _ in range(2):  # le profil du compte est mémorisé sur l'objet : on le recharge pour mesurer le cas à froid
        va = type(va).objects.get(pk=va.pk)
        with CaptureQueriesContext(connection) as c:
            serie(va, 'tout')
    assert len(c) <= 4


# ---------------------------------------------------------------- vues

def test_F53_vue_serie_json_entetes_periode_et_methode(histoire, client):
    client.force_login(histoire['compte'])
    r = client.get(reverse('circuit-serie'), {'periode': '90j'})
    assert r.status_code == 200 and r['Content-Type'].startswith('application/json')
    assert 'private' in r['Cache-Control'] and 'no-store' in r['Cache-Control']
    corps = r.json()
    assert set(corps) == {'periode', 'pas', 'dates', 'series', 'derniere_mise_a_jour'} and corps['pas'] == 'semaine'
    assert client.get(reverse('circuit-serie')).json()['periode'] == '30j'  # défaut
    invalide = client.get(reverse('circuit-serie'), {'periode': 'nimporte'})
    assert invalide.status_code == 400 and 'no-store' in invalide['Cache-Control']
    assert client.post(reverse('circuit-serie')).status_code == 405


def test_F53_vues_refusees_a_ed_et_aux_anonymes(histoire, acteurs_roles, client):
    for nom in ('circuit-serie', 'circuit-graphique'):
        assert client.get(reverse(nom)).status_code == 302  # anonyme : connexion
    client.force_login(acteurs_roles['ED'])
    for nom in ('circuit-serie', 'circuit-graphique'):
        assert client.get(reverse(nom)).status_code == 403


def test_F53_vue_serie_ne_montre_que_le_perimetre_de_la_va(histoire, acteurs_roles, client):
    client.force_login(acteurs_roles['VA'])
    corps = client.get(reverse('circuit-serie'), {'periode': '30j'}).json()
    assert corps['series']['actif'][-1] == 1 and corps['series']['renvoye'][-1] == 0


def test_F53_vue_graphique_fragment_sans_ecriture(histoire, client):
    client.force_login(histoire['compte'])
    avant = HistoriqueEtatMembre.objects.count()
    for entetes in ({}, {'HTTP_HX_REQUEST': 'true'}):
        r = client.get(reverse('circuit-graphique'), **entetes)
        html = r.content.decode()
        assert r.status_code == 200 and '<html' not in html and reverse('circuit-serie') in html
        assert 'no-store' in r['Cache-Control']
    assert client.post(reverse('circuit-graphique')).status_code == 405
    assert HistoriqueEtatMembre.objects.count() == avant


# ---------------------------------------------------------------- migration d'amorçage (aller-retour)

def test_F53_migration_amorcage_aller_retour(monde):
    module = importlib.import_module('coptapp.migrations.0071_amorcer_historique_etat_membre')
    aujourdhui = timezone.localdate()
    creation = timezone.now() - timedelta(days=30)
    modification = aujourdhui - timedelta(days=12)
    saisi, actif, sans_dates = monde['M'], monde['N'], monde['N2']
    HistoriqueEtatMembre.objects.all().delete()
    Membre.objects.filter(pk__in=[saisi.pk, actif.pk]).update(updated=creation, mise_a_jour=modification)
    Membre.objects.filter(pk=sans_dates.pk).update(updated=None, mise_a_jour=None)
    HistoriqueEtatMembre.objects.all().delete()  # l'update d'état ci-dessus a pu ouvrir des lignes : on repart d'une table vide
    forcer_etat(sans_dates, 'valide_province')
    HistoriqueEtatMembre.objects.all().delete()

    module.amorcer(apps_django, None)
    lignes = {pk: list(HistoriqueEtatMembre.objects.filter(membre_id=pk).order_by('depuis', 'id')) for pk in (saisi.pk, actif.pk, sans_dates.pk)}
    assert [(h.etat, h.jusqu_a) for h in lignes[saisi.pk]] == [('saisi', None)]  # saisi : un intervalle depuis la création
    assert lignes[saisi.pk][0].depuis == creation
    assert [h.etat for h in lignes[actif.pk]] == ['saisi', 'actif']  # état courant depuis la dernière modification
    assert lignes[actif.pk][0].depuis == creation and lignes[actif.pk][0].jusqu_a == _minuit(modification) == lignes[actif.pk][1].depuis
    assert lignes[actif.pk][1].jusqu_a is None
    assert [h.etat for h in lignes[sans_dates.pk]] == ['valide_province']  # sans aucune date : l'instant de la migration
    assert all(sum(h.jusqu_a is None for h in ls) == 1 for ls in lignes.values())

    total = HistoriqueEtatMembre.objects.count()
    module.amorcer(apps_django, None)  # rejouable : rien n'est dupliqué
    assert HistoriqueEtatMembre.objects.count() == total
    module.vider(apps_django, None)  # retour arrière
    assert HistoriqueEtatMembre.objects.count() == 0
    module.amorcer(apps_django, None)  # puis de nouveau aller
    assert HistoriqueEtatMembre.objects.count() == total


# ---------------------------------------------------------------- intégrité : un seul intervalle ouvert, atomicité

def test_F53_contrainte_un_seul_intervalle_ouvert_par_membre(monde):
    membre = monde['M']
    assert membre.historique_etats.filter(jusqu_a__isnull=True).count() == 1
    with pytest.raises(IntegrityError), transaction.atomic():
        HistoriqueEtatMembre.objects.create(membre=membre, etat='actif', depuis=timezone.now())
    HistoriqueEtatMembre.objects.create(membre=membre, etat='actif', depuis=timezone.now(), jusqu_a=timezone.now())  # fermé : permis


def test_F53_enregistrer_etat_verrouille_les_intervalles_ouverts(monde):
    """select_for_update est demandé (SQLite l'ignore ; MySQL verrouille les lignes : deux écritures simultanées se suivent)."""
    with mock.patch.object(QuerySet, 'select_for_update', autospec=True, side_effect=QuerySet.select_for_update) as verrou:
        assert enregistrer_etat([monde['M'].pk], 'actif') == 1
    assert verrou.called
    assert monde['M'].historique_etats.filter(jusqu_a__isnull=True).count() == 1


def test_F53_echec_de_l_historique_annule_le_changement_d_etat_update(monde):
    membre = monde['M']
    avant = membre.etat
    with mock.patch('coptapp.services.historique_etat.enregistrer_etat', side_effect=RuntimeError('panne')):
        with pytest.raises(RuntimeError):
            Membre.objects.filter(pk=membre.pk).update(etat='actif')
    membre.refresh_from_db()
    assert membre.etat == avant
    assert membre.historique_etats.filter(jusqu_a__isnull=True).count() == 1


def test_F53_echec_de_l_historique_annule_le_changement_d_etat_update_herite(monde):
    membre = monde['M']
    avant = membre.etat
    with mock.patch('coptapp.services.historique_etat.enregistrer_etat', side_effect=RuntimeError('panne')):
        with pytest.raises(RuntimeError):
            Membre.objects.filter(pk=membre.pk).update(is_validate2=True)
    membre.refresh_from_db()
    assert membre.etat == avant and membre.is_validate2 is False


def test_F53_echec_de_l_historique_annule_le_changement_d_etat_save(monde):
    membre = Membre.objects.get(pk=monde['M'].pk)
    avant = membre.etat
    membre.etat = 'actif'
    with mock.patch('coptapp.services.historique_etat.enregistrer_etat', side_effect=RuntimeError('panne')):
        with pytest.raises(RuntimeError):
            membre.save()
    assert Membre.objects.get(pk=membre.pk).etat == avant
