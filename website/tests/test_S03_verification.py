"""S-03 : vérification publique (/verifier/ et /v/<jeton>/). API simulée avec les fixtures `api_site_verifier_*.json`.

Points vérifiés : liste blanche du § 10.2 (même si l'API renvoie davantage), verdict en h1, heure de consultation, jamais de cache,
noindex, limite de 20 par heure et par IP puis captcha local à usage unique, 404 = « inconnu », « non valide » = numéro seul,
mode exemple, verrou F-07, panne.
"""
import gzip
import re
from html import unescape
from pathlib import Path

import pytest
from django.test import Client

from services import captcha
from tests.conftest import charger

MEMBRE = "/verifier/?numero=MBR0000123"
ENGIN = "/verifier/?numero=001KIN"
JETON_MEMBRE = "jetonmembre0123456789"


def page(rep):
    return unescape(rep.content.decode()).replace(" ", " ").replace(" ", " ")


def appels_verification(api):
    return [a for a in api.appels if a[1].startswith("verifier/")]


# ---------- Page de saisie ----------

def test_S03_la_saisie_est_une_page_noindex_sans_cache_avec_un_formulaire_get(client, api):
    rep = client.get("/verifier/")
    html = page(rep)
    assert rep.status_code == 200 and "no-store" in rep["Cache-Control"]
    assert 'name="robots" content="noindex' in html
    assert '<form class="qr-saisie" action="/verifier/" method="get" role="search">' in html and 'name="numero"' in html
    assert "<h1" in html and "Vérifier une carte ou un engin" in html
    assert not appels_verification(api)


# ---------- Résultats : membre ----------

def test_S03_membre_actif_verdict_en_h1_et_champs_autorises(client, api):
    rep = client.get(MEMBRE)
    html = page(rep)
    assert rep.status_code == 200 and html.count("<h1") == 1
    assert re.search(r'<h1 class="verdict verdict--actif">.*Carte valide', html, re.S)
    for attendu in ("Jean Mukendi", "KN-E/0000123", "Conducteur", "ALP", "Kinshasa", "Gombe", "PK-01", "Photo du membre"):
        assert attendu in html
    assert "no-store" in rep["Cache-Control"] and 'name="robots" content="noindex' in html
    assert appels_verification(api) == [("GET", "verifier/membre/MBR0000123/", {})]


def test_S03_heure_de_consultation_en_heure_de_kinshasa(client, api):
    html = page(client.get(MEMBRE))
    assert re.search(r"Consulté le 16/10/2026 <span class=\"insecable\">à 14 h 30</span>", html) and "Heure de Kinshasa" in html


def test_S03_la_saisie_est_normalisee_avant_l_appel(client, api):
    client.get("/verifier/?numero=mbr+0000123")
    assert appels_verification(api)[0][1] == "verifier/membre/MBR0000123/"


def test_S03_membre_sans_photo_affiche_les_initiales(client, api):
    corps = charger("api_site_verifier_membre.json")["body"]
    corps["donnees"]["photo"] = None
    api.repondre("verifier/membre/MBR0000123/", 200, corps)
    html = page(client.get(MEMBRE))
    assert 'class="photo-initiales"' in html and "JM" in html and "<img" not in html.split('class="verif-fiche"')[1]


def test_S03_photo_qui_n_est_pas_une_image_webp_en_data_uri_est_ignoree(client, api):
    corps = charger("api_site_verifier_membre.json")["body"]
    corps["donnees"]["photo"] = "javascript:alert(1)"
    api.repondre("verifier/membre/MBR0000123/", 200, corps)
    html = page(client.get(MEMBRE))
    assert "javascript:" not in html and "<img" not in html.split('class="verif-fiche"')[1]


def test_S03_champs_interdits_renvoyes_par_l_api_ne_sont_jamais_affiches(client, api):
    corps = charger("api_site_verifier_membre.json")["body"]
    corps["donnees"].update({
        "adresse": "ADRESSE-SECRETE", "telephone": "+243999000111", "mail": "secret@exemple.invalid", "date_naissance": "1980-01-01",
        "lieu_naissance": "LIEU-SECRET", "filiation": "FILIATION-SECRETE", "numero_electeur": "ELECTEUR-SECRET", "permis": "PERMIS-SECRET",
        "pieces": ["PIECE-SECRETE"], "famille": ["FAMILLE-SECRETE"], "historique": ["HISTORIQUE-SECRET"], "paiements": ["PAIEMENT-SECRET"],
        "id": 4242, "pk": 4242, "jeton": "JETON-INTERNE-SECRET",
    })
    corps["autre_niveau"] = "NIVEAU-SECRET"
    api.repondre("verifier/membre/MBR0000123/", 200, corps)
    html = page(client.get(MEMBRE))
    for secret in ("SECRET", "+243999000111", "1980-01-01", "4242"):
        assert secret not in html


def test_S03_champs_interdits_d_un_engin_jamais_affiches(client, api):
    corps = charger("api_site_verifier_engin.json")["body"]
    corps["donnees"].update({"moteur": "MOTEUR-SECRET", "chassis": "CHASSIS-SECRET", "jeton": "JETON-SECRET", "id": 77, "adresse": "ADRESSE-SECRETE"})
    api.repondre("verifier/engin/001KIN/", 200, corps)
    html = page(client.get(ENGIN))
    assert "SECRET" not in html and "ADRESSE" not in html
    for attendu in ("001KIN", "Moto (deux roues)", "Haojue", "Rouge", "AB123", "Jean Mukendi"):
        assert attendu in html


def test_S03_membre_a_renouveler(client, api):
    corps = charger("api_site_verifier_membre.json")["body"]
    corps["donnees"]["etat"] = "a_renouveler"
    api.repondre("verifier/membre/MBR0000123/", 200, corps)
    html = page(client.get(MEMBRE))
    assert "verdict--renouveler" in html and "À renouveler" in html and "Jean Mukendi" in html


def test_S03_validite_de_la_carte_affichee_quand_l_api_la_donne(client, api):
    corps = charger("api_site_verifier_membre.json")["body"]
    corps["donnees"]["validite_carte"] = "2026-12-31"
    api.repondre("verifier/membre/MBR0000123/", 200, corps)
    html = page(client.get(MEMBRE))
    assert "Carte valide jusqu'au" in html and "31/12/2026" in html


def test_S03_non_valide_affiche_le_numero_saisi_seul(client, api):
    api.repondre_fixture("verifier/membre/MBR0000123/", "api_site_verifier_non_valide.json")
    html = page(client.get(MEMBRE))
    assert "verdict--non-valide" in html and "Carte non valide" in html and "MBR0000123" in html
    assert "Jean Mukendi" not in html and "Gombe" not in html and "Photo du membre" not in html
    assert len(re.findall(r"<dt>", html.split('class="verif-fiche')[1].split("</dl>")[0])) == 1


def test_S03_non_valide_ignore_tout_autre_champ_meme_envoye_par_l_api(client, api):
    corps = charger("api_site_verifier_non_valide.json")["body"]
    corps["donnees"] = {"nom": "NOM-SECRET", "etat": "actif", "adresse": "ADRESSE-SECRETE"}
    api.repondre("verifier/membre/MBR0000123/", 200, corps)
    html = page(client.get(MEMBRE))
    assert "Carte non valide" in html and "SECRET" not in html


def test_S03_404_de_l_api_est_un_numero_inconnu(client, api):
    rep = client.get("/verifier/?numero=MBR9999999")
    html = page(rep)
    assert rep.status_code == 200
    assert "verdict--inconnu" in html and "Numéro inconnu" in html and "MBR9999999" in html and "Jean Mukendi" not in html


def test_S03_inconnu_propose_de_corriger_le_numero(client, api):
    html = page(client.get("/verifier/?numero=MBR9999999"))
    assert 'name="numero" value="MBR9999999"' in html


def test_S03_etat_inattendu_est_traite_comme_non_valide_sans_detail(client, api):
    corps = charger("api_site_verifier_membre.json")["body"]
    corps["donnees"]["etat"] = "suspendu"
    api.repondre("verifier/membre/MBR0000123/", 200, corps)
    html = page(client.get(MEMBRE))
    assert "Carte non valide" in html and "Jean Mukendi" not in html


# ---------- Résultats : engin et QR ----------

def test_S03_engin_trouve_par_son_numero(client, api):
    rep = client.get("/verifier/?numero=001kin")
    html = page(rep)
    assert "Engin identifié" in html and "Conducteur rattaché" in html and "Haojue" in html
    assert appels_verification(api)[0][1] == "verifier/engin/001KIN/"


def test_S03_lien_qr_membre_ouvre_directement_le_resultat(client, api):
    rep = client.get(f"/v/{JETON_MEMBRE}/")
    html = page(rep)
    assert rep.status_code == 200 and "Carte valide" in html and "Jean Mukendi" in html
    assert JETON_MEMBRE not in html.split("<main")[1]  # le jeton n'est pas répété dans la page
    assert "no-store" in rep["Cache-Control"] and 'name="robots" content="noindex' in html
    assert appels_verification(api)[0][1] == f"verifier/membre/{JETON_MEMBRE}/"


def test_S03_lien_qr_engin_essaie_l_engin_apres_le_membre(client, api):
    html = page(client.get("/v/jetonengin01234567890/"))
    assert "Engin identifié" in html
    assert [a[1] for a in appels_verification(api)] == ["verifier/membre/jetonengin01234567890/", "verifier/engin/jetonengin01234567890/"]


def test_S03_lien_qr_inconnu(client, api):
    html = page(client.get("/v/inconnuinconnuinconnu/"))
    assert "Numéro inconnu" in html and "Ce QR code n'est pas reconnu" in html and "inconnuinconnuinconnu" not in html.split("<main")[1]


def test_S03_le_jeton_garde_sa_casse(client, api):
    client.get("/v/AbCdEfGhIjKlMnOpQr/")
    assert appels_verification(api)[0][1] == "verifier/membre/AbCdEfGhIjKlMnOpQr/"


def test_S03_saisie_aux_caracteres_hors_motif_est_inconnue_sans_appel(client, api):
    html = page(client.get("/verifier/?numero=../../admin"))
    assert "Numéro inconnu" in html and not appels_verification(api)


# ---------- Jamais de cache, jamais de repli ----------

def test_S03_aucun_cache_chaque_verification_appelle_l_api(client, api):
    client.get(MEMBRE)
    client.get(MEMBRE)
    assert len(appels_verification(api)) == 2


def test_S03_jamais_de_resultat_ancien_quand_l_api_tombe(client, api):
    assert "Jean Mukendi" in page(client.get(MEMBRE))
    api.coupee()
    rep = client.get(MEMBRE)
    html = page(rep)
    assert rep.status_code == 503 and "Service momentanément indisponible" in html and "Jean Mukendi" not in html
    assert "aucun résultat ancien n'est affiché" in html and "disabled" in html


@pytest.mark.parametrize("statut", [401, 403, 429, 500])
def test_S03_refus_ou_erreur_de_l_api_service_indisponible(client, api, statut):
    api.repondre("verifier/membre/MBR0000123/", statut, {"detail": "refus"})
    rep = client.get(MEMBRE)
    assert rep.status_code == 503 and "Service momentanément indisponible" in page(rep)


def test_S03_reponse_hors_contrat_service_indisponible(client, api):
    api.repondre("verifier/membre/MBR0000123/", 200, {"resultat": "n'importe quoi"})
    assert client.get(MEMBRE).status_code == 503


def test_S03_verrou_f07_page_suspendue_sans_appel(client, api):
    api.verrouillee("Retour <b>demain</b>")
    rep = client.get(MEMBRE)
    brut = rep.content.decode()
    assert rep.status_code == 503 and "Service suspendu" in brut and "&lt;b&gt;demain&lt;/b&gt;" in brut
    assert "Jean Mukendi" not in brut


# ---------- Mode exemple ----------

def test_S03_mode_exemple_verification_indisponible_sans_appel(client, api):
    api.inactive()
    for chemin in ("/verifier/", MEMBRE, f"/v/{JETON_MEMBRE}/"):
        html = page(client.get(chemin))
        assert "Vérification indisponible (site en données d'exemple)" in html and "Données d'exemple" not in html
        assert "disabled" in html and "verdict" not in html
    assert not appels_verification(api)


def test_S03_403_inactif_de_l_api_bascule_en_mode_exemple(client, api):
    client.get("/verifier/")  # mode réel en cache
    api.repondre("verifier/membre/MBR0000123/", 403, {"statut": "inactif", "detail": "Données réelles désactivées."})
    html = page(client.get(MEMBRE))
    assert "site en données d'exemple" in html


# ---------- Limite par adresse IP puis captcha ----------

def test_S03_20_verifications_par_heure_puis_captcha(client, api):
    for _ in range(20):
        assert "Carte valide" in page(client.get(MEMBRE))
    appels = len(appels_verification(api))
    rep = client.get(MEMBRE)
    html = page(rep)
    assert rep.status_code == 200 and "20 vérifications en une heure" in html and 'class="captcha"' in html
    assert "Carte valide" not in html and len(appels_verification(api)) == appels  # la 21e n'atteint pas l'API
    assert 'value="MBR0000123"' in html  # le numéro est gardé
    assert 'name="captcha_jeton"' in html and "csrfmiddlewaretoken" in html


def capturer_epreuves(monkeypatch):
    epreuves = []
    vrai = captcha.nouveau

    def capture(*args, **kwargs):
        e = vrai(*args, **kwargs)
        epreuves.append(e)
        return e

    monkeypatch.setattr(captcha, "nouveau", capture)
    return epreuves


def jeton_de(rep):
    return re.search(r'name="captcha_jeton" value="([^"]+)"', rep.content.decode()).group(1)


def test_S03_captcha_juste_laisse_passer_une_fois(client, api, settings, monkeypatch):
    settings.VERIFICATION_LIMITE_IP = 1
    epreuves = capturer_epreuves(monkeypatch)
    client.get(MEMBRE)
    rep = client.get(MEMBRE)
    assert 'class="captcha"' in page(rep)
    suite = client.post("/verifier/", {"numero": "MBR0000123", "captcha_jeton": jeton_de(rep), "captcha": epreuves[-1]["reponse"].lower()})
    assert "Carte valide" in page(suite) and suite.status_code == 200
    # chaque vérification au-delà de la limite exige un nouveau captcha
    assert 'class="captcha"' in page(client.get(MEMBRE))


def test_S03_captcha_faux_nouvelle_image_et_message(client, api, settings, monkeypatch):
    settings.VERIFICATION_LIMITE_IP = 1
    epreuves = capturer_epreuves(monkeypatch)
    client.get(MEMBRE)
    rep = client.get(MEMBRE)
    faux = client.post("/verifier/", {"numero": "MBR0000123", "captcha_jeton": jeton_de(rep), "captcha": "XXXXXX"})
    html = page(faux)
    assert "Carte valide" not in html and "ne correspondent pas" in html and 'aria-invalid="true"' in html
    assert len(epreuves) == 2 and jeton_de(faux) != jeton_de(rep)


def test_S03_captcha_usage_unique(client, api, settings, monkeypatch):
    settings.VERIFICATION_LIMITE_IP = 1
    epreuves = capturer_epreuves(monkeypatch)
    client.get(MEMBRE)
    rep = client.get(MEMBRE)
    jeton, reponse = jeton_de(rep), epreuves[-1]["reponse"]
    assert "Carte valide" in page(client.post("/verifier/", {"numero": "MBR0000123", "captcha_jeton": jeton, "captcha": reponse}))
    rejoue = client.post("/verifier/", {"numero": "MBR0000123", "captcha_jeton": jeton, "captcha": reponse})
    assert "Carte valide" not in page(rejoue) and 'class="captcha"' in page(rejoue)


def test_S03_captcha_jeton_falsifie_refuse(client, api, settings):
    settings.VERIFICATION_LIMITE_IP = 1
    client.get(MEMBRE)
    rep = client.post("/verifier/", {"numero": "MBR0000123", "captcha_jeton": "forge:forge", "captcha": "ABCDEF"})
    assert "Carte valide" not in page(rep) and "ne correspondent pas" in page(rep)
    assert not [a for a in appels_verification(api) if a][1:]


def test_S03_autre_image_donne_une_nouvelle_epreuve_sans_message_d_erreur(client, api, settings, monkeypatch):
    settings.VERIFICATION_LIMITE_IP = 1
    capturer_epreuves(monkeypatch)
    client.get(MEMBRE)
    rep = client.get(MEMBRE)
    autre = client.post("/verifier/", {"numero": "MBR0000123", "autre_image": "1"})
    html = page(autre)
    assert 'class="captcha"' in html and "ne correspondent pas" not in html and jeton_de(autre) != jeton_de(rep)


def test_S03_captcha_aussi_sur_le_lien_qr(client, api, settings, monkeypatch):
    settings.VERIFICATION_LIMITE_IP = 1
    epreuves = capturer_epreuves(monkeypatch)
    client.get(f"/v/{JETON_MEMBRE}/")
    rep = client.get(f"/v/{JETON_MEMBRE}/")
    html = page(rep)
    assert 'class="captcha"' in html and f'action="/v/{JETON_MEMBRE}/"' in html
    suite = client.post(f"/v/{JETON_MEMBRE}/", {"captcha_jeton": jeton_de(rep), "captcha": epreuves[-1]["reponse"]})
    assert "Carte valide" in page(suite)


def test_S03_la_limite_est_par_adresse_ip(api, settings):
    settings.VERIFICATION_LIMITE_IP = 1
    a, b = Client(REMOTE_ADDR="10.1.1.1"), Client(REMOTE_ADDR="10.1.1.2")
    a.get(MEMBRE)
    assert 'class="captcha"' in page(a.get(MEMBRE))
    assert "Carte valide" in page(b.get(MEMBRE))


def test_S03_l_adresse_ip_vient_du_reglage_contact_ip_header(api, settings):
    settings.VERIFICATION_LIMITE_IP = 1
    settings.CONTACT_IP_HEADER = "HTTP_X_FORWARDED_FOR"
    settings.CONTACT_PROXY_COUNT = 1
    a, b = Client(HTTP_X_FORWARDED_FOR="192.0.2.1, 10.2.2.1"), Client(HTTP_X_FORWARDED_FOR="10.2.2.2")
    a.get(MEMBRE)
    assert 'class="captcha"' in page(a.get(MEMBRE))
    assert "Carte valide" in page(b.get(MEMBRE))


def test_S03_le_compteur_est_atomique_et_garde_une_empreinte_pas_l_adresse(client, api, settings):
    from django.core.cache import cache

    from services import limites

    assert [limites.compter("203.0.113.9", "verification", 3600)[0] for _ in range(4)] == [1, 2, 3, 4]
    cles = list(cache._cache.keys()) if hasattr(cache, "_cache") else []
    assert cles and not any("203.0.113.9" in str(c) for c in cles)
    assert all(re.fullmatch(r".*limite:verification:[0-9a-f]{32}(:debut)?", str(c)) for c in cles if "limite:" in str(c))


def test_S03_compteur_utilise_add_puis_incr(monkeypatch):
    from django.core.cache import cache

    from services import limites

    appels = []
    add, incr = cache.add, cache.incr
    monkeypatch.setattr(cache, "add", lambda *a, **k: (appels.append("add"), add(*a, **k))[1])
    monkeypatch.setattr(cache, "incr", lambda *a, **k: (appels.append("incr"), incr(*a, **k))[1])
    limites.compter("198.51.100.4", "verification", 3600)
    assert "add" in appels and "incr" in appels and appels.index("add") < appels.index("incr")


def test_S03_le_captcha_n_expose_pas_la_reponse_en_texte(client, api, settings, monkeypatch):
    settings.VERIFICATION_LIMITE_IP = 1
    epreuves = capturer_epreuves(monkeypatch)
    client.get(MEMBRE)
    rep = client.get(MEMBRE)
    html = rep.content.decode()
    image = re.search(r'<img class="captcha-image"[^>]*>', html).group(0)
    assert "<text" not in html.split("captcha-image")[1] and epreuves[-1]["reponse"] not in html and "<path" not in image
    assert "<svg" not in image and epreuves[-1]["reponse"] not in image
    assert "reponse" not in jeton_de(rep)


def test_S03_le_captcha_ne_depend_d_aucun_service_exterieur(client, api, settings):
    settings.VERIFICATION_LIMITE_IP = 1
    client.get(MEMBRE)
    html = client.get(MEMBRE).content.decode()
    assert not re.search(r"<(script|img|iframe|link)[^>]+(src|href)=[\"']https?://(?!localhost)", html.replace(settings.SITE_URL, ""))  # aucune ressource tierce
    formulaire = re.search(r'<form class="captcha".*?</form>', html, re.S).group(0)
    assert 'action="/verifier/"' in formulaire and "http" not in formulaire
    assert "recaptcha" not in html.lower() and "hcaptcha" not in html.lower()


def test_S03_csrf_exige_pour_soumettre_le_captcha(api):
    strict = Client(enforce_csrf_checks=True)
    assert strict.post("/verifier/", {"numero": "MBR0000123", "captcha": "ABCDEF"}).status_code == 403


def test_S03_pas_de_modification_ni_de_methode_inattendue(client, api):
    assert client.put("/verifier/").status_code == 405 and client.delete("/v/abc/").status_code == 405


# ---------- Légèreté et journalisation ----------

def test_S03_page_de_verification_sous_150_ko(client, api):
    """HTML + feuilles de style + script + sprite + logo + polices préchargées, comprimés, restent sous 150 Ko."""
    racine = Path(__file__).resolve().parent.parent
    rep = client.get(MEMBRE)
    html = rep.content.decode()
    total = len(gzip.compress(rep.content))
    ressources = set(re.findall(r'(?:href|src)="/static/([^"#]+)', html)) | {"img/icons.svg"}
    for chemin in ressources:
        fichier = racine / "static" / chemin
        if fichier.is_file() and not chemin.endswith(".png"):
            total += len(gzip.compress(fichier.read_bytes())) if fichier.suffix in (".css", ".js", ".svg") else fichier.stat().st_size
    assert "htmx" not in html  # pas de HTMX sur la vérification
    assert total < 150 * 1024, f"{total} octets"


def test_S03_aucune_valeur_saisie_n_est_journalisee(client, api, caplog):
    caplog.set_level("DEBUG")
    client.get("/verifier/?numero=MBR9999999")
    api.coupee()
    client.get("/verifier/?numero=MBR8888888")
    client.get("/v/jetonsecret0123456789/")
    journal = " | ".join(r.getMessage() for r in caplog.records if r.name.startswith(("services", "pages")))
    for valeur in ("MBR9999999", "MBR8888888", "jetonsecret0123456789"):
        assert valeur not in journal


# ---------- F-20 : nouvel identifiant de membre <code>/<7 chiffres> ----------

@pytest.mark.parametrize("saisie", ["KN-E%2F0000123", "kn-e+%2F+123", "kn-e/0000123", "KN-E%2F123"])
def test_S03_nouvel_identifiant_normalise_et_chemin_a_deux_segments(client, api, saisie):
    rep = client.get(f"/verifier/?numero={saisie}")
    html = page(rep)
    assert rep.status_code == 200 and "KN-E/0000123" in html and "Jean Mukendi" in html
    assert appels_verification(api) == [("GET", "verifier/membre/KN-E/0000123/", {})]


def test_S03_numero_d_engin_n_est_pas_pris_pour_un_membre(client, api):
    client.get("/verifier/?numero=001kn-e")
    assert [a[1] for a in appels_verification(api)] == ["verifier/engin/001KN-E/"]


def test_S03_nouvel_identifiant_hors_format_est_inconnu_sans_appel(client, api):
    rep = client.get("/verifier/?numero=KN-E%2F12345678")
    html = page(rep)
    assert rep.status_code == 200 and "verdict--inconnu" in html and "Numéro inconnu" in html
    assert "Jean Mukendi" not in html and "verdict--actif" not in html
    assert not appels_verification(api)


def test_S03_journal_masque_les_deux_segments(client, api, caplog):
    from services.api_client import _masquer
    assert _masquer("verifier/membre/KN-E/0000123/") == "verifier/membre/…"
    assert _masquer("verifier/membre/MBR0000123/") == "verifier/membre/…"
