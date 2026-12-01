"""Aides communes aux tests du pré-enregistrement (S-14 à S-16) : données fictives uniquement."""
import html as _html

from django.core.files.uploadedfile import SimpleUploadedFile

from services import captcha, preinscription

IP = "127.0.0.1"
JPG = b"\xff\xd8\xff\xe0" + b"0" * 300
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 300
PDF = b"%PDF-1.4\n" + b"0" * 300
CODE = "PRE-ABCDE-FGHJK"


def image(nom="photo.jpg", contenu=JPG, type_="image/jpeg"):
    return SimpleUploadedFile(nom, contenu, content_type=type_)


def donnees(**plus):
    """Un formulaire complet et valide, avec un captcha juste (la réponse n'existe que pour les tests)."""
    epreuve = captcha.nouveau(IP)
    base = {
        "coordination": "KZ", "antenne": "AN1", "nom": "Ilunga", "postnom": "Mbuyi", "prenom": "Patience",
        "date_naissance": "12/04/1996", "genre": "F", "telephone": "897 214 563", "mail": "", "qualite": "motard",
        "association": "", "parking": "Rond-point Ngaba", "consentement": "oui", "ouverture": preinscription.jeton_ouverture(),
        "captcha_jeton": epreuve["jeton"], "captcha": epreuve["reponse"], "site_web": "",
    }
    return {**base, **plus}


def deposer(client, **plus):
    return client.post("/preinscription/", donnees(**plus))


def posts(api, chemin="preinscription/"):
    return [a for a in api.appels if a[0] == "POST" and a[1] == chemin]


def suivre(client, code=CODE, telephone="897 214 563", **plus):
    return client.post("/preinscription/suivi/", {"code": code, "telephone": telephone, **plus})


def texte(reponse) -> str:
    """Le HTML de la réponse, entités décodées et espaces insécables en espaces (la typographie française en ajoute)."""
    return _html.unescape(reponse.content.decode()).replace(" ", " ").replace(" ", " ")
