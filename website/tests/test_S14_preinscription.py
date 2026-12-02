"""S-14 : se pré-enregistrer comme demandeur de carte de membre (API simulée, aucun appel réseau réel)."""
import gzip
import logging
import re
from pathlib import Path

import pytest
from django.conf import settings as reglages

from services import api_client, captcha, preinscription
from tests.aide_preinscription import CODE, IP, JPG, PDF, PNG, deposer, donnees, image, posts, texte

pytestmark = pytest.mark.django_db


# ---------- Page et protections ----------

def test_S14_page_formulaire(client, api):
    rep = client.get("/preinscription/")
    html = texte(rep)
    assert rep.status_code == 200
    assert "Se pré-enregistrer pour la carte de membre" in html
    assert 'name="site_web"' in html and 'name="captcha_jeton"' in html and 'name="ouverture"' in html and "csrfmiddlewaretoken" in html
    assert "Sexe" in html and "Genre" not in html
    assert "Antenne fictive de Lubumbashi" in html
    assert "Coordination fictive" in html
    assert 'name="photo"' in html and 'name="piece_identite"' in html
    assert 'src="data:image/png;base64,' in html  # captcha obligatoire


def test_S14_page_noindex_sans_cache_referrer_strict(client):
    rep = client.get("/preinscription/")
    assert 'name="robots" content="noindex, nofollow"' in texte(rep)
    assert rep["Cache-Control"] == "no-store"
    assert rep["Referrer-Policy"] == "strict-origin"
    assert "preinscription" not in texte(client.get("/sitemap.xml"))
    assert "Disallow: /preinscription/" in texte(client.get("/robots.txt"))


def test_S14_aucun_cookie_de_session_pour_un_visiteur(client):
    rep = client.get("/preinscription/")
    assert "sessionid" not in rep.cookies
    rep = deposer(client)
    assert "sessionid" not in rep.cookies


def test_S14_liste_des_antennes_en_cache(client, api):
    client.get("/preinscription/")
    client.get("/preinscription/")
    assert len([a for a in api.appels if a[1] == "preinscription/antennes/"]) == 1


def test_S14_fragments_lieu_antenne_captcha(client, api):
    lieu = texte(client.get("/preinscription/lieu/?coordination=KZ"))
    assert "Antenne fictive de Lubumbashi" in lieu and 'hx-swap-oob="innerHTML"' in lieu
    ant = texte(client.get("/preinscription/antenne/?antenne=AN1"))
    assert "lundi 7" in ant and "12 avenue fictive" in ant and "Prochaine date possible" in ant
    complet = texte(client.get("/preinscription/antenne/?antenne=AN3"))
    assert "Aucune date libre" in complet
    assert "capacite" not in (ant + complet).lower()
    cap = texte(client.get("/preinscription/captcha/"))
    assert "data:image/png;base64," in cap and 'name="captcha_jeton"' in cap


# ---------- Dépôt réussi ----------

def test_S14_depot_nominal(client, api):
    rep = deposer(client)
    html = texte(rep)
    assert rep.status_code == 201
    assert CODE in html and "Pré-enregistrement reçu" in html
    assert "lundi 7" in html and "Numéro d'ordre 3" in html
    assert "12 avenue fictive" in html and "Une pièce d'identité en cours de validité" in html
    envoi = api.envois[-1]
    assert posts(api) and envoi["data"]["telephone"] == "+243897214563"
    assert envoi["data"]["genre"] == "femme" and envoi["data"]["date_naissance"] == "1996-04-12"
    assert envoi["data"]["consentement"] == "true" and isinstance(envoi["data"]["ouvert_le"], int)
    assert envoi["data"]["antenne"] == "AN1" and envoi["data"]["qualite"] == "motard"
    assert "mail" not in envoi["data"] and "association" not in envoi["data"]  # facultatifs vides : pas envoyés
    assert envoi["files"] == {}


def test_S14_succes_avec_l_ancien_format_de_code(client, api):
    api.repondre_fixture("preinscription/", "api_site_preinscription_programmee_ancien.json")
    rep = deposer(client)
    assert rep.status_code == 201 and "PRE-ABCDE-FGHJK" in texte(rep)


def test_S14_aucune_donnee_personnelle_reaffichee_dans_l_accuse(client):
    html = texte(deposer(client))
    zone = html.split('id="preins-zone"')[1].split('id="preins-impression"')[0]
    for valeur in ("Ilunga", "Patience", "897", "1996", "Rond-point"):
        assert valeur not in zone


def test_S14_journal_sans_code_ni_telephone_ni_saisie(client, caplog):
    caplog.set_level(logging.DEBUG)
    deposer(client, nom="Zzzmarqueur")
    client.post("/preinscription/suivi/", {"code": CODE, "telephone": "897 214 563"})
    texte = "\n".join(r.getMessage() for r in caplog.records)
    for valeur in (CODE, "897", "Zzzmarqueur", "Patience", "1996"):
        assert valeur not in texte


def test_S14_masque_du_journal_pour_le_suivi():
    assert api_client._masquer("preinscription/suivi/") == "preinscription/…"
    assert api_client._masquer("preinscription/reporter/") == "preinscription/…"
    assert api_client._masquer("preinscription/") == "preinscription/"


def test_S14_requete_ajax_rend_un_fragment(client):
    rep = client.post("/preinscription/", donnees(), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
    assert rep.status_code == 201 and rep["X-Preins"] == "1"
    assert "<html" not in texte(rep) and 'id="preins-impression"' in texte(rep)


# ---------- Images relayées en mémoire ----------

def test_S14_images_relayees_en_memoire_sans_fichier_temporaire(client, api, settings, tmp_path):
    temp = tmp_path / "tmp"
    temp.mkdir()
    settings.FILE_UPLOAD_TEMP_DIR = str(temp)
    gros = JPG + b"1" * (1900 * 1024)  # deux images de 1,9 Mo : plus de 2,5 Mo en tout (seuil par défaut de Django)
    piece = PNG + b"2" * (1900 * 1024)
    rep = client.post("/preinscription/", {**donnees(), "photo": image("p.jpg", gros), "piece_identite": image("c.png", piece, "image/png")})
    assert rep.status_code == 201
    envoi = api.envois[-1]
    assert envoi["files"]["photo"]["octets"] == gros and envoi["files"]["photo"]["type"] == "image/jpeg"
    assert envoi["files"]["piece_identite"]["octets"] == piece and envoi["files"]["piece_identite"]["type"] == "image/png"
    assert envoi["files"]["photo"]["nom"] == "photo.jpg"  # nom fixe : jamais le nom donné par le navigateur
    assert list(temp.iterdir()) == []
    assert not Path(settings.DEPOTS_DIR).exists() or list(Path(settings.DEPOTS_DIR).iterdir()) == []


def test_S14_image_refusee_par_le_site_rien_n_est_envoye(client, api):
    rep = client.post("/preinscription/", {**donnees(), "photo": image("faux.jpg", PDF, "image/jpeg")})
    assert rep.status_code == 400 and not posts(api)
    assert "Format non accepté" in texte(rep)
    rep = client.post("/preinscription/", {**donnees(), "piece_identite": image("gros.jpg", JPG + b"1" * (2 * 1024 * 1024))})
    assert rep.status_code == 400 and "dépasse 2" in texte(rep) and not posts(api)


def test_S14_corps_trop_volumineux(client, api, settings):
    settings.PREINSCRIPTION_CORPS_MAX = 3000
    rep = client.post("/preinscription/", {**donnees(), "photo": image("p.jpg", JPG + b"1" * 5000)})
    assert rep.status_code == 413 and "Envoi trop volumineux" in texte(rep) and not posts(api)


# ---------- Contrôles locaux ----------

@pytest.mark.parametrize("plus,message", [
    ({"nom": ""}, "Ce champ est obligatoire"),
    ({"date_naissance": "12/04/2012"}, "18 ans révolus"),
    ({"date_naissance": "pas une date"}, "Date non reconnue"),
    ({"telephone": "123"}, "9 chiffres après +243"),
    ({"mail": "pas-un-mail"}, "Adresse e-mail invalide"),
    ({"genre": ""}, "sexe"),
    ({"qualite": ""}, "Choisissez votre qualité"),
    ({"antenne": ""}, "Choisissez votre antenne"),
    ({"antenne": "ZZ9"}, "ne reçoit plus"),
    ({"consentement": ""}, "Cochez la case"),
])
def test_S14_erreurs_locales_a_cote_des_champs(client, api, plus, message):
    rep = deposer(client, **plus)
    html = texte(rep)
    assert rep.status_code == 400 and message in html and 'class="champ-erreur"' in html
    assert not posts(api)
    assert 'value="Mbuyi"' in html  # la saisie est gardée


def test_S14_saisie_gardee_et_nouveau_captcha_apres_erreur(client):
    html = texte(deposer(client, nom=""))
    assert 'value="Patience"' in html and 'value="897 214 563"' in html and "data:image/png;base64," in html


# ---------- Captcha, piège, jeton d'ouverture, limite par IP ----------

def test_S14_captcha_obligatoire_et_usage_unique(client, api):
    rep = deposer(client, captcha="")
    assert rep.status_code == 400 and "caractères ne correspondent pas" in texte(rep) and not posts(api)
    rep = deposer(client, captcha_jeton="")
    assert rep.status_code == 400 and not posts(api)
    epreuve = captcha.nouveau(IP)
    corps = donnees(captcha_jeton=epreuve["jeton"], captcha=epreuve["reponse"])
    assert client.post("/preinscription/", corps).status_code == 201
    rejoue = client.post("/preinscription/", {**corps, "ouverture": preinscription.jeton_ouverture()})
    assert rejoue.status_code == 400 and len(posts(api)) == 1  # jeton rejoué : refusé même avec la bonne réponse


def test_S14_champ_piege_faux_accuse_sans_appel(client, api):
    rep = deposer(client, site_web="http://spam")
    assert rep.status_code == 201 and "Pré-enregistrement reçu" in texte(rep)
    assert not posts(api)
    assert CODE not in texte(rep)


def test_S14_jeton_d_ouverture_falsifie(client, api):
    rep = deposer(client, ouverture="falsifie")
    assert rep.status_code == 400 and "resté ouvert trop longtemps" in texte(rep) and not posts(api)


def test_S14_trois_depots_par_jour_et_par_adresse_ip(client, api):
    for _i in range(3):
        assert deposer(client).status_code == 201
    rep = deposer(client)
    assert rep.status_code == 429 and "3 pré-enregistrements envoyés aujourd'hui" in texte(rep)
    assert len(posts(api)) == 3
    assert rep.has_header("Retry-After")
    # une autre adresse n'est pas bloquée
    assert client.post("/preinscription/", donnees(), REMOTE_ADDR="10.9.9.9").status_code == 201


def test_S14_depot_refuse_par_l_api_ne_compte_pas_dans_la_limite(client, api):
    # Un refus (fermé, complet, erreur de champ, limite de l'API) rend le passage : la limite des 3 dépôts n'est pas consommée
    for fixture in ("fermee", "complet", "invalide", "limite"):
        api.repondre_fixture("preinscription/", f"api_site_preinscription_{fixture}.json")
        for _i in range(2):
            assert deposer(client).status_code != 201
    api.surcharges.clear()
    for _i in range(3):
        assert deposer(client).status_code == 201


def test_S14_doublon_reste_compte_dans_la_limite_pas_d_oracle(client, api):
    api.repondre_fixture("preinscription/", "api_site_preinscription_doublon.json")
    assert [deposer(client).status_code for _i in range(4)] == [409, 409, 409, 429]
    assert len(posts(api)) == 3  # le 4e n'atteint pas l'API


def test_S14_message_de_doublon_neutre_sans_mention_du_telephone(client, api):
    api.repondre_fixture("preinscription/", "api_site_preinscription_doublon.json")
    html = texte(deposer(client)).lower()
    corps = html[html.index("déjà en cours"):]
    assert "téléphone" not in corps.split("</div>")[0]


def test_S14_api_coupee_ne_consomme_pas_la_limite(client, api):
    api.repondre("preinscription/", 503, {})
    for _i in range(4):
        assert deposer(client).status_code != 429
    api.surcharges.clear()
    for _i in range(3):
        assert deposer(client).status_code == 201


def test_S14_envois_paralleles_ne_depassent_pas_la_limite(settings):
    # Le passage est pris de façon atomique avant l'appel : 12 envois simultanés ne laissent passer que 3 dépôts
    import threading
    from services import limites
    settings.PREINSCRIPTION_LIMITE_IP = 3
    passes, verrou = [], threading.Lock()

    def tenter():
        n, _attente = limites.compter("10.1.2.3", "preinscription-parallele", 3600)
        if n <= 3:
            with verrou:
                passes.append(n)

    fils = [threading.Thread(target=tenter) for _i in range(12)]
    [f.start() for f in fils]
    [f.join() for f in fils]
    assert sorted(passes) == [1, 2, 3]
    limites.decompter("10.1.2.3", "preinscription-parallele")
    assert limites.lire("10.1.2.3", "preinscription-parallele", 3600)[0] == 11


def test_S14_decompter_ne_descend_pas_sous_zero():
    from services import limites
    limites.compter("10.4.4.4", "x-decompte", 60)
    limites.decompter("10.4.4.4", "x-decompte")
    limites.decompter("10.4.4.4", "x-decompte")
    assert limites.lire("10.4.4.4", "x-decompte", 60)[0] == 0


def test_S14_ipv6_regroupee_par_prefixe_64(settings):
    from services import limites
    settings.CONTACT_PROXY_COUNT = 0
    a = limites.ip_client({"REMOTE_ADDR": "2001:db8:1:2:aaaa:bbbb:cccc:dddd"})
    b = limites.ip_client({"REMOTE_ADDR": "2001:db8:1:2:1111:2222:3333:4444"})
    c = limites.ip_client({"REMOTE_ADDR": "2001:db8:1:3::1"})
    assert a == b == "2001:db8:1:2::" and c != a
    assert limites.ip_client({"REMOTE_ADDR": "::ffff:192.0.2.7"}) == "192.0.2.7"
    assert limites.ip_client({"REMOTE_ADDR": "192.0.2.7"}) == "192.0.2.7"


# ---------- Réponses refusées par l'API ----------

def test_S14_api_400_erreurs_a_cote_des_champs(client, api):
    api.repondre_fixture("preinscription/", "api_site_preinscription_invalide.json")
    rep = deposer(client)
    html = texte(rep)
    assert rep.status_code == 400 and "5 champs à corriger" in html
    assert "Il faut avoir 18 ans ou plus." in html and "Format refusé : utilisez une image JPEG ou PNG." in html
    assert 'value="Patience"' in html


def test_S14_api_403_accueil_ferme(client, api):
    api.repondre_fixture("preinscription/", "api_site_preinscription_fermee.json")
    rep = deposer(client)
    assert rep.status_code == 403 and "ne reçoit plus de pré-enregistrements" in texte(rep)


def test_S14_api_409_doublon_renvoie_au_suivi(client, api):
    api.repondre_fixture("preinscription/", "api_site_preinscription_doublon.json")
    html = texte(deposer(client))
    assert "Un pré-enregistrement est déjà en cours" in html and "/preinscription/suivi/" in html


def test_S14_api_409_complet_propose_une_autre_antenne_sans_capacite(client, api):
    api.repondre_fixture("preinscription/", "api_site_preinscription_complet.json")
    html = texte(deposer(client, antenne="AN3"))
    assert "Plus de date libre à Antenne fictive complète" in html
    assert "Antenne fictive de Lubumbashi reçoit dès le lundi 7" in html


def test_S14_api_429_et_413(client, api):
    api.repondre_fixture("preinscription/", "api_site_preinscription_limite.json")
    rep = deposer(client)
    assert rep.status_code == 429 and rep["Retry-After"] == "1800" and "30 minutes" in texte(rep)
    api.repondre("preinscription/", 413, {"detail": "Requête trop volumineuse."})
    assert deposer(client).status_code == 413


# ---------- Mode exemple, verrou F-07, mode dégradé S-12 ----------

def test_S14_mode_exemple_sans_formulaire_ni_appel(client, api):
    api.inactive()
    rep = client.get("/preinscription/")
    html = texte(rep)
    assert rep.status_code == 200 and "Pré-enregistrement pas encore ouvert" in html and 'id="preins-formulaire"' not in html
    assert not posts(api)
    assert deposer(client).status_code == 200 and not posts(api)


def test_S14_verrou_f07(client, api):
    api.verrouillee("Maintenance : retour demain.")
    rep = client.get("/preinscription/")
    assert "Pré-enregistrement suspendu" in texte(rep) and "Maintenance : retour demain." in texte(rep)
    assert not posts(api)


def test_S14_api_coupee_service_momentanement_indisponible(client, api):
    api.coupee()
    rep = client.get("/preinscription/")
    assert rep.status_code == 200 and "Service momentanément indisponible" in texte(rep)
    assert 'id="preins-formulaire"' not in texte(rep)


def test_S14_copie_perimee_n_ouvre_pas_le_formulaire(client, api):
    assert "Antenne fictive" in texte(client.get("/preinscription/"))
    api_client.purger_cache()  # la copie fraîche disparaît, la copie de secours reste
    api.coupee()
    html = texte(client.get("/preinscription/"))
    assert "Service momentanément indisponible" in html and 'name="captcha_jeton"' not in html


def test_S14_api_coupee_pendant_le_depot_garde_la_saisie(client, api):
    client.get("/preinscription/")
    corps = donnees()
    api.coupee()  # la liste des antennes est encore en cache frais : le dépôt part puis échoue
    rep = client.post("/preinscription/", corps)
    assert rep.status_code == 503 and "Service momentanément indisponible" in texte(rep)
    assert 'value="Patience"' in texte(rep)


# ---------- Menu, accueil, poids, script, texte de confidentialité ----------

def test_S14_menu_rubrique_carte_de_membre_et_accueil(client):
    html = texte(client.get("/"))
    assert 'href="/preinscription/"' in html and "Carte de membre" in html and "Se pré-enregistrer" in html
    assert 'href="/preinscription/suivi/"' in html and 'href="/preinscription/formulaire/"' in html
    page = texte(client.get("/preinscription/"))
    assert re.search(r'<a href="/preinscription/" aria-current="page"><span>Carte de membre', page)


def test_S14_poids_de_la_page_sous_150_ko_hors_captcha(client):
    html = texte(client.get("/preinscription/"))
    html = re.sub(r'<img class="captcha-image"[^>]*>', "", html)
    total = len(gzip.compress(html.encode()))
    racine = Path(reglages.BASE_DIR) / "static"
    for chemin in ("css/tokens.css", "css/site.css", "js/theme.js", "js/site.js", "js/preinscription.js", "vendor/htmx.min.js", "img/icons.svg"):
        total += len(gzip.compress((racine / chemin).read_bytes()))
    for chemin in ("img/logo-160.webp", "img/favicon.png", "fonts/atkinson-hyperlegible-next-400.woff2", "fonts/barlow-condensed-600.woff2"):
        total += (racine / chemin).stat().st_size
    assert total < 150 * 1024, f"{total / 1024:.0f} Ko"


def test_S14_script_de_reduction_compact_et_sans_envoi_externe():
    source = (Path(reglages.BASE_DIR) / "static/js/preinscription.js").read_text(encoding="utf-8")
    assert len(gzip.compress(source.encode())) < 6 * 1024
    assert "http://" not in source and "https://" not in source and "fetch(" not in source
    assert ".open('POST', formulaire.action)" in source  # seule destination : l'action du formulaire


def test_S14_confidentialite_complete(client):
    html = texte(client.get("/confidentialite/"))
    assert 'id="preinscription"' in html and "pré-enregistrement" in html.lower()
    assert "à valider par la FENAMO" in html
