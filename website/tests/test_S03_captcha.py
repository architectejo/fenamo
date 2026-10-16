"""S-03 : captcha local (image matricielle, usage unique, expiration, blocage par adresse) et adresse IP du visiteur."""
import base64
import re
import struct
import zlib

import pytest
from django.test import Client, RequestFactory

from services import captcha, limites

from .test_S03_verification import MEMBRE, page


def octets_png(epreuve):
    m = re.search(r'src="data:image/png;base64,([^"]+)"', epreuve["image"])
    assert m, "l'épreuve doit être une image PNG incorporée"
    return base64.b64decode(m.group(1))


def pixels(png):
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    largeur, hauteur = struct.unpack(">II", png[16:24])
    i, idat = 8, b""
    while i < len(png):
        n = struct.unpack(">I", png[i:i + 4])[0]
        if png[i + 4:i + 8] == b"IDAT":
            idat += png[i + 8:i + 8 + n]
        i += 12 + n
    return largeur, hauteur, zlib.decompress(idat)


# ---------- Image ----------

def test_captcha_image_matricielle_legere_sans_coordonnees():
    e = captcha.nouveau("1.1.1.1")
    html = str(e["image"])
    png = octets_png(e)
    largeur, hauteur, brut = pixels(png)
    assert (largeur, hauteur) == (captcha.LARGEUR, captcha.HAUTEUR) and len(brut) == (largeur + 1) * hauteur
    assert len(png) < 12_000  # léger en 3G
    # ni tracé vectoriel, ni texte, ni coordonnée de glyphe, ni la réponse dans la balise
    assert "<svg" not in html and "<path" not in html and "<text" not in html and e["reponse"] not in html
    for trace in captcha.GLYPHES.values():
        assert trace not in html
    # l'image contient de l'encre (caractères) et du fond, pas un aplat
    assert len(set(brut)) > 10
    assert sum(1 for v in brut if v < 128) > 400


def test_captcha_deux_images_de_meme_reponse_different(monkeypatch):
    monkeypatch.setattr("random.SystemRandom.choice", lambda self, seq: seq[0])
    a, b = captcha.nouveau("1.1.1.2"), captcha.nouveau("1.1.1.2")
    assert a["reponse"] == b["reponse"] and octets_png(a) != octets_png(b)


def test_captcha_le_jeton_ne_contient_pas_la_reponse():
    e = captcha.nouveau("1.1.1.3")
    assert e["reponse"] not in e["jeton"]
    assert base64.urlsafe_b64encode(e["reponse"].encode()).decode().strip("=") not in e["jeton"]


# ---------- Usage unique et expiration ----------

def test_captcha_usage_unique_meme_si_faux():
    e = captcha.nouveau("2.2.2.1")
    assert captcha.verifier(e["jeton"], e["reponse"].lower(), "2.2.2.1") is True
    assert captcha.verifier(e["jeton"], e["reponse"], "2.2.2.1") is False  # rejoué
    f = captcha.nouveau("2.2.2.1")
    assert captcha.verifier(f["jeton"], "XXXXXX", "2.2.2.1") is False
    assert captcha.verifier(f["jeton"], f["reponse"], "2.2.2.1") is False  # une erreur brûle le jeton


def test_captcha_expiration_courte(monkeypatch):
    assert captcha.VALIDITE <= 300
    e = captcha.nouveau("2.2.2.2")
    monkeypatch.setattr(captcha, "VALIDITE", -1)
    assert captcha.verifier(e["jeton"], e["reponse"], "2.2.2.2") is False


def test_captcha_jeton_falsifie_ou_vide():
    assert captcha.verifier("forge:forge", "ABCDEF", "2.2.2.3") is False
    assert captcha.verifier("", "", "2.2.2.3") is False


# ---------- Blocage ----------

def test_captcha_blocage_apres_trop_de_reponses_fausses(settings):
    settings.CAPTCHA_MAX_ECHECS = 3
    ip = "3.3.3.1"
    for _ in range(2):
        e = captcha.nouveau(ip)
        assert captcha.verifier(e["jeton"], "XXXXXX", ip) is False
    e = captcha.nouveau(ip)
    with pytest.raises(captcha.CaptchaBloque) as exc:
        captcha.verifier(e["jeton"], "XXXXXX", ip)
    assert 0 < exc.value.attente <= settings.CAPTCHA_BLOCAGE
    # bloquée : plus d'image, plus de vérification, même juste
    with pytest.raises(captcha.CaptchaBloque):
        captcha.nouveau(ip)
    with pytest.raises(captcha.CaptchaBloque):
        captcha.verifier(e["jeton"], e["reponse"], ip)
    assert captcha.attente_blocage(ip)
    # une autre adresse n'est pas touchée
    autre = captcha.nouveau("3.3.3.2")
    assert captcha.verifier(autre["jeton"], autre["reponse"], "3.3.3.2") is True


def test_captcha_blocage_apres_trop_d_images_demandees(settings):
    settings.CAPTCHA_MAX_DEMANDES = 3
    ip = "3.3.3.3"
    for _ in range(3):
        captcha.nouveau(ip)
    with pytest.raises(captcha.CaptchaBloque):
        captcha.nouveau(ip)
    assert captcha.attente_blocage(ip)


def test_captcha_blocage_leve_apres_la_duree(settings, monkeypatch):
    settings.CAPTCHA_MAX_DEMANDES = 1
    ip = "3.3.3.4"
    captcha.nouveau(ip)
    with pytest.raises(captcha.CaptchaBloque):
        captcha.nouveau(ip)
    futur = limites.maintenant() + settings.CAPTCHA_BLOCAGE + 1
    monkeypatch.setattr(limites, "maintenant", lambda: futur)
    assert captcha.attente_blocage(ip) is None


def test_S03_page_bloquee_apres_echecs_repetes(api, settings):
    settings.VERIFICATION_LIMITE_IP = 1
    settings.CAPTCHA_MAX_ECHECS = 2
    c = Client()
    c.get(MEMBRE)
    rep = c.get(MEMBRE)
    for _ in range(2):
        jeton = re.search(r'name="captcha_jeton" value="([^"]+)"', rep.content.decode()).group(1)
        rep = c.post("/verifier/", {"numero": "MBR0000123", "captcha_jeton": jeton, "captcha": "XXXXXX"})
    html = page(rep)
    assert rep.status_code == 429 and "Trop d'essais depuis votre connexion" in html and 'class="captcha"' not in html
    assert int(rep["Retry-After"]) > 0 and "Carte valide" not in html
    assert 'class="captcha"' not in page(c.get(MEMBRE))  # toujours bloquée
    assert "Carte valide" in page(Client(REMOTE_ADDR="9.9.9.9").get(MEMBRE))


# ---------- Adresse IP du visiteur ----------

def meta(**kw):
    return RequestFactory().get("/", **kw).META


def test_ip_par_defaut_remote_addr_seul_en_tete_forge_ignore(settings):
    settings.CONTACT_PROXY_COUNT = 0
    m = meta(REMOTE_ADDR="198.51.100.7", HTTP_X_FORWARDED_FOR="6.6.6.6")
    assert limites.ip_client(m) == "198.51.100.7"


def test_ip_derriere_un_proxy_lit_la_plus_a_droite(settings):
    settings.CONTACT_PROXY_COUNT = 1
    settings.CONTACT_IP_HEADER = "HTTP_X_FORWARDED_FOR"
    # le visiteur a écrit « 6.6.6.6 » ; le proxy de confiance a ajouté l'adresse réelle à droite
    m = meta(REMOTE_ADDR="10.0.0.1", HTTP_X_FORWARDED_FOR="6.6.6.6, 203.0.113.9")
    assert limites.ip_client(m) == "203.0.113.9"


def test_ip_deux_proxys_de_confiance(settings):
    settings.CONTACT_PROXY_COUNT = 2
    m = meta(REMOTE_ADDR="10.0.0.2", HTTP_X_FORWARDED_FOR="6.6.6.6, 203.0.113.9, 10.0.0.1")
    assert limites.ip_client(m) == "203.0.113.9"


def test_ip_en_tete_trop_court_ou_invalide_retombe_sur_remote_addr(settings):
    settings.CONTACT_PROXY_COUNT = 2
    assert limites.ip_client(meta(REMOTE_ADDR="10.0.0.2", HTTP_X_FORWARDED_FOR="6.6.6.6")) == "10.0.0.2"
    settings.CONTACT_PROXY_COUNT = 1
    assert limites.ip_client(meta(REMOTE_ADDR="10.0.0.2", HTTP_X_FORWARDED_FOR="pas-une-ip")) == "10.0.0.2"
    assert limites.ip_client(meta(REMOTE_ADDR="10.0.0.2")) == "10.0.0.2"


def test_limite_non_contournable_par_en_tete_forge(api, settings):
    """Un visiteur qui change son X-Forwarded-For ne change pas d'adresse (réglage par défaut)."""
    settings.VERIFICATION_LIMITE_IP = 1
    a = Client(HTTP_X_FORWARDED_FOR="1.1.1.1")
    b = Client(HTTP_X_FORWARDED_FOR="2.2.2.2")
    assert "Carte valide" in page(a.get(MEMBRE))
    assert 'class="captcha"' in page(b.get(MEMBRE))  # même REMOTE_ADDR : même compteur


def test_contact_passe_par_limites_compter(settings, monkeypatch):
    from services import contact
    appels = []
    vrai = limites.compter

    def espion(ip, usage, fenetre):
        appels.append((ip, usage, fenetre))
        return vrai(ip, usage, fenetre)

    monkeypatch.setattr(limites, "compter", espion)
    contact.attente_ip("4.4.4.4")
    assert appels == [("4.4.4.4", "contact", settings.CONTACT_LIMITE_FENETRE)]
    assert not hasattr(contact, "_cle_ip")
