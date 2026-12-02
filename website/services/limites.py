"""Limites par adresse IP du site (S-03, S-04, S-05, S-06) : l'API ne voit que l'adresse du serveur du site, donc ces
limites sont à la charge du site.

- une adresse IPv6 est regroupée par préfixe /64 ;
- l'adresse est `REMOTE_ADDR` tant que `CONTACT_PROXY_COUNT` vaut 0 (défaut). Derrière N proxys de confiance, c'est
  l'adresse située N rangs depuis la DROITE de l'en-tête `CONTACT_IP_HEADER` (ex. `HTTP_X_FORWARDED_FOR`) : chaque proxy
  de confiance ajoute à droite l'adresse qui l'a contacté, donc tout ce qui est à gauche est écrit par le visiteur
  (falsifiable) et n'est jamais lu ; une valeur qui n'est pas une adresse IP est ignorée ;
- seule une empreinte salée de l'adresse entre dans le cache : jamais l'adresse elle-même ;
- le compteur est atomique : `cache.add` crée la clé avec la durée de la fenêtre, `cache.incr` l'augmente sans lecture
  puis écriture séparées (deux requêtes simultanées ne se perdent pas).
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import time

from django.conf import settings
from django.core.cache import cache


def _adresse(brut: str) -> str:
    """Adresse normalisée. Une IPv4 donnée sous forme IPv6 (::ffff:a.b.c.d) redevient IPv4 ; une IPv6 est ramenée à son
    préfixe /64 (une connexion reçoit un /64 entier : sans cela, un visiteur change d'adresse à chaque requête)."""
    try:
        adresse = ipaddress.ip_address(brut.strip())
    except ValueError:
        return ""
    if adresse.version == 6:
        if adresse.ipv4_mapped is not None:
            return str(adresse.ipv4_mapped)
        return str(ipaddress.ip_network(f"{adresse}/64", strict=False).network_address)
    return str(adresse)


def ip_client(meta) -> str:
    """Adresse IP du visiteur (une seule adresse ; vide si inconnue). Voir l'en-tête du module pour la règle."""
    directe = _adresse(meta.get("REMOTE_ADDR", "") or "")
    n = settings.CONTACT_PROXY_COUNT
    if n <= 0:
        return directe
    elements = [e for e in (meta.get(settings.CONTACT_IP_HEADER, "") or "").split(",") if e.strip()]
    if len(elements) < n:
        return directe  # moins d'adresses que de proxys annoncés : l'en-tête ne vient pas de la chaîne de confiance
    return _adresse(elements[-n]) or directe


def visiteur(ip: str) -> str:
    """Empreinte du visiteur transmise à l'API (en-tête X-Visiteur) : HMAC-SHA256 hexadécimal (32 caractères) du préfixe
    de l'adresse (/24 en IPv4, /64 en IPv6), clé dérivée de SECRET_KEY. L'API peut ainsi limiter par visiteur sans
    jamais recevoir d'adresse IP. Vide si l'adresse est inconnue (l'en-tête n'est alors pas envoyé)."""
    try:
        adresse = ipaddress.ip_address(ip)
    except ValueError:
        return ""
    prefixe = ipaddress.ip_network(f"{adresse}/{24 if adresse.version == 4 else 64}", strict=False)
    cle = hashlib.sha256(("x-visiteur|" + settings.SECRET_KEY).encode()).digest()
    return hmac.new(cle, str(prefixe).encode(), hashlib.sha256).hexdigest()[:32]


def maintenant() -> float:
    return time.time()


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


def decompter(ip: str, usage: str) -> None:
    """Rend un passage pris par `compter` (un refus ne consomme pas la limite). Jamais sous zéro ; sans effet si la fenêtre a expiré."""
    cle = empreinte(ip, usage)
    try:
        if cache.decr(cle) < 0:
            cache.set(cle, 0)  # ne devrait pas arriver (deux décomptes pour un passage) : on ne descend pas sous zéro
    except ValueError:
        pass  # la fenêtre a expiré : plus rien à rendre


def lire(ip: str, usage: str, fenetre: int) -> tuple[int, int]:
    """Comme `compter`, sans ajouter de passage : (nombre de passages dans la fenêtre, secondes avant sa fin)."""
    cle = empreinte(ip, usage)
    n = cache.get(cle) or 0
    debut = cache.get(cle + ":debut") or time.time()
    return n, max(1, int(debut + fenetre - time.time()))
