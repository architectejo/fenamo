"""S-18 (Config du site, administration technique) et S-19 (carte Google Maps de la page Contact)."""
import pytest
import requests
from django.conf import settings as reglages_django
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import DatabaseError

from reglages.models import Config
from services import api_client, carte_google, reglages

SRC = "https://www.google.com/maps/embed?pb=!1m18!1m12!1m3!1d3978.5!2d15.3"
CODE = f'<iframe src="{SRC}" width="600" height="450" style="border:0" allowfullscreen loading="lazy"></iframe>'
MDP = "mot-de-passe-solide-42"


# ---------- modèle ----------

def test_S18_singleton_une_seule_ligne():
    Config(url="https://app.example.invalid").save()
    Config(email_contact="a@b.cd").save()  # remplace la ligne 1, n'en crée pas une seconde
    assert Config.objects.count() == 1 and Config.objects.get().pk == 1


def test_S18_url_validee():
    for mauvaise in ("ftp://app.example.invalid", "http://app.example.invalid", "https://u:p@app.example.invalid", "https://app.example.invalid/?a=1", "pas une url"):
        with pytest.raises(ValidationError):
            Config(url=mauvaise).full_clean()
    Config(url="http://localhost:8000").full_clean()  # http admis seulement en local
    Config(url="https://app.example.invalid").full_clean()


def test_S18_delai_et_caches_bornes():
    with pytest.raises(ValidationError):
        Config(delai_api=0).full_clean()
    with pytest.raises(ValidationError):
        Config(delai_api=31).full_clean()
    with pytest.raises(ValidationError):
        Config(cache_articles=-1).full_clean()


def test_S18_cle_du_site_jamais_en_base():
    noms = {f.name for f in Config._meta.get_fields()}
    assert not any("cle_api" in n or "site_api" in n or "secret" in n for n in noms)


# ---------- lecture, cache, invalidation ----------

def test_S18_repli_env_si_config_vide(settings):
    settings.API_BASE_URL = "https://env.example.invalid/api/v1/site/"
    assert reglages.api_base_url() == "https://env.example.invalid/api/v1/site/"
    assert reglages.delai_api() == settings.API_TIMEOUT
    assert reglages.cache_ttl("articles") == settings.CACHE_TTL["articles"]


def test_S18_config_prioritaire_champ_vide_repli(settings):
    Config(url="https://app.example.invalid", delai_api=3, cache_articles=42).save()
    assert reglages.api_base_url() == "https://app.example.invalid/api/v1/site/"
    assert reglages.delai_api() == 3
    assert reglages.cache_ttl("articles") == 42
    assert reglages.cache_ttl("galerie") == settings.CACHE_TTL["galerie"]  # champ vide : repli
    Config(url="https://app.example.invalid/api/v1/site/").save()
    assert reglages.api_base_url() == "https://app.example.invalid/api/v1/site/"


def test_S18_cache_court_invalide_a_l_enregistrement(django_assert_num_queries):
    Config(delai_api=2).save()
    assert reglages.delai_api() == 2
    with django_assert_num_queries(0):  # lu dans le cache
        assert reglages.delai_api() == 2
    Config(delai_api=4).save()  # l'enregistrement invalide : effet immédiat
    assert reglages.delai_api() == 4
    Config.objects.get().delete()
    assert cache.get(reglages.CLE_CACHE) is None
    assert reglages.delai_api() == reglages_django.API_TIMEOUT


def test_S18_cache_dure_60_secondes():
    assert reglages.DUREE_CACHE == 60


def test_S18_base_illisible_ne_plante_pas(monkeypatch, settings):
    class Casse:
        def filter(self, **kw):
            raise DatabaseError("table absente")

    monkeypatch.setattr(Config, "objects", Casse())
    assert reglages.api_base_url() == settings.API_BASE_URL


# ---------- api_client ----------

def test_S18_api_client_utilise_la_config(monkeypatch):
    Config(url="https://autre.example.invalid", delai_api=2).save()
    appels = []

    def espion(methode, url, **kw):
        appels.append((url, kw.get("timeout")))
        raise requests.ConnectionError("coupée")

    monkeypatch.setattr(requests, "request", espion)
    with pytest.raises(api_client.ApiIndisponible):
        api_client.get("config/")
    assert appels == [("https://autre.example.invalid/api/v1/site/config/", 2)]


def test_S18_changement_d_adresse_sans_redemarrage(monkeypatch):
    urls = []
    monkeypatch.setattr(requests, "request", lambda m, u, **kw: urls.append(u) or (_ for _ in ()).throw(requests.ConnectionError("x")))
    Config(url="https://un.example.invalid").save()
    with pytest.raises(api_client.ApiIndisponible):
        api_client.get("config/")
    cache.delete(api_client._PANNE)
    Config(url="https://deux.example.invalid").save()
    with pytest.raises(api_client.ApiIndisponible):
        api_client.get("config/")
    assert [u.split("/")[2] for u in urls] == ["un.example.invalid", "deux.example.invalid"]


def test_S18_sonde_de_sante_suit_la_config(settings):
    settings.API_SANTE_URL = ""
    Config(url="https://autre.example.invalid").save()
    assert api_client.url_sante() == "https://autre.example.invalid/api/v1/sante/"


def test_S18_coordonnees_de_la_config_remplacent_celles_de_l_api(client):
    Config(email_contact="nouveau@fenamordc.cd", telephone_contact="+243 810 000 000", lien_facebook="https://facebook.com/fenamo").save()
    html = client.get("/contact/").content.decode()
    assert "nouveau@fenamordc.cd" in html and "+243 810 000 000" in html and "https://facebook.com/fenamo" in html
    assert "contact@fenamordc.cd" not in html


# ---------- carte : validation ----------

def test_S19_accepte_le_code_iframe_et_l_url_seule():
    assert carte_google.nettoyer(CODE) == SRC
    assert carte_google.nettoyer(SRC) == SRC
    assert carte_google.nettoyer("  ") == ""


MAUVAISES = [
    '<iframe src="https://evil.example/maps/embed?pb=1"></iframe>',
    '<iframe src="https://www.google.com.evil.example/maps/embed?pb=1"></iframe>',
    '<iframe src="https://evil.example/?x=https://www.google.com/maps/embed"></iframe>',
    '<iframe src="http://www.google.com/maps/embed?pb=1"></iframe>',
    '<iframe src="https://www.google.com/search?q=x"></iframe>',
    '<iframe src="https://www.google.com/maps/embedded?pb=1"></iframe>',
    '<iframe src="https://user@www.google.com/maps/embed?pb=1"></iframe>',
    '<iframe src="https://www.google.com:8443/maps/embed?pb=1"></iframe>',
    '<iframe src="javascript:alert(1)"></iframe>',
    '<iframe src="data:text/html;base64,AAAA"></iframe>',
    "https://evil.example/maps/embed",
    "javascript:alert(1)",
    "<iframe></iframe>",
    "<script>alert(1)</script>",
    "<div>rien</div>",
]


@pytest.mark.parametrize("saisie", MAUVAISES)
def test_S19_refuse_ce_qui_n_est_pas_google_maps(saisie):
    with pytest.raises(ValidationError):
        carte_google.nettoyer(saisie)
    with pytest.raises(ValidationError):
        Config(carte_iframe=saisie).full_clean()
    assert carte_google.src_ou_vide(saisie) == ""


REFUSES_AUTRE_CHOSE = [
    f'<script>alert(1)</script><iframe src="{SRC}"></iframe>',
    f'<iframe src="{SRC}"></iframe><script src="https://evil.example/x.js"></script>',
    f'<iframe onload="alert(1)" src="{SRC}"></iframe>',
    f'<iframe src="{SRC}" onmouseover="x()"></iframe>',
    f'<iframe src="{SRC}"></iframe><iframe src="{SRC}"></iframe>',
    f'<div><iframe src="{SRC}"></iframe></div>',
    f'<iframe src="{SRC}"></iframe><img src=x onerror=y>',
]


@pytest.mark.parametrize("saisie", REFUSES_AUTRE_CHOSE)
def test_S19_refuse_script_evenement_second_cadre_ou_autre_balise(saisie):
    with pytest.raises(ValidationError, match="collez seulement le code d.intégration"):
        carte_google.nettoyer(saisie)
    with pytest.raises(ValidationError):
        Config(carte_iframe=saisie).save()
    assert not Config.objects.exists()


def test_S19_code_google_normal_accepte_et_seule_l_adresse_est_conservee():
    code = f'<iframe src="{SRC}" width="600" height="450" style="border:0;" allowfullscreen="" loading="lazy" referrerpolicy="no-referrer-when-downgrade"></iframe>'
    assert carte_google.nettoyer(code) == SRC
    Config(carte_iframe=code).save()
    assert Config.objects.get().carte_iframe == SRC


def test_S19_balise_fabriquee_par_le_site():
    html = str(carte_google.balise_iframe(SRC, 'Siège "x" <b>'))
    assert 'loading="lazy"' in html and html.count("referrerpolicy=") == 1
    assert 'referrerpolicy="strict-origin-when-cross-origin"' in html and "no-referrer-when-downgrade" not in html
    assert 'sandbox="allow-scripts allow-same-origin"' in html
    assert "width=" not in html and "height=" not in html and "<b>" not in html
    with pytest.raises(ValidationError):
        carte_google.balise_iframe("https://evil.example/maps/embed", "t")


# ---------- carte : rendu ----------

def test_S19_sans_carte_la_section_n_apparait_pas(client, settings):
    settings.GOOGLE_MAPS_KEY = ""
    html = client.get("/contact/").content.decode()
    assert "carte-lieu" not in html and "Afficher la carte" not in html
    assert client.get("/contact/carte/").status_code == 404


def test_S19_bouton_et_aucune_iframe_au_chargement(client, settings):
    settings.GOOGLE_MAPS_KEY = ""
    Config(carte_iframe=CODE).save()
    html = client.get("/contact/").content.decode()
    assert "Afficher la carte" in html and 'hx-get="/contact/carte/"' in html
    assert "<iframe" not in html and "google.com/maps/embed" not in html
    assert "Ouvrir dans Google Maps" in html and "https://www.google.com/maps/search/?api=1&amp;query=" in html


def test_S19_clic_renvoie_l_iframe_du_site(client, settings):
    settings.GOOGLE_MAPS_KEY = ""
    Config(carte_iframe=CODE).save()
    rep = client.get("/contact/carte/")
    html = rep.content.decode()
    assert rep.status_code == 200 and html.count("<iframe") == 1
    assert 'sandbox="allow-scripts allow-same-origin"' in html and "width=" not in html and "height=" not in html


def test_S19_repli_cle_google_maps_du_env(client, settings):
    settings.GOOGLE_MAPS_KEY = "cle-de-test"
    html = client.get("/contact/").content.decode()
    assert "Afficher la carte" in html and "cle-de-test" not in html  # la clé n'est servie qu'après le clic
    assert "key=cle-de-test" in client.get("/contact/carte/").content.decode()


def test_S19_valeur_corrompue_en_base_jamais_affichee(client, settings):
    settings.GOOGLE_MAPS_KEY = ""
    Config(email_contact="a@b.cd").save()
    Config.objects.filter(pk=1).update(carte_iframe='<iframe src="https://evil.example/x"></iframe>')
    cache.clear()
    assert "Afficher la carte" not in client.get("/contact/").content.decode()
    assert client.get("/contact/carte/").status_code == 404


def test_S19_politique_de_contenu_limite_les_cadres(client):
    csp = client.get("/contact/")["Content-Security-Policy"]
    assert "frame-src 'self' https://www.google.com" in csp and "script-src" not in csp and "default-src" not in csp


# ---------- administration ----------

@pytest.fixture
def super_user():
    return get_user_model().objects.create_superuser("root", "root@example.invalid", MDP)


def test_S18_admin_inaccessible_a_l_adresse_classique(client):
    assert client.get("/admin/").status_code == 404
    assert client.get("/admin/login/").status_code == 404


def test_S18_gestion_technique_demande_une_connexion(client):
    rep = client.get("/gestion-technique/")
    assert rep.status_code == 302 and "/gestion-technique/login/" in rep["Location"]
    assert client.get("/gestion-technique/reglages/config/").status_code == 302


def test_S18_gestion_technique_noindex_et_sans_lien(client):
    rep = client.get("/gestion-technique/login/")
    assert rep.status_code == 200 and "noindex" in rep["X-Robots-Tag"] and rep["Cache-Control"] == "no-store"
    ln = client.get("/ln/gestion-technique/login/")  # hors i18n_patterns : jamais servi sous un préfixe de langue
    assert ln.status_code == 404 or ln["Location"] == "/gestion-technique/login/"
    for page in ("/", "/contact/", "/sitemap.xml", "/robots.txt"):
        assert "gestion-technique" not in client.get(page).content.decode()


def test_S18_staff_non_super_refuse(client):
    get_user_model().objects.create_user("simple", "s@example.invalid", MDP, is_staff=True)
    rep = client.post("/gestion-technique/login/", {"username": "simple", "password": MDP, "next": "/gestion-technique/"})
    assert rep.status_code == 200 and "_auth_user_id" not in client.session
    assert client.get("/gestion-technique/").status_code == 302


def test_S18_staff_non_super_deja_connecte_refuse(client):
    u = get_user_model().objects.create_user("simple", "s@example.invalid", MDP, is_staff=True)
    client.force_login(u)
    assert client.get("/gestion-technique/reglages/config/add/").status_code == 302


def test_S18_superutilisateur_modifie_la_config(client, super_user):
    rep = client.post("/gestion-technique/login/", {"username": "root", "password": MDP, "next": "/gestion-technique/"})
    assert rep.status_code == 302
    assert client.session.get_expiry_age() <= 30 * 60
    assert client.get("/gestion-technique/reglages/config/").status_code == 302  # singleton : vers le formulaire
    rep = client.get("/gestion-technique/reglages/config/add/")
    assert rep.status_code == 200 and "noindex" in rep["X-Robots-Tag"]
    rep = client.post("/gestion-technique/reglages/config/add/", {"url": "https://app.example.invalid", "carte_iframe": CODE})
    assert rep.status_code == 302 and Config.objects.get().carte_iframe == SRC
    assert reglages.api_base_url() == "https://app.example.invalid/api/v1/site/"


def test_S18_admin_refuse_une_carte_externe_avec_message(client, super_user):
    client.force_login(super_user)
    rep = client.post("/gestion-technique/reglages/config/add/", {"carte_iframe": '<iframe src="https://evil.example/maps/embed"></iframe>'})
    assert rep.status_code == 200 and "Seule une carte Google Maps est acceptée" in rep.content.decode()
    assert not Config.objects.exists()


def test_S18_limite_d_essais_de_connexion(client, super_user):
    for _ in range(5):
        assert client.post("/gestion-technique/login/", {"username": "root", "password": "faux", "next": "/gestion-technique/"}).status_code == 200
    rep = client.post("/gestion-technique/login/", {"username": "root", "password": MDP, "next": "/gestion-technique/"})
    assert rep.status_code == 429 and "_auth_user_id" not in client.session


def test_S18_cookies_de_session_proteges():
    assert reglages_django.SESSION_COOKIE_HTTPONLY and reglages_django.SESSION_COOKIE_SAMESITE == "Lax"
