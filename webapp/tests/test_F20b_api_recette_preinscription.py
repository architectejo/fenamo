"""Recette T6 de l'API /api/v1/site/preinscription/* : ordre des contrôles, 404 identique, aucun champ interdit, no-store, piège.
Complète test_T3_api_preinscription.py (sans le dupliquer). Données fictives."""
import json
import time
from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from coptapp.models import Antenne, ConfigPreinscriptionAntenne, Preinscription, Province
from coptapp.services import preinscriptions as svc
from coptapp.services import purge_preinscriptions as purge
from tests.utiles_api_lot3 import BASE, aplatir, cache_propre, cle, corps, get, hachage_rapide, jeu, regler, stockage_temporaire, verrouiller  # noqa: F401
from tests.utiles_compression import jpeg

URL = BASE + 'preinscription/'
INTERDITS = ('Mukendi', 'Kalala', 'Jean', '1990', '812345678', '81 234', 'example.invalid', 'homme', 'empreinte', 'capacite', 'parking',
             'Ngaba', 'association', 'membre')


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
            'parking': 'Ngaba', 'consentement': 'true', 'site_web': '', 'ouvert_le': str(time.time() - 30)}
    base.update(autres)
    return {k: v for k, v in base.items() if v is not None}


def deposer(client, cle_=None, **autres):
    return client.post(URL, formulaire(**autres), **({'HTTP_X_SITE_KEY': cle_} if cle_ else {}))


def action(client, cle_, chemin, code, telephone='+243812345678'):
    return client.post(URL + chemin + '/', json.dumps({'code': code, 'telephone': telephone}), content_type='application/json', HTTP_X_SITE_KEY=cle_)


def sans_fuite(reponse):
    brut = reponse.content.decode()
    for interdit in INTERDITS:
        assert interdit not in brut, interdit


# ---------------------------------------------------------------- ordre des contrôles

def test_F20b_api_ordre_verrou_avant_cle_avant_inactif_avant_validation(client, cle, monde, jeu):
    regler(donnees_reelles_actif=False)
    assert deposer(client).status_code == 401  # clé absente avant le mode exemple
    r = deposer(client, cle, nom='')  # mode exemple (403 inactif) avant les erreurs de champ (400)
    assert r.status_code == 403 and corps(r)['statut'] == 'inactif'
    regler(donnees_reelles_actif=True)
    verrouiller(jeu)
    assert deposer(client).status_code == 503  # verrou F-07 avant même la clé
    assert deposer(client, cle).status_code == 503
    assert action(client, cle, 'suivi', 'x').status_code == 503


def test_F20b_api_ordre_methode_avant_corps_et_413_avant_400(client, cle, monde, settings):
    assert client.get(URL, HTTP_X_SITE_KEY=cle).status_code == 405
    settings.API_PREINSCRIPTION_CORPS_MAX_MO = 0.01
    r = deposer(client, cle, nom='', photo=SimpleUploadedFile('p.jpg', b'x' * 20000, content_type='image/jpeg'))
    assert r.status_code == 413  # trop volumineux avant les erreurs de champ
    assert not Preinscription.objects.exists()


def test_F20b_api_400_avant_404_et_inactif_prime_sur_la_fermeture_de_l_antenne(client, cle, monde):
    r = deposer(client, cle, antenne='ZZZ')
    assert r.status_code == 400 and 'antenne' in corps(r)
    r = deposer(client, cle, antenne='AN2', nom='')  # accueil fermé avant les erreurs de champ
    assert r.status_code == 403 and corps(r)['statut'] == 'preinscription_fermee'


# ---------------------------------------------------------------- 404 identique, purge

def test_F20b_api_404_identique_code_inconnu_telephone_faux_et_purge(client, cle, monde):
    code = corps(deposer(client, cle))['code']
    Preinscription.objects.update(etat='annulee', cloturee_le=timezone.now() - timedelta(days=100))
    assert purge.purger_preinscriptions()['purgees'] == 1
    purge_r = action(client, cle, 'suivi', code)
    inconnu = action(client, cle, 'suivi', 'PRE-AAAAA-BBBBB')
    assert purge_r.status_code == inconnu.status_code == 404 and purge_r.content == inconnu.content
    for chemin in ('annuler', 'reporter'):
        a, b = action(client, cle, chemin, code), action(client, cle, chemin, 'PRE-AAAAA-BBBBB')
        assert a.status_code == b.status_code == 404 and a.content == b.content


def test_F20b_api_404_identique_pour_les_trois_actions_et_telephone_mal_forme(client, cle, monde):
    code = corps(deposer(client, cle))['code']
    reponses = [action(client, cle, c, code, tel) for c in ('suivi', 'annuler', 'reporter') for tel in ('+243899999999', '12', 'abc')]
    assert {r.status_code for r in reponses} <= {404}
    assert len({r.content for r in reponses}) == 1
    assert Preinscription.objects.get().etat == 'programmee'


# ---------------------------------------------------------------- aucun champ interdit, no-store

def test_F20b_api_aucune_reponse_ne_contient_de_champ_interdit_ni_n_est_mise_en_cache(client, cle, monde, settings):
    reponses = []
    r = deposer(client, cle, photo=SimpleUploadedFile('p.jpg', jpeg(), content_type='image/jpeg'))
    reponses.append(r)
    code = corps(r)['code']
    reponses += [deposer(client, cle),  # 409 doublon
                 deposer(client, cle, nom='', telephone='abc'),  # 400
                 deposer(client, cle, antenne='AN2'),  # 403 fermé
                 deposer(client, cle, site_web='piege'),  # faux 201
                 action(client, cle, 'suivi', code), action(client, cle, 'suivi', code, '+243899999999'),
                 action(client, cle, 'reporter', code), action(client, cle, 'annuler', code), action(client, cle, 'annuler', code),  # 409
                 client.post(URL + 'suivi/', '{}', content_type='application/json', HTTP_X_SITE_KEY=cle)]  # 400
    assert {r.status_code for r in reponses} >= {201, 400, 403, 404, 409}
    for r in reponses:
        assert r['Cache-Control'] == 'no-store', r.status_code
        assert 'Set-Cookie' not in r.headers
        sans_fuite(r)
    settings.API_PREINSCRIPTION_CORPS_MAX_MO = 0.01
    r = deposer(client, cle, photo=SimpleUploadedFile('p.jpg', b'x' * 20000, content_type='image/jpeg'))
    assert r.status_code == 413 and r['Cache-Control'] == 'no-store'
    sans_fuite(r)


def test_F20b_api_antennes_sans_donnee_personnelle_ni_capacite_meme_avec_des_depots(client, cle, monde):
    deposer(client, cle)
    r = get(client, 'preinscription/antennes/', cle)
    brut = r.content.decode()
    assert 'capacite' not in brut and 'Mukendi' not in brut and 'places' not in brut
    assert all(set(a) == {'code', 'nom', 'type', 'coordination', 'adresse_bureau', 'horaires', 'prochaine_date'} for a in corps(r))


def test_F20b_api_depot_ne_renvoie_ni_identifiant_interne_ni_etat_du_doublon(client, cle, monde):
    assert deposer(client, cle).status_code == 201
    pre = Preinscription.objects.get()
    r = deposer(client, cle)
    assert r.status_code == 409 and set(corps(r)) <= {'statut', 'detail'}
    assert str(pre.pk) not in set(corps(deposer(client, cle, telephone='+243 82 000 00 09', nom='Autre')).keys())


def test_F20b_api_depot_doublon_avec_membre_donne_le_meme_201_sans_le_reveler(client, cle, monde):
    from datetime import date
    from coptapp.models import Membre
    temoin = deposer(client, cle, nom='Autre', telephone='+243 82 000 00 09')
    Membre.objects.create(nom='Kalala Mukendi Jean', date_naissance=date(1990, 5, 17), telephone='+243812345678', etat='actif')
    r = deposer(client, cle)
    assert r.status_code == temoin.status_code == 201
    assert set(corps(r)) == set(corps(temoin)) and 'doublon' not in r.content.decode().lower()
    assert Preinscription.objects.get(code_suivi=corps(r)['code']).doublon_membre


# ---------------------------------------------------------------- piège, limites

def test_F20b_api_piege_meme_forme_de_reponse_qu_un_vrai_depot(client, cle, monde):
    vrai, faux = deposer(client, cle), deposer(client, cle, site_web='x', nom='Autre', telephone='+243 82 000 00 09')
    assert vrai.status_code == faux.status_code == 201
    assert set(corps(vrai)) == set(corps(faux)) and set(corps(faux)['antenne']) == set(corps(vrai)['antenne'])
    assert Preinscription.objects.count() == 1
    suivi = action(client, cle, 'suivi', corps(faux)['code'], '+243820000009')
    assert suivi.status_code == 404  # le faux code n'existe pas


def test_F20b_api_piege_rempli_donne_le_faux_201_meme_pour_une_antenne_fermee_sans_rien_ecrire(client, cle, monde):
    assert deposer(client, cle, site_web='x', antenne='AN2').status_code == 201  # le robot ne peut pas sonder l'état des antennes
    assert not Preinscription.objects.exists()


def test_F20b_api_ouvert_le_trop_recent_ou_absent_refuse_sans_ecriture(client, cle, monde):
    assert deposer(client, cle, ouvert_le=None).status_code == 400
    assert deposer(client, cle, ouvert_le=str(time.time())).status_code == 400
    assert not Preinscription.objects.exists()


def test_F20b_api_limite_post_generale_429_avec_retry_after(client, cle, monde, settings):
    settings.SITE_API_LIMITE_POST = 2
    code = corps(deposer(client, cle))['code']
    action(client, cle, 'suivi', code)
    r = action(client, cle, 'suivi', code)
    assert r.status_code == 429 and int(r['Retry-After']) >= 1 and r['Cache-Control'] == 'no-store'
    sans_fuite(r)


def test_F20b_api_pas_de_mise_en_cache_des_deplacements_reports_dans_le_suivi(client, cle, monde):
    code = corps(deposer(client, cle))['code']
    avant = corps(action(client, cle, 'suivi', code))
    action(client, cle, 'reporter', code)
    apres = corps(action(client, cle, 'suivi', code))
    assert apres['rendez_vous'] > avant['rendez_vous'] and apres['reports_restants'] == 1 and apres['date_initiale'] == avant['rendez_vous']


def test_F20b_api_rien_n_est_ecrit_par_un_get(client, cle, monde):
    deposer(client, cle)
    avant = list(Preinscription.objects.values())
    for chemin in ('preinscription/antennes/', 'associations/'):
        get(client, chemin, cle)
    for chemin in ('suivi', 'annuler', 'reporter'):
        assert client.get(URL + chemin + '/', HTTP_X_SITE_KEY=cle).status_code == 405
    assert list(Preinscription.objects.values()) == avant
