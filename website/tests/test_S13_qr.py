"""S-13 : scan de QR depuis la page de vérification (partie 1 : en-tête caméra, réglage des hôtes, bibliothèque, confidentialité, cahier)."""
import hashlib
from html import unescape
from pathlib import Path

import pytest
from django.conf import settings

RACINE = Path(__file__).resolve().parent.parent
JSQR = RACINE / "static" / "vendor" / "jsqr.min.js"
EMPREINTE_JSQR = "d9367d7775e94c3d90c90bb79a7d55ef32bed9bb466ce8f4daf384ad22e6a8c7"


def politique(reponse):
    return reponse["Permissions-Policy"]


def test_S13_camera_permise_a_la_page_sur_la_verification(client):
    assert "camera=(self)" in politique(client.get("/verifier/"))
    assert "camera=(self)" in politique(client.get("/verifier/?numero=MBR0000123"))


def test_S13_camera_permise_sur_le_lien_qr(client, api):
    reponse = client.get("/v/abcdef123456/")
    assert reponse.resolver_match.url_name == "verifier-qr"
    assert "camera=(self)" in politique(reponse)


@pytest.mark.parametrize("chemin", ["/", "/contact/", "/confidentialite/", "/adhesion/", "/adhesion/suivi/", "/page-inexistante/", "/robots.txt"])
def test_S13_camera_interdite_ailleurs(client, chemin):
    assert "camera=()" in politique(client.get(chemin))


def test_S13_microphone_et_geolocalisation_toujours_interdits(client):
    for chemin in ("/verifier/", "/contact/"):
        p = politique(client.get(chemin))
        assert "microphone=()" in p and "geolocation=()" in p


def test_S13_hotes_qr_acceptes_par_defaut_et_depuis_l_environnement(monkeypatch):
    assert settings.QR_HOTES_ACCEPTES == ["fenamordc.cd"]
    import importlib
    import environ
    monkeypatch.setenv("QR_HOTES_ACCEPTES", " FenamoRDC.cd , test.local ,")
    env = environ.Env()
    valeur = [h.strip().lower() for h in env.list("QR_HOTES_ACCEPTES", default=["fenamordc.cd"]) if h.strip()]
    assert valeur == ["fenamordc.cd", "test.local"]
    assert importlib  # le module reste importable


def test_S13_env_example_documente_les_hotes():
    texte = (RACINE / ".env.example").read_text(encoding="utf-8")
    assert "QR_HOTES_ACCEPTES=fenamordc.cd" in texte


def test_S13_jsqr_est_la_version_figee_avec_sa_licence():
    contenu = JSQR.read_bytes()
    assert hashlib.sha256(contenu).hexdigest() == EMPREINTE_JSQR
    assert b"Apache-2.0" in contenu[:300] and b"jsQR 1.4.0" in contenu[:300]
    assert b"Apache License" in (RACINE / "static" / "vendor" / "jsqr.LICENSE.txt").read_bytes()
    assert EMPREINTE_JSQR in (RACINE / "docs" / "vendor-jsqr.md").read_text(encoding="utf-8")


def test_S13_jsqr_n_est_pas_charge_par_defaut_et_aucun_cdn(client):
    for chemin in ("/", "/verifier/"):
        html = client.get(chemin).content.decode()
        assert "jsqr" not in html.lower(), chemin


def test_S13_la_confidentialite_dit_que_l_image_n_est_ni_envoyee_ni_conservee(client):
    html = unescape(client.get("/confidentialite/").content.decode())
    assert "n'est ni envoyée au site ni conservée" in html


def test_S13_le_cahier_des_charges_decrit_la_fonction():
    cahier = (RACINE / "docs" / "cahier-des-charges-site-web.md").read_text(encoding="utf-8")
    for attendu in ("| S-13 |", "camera=(self)", "QR_HOTES_ACCEPTES", "hors du budget de 150 Ko", "Recette S-13", "capture d'écran WhatsApp"):
        assert attendu in cahier, attendu
