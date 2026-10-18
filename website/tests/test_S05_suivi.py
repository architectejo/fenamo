"""S-05 : suivi d'une demande d'adhésion (/adhesion/suivi/), référence + e-mail en POST seulement.
API simulée avec les fixtures `api_site_adhesion_suivi*.json`."""
import copy
from html import unescape

import pytest
from django.test import Client

from tests.aide_adhesion import posts
from tests.conftest import charger

URL = "/adhesion/suivi/"
DONNEES = {"reference": "ADH-7K2M9PQ4XR", "mail": "test@exemple.invalid"}


def page(rep):
    return unescape(rep.content.decode()).replace(" ", " ").replace(" ", " ")


def suivi(etat="en_verification", niveau="coordination", motif="", paye=False):
    corps = copy.deepcopy(charger("api_site_adhesion_suivi.json")["body"])
    corps.update({"etat": etat, "niveau": niveau, "motif": motif, "paiement_recu": paye})
    return corps


def test_S05_le_formulaire_s_affiche_en_noindex_sans_cache(client, api):
    rep = client.get(URL)
    html = page(rep)
    assert rep.status_code == 200 and "no-store" in rep["Cache-Control"] and 'name="robots" content="noindex' in html
    assert 'method="post"' in html and 'name="reference"' in html and 'name="mail"' in html and 'name="site_web"' in html
    assert 'name="csrfmiddlewaretoken"' in html
    assert not posts(api)


def test_S05_jamais_de_reference_ni_d_email_en_get(client, api):
    rep = client.get(URL + "?reference=ADH-7K2M9PQ4XR&mail=test@exemple.invalid")
    html = page(rep)
    assert rep.status_code == 200 and not posts(api)
    assert "ADH-7K2M9PQ4XR" not in html and "test@exemple.invalid" not in html


def test_S05_demande_en_verification_a_la_coordination(client, api):
    rep = client.post(URL, DONNEES)
    html = page(rep)
    assert rep.status_code == 200 and "no-store" in rep["Cache-Control"]
    assert "En vérification à la coordination" in html and "ADH-7K2M9PQ4XR" in html
    assert 'class="circuit"' in html and '<li class="fait">Reçue' in html and 'class="courant" aria-current="step">Coordination' in html
    assert "Dernière mise à jour : 16/10/2026" in html
    assert posts(api, "adhesion/suivi/") and api.envois[0]["data"] == {"reference": "ADH-7K2M9PQ4XR", "mail": "test@exemple.invalid"}


@pytest.mark.parametrize("etat,niveau,titre,courant", [
    ("recue", "", "Demande reçue", "Reçue"),
    ("en_verification", "coordination", "En vérification à la coordination", "Coordination"),
    ("en_verification", "national", "En décision au comité national", "Comité national"),
])
def test_S05_etats_en_cours(client, api, etat, niveau, titre, courant):
    api.repondre("adhesion/suivi/", 200, suivi(etat, niveau))
    html = page(client.post(URL, DONNEES))
    assert titre in html and f'aria-current="step">{courant}' in html


def test_S05_national_les_deux_premieres_etapes_sont_faites(client, api):
    api.repondre("adhesion/suivi/", 200, suivi("en_verification", "national"))
    html = page(client.post(URL, DONNEES))
    assert html.count('<li class="fait">') == 2


def test_S05_demande_acceptee(client, api):
    api.repondre("adhesion/suivi/", 200, suivi("acceptee", ""))
    html = page(client.post(URL, DONNEES))
    assert "Demande acceptée" in html and html.count('<li class="fait">') == 3 and "association membre" in html


def test_S05_demande_renvoyee_avec_motif_echappe(client, api):
    api.repondre("adhesion/suivi/", 200, suivi("renvoyee", "coordination", "Agrément <b>expiré</b>\nEnvoyez le nouveau."))
    rep = client.post(URL, DONNEES)
    brut = rep.content.decode()
    assert "Demande à compléter" in page(rep) and "Que faire ?" in page(rep) and 'class="renvoi" aria-current="step"' in brut
    assert "Agrément &lt;b&gt;expiré&lt;/b&gt;\nEnvoyez le nouveau." in brut and "<b>expiré</b>" not in brut
    assert "suivi-motif" in brut


def test_S05_motif_absent_hors_renvoi_meme_si_l_api_en_envoie_un(client, api):
    api.repondre("adhesion/suivi/", 200, suivi("en_verification", "coordination", "NOTE-INTERNE-SECRETE"))
    assert "NOTE-INTERNE-SECRETE" not in page(client.post(URL, DONNEES))


def test_S05_aucune_donnee_interne_affichee(client, api):
    corps = suivi()
    corps.update({"validateur": "VALIDATEUR-SECRET", "note": "NOTE-SECRETE", "association": "NOM-INTERNE", "id": 77})
    api.repondre("adhesion/suivi/", 200, corps)
    html = page(client.post(URL, DONNEES))
    assert "SECRET" not in html and "NOM-INTERNE" not in html


def test_S05_frais_payes_en_ligne(client, api):
    api.repondre("adhesion/suivi/", 200, suivi(paye=True))
    assert "Payés en ligne" in page(client.post(URL, DONNEES))


def test_S05_lien_de_paiement_seulement_si_le_paiement_est_actif(client, api):
    api.repondre("adhesion/suivi/", 200, suivi(paye=False))
    assert "Payer en ligne" not in page(client.post(URL, DONNEES))
    from django.core.cache import cache

    cache.clear()
    api.config(paiement_en_ligne=True)
    html = page(client.post(URL, DONNEES))
    assert "Payer en ligne : 50 000 FC" in html and 'action="/adhesion/paiement/"' in html and 'value="preremplir"' in html


def test_S05_reference_inconnue_et_email_different_meme_message(client, api):
    api.repondre_fixture("adhesion/suivi/", "api_site_adhesion_suivi_introuvable.json")
    a = page(client.post(URL, DONNEES))
    b = page(client.post(URL, {"reference": "ADH-ZZZZZZZZZZ", "mail": "autre@exemple.invalid"}))
    for html in (a, b):
        assert "Aucune demande ne correspond" in html and "sans 0, O, 1 ni I" in html
    assert "circuit" not in a


def test_S05_champs_invalides_n_appellent_pas_l_api(client, api):
    rep = client.post(URL, {"reference": "n'importe quoi", "mail": "pas-un-mail"})
    html = page(rep)
    assert rep.status_code == 400 and 'id="s-ref-err"' in html and 'id="s-mail-err"' in html
    assert not posts(api)


def test_S05_la_reference_est_normalisee(client, api):
    client.post(URL, {"reference": " adh-7k2m 9pq4xr ", "mail": "test@exemple.invalid"})
    assert api.envois[0]["data"]["reference"] == "ADH-7K2M9PQ4XR"


def test_S05_429_de_l_api_avec_retry_after(client, api):
    api.repondre_fixture("adhesion/suivi/", "api_site_adhesion_suivi_limite.json")
    rep = client.post(URL, DONNEES)
    assert rep.status_code == 429 and rep.headers.get("Retry-After") == "1800" and "30 minutes" in page(rep)


def test_S05_limite_par_adresse_ip(client, api, settings):
    settings.SUIVI_LIMITE_IP = 2
    for _ in range(2):
        assert client.post(URL, DONNEES).status_code == 200
    rep = client.post(URL, DONNEES)
    assert rep.status_code == 429 and len(posts(api, "adhesion/suivi/")) == 2


def test_S05_champ_piege_meme_reponse_qu_un_numero_inconnu_sans_appel(client, api):
    rep = client.post(URL, {**DONNEES, "site_web": "http://spam.example"})
    assert "Aucune demande ne correspond" in page(rep) and not posts(api)


def test_S05_api_coupee_service_indisponible_saisie_gardee(client, api):
    api.coupee()
    rep = client.post(URL, DONNEES)
    html = page(rep)
    assert rep.status_code == 503 and "momentanément indisponible" in html and 'value="ADH-7K2M9PQ4XR"' in html


def test_S05_reponse_hors_contrat_service_indisponible(client, api):
    api.repondre("adhesion/suivi/", 200, {"etat": "n'importe quoi"})
    assert client.post(URL, DONNEES).status_code == 503


def test_S05_verrou_f07_page_suspendue_sans_appel(client, api):
    api.verrouillee("Retour <b>demain</b>")
    rep = client.post(URL, DONNEES)
    brut = rep.content.decode()
    assert rep.status_code == 503 and "&lt;b&gt;demain&lt;/b&gt;" in brut and "circuit" not in brut


def test_S05_mode_exemple_formulaire_indisponible_sans_appel(client, api):
    api.inactive()
    for rep in (client.get(URL), client.post(URL, DONNEES)):
        html = page(rep)
        assert rep.status_code == 200 and "Formulaire indisponible" in html and "Données d'exemple" not in html
        assert 'name="reference"' not in html and 'href="mailto:exemple@exemple.invalid"' in html
    assert not posts(api)


def test_S05_403_inactif_de_l_api_bascule_en_exemple(client, api):
    client.get(URL)
    api.repondre("adhesion/suivi/", 403, {"statut": "inactif", "detail": "x"})
    assert "Formulaire indisponible" in page(client.post(URL, DONNEES))


def test_S05_csrf_exige(api):
    assert Client(enforce_csrf_checks=True).post(URL, DONNEES).status_code == 403


def test_S05_aucune_saisie_dans_le_journal(client, api, caplog):
    caplog.set_level("DEBUG")
    api.coupee()
    client.post(URL, DONNEES)
    journal = " | ".join(r.getMessage() for r in caplog.records if r.name.startswith(("services", "pages")))
    assert "ADH-7K2M9PQ4XR" not in journal and "test@exemple.invalid" not in journal


def test_S05_niveau_demandeur_renvoi_sans_etape_antenne(client, api):
    api.repondre("adhesion/suivi/", 200, suivi("renvoyee", "demandeur", "Pièce manquante."))
    html = page(client.post(URL, DONNEES))
    assert "Demande à compléter" in html and "Pièce manquante." in html
    assert "Antenne" not in html.split('class="circuit"')[1].split("</ol>")[0]


def test_S05_demande_recue_est_transmise_a_la_coordination(client, api):
    api.repondre("adhesion/suivi/", 200, suivi("recue", ""))
    html = page(client.post(URL, DONNEES))
    assert "transmise à la coordination" in html and "transmise à l'antenne" not in html
