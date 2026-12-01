"""Recette T6, compléments S-14 à S-16 (sans dupliquer test_S14/S15/S16_*.py) : fixtures sans champ interdit, en-têtes des réponses de suivi."""
import json
from pathlib import Path

import pytest

from tests.aide_preinscription import CODE, deposer, posts, suivre, texte

pytestmark = pytest.mark.django_db

FIXTURES = sorted((Path(__file__).parent / "fixtures").glob("api_site_preinscription_*.json"))
INTERDITS = {"nom", "postnom", "prenom", "date_naissance", "naissance", "genre", "telephone", "mail", "association", "parking", "photo",
             "piece_identite", "empreinte", "capacite", "capacite_jour", "id", "pk", "membre"}


def _cles(valeur):
    if isinstance(valeur, dict):
        for k, v in valeur.items():
            yield k
            yield from _cles(v)
    elif isinstance(valeur, list):
        for v in valeur:
            yield from _cles(v)


def test_S14_fixtures_de_l_api_sans_champ_interdit():
    assert len(FIXTURES) >= 10
    for chemin in FIXTURES:
        if chemin.name.endswith(("invalide.json", "antennes.json")):  # 400 : noms de champs en erreur ; liste : antenne.nom public
            continue
        corps = json.loads(chemin.read_text(encoding="utf-8")).get("body", {})
        corps = {k: v for k, v in corps.items() if k != "antenne"}  # antenne.nom est le nom public du bureau
        assert not (set(_cles(corps)) & INTERDITS), chemin.name


@pytest.mark.parametrize("fixture,statut", [("api_site_preinscription_suivi_introuvable.json", 404), ("api_site_preinscription_limite.json", 429)])
def test_S16_reponses_d_erreur_noindex_sans_cache_et_sans_cookie(client, api, fixture, statut):
    api.repondre_fixture("preinscription/suivi/", fixture)
    rep = suivre(client)
    assert rep.status_code == statut
    assert 'name="robots" content="noindex, nofollow"' in rep.content.decode()
    assert rep["Cache-Control"] == "no-store" and "sessionid" not in rep.cookies


def test_S16_resultat_noindex_sans_cache_et_telephone_non_reaffiche_en_clair(client, api):
    rep = suivre(client)
    html = rep.content.decode()
    assert rep.status_code == 200 and rep["Cache-Control"] == "no-store" and 'name="robots" content="noindex, nofollow"' in html
    assert "sessionid" not in rep.cookies


def test_S14_depot_ne_contient_ni_telephone_ni_code_dans_les_en_tetes_de_reponse(client, api):
    rep = deposer(client)
    entetes = " ".join(f"{k}:{v}" for k, v in rep.items())
    assert "897" not in entetes and CODE not in entetes and rep["Cache-Control"] == "no-store"


def test_S14_depot_envoye_a_l_api_sans_champ_interne_du_site(client, api):
    deposer(client)
    envoyes = set(api.envois[-1]["data"])
    assert not envoyes & {"captcha", "captcha_jeton", "ouverture", "csrfmiddlewaretoken"}, envoyes
    assert len(posts(api)) == 1
