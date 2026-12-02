"""S-03 (décision du 2026-11-29) : vérification par le nouvel identifiant de membre ``<code>/<7 chiffres>`` (ex. ``KN-E/0000123``).

Recette du lot T15 : saisie normalisée -> route de l'API à deux segments, ancien MBR (un segment) inchangé, numéro d'engin jamais pris pour
un membre, journal sans valeur saisie, champs du § 10.2 seulement, mode dégradé, aucun appel à la vraie API.
API simulée par les fixtures de `tests/fixtures/` (jamais de réseau réel).
"""
import pytest

from services import verification
from services.api_client import _masquer
from tests.conftest import charger
from tests.test_S03_verification import appels_verification, page

CHAMPS_AFFICHES = {"photo", "initiales", "nom", "identifiant", "qualite", "association", "coordination", "antenne", "parking", "etat", "validite"}


def chemins(api):
    return [a[1] for a in appels_verification(api)]


# ---------- Saisie -> route à deux segments ----------

@pytest.mark.parametrize("saisie", [
    "KN-E/0000123", "KN-E%2F0000123", "kn-e/0000123", "KN-E/123", "kn-e+%2F+123", "++kn-e+/+0123++", "Kn-E%20/%20000123",
])
def test_S03_nouveau_format_route_a_deux_segments_et_resultat(client, api, saisie):
    rep = client.get(f"/verifier/?numero={saisie}")
    html = page(rep)
    assert rep.status_code == 200 and "Carte valide" in html and "Jean Mukendi" in html and "KN-E/0000123" in html
    assert appels_verification(api) == [("GET", "verifier/membre/KN-E/0000123/", {})]  # un seul appel, deux segments, jamais « %2F »


def test_S03_autre_coordination_et_code_court(client, api):
    for saisie, attendu in (("kt/1", "verifier/membre/KT/0000001/"), ("KN-O%2F0000456", "verifier/membre/KN-O/0000456/")):
        api.appels.clear()
        html = page(client.get(f"/verifier/?numero={saisie}"))
        assert chemins(api) == [attendu]
        assert "verdict--inconnu" in html and "Jean Mukendi" not in html  # la fixture ne connaît que KN-E/0000123 : 404 de l'API = inconnu


def test_S03_nouveau_format_inconnu_404_de_l_api_affiche_le_numero_normalise(client, api):
    html = page(client.get("/verifier/?numero=kn-o/9"))
    assert "verdict--inconnu" in html and "Numéro inconnu" in html and "KN-O/0000009" in html


def test_S03_nouveau_format_non_valide_affiche_le_numero_seul(client, api):
    api.repondre_fixture("verifier/membre/KN-E/0000123/", "api_site_verifier_non_valide.json")
    html = page(client.get("/verifier/?numero=kn-e/123"))
    assert "verdict--non-valide" in html and "Carte non valide" in html and "KN-E/0000123" in html
    assert "Jean Mukendi" not in html and "Gombe" not in html


# ---------- Ancien MBR : inchangé ----------

@pytest.mark.parametrize("saisie", ["MBR0000123", "mbr0000123", "mbr+0000123", "+MBR+000+0123+"])
def test_S03_ancien_mbr_un_seul_segment_toujours_accepte(client, api, saisie):
    rep = client.get(f"/verifier/?numero={saisie}")
    assert rep.status_code == 200 and "Jean Mukendi" in page(rep)
    assert appels_verification(api) == [("GET", "verifier/membre/MBR0000123/", {})]


def test_S03_ancien_mbr_et_nouveau_donnent_la_meme_fiche(client, api):
    ancien = page(client.get("/verifier/?numero=MBR0000123"))
    nouveau = page(client.get("/verifier/?numero=KN-E/0000123"))
    for attendu in ("Jean Mukendi", "Carte valide", "Gombe", "PK-01"):
        assert attendu in ancien and attendu in nouveau


def test_S03_lien_qr_toujours_un_seul_segment(client, api):
    page(client.get("/v/jetonmembre0123456789/"))
    assert chemins(api) == ["verifier/membre/jetonmembre0123456789/"]


# ---------- Numéro d'engin jamais confondu ----------

@pytest.mark.parametrize("saisie,attendu", [
    ("001KN-E", "verifier/engin/001KN-E/"), ("001kn-e", "verifier/engin/001KN-E/"), ("00147KN-O", "verifier/engin/00147KN-O/"),
    ("123KT", "verifier/engin/123KT/"), ("001KIN", "verifier/engin/001KIN/"), ("0001KN-O", "verifier/engin/0001KN-O/"),
])
def test_S03_numero_d_engin_n_est_jamais_pris_pour_un_membre(client, api, saisie, attendu):
    client.get(f"/verifier/?numero={saisie}")
    assert chemins(api) == [attendu]  # un seul appel, objet « engin », jamais « verifier/membre/ »


def test_S03_est_membre_distingue_les_formes():
    assert verification.est_membre("KN-E/0000123") and verification.est_membre("MBR0000123")
    for engin in ("001KN-E", "00147KN-O", "123KT", "001KIN"):
        assert not verification.est_membre(engin)


# ---------- Saisie tolérante (alignée sur l'application) ----------

@pytest.mark.parametrize("saisie,attendu", [
    ("bu19", "BU/0000019"), ("BU 19", "BU/0000019"), ("bu-0000019", "BU/0000019"), ("BU0000019", "BU/0000019"),
    ("mbr67", "MBR0000067"), ("MBR67", "MBR0000067"), ("MBR0000067", "MBR0000067"),
    ("kn-e19", "KN-E/0000019"), ("KN-E-19", "KN-E/0000019"), ("KN-O-19", "KN-O/0000019"), ("KOC 7", "KOC/0000007"),
    ("AB12", "AB/0000012"), ("kn-e / 123", "KN-E/0000123"), ("KN-E0000123", "KN-E/0000123"),
    ("kn e 19", "KN-E/0000019"), ("KN E/19", "KN-E/0000019"), ("kn - o 0000019", "KN-O/0000019"),
])
def test_S03_saisie_tolerante_normalisee_comme_l_application(saisie, attendu):
    assert verification.normaliser(saisie) == attendu
    assert verification.est_membre(attendu)


@pytest.mark.parametrize("saisie", ["001KN-E", "0001KN-O", "", "   ", "12345678", "BU12345678", "123KT", "001KIN"])
def test_S03_saisie_tolerante_faux_positifs(saisie):
    assert verification.normaliser_membre(saisie) is None
    assert not verification.est_membre(verification.normaliser(saisie))


def test_S03_jeton_qr_jamais_pris_pour_un_membre():
    jeton = "AbCdEfGhIjKlMnOp"  # 16 caractères
    assert verification.normaliser(jeton) == jeton and not verification.est_membre(jeton)
    assert verification.normaliser("Jeton0123456789ab", par_jeton=True) == "Jeton0123456789ab"
    assert verification.normaliser_membre(jeton) is None


@pytest.mark.parametrize("saisie,attendu", [
    ("bu19", "verifier/membre/BU/0000019/"), ("BU 19", "verifier/membre/BU/0000019/"), ("mbr67", "verifier/membre/MBR0000067/"),
    ("kn-e-19", "verifier/membre/KN-E/0000019/"), ("KOC 7", "verifier/membre/KOC/0000007/"), ("AB12", "verifier/membre/AB/0000012/"),
])
def test_S03_saisie_tolerante_chemin_api(client, api, saisie, attendu):
    client.get("/verifier/", {"numero": saisie})
    assert chemins(api) == [attendu]


def test_S03_huit_chiffres_et_texte_vide_sans_membre(client, api):
    client.get("/verifier/", {"numero": "BU12345678"})
    assert not any("verifier/membre/" in c for c in chemins(api))
    api.appels.clear()
    client.get("/verifier/", {"numero": "  "})
    assert not appels_verification(api)


def test_S03_engin_trouve_reste_affiche_comme_engin(client, api):
    html = page(client.get("/verifier/?numero=001kin"))
    assert "Engin identifié" in html and "Haojue" in html


# ---------- Hors norme : inconnu, sans appel ----------

@pytest.mark.parametrize("saisie", [
    "KN-E%2F12345678", "KN-E%2F", "%2F0000123", "KN-E%2F0000123%2Fextra", "KN-E%2F%2F123", "A%2FB%2F1", "KN-E%2F12a", "KN-E%5C0000123",
    "KN-E%2F0000123%3Fx%3D1", "..%2F0000123", "ABCDEFGHIJK%2F0000123",
])
def test_S03_nouveau_format_hors_norme_est_inconnu_sans_appel(client, api, saisie):
    rep = client.get(f"/verifier/?numero={saisie}")
    html = page(rep)
    assert rep.status_code == 200
    assert "verdict--inconnu" in html and "Numéro inconnu" in html  # assertion durcie : plus de « ou statut 200 »
    assert "Jean Mukendi" not in html and "Carte valide" not in html and "verdict--actif" not in html
    assert not appels_verification(api)


# ---------- Journal : aucune valeur saisie ----------

def test_S03_journal_masque_tous_les_segments_saisis():
    assert _masquer("verifier/membre/KN-E/0000123/") == "verifier/membre/…"
    assert _masquer("verifier/membre/MBR0000123/") == "verifier/membre/…"
    assert _masquer("verifier/engin/001KN-E/") == "verifier/engin/…"
    assert "KN-E" not in _masquer("verifier/membre/KN-E/0000123/") and "0000123" not in _masquer("verifier/membre/KN-E/0000123/")


def test_S03_aucune_valeur_saisie_dans_le_journal_nouveau_format(client, api, caplog):
    caplog.set_level("DEBUG")
    client.get("/verifier/?numero=KN-E/0000123")  # trouvé
    client.get("/verifier/?numero=KN-O/0000456")  # 404 de l'API
    client.get("/verifier/?numero=KN-E/12345678")  # hors norme
    api.repondre("verifier/membre/KT/0000009/", 500, {"detail": "boum"})
    client.get("/verifier/?numero=KT/9")  # erreur de l'API
    api.coupee()
    client.get("/verifier/?numero=KN-E/0000321")  # API injoignable
    journal = " | ".join(r.getMessage() for r in caplog.records if r.name.startswith(("services", "pages")))
    for valeur in ("0000123", "0000456", "12345678", "0000009", "0000321", "KN-E/", "KN-O/", "KT/"):
        assert valeur not in journal, valeur


# ---------- § 10.2 : champs affichés seulement ----------

def test_S03_champs_affiches_exactement_ceux_du_10_2(api):
    etat = verification.verifier("kn-e / 123", "203.0.113.7")
    assert etat.cas == "actif" and set(etat.donnees) == CHAMPS_AFFICHES
    assert etat.donnees["identifiant"] == "KN-E/0000123" and etat.numero == "KN-E/0000123"


def test_S03_champs_interdits_envoyes_par_l_api_jamais_affiches_nouveau_format(client, api):
    corps = charger("api_site_verifier_membre.json")["body"]
    corps["donnees"].update({
        "adresse": "ADRESSE-SECRETE", "telephone": "+243999000111", "mail": "secret@exemple.invalid", "date_naissance": "1980-01-01",
        "filiation": "FILIATION-SECRETE", "numero_electeur": "ELECTEUR-SECRET", "permis": "PERMIS-SECRET", "pieces": ["PIECE-SECRETE"],
        "famille": ["FAMILLE-SECRETE"], "paiements": ["PAIEMENT-SECRET"], "identifiant_mbr": "MBR0004242", "jeton": "JETON-SECRET",
        "compteur_membres": 77, "pk": 4242,
    })
    corps["autre"] = "AUTRE-SECRET"
    api.repondre("verifier/membre/KN-E/0000123/", 200, corps)
    html = page(client.get("/verifier/?numero=KN-E/0000123"))
    assert "Jean Mukendi" in html
    for secret in ("SECRET", "SECRETE", "243999000111", "1980", "MBR0004242", "4242"):
        assert secret not in html, secret


def test_S03_identifiant_affiche_est_celui_de_l_api_borne_et_echappe(client, api):
    corps = charger("api_site_verifier_membre.json")["body"]
    corps["donnees"]["identifiant"] = "<script>alert(1)</script>KN-E/0000123"
    api.repondre("verifier/membre/KN-E/0000123/", 200, corps)
    brut = client.get("/verifier/?numero=KN-E/0000123").content.decode()
    assert "<script>alert(1)" not in brut


# ---------- Limite, captcha, méthodes ----------

def test_S03_le_nouveau_format_compte_dans_la_limite_par_ip(client, api, settings):
    settings.VERIFICATION_LIMITE_IP = 1
    assert "Carte valide" in page(client.get("/verifier/?numero=KN-E/0000123"))
    rep = client.get("/verifier/?numero=KN-E/0000123")
    assert 'class="captcha"' in rep.content.decode() and "Jean Mukendi" not in page(rep)
    assert len(appels_verification(api)) == 1  # pas d'appel tant que le captcha n'est pas résolu


def test_S03_nouveau_format_aucun_cache_et_noindex(client, api):
    rep = client.get("/verifier/?numero=KN-E/0000123")
    assert "no-store" in rep["Cache-Control"] and 'name="robots" content="noindex' in page(rep)
    client.get("/verifier/?numero=KN-E/0000123")
    assert len(appels_verification(api)) == 2  # jamais de repli sur un résultat gardé


# ---------- Mode dégradé ----------

def test_S03_api_coupee_service_indisponible_sans_resultat_ancien(client, api):
    assert "Jean Mukendi" in page(client.get("/verifier/?numero=KN-E/0000123"))
    api.coupee()
    rep = client.get("/verifier/?numero=KN-E/0000123")
    html = page(rep)
    assert rep.status_code == 503 and "Service momentanément indisponible" in html
    assert "verdict--actif" not in html


@pytest.mark.parametrize("statut", [401, 403, 429, 500])
def test_S03_erreur_de_l_api_nouveau_format_service_indisponible(client, api, statut):
    api.repondre("verifier/membre/KN-E/0000123/", statut, {"detail": "refus"})
    rep = client.get("/verifier/?numero=KN-E/0000123")
    assert rep.status_code == 503 and "Service momentanément indisponible" in page(rep)


def test_S03_reponse_hors_contrat_nouveau_format_service_indisponible(client, api):
    api.repondre("verifier/membre/KN-E/0000123/", 200, {"resultat": "n'importe quoi"})
    assert client.get("/verifier/?numero=KN-E/0000123").status_code == 503


def test_S03_verrou_f07_nouveau_format_page_suspendue_sans_appel_de_verification(client, api):
    api.verrouillee("Retour demain")
    rep = client.get("/verifier/?numero=KN-E/0000123")
    assert rep.status_code == 503 and "Service suspendu" in rep.content.decode() and "Jean Mukendi" not in rep.content.decode()
    assert not appels_verification(api)


def test_S03_mode_exemple_nouveau_format_sans_appel(client, api):
    api.inactive()
    html = page(client.get("/verifier/?numero=KN-E/0000123"))
    assert "Vérification indisponible (site en données d'exemple)" in html and "verdict" not in html
    assert not appels_verification(api)


# ---------- Aucun appel à la vraie API ----------

def test_S03_aucun_appel_reseau_reel(client, api, aucun_reseau):
    for numero in ("KN-E/0000123", "MBR0000123", "001KIN", "KN-O/0000456", "KN-E/12345678"):
        client.get(f"/verifier/?numero={numero}")
    assert aucun_reseau == []  # aucune connexion sortante : tout est passé par l'API simulée
    assert all(a[0] == "GET" for a in api.appels)
