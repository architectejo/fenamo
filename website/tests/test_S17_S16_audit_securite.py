"""Corrections de l'audit de sécurité (I-1, I-2, I-4, M-2, M-5, M-6, M-7) : S-16, S-17 et pré-enregistrement."""
import logging
import re
from pathlib import Path

import pytest
from django.conf import settings as reglages
from django.test import Client

from services import limites, preinscription
from tests.aide_preinscription import suivre
from tests.test_S17_newsletter import JETON, envois

pytestmark = pytest.mark.django_db


# ---------- I-2 : limite par IP avant l'API sur la désinscription ----------

def test_S17_desinscription_limitee_par_ip_avant_l_api(client, api, settings):
    settings.NEWSLETTER_DESINSCRIPTION_LIMITE_IP = 10
    for _ in range(10):
        assert client.post(f"/lettre/desinscription/{JETON}/").status_code == 200
    assert len(envois(api, "newsletter/desinscription/")) == 10
    rep = client.post(f"/lettre/desinscription/{JETON}/")
    assert rep.status_code == 429 and "Retry-After" in rep
    assert len(envois(api, "newsletter/desinscription/")) == 10  # le 11e n'a pas touché l'API


def test_S17_desinscription_get_ne_consomme_pas_la_limite(client, api, settings):
    settings.NEWSLETTER_DESINSCRIPTION_LIMITE_IP = 1
    for _ in range(5):
        client.get(f"/lettre/desinscription/{JETON}/")
    assert client.post(f"/lettre/desinscription/{JETON}/").status_code == 200


def test_S17_desinscription_jeton_mal_forme_ne_consomme_pas_la_limite(client, settings):
    settings.NEWSLETTER_DESINSCRIPTION_LIMITE_IP = 1
    for _ in range(3):
        client.post("/lettre/desinscription/a/")
    assert client.post(f"/lettre/desinscription/{JETON}/").status_code == 200


# ---------- I-4 : fragment du QR de 7 caractères ----------

def test_S16_script_du_qr_accepte_le_nouveau_code_de_7_caracteres():
    source = (Path(reglages.BASE_DIR) / "static/js/suivi-preinscription.js").read_text(encoding="utf-8")
    assert "{7,20}" in source and "{10,20}" not in source
    motif = re.search(r"/\^#code=\(\[A-Za-z0-9 -\]\{7,20\}\)\$/", source)
    assert motif and re.fullmatch(r"#code=([A-Za-z0-9 -]{7,20})", "#code=K482915")


# ---------- I-1 : X-Visiteur ----------

def test_S16_en_tete_visiteur_sur_suivi_annuler_reporter(client, api):
    suivre(client)
    suivre(client, action="annuler")
    suivre(client, action="reporter")
    entetes = [e["headers"] for e in api.envois]
    assert len(entetes) >= 3
    for h in entetes:
        assert re.fullmatch(r"[0-9a-f]{32}", h["X-Visiteur"]) and "127.0.0.1" not in h["X-Visiteur"]
        assert h["X-Site-Key"] == reglages.SITE_API_KEY


def test_S16_visiteur_depend_du_prefixe_et_du_secret(settings):
    assert limites.visiteur("203.0.113.5") == limites.visiteur("203.0.113.200")  # même /24
    assert limites.visiteur("203.0.113.5") != limites.visiteur("203.0.114.5")
    assert limites.visiteur("2001:db8:1:2::1") == limites.visiteur("2001:db8:1:2:ffff::9")  # même /64
    assert limites.visiteur("2001:db8:1:2::1") != limites.visiteur("2001:db8:1:3::1")
    avant = limites.visiteur("203.0.113.5")
    settings.SECRET_KEY = "autre-secret-" + "y" * 40
    assert limites.visiteur("203.0.113.5") != avant
    assert limites.visiteur("") == "" and limites.visiteur("pas une adresse") == ""


def test_S16_pas_d_en_tete_visiteur_sur_les_autres_appels(client, api):
    client.post("/lettre/desinscription/" + JETON + "/")
    assert all("X-Visiteur" not in e["headers"] for e in api.envois)


# ---------- M-2 : jeton masqué dans les journaux ----------

def test_S17_jeton_de_desinscription_absent_des_journaux(caplog):
    c = Client(enforce_csrf_checks=True)
    with caplog.at_level(logging.DEBUG):
        assert c.post(f"/lettre/desinscription/{JETON}/").status_code == 403  # refus CSRF : Django journalise le chemin
        logging.getLogger("django.request").warning("Not Found: %s", f"/lettre/desinscription/{JETON}/")
    assert JETON not in caplog.text and "/lettre/desinscription/…" in caplog.text


def test_S17_filtre_de_journal_configure():
    assert "masquer_jeton" in reglages.LOGGING["filters"]
    assert "masquer_jeton" in reglages.LOGGING["loggers"]["django.request"]["filters"]
    assert "masquer_jeton" in reglages.LOGGING["loggers"]["django.security.csrf"]["filters"]


# ---------- M-5 : code d'accusé du champ piège ----------

def test_S14_code_fictif_prend_la_lettre_de_la_coordination():
    for _ in range(20):
        assert preinscription._code_fictif("KZ").startswith("K") and re.fullmatch(r"K[0-9]{6}", preinscription._code_fictif("KZ"))
    assert re.fullmatch(r"[A-Z][0-9]{6}", preinscription._code_fictif(""))
    assert re.fullmatch(r"[A-Z][0-9]{6}", preinscription._code_fictif("1é"))


# ---------- M-6 : pages portant le formulaire de la lettre ----------

def test_S17_pages_avec_lettre_en_cache_prive(client):
    for adresse in ("/actualites/", "/actualites/assemblee-generale-annuelle/"):
        rep = client.get(adresse)
        assert rep.status_code == 200 and "private" in rep["Cache-Control"] and "no-store" in rep["Cache-Control"], adresse
    rep = client.get("/actualites/?q=assemblée", HTTP_HX_REQUEST="true")
    assert "no-store" in rep["Cache-Control"]


# ---------- M-7 : réglages ----------

def test_S17_reglages_lettre_hors_du_bloc_preinscription():
    texte = (Path(reglages.BASE_DIR) / "site_fenamo/settings/base.py").read_text(encoding="utf-8")
    assert texte.index("NEWSLETTER_LIMITE_IP") < texte.index("# --- Pré-enregistrement des demandeurs de carte")
    assert reglages.NEWSLETTER_DESINSCRIPTION_LIMITE_IP == 10
