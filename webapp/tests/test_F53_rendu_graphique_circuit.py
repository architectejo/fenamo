"""Rendu du bouton « Graphique » du tableau de bord et du fragment de la modale (F-53, guide § 8.9)."""
import re

import pytest
from django.urls import reverse

from tests.test_F02_droits_roles import _nommer, acteurs_roles, monde  # noqa: F401
from tests.test_plan_url import hachage_rapide, jeu  # noqa: F401


def _bouton(html):
    return re.search(r'<button[^>]*hx-get="%s"[^>]*>' % re.escape(reverse('circuit-graphique')), html)


@pytest.mark.parametrize('role', ['PR', 'VN', 'VP', 'VA', 'AT', 'VI'])
def test_F53_bouton_graphique_present_pour_les_roles_du_tableau_de_bord(role, acteurs_roles, client):
    client.force_login(acteurs_roles[role])
    r = client.get(reverse('tableau-bord'))
    assert r.status_code == 200
    balise = _bouton(r.content.decode())
    assert balise, role
    assert 'hx-target="#modale-contenu"' in balise.group(0) and 'hx-disabled-elt="this"' in balise.group(0)
    assert 'aria-label="' in balise.group(0) and 'hx-post' not in balise.group(0)


def test_F53_bouton_graphique_absent_pour_ed(acteurs_roles, client):
    client.force_login(acteurs_roles['ED'])
    r = client.get(reverse('tableau-bord'))
    assert not _bouton(r.content.decode())


def test_F53_fragment_graphique_sans_script_en_ligne_ni_cdn(acteurs_roles, client):
    client.force_login(acteurs_roles['PR'])
    html = client.get(reverse('circuit-graphique')).content.decode()
    assert 'feuille--large' in html and 'data-courbes' in html and 'courbes-legende' in html and 'courbes-donnees' in html
    assert reverse('circuit-serie') in html and 'vendor/chartjs/chart.min.js' in html
    assert 'id="modale-titre"' in html and 'data-ferme-modale' in html
    assert not re.search(r'<script(?![^>]*\bsrc=)', html)  # aucun script en ligne
    assert not re.search(r'\son\w+="', html) and 'style="' not in html
    assert 'http://' not in html and 'https://' not in html


def test_F53_modale_graphique_charge_par_get_uniquement(acteurs_roles, client):
    client.force_login(acteurs_roles['PR'])
    assert client.get(reverse('circuit-graphique')).status_code == 200
    assert client.post(reverse('circuit-graphique')).status_code == 405


def test_F53_courbes_js_charge_apres_design_js_sans_cdn(acteurs_roles, client):
    client.force_login(acteurs_roles['PR'])
    html = client.get(reverse('tableau-bord')).content.decode()
    assert html.index('js/design.js') < html.index('js/courbes.js')
    assert 'cdn' not in html.lower()
