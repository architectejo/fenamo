"""S-15 : documents imprimables en HTML (convocation après l'envoi, formulaire vierge). Aucun PDF fabriqué par le serveur."""
import re
from pathlib import Path

import pytest
from django.conf import settings as reglages

from tests.aide_preinscription import CODE, deposer, posts, texte

pytestmark = pytest.mark.django_db


def _feuille(html: str) -> str:
    return html.split('id="preins-impression"')[1]


def test_S15_convocation_apres_l_envoi(client, api):
    rep = deposer(client)
    html = rep.content.decode()
    feuille = _feuille(html)
    assert 'class="feuille-a4"' in feuille and 'class="imprime-seulement" id="preins-impression">' in html
    plat = texte(rep)
    assert '<span class="conv-code-valeur">K 482 915</span>' in feuille
    assert "ILUNGA MBUYI Patience" in plat
    assert "lundi 7 décembre 2026" in plat and 'class="dossard-numero">3<' in feuille
    assert "Antenne fictive de Lubumbashi" in plat and "Coordination fictive" in plat and "12 avenue fictive" in plat
    assert "Signature du demandeur" in plat and "Réservé au bureau" in plat and "Une pièce d'identité en cours de validité" in plat
    assert "Unité, Discipline et Progrès" in plat


def test_S15_convocation_sans_date_de_naissance_ni_telephone(client):
    feuille = texte(deposer(client)).split('id="preins-impression"')[1]
    for valeur in ("1996", "12/04", "897", "214", "563", "Rond-point"):
        assert valeur not in feuille


def test_S15_qr_du_lien_de_suivi_sans_telephone(client):
    feuille = _feuille(deposer(client).content.decode())
    qr = re.search(r'<div class="conv-qr">(<svg.*?</svg>)', feuille, re.S)
    assert qr, "QR en SVG généré côté serveur"
    svg = qr.group(1)
    assert 'role="img"' in svg and "<path" in svg and "currentColor" in svg
    assert "http" not in svg and CODE not in svg and "897" not in svg  # le motif est un dessin : rien de lisible
    segno = pytest.importorskip("segno")
    # Le QR encode l'adresse de suivi et le code, jamais le téléphone
    adresse = reglages.SITE_URL + "/preinscription/suivi/#code=" + CODE
    attendu = segno.make(adresse, error="m", micro=False).svg_inline(scale=4, border=0, dark="#000000", light=None, omitsize=True, svgclass="", lineclass="")
    chemin = re.search(r' d="([^"]+)"', svg).group(1)
    assert chemin in attendu


def test_S15_convocation_jamais_redemandee_a_l_api(client, api):
    deposer(client)
    avant = len(api.appels)
    client.get("/preinscription/")  # une autre page ne remet rien à l'écran
    assert all(a[1] != "preinscription/suivi/" for a in api.appels[avant:])
    assert len(posts(api)) == 1


def test_S15_convocation_vide_sans_envoi(client):
    html = client.get("/preinscription/").content.decode()
    assert 'class="imprime-seulement" id="preins-impression" hidden></div>' in html  # rien à l'impression


def test_S15_bouton_imprimer_et_declencheur_dans_site_js(client):
    assert "data-imprimer" in deposer(client).content.decode()
    js = (Path(reglages.BASE_DIR) / "static/js/site.js").read_text(encoding="utf-8")
    assert "data-imprimer" in js and "window.print()" in js


def test_S15_formulaire_vierge(client, api):
    rep = client.get("/preinscription/formulaire/")
    html = rep.content.decode()
    assert rep.status_code == 200 and not api.appels_donnees() or all(not a[1].startswith("preinscription") for a in api.appels)
    assert 'name="robots" content="noindex, nofollow"' in html and rep["Referrer-Policy"] == "strict-origin"
    assert html.count('<span class="cases"') == 5 and html.count("<i></i>") == 3 * 22 + 8 + 9
    assert "Sexe" in html and "Réservé au bureau" in html and "data-imprimer" in html and "Imprimer le formulaire" in html
    assert "Demande de carte de membre" in html and 'class="feuille-apercu"' in html
    assert "Genre" not in html


def test_S15_aucun_pdf_genere_par_le_serveur(client):
    for chemin in ("/preinscription/", "/preinscription/formulaire/", "/preinscription/suivi/"):
        assert "pdf" not in client.get(chemin)["Content-Type"]
    sources = "".join(p.read_text(encoding="utf-8") for p in (Path(reglages.BASE_DIR) / "services").glob("preinscription.py"))
    assert "reportlab" not in sources and "weasyprint" not in sources
