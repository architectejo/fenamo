"""Lot 3, A1 : GET /api/v1/site/associations/ et associations/<slug>/ (annuaire public, liste blanche, filtres, fuites, ordre des contrôles)."""
import pytest

from coptapp.models import Antenne, AssociationMembre, Membre, Province
from tests.utiles_api_lot3 import (BASE, aplatir, cache_propre, cle, corps, get, hachage_rapide, jeu, regler, stockage_temporaire,  # noqa: F401
                                   verrouiller)

SENTINELLES = {'adresse': 'ADRESSE-SENTINELLE', 'adresse_siege': 'SIEGE-SENTINELLE', 'phone': '+243990000042', 'email': 'sentinelle@example.invalid',
               'nom_responsable': 'RESPONSABLE-SENTINELLE', 'mail_demandeur': 'demandeur-sentinelle@example.invalid',
               'twitter': 'TWITTER-SENTINELLE', 'facebook': 'FACEBOOK-SENTINELLE', 'motif_renvoi': 'MOTIF-SENTINELLE'}
CHAMPS_LISTE = {'slug', 'nom', 'sigle', 'f92', 'qualite', 'coordination', 'etat', 'logo'}
CHAMPS_FICHE = CHAMPS_LISTE | {'ville_siege', 'membres_actifs', 'mise_a_jour'}


@pytest.fixture
def monde(db):
    p = Province.objects.create(nom='Province Un', sigle='P1', code='PU')
    q = Province.objects.create(nom='Province Deux', sigle='P2', code='PD')
    a = Antenne.objects.create(nom='Antenne Une', coordination=p, code='PU-A')
    b = Antenne.objects.create(nom='Antenne Deux', coordination=q, code='PD-A')

    def asso(nom, sigle, antenne, province, **kw):
        return AssociationMembre.objects.create(nom=nom, sigle=sigle, antenne=antenne, province=province, etat='actif', num_justice='F92-' + sigle,
                                                ville_siege='Kinshasa', **SENTINELLES, **kw)
    monde = {'p': p, 'q': q, 'a': asso('Alpha Motards', 'ALP', a, p, qualite='fondateur'), 'b': asso('Beta Taximen', 'BET', b, q, qualite='effectif'),
             'saisi': asso('Gamma Saisi', 'GAM', a, p), 'suspendue': asso('Delta Suspendue', 'DEL', a, p, statut_charte='suspendue')}
    AssociationMembre.objects.filter(pk=monde['saisi'].pk).update(etat='saisi')
    return monde


# ---------------------------------------------------------------- nominal et liste blanche

def test_S02_liste_nominale_seulement_actives_charte_active(client, cle, monde):
    r = get(client, 'associations/', cle)
    assert r.status_code == 200 and 'Set-Cookie' not in r.headers and 'no-cache' in r['Cache-Control']
    c = corps(r)
    assert (c['total'], c['page'], c['pages']) == (2, 1, 1)
    assert [e['sigle'] for e in c['resultats']] == ['ALP', 'BET']  # ni saisie, ni charte suspendue
    e = c['resultats'][0]
    assert set(e) == CHAMPS_LISTE
    assert e['coordination'] == {'code': 'PU', 'nom': 'Province Un'} and e['f92'] == 'F92-ALP' and e['qualite'] == 'fondateur'
    assert e['etat'] == 'active' and e['logo'] is None and e['slug'] == monde['a'].slug


def test_S02_fiche_nominale_champs_exacts_et_membres_actifs(client, cle, monde):
    Membre.objects.create(nom='M1', structure=monde['a'], etat='actif')
    Membre.objects.create(nom='M2', structure=monde['a'], etat='actif')
    Membre.objects.create(nom='M3', structure=monde['a'], etat='saisi')
    r = get(client, f"associations/{monde['a'].slug}/", cle)
    assert r.status_code == 200
    c = corps(r)
    assert set(c) == CHAMPS_FICHE and c['membres_actifs'] == 2 and c['ville_siege'] == 'Kinshasa' and c['mise_a_jour'].startswith('20')


def test_S02_aucune_donnee_interdite_liste_et_fiche(client, cle, monde):
    for chemin in ('associations/', f"associations/{monde['a'].slug}/"):
        brut = aplatir(corps(get(client, chemin, cle)))
        for sentinelle in ('SENTINELLE', 'sentinelle', '+243990000042'):
            assert sentinelle not in brut, (chemin, sentinelle)
        for interdit in ('"id"', '"pk"', '"users"', 'responsable', 'piece', 'adresse', 'phone', 'telephone', 'mail'):
            assert interdit not in brut, (chemin, interdit)


@pytest.mark.parametrize('valeur', ['ADRESSE-SENTINELLE', 'SIEGE-SENTINELLE', '+243990000042', 'sentinelle@example.invalid',
                                    'RESPONSABLE-SENTINELLE', 'demandeur-sentinelle@example.invalid', 'TWITTER-SENTINELLE', 'MOTIF-SENTINELLE'])
def test_S02_champ_par_champ_interdit_absent(client, cle, monde, valeur):
    assert valeur not in aplatir(corps(get(client, f"associations/{monde['a'].slug}/", cle)))
    assert valeur not in aplatir(corps(get(client, 'associations/', cle)))


def test_S02_fiche_jamais_par_cle_primaire_et_inactives_404_identique(client, cle, monde):
    inconnu = corps(get(client, 'associations/inconnue/', cle))
    for chemin in (f"associations/{monde['a'].pk}/", f"associations/{monde['saisi'].slug}/", f"associations/{monde['suspendue'].slug}/",
                   'associations/inconnue/'):
        r = get(client, chemin, cle)
        assert r.status_code == 404 and corps(r) == inconnu == {'detail': 'Introuvable.'}, chemin


def test_S02_xss_nom_renvoye_tel_quel_en_json(client, cle, monde):
    AssociationMembre.objects.filter(pk=monde['a'].pk).update(nom='<script>alert(1)</script>')
    r = get(client, 'associations/', cle)
    assert r['Content-Type'].startswith('application/json') and '<script>alert(1)</script>' in corps(r)['resultats'][0]['nom']  # le site échappe


# ---------------------------------------------------------------- filtres et pagination

def test_S02_filtres_q_coordination_qualite(client, cle, monde):
    assert [e['sigle'] for e in corps(get(client, 'associations/', cle, q='beta'))['resultats']] == ['BET']
    assert [e['sigle'] for e in corps(get(client, 'associations/', cle, q='ALP'))['resultats']] == ['ALP']
    assert [e['sigle'] for e in corps(get(client, 'associations/', cle, coordination='pd'))['resultats']] == ['BET']
    assert [e['sigle'] for e in corps(get(client, 'associations/', cle, qualite='fondateur'))['resultats']] == ['ALP']
    assert corps(get(client, 'associations/', cle, coordination='ZZ'))['total'] == 0


@pytest.mark.parametrize('params,champ', [({'q': 'a'}, 'q'), ({'q': 'x' * 101}, 'q'), ({'qualite': 'roi'}, 'qualite'),
                                          ({'coordination': 'ab cd!'}, 'coordination'), ({'taille': '0'}, 'taille'), ({'taille': '51'}, 'taille'),
                                          ({'page': 'x'}, 'page')])
def test_S02_parametres_invalides_400_par_champ(client, cle, monde, params, champ):
    r = get(client, 'associations/', cle, **params)
    assert r.status_code == 400 and list(corps(r)) == [champ] and isinstance(corps(r)[champ], list)


def test_S02_pagination_et_page_hors_limite_404(client, cle, monde):
    c = corps(get(client, 'associations/', cle, taille=1, page=2))
    assert (c['total'], c['pages'], [e['sigle'] for e in c['resultats']]) == (2, 2, ['BET'])
    assert get(client, 'associations/', cle, taille=1, page=3).status_code == 404


def test_S02_requetes_constantes_sans_n_plus_un(client, cle, monde, django_assert_num_queries):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext
    with CaptureQueriesContext(connection) as avant:
        get(client, 'associations/', cle)
    for i in range(5):
        AssociationMembre.objects.create(nom=f'Extra {i}', sigle=f'X{i}', antenne=monde['monde_a'] if 'monde_a' in monde else None, province=monde['p'],
                                         etat='actif')
    with django_assert_num_queries(len(avant)):
        assert corps(get(client, 'associations/', cle))['total'] == 7


# ---------------------------------------------------------------- clé, débit, méthode, verrou, mode exemple

@pytest.mark.parametrize('chemin', ['associations/', 'associations/alpha/'])
def test_S02_cle_absente_ou_invalide_401(client, monde, cle, chemin):
    assert get(client, chemin).status_code == 401
    assert get(client, chemin, cle[:-3] + 'xyz').status_code == 401


@pytest.mark.parametrize('chemin', ['associations/', 'associations/alpha/'])
def test_S02_methodes_autres_que_get_405(client, cle, chemin):
    for methode in ('post', 'put', 'delete'):
        r = getattr(client, methode)(BASE + chemin, HTTP_X_SITE_KEY=cle)
        assert r.status_code == 405 and r['Allow'] == 'GET'


def test_S02_limite_de_debit_429_avant_methode(client, cle, settings):
    settings.SITE_API_LIMITE_GET = 1
    assert get(client, 'associations/', cle).status_code == 200
    r = get(client, 'associations/', cle)
    assert r.status_code == 429 and int(r['Retry-After']) >= 1


@pytest.mark.parametrize('chemin', ['associations/', 'associations/alpha/'])
def test_S02_application_verrouillee_503_avant_la_cle(client, jeu, cle, chemin):
    verrouiller(jeu)
    for entetes in ({}, {'HTTP_X_SITE_KEY': cle}):
        r = client.get(BASE + chemin, **entetes)
        assert r.status_code == 503 and corps(r)['statut'] == 'suspendu'


@pytest.mark.parametrize('chemin', ['associations/', 'associations/alpha/'])
def test_S02_mode_exemple_403_inactif_avant_parametres_et_404(client, cle, monde, chemin):
    regler(donnees_reelles_actif=False)
    r = get(client, chemin, cle, q='x')  # paramètre invalide : le 403 passe avant le 400
    assert r.status_code == 403 and corps(r) == {'statut': 'inactif', 'detail': 'Données réelles désactivées.'}
