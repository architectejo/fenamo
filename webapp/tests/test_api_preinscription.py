"""Lot pré-enregistrement, T3 : API /api/v1/site/preinscription/* (antennes, dépôt, suivi, annulation, report) et associations/?antenne=.
Données fictives. Tests de base : le testeur fait la recette."""
import json
import re
import time

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from compte.models import Compte, Nomination
from coptapp.models import Antenne, ConfigPreinscriptionAntenne, Preinscription, Province
from tests.utiles_api_lot3 import BASE, aplatir, cache_propre, cle, corps, get, hachage_rapide, jeu, regler, stockage_temporaire, verrouiller  # noqa: F401
from tests.utiles_compression import jpeg

URL = BASE + 'preinscription/'
INTERDITS = ('Mukendi', 'Kalala', 'Jean', '1990', '812345678', 'example.invalid', 'homme', 'empreinte', 'capacite')


@pytest.fixture
def monde(db):
    p = Province.objects.create(nom='Coordination fictive', code='KZ')
    a = Antenne.objects.create(nom='Antenne Un', code='AN1', coordination=p, type='commune')
    Antenne.objects.create(nom='Antenne Fermee', code='AN2', coordination=p)
    ConfigPreinscriptionAntenne.objects.create(antenne=a, actif=True, capacite_jour=2, adresse_bureau='1 avenue fictive', horaires='8h-15h')
    return {'p': p, 'a': a}


def formulaire(**autres):
    base = {'nom': 'Mukendi', 'postnom': 'Kalala', 'prenom': 'Jean', 'genre': 'homme', 'date_naissance': '1990-05-17',
            'telephone': '+243 81 234 56 78', 'mail': 'jean@example.invalid', 'qualite': 'motard', 'coordination': 'KZ', 'antenne': 'AN1',
            'consentement': 'true', 'site_web': '', 'ouvert_le': str(time.time() - 30)}
    base.update(autres)
    return {k: v for k, v in base.items() if v is not None}


def deposer(client, cle_=None, **autres):
    return client.post(URL, formulaire(**autres), **({'HTTP_X_SITE_KEY': cle_} if cle_ else {}))


def action(client, cle_, chemin, code, telephone='+243812345678'):
    return client.post(URL + chemin + '/', json.dumps({'code': code, 'telephone': telephone}), content_type='application/json', HTTP_X_SITE_KEY=cle_)


# ---------------------------------------------------------------- antennes

def test_F20b_api_antennes_ouvertes_sans_capacite(client, cle, monde):
    r = get(client, 'preinscription/antennes/', cle)
    assert r.status_code == 200 and r['Cache-Control'] == 'no-cache'
    liste = corps(r)
    assert [a['code'] for a in liste] == ['AN1']  # AN2 fermée : absente
    assert set(liste[0]) == {'code', 'nom', 'type', 'coordination', 'adresse_bureau', 'horaires', 'prochaine_date'}
    assert 'capacite' not in r.content.decode()


def test_F20b_api_antennes_cle_absente_et_methode_et_verrou(client, cle, monde, jeu):
    assert client.get(BASE + 'preinscription/antennes/').status_code == 401
    assert client.get(BASE + 'preinscription/antennes/', HTTP_X_SITE_KEY='fsk_00000000_faux').status_code == 401
    r = client.post(BASE + 'preinscription/antennes/', HTTP_X_SITE_KEY=cle)
    assert r.status_code == 405 and r['Allow'] == 'GET'
    verrouiller(jeu)
    assert get(client, 'preinscription/antennes/', cle).status_code == 503


def test_F20b_api_mode_exemple_403_inactif(client, cle, monde):
    regler(donnees_reelles_actif=False)
    assert get(client, 'preinscription/antennes/', cle).status_code == 403
    r = deposer(client, cle)
    assert r.status_code == 403 and corps(r)['statut'] == 'inactif' and not Preinscription.objects.exists()


# ---------------------------------------------------------------- dépôt

def test_F20b_api_depot_201_sans_echo(client, cle, monde):
    r = deposer(client, cle)
    assert r.status_code == 201 and r['Cache-Control'] == 'no-store' and 'Set-Cookie' not in r.headers
    c = corps(r)
    assert set(c) == {'statut', 'code', 'rendez_vous', 'ordre', 'antenne', 'pieces_a_apporter', 'pieces_a_apporter_libelles', 'detail', 'detail_code'}
    assert c['statut'] == 'programmee' and re.fullmatch(r'K[0-9]{6}', c['code']) and c['ordre'] == 1
    assert set(c['antenne']) == {'code', 'nom', 'adresse_bureau', 'horaires'}
    brut = r.content.decode()
    for interdit in INTERDITS:
        assert interdit not in brut
    assert Preinscription.objects.get(code_suivi=c['code']).antenne == monde['a']


def test_F20b_api_depot_avec_pieces(client, cle, monde):
    r = deposer(client, cle, photo=SimpleUploadedFile('p.jpg', jpeg(), content_type='image/jpeg'),
                piece_identite=SimpleUploadedFile('i.jpg', jpeg(graine=2), content_type='image/jpeg'))
    assert r.status_code == 201
    pre = Preinscription.objects.get()
    assert pre.photo and pre.piece_identite


def test_F20b_api_depot_piece_invalide_400(client, cle, monde):
    r = deposer(client, cle, photo=SimpleUploadedFile('p.jpg', b'%PDF-1.4 x', content_type='image/jpeg'))
    assert r.status_code == 400 and 'photo' in corps(r) and not Preinscription.objects.exists()


def test_F20b_api_depot_erreurs_de_champs_et_ouverture(client, cle, monde):
    r = deposer(client, cle, nom='', telephone='abc', ouvert_le=None)
    c = corps(r)
    assert r.status_code == 400 and {'nom', 'telephone', 'ouvert_le'} <= set(c) and all(isinstance(v, list) for v in c.values())
    r = deposer(client, cle, ouvert_le=str(time.time()))
    assert r.status_code == 400 and 'non_field_errors' in corps(r) and not Preinscription.objects.exists()


def test_F20b_api_depot_consentement_obligatoire(client, cle, monde):
    r = deposer(client, cle, consentement='false')
    assert r.status_code == 400 and 'consentement' in corps(r)


def test_F20b_api_depot_accueil_ferme_403(client, cle, monde):
    r = deposer(client, cle, antenne='AN2')
    assert r.status_code == 403 and corps(r)['statut'] == 'preinscription_fermee'


def test_F20b_api_depot_doublon_409(client, cle, monde):
    assert deposer(client, cle).status_code == 201
    r = deposer(client, cle)
    assert r.status_code == 409 and corps(r)['statut'] == 'doublon'


def test_F20b_api_depot_complet_409(client, cle, monde):
    ConfigPreinscriptionAntenne.objects.filter(antenne=monde['a']).update(capacite_jour=1, horizon_jours=1)
    assert deposer(client, cle).status_code == 201
    r = deposer(client, cle, nom='Autre', telephone='+243 82 000 00 01')
    assert r.status_code == 409 and corps(r)['statut'] == 'complet'


def test_F20b_api_depot_plafond_horaire_429(client, cle, monde, settings):
    settings.PREINSCRIPTION_DEPOTS_PAR_HEURE = 1
    assert deposer(client, cle).status_code == 201
    r = deposer(client, cle, nom='Autre', telephone='+243 82 000 00 01')
    assert r.status_code == 429 and int(r['Retry-After']) >= 1


def test_F20b_api_depot_piege_faux_201_rien_enregistre(client, cle, monde):
    r = deposer(client, cle, site_web='http://spam.example.invalid')
    assert r.status_code == 201 and re.fullmatch(r'K[0-9]{6}', corps(r)['code']) and not Preinscription.objects.exists()
    assert 'Mukendi' not in r.content.decode() and 'spam' not in r.content.decode()
    assert not Preinscription.objects.filter(code_suivi=corps(r)['code']).exists()


def test_F20b_api_depot_413_et_methode_et_cle(client, cle, monde, settings):
    settings.API_PREINSCRIPTION_CORPS_MAX_MO = 0.01
    r = deposer(client, cle, photo=SimpleUploadedFile('p.jpg', b'x' * 20000, content_type='image/jpeg'))
    assert r.status_code == 413
    assert client.get(URL, HTTP_X_SITE_KEY=cle).status_code == 405
    assert deposer(client).status_code == 401


# ---------------------------------------------------------------- suivi, annulation, report

def _code(client, cle):
    return corps(deposer(client, cle))['code']


def test_F20b_api_suivi_nominal_sans_donnee_personnelle(client, cle, monde):
    code = _code(client, cle)
    r = action(client, cle, 'suivi', code.lower().replace('-', ' '))
    c = corps(r)
    assert r.status_code == 200 and r['Cache-Control'] == 'no-store'
    assert set(c) == {'code', 'etat', 'rendez_vous', 'ordre', 'date_initiale', 'antenne', 'reports_restants', 'mise_a_jour'}
    assert c['etat'] == 'programmee' and c['reports_restants'] == 2
    for interdit in INTERDITS:
        assert interdit not in r.content.decode()


def test_F20b_api_suivi_404_identique(client, cle, monde):
    code = _code(client, cle)
    r1 = action(client, cle, 'suivi', code, '+243899999999')
    r2 = action(client, cle, 'suivi', 'PRE-AAAAA-BBBBB')
    assert r1.status_code == r2.status_code == 404 and r1.content == r2.content


def test_F20b_api_suivi_400_corps_incomplet(client, cle, monde):
    r = client.post(URL + 'suivi/', json.dumps({'code': 'x'}), content_type='application/json', HTTP_X_SITE_KEY=cle)
    assert r.status_code == 400 and 'telephone' in corps(r)


def test_F20b_api_suivi_limite_par_couple_429(client, cle, monde):
    code = _code(client, cle)
    for _ in range(10):
        assert action(client, cle, 'suivi', code).status_code == 200
    r = action(client, cle, 'suivi', code)
    assert r.status_code == 429 and 'Retry-After' in r.headers
    assert action(client, cle, 'suivi', code, '+243899999999').status_code == 404  # autre couple : pas bloqué


def test_F20b_api_suivi_limite_d_echecs_par_code(client, cle, monde, settings):
    settings.SITE_API_LIMITE_POST = 1000
    code = _code(client, cle)
    for i in range(30):
        assert action(client, cle, 'suivi', code, f'+2438999{i:05d}').status_code == 404
    r = action(client, cle, 'suivi', code, '+243899999999')
    assert r.status_code == 429  # lu avant la recherche
    assert action(client, cle, 'suivi', code).status_code == 429  # même le bon téléphone, tant que la fenêtre court


def test_F20b_api_annuler_puis_non_modifiable(client, cle, monde):
    code = _code(client, cle)
    r = action(client, cle, 'annuler', code)
    assert r.status_code == 200 and corps(r)['etat'] == 'annulee' and corps(r)['reports_restants'] == 0
    r = action(client, cle, 'annuler', code)
    assert r.status_code == 409 and corps(r)['statut'] == 'non_modifiable'


def test_F20b_api_reporter_puis_reports_epuises(client, cle, monde):
    code = _code(client, cle)
    premier = corps(action(client, cle, 'suivi', code))['rendez_vous']
    r = action(client, cle, 'reporter', code)
    assert r.status_code == 200 and corps(r)['rendez_vous'] > premier and corps(r)['reports_restants'] == 1
    assert action(client, cle, 'reporter', code).status_code == 200
    r = action(client, cle, 'reporter', code)
    assert r.status_code == 409 and corps(r)['statut'] == 'reports_epuises'


def test_F20b_api_actions_methode_cle_verrou(client, cle, monde, jeu):
    for chemin in ('suivi', 'annuler', 'reporter'):
        assert client.get(URL + chemin + '/', HTTP_X_SITE_KEY=cle).status_code == 405
        assert client.post(URL + chemin + '/', '{}', content_type='application/json').status_code == 401
    verrouiller(jeu)
    assert action(client, cle, 'suivi', 'PRE-AAAAA-BBBBB').status_code == 503


# ---------------------------------------------------------------- associations/?antenne=

def test_F20b_api_associations_filtre_antenne(client, cle, monde):
    assert get(client, 'associations/', cle, antenne='AN1').status_code == 200
    assert corps(get(client, 'associations/', cle, antenne='AN1'))['total'] == 0
    r = get(client, 'associations/', cle, antenne='a b!')
    assert r.status_code == 400 and 'antenne' in corps(r)
