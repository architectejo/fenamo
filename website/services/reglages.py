"""Lecture de la Config du site (S-18) avec un cache court, et repli sur `.env` quand un champ est vide.

Aucun appel à ce module ne doit faire tomber une page : si la base est illisible (migration non faite, fichier verrouillé),
on journalise et on retombe sur les réglages du `.env`.
"""
from __future__ import annotations

import logging

from django.conf import settings
from django.core.cache import cache
from django.db import DatabaseError

logger = logging.getLogger(__name__)

CLE_CACHE = "reglages:valeurs"
DUREE_CACHE = 60  # secondes ; invalidé à l'enregistrement (reglages/signaux.py)
_VIDE = {}


def invalider() -> None:
    cache.delete(CLE_CACHE)


def valeurs() -> dict:
    """Champs de la Config, en types simples ({} si aucune ligne). Lecture en base au plus une fois par DUREE_CACHE."""
    en_cache = cache.get(CLE_CACHE)
    if en_cache is not None:
        return en_cache
    from reglages.models import Config

    try:
        ligne = Config.objects.filter(pk=1).values().first()
    except DatabaseError as exc:
        logger.warning("Config du site illisible, repli sur .env : %s", exc)
        return dict(_VIDE)
    donnees = ligne or {}
    cache.set(CLE_CACHE, donnees, DUREE_CACHE)
    return donnees


def api_base_url() -> str:
    """Base de l'API : adresse de la Config (complétée par /api/v1/site/) sinon API_BASE_URL du .env."""
    from reglages.models import normaliser_adresse_api

    saisie = valeurs().get("url") or ""
    return normaliser_adresse_api(saisie) if saisie else settings.API_BASE_URL


def delai_api() -> float:
    return valeurs().get("delai_api") or settings.API_TIMEOUT


def cache_ttl(nom: str) -> int:
    """Durée de cache d'un point d'accès (clé de settings.CACHE_TTL)."""
    valeur = valeurs().get(f"cache_{nom}")
    return valeur if valeur is not None else settings.CACHE_TTL[nom]


def carte_iframe() -> str:
    """Adresse d'intégration Google Maps retenue (revalidée à chaque lecture), ou vide."""
    from . import carte_google

    return carte_google.src_ou_vide(valeurs().get("carte_iframe") or "")


def surcharger_config_publique(config: dict) -> dict:
    """Coordonnées saisies dans la Config : elles l'emportent sur celles de l'API quand elles sont remplies."""
    v = valeurs()
    if not v:
        return config
    if v.get("email_contact"):
        config["email"] = v["email_contact"]
    if v.get("telephone_contact"):
        config["telephones"] = [{"libelle": "", "numero": v["telephone_contact"]}]
    reseaux = dict(config.get("reseaux") or {})
    for nom in ("facebook", "x", "youtube", "instagram", "linkedin"):
        if v.get(f"lien_{nom}"):
            reseaux[nom] = v[f"lien_{nom}"]
    config["reseaux"] = reseaux
    config["texte_contact"] = v.get("texte_contact") or ""
    return config
