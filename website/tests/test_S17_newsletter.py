"""S-17 : lettre d'information, collecte seulement. API simulée (`api_site_newsletter_*.json`), aucun appel réel."""
import logging
import re

import pytest
from django.test import Client

from services import captcha, newsletter

URL = "/lettre/"
MAIL = "visiteur.test@example.org"
JETON = "Mjk6abcDEF123456_tok-en"


def valide(**plus):
    base = {"mail": MAIL, "consentement": "oui", "source": "article", "ouverture": newsletter.jeton_ouverture(), "site_web": ""}
    return {**base, **plus}


def envois(api, chemin="newsletter/"):
    return [a for a in api.appels if a[0] == "POST" and a[1] == chemin]


def texte(rep):
    return rep.content.decode().replace("&#x27;", "'")


# ---------- Blocs dans les pages ----------

@pytest.mark.parametrize("chemin,source", [
    ("/actualites/assemblee-generale-annuelle/", "communique"), ("/actualites/", "article"), ("/actualites/?type=communique", "communique"),
])
def test_S17_bloc_present_consentement_non_coche(client, api, chemin, source):
    html = client.get(chemin).content.decode()
    assert "Recevoir nos actualités" in html and 'name="mail"' in html and 'name="site_web"' in html and 'name="ouverture"' in html
    case = re.search(r'<input type="checkbox" name="consentement"[^>]*>', html).group(0)
    assert "checked" not in case
    assert "/confidentialite/#lettre" in html and f'name="source" value="{source}"' in html
    assert not envois(api)


def test_S17_article_simple_donne_la_source_article(client, api):
    api._detail = {**api._detail, "type": "article"}
    html = client.get("/actualites/assemblee-generale-annuelle/").content.decode()
    assert 'name="source" value="article"' in html


def test_S17_masque_en_mode_exemple(client, api):
    api.inactive()
    html = client.get("/actualites/").content.decode()
    assert "Recevoir nos actualités" not in html and 'name="mail"' not in html


def test_S17_page_lettre_noindex_et_sans_cache(client, api):
    rep = client.get(URL)
    assert rep.status_code == 200 and "no-store" in rep["Cache-Control"]
    assert '<meta name="robots" content="noindex, nofollow">' in rep.content.decode()
    assert "Disallow: /lettre/" in client.get("/robots.txt").content.decode()


# ---------- Inscription ----------

def test_S17_inscription_nominale(client, api):
    rep = client.post(URL, valide(), HTTP_HX_REQUEST="true")
    assert rep.status_code == 200 and "Merci, c'est noté" in texte(rep)
    (envoi,) = [e for e in api.envois if e["data"].get("mail")]
    d = envoi["data"]
    assert d["mail"] == MAIL and d["consentement"] == "true" and d["source"] == "article" and d["site_web"] == ""
    assert d["langue"] == "fr" and isinstance(d["ouvert_le"], int)
    assert MAIL not in texte(rep)  # l'accusé ne répète pas l'adresse


def test_S17_inscription_page_complete_sans_javascript(client, api):
    rep = client.post(URL, valide(source="communique"))
    assert rep.status_code == 200 and "Merci, c'est noté" in texte(rep)
    assert api.envois[-1]["data"]["source"] == "communique"


def test_S17_consentement_obligatoire_sans_appel(client, api):
    rep = client.post(URL, valide(consentement=""))
    assert rep.status_code == 400 and "Cochez la case" in texte(rep) and not envois(api)


@pytest.mark.parametrize("mail", ["", "pas-un-mail", "a@b", "a b@c.org", "x" * 260 + "@c.org"])
def test_S17_mail_invalide_sans_appel(client, api, mail):
    rep = client.post(URL, valide(mail=mail))
    assert rep.status_code == 400 and 'class="champ-erreur"' in texte(rep) and not envois(api)


def test_S17_champ_piege_meme_accuse_sans_appel(client, api):
    rep = client.post(URL, valide(site_web="http://spam"))
    assert "Merci, c'est noté" in texte(rep) and not envois(api)


def test_S17_jeton_ouverture_absent_ou_falsifie(client, api):
    for ouverture in ("", "1234:abc:def"):
        rep = client.post(URL, valide(ouverture=ouverture))
        assert rep.status_code == 400 and "resté ouvert trop longtemps" in texte(rep)
    assert not envois(api)


def test_S17_erreurs_de_l_api_a_cote_des_champs(client, api):
    api.repondre_fixture("newsletter/", "api_site_newsletter_invalide.json")
    rep = client.post(URL, valide())
    html = texte(rep)
    assert rep.status_code == 400 and "Saisissez une adresse e-mail valide." in html and "Le consentement est obligatoire." in html
    assert MAIL in html  # la saisie est gardée


def test_S17_api_429(client, api):
    api.repondre_fixture("newsletter/", "api_site_newsletter_limite.json")
    rep = client.post(URL, valide())
    assert rep.status_code == 429 and rep["Retry-After"] == "1800" and "30 minutes" in texte(rep)


def test_S17_api_inactive_bascule_en_exemple(client, api):
    api.repondre_fixture("newsletter/", "api_site_newsletter_inactive.json")
    rep = client.post(URL, valide())
    assert "pas encore ouverte" in texte(rep)


@pytest.mark.parametrize("mode", ["coupee", "lente"])
def test_S17_mode_degrade_indisponible(client, api, mode):
    api.mode = mode
    rep = client.post(URL, valide())
    assert rep.status_code == 503 and "momentanément indisponible" in texte(rep) and MAIL in texte(rep)
    assert client.get("/actualites/").status_code == 200  # la page ne plante pas


def test_S17_verrou_f07(client, api):
    api.verrouillee()
    rep = client.post(URL, valide())
    assert rep.status_code == 503 and "momentanément indisponible" in texte(rep)


# ---------- Limite par IP puis captcha ----------

def test_S17_limite_ip_puis_captcha(client, api, settings):
    settings.NEWSLETTER_LIMITE_IP = 2
    for _i in range(2):
        assert "Merci" in texte(client.post(URL, valide()))
    html = client.post(URL, valide()).content.decode()
    assert 'name="captcha_jeton"' in html and "Merci, c'est noté" not in html and len(envois(api)) == 2
    jeton = re.search(r'name="captcha_jeton" value="([^"]+)"', html).group(1)
    faux = client.post(URL, valide(captcha_jeton=jeton, captcha="ZZZZZZ"))  # mauvaise réponse : nouvelle épreuve, pas d'appel
    assert 'name="captcha_jeton"' in faux.content.decode() and len(envois(api)) == 2


def test_S17_captcha_juste_apres_la_limite(client, api, settings):
    settings.NEWSLETTER_LIMITE_IP = 0
    epreuve = captcha.nouveau("127.0.0.1")
    rep = client.post(URL, valide(captcha_jeton=epreuve["jeton"], captcha=epreuve["reponse"]))
    assert "Merci, c'est noté" in texte(rep) and len(envois(api)) == 1


def test_S17_fragment_autre_image(client, api):
    rep = client.get("/lettre/captcha/", HTTP_HX_REQUEST="true")
    assert rep.status_code == 200 and 'name="captcha_jeton"' in rep.content.decode()


# ---------- Désinscription ----------

def test_S17_desinscription_get_n_appelle_pas_l_api(client, api):
    rep = client.get(f"/lettre/desinscription/{JETON}/")
    html = texte(rep)
    assert rep.status_code == 200 and "Me désinscrire" in html and 'method="post"' in html
    assert not envois(api, "newsletter/desinscription/")
    assert rep["Referrer-Policy"] in ("same-origin", "no-referrer") and "no-store" in rep["Cache-Control"]
    assert '<meta name="robots" content="noindex, nofollow">' in html


def test_S17_desinscription_post_avec_csrf(api):
    c = Client(enforce_csrf_checks=True)
    page = c.get(f"/lettre/desinscription/{JETON}/")
    assert c.post(f"/lettre/desinscription/{JETON}/").status_code == 403  # sans jeton CSRF
    assert not envois(api, "newsletter/desinscription/")
    token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page.content.decode()).group(1)
    rep = c.post(f"/lettre/desinscription/{JETON}/", {"csrfmiddlewaretoken": token})
    assert rep.status_code == 200 and "Votre désinscription est enregistrée" in texte(rep)
    assert [e for e in api.envois if e["data"] == {"jeton": JETON}]


def test_S17_desinscription_jeton_mal_forme_ou_400(client, api):
    rep = client.get("/lettre/desinscription/a/")
    assert "Lien non valide" in texte(rep) and not envois(api, "newsletter/desinscription/")
    api.repondre_fixture("newsletter/desinscription/", "api_site_newsletter_desinscription_invalide.json")
    assert "Lien non valide" in texte(client.post(f"/lettre/desinscription/{JETON}/"))


def test_S17_desinscription_mode_degrade_et_429(client, api):
    api.repondre_fixture("newsletter/desinscription/", "api_site_newsletter_limite.json")
    rep = client.post(f"/lettre/desinscription/{JETON}/")
    assert rep.status_code == 429 and "momentanément indisponible" in texte(rep)
    api.surcharges.clear()
    api.mode = "coupee"
    rep = client.post(f"/lettre/desinscription/{JETON}/")
    assert rep.status_code == 503 and "momentanément indisponible" in texte(rep)


# ---------- Journaux ----------

def test_S17_aucun_mail_ni_jeton_ni_ip_dans_les_journaux(client, api, caplog):
    caplog.set_level(logging.DEBUG)
    client.post(URL, valide(), REMOTE_ADDR="198.51.100.23")
    client.post(URL, valide(site_web="x"), REMOTE_ADDR="198.51.100.23")
    api.mode = "coupee"
    client.post(URL, valide(), REMOTE_ADDR="198.51.100.23")
    client.post(f"/lettre/desinscription/{JETON}/", REMOTE_ADDR="198.51.100.23")
    client.get("/lettre/desinscription/%%%/")
    journal = "\n".join(r.getMessage() for r in caplog.records)
    assert MAIL not in journal and JETON not in journal and "198.51.100.23" not in journal


def test_S17_confidentialite_decrit_la_lettre(client, api):
    html = texte(client.get("/confidentialite/"))
    assert 'id="lettre"' in html and "Recevoir nos actualités" in html
