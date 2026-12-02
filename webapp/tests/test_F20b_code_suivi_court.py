"""F-20b (code de suivi court) : format ``K482915`` (lettre de la coordination + 6 chiffres tirés), anciens codes ``PRE-XXXXX-XXXXX`` toujours
acceptés, normalisation tolérante, unicité et plafond d'ÉCHECS par téléphone (429) sur suivi, annulation et report. Données fictives."""
import re
from unittest import mock

import pytest

from compte.models import Compte
from coptapp.models import Preinscription, generer_code_suivi
from coptapp.services import preinscriptions as svc
from tests.test_api_preinscription import URL, action, corps, deposer, formulaire, monde  # noqa: F401
from tests.utiles_api_lot3 import cache_propre, cle, hachage_rapide, jeu, regler, stockage_temporaire  # noqa: F401

FORMAT = re.compile(r'^[A-Z][0-9]{6}$')


def test_F20b_generer_code_suivi_format_et_zeros_de_tete():
    assert all(FORMAT.match(generer_code_suivi('k')) for _ in range(50))
    with mock.patch('coptapp.models.secrets.randbelow', return_value=7):
        assert generer_code_suivi('K') == 'K000007'
    assert generer_code_suivi('').startswith('X') and generer_code_suivi('3').startswith('X')  # repli sans lettre exploitable


@pytest.mark.parametrize('saisie,attendu', [
    ('K482915', 'K482915'), ('k 482-915', 'K482915'), (' k482 915 ', 'K482915'), ('K-482-915', 'K482915'),
    ('PRE-ABCDE-FGHJK', 'PRE-ABCDE-FGHJK'), ('pre abcde fghjk', 'PRE-ABCDE-FGHJK'), ('preabcdefghjk', 'PRE-ABCDE-FGHJK'),
    ('K48291', None), ('K4829150', None), ('KK82915', None), ('', None), (None, None), ('4829155', None)])
def test_F20b_normaliser_code_deux_formats(saisie, attendu):
    assert svc.normaliser_code(saisie) == attendu


def test_F20b_depot_donne_lettre_de_la_coordination_et_six_chiffres(client, cle, monde):
    c = corps(deposer(client, cle))
    assert FORMAT.match(c['code']) and c['code'][0] == 'K'  # coordination fictive « KZ »
    assert Preinscription.objects.get(code_suivi=c['code']).antenne == monde['a']


def test_F20b_faux_accuse_du_champ_piege_meme_format_et_lettre_de_l_antenne(client, cle, monde):
    c = corps(deposer(client, cle, site_web='x'))
    assert FORMAT.match(c['code']) and c['code'][0] == 'K'
    assert not Preinscription.objects.exists()


def test_F20b_collision_de_tirage_nouveau_tirage(monde):
    """Un tirage déjà pris est écarté : le service tire de nouveau (jusqu'à 20 fois) et n'attribue jamais un code existant."""
    Preinscription.objects.create(code_suivi='K000001', antenne=monde['a'], nom='A', prenom='B', genre='homme', date_naissance='1990-01-01',
                                  telephone='+243812345670', qualite='motard', rendez_vous='2030-01-07', ordre=1, empreinte_doublon='y' * 64,
                                  consentement_le='2026-01-01T00:00:00Z')
    with mock.patch('coptapp.models.secrets.randbelow', side_effect=[1, 1, 2]):
        assert svc.tirer_code_suivi(monde['a']) == 'K000002'
    with mock.patch('coptapp.models.secrets.randbelow', return_value=1), pytest.raises(Exception):
        svc.tirer_code_suivi(monde['a'])  # 20 tirages identiques et pris : on renonce (la contrainte unique reste le filet)


def test_F20b_ancien_code_toujours_accepte_au_suivi(client, cle, monde):
    code = corps(deposer(client, cle))['code']
    Preinscription.objects.filter(code_suivi=code).update(code_suivi='PRE-ABCDE-FGHJK')
    r = action(client, cle, 'suivi', 'pre abcde-fghjk')
    assert r.status_code == 200 and corps(r)['code'] == 'PRE-ABCDE-FGHJK'


def test_F20b_nouveau_code_saisi_a_la_va_vite(client, cle, monde):
    code = corps(deposer(client, cle))['code']
    r = action(client, cle, 'suivi', f'{code[0].lower()} {code[1:4]}-{code[4:]}')
    assert r.status_code == 200 and corps(r)['code'] == code


def test_F20b_rendez_vous_du_jour_retrouve_un_code_mal_saisi(client, cle, monde):
    code = corps(deposer(client, cle))['code']
    pre = Preinscription.objects.get(code_suivi=code)
    su = Compte.objects.create_superuser('su-rdv', 'su@example.invalid', 'mdp-test-123')
    for saisie in (code, code.lower(), f'{code[0]} {code[1:4]}-{code[4:]}'):
        assert list(svc.rendez_vous_du_jour(su, pre.antenne, pre.rendez_vous, recherche=saisie)) == [pre]
    assert not list(svc.rendez_vous_du_jour(su, pre.antenne, pre.rendez_vous, recherche='Z999999'))


# ---------------------------------------------------------------- plafond d'échecs par téléphone

def _inconnu(i):
    return f'K{i:06d}'


def test_F20b_404_identique_code_inconnu_et_telephone_different(client, cle, monde):
    code = corps(deposer(client, cle))['code']
    r1 = action(client, cle, 'suivi', code, '+243899999999')
    r2 = action(client, cle, 'suivi', 'K000000')
    assert r1.status_code == r2.status_code == 404 and r1.content == r2.content


def test_F20b_limite_par_telephone_10_echecs_par_heure(client, cle, monde, settings):
    settings.SITE_API_LIMITE_POST = 10_000
    code = corps(deposer(client, cle, telephone='+243 81 111 22 33'))['code']
    for i in range(10):  # codes tous différents : ni la limite du couple ni celle du code ne jouent
        assert action(client, cle, ('suivi', 'annuler', 'reporter')[i % 3], _inconnu(i), '+243812345678').status_code == 404
    r = action(client, cle, 'suivi', _inconnu(99), '+243812345678')
    assert r.status_code == 429 and corps(r) == {'detail': "Trop d'essais : réessayez plus tard ou présentez-vous au bureau de l'antenne."} and int(r['Retry-After']) >= 1
    assert action(client, cle, 'reporter', _inconnu(98), '+243812345678').status_code == 429  # tous points d'accès confondus
    assert action(client, cle, 'suivi', code, '+243811112233').status_code == 200  # un autre téléphone n'est pas bloqué
    assert action(client, cle, 'suivi', _inconnu(97), '081 234 56 78').status_code == 429  # même téléphone, autre écriture


def test_F20b_limite_par_telephone_le_succes_ne_compte_pas(client, cle, monde, settings):
    settings.SITE_API_LIMITE_POST = 10_000
    settings.PREINSCRIPTION_ECHECS_TELEPHONE_PAR_HEURE = 3
    code = corps(deposer(client, cle, telephone='+243 81 111 22 33'))['code']
    for _ in range(2):
        action(client, cle, 'suivi', _inconnu(1), '+243811112233')
    assert action(client, cle, 'suivi', code, '+243811112233').status_code == 200  # succès : pas compté
    assert action(client, cle, 'suivi', _inconnu(2), '+243811112233').status_code == 404  # 3e échec
    assert action(client, cle, 'suivi', code, '+243811112233').status_code == 429  # plafond atteint : même le bon code attend


def test_F20b_limite_par_telephone_30_echecs_par_jour(client, cle, monde, settings):
    settings.SITE_API_LIMITE_POST = 10_000
    settings.PREINSCRIPTION_ECHECS_TELEPHONE_PAR_HEURE = 1000
    settings.PREINSCRIPTION_ECHECS_TELEPHONE_PAR_JOUR = 5
    for i in range(5):
        assert action(client, cle, 'suivi', _inconnu(i), '+243812345678').status_code == 404
    r = action(client, cle, 'suivi', _inconnu(6), '+243812345678')
    assert r.status_code == 429 and int(r['Retry-After']) > 3600  # fenêtre d'un jour


# ---------------------------------------------------------------- audit I-1 : plafond par couple (téléphone, visiteur) et filet global

def _action_visiteur(client, cle, visiteur, chemin, code, telephone):
    import json as _json
    en_tetes = {'HTTP_X_VISITEUR': visiteur} if visiteur else {}
    return client.post(URL + chemin + '/', data=_json.dumps({'code': code, 'telephone': telephone}), content_type='application/json',
                       HTTP_X_SITE_KEY=cle, **en_tetes)


def test_F20b_limite_par_couple_un_autre_visiteur_n_est_pas_bloque(client, cle, monde, settings):
    settings.SITE_API_LIMITE_POST = 10_000
    settings.PREINSCRIPTION_ECHECS_TELEPHONE_PAR_HEURE = 3
    code = corps(deposer(client, cle, telephone='+243 81 111 22 33'))['code']
    pirate, demandeur = 'a' * 32, 'b' * 32
    for i in range(3):
        assert _action_visiteur(client, cle, pirate, 'suivi', _inconnu(i), '+243811112233').status_code == 404
    r = _action_visiteur(client, cle, pirate, 'suivi', _inconnu(9), '+243811112233')
    assert r.status_code == 429 and corps(r) == {'detail': "Trop d'essais : réessayez plus tard ou présentez-vous au bureau de l'antenne."}
    assert _action_visiteur(client, cle, demandeur, 'suivi', code, '+243811112233').status_code == 200
    assert _action_visiteur(client, cle, 'pas-hex', 'suivi', code, '+243811112233').status_code == 200  # empreinte mal formée = inconnu


def test_F20b_filet_global_par_telephone_tous_visiteurs(client, cle, monde, settings):
    settings.SITE_API_LIMITE_POST = 10_000
    settings.PREINSCRIPTION_ECHECS_TELEPHONE_PAR_JOUR_GLOBAL = 4
    code = corps(deposer(client, cle, telephone='+243 81 111 22 33'))['code']
    for i in range(4):  # quatre visiteurs différents : aucun couple n'atteint son plafond
        assert _action_visiteur(client, cle, f'{i:032x}', 'suivi', _inconnu(i), '+243811112233').status_code == 404
    r = _action_visiteur(client, cle, 'f' * 32, 'suivi', code, '+243811112233')
    assert r.status_code == 429 and int(r['Retry-After']) > 3600
    assert _action_visiteur(client, cle, 'f' * 32, 'suivi', code, '+243899999999').status_code in (200, 404)  # autre téléphone : pas le filet


def test_F20b_telephone_chiffres_unicode_refuses():
    assert svc.normaliser_telephone('+243812345678') == '+243812345678'
    assert svc.normaliser_telephone('+243٨١٢٣٤٥٦٧٨') is None  # chiffres arabo-indiens
    assert svc.normaliser_telephone('08１２３４５６７８') is None  # chiffres pleine chasse


def test_F20_rendez_vous_du_jour_recherche_par_mots_dans_nom_postnom_prenom(client, cle, monde):
    code = corps(deposer(client, cle))['code']
    Preinscription.objects.filter(code_suivi=code).update(nom='Navtest', postnom='Zala', prenom='Jean')
    pre = Preinscription.objects.get(code_suivi=code)
    su = Compte.objects.create_superuser('su-rdv-mots', 'su2@example.invalid', 'mdp-test-123')
    for saisie in ('navtest zala', 'zala jean', 'JEAN  navtest', 'zal', 'navtest zala jean'):
        assert list(svc.rendez_vous_du_jour(su, pre.antenne, pre.rendez_vous, recherche=saisie)) == [pre], saisie
    assert not list(svc.rendez_vous_du_jour(su, pre.antenne, pre.rendez_vous, recherche='navtest kabila'))
