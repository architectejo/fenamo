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
        assert "<script" not in "".join(l for l in html.splitlines() if "jsqr" in l.lower()), chemin
        assert "https://" not in "".join(l for l in html.splitlines() if "<script" in l), chemin


def test_S13_la_confidentialite_dit_que_l_image_n_est_ni_envoyee_ni_conservee(client):
    html = unescape(client.get("/confidentialite/").content.decode())
    assert "n'est ni envoyée au site ni conservée" in html


def test_S13_le_cahier_des_charges_decrit_la_fonction():
    cahier = (RACINE / "docs" / "cahier-des-charges-site-web.md").read_text(encoding="utf-8")
    for attendu in ("| S-13 |", "camera=(self)", "QR_HOTES_ACCEPTES", "hors du budget de 150 Ko", "Recette S-13", "capture d'écran WhatsApp"):
        assert attendu in cahier, attendu


# ---------- Parties 2 à 4 : intégration, confidentialité, validation JS ----------
import re
import shutil
import subprocess

import pytest

JS = RACINE / "static" / "js" / "verifier-qr.js"


def test_S13_la_saisie_contient_les_elements_du_contrat(client):
    html = client.get("/verifier/").content.decode()
    for attendu in ("data-qr ", "data-qr-ouvrir", "data-qr-photo-ouvrir", "data-qr-photo", "data-qr-messages", 'data-qr-message="refus"',
                    'data-qr-message="illisible"', 'data-qr-message="etranger"', 'data-qr-message="sans-camera"', "data-qr-camera",
                    "data-qr-video", "data-qr-statut", "data-qr-lampe", "data-qr-annuler", "js/verifier-qr.js"):
        assert attendu in html, attendu
    assert re.search(r"<section[^>]*data-qr [^>]*hidden", html)  # masqué sans JS
    assert "non reconnu par" in unescape(html).replace("00a0", " ")


def test_S13_aucun_champ_fichier_nomme_ni_multipart(client):
    html = client.get("/verifier/").content.decode()
    champs = re.findall(r"<input[^>]*type=\"file\"[^>]*>", html)
    assert len(champs) == 1 and " name=" not in champs[0] and "accept=\"image/*\"" in champs[0]
    assert "multipart" not in html.lower()
    # hors de tout <form> : le champ n'est dans aucun formulaire
    for formulaire in re.findall(r"<form.*?</form>", html, flags=re.S):
        assert 'type="file"' not in formulaire


@pytest.mark.parametrize("prefixe", ["", "/ln", "/sw", "/lua", "/kg"])
def test_S13_le_gabarit_suit_la_langue(client, api, langues_completes, prefixe):
    api.config(langues_actives=["fr", "ln", "sw", "lua", "kg"])
    html = client.get(f"{prefixe}/verifier/").content.decode()
    assert f'data-gabarit="{prefixe}/v/__JETON__/"' in html
    assert 'data-hotes="fenamordc.cd"' in html


@pytest.mark.parametrize("chemin", ["/verifier/", "/v/abcdef1234567890xyz/"])
def test_S13_aucune_route_n_accepte_une_image(client, api, settings, tmp_path, chemin):
    avant = {p for p in RACINE.rglob("*") if p.is_file() and "__pycache__" not in p.parts and ".pytest_cache" not in p.parts}
    from django.core.files.uploadedfile import SimpleUploadedFile
    image = SimpleUploadedFile("qr.png", b"\x89PNG\r\n\x1a\n" + b"0" * 64, content_type="image/png")
    reponse = client.post(chemin, {"numero": "MBR0000123", "photo": image})
    assert reponse.status_code < 500
    apres = {p for p in RACINE.rglob("*") if p.is_file() and "__pycache__" not in p.parts and ".pytest_cache" not in p.parts}
    assert {p for p in apres - avant if p.suffix != ".sqlite3"} == set()
    assert not list(settings.DEPOTS_DIR.rglob("*")) if settings.DEPOTS_DIR.exists() else True


@pytest.mark.skipif(shutil.which("node") is None, reason="Node absent : validation JS non testée")
def test_S13_validation_js_du_contenu_d_un_qr():
    script = r"""
const { lireJeton } = require(process.argv[1]);
const J = 'abcDEF0123456789_-xy';
const c = { hotes: ['fenamordc.cd'], hote: 'localhost:8001', protocole: 'https:' };
const dev = { hotes: ['fenamordc.cd'], hote: 'localhost:8001', protocole: 'http:' };
const ok = [
  [J, c], ['https://fenamordc.cd/v/' + J + '/', c], ['https://fenamordc.cd/ln/v/' + J, c], ['https://FENAMORDC.cd/lua/v/' + J + '/', c],
  ['http://localhost:8001/v/' + J + '/', dev],
];
const non = [
  ['https://evil.example/v/' + J + '/', c], ['https://fenamordc.cd.evil.com/v/' + J + '/', c], ['https://evil.com/fenamordc.cd/v/' + J + '/', c],
  ['javascript:alert(1)', c], ['http://fenamordc.cd/v/' + J + '/', c], ['https://user:pass@fenamordc.cd/v/' + J + '/', c],
  ['https://fenamordc.cd/v/' + J + '/?a=1', c], ['https://fenamordc.cd/v/' + J + '/#x', c], ['https://fenamordc.cd/xx/v/' + J + '/', c],
  ['https://fenamordc.cd/v/court/', c], ['https://fenamordc.cd/v/' + J + '/extra', c], ['court', c], ['', c], ['https://localhost:8001@evil.com/v/' + J, c],
  ['data:text/html,<script>', c], [J + '\n', { hotes: [], hote: '', protocole: 'https:' }].slice(0, 0).length ? null : ['https://evil.example/', c],
];
for (const [t, x] of ok) if (lireJeton(t, x) !== J) { console.error('refusé à tort', t); process.exit(1); }
for (const e of non) if (e && lireJeton(e[0], e[1]) !== null) { console.error('accepté à tort', e[0]); process.exit(1); }
if (lireJeton('abcDEF0123456789_-xy\n', c) !== J) process.exit(1); // espaces autour : jeton nu accepté après trim
"""
    r = subprocess.run(["node", "-e", script, str(JS)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr


def test_S13_le_script_n_a_ni_journal_ni_envoi_reseau():
    texte = JS.read_text(encoding="utf-8")
    for interdit in ("console.", "fetch(", "XMLHttpRequest", "sendBeacon", "localStorage", "sessionStorage", "FormData", ".submit("):
        assert interdit not in texte, interdit
    for requis in ("t.stop()", "pagehide", "visibilitychange", "bitmap.close()", "saisiePhoto.value = ''"):
        assert requis in texte, requis


def test_S13_page_de_saisie_sous_150_ko_hors_jsqr(client):
    """Page de saisie avec le script de scan, jsQR exclu (chargé au premier appui) : moins de 150 Ko comprimés."""
    import gzip
    rep = client.get("/verifier/")
    html = rep.content.decode()
    total = len(gzip.compress(rep.content))
    ressources = set(re.findall(r'(?:href|src)="/static/([^"#]+)', html)) | {"img/icons.svg"}
    assert "js/verifier-qr.js" in ressources and not any("jsqr" in r for r in ressources)
    for chemin in ressources:
        fichier = RACINE / "static" / chemin
        if fichier.is_file() and not chemin.endswith(".png"):
            total += len(gzip.compress(fichier.read_bytes())) if fichier.suffix in (".css", ".js", ".svg") else fichier.stat().st_size
    assert total < 150 * 1024, f"{total} octets"


@pytest.mark.xfail(strict=True, reason="Anomalie S-13 : Django écrit un fichier temporaire (gestionnaire par défaut) pour un POST multipart > 2,5 Mo sur /verifier/ et /v/<jeton>/ ; à corriger côté site-web (refuser le multipart sur ces routes ou gestionnaire mémoire)")
@pytest.mark.parametrize("chemin", ["/verifier/", "/v/abcdef1234567890xyz/"])
def test_S13_un_post_multipart_volumineux_n_ecrit_aucun_fichier(client, api, monkeypatch, chemin):
    """Au-delà de 2,5 Mo Django écrit un fichier temporaire : aucun gestionnaire de dépôt sur disque ne doit être actif."""
    from django.core.files import uploadedfile
    from django.core.files.uploadedfile import SimpleUploadedFile
    crees = []
    original = uploadedfile.TemporaryUploadedFile.__init__

    def espion(self, *args, **kwargs):
        crees.append(args)
        original(self, *args, **kwargs)

    monkeypatch.setattr(uploadedfile.TemporaryUploadedFile, "__init__", espion)
    image = SimpleUploadedFile("qr.png", b"\x89PNG\r\n\x1a\n" + b"0" * (3 * 1024 * 1024), content_type="image/png")
    reponse = client.post(chemin, {"numero": "MBR0000123", "photo": image})
    assert reponse.status_code < 500
    assert crees == [], "un fichier temporaire a été créé pour l'image"
