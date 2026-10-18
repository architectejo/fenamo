"""Rendu du gabarit réel du guide utilisateur (templates/guide/guide.html) : lien du menu, images, pastilles, CSP."""
import re
from pathlib import Path

import pytest
from django.urls import reverse

from tests.test_F21_matrice_roles import monde  # noqa: F401
from tests.test_plan_url import hachage_rapide, jeu  # noqa: F401

RACINE = Path(__file__).resolve().parents[1]
CODES = ('su', 'pr', 'vn', 'vp', 'va', 'at', 'vi', 'ed')


def _page(monde, code):
    from django.test import Client
    client = Client()
    client.force_login(monde['comptes'][code])
    reponse = client.get(reverse('guide-utilisateur'))
    assert reponse.status_code == 200
    return reponse.content.decode()


@pytest.mark.parametrize('code', CODES)
def test_guide_rendu_lien_menu_images_et_pastilles(monde, code):  # noqa: F811
    page = _page(monde, code)
    assert 'Guide utilisateur' in page
    # lien du menu, groupe Aide, page courante marquée
    assert re.search(r'<a class="menu-lien" href="/aide/guide/" aria-current="page">', page)
    assert page.index('Mon compte') < page.index('>Aide<')
    # chaque image existe sous static/, chaque figure a autant de pastilles que de légendes
    srcs = re.findall(r'<img src="(/static/guide/img/[^"]+)"', page)
    for src in srcs:
        assert (RACINE / 'static' / src.removeprefix('/static/')).is_file(), src
    for figure in re.findall(r'<figure class="guide-capture.*?</figure>', page, re.S):
        assert figure.count('class="guide-pastille"') == figure.count('<li>') >= 1
    # CSP : aucun script ni style en ligne
    for balise in re.findall(r'<script\b[^>]*>', page):
        assert 'src=' in balise or 'application/json' in balise, balise
    assert ' style="' not in page and 'onclick=' not in page
    assert 'data-guide-recherche' in page and 'guide-sommaire' in page


def test_guide_editeur_sans_membres_dans_la_barre_du_bas(monde):  # noqa: F811
    bas = lambda p: p[p.index('class="bas"'):]  # noqa: E731
    assert 'Membres' not in bas(_page(monde, 'ed'))
    assert 'Membres' in bas(_page(monde, 'at'))


@pytest.mark.django_db
def test_guide_page_requiert_connexion(client):
    assert client.get(reverse('guide-utilisateur')).status_code == 302
