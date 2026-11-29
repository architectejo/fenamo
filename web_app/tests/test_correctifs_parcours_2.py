"""Restes serveur du parcours de démo : D5 (403 sans droit de lecture), D16 (comptage des comptes), D17 (/media/ en développement)."""
import pytest
from django.contrib.sessions.models import Session
from django.test import Client, override_settings
from django.urls import reverse

from compte.services import verrou_application as V
from compte.services.droits import voit_associations, voit_geographie, voit_membres
from tests.test_F02_droits_roles import acteurs_roles, monde  # noqa: F401
from tests.test_plan_url import hachage_rapide, jeu  # noqa: F401


def _urls(monde):
    m, a = monde['M'], monde['antenne_p']
    return [reverse('liste-membre'), reverse('engin-liste'), reverse('str-list'), reverse('membre-view', args=[m.id]),
            reverse('antenne-view', args=[a.id]), reverse('province-view', args=[monde['P'].id]), reverse('recherche'),
            reverse('home-session')]


def test_D5_editeur_recoit_403_sur_les_ecrans_de_lecture(client, monde, acteurs_roles):
    client.force_login(acteurs_roles['ED'])
    assert not (voit_membres(acteurs_roles['ED']) or voit_associations(acteurs_roles['ED']) or voit_geographie(acteurs_roles['ED']))
    for url in _urls(monde):
        assert client.get(url).status_code == 403, url
    assert client.get(reverse('tableau-bord')).status_code == 200  # l'éditeur garde son tableau de bord et les communiqués


@pytest.mark.parametrize('role', ['PR', 'VN', 'VP', 'VA', 'AT', 'VI'])
def test_D5_les_autres_roles_gardent_l_acces_aux_listes(client, monde, acteurs_roles, role):
    client.force_login(acteurs_roles[role])
    for nom in ('liste-membre', 'engin-liste', 'str-list'):
        assert client.get(reverse(nom)).status_code == 200, (role, nom)


def test_D16_un_compte_n_est_compte_qu_une_fois(monde, acteurs_roles):
    Session.objects.all().delete()
    for _ in range(3):
        Client().force_login(acteurs_roles['PR'])
    Client().force_login(monde['compte'])
    assert V.sessions_ouvertes() == (1, 1)


def test_D17_media_public_servi_sans_connexion_en_developpement(db, tmp_path, settings):
    import importlib

    from django.urls import clear_url_caches

    import fenamo.urls as urls
    settings.MEDIA_ROOT = tmp_path
    (tmp_path / 'logo').mkdir()
    (tmp_path / 'logo' / 'a.png').write_bytes(b'png')
    try:
        with override_settings(DEBUG=True):
            importlib.reload(urls)
            clear_url_caches()
            with override_settings(ROOT_URLCONF='fenamo.urls'):
                reponse = Client().get('/media/logo/a.png')
                assert reponse.status_code == 200
                assert Client().get('/membres/').status_code == 302  # le reste exige toujours la connexion
    finally:
        # Rechargé APRÈS le retour au DEBUG des tests : les routes de développement (/media/, /admin/) ne fuient pas
        # dans les tests suivants.
        importlib.reload(urls)
        clear_url_caches()
