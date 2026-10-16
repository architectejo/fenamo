"""Lot 3 : la page /confidentialite/ couvre la vérification (S-03), l'adhésion (S-04), le suivi (S-05) et le paiement (S-06)."""
import ast
from html import unescape
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent


def texte(client):
    return unescape(client.get("/confidentialite/").content.decode()).replace(" ", " ").replace(" ", " ")


def test_S03_la_confidentialite_explique_la_verification_sans_cache_et_la_limite(client):
    html = texte(client)
    assert "n'est jamais gardé en mémoire" in html and "20 par heure" in html and "empreinte brouillée" in html
    assert "jamais le numéro vérifié" in html and "sans service extérieur" in html
    assert "l'heure de la consultation" in html.lower()


def test_S04_la_confidentialite_explique_l_adhesion_la_session_et_l_effacement_des_pieces(client):
    html = texte(client)
    assert "deux heures au plus" in html and "effacées du serveur du site" in html and "sessionid" in html
    assert "que l'envoi réussisse ou non" in html and "numéro de l'acte" in html


def test_S05_la_confidentialite_explique_le_suivi(client):
    html = texte(client)
    assert "Suivi d'une demande" in html and "ne passent jamais dans l'adresse de la page" in html


def test_S06_la_confidentialite_explique_le_paiement(client):
    html = texte(client)
    assert "Paiement des frais" in html and "numéro mobile money" in html and "ne vous demande jamais votre code secret" in html
    assert "ne garde ni le numéro ni le résultat" in html


def test_S11_les_cinq_po_portent_les_textes_du_lot_3():
    attendus = [
        "Paiement des frais",
        "Vérification indisponible (site en données d'exemple)",
        "Carte valide",
        "Demande envoyée",
        "Confirmez sur votre téléphone",
        "Aucune association membre trouvée",
    ]
    for code in ("fr", "ln", "sw", "lua", "kg"):
        po = (RACINE / "locale" / code / "LC_MESSAGES" / "django.po").read_text(encoding="utf-8")
        presents = {ast.literal_eval(ligne[6:]) for ligne in po.splitlines() if ligne.startswith("msgid ") and ligne != 'msgid ""'}
        for t in attendus:
            assert t in presents, f"{code} : « {t} » absent du .po"


def test_vocabulaire_et_marque_des_pages_du_lot_3(client, api):
    """« association membre », jamais « structure » ; aucune mention « COPTAM » ; nom officiel FENAMO-RDC."""
    api.config(paiement_en_ligne=True)
    for chemin in ("/associations/", "/associations/alpha-motards/", "/verifier/", "/verifier/?numero=MBR0000123", "/adhesion/", "/adhesion/suivi/", "/adhesion/paiement/"):
        html = unescape(client.get(chemin).content.decode()).lower()
        assert "structure" not in html and "coptam" not in html, chemin
