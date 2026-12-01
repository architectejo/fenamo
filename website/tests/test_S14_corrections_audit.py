"""S-14 à S-16 : corrections de l'audit sécurité et de la relecture (pièces par codes stables, robots, plafond de corps, alphabet)."""
import pytest

from services import preinscription
from tests.aide_preinscription import deposer, texte

pytestmark = pytest.mark.django_db

CORPS = {
    "statut": "programmee", "code": "PRE-ABCDE-FGHJK", "rendez_vous": "2026-12-07", "ordre": 3,
    "antenne": {"code": "AN1", "nom": "Antenne fictive de Lubumbashi", "adresse_bureau": "12 avenue fictive", "horaires": "8 h à 15 h"},
    "pieces_a_apporter": ["piece_identite", "jeton_residence", "photo_identite", "permis_conduire"],
    "pieces_a_apporter_libelles": ["libellé 1", "libellé 2", "libellé 3", "libellé 4"],
    "detail": "enregistree",
}


def test_pieces_traduites_par_le_site_a_partir_des_codes_stables(client, api):
    api.repondre("preinscription/", 201, CORPS)
    html = texte(deposer(client))
    assert "Une pièce d'identité en cours de validité" in html and "Le permis de conduire (pour un motard)" in html
    assert "libellé 1" not in html and "piece_identite" not in html and "enregistree" not in html
    assert "Conservez votre code de suivi" in preinscription.detail_accuse("enregistree")
    assert preinscription.detail_accuse("Texte libre ancien") == "Texte libre ancien"


def test_pieces_repli_sur_les_libelles_de_l_api_pour_un_code_inconnu(client, api):
    api.repondre("preinscription/", 201, {**CORPS, "pieces_a_apporter": ["piece_identite", "carte_nouvelle"], "pieces_a_apporter_libelles": ["x", "Une carte nouvelle"]})
    html = texte(deposer(client))
    assert "Une carte nouvelle" in html and "carte_nouvelle" not in html


def test_pieces_code_inconnu_sans_libelle_jamais_affiche_et_ancienne_api_en_phrases():
    assert preinscription._pieces(["code_inconnu"]) == []
    assert preinscription._pieces(["Une phrase de l'ancienne API"]) == ["Une phrase de l'ancienne API"]
    assert preinscription._pieces("pas une liste") == []


def test_alphabet_du_faux_code_identique_a_l_alphabet_reel():
    assert preinscription.ALPHABET_CODE == "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    assert all(preinscription.CODE.match(preinscription._code_fictif()) for _i in range(200))
    assert preinscription.CODE.match("PRE-LLLLL-LLLLL")


def test_robots_interdit_les_pages_sensibles_sous_tous_les_prefixes_de_langue(client):
    corps = texte(client.get("/robots.txt"))
    for prefixe in ("", "/ln", "/sw", "/lua", "/kg"):
        for chemin in ("/verifier/", "/v/", "/adhesion/suivi/", "/adhesion/paiement/", "/preinscription/"):
            assert f"Disallow: {prefixe}{chemin}\n" in corps + "\n"


def test_corps_annonce_bien_au_dela_du_plafond_refuse_sans_lecture(client, api):
    rep = client.post("/preinscription/", {"nom": "x"}, CONTENT_LENGTH=str(50 * 1024 * 1024))
    assert rep.status_code == 413 and rep["Cache-Control"] == "no-store"
    assert not [a for a in api.appels if a[0] == "POST"]


def test_plafonds_en_mo_acceptent_les_decimales():
    from django.conf import settings
    assert isinstance(settings.PREINSCRIPTION_PIECE_MAX, int) and isinstance(settings.PREINSCRIPTION_CORPS_MAX, int)
    assert isinstance(settings.PIECES_TAILLE_MAX, int)


def test_jour_est_public():
    from services import site_api
    import datetime
    assert site_api.jour("2026-12-07") == datetime.date(2026, 12, 7) and site_api.jour("n'importe quoi") is None


def test_confidentialite_dit_vrai_sur_le_code_la_convocation_et_les_images(client):
    html = texte(client.get("/confidentialite/"))
    assert "fabriquée par le serveur du site" in html and "dans votre navigateur à partir de ce que vous venez" not in html
    assert "aucun journal du serveur" in html
    assert "elles partent telles quelles" in html and "retire la date et la position" in html
    assert "à valider par la FENAMO" in html


# ---------- Aucun fichier temporaire, quelle que soit la taille jusqu'au plafond et quel que soit le préfixe de langue ----------

@pytest.mark.parametrize("prefixe", ["", "/ln", "/sw", "/lua", "/kg"])
@pytest.mark.parametrize("pieces_ko", [(2400, 2400), (4000, 0), (3000, 1900), (5200, 1000)], ids=["2x2,4Mo", "4Mo", "3Mo+1,9Mo", "plus de 5Mo"])
def test_aucun_fichier_temporaire_jusqu_au_plafond_et_au_dela(client, api, langues_completes, settings, tmp_path, monkeypatch, prefixe, pieces_ko):
    from django.core.files import uploadedfile
    from tests.aide_preinscription import JPG, PNG, image
    api.config(langues_actives=["fr", "ln", "sw", "lua", "kg"])
    temp = tmp_path / "tmp"
    temp.mkdir()
    settings.FILE_UPLOAD_TEMP_DIR = str(temp)
    crees = []
    original = uploadedfile.TemporaryUploadedFile.__init__

    def espion(self, *args, **kwargs):
        crees.append(args)
        original(self, *args, **kwargs)

    monkeypatch.setattr(uploadedfile.TemporaryUploadedFile, "__init__", espion)
    fichiers = {"photo": image("p.jpg", JPG + b"1" * (pieces_ko[0] * 1024))}
    if pieces_ko[1]:
        fichiers["piece_identite"] = image("c.png", PNG + b"2" * (pieces_ko[1] * 1024), "image/png")
    rep = client.post(f"{prefixe}/preinscription/", {**donnees_valides(), **fichiers})
    assert rep.status_code < 500 and rep.status_code != 302
    assert crees == [], "un fichier temporaire a été créé"
    assert list(temp.iterdir()) == []


def donnees_valides():
    from tests.aide_preinscription import donnees
    return donnees()


@pytest.mark.parametrize("prefixe", ["", "/ln", "/kg"])
def test_corps_de_plus_de_20_mo_refuse_sans_fichier_temporaire(client, api, langues_completes, settings, tmp_path, prefixe):
    from tests.aide_preinscription import JPG, image
    api.config(langues_actives=["fr", "ln", "sw", "lua", "kg"])
    temp = tmp_path / "tmp"
    temp.mkdir()
    settings.FILE_UPLOAD_TEMP_DIR = str(temp)
    rep = client.post(f"{prefixe}/preinscription/", {**donnees_valides(), "photo": image("p.jpg", JPG + b"1" * (21 * 1024 * 1024))})
    assert rep.status_code == 413 and list(temp.iterdir()) == []
