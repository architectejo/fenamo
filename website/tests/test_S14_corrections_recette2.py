"""Corrections après la recette navigateur (textes, limite du suivi, captcha, mode dégradé, nom, nom d'antenne)."""
import pytest
from django.core.cache import cache

from services import api_client, champs, preinscription
from tests.aide_preinscription import CODE, deposer, suivre, texte

pytestmark = pytest.mark.django_db


# 1-3 : identifiant de membre
def test_texte_d_aide_verification_nouveau_format(client, api):
    html = texte(client.get("/verifier/?numero=ZZ%2F0000001"))
    assert "MBR</span> et 7 chiffres" not in html and "MBR et 7 chiffres" not in html
    assert "BU/0000019" in html and "ancien MBR" in html
    assert "MBR0004127" not in html and "KN-E/0000123" not in html


def test_exemples_coherents_accueil_et_verifier(client, api):
    for url in ("/", "/verifier/"):
        html = texte(client.get(url))
        assert "MBR0004127" not in html and "KN-E/0000123" not in html
        assert 'placeholder="BU/0000019 ou 00147 KN-E"' in html


def test_confidentialite_identifiant_de_membre(client):
    html = texte(client.get("/confidentialite/"))
    assert "l'identifiant de membre" in html and "identifiant MBR" not in html


# 4 : limite par adresse distincte de la limite par code
def test_limite_suivi_par_adresse_texte_distinct(client, api, settings):
    settings.PREINSCRIPTION_SUIVI_LIMITE_IP = 1
    suivre(client)
    html = texte(suivre(client))
    assert "Trop de consultations depuis cette connexion" in html
    assert "pour ce code" not in html and "Code perdu" not in html


def test_limite_suivi_par_code_garde_son_texte(client, api):
    api.repondre("preinscription/suivi/", 429, {"detail": "limite"}, {"Retry-After": "600"})
    html = texte(suivre(client))
    assert "Trop d'essais pour ce code" in html and "Code perdu" in html


# 5 et 7 : textes du suivi
def test_suivi_report_texte_neutre_et_prochain_jour(client, api):
    api.repondre_fixture("preinscription/suivi/", "api_site_preinscription_reprogrammee.json")
    html = texte(suivre(client))
    assert "L'antenne a changé la date de votre rendez-vous." in html
    assert "fermeture exceptionnelle" not in html and "jour férié" not in html
    assert "le prochain jour libre après votre date actuelle" in html
    assert "premier jour libre" not in html


# 6 : focus du captcha
def test_captcha_focus_rendu_au_champ_apres_autre_image():
    from pathlib import Path
    js = (Path(__file__).resolve().parent.parent / "static/js/preinscription.js").read_text(encoding="utf-8")
    assert "htmx:afterSwap" in js and "p-captcha-zone" in js and "getElementById('p-captcha')" in js


# 8 : mode dégradé
def _expirer():
    api_client.purger_cache()  # copies fraîches périmées, copies de secours gardées


def test_copie_perimee_api_en_erreur_500_sans_formulaire_ni_date(client, api):
    assert "Antenne fictive" in texte(client.get("/preinscription/"))
    _expirer()
    api.repondre("preinscription/antennes/", 500, {"detail": "erreur"})
    html = texte(client.get("/preinscription/"))
    assert "Service momentanément indisponible" in html
    assert 'name="captcha_jeton"' not in html and "Antenne fictive de Lubumbashi" not in html


def test_fragment_date_sans_date_quand_copie_perimee(client, api):
    client.get("/preinscription/antenne/?antenne=AN1")
    _expirer()
    api.coupee()
    html = texte(client.get("/preinscription/antenne/?antenne=AN1"))
    assert "Prochaine date possible" not in html and "lundi 7" not in html


def test_depot_refuse_quand_copie_perimee(client, api):
    client.get("/preinscription/")
    corps = __import__("tests.aide_preinscription", fromlist=["donnees"]).donnees()
    _expirer()
    api.coupee()
    rep = client.post("/preinscription/", corps)
    assert "Service momentanément indisponible" in texte(rep)
    assert not [a for a in api.appels if a[0] == "POST" and a[1] == "preinscription/"]


def test_date_passee_jamais_proposee(client, api, monkeypatch):
    from datetime import date
    monkeypatch.setattr(preinscription.timezone, "localdate", lambda: date(2026, 12, 20))
    html = texte(client.get("/preinscription/antenne/?antenne=AN1"))
    assert "lundi 7" not in html and "Prochaine date possible" not in html


# 9 : nom et e-mail
def test_nom_caracteres_non_autorises_relaye_par_l_api(client, api):
    api.repondre("preinscription/", 400, {"nom": ["Caractères non autorisés."]})
    html = texte(deposer(client, nom="Ilunga"))
    assert "Caractères non autorisés." in html and 'id="p-nom-err"' in html


def test_nom_controle_cote_site_comme_l_api(client, api):
    for mauvais in ("Ilu<nga", "Ilunga2", "Il@unga"):
        rep = deposer(client, nom=mauvais)
        assert rep.status_code == 400 and "Caractères non autorisés." in texte(rep)
    assert not [a for a in api.appels if a[0] == "POST" and a[1] == "preinscription/"]
    ok = deposer(client, nom="Kabila-Mwamba", prenom="Jean-Marie", postnom="N'Dala")
    assert "Caractères non autorisés." not in texte(ok)


def test_mail_trop_long_erreur_de_champ(client, api):
    rep = deposer(client, mail="a" * 95 + "@exemple.cd")
    html = texte(rep)
    assert rep.status_code == 400 and "trop long" in html and 'maxlength="100"' not in html.split('name="mail"')[1][:60]


# 10 : nom d'antenne
@pytest.mark.parametrize("nom,attendu", [
    ("Lemba", "Antenne de Lemba"), ("Antenne de démonstration 1", "Antenne de démonstration 1"),
    ("antenne nord", "antenne nord"), ("ANTENNE Sud", "ANTENNE Sud"),
])
def test_libelle_antenne(nom, attendu):
    assert champs.libelle_antenne(nom) == attendu


def test_libelle_antenne_phrase():
    assert champs.libelle_antenne("Lemba", phrase=True) == "l'antenne de Lemba"
    assert champs.libelle_antenne("Antenne de démonstration 1", phrase=True) == "l'antenne de démonstration 1"
    # nom propre possible : casse conservée
    assert champs.libelle_antenne("Antenne Nord", phrase=True) == "l'Antenne Nord"
    assert champs.libelle_antenne("ANTENNE Sud", phrase=True) == "l'ANTENNE Sud"
    assert champs.libelle_antenne("antenne nord", phrase=True) == "l'antenne nord"


def test_suivi_pas_de_double_antenne(client, api):
    f = api_client  # noqa: F841
    from tests.conftest import charger
    corps = charger("api_site_preinscription_suivi.json")["body"]
    corps["antenne"]["nom"] = "Antenne de démonstration 1"
    api.repondre("preinscription/suivi/", 200, corps)
    html = texte(suivre(client))
    assert "Antenne de démonstration 1" in html and "Antenne de Antenne" not in html
