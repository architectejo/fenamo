"""Aides communes aux tests de l'adhésion, du suivi et du paiement (lot 3) : données fictives uniquement."""
import re

from django.core.files.uploadedfile import SimpleUploadedFile

PDF = b"%PDF-1.4\n%piece de test fictive\n" + b"0" * 200
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 200
JPG = b"\xff\xd8\xff\xe0" + b"0" * 200

ETAPE1 = {
    "nom": "Association Test",
    "sigle": "AT",
    "type_acte": "f92",
    "num_acte": "F92/TEST/001",
    "ville_siege": "Kinshasa",
    "adresse_siege": "1, avenue Test",
    "coordination": "KIN",
    "antenne": "KIN-GOM",
    "nom_responsable": "Responsable Test",
    "telephone": "812 345 678",
    "mail": "test@exemple.invalid",
}


def fichier(nom="statuts.pdf", contenu=PDF, type_="application/pdf"):
    return SimpleUploadedFile(nom, contenu, content_type=type_)


def etape1(client, **changements):
    return client.post("/adhesion/", {**ETAPE1, "etape": "1", "action": "suivant", **changements})


def etape2(client, statuts=True, agrement=True, paiement=False, action="suivant"):
    donnees = {"etape": "2", "action": action}
    if statuts:
        donnees["piece_statuts"] = fichier("statuts.pdf", PDF)
    if agrement:
        donnees["piece_agrement"] = fichier("agrement.jpg", JPG, "image/jpeg")
    if paiement:
        donnees["piece_paiement"] = fichier("recu.png", PNG, "image/png")
    return client.post("/adhesion/", donnees)


def jusqu_a_l_etape3(client, **changements):
    assert etape1(client, **changements).status_code == 200
    rep = etape2(client)
    assert rep.status_code == 200 and "Relisez la demande" in rep.content.decode()
    return rep


def envoyer(client, **plus):
    return client.post("/adhesion/", {"etape": "3", "action": "envoyer", "charte_acceptee": "oui", **plus})


def parcours_complet(client, **plus):
    jusqu_a_l_etape3(client)
    return envoyer(client, **plus)


def depots(settings):
    dossier = settings.DEPOTS_DIR
    return sorted(p.name for p in dossier.glob("*")) if dossier.exists() else []


def posts(api, chemin=None):
    return [a for a in api.appels if a[0] == "POST" and (chemin is None or a[1] == chemin)]
