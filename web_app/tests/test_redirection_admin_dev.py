"""Redirection /admin/ → /gestion-technique/ : seulement en développement (DEBUG), jamais en production."""
import importlib

import pytest
from django.test import override_settings
from django.urls import clear_url_caches

import fenamo.urls


@pytest.fixture
def recharger_urls():
    """Recharge le plan d'URL sous le réglage DEBUG voulu, puis le remet dans son état d'origine."""
    def recharger():
        importlib.reload(fenamo.urls)
        clear_url_caches()
    yield recharger
    recharger()


@pytest.mark.django_db
def test_admin_redirige_vers_gestion_technique_en_dev(client, recharger_urls):
    with override_settings(DEBUG=True):
        recharger_urls()
        r = client.get('/admin/')
        assert r.status_code == 302 and r['Location'] == '/gestion-technique/'
        r = client.get('/admin/compte/compte/?q=x')
        assert r.status_code == 302 and r['Location'] == '/gestion-technique/compte/compte/?q=x'


@pytest.mark.django_db
def test_admin_introuvable_en_production(client, recharger_urls):
    with override_settings(DEBUG=False):
        recharger_urls()
        r = client.get('/admin/')
        # L'anonyme est d'abord renvoyé vers /connexion/ par LoginRequiredMiddleware ; en aucun cas vers /gestion-technique/.
        assert '/gestion-technique/' not in r.get('Location', '')
        assert r.status_code in (302, 404)
