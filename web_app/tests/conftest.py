"""Utilitaires communs aux tests."""
import pytest

from coptapp.models import Membre


def forcer_etat(membre, etat, precedent=''):
    """Pose l'état unique d'un membre (les anciens booléens suivent, recalculés par le modèle) et recharge l'objet.
    Remplace les écritures directes de is_validate2, is_validate3, renvoye ou is_delete dans les tests."""
    champs = {'etat': etat}
    if etat == 'supprime':
        champs['etat_precedent'] = precedent or 'saisi'
    Membre.objects.filter(pk=membre.pk).update(**champs)
    membre.refresh_from_db()
    return membre


@pytest.fixture
def forcer():
    """Fixture : ``forcer(membre, 'valide_antenne')``."""
    return forcer_etat


GABARIT_GUIDE_SECOURS = ('{% for s in sections %}<section id="{{ s.id }}"><h2>{{ s.titre }}</h2>{{ s.html }}</section>{% endfor %}'
                         '<p data-role="{{ role_code }}">{{ role_libelle }} {{ perimetre }}</p>')


@pytest.fixture(autouse=True)
def gabarit_guide_de_secours(settings):
    """Tant que templates/guide/guide.html n'est pas livré (frontend-htmx), un gabarit minimal en mémoire sert la vue du guide.
    Le vrai gabarit, quand il existe, passe toujours en premier (chargeurs fichiers avant le chargeur mémoire)."""
    import copy
    moteurs = copy.deepcopy(settings.TEMPLATES)
    moteurs[0]['APP_DIRS'] = False
    moteurs[0]['OPTIONS']['loaders'] = [
        'django.template.loaders.filesystem.Loader', 'django.template.loaders.app_directories.Loader',
        ('django.template.loaders.locmem.Loader', {'guide/guide.html': GABARIT_GUIDE_SECOURS})]
    settings.TEMPLATES = moteurs
