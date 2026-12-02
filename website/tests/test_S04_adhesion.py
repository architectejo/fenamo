"""S-04 : demande d'adhésion en 3 étapes. API simulée avec les fixtures `api_site_adhesion_*.json` ; aucun appel réel.

Points vérifiés : saisie conservée en session, pièces contrôlées (type réel, 5 Mo, 12 Mo) puis transmises à l'API et EFFACÉES
(succès, refus, panne, erreur imprévue), champ piège, `ouvert_le` signé, 409/400/413/429, mode exemple, mode dégradé, CSRF.
"""
import re
import time
from html import unescape

import pytest
from django.test import Client

from services import adhesion as service
from tests.aide_adhesion import (
    ETAPE1, JPG, PDF, PNG, depots, envoyer, etape1, etape2, fichier, jusqu_a_l_etape3, parcours_complet, posts,
)
from tests.conftest import charger
from tests.aide_degrade import aucun_message_degrade


def brut(rep):
    return rep.content.decode()


def html(rep):
    """Page décodée, entités HTML défaites (apostrophes) et espaces insécables ramenées à des espaces."""
    return unescape(brut(rep)).replace(" ", " ").replace(" ", " ")


# ---------- Affichage et étape 1 ----------

def test_S04_la_page_affiche_l_etape_1_avec_la_progression_et_le_champ_piege(client, api):
    rep = client.get("/adhesion/")
    page = html(rep)
    assert rep.status_code == 200 and "no-store" in rep["Cache-Control"]
    assert "Étape 1 sur 3" in page and 'aria-current="step"' in page
    for nom in ("nom", "sigle", "num_acte", "type_acte", "ville_siege", "adresse_siege", "coordination", "nom_responsable", "telephone", "mail", "ouverture", "csrfmiddlewaretoken"):
        assert f'name="{nom}"' in page
    assert "Kinshasa (KIN)" in page and "Kongo Central (KC)" in page
    assert not posts(api)


def test_S04_la_liste_des_antennes_suit_la_coordination(client, api):
    rep = client.get("/adhesion/antennes/?coordination=KC")
    assert "Kasangulu" in html(rep) and "Gombe" not in html(rep)
    assert "Choisissez d'abord la coordination" in html(client.get("/adhesion/antennes/"))


def test_S04_etape_1_invalide_erreurs_a_cote_des_champs_et_saisie_conservee(client, api):
    rep = etape1(client, nom="", mail="pas-un-mail", telephone="123", antenne="KC-KAS")
    page = html(rep)
    assert rep.status_code == 400
    assert 'id="d-nom-err"' in page and 'id="d-mail-err"' in page and 'id="d-telephone-err"' in page and 'id="d-antenne-err"' in page
    assert 'value="Association Test"' not in page and 'value="AT"' in page and 'value="F92/TEST/001"' in page  # saisie gardée
    assert "Étape 1 sur 3" in page
    assert not posts(api)


def test_S04_fragment_htmx_toujours_en_200_sans_page_complete(client, api):
    rep = client.post("/adhesion/", {**ETAPE1, "etape": "1", "action": "suivant", "mail": ""}, HTTP_HX_REQUEST="true")
    page = html(rep)
    assert rep.status_code == 200 and "<html" not in page and 'id="d-mail-err"' in page
    assert "HX-Request" in rep["Vary"]


def test_S04_etape_1_valide_passe_a_l_etape_2_et_la_saisie_survit_au_retour(client, api):
    rep = etape1(client)
    assert "Étape 2 sur 3" in html(rep) and "Statuts notariés" in html(rep)
    retour = client.post("/adhesion/", {"etape": "2", "action": "retour"})
    page = html(retour)
    assert "Étape 1 sur 3" in page and 'value="Association Test"' in page and 'value="812 345 678"' in page
    assert "KIN-GOM" in page and "selected" in page
    # la page rechargée garde aussi l'étape (session)
    assert 'value="Association Test"' in html(client.get("/adhesion/"))


def test_S04_telephone_normalise_en_9_chiffres(client, api):
    refuse = etape1(client, telephone="+243 (0)812-345-678")  # 10 chiffres après l'indicatif : refusé
    assert refuse.status_code == 400 and 'id="d-telephone-err"' in html(refuse)
    rep = etape1(client, telephone="+243 812 345 678")
    assert "Étape 2 sur 3" in html(rep)
    assert client.session["adhesion"]["valeurs"]["telephone"] == "812345678"


# ---------- Pièces ----------

def test_S04_piece_acceptee_selon_son_type_reel_et_jamais_selon_son_nom(client, api, settings):
    etape1(client)
    faux = client.post("/adhesion/", {"etape": "2", "action": "suivant", "piece_statuts": fichier("statuts.pdf", b"ceci est du texte, pas un PDF", "application/pdf")})
    assert faux.status_code == 400 and "ni un PDF, ni un JPG, ni un PNG" in html(faux)
    assert depots(settings) == []
    vrai = client.post("/adhesion/", {"etape": "2", "action": "retour", "piece_statuts": fichier("renomme.txt", PDF, "text/plain")})
    assert len(depots(settings)) == 1  # le PDF renommé est reconnu à son contenu
    assert client.session["adhesion"]["pieces"]["statuts"]["type"] == "pdf"


@pytest.mark.parametrize("contenu,type_", [(PDF, "pdf"), (JPG, "jpg"), (PNG, "png")])
def test_S04_pdf_jpg_png_acceptes(client, settings, contenu, type_):
    etape1(client)
    rep = client.post("/adhesion/", {"etape": "2", "action": "retour", "piece_agrement": fichier("a.bin", contenu, "application/octet-stream")})
    assert rep.status_code == 200
    assert client.session["adhesion"]["pieces"]["agrement"]["type"] == type_


def test_S04_piece_trop_lourde_refusee_5_mo(client, api, settings):
    settings.PIECES_TAILLE_MAX = 1000
    etape1(client)
    rep = client.post("/adhesion/", {"etape": "2", "action": "suivant", "piece_statuts": fichier("gros.pdf", PDF + b"0" * 2000)})
    assert rep.status_code == 400 and "trop lourd (5 Mo au plus)" in html(rep)
    assert depots(settings) == []


def test_S04_total_des_pieces_limite_a_12_mo(client, api, settings):
    settings.PIECES_TOTAL_MAX = 500
    etape1(client)
    client.post("/adhesion/", {"etape": "2", "action": "retour", "piece_statuts": fichier("a.pdf", PDF)})
    rep = client.post("/adhesion/", {"etape": "2", "action": "suivant", "piece_agrement": fichier("b.pdf", PDF + b"1" * 100)})
    assert "Le total des pièces dépasse 12 Mo" in html(rep)
    assert len(depots(settings)) == 1


def test_S04_fichier_vide_refuse(client, api):
    etape1(client)
    rep = client.post("/adhesion/", {"etape": "2", "action": "suivant", "piece_statuts": fichier("vide.pdf", b"")})
    assert "Ce fichier est vide" in html(rep) or "Cette pièce est obligatoire" in html(rep)


def test_S04_continuer_sans_les_pieces_obligatoires_est_refuse(client, api):
    etape1(client)
    rep = etape2(client, agrement=False)
    page = html(rep)
    assert rep.status_code == 400 and "Étape 2 sur 3" in page and "Cette pièce est obligatoire." in page


def test_S04_piece_deposee_dans_le_dossier_temporaire_sous_un_nom_aleatoire(client, api, settings):
    etape1(client)
    etape2(client, paiement=True)
    noms = depots(settings)
    assert len(noms) == 3 and all(re.fullmatch(r"[0-9a-f]{32}\.piece", n) for n in noms)  # jamais le nom d'origine


def test_S04_depot_d_une_piece_par_htmx_rend_la_piece_et_le_total(client, api, settings):
    etape1(client)
    rep = client.post("/adhesion/piece/statuts/", {"piece_statuts": fichier("statuts.pdf", PDF)}, HTTP_HX_REQUEST="true")
    page = html(rep)
    assert rep.status_code == 200 and 'id="piece-statuts"' in page and "Envoyé" in page and 'hx-swap-oob="true"' in page
    assert "<html" not in page and len(depots(settings)) == 1
    refus = client.post("/adhesion/piece/agrement/", {"piece_agrement": fichier("x.pdf", b"texte")}, HTTP_HX_REQUEST="true")
    assert "ni un PDF, ni un JPG, ni un PNG" in html(refus) and len(depots(settings)) == 1
    assert client.post("/adhesion/piece/inconnue/", {}).status_code == 404
    assert client.get("/adhesion/piece/statuts/").status_code == 405


def test_S04_retirer_une_piece_l_efface(client, api, settings):
    etape1(client)
    etape2(client, paiement=True, action="retour")
    assert len(depots(settings)) == 3
    rep = client.post("/adhesion/", {"etape": "2", "action": "suivant", "retirer": "paiement"})
    assert len(depots(settings)) == 2 and "paiement" not in client.session["adhesion"]["pieces"]


def test_S04_remplacer_une_piece_efface_l_ancienne(client, api, settings):
    etape1(client)
    client.post("/adhesion/piece/statuts/", {"piece_statuts": fichier("a.pdf", PDF)})
    client.post("/adhesion/piece/statuts/", {"piece_statuts": fichier("b.pdf", PDF + b"2")})
    assert len(depots(settings)) == 1


def test_S04_purge_des_depots_abandonnes(client, api, settings):
    import os

    etape1(client)
    etape2(client, paiement=True, action="retour")
    anciens = list(settings.DEPOTS_DIR.glob("*.piece"))
    vieux = time.time() - settings.DEPOTS_DUREE_MAX - 60
    os.utime(anciens[0], (vieux, vieux))
    assert service.purger_depots() == 1
    assert len(depots(settings)) == 2
    assert service.purger_depots(age_max=-1) == 2  # tout effacer
    assert depots(settings) == []


def test_S04_piece_purgee_renvoie_a_l_etape_des_pieces(client, api, settings):
    jusqu_a_l_etape3(client)
    for chemin in settings.DEPOTS_DIR.glob("*.piece"):
        chemin.unlink()
    page = html(client.get("/adhesion/"))
    assert "Étape 2 sur 3" in page and "effacées du serveur" in page


# ---------- Étape 3 et envoi ----------

def test_S04_recapitulatif_avant_l_envoi(client, api):
    rep = jusqu_a_l_etape3(client)
    page = html(rep)
    assert "Étape 3 sur 3" in page and "Association Test (AT)" in page and "F92/TEST/001" in page
    assert "Coordination Kinshasa, antenne Gombe" in page and "statuts.pdf" in page
    assert 'name="charte_acceptee"' in page and 'name="site_web"' in page


def test_S04_sans_la_charte_la_demande_ne_part_pas(client, api, settings):
    jusqu_a_l_etape3(client)
    rep = client.post("/adhesion/", {"etape": "3", "action": "envoyer"})
    assert rep.status_code == 400 and "la demande ne part pas sans l'accord de la charte" in html(rep)
    assert not posts(api)
    assert len(depots(settings)) == 2  # rien n'est parti : les pièces attendent toujours


def test_S04_envoi_nominal_champs_pieces_cle_et_reference(client, api, settings):
    settings.SITE_API_KEY = "fsk_abcd1234_secret"
    avant = int(time.time())
    rep = parcours_complet(client)
    page = html(rep)
    assert rep.status_code == 200
    assert "Demande envoyée" in page and "ADH-7K2M9PQ4XR" in page and "test@exemple.invalid" in page
    assert 'id="adhesion-formulaire"' not in page  # le formulaire disparaît après l'envoi
    assert len(api.envois) == 1
    envoi = api.envois[0]
    assert envoi["headers"]["X-Site-Key"] == "fsk_abcd1234_secret"
    d = envoi["data"]
    assert d["nom"] == "Association Test" and d["sigle"] == "AT" and d["type_acte"] == "f92" and d["num_acte"] == "F92/TEST/001"
    assert d["ville_siege"] == "Kinshasa" and d["adresse_siege"] == "1, avenue Test" and d["coordination"] == "KIN" and d["antenne"] == "KIN-GOM"
    assert d["nom_responsable"] == "Responsable Test" and d["mail"] == "test@exemple.invalid"
    assert d["telephone"] == "+243812345678" and d["charte_acceptee"] == "true" and d["site_web"] == ""
    assert avant - 2 <= d["ouvert_le"] <= int(time.time())
    assert set(envoi["files"]) == {"piece_statuts", "piece_agrement"}
    assert envoi["files"]["piece_statuts"]["octets"] == PDF and envoi["files"]["piece_statuts"]["type"] == "application/pdf"
    assert envoi["files"]["piece_agrement"]["octets"] == JPG and envoi["files"]["piece_agrement"]["type"] == "image/jpeg"
    assert envoi["timeout"] == settings.API_TIMEOUT_ADHESION


def test_S04_apres_l_envoi_aucun_fichier_ne_subsiste_et_la_session_est_vide(client, api, settings):
    parcours_complet(client)
    assert depots(settings) == []
    assert "adhesion" not in client.session
    # rien ne ressort en rechargeant la page
    assert "Association Test" not in html(client.get("/adhesion/"))


def test_S04_la_reference_n_est_pas_dans_une_adresse(client, api):
    rep = parcours_complet(client)
    assert "ADH-7K2M9PQ4XR" in html(rep) and rep.get("Location") is None


def test_S04_adresse_de_paiement_proposee_seulement_si_le_paiement_est_actif(client, api):
    api.config(paiement_en_ligne=False)
    assert 'action="/adhesion/paiement/"' not in html(parcours_complet(client))
    cache_clear()
    api.config(paiement_en_ligne=True)
    page = html(parcours_complet(client))
    assert 'action="/adhesion/paiement/"' in page and "Payer les frais : 50 000 FC" in page and 'name="reference" value="ADH-7K2M9PQ4XR"' in page


def cache_clear():
    from django.core.cache import cache

    cache.clear()


# ---------- Erreurs de l'API : affichées à côté des champs, pièces effacées dans tous les cas ----------

def refus(api, fixture):
    api.repondre_fixture("adhesion/", fixture)


def test_S04_409_numero_d_acte_deja_enregistre_a_cote_du_champ(client, api, settings):
    refus(api, "api_site_adhesion_doublon.json")
    rep = parcours_complet(client)
    page = html(rep)
    assert rep.status_code == 409
    assert "Étape 1 sur 3" in page and 'id="d-num_acte-err"' in page and "Ce numéro est déjà enregistré par une association membre" in page
    assert 'value="F92/TEST/001"' in page  # saisie conservée
    assert depots(settings) == []


def test_S04_400_une_erreur_par_champ_a_cote_des_champs(client, api, settings):
    refus(api, "api_site_adhesion_invalide.json")
    rep = parcours_complet(client)
    page = html(rep)
    assert rep.status_code == 400 and "Étape 1 sur 3" in page
    assert "Adresse e-mail invalide." in page and 'id="d-mail-err"' in page and "Format attendu : +243 suivi de 9 chiffres." in page
    assert "L&#x27;acceptation de la charte est obligatoire." in page or "acceptation de la charte est obligatoire" in page
    assert "effacées du serveur" in page and depots(settings) == []


def test_S04_413_corps_trop_gros_renvoye_a_l_etape_des_pieces(client, api, settings):
    refus(api, "api_site_adhesion_trop_gros.json")
    rep = parcours_complet(client)
    page = html(rep)
    assert rep.status_code == 413 and "Étape 2 sur 3" in page and "Pièces trop volumineuses" in page
    assert depots(settings) == []


def test_S04_429_limite_de_l_api_avec_retry_after(client, api, settings):
    refus(api, "api_site_adhesion_limite.json")
    rep = parcours_complet(client)
    assert rep.status_code == 429 and rep.headers.get("Retry-After") == "1800"
    assert "30 minutes" in html(rep) and "Votre saisie est conservée" in html(rep)
    assert depots(settings) == []


def test_S04_api_coupee_service_indisponible_saisie_gardee(client, api, settings):
    jusqu_a_l_etape3(client)
    api.coupee()
    rep = envoyer(client)
    page = html(rep)
    assert rep.status_code == 503 and "momentanément indisponible" in page and "Étape 2 sur 3" in page
    assert "effacées du serveur" in page
    assert depots(settings) == []
    assert client.session["adhesion"]["valeurs"]["nom"] == "Association Test"


def test_S04_verrou_f07_page_sans_formulaire_pieces_effacees(client, api, settings):
    jusqu_a_l_etape3(client)
    api.verrouillee("Retour demain <b>14 h</b>")
    rep = envoyer(client)
    page = brut(rep)
    assert rep.status_code == 503 and "Retour demain &lt;b&gt;14 h&lt;/b&gt;" in page and "<form class=\"formulaire\" id=\"adhesion-formulaire\"" not in page
    assert depots(settings) == []


def test_S04_403_inactif_bascule_en_mode_exemple_pieces_effacees(client, api, settings):
    jusqu_a_l_etape3(client)
    api.repondre("adhesion/", 403, {"statut": "inactif", "detail": "Données réelles désactivées."})
    rep = envoyer(client)
    page = html(rep)
    assert "Formulaire indisponible" in page and "Données d'exemple" not in page
    assert depots(settings) == []


def test_S04_erreur_imprevue_pendant_l_envoi_efface_quand_meme_les_pieces(client, api, settings, monkeypatch):
    from services import api_client

    jusqu_a_l_etape3(client)
    assert len(depots(settings)) == 2

    def explose(*args, **kwargs):
        raise RuntimeError("panne imprévue")

    monkeypatch.setattr(api_client, "post", explose)
    client.raise_request_exception = False
    rep = envoyer(client)
    assert rep.status_code == 500
    assert depots(settings) == []  # bloc finally


def test_S04_reponse_de_l_api_hors_contrat_traitee_comme_indisponible(client, api, settings):
    api.repondre("adhesion/", 201, {"statut": "recue", "reference": "pas une reference"})
    rep = parcours_complet(client)
    assert rep.status_code == 503 and depots(settings) == []


@pytest.mark.parametrize("fixture", [
    "api_site_adhesion_doublon.json", "api_site_adhesion_invalide.json", "api_site_adhesion_trop_gros.json", "api_site_adhesion_limite.json",
])
def test_S04_aucun_fichier_ne_subsiste_apres_une_erreur_de_l_api(client, api, settings, fixture):
    refus(api, fixture)
    parcours_complet(client)
    assert depots(settings) == []


# ---------- Protections ----------

def test_S04_champ_piege_rempli_faux_succes_sans_appel_et_sans_fichier(client, api, settings):
    jusqu_a_l_etape3(client)
    rep = envoyer(client, site_web="http://spam.example")
    page = html(rep)
    assert "Demande envoyée" in page and re.search(r"ADH-[A-Z0-9]{10}", page)
    assert "ADH-7K2M9PQ4XR" not in page
    assert not posts(api, "adhesion/")
    assert depots(settings) == []


def test_S04_ouvert_le_est_signe_une_valeur_falsifiee_est_ignoree(client, api):
    jusqu_a_l_etape3(client)
    rep = envoyer(client, ouverture="1:1xxxxx:fausse-signature")
    assert "Demande envoyée" in html(rep)
    ouvert_le = api.envois[0]["data"]["ouvert_le"]
    assert abs(ouvert_le - time.time()) < 60  # celui de la session, pas la valeur falsifiée
    assert service.lire_jeton("1:1xxxxx:fausse-signature") is None
    assert service.lire_jeton(service.jeton_ouverture()) is not None


def test_S04_formulaire_trop_ancien_demande_de_renvoyer(client, api, monkeypatch):
    jusqu_a_l_etape3(client)
    monkeypatch.setattr(service, "lire_jeton", lambda jeton: None)
    rep = envoyer(client)
    assert rep.status_code == 400 and "resté ouvert trop longtemps" in html(rep)
    assert not posts(api, "adhesion/")


def test_S04_limite_par_adresse_ip_sur_l_envoi(client, api, settings):
    settings.ADHESION_LIMITE_IP = 1
    parcours_complet(client)
    rep = parcours_complet(client)
    assert rep.status_code == 429 and "Retry-After" in rep and len(posts(api, "adhesion/")) == 1


def test_S04_limite_par_adresse_ip_sur_le_depot_des_pieces(client, api, settings):
    settings.ADHESION_LIMITE_DEPOTS_IP = 1
    etape1(client)
    client.post("/adhesion/piece/statuts/", {"piece_statuts": fichier()})
    rep = client.post("/adhesion/piece/agrement/", {"piece_agrement": fichier("b.pdf")})
    assert "Trop de fichiers" in html(rep) and len(depots(settings)) == 1


def test_S04_l_adresse_ip_vient_du_reglage_existant_et_la_limite_est_par_adresse(client, api, settings):
    settings.CONTACT_IP_HEADER = "HTTP_X_FORWARDED_FOR"
    settings.CONTACT_PROXY_COUNT = 1
    settings.ADHESION_LIMITE_IP = 1
    premier = Client(HTTP_X_FORWARDED_FOR="10.0.0.1")
    assert "Demande envoyée" in html(parcours_complet(premier))
    assert parcours_complet(premier).status_code == 429  # même adresse : limitée
    autre = Client(HTTP_X_FORWARDED_FOR="10.0.0.2")
    assert "Demande envoyée" in html(parcours_complet(autre))  # une autre adresse n'est pas limitée


def test_S04_csrf_exige_sur_les_envois(api):
    strict = Client(enforce_csrf_checks=True)
    assert strict.post("/adhesion/", {**ETAPE1, "etape": "1"}).status_code == 403
    assert strict.post("/adhesion/piece/statuts/", {}).status_code == 403


def test_S04_pas_de_modification_en_get(client, api, settings):
    rep = client.get("/adhesion/?etape=3&action=envoyer&charte_acceptee=oui")
    assert rep.status_code == 200 and not posts(api)


def test_S04_la_saisie_n_est_jamais_journalisee(client, api, caplog):
    caplog.set_level("DEBUG")
    refus(api, "api_site_adhesion_doublon.json")
    parcours_complet(client)
    journal = caplog.text
    for secret in ("Association Test", "F92/TEST/001", "test@exemple.invalid", "812345678", "Responsable Test"):
        assert secret not in journal


# ---------- Modes exemple, verrou et panne ----------

def test_S04_mode_exemple_formulaire_indisponible_avec_contacts_sans_appel(client, api):
    api.inactive()
    rep = client.get("/adhesion/")
    page = html(rep)
    assert rep.status_code == 200 and "Formulaire indisponible" in page and "Données d'exemple" not in page
    assert 'id="adhesion-formulaire"' not in page
    assert 'href="mailto:exemple@exemple.invalid"' in page
    assert [a for a in api.appels_donnees() if a[1] != "config/"] == []
    rep = client.post("/adhesion/", {**ETAPE1, "etape": "1"})
    assert "Formulaire indisponible" in html(rep) and not posts(api)


def test_S04_mode_exemple_les_coordonnees_viennent_de_la_config(client, api):
    api.inactive()
    page = html(client.get("/adhesion/"))
    assert "Écrire par e-mail" in page


def test_S04_api_coupee_sans_copie_etat_indisponible_sans_formulaire(client, api):
    api.coupee()
    rep = client.get("/adhesion/")
    page = html(rep)
    assert rep.status_code == 200 and "momentanément indisponible" in page and 'id="adhesion-formulaire"' not in page
    assert "Conditions d" in page or "conditions d" in page  # la page d'information reste affichée


def test_S04_coordinations_en_copie_permettent_d_afficher_le_formulaire_api_coupee(client, api):
    client.get("/adhesion/")  # copie de secours des coordinations
    api.coupee()
    from services import api_client

    api_client.purger_cache()
    from django.core.cache import cache

    cache.delete("api:panne")
    page = html(client.get("/adhesion/"))
    assert 'id="adhesion-formulaire"' in page and aucun_message_degrade(page)


def test_S04_verrou_f07_get_sans_formulaire_et_message_echappe(client, api):
    api.verrouillee("<i>Maintenance</i>")
    page = brut(client.get("/adhesion/"))
    assert "&lt;i&gt;Maintenance&lt;/i&gt;" in page and 'id="adhesion-formulaire"' not in page


def test_S04_frais_affiches_seulement_s_ils_viennent_de_l_api(client, api):
    page = html(client.get("/adhesion/"))
    assert "20 000 FC" in page and "30 000 FC" in page and "50 000 FC" in page
    api.config(frais=None)
    cache_clear()
    page = html(client.get("/adhesion/"))
    assert " FC" not in page and "règlement administratif" in page


def test_S04_commande_purger_depots_efface_les_dossiers_abandonnes(client, api, settings):
    import os

    from django.core.management import call_command

    etape1(client)
    etape2(client, action="retour")
    vieux = time.time() - settings.DEPOTS_DUREE_MAX - 5
    for chemin in settings.DEPOTS_DIR.glob("*.piece"):
        os.utime(chemin, (vieux, vieux))
    etape2(client, paiement=True, action="retour")  # un dépôt récent arrive : la purge au passage a déjà effacé les vieux
    call_command("purger_depots", "--age-max=0")
    assert depots(settings) == []


def test_S04_page_get_toujours_200_meme_formulaire_indisponible(client, api):
    api.coupee()
    assert client.get("/adhesion/").status_code == 200 and client.get("/adhesion/suivi/").status_code == 200 and client.get("/adhesion/paiement/").status_code == 200


def test_S04_chaque_piece_a_un_nom_accessible(client, api):
    etape1(client)
    page = html(client.get("/adhesion/?etape=2"))
    for cle in ("statuts", "agrement", "paiement"):
        assert f'id="pt-{cle}"' in page and f'aria-labelledby="pt-{cle}"' in page


def test_S04_un_simple_visiteur_n_ouvre_pas_de_session(client, api):
    client.get("/adhesion/")
    assert "sessionid" not in client.cookies
    etape1(client)
    assert "sessionid" in client.cookies


def test_S04_corps_de_plus_de_13_mo_refuse_sans_etre_lu(client, api, settings):
    etape1(client)
    rep = client.post("/adhesion/", {"etape": "2", "action": "suivant"}, CONTENT_LENGTH=str(settings.PIECES_TOTAL_MAX + 2 * 1024 * 1024))
    assert rep.status_code == 413 and "Pièces trop volumineuses" in html(rep) and not posts(api)
    assert client.post("/adhesion/", {"etape": "2"}, CONTENT_LENGTH="pas-un-nombre").status_code in (200, 400)
