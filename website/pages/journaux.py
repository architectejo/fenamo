"""Filtre de journalisation : le jeton de désinscription (S-17) ne doit figurer dans aucun journal."""
import logging
import re

MOTIF = re.compile(r"(/lettre/desinscription/)[^/\s'\"?]+")


def _masquer(valeur):
    return MOTIF.sub(r"\1…", valeur) if isinstance(valeur, str) else valeur


class MasquerJetonDesinscription(logging.Filter):
    """Remplace /lettre/desinscription/<jeton>/ par /lettre/desinscription/…/ dans le message et ses arguments
    (django.request : 403, 404, 500 ; django.security.csrf : refus CSRF)."""

    def filter(self, record):
        record.msg = _masquer(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(_masquer(a) for a in record.args)
        elif isinstance(record.args, dict):
            record.args = {k: _masquer(v) for k, v in record.args.items()}
        return True
