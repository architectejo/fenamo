"""Limites par adresse IP du site (S-03, S-04, S-05, S-06) : l'API ne voit que l'adresse du serveur du site, donc ces
limites sont à la charge du site.

- l'adresse lue est `request.META[CONTACT_IP_HEADER]` (réglage déjà utilisé par le contact ; `REMOTE_ADDR` par défaut) ;
- seule une empreinte salée de l'adresse entre dans le cache : jamais l'adresse elle-même ;
- le compteur est atomique : `cache.add` crée la clé avec la durée de la fenêtre, `cache.incr` l'augmente sans lecture
  puis écriture séparées (deux requêtes simultanées ne se perdent pas).
"""
from __future__ import annotations

import hashlib
import time

from django.conf import settings
from django.core.cache import cache


def ip_client(meta) -> str:
    """Adresse IP du visiteur d'après CONTACT_IP_HEADER (jamais plus d'une adresse ; vide si inconnue)."""
    brut = meta.get(settings.CONTACT_IP_HEADER, "") or meta.get("REMOTE_ADDR", "")
    return brut.split(",")[0].strip()[:64]


def empreinte(ip: str, usage: str) -> str:
    return f"limite:{usage}:" + hashlib.sha256(f"{usage}|{ip}|{settings.SECRET_KEY}".encode()).hexdigest()[:32]


def compter(ip: str, usage: str, fenetre: int) -> tuple[int, int]:
    """Ajoute un passage pour (ip, usage) dans la fenêtre fixe de `fenetre` secondes.

    Rend (nombre de passages dans la fenêtre, secondes avant la fin de la fenêtre).
    """
    cle = empreinte(ip, usage)
    cache.add(cle + ":debut", time.time(), fenetre)
    cache.add(cle, 0, fenetre)
    try:
        n = cache.incr(cle)
    except ValueError:  # expiré entre add et incr
        cache.set(cle, 1, fenetre)
        cache.set(cle + ":debut", time.time(), fenetre)
        n = 1
    debut = cache.get(cle + ":debut") or time.time()
    return n, max(1, int(debut + fenetre - time.time()))
