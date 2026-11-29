"""Filtre de journalisation : masque les identifiants et jetons de la vérification publique (F-20, audit F4).

``django.request`` écrit l'adresse demandée (``Not Found: /api/v1/site/verifier/membre/KN-E/0000123/``, ``Too Many Requests: /v/<jeton>/``) :
un identifiant de membre ou un jeton de QR ne doit pas se retrouver dans les journaux du serveur.
"""
import logging
import re

_MOTIFS = (
    (re.compile(r'(/api/v1/site/verifier/(?:membre|engin)/)[^\s?]*'), r'\1***'),
    (re.compile(r'(/v/)[^\s/?]+'), r'\1***'),
)


def masquer_chemins(texte):
    for motif, remplacement in _MOTIFS:
        texte = motif.sub(remplacement, texte)
    return texte


class MasquerVerificationPublique(logging.Filter):
    """Remplace dans le message le segment variable des chemins de vérification publique par ``***``."""

    def filter(self, record):
        message = record.getMessage()
        masque = masquer_chemins(message)
        if masque != message:
            record.msg, record.args = masque, ()
        return True
