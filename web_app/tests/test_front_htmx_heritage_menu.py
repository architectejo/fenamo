"""Garde-fous du gabarit : héritage hx-* (défaut D1) et entrées de menu sans droit (défaut D5)."""
import re
from pathlib import Path

import pytest
from django.urls import reverse

from tests.test_F02_droits_roles import _compte, acteurs_roles, monde  # noqa: F401
from tests.test_plan_url import hachage_rapide, jeu  # noqa: F401

RACINE = Path(__file__).resolve().parent.parent
BALISE_HX_GET = re.compile(r'<[a-zA-Z][^<>]*?\bhx-get="[^"]*"[^<>]*>', re.S)


def _attribut(balise, nom):
    trouve = re.search(r'\b' + re.escape(nom) + r'="([^"]*)"', balise)
    return trouve.group(1) if trouve else None


def _gabarits():
    for dossier in ('templates', 'coptapp/templates', 'compte/templates', 'virtrine/templates', 'mobapp/templates'):
        yield from (RACINE / dossier).rglob('*.html')


def test_front_declencheur_de_chargement_porte_son_propre_hx_target():
    """Un élément hx-get déclenché au chargement ou en polling (`load`, `every`) hérite sinon du hx-target et du
    hx-select d'un lien ou conteneur boosté (« #contenu ») : sa réponse remplace alors toute la page (défaut D1).
    Régression détectée : balise sans hx-target propre, ou fichier utilisant hx-select sans `unset`/valeur propre."""
    fautes = []
    for chemin in _gabarits():
        texte = chemin.read_text(encoding='utf-8')
        for balise in BALISE_HX_GET.findall(texte):
            declencheur = _attribut(balise, 'hx-trigger') or ''
            if not re.search(r'(^|[\s,])(load|every)\b', declencheur):
                continue
            if _attribut(balise, 'hx-target') is None:
                fautes.append(f'{chemin.relative_to(RACINE)} : hx-target manquant : {balise[:90]}')
            if 'hx-select=' in texte and _attribut(balise, 'hx-select') is None:
                fautes.append(f'{chemin.relative_to(RACINE)} : hx-select hérité possible (poser hx-select="unset") : {balise[:90]}')
    assert not fautes, '\n'.join(fautes)


def test_front_pastille_communiques_ne_cible_pas_le_contenu():
    texte = (RACINE / 'templates/partials/_haut.html').read_text(encoding='utf-8')
    balise = next(b for b in BALISE_HX_GET.findall(texte) if 'communique-compteur' in b)
    assert _attribut(balise, 'hx-target') == 'this' and _attribut(balise, 'hx-select') == 'unset'


@pytest.mark.django_db
def test_front_menu_cache_contenu_du_site_aux_roles_sans_droit(client, acteurs_roles):
    lien = reverse('site')
    for role in ('PR', 'VN', 'VP', 'VA', 'AT', 'VI'):
        client.force_login(acteurs_roles[role])
        assert f'href="{lien}"' not in client.get(reverse('tableau-bord')).content.decode(), role
    client.force_login(acteurs_roles['ED'])
    reponse = client.get(reverse('tableau-bord'))
    assert f'href="{lien}"' in reponse.content.decode()
    assert f'href="{reverse("str-list")}"' not in reponse.content.decode()
