"""S-06 : paiement des frais d'adhésion (/adhesion/paiement/). API simulée avec les fixtures `api_site_paiement_*.json`.

Le paiement n'est proposé que si la configuration de l'API l'active ; le montant vient de config/frais ; la confirmation vient
de l'API (jamais du navigateur) ; le sondage de 10 s revient sur le site.
"""
import re
from html import unescape

import pytest
from django.core.cache import cache
from django.test import Client

from services import api_client
from tests.aide_adhesion import posts
from tests.conftest import charger
from tests.aide_degrade import aucun_message_degrade

URL = "/adhesion/paiement/"
REF = "PAY-7K2M9PQ4XRTN3HWE"
DONNEES = {"reference": "ADH-7K2M9PQ4XR", "mail": "test@exemple.invalid", "telephone": "812 345 678"}


def page(rep):
    return unescape(rep.content.decode()).replace(" ", " ").replace(" ", " ")


@pytest.fixture
def actif(api):
    api.config(paiement_en_ligne=True)
    return api


def statut(api, valeur, **plus):
    corps = charger("api_site_paiement_statut.json")["body"]
    corps.update({"statut": valeur, **plus})
    api.repondre(f"paiement/{REF}/", 200, corps)


# ---------- Visibilité ----------

def test_S06_page_fermee_si_la_config_n_active_pas_le_paiement(client, api):
    assert api.config_corps["paiement_en_ligne"] is False
    rep = client.get(URL)
    html = page(rep)
    assert rep.status_code == 200 and "Paiement en ligne fermé" in html and "Trouver ma coordination" in html
    assert 'name="telephone"' not in html and "noindex" in html and "no-store" in rep["Cache-Control"]


def test_S06_aucun_appel_de_paiement_quand_le_paiement_est_ferme(client, api):
    rep = client.post(URL, DONNEES)
    assert "Paiement en ligne fermé" in page(rep) and not posts(api)


def test_S06_formulaire_visible_quand_la_config_l_active_avec_le_montant_de_la_config(client, actif):
    html = page(client.get(URL))
    assert 'name="telephone"' in html and 'name="reference"' in html and 'name="mail"' in html
    assert "Payer 50 000 FC" in html  # 20 000 + 30 000 : frais de config/
    assert "20 000 FC" in html and "30 000 FC" in html and "Frais d'enregistrement" in html and "en vigueur depuis le 01/09/2026" in html
    assert "mobile money" in html.lower() and "ne vous demande jamais ce code" in html


def test_S06_le_montant_suit_la_config(client, actif):
    actif.config(frais={"enregistrement": 10000, "adhesion": 5000, "devise": "CDF", "date_effet": "2026-09-01"})
    assert "Payer 15 000 FC" in page(client.get(URL))


def test_S06_sans_tarif_dans_la_config_le_paiement_n_est_pas_propose(client, actif):
    actif.config(frais=None)
    html = page(client.get(URL))
    assert "Paiement en ligne fermé" in html and "frais ne sont pas encore fixés" in html and 'name="telephone"' not in html


def test_S06_aucun_montant_n_est_envoye_a_l_api(client, actif):
    client.post(URL, DONNEES)
    envoi = actif.envois[0]["data"]
    assert set(envoi) == {"reference_adhesion", "mail", "telephone"}
    assert envoi == {"reference_adhesion": "ADH-7K2M9PQ4XR", "mail": "test@exemple.invalid", "telephone": "+243812345678"}


def test_S06_formulaire_prerempli_depuis_la_demande_sans_rien_envoyer(client, actif):
    html = page(client.post(URL, {"action": "preremplir", "reference": "ADH-7K2M9PQ4XR", "mail": "test@exemple.invalid"}))
    assert 'value="ADH-7K2M9PQ4XR"' in html and 'value="test@exemple.invalid"' in html and not posts(actif)


# ---------- Lancer un paiement et attendre ----------

def test_S06_lancer_le_paiement_redirige_vers_la_page_d_attente(client, actif):
    rep = client.post(URL, DONNEES)
    assert rep.status_code == 302 and rep["Location"] == f"/adhesion/paiement/{REF}/"
    assert "no-store" in rep["Cache-Control"]


def test_S06_la_page_d_attente_interroge_l_api_et_sonde_toutes_les_10_secondes(client, actif):
    statut(actif, "en_attente")
    rep = client.get(f"{URL}{REF}/")
    html = page(rep)
    assert rep.status_code == 200 and "Confirmez sur votre téléphone" in html and 'aria-live="polite"' in html
    assert f'hx-get="/adhesion/paiement/{REF}/"' in html and 'hx-trigger="every 10s"' in html and 'hx-swap="outerHTML"' in html
    assert "Actualiser" in html and f'href="/adhesion/paiement/{REF}/"' in html  # marche aussi sans JavaScript
    assert "noindex" in html and "no-store" in rep["Cache-Control"]
    assert ("GET", f"paiement/{REF}/", {}) in actif.appels


def test_S06_le_sondage_rend_un_fragment_sans_page(client, actif):
    statut(actif, "en_attente")
    rep = client.get(f"{URL}{REF}/", HTTP_HX_REQUEST="true")
    html = page(rep)
    assert "<html" not in html and 'id="paiement-etat"' in html and 'hx-trigger="every 10s"' in html and "HX-Request" in rep["Vary"]


def test_S06_le_navigateur_ne_parle_jamais_au_fournisseur(client, actif):
    statut(actif, "en_attente")
    html = client.get(f"{URL}{REF}/").content.decode().lower()
    assert "flexpaie" not in html and not re.search(r"""(hx-get|hx-post|action|src)=["']https?://""", html)
    html = client.get(URL).content.decode().lower()
    assert "flexpaie" not in html


@pytest.mark.parametrize("valeur", ["initie", "en_attente"])
def test_S06_statuts_en_attente(client, actif, valeur):
    statut(actif, valeur)
    assert "Confirmez sur votre téléphone" in page(client.get(f"{URL}{REF}/"))


def test_S06_paiement_reussi_arrete_le_sondage(client, actif):
    statut(actif, "reussi", confirme_le="2026-10-16T15:42:00+01:00")
    html = page(client.get(f"{URL}{REF}/", HTTP_HX_REQUEST="true"))
    assert "Paiement reçu" in html and REF in html and "50 000 FC payés le 16/10/2026 à 15 h 42" in html
    assert "hx-trigger" not in html and "Copier la référence" in html and "Suivre ma demande" in html


@pytest.mark.parametrize("valeur", ["echoue", "expire"])
def test_S06_paiement_echoue_ou_expire(client, actif, valeur):
    statut(actif, valeur)
    html = page(client.get(f"{URL}{REF}/", HTTP_HX_REQUEST="true"))
    assert "Paiement non abouti" in html and "Aucun montant n'a été débité" in html and "Réessayer le paiement" in html
    assert "hx-trigger" not in html


def test_S06_la_confirmation_ne_vient_jamais_du_navigateur(client, actif):
    statut(actif, "en_attente")
    html = page(client.get(f"{URL}{REF}/?statut=reussi&etat=reussi", HTTP_HX_REQUEST="true"))
    assert "Paiement reçu" not in html and "Confirmez sur votre téléphone" in html


def test_S06_paiement_introuvable(client, actif):
    actif.repondre(f"paiement/{REF}/", 404, {"detail": "Introuvable."})
    rep = client.get(f"{URL}{REF}/")
    assert rep.status_code == 404 and "Paiement introuvable" in page(rep)
    assert client.get(f"{URL}pas-une-reference/").status_code == 404


def test_S06_api_coupee_pendant_l_attente_le_sondage_continue(client, actif):
    statut(actif, "en_attente")
    client.get(f"{URL}{REF}/")
    actif.coupee()
    html = page(client.get(f"{URL}{REF}/", HTTP_HX_REQUEST="true"))
    assert "Confirmez sur votre téléphone" in html and "retentée automatiquement" in html and 'hx-trigger="every 10s"' in html


def test_S06_la_page_d_attente_reste_disponible_si_le_paiement_est_eteint_apres_coup(client, api):
    api.config(paiement_en_ligne=False)
    statut(api, "reussi")
    assert "Paiement reçu" in page(client.get(f"{URL}{REF}/"))


# ---------- Refus de l'API ----------

def test_S06_403_paiement_inactif_page_fermee_et_config_relue(client, actif):
    assert 'name="telephone"' in page(client.get(URL))  # configuration « actif » en cache
    actif.config(paiement_en_ligne=False)  # le super-utilisateur éteint F-65 : le site ne le sait pas encore
    actif.repondre_fixture("paiement/", "api_site_paiement_inactif.json")
    html = page(client.post(URL, DONNEES))
    assert "Paiement en ligne fermé" in html
    assert 'name="telephone"' not in page(client.get(URL))  # la purge a fait relire la configuration


def test_S06_409_en_cours(client, actif):
    actif.repondre_fixture("paiement/", "api_site_paiement_conflit.json")
    rep = client.post(URL, DONNEES)
    html = page(rep)
    assert rep.status_code == 409 and "Un paiement est déjà en cours" in html and 'name="telephone"' in html


def test_S06_409_deja_paye(client, actif):
    actif.repondre("paiement/", 409, {"statut": "deja_paye", "detail": "Frais déjà payés."})
    html = page(client.post(URL, DONNEES))
    assert "Frais déjà payés" in html and "Suivez votre demande" in html


def test_S06_422_telephone_refuse_a_cote_du_champ(client, actif):
    actif.repondre_fixture("paiement/", "api_site_paiement_telephone.json")
    rep = client.post(URL, DONNEES)
    html = page(rep)
    assert rep.status_code == 400 and 'id="p-tel-err"' in html and "Numéro de téléphone invalide" in html
    assert 'value="812 345 678"' in html  # saisie conservée


def test_S06_400_erreurs_par_champ(client, actif):
    actif.repondre("paiement/", 400, {"reference_adhesion": ["Cette référence n'est pas valide."], "mail": ["Adresse e-mail invalide."]})
    html = page(client.post(URL, DONNEES))
    assert 'id="p-ref-err"' in html and "Cette référence n'est pas valide." in html and 'id="p-mail-err"' in html


def test_S06_404_reference_ou_email_inconnus(client, actif):
    actif.repondre("paiement/", 404, {"detail": "Introuvable."})
    html = page(client.post(URL, DONNEES))
    assert "Aucune demande ne correspond" in html and "déposées sur ce site" in html


def test_S06_429_avec_retry_after(client, actif):
    actif.repondre_fixture("paiement/", "api_site_paiement_limite.json")
    rep = client.post(URL, DONNEES)
    assert rep.status_code == 429 and rep.headers.get("Retry-After") == "1800" and "30 minutes" in page(rep)


def test_S06_502_fournisseur_indisponible_sans_mode_degrade(client, actif):
    actif.repondre_fixture("paiement/", "api_site_paiement_fournisseur.json")
    rep = client.post(URL, DONNEES)
    html = page(rep)
    assert rep.status_code == 503 and "L'opérateur de paiement ne répond pas" in html and "Aucun montant n'a été débité" in html
    assert 'value="812 345 678"' in html
    assert cache.get("api:panne") is None  # le fournisseur n'est pas une panne de l'API
    assert aucun_message_degrade(page(client.get("/")))


def test_S06_503_indisponible_tarif_non_fixe(client, actif):
    actif.repondre("paiement/", 503, {"statut": "indisponible", "detail": "Aucun tarif en vigueur."})
    html = page(client.post(URL, DONNEES))
    assert "frais ne sont pas encore fixés" in html and cache.get("api:panne") is None


def test_S06_5xx_sans_statut_est_une_panne(client, actif):
    actif.repondre("paiement/", 500, {"detail": "boom"})
    rep = client.post(URL, DONNEES)
    assert rep.status_code == 503 and "momentanément indisponible" in page(rep)


def test_S06_api_coupee_service_indisponible_saisie_gardee(client, actif):
    client.get(URL)
    actif.coupee()
    rep = client.post(URL, DONNEES)
    assert rep.status_code == 503 and "momentanément indisponible" in page(rep) and 'value="812 345 678"' in page(rep)


def test_S06_reponse_hors_contrat_service_indisponible(client, actif):
    actif.repondre("paiement/", 202, {"statut": "en_attente", "reference": "pas une reference"})
    assert client.post(URL, DONNEES).status_code == 503


def test_S06_verrou_f07_page_suspendue(client, actif):
    client.get(URL)
    actif.verrouillee("Retour <b>demain</b>")
    rep = client.post(URL, DONNEES)
    brut = rep.content.decode()
    assert rep.status_code == 503 and "&lt;b&gt;demain&lt;/b&gt;" in brut and 'name="telephone"' not in brut


def test_S06_mode_exemple_formulaire_indisponible_sans_appel(client, api):
    api.inactive()
    for rep in (client.get(URL), client.post(URL, DONNEES), client.get(f"{URL}{REF}/")):
        html = page(rep)
        assert rep.status_code == 200 and "Formulaire indisponible" in html and "Données d'exemple" not in html
    assert [a for a in api.appels_donnees() if a[1] != "config/"] == []


# ---------- Contrôles du site ----------

def test_S06_champs_invalides_n_appellent_pas_l_api(client, actif):
    rep = client.post(URL, {"reference": "x", "mail": "x", "telephone": "123"})
    html = page(rep)
    assert rep.status_code == 400 and 'id="p-ref-err"' in html and 'id="p-mail-err"' in html and 'id="p-tel-err"' in html
    assert not posts(actif)


@pytest.mark.parametrize("saisi", ["812345678", "+243 812 345 678", "0812 345 678", "812-345-678"])
def test_S06_formats_de_telephone_acceptes(client, actif, saisi):
    client.post(URL, {**DONNEES, "telephone": saisi})
    assert actif.envois[0]["data"]["telephone"] == "+243812345678"


def test_S06_limite_par_adresse_ip(client, actif, settings):
    settings.PAIEMENT_LIMITE_IP = 1
    assert client.post(URL, DONNEES).status_code == 302
    rep = client.post(URL, DONNEES)
    assert rep.status_code == 429 and len(posts(actif, "paiement/")) == 1


def test_S06_csrf_exige(actif):
    assert Client(enforce_csrf_checks=True).post(URL, DONNEES).status_code == 403


def test_S06_pas_de_modification_en_get(client, actif):
    client.get(URL + "?reference=ADH-7K2M9PQ4XR&mail=a@b.cd&telephone=812345678")
    assert not posts(actif)


def test_S06_verrou_pendant_l_attente_pas_d_appel_apres_le_premier(client, actif):
    statut(actif, "en_attente")
    client.get(f"{URL}{REF}/")  # le site apprend le verrou à ce premier appel
    actif.verrouillee()
    client.get(f"{URL}{REF}/", HTTP_HX_REQUEST="true")
    avant = len([a for a in actif.appels_donnees() if a[1] == f"paiement/{REF}/"])
    html = page(client.get(f"{URL}{REF}/", HTTP_HX_REQUEST="true"))
    assert "Confirmez sur votre téléphone" in html
    assert len([a for a in actif.appels_donnees() if a[1] == f"paiement/{REF}/"]) == avant


def test_S06_aucune_saisie_ni_reference_dans_le_journal(client, actif, caplog):
    caplog.set_level("DEBUG")
    actif.coupee()
    client.post(URL, DONNEES)
    journal = " | ".join(r.getMessage() for r in caplog.records if r.name.startswith(("services", "pages")))
    for valeur in ("ADH-7K2M9PQ4XR", "test@exemple.invalid", "812345678"):
        assert valeur not in journal
