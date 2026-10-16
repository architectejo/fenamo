"""Utilitaires communs des tests de l'API du site du lot 3 (associations, vérification, adhésion, paiement)."""
import json

import pytest
from django.core.cache import caches

from api.services import cles
from compte.services import verrou_application as V
from tests.test_plan_url import hachage_rapide, jeu  # noqa: F401  (fixtures réutilisées par les modules de tests)
from virtrine.models import Config

BASE = '/api/v1/site/'


@pytest.fixture(autouse=True)
def cache_propre(db):
    caches['limites'].clear()
    caches['default'].clear()


@pytest.fixture(autouse=True)
def stockage_temporaire(settings, tmp_path):
    settings.PRIVATE_MEDIA_ROOT = tmp_path / 'prive'
    settings.MEDIA_ROOT = tmp_path / 'media'


@pytest.fixture
def cle(db):
    """Clé du site valide, données réelles ACTIVES."""
    config = Config.instance()
    config.donnees_reelles_actif = True
    config.save(update_fields=['donnees_reelles_actif'])
    return cles.creer_cle('Site public')[1]


def regler(**champs):
    config = Config.instance()
    for nom, valeur in champs.items():
        setattr(config, nom, valeur)
    config.save(update_fields=list(champs))


def corps(reponse):
    return json.loads(reponse.content)


def get(client, chemin, cle=None, **params):
    entetes = {'HTTP_X_SITE_KEY': cle} if cle else {}
    return client.get(BASE + chemin, params, **entetes)


def verrouiller(jeu_):
    V.verrouiller(jeu_['compte'], 'Maintenance.', 'secret')


def aplatir(valeur):
    return json.dumps(valeur, default=str, ensure_ascii=False)
