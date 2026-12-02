"""S-16 : suivre son pré-enregistrement (code + téléphone), annuler, demander une nouvelle date (API simulée)."""
import logging
import re
from pathlib import Path

import pytest
from django.conf import settings as reglages

from services import preinscription
from tests.aide_preinscription import CODE, posts, suivre, texte

pytestmark = pytest.mark.django_db


def test_S16_formulaire_noindex_sans_cache(client, api):
    rep = client.get("/preinscription/suivi/")
    html = rep.content.decode()
    assert rep.status_code == 200 and 'name="robots" content="noindex, nofollow"' in html
    assert rep["Cache-Control"] == "no-store" and rep["Referrer-Policy"] == "strict-origin"
    assert 'name="code"' in html and 'name="telephone"' in html and 'name="site_web"' in html and "csrfmiddlewaretoken" in html
    assert not api.appels_donnees() or all(a[1] != "preinscription/suivi/" for a in api.appels)


def test_S16_code_du_qr_dans_le_fragment_lu_par_le_navigateur_jamais_par_le_serveur(client):
    # Le fragment (#code=) n'arrive jamais au serveur : le serveur ne préremplit rien, même avec un ?code= ; le script le lit.
    html = client.get("/preinscription/suivi/?code=pre-abcde-fghjk&telephone=897214563").content.decode()
    assert CODE not in html and "897214563" not in html and 'value=""' in html
    assert "js/suivi-preinscription.js" in html
    source = (Path(reglages.BASE_DIR) / "static/js/suivi-preinscription.js").read_text(encoding="utf-8")
    assert "location.hash" in source and "fetch(" not in source and "XMLHttpRequest" not in source


def test_S16_resultat_programme_sans_donnee_personnelle(client, api):
    rep = suivre(client)
    html = texte(rep)
    assert rep.status_code == 200
    assert "Rendez-vous fixé" in html and "lundi 7 décembre" in html and "Numéro d'ordre 3" in html
    assert "12 avenue fictive" in html and "Lundi à vendredi, 8 h à 15 h" in html
    assert "Encore 2 autres dates possibles" in html and "Demander une autre date" in html and "Annuler le rendez-vous" in html
    envoi = api.envois[-1]
    assert envoi["data"] == {"code": CODE, "telephone": "+243897214563"}
    assert posts(api, "preinscription/suivi/")
    assert "Ilunga" not in html and "Patience" not in html


def test_S16_titre_du_suivi_en_code_lisible_champ_cache_en_forme_compacte(client, api):
    html = suivre(client).content.decode()
    assert 'class="ident">K 482 915</span>' in html
    assert f'name="code" value="{CODE}"' in html and 'class="ident">K482915' not in html


def test_S16_code_toleré_en_minuscules_sans_tirets(client, api):
    assert suivre(client, code="pre abcde fghjk").status_code == 200
    assert api.envois[-1]["data"]["code"] == "PRE-ABCDE-FGHJK"
    assert suivre(client, code="PREABCDEFGHJK", telephone="0897214563").status_code == 200


def test_S16_code_et_telephone_jamais_dans_l_adresse(client):
    rep = suivre(client)
    assert CODE not in rep.request["PATH_INFO"] and "897" not in rep.request.get("QUERY_STRING", "")
    assert client.get(f"/preinscription/suivi/?code={CODE}&telephone=897214563").status_code == 200
    assert client.get("/preinscription/suivi/", {"telephone": "897214563"}).content.decode().count("897214563") == 0


@pytest.mark.parametrize("plus,champ", [({"code": "n'importe quoi"}, "code"), ({"telephone": "12"}, "telephone"), ({"code": ""}, "code")])
def test_S16_champs_invalides_sans_appel(client, api, plus, champ):
    rep = suivre(client, **plus)
    assert rep.status_code == 400 and 'class="champ-erreur"' in rep.content.decode()
    assert not posts(api, "preinscription/suivi/")


def test_S16_meme_404_pour_code_inconnu_et_telephone_faux(client, api):
    api.repondre_fixture("preinscription/suivi/", "api_site_preinscription_suivi_introuvable.json")
    a = suivre(client, code="PRE-ZZZZZ-ZZZZZ")
    b = suivre(client, telephone="812 345 678")
    assert a.status_code == b.status_code == 404
    sans_saisie = lambda r: re.sub(r'value="[^"]*"', "", texte(r))  # noqa: E731  (saisies et jetons CSRF mis de côté)
    assert sans_saisie(a) == sans_saisie(b)
    assert "Aucun pré-enregistrement ne correspond" in texte(a)


def test_S16_champ_piege_meme_reponse_qu_un_code_inconnu(client, api):
    rep = suivre(client, site_web="x")
    assert rep.status_code == 404 and "Aucun pré-enregistrement ne correspond" in texte(rep)
    assert not posts(api, "preinscription/suivi/")


def test_S16_limite_de_l_api_429(client, api):
    api.repondre_fixture("preinscription/suivi/", "api_site_preinscription_limite.json")
    rep = suivre(client)
    assert rep.status_code == 429 and rep["Retry-After"] == "1800"
    assert "Trop d'essais pour ce code" in texte(rep) and "30 minutes" in texte(rep)
    assert "Aucun pré-enregistrement ne correspond" not in texte(rep)  # rien sur l'existence du code


@pytest.mark.parametrize("chemin,action", [("preinscription/annuler/", "annuler"), ("preinscription/reporter/", "reporter")])
def test_S16_limite_de_l_api_429_annulation_et_report(client, api, chemin, action):
    api.repondre_fixture(chemin, "api_site_preinscription_limite.json")
    rep = suivre(client, action=action)
    assert rep.status_code == 429 and "Trop d'essais pour ce code" in texte(rep)


def test_S16_limite_par_adresse_ip(client, api, settings):
    settings.PREINSCRIPTION_SUIVI_LIMITE_IP = 2
    assert suivre(client).status_code == 200 and suivre(client).status_code == 200
    rep = suivre(client)
    assert rep.status_code == 429 and len(posts(api, "preinscription/suivi/")) == 2


def test_S16_annulation_confirmee_dans_la_page(client, api):
    demande = suivre(client, action="confirmer_annulation")
    html = texte(demande)
    assert "Annuler le rendez-vous du lundi 7 décembre ?" in html and "Garder le rendez-vous" in html
    assert not posts(api, "preinscription/annuler/")  # rien n'est annulé sans la confirmation
    fait = suivre(client, action="annuler")
    assert posts(api, "preinscription/annuler/")
    html = texte(fait)
    assert "Rendez-vous annulé" in html and "Ce pré-enregistrement est annulé" in html and "Se pré-enregistrer de nouveau" in html
    assert "Demander une autre date" not in html


def test_S16_nouvelle_date(client, api):
    rep = suivre(client, action="reporter")
    assert posts(api, "preinscription/reporter/")
    assert "Nouvelle date obtenue" in texte(rep)


def test_S16_aucune_action_en_get(client, api):
    client.get("/preinscription/suivi/?action=annuler&code=" + CODE)
    assert not posts(api, "preinscription/annuler/") and not posts(api, "preinscription/suivi/")


@pytest.mark.parametrize("etat,attendu", [
    ("confirmee", "Reçu au bureau"), ("absente", "Absent au rendez-vous"), ("expiree", "Ce pré-enregistrement a expiré"), ("annulee", "Annulé"),
])
def test_S16_etats(client, api, etat, attendu):
    api.repondre("preinscription/suivi/", 200, {
        "code": CODE, "etat": etat, "rendez_vous": "2026-12-07", "ordre": 3,
        "antenne": {"code": "AN1", "nom": "Antenne fictive de Lubumbashi", "adresse_bureau": "12 avenue fictive", "horaires": "8 h à 15 h"},
        "reports_restants": 1, "mise_a_jour": "2026-12-04T10:15:00+01:00",
        "nom": "Ilunga", "telephone": "+243897214563", "mail": "x@exemple.invalid",  # champs que l'API ne doit pas donner : ignorés
    })
    html = texte(suivre(client))
    assert attendu in html
    visible = re.sub(r"<input[^>]*>", "", html)  # le téléphone saisi revient seulement dans les champs cachés des actions
    assert "Ilunga" not in html and "897214563" not in visible and "x@exemple.invalid" not in html
    if etat == "absente":
        assert "Encore 1 autre date possible" in html and "Demander une autre date" in html
    if etat in ("confirmee", "expiree", "annulee"):
        assert "Demander une autre date" not in html and "Annuler le rendez-vous" not in html


def test_S16_absent_sans_report_restant(client, api):
    api.repondre("preinscription/suivi/", 200, {"code": CODE, "etat": "absente", "rendez_vous": "2026-12-07", "ordre": 3, "antenne": {"nom": "A"}, "reports_restants": 0, "mise_a_jour": None})
    html = texte(suivre(client))
    assert "Vous avez déjà demandé deux autres dates" in html and 'value="reporter"' not in html


def test_S16_409_non_modifiable_montre_l_etat_reel(client, api):
    api.repondre("preinscription/annuler/", 409, {"statut": "non_modifiable"})
    api.repondre("preinscription/suivi/", 200, {"code": CODE, "etat": "confirmee", "rendez_vous": "2026-12-07", "ordre": 3, "antenne": {"nom": "A"}, "reports_restants": 0, "mise_a_jour": None})
    rep = suivre(client, action="annuler")
    assert rep.status_code == 409 and "ne peut plus être modifié" in texte(rep) and "Reçu au bureau" in texte(rep)


def test_S16_409_reports_epuises(client, api):
    api.repondre("preinscription/reporter/", 409, {"statut": "reports_epuises"})
    rep = suivre(client, action="reporter")
    assert rep.status_code == 409 and "Plus d'autre date possible" in texte(rep)


def test_S16_mode_exemple(client, api):
    api.inactive()
    assert "pas encore ouvert" in texte(client.get("/preinscription/suivi/")) and not posts(api, "preinscription/suivi/")


def test_S16_api_coupee(client, api):
    api.coupee()
    rep = suivre(client)
    assert rep.status_code == 503 and "Service momentanément indisponible" in texte(rep)


def test_S16_verrou_f07(client, api):
    api.verrouillee("Retour demain.")
    rep = suivre(client)
    assert rep.status_code == 503 and "Service momentanément indisponible" in texte(rep) and "Retour demain." in texte(rep)


def test_S16_reponse_hors_contrat_traitee_comme_indisponible(client, api):
    api.repondre("preinscription/suivi/", 200, {"etat": "inconnu"})
    assert suivre(client).status_code == 503


def test_S16_journal_sans_code_ni_telephone(client, api, caplog):
    caplog.set_level(logging.DEBUG)
    api.repondre("preinscription/suivi/", 200, {"etat": "inconnu"})
    suivre(client)
    api.coupee()
    suivre(client)
    texte_log = "\n".join(r.getMessage() for r in caplog.records)
    assert CODE not in texte_log and "897" not in texte_log


def test_S16_normaliser_code():
    assert preinscription.normaliser_code("k 482-915") == CODE == "K482915"
    assert preinscription.normaliser_code(" K482915 ") == CODE
    assert preinscription.normaliser_code(" pre-abcde fghjk ") == "PRE-ABCDE-FGHJK"
    assert preinscription.normaliser_code("PREABCDEFGHJK") == "PRE-ABCDE-FGHJK"
    assert preinscription.code_lisible("K482915") == "K 482 915" and preinscription.code_lisible("PRE-ABCDE-FGHJK") == "PRE-ABCDE-FGHJK"
    assert preinscription.CODE.match("K482915") and preinscription.CODE.match("PRE-ABCDE-FGHJK")
    assert not preinscription.CODE.match("K48291") and not preinscription.CODE.match("482915K") and not preinscription.CODE.match("k482915")
    assert preinscription.normaliser_code("n'importe") == "N'IMPORTE"
    assert preinscription.normaliser_code(None) == ""


def test_S16_suivi_avec_code_saisi_tolerant(client, api):
    suivre(client, code="k 482-915")
    assert api.envois[-1]["data"]["code"] == "K482915"


def test_S16_etat_reprogramme_avec_date_initiale(client, api):
    api.repondre_fixture("preinscription/suivi/", "api_site_preinscription_reprogrammee.json")
    html = texte(suivre(client))
    assert "Date changée par l'antenne" in html and "preins-etat--reprogramme" in html and "mardi 8 décembre" in html
    assert "Date initiale : lundi 7 décembre" in html and "ne compte pas dans vos 2 demandes" in html
    assert "Demander une autre date" in html and "Annuler le rendez-vous" in html


def test_S16_reprogramme_sans_date_initiale_et_etat_inconnu(client, api):
    api.repondre("preinscription/suivi/", 200, {"code": CODE, "etat": "reprogrammee", "rendez_vous": "2026-12-08", "ordre": 3, "date_initiale": None,
                                               "antenne": {"nom": "A"}, "reports_restants": 2, "mise_a_jour": None})
    assert "Date initiale" not in texte(suivre(client))
    api.repondre("preinscription/suivi/", 200, {"code": CODE, "etat": "inconnue", "rendez_vous": "2026-12-08", "antenne": {"nom": "A"}})
    rep = suivre(client)
    assert rep.status_code == 503 and "Service momentanément indisponible" in texte(rep)
