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


def _hotes_depuis_environnement(valeur):
    """Charge VRAIMENT les réglages dans un processus neuf, avec QR_HOTES_ACCEPTES (ou son absence)."""
    import json
    import os
    import subprocess
    import sys

    env = {k: v for k, v in os.environ.items() if k != "QR_HOTES_ACCEPTES"}
    env["DJANGO_SETTINGS_MODULE"] = "site_fenamo.settings.dev"
    if valeur is not None:
        env["QR_HOTES_ACCEPTES"] = valeur
    code = "import json; from django.conf import settings; print(json.dumps(settings.QR_HOTES_ACCEPTES))"
    r = subprocess.run([sys.executable, "-c", code], cwd=RACINE, env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_S13_hotes_qr_acceptes_par_defaut_et_depuis_l_environnement():
    assert _hotes_depuis_environnement(None) == ["fenamordc.cd"]
    assert _hotes_depuis_environnement(" FenamoRDC.cd , test.local ,") == ["fenamordc.cd", "test.local"]


def test_S13_check_deploy_exige_l_hote_du_site_dans_les_hotes_qr(settings):
    from pages.checks import hote_du_site_dans_les_hotes_qr as controle

    settings.SITE_URL, settings.QR_HOTES_ACCEPTES = "https://fenamordc.cd", ["fenamordc.cd"]
    assert controle(None) == []
    settings.SITE_URL = "https://FenamoRDC.cd:443/"
    assert controle(None) == []
    settings.SITE_URL = "https://recette.fenamordc.cd"
    erreurs = controle(None)
    assert [e.id for e in erreurs] == ["site.E001"] and "recette.fenamordc.cd" in erreurs[0].msg
    settings.QR_HOTES_ACCEPTES = ["fenamordc.cd", "recette.fenamordc.cd"]
    assert controle(None) == []


def test_S13_le_controle_est_enregistre_pour_check_deploy():
    from django.core.checks.registry import registry

    assert any(c.__name__ == "hote_du_site_dans_les_hotes_qr" for c in registry.get_checks(include_deployment_checks=True))
    assert not any(c.__name__ == "hote_du_site_dans_les_hotes_qr" for c in registry.get_checks(include_deployment_checks=False))


def test_S13_env_example_documente_les_hotes():
    texte = (RACINE / ".env.example").read_text(encoding="utf-8")
    assert "QR_HOTES_ACCEPTES=fenamordc.cd" in texte
    assert "check --deploy" in texte and "SITE_URL" in texte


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


def _instantane(settings):
    """Dossiers où une image pourrait atterrir : dépôts, var/ et le dossier temporaire (listés à plat, sans parcourir le dépôt)."""
    import tempfile

    dossiers = [Path(settings.DEPOTS_DIR), RACINE / "var", Path(tempfile.gettempdir())]
    return {str(p) for d in dossiers if d.is_dir() for p in d.iterdir() if p.suffix != ".sqlite3"}


@pytest.mark.parametrize("chemin", ["/verifier/", "/v/abcdef1234567890xyz/", "/ln/verifier/"])
def test_S13_aucune_route_n_accepte_une_image(client, api, settings, chemin):
    from django.core.files.uploadedfile import SimpleUploadedFile

    avant = _instantane(settings)
    image = SimpleUploadedFile("qr.png", b"\x89PNG\r\n\x1a\n" + b"0" * 64, content_type="image/png")
    reponse = client.post(chemin, {"numero": "MBR0000123", "photo": image})
    assert reponse.status_code < 500
    assert _instantane(settings) == avant


def test_S13_le_gestionnaire_memoire_est_limite_a_la_verification(rf):
    from django.core.files.uploadhandler import MemoryFileUploadHandler, TemporaryFileUploadHandler

    from pages.middleware import UploadEnMemoireVerificationMiddleware

    vus = {}

    def vue(request):
        vus[request.path] = [type(h) for h in request.upload_handlers]
        return None

    mw = UploadEnMemoireVerificationMiddleware(vue)
    for chemin in ("/verifier/", "/v/abcdef1234567890xyz/", "/kg/verifier/", "/lua/v/abcdef1234567890xyz/"):
        mw(rf.post(chemin))
        assert vus[chemin] == [MemoryFileUploadHandler], chemin
    mw(rf.post("/contact/"))
    assert TemporaryFileUploadHandler in vus["/contact/"]
    mw(rf.get("/verifier/"))
    assert TemporaryFileUploadHandler in vus["/verifier/"]


JETON = "abcDEF0123456789_-xy"  # 20 caractères : dans {16,64}
PROD = {"hotes": ["fenamordc.cd"], "hote": "localhost:8001", "protocole": "https:"}
DEV = {"hotes": ["fenamordc.cd"], "hote": "localhost:8001", "protocole": "http:"}


def _cas_valides():
    """[texte, contexte, jeton attendu]"""
    j16, j64 = "a" * 16, "b" * 64
    return [
        [f"https://fenamordc.cd/v/{JETON}/", PROD, JETON],
        [f"https://FENAMORDC.cd/v/{JETON}/", PROD, JETON],
        [f"  https://fenamordc.cd/v/{JETON}/  ", PROD, JETON],
        [f"http://localhost:8001/v/{JETON}/", DEV, JETON],  # développement : page en http, hôte courant
        [f"https://fenamordc.cd/v/{j16}/", PROD, j16],
        [f"https://fenamordc.cd/v/{j64}/", PROD, j64],
    ]


def _cas_refuses():
    j = JETON
    return [
        [j, PROD],  # jeton nu : refusé
        [f"{j}\n", PROD],
        [f"https://fenamordc.cd/ln/v/{j}/", PROD],  # l'application n'encode jamais de préfixe de langue
        [f"https://fenamordc.cd/v/{j}", PROD],  # sans barre finale
        [f"http://fenamordc.cd/v/{j}/", PROD],  # http hors développement
        [f"http://fenamordc.cd/v/{j}/", DEV],  # même en dev : seul l'hôte courant
        [f"https://localhost:8001/v/{j}/", PROD],  # l'hôte courant n'est pas ajouté en https
        [f"http://localhost:8001/v/{j}/", PROD],
        [f"https://fenamordc.cd:8443/v/{j}/", PROD],
        [f"https://evil.example/v/{j}/", PROD],
        [f"https://fenamordc.cd.evil.com/v/{j}/", PROD],
        [f"https://evil.com/fenamordc.cd/v/{j}/", PROD],
        [f"https://localhost:8001@evil.com/v/{j}/", PROD],
        [f"https://user:pass@fenamordc.cd/v/{j}/", PROD],
        [f"https://fenamordc.cd/v/{j}/?a=1", PROD],
        [f"https://fenamordc.cd/v/{j}/#x", PROD],
        [f"https://fenamordc.cd/v/{j}/extra", PROD],
        [f"https://fenamordc.cd/xx/v/{j}/", PROD],
        [f"https://fenamordc.cd/v/{'a' * 15}/", PROD],
        [f"https://fenamordc.cd/v/{'a' * 65}/", PROD],
        ["https://fenamordc.cd/v/court/", PROD],
        ["javascript:alert(1)", PROD],
        ["data:text/html,<script>", PROD],
        ["court", PROD],
        ["", PROD],
        ["https://evil.example/", PROD],
        [None, PROD],
    ]


SCRIPT_NODE = """
const { lireJeton } = require(process.argv[1]);
const { valides, refuses } = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const erreurs = [];
for (const [texte, ctx, attendu] of valides) {
  if (lireJeton(texte, ctx) !== attendu) { erreurs.push('refusé à tort : ' + texte); }
}
for (const [texte, ctx] of refuses) {
  if (lireJeton(texte, ctx) !== null) { erreurs.push('accepté à tort : ' + texte); }
}
if (erreurs.length) { console.error(erreurs.join('\\n')); process.exit(1); }
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="Node absent : validation JS non testée")
def test_S13_validation_js_du_contenu_d_un_qr():
    """Les cas sont passés en JSON sur l'entrée standard : le script Node reste court et lisible."""
    import json

    entree = json.dumps({"valides": _cas_valides(), "refuses": _cas_refuses()})
    r = subprocess.run(["node", "-e", SCRIPT_NODE, str(JS)], input=entree, capture_output=True, text=True, timeout=30)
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


@pytest.mark.parametrize("chemin", ["/verifier/", "/v/abcdef1234567890xyz/"])
def test_S13_un_post_multipart_volumineux_n_ecrit_aucun_fichier(client, api, monkeypatch, chemin):
    """Au-delà de 2,5 Mo Django écrirait un fichier temporaire : seul le gestionnaire d'upload en mémoire est actif sur ces routes."""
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


# ---------- Passe de corrections ----------

def test_S13_la_roue_de_chargement_a_la_classe_du_css(client):
    html = client.get("/verifier/").content.decode()
    assert re.search(r'<svg class="ic roue"[^>]*>', html) and "ic--roue" not in html
    css = (RACINE / "static" / "css" / "site.css").read_text(encoding="utf-8")
    assert ".bouton[aria-busy=\"true\"] .roue" in css


def test_S13_sans_javascript_les_textes_sont_neutres(client):
    html = unescape(client.get("/verifier/").content.decode())
    assert re.search(r'<p class="chapo" data-qr-chapo="Scannez[^"]*">Saisissez le numéro imprimé', html)
    assert re.search(r'data-qr-libelle="Ou saisissez[^"]*">Saisissez le numéro de carte', html)
    # hors attributs, aucun texte ne parle de scan avant que le JavaScript n'affiche le bloc
    visible = re.sub(r'data-qr-[a-z-]+="[^"]*"', "", html)
    assert "Ou saisissez le numéro de carte" not in visible and "Scannez le QR code de la carte de membre" not in visible


def test_S13_le_script_n_est_charge_qu_a_l_etat_saisie(client, api):
    assert "js/verifier-qr.js" in client.get("/verifier/").content.decode()
    resultat = client.get("/verifier/?numero=MBR0000123").content.decode()
    assert "Carte valide" in resultat and "js/verifier-qr.js" not in resultat


def test_S13_decodeur_charge_avec_empreinte_sri_et_message_distinct(client):
    import base64

    html = client.get("/verifier/").content.decode()
    attendu = "sha256-" + base64.b64encode(hashlib.sha256(JSQR.read_bytes()).digest()).decode()
    assert f'data-decodeur-integrity="{attendu}"' in html
    assert 'data-qr-message="decodeur"' in html
    js = JS.read_text(encoding="utf-8")
    assert "s.integrity" in js and "DecodeurIndisponible" in js and "'decodeur'" in js


def _qr_absent(html):
    return all(m not in html for m in ("data-qr", "verifier-qr.js", "jsqr", "qr-camera"))


def test_S13_pas_de_bloc_qr_quand_l_api_est_coupee(client, api):
    api.coupee()
    rep = client.get("/verifier/?numero=MBR0000123")
    assert rep.status_code == 503 and _qr_absent(rep.content.decode())


def test_S13_pas_de_bloc_qr_sous_le_verrou(client, api):
    api.verrouillee("Retour demain")
    for chemin in ("/verifier/", "/v/abcdef1234567890xyz/"):
        rep = client.get(chemin)
        assert rep.status_code == 503 and _qr_absent(rep.content.decode()), chemin


def test_S13_pas_de_bloc_qr_apres_la_limite(client, api):
    for _ in range(20):
        client.get("/verifier/?numero=MBR0000123")
    rep = client.get("/verifier/?numero=MBR0000123")
    html = rep.content.decode()
    assert 'class="captcha"' in html and _qr_absent(html)


def test_S13_pas_de_bloc_qr_en_mode_exemple(client, api):
    api.inactive()
    assert _qr_absent(client.get("/verifier/").content.decode())


def test_S13_le_script_garde_l_appel_la_pile_de_focus_et_les_photos():
    js = JS.read_text(encoding="utf-8")
    for requis in ("enCours", "aria-busy", "++appel", "arreterPistes(f)", "canvasCam.width = 0", "canvasCam.height = 0",
                   "el.inert = true", "e.key !== 'Tab'", "'attemptBoth'"):
        assert requis in js, requis
    assert "RE_JETON" not in js and "location.host" in js  # l'hôte courant ne sert qu'au contexte de développement
    # « QR code lu » : on navigue sans appeler arreter() avant, sinon le message serait effacé
    trouve = js[js.index("data-qr-statut-trouve") - 300: js.index("data-qr-statut-trouve") + 300]
    assert "arreter();\n        aller" not in trouve


@pytest.mark.xfail(strict=True, reason="Anomalie S-13 : focalisables() utilise le sélecteur [href], qui capte aussi les <use href> des icônes SVG ; le dernier « focalisable » n'est jamais l'élément actif et Tab sort du dialogue (constaté dans Chrome)")
def test_S13_piege_de_focus_n_utilise_que_des_elements_focalisables():
    texte = JS.read_text(encoding="utf-8")
    bloc = re.search(r"function focalisables\(\) \{.*?\n  \}", texte, flags=re.S).group(0)
    selecteur = re.search(r"querySelectorAll\('([^']+)'\)", bloc).group(1)
    assert not re.search(r"(^|,\s*)\[href\]", selecteur), selecteur
