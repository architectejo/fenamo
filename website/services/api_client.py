"""Unique point d'appel à l'API de l'application web (/api/v1/site/).

Aucun autre module du site ne doit importer `requests` ni appeler l'API.
Ce module gère : la clé du site, le délai maximal (5 s), le cache par point
d'accès, la copie de secours du mode dégradé (S-12) et les erreurs.

Les fonctions par point d'accès (config, articles, comité…) sont dans
`services/site_api.py`, au-dessus de `get` ; la vérification et les dépôts
(lot 3) passeront par `get` sans cache et `post`.

Verrou F-07 : un 503 dont le corps JSON porte `statut == "suspendu"` n'est pas
une panne. Il lève `ApiSuspendu`, n'est pas journalisé comme une erreur, ne
renouvelle aucune copie de secours, et l'état est retenu quelques minutes :
pendant ce temps, les appels ne partent plus (une seule sonde de
`/api/v1/sante/` par intervalle, pour détecter la fin du verrou).
"""
from __future__ import annotations

import contextvars
import hashlib
import logging
import time
from typing import Any
from urllib.parse import urljoin

import requests
from django.conf import settings
from django.core.cache import cache

from . import reglages

logger = logging.getLogger(__name__)

_FRESH = "api:fresh:"
_STALE = "api:stale:"
_VERSION = "api:version"
_VERSION_SECOURS = "api:version_secours"  # change quand on vide les copies de secours
_ETAT = "api:etat"  # verrou F-07 connu : {"message", "sonde"}
_DUREE_ETAT = 10 * 60  # le message du super-utilisateur est ré-appris au plus tard après ce délai
_PANNE = "api:panne"  # panne constatée : les lectures suivantes n'attendent pas 5 s de plus chacune
_DUREE_PANNE = 15

# Suivi de la requête en cours (rempli par le middleware, lu par le contexte des gabarits)
_suivi: contextvars.ContextVar = contextvars.ContextVar("api_suivi", default=None)


def demarrer_suivi() -> None:
    """Appelé au début de chaque requête HTTP : réinitialise ce que la page doit signaler."""
    _suivi.set({"degrade": False, "copie_le": None, "suspendu": False, "panne": False, "statique": False})


def suivi() -> dict:
    """État de la requête : contenu venant d'une copie (degrade, copie_le), verrou (suspendu), panne sans copie."""
    return _suivi.get() or {"degrade": False, "copie_le": None, "suspendu": False, "panne": False, "statique": False}


def noter(**infos) -> None:
    """Signale à la page en cours (copie servie, verrou, panne, mode exemple)."""
    etat = _suivi.get()
    if etat is None:
        return
    if infos.get("copie_le"):
        ancienne = etat["copie_le"]
        etat["copie_le"] = infos["copie_le"] if ancienne is None else min(ancienne, infos["copie_le"])
    for cle in ("degrade", "suspendu", "panne", "statique"):
        if infos.get(cle):
            etat[cle] = True


def _version() -> int:
    """Numéro de version des copies fraîches ; purger_cache() l'incrémente."""
    return cache.get(_VERSION, 0)


class ApiIndisponible(Exception):
    """L'API ne répond pas (réseau, délai dépassé, erreur serveur) et aucune copie en cache."""


class ApiSuspendu(Exception):
    """L'application web est verrouillée (F-07) ; `message` est le texte du super-utilisateur (brut, à échapper)."""

    def __init__(self, message: str = ""):
        super().__init__("Application suspendue (F-07)")
        self.message = message


class ApiInactif(Exception):
    """Les données réelles sont désactivées dans webapp : 403 {"statut": "inactif"} (le site sert alors le jeu d'exemple)."""


class ApiErreur(Exception):
    """L'API a répondu par une erreur applicative (4xx, ou 502/503 portant un `statut` du contrat de paiement) ;
    `champs` porte le corps JSON (erreurs de validation par champ, ou {"statut": …, "detail": …})."""

    def __init__(self, status: int, champs: dict | None = None, detail: str = "", retry_after: int | None = None):
        super().__init__(detail or f"Erreur API {status}")
        self.status = status
        self.champs = champs or {}
        self.retry_after = retry_after  # secondes (en-tête Retry-After d'un 429), sinon None


class Reponse:
    """Résultat d'une lecture : `donnees`, et `degrade=True` si c'est une copie périmée (S-12).

    `copie_le` : instant (secondes Unix) où la copie servie avait été lue ; `suspendu` : la copie est servie
    parce que l'application est verrouillée (et non en panne).
    """

    def __init__(self, donnees: Any, degrade: bool = False, copie_le: float | None = None, suspendu: bool = False):
        self.donnees = donnees
        self.degrade = degrade
        self.copie_le = copie_le
        self.suspendu = suspendu


def _masquer(chemin: str) -> str:
    """Chemin sans valeur saisie ni jeton pour le journal : verifier/membre/MBR…/ ou verifier/membre/KN-E/0000123/ -> verifier/membre/… (tous les segments saisis), paiement/PAY-…/ -> paiement/…."""
    morceaux = chemin.strip("/").split("/")
    if morceaux[0] == "verifier" and len(morceaux) > 2:
        return "/".join(morceaux[:2]) + "/…"
    if morceaux[0] == "paiement" and len(morceaux) > 1:
        return "paiement/…"
    if morceaux[0] == "preinscription" and len(morceaux) > 1 and morceaux[1] in ("suivi", "annuler", "reporter"):
        return "preinscription/…"  # code de suivi et téléphone voyagent dans le corps : le journal n'en garde ni le message d'erreur ni la valeur
    if morceaux[0] == "newsletter":
        return "newsletter/…"  # adresse e-mail et jeton de désinscription voyagent dans le corps : jamais dans le journal
    return chemin


def _url(chemin: str) -> str:
    return reglages.api_base_url().rstrip("/") + "/" + chemin.lstrip("/")


def url_sante() -> str:
    """Adresse de la sonde : API_SANTE_URL, sinon `sante/` voisin de `site/` dans API_BASE_URL."""
    if getattr(settings, "API_SANTE_URL", ""):
        return settings.API_SANTE_URL
    base = reglages.api_base_url().rstrip("/") + "/"
    return urljoin(base, "../sante/")


def _headers() -> dict:
    return {"X-Site-Key": settings.SITE_API_KEY, "Accept": "application/json"}


def _lire_sante() -> str:
    """'ok', 'suspendu' ou 'panne' d'après /api/v1/sante/ (200 même verrouillée, voir erreurs.md)."""
    try:
        rep = requests.get(
            url_sante(), headers={"Accept": "application/json"}, timeout=reglages.delai_api(), allow_redirects=False
        )
        corps = rep.json() if rep.status_code == 200 else {}
    except (requests.RequestException, ValueError) as exc:
        logger.info("Sonde de santé sans réponse : %s", exc)
        return "panne"
    statut = corps.get("statut") if isinstance(corps, dict) else None
    return statut if statut in ("ok", "suspendu") else "panne"


def _marquer_suspendu(message: str) -> None:
    cache.set(_ETAT, {"message": message, "sonde": time.time()}, _DUREE_ETAT)


def verrou_connu() -> dict | None:
    """Verrou F-07 retenu, sinon None. Au plus une sonde de santé par API_SANTE_INTERVALLE ; fin du verrou : état effacé."""
    etat = cache.get(_ETAT)
    if not etat:
        return None
    if time.time() - etat["sonde"] >= settings.API_SANTE_INTERVALLE:
        etat["sonde"] = time.time()  # posé avant l'appel : les requêtes suivantes ne sondent pas en même temps
        cache.set(_ETAT, etat, _DUREE_ETAT)
        if _lire_sante() == "ok":
            cache.delete(_ETAT)
            return None
    return etat


_DERNIER_MODE = "api:dernier_mode"  # dernier état connu : "reel" ou "statique" (jamais purgé : garde-fou)


def retenir_mode(mode: str) -> None:
    if mode == "statique":
        vider_copies_de_secours()  # le site apprend que l'API est en mode exemple : aucune copie réelle ne doit survivre
    cache.set(_DERNIER_MODE, mode, settings.CACHE_STALE_TTL)


_FORCE_STATIQUE = "api:force_statique"  # 403 « inactif » reçu : état retenu 60 s, vidé par la purge


def forcer_statique() -> None:
    cache.set(_FORCE_STATIQUE, 1, 60)


def statique_force() -> bool:
    return bool(cache.get(_FORCE_STATIQUE))


def dernier_mode() -> str | None:
    return cache.get(_DERNIER_MODE)


def etat_service() -> str:
    """'suspendu' si le verrou F-07 est connu, sinon 'ok' (une panne ne se retient pas : chaque appel retente)."""
    return "suspendu" if verrou_connu() else "ok"


def message_verrou() -> str:
    etat = cache.get(_ETAT)
    return etat["message"] if etat else ""


def _cle(chemin: str, params: dict | None, langue: str | None) -> str:
    """Clé de cache stable et sans caractère interdit (la requête de recherche est libre) : empreinte courte."""
    items = sorted((params or {}).items())
    return hashlib.sha1(f"{chemin}|{items}|{langue or ''}".encode("utf-8")).hexdigest()


def cle_secours(cle: str) -> str:
    return f"{_STALE}v{cache.get(_VERSION_SECOURS, 0)}:{cle}"


def vider_copies_de_secours() -> None:
    """Rend illisibles toutes les copies de secours (version de clé changée) : plus aucune donnée réelle ne peut être resservie."""
    cache.set(_VERSION_SECOURS, time.time_ns(), None)


def _cle_fraiche(cle: str, version: int) -> str:
    return f"{_FRESH}v{version}:{cle}"


def _requete(methode: str, chemin: str, lecture: bool = False, delai: float | None = None, entetes: dict | None = None, **kw) -> requests.Response:
    etat = verrou_connu()
    if etat:
        # Verrou connu : aucun appel de données, seulement la sonde de santé à intervalle limité.
        noter(suspendu=True)
        raise ApiSuspendu(etat["message"])
    if lecture and cache.get(_PANNE):
        raise ApiIndisponible("Panne constatée il y a moins de quelques secondes")
    try:
        rep = requests.request(
            methode,
            _url(chemin),
            headers={**_headers(), **(entetes or {})},
            timeout=delai or reglages.delai_api(),
            allow_redirects=False,
            **kw,
        )
    except requests.RequestException as exc:
        # Le message d'une exception réseau contient l'adresse demandée : pour une vérification, seul le type est journalisé
        logger.warning("API injoignable (%s %s) : %s", methode, _masquer(chemin), exc if _masquer(chemin) == chemin else type(exc).__name__)
        cache.set(_PANNE, 1, _DUREE_PANNE)
        raise ApiIndisponible(str(exc)) from exc
    if 300 <= rep.status_code < 400:
        # Redirections refusées : l'adresse de l'API est mal configurée.
        logger.warning("API : redirection %s refusée (%s %s)", rep.status_code, methode, _masquer(chemin))
        raise ApiIndisponible(f"Redirection HTTP {rep.status_code}")
    if rep.status_code == 503:
        try:
            corps = rep.json()
        except ValueError:
            corps = None
        if isinstance(corps, dict) and corps.get("statut") == "suspendu":
            message = corps.get("message")
            message = message if isinstance(message, str) else ""
            logger.info("API verrouillée (F-07) : %s %s", methode, _masquer(chemin))  # un verrou n'est pas une erreur
            _marquer_suspendu(message)
            noter(suspendu=True)
            raise ApiSuspendu(message)
    if rep.status_code in (502, 503) and not lecture:
        # Paiement (S-06) : 502 fournisseur_indisponible et 503 indisponible (frais non fixés) sont des réponses du
        # contrat, pas une panne de l'API : le reste du site ne passe pas en mode dégradé à cause d'eux.
        try:
            corps_statut = rep.json()
        except ValueError:
            corps_statut = None
        if isinstance(corps_statut, dict) and corps_statut.get("statut") in ("fournisseur_indisponible", "indisponible"):
            logger.warning("API : %s %s (%s)", corps_statut["statut"], methode, _masquer(chemin))
            raise ApiErreur(rep.status_code, corps_statut)
    if rep.status_code >= 500:
        logger.warning("API en erreur %s (%s %s)", rep.status_code, methode, _masquer(chemin))
        cache.set(_PANNE, 1, _DUREE_PANNE)
        raise ApiIndisponible(f"HTTP {rep.status_code}")
    if rep.status_code == 403:
        try:
            corps403 = rep.json()
        except ValueError:
            corps403 = None
        if isinstance(corps403, dict) and corps403.get("statut") == "inactif":
            logger.info("API : données réelles désactivées (%s %s)", methode, _masquer(chemin))
            raise ApiInactif()
    if lecture and rep.status_code in (401, 403, 429):
        # Clé refusée ou limite de débit : pour une lecture, c'est une indisponibilité (copie de secours, pas de page cassée).
        logger.warning("API : lecture refusée %s (%s %s)", rep.status_code, methode, _masquer(chemin))
        raise ApiIndisponible(f"HTTP {rep.status_code}")
    if rep.status_code >= 400:
        try:
            corps = rep.json()
        except ValueError:
            corps = {}
        attente = str(rep.headers.get("Retry-After", "")).strip() if getattr(rep, "headers", None) else ""
        raise ApiErreur(
            rep.status_code,
            corps if isinstance(corps, dict) else {},
            retry_after=int(attente) if attente.isdigit() else None,
        )
    return rep


def get(
    chemin: str,
    params: dict | None = None,
    ttl: str | int | None = None,
    langue: str | None = None,
) -> Reponse:
    """Lecture. `ttl` : clé de settings.CACHE_TTL, ou secondes ; None = aucun cache.

    Avec cache : copie fraîche si présente ; sinon appel ; si l'appel échoue (panne ou verrou F-07),
    dernière copie connue (`degrade=True`), servie sans être renouvelée ; sinon ApiIndisponible ou ApiSuspendu.
    """
    duree = reglages.cache_ttl(ttl) if isinstance(ttl, str) else ttl
    cle = _cle(chemin, params, langue)
    version = _version()
    if duree:
        frais = cache.get(_cle_fraiche(cle, version))
        if frais is not None:
            return Reponse(frais)
    try:
        params_url = dict(params or {})
        if langue:
            params_url["lang"] = langue
        donnees = _requete("GET", chemin, lecture=True, params=params_url).json()
    except (ApiIndisponible, ApiSuspendu, ValueError) as exc:
        if duree:
            ancien = cache.get(cle_secours(cle))
            if ancien is not None:
                suspendu = isinstance(exc, ApiSuspendu)
                noter(degrade=True, copie_le=ancien["t"], suspendu=suspendu)
                logger.info("Copie servie (%s), suspendu=%s", _masquer(chemin), suspendu)
                return Reponse(ancien["d"], degrade=True, copie_le=ancien["t"], suspendu=suspendu)
        if isinstance(exc, ApiSuspendu):
            raise
        noter(panne=True)
        if isinstance(exc, ApiIndisponible):
            raise
        raise ApiIndisponible("Réponse illisible") from exc
    if duree:
        cache.set(_cle_fraiche(cle, version), donnees, duree)
        cache.set(cle_secours(cle), {"d": donnees, "t": time.time()}, settings.CACHE_STALE_TTL)
    return Reponse(donnees)


def post(chemin: str, donnees: dict | None = None, fichiers: dict | None = None, delai: float | None = None, entetes: dict | None = None) -> Any:
    """Dépôt (contact, adhésion, paiement) : jamais de cache, jamais de repli.

    `fichiers` : pièces jointes {champ: (nom, flux, type)} envoyées en multipart. `delai` : délai propre à l'appel
    (l'envoi des pièces de l'adhésion demande plus que les 5 s des lectures), sinon API_TIMEOUT.
    """
    rep = _requete("POST", chemin, data=donnees or {}, files=fichiers, delai=delai, entetes=entetes)
    try:
        return rep.json()
    except ValueError as exc:
        raise ApiIndisponible("Réponse illisible") from exc


def purger_cache() -> None:
    """Invalide les copies fraîches (adresse de purge sécurisée : `pages.views.purge`).

    Les copies de secours et les compteurs ne sont pas touchés (sauf en mode exemple : elles sont alors vidées) : le
    mode dégradé (S-12) reste disponible si l'API tombe juste après la purge.
    """
    # Horodatage (jamais d'expiration) : cache.incr() réappliquerait un délai par défaut.
    cache.set(_VERSION, max(time.time_ns(), _version() + 1), None)
    cache.delete(_PANNE)
    if dernier_mode() == "statique":
        vider_copies_de_secours()  # mode exemple : rien de réel ne reste en secours (hors mode exemple, S-12 garde ses copies)
    cache.delete(_FORCE_STATIQUE)  # la purge vide aussi l'état du mode : la config est relue
