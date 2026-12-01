"""Pré-enregistrement des demandeurs de carte (S-14, S-15, S-16) : vues minces, tout se décide dans `services/preinscription.py`.

Pages `noindex`, jamais mises en cache (ni par le navigateur, ni par un relais), `Referrer-Policy: strict-origin` (le code de
suivi, présent dans le fragment (#) du lien du QR, ne part de toute façon jamais au serveur ni dans un en-tête Referer : seule l'origine est envoyée. `no-referrer`
fait envoyer `Origin: null` par les formulaires et fait refuser leur POST par le contrôle CSRF de Django). Aucune donnée saisie n'est journalisée ni conservée.

Le dépôt est un POST multipart (CSRF) : le navigateur l'envoie en XHR (fragment HTML en retour, en-tête
`X-Requested-With`) ou, sans JavaScript, par un POST classique (page complète). Les images (déjà réduites par le
navigateur) sont lues en mémoire par `pages.middleware.MemoireSeuleParPlafond` : aucun fichier temporaire.
"""
import json

from django.conf import settings
from django.shortcuts import render
from django.utils.cache import patch_vary_headers
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_http_methods

from services import limites
from services import preinscription as service

from .views import _page


def _fragment(request) -> bool:
    return request.headers.get("X-Requested-With") == "XMLHttpRequest"


def _finir(reponse, etat=None):
    reponse["Cache-Control"] = "no-store"
    reponse["Referrer-Policy"] = "strict-origin"
    if etat is not None and getattr(etat, "attente", None):
        reponse["Retry-After"] = str(etat.attente)
    patch_vary_headers(reponse, ["X-Requested-With"])
    return reponse


def _textes_js() -> str:
    """Textes du script de réduction des images (traduits côté serveur) : un seul attribut JSON sur le formulaire."""
    return json.dumps({
        "enCours": _("Réduction de l'image…"), "fait": _("Image réduite, prête à partir"), "brut": _("Ce navigateur ne sait pas réduire l'image. Elle partira telle quelle : l'envoi sera plus long."),
        "format": _("Format non accepté. Choisissez une image JPG ou PNG, ou laissez vide : le bureau la prendra."),
        "lourd": _("Cette image dépasse 2 Mo et ce navigateur ne sait pas la réduire. Choisissez-en une plus légère, ou laissez vide : le bureau la prendra."),
        "avant": _("Avant"), "apres": _("Après"), "taille": _("Taille"), "remplacer": _("Remplacer"), "retirer": _("Retirer"), "annuler": _("Annuler"),
        "autre": _("Choisir une autre image"),
        "total": _("À envoyer avec le formulaire : %s."), "enCoursEnvoi": _("Envoi en cours"),
        "progres": _("%(a)s sur %(b)s. Ne fermez pas la page : en 3G, comptez une demi-minute."),
        "reseau": _("Connexion impossible. Vérifiez votre réseau : votre saisie et vos images sont gardées, vous pouvez renvoyer."),
        "ko": _("Ko"), "mo": _("Mo"),
    }, ensure_ascii=False)


def _contexte_zone(etat) -> dict:
    return {"etat": etat, "textes_js": _textes_js() if etat.cas == "formulaire" else ""}


@require_http_methods(["GET", "POST"])
def preinscription(request):
    """Formulaire (GET) ; dépôt (POST) : rend le formulaire corrigé, un refus ou le rendez-vous obtenu (S-14, S-15 a)."""
    ip = limites.ip_client(request.META)
    if request.method == "POST":
        try:
            taille = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            taille = 0
        etat = service.traiter(request.POST, request.FILES, ip, taille)
    else:
        etat = service.afficher(ip)
    contexte = _contexte_zone(etat)
    if _fragment(request) and request.method == "POST":
        reponse = render(request, "partials/_preins_reponse.html", contexte)
        reponse.status_code = etat.status
        reponse["X-Preins"] = "1"  # le script du navigateur reconnaît ainsi un fragment du site (et non une page d'erreur)
        return _finir(reponse, etat)
    reponse = _page(
        request, "pages/preinscription.html", contexte,
        _("Se pré-enregistrer pour la carte de membre"),
        _("Pré-enregistrement des demandeurs de carte de membre de la FENAMO-RDC : une date et un numéro de passage au bureau de votre antenne."),
        noindex=True,
    )
    reponse.status_code = etat.status if request.method == "POST" else 200  # la page d'information reste une page 200
    return _finir(reponse, etat)


def _etat_lieu(coordination: str = "", antenne: str = ""):
    """État minimal des fragments « antenne » et « date » : la liste vient du cache des antennes ouvertes."""
    antennes, hors = service.lire_antennes()
    etat = service.Etat()
    etat.valeurs = {"coordination": coordination, "antenne": antenne}
    if hors:
        return etat
    etat.antennes = service.antennes_de(antennes, coordination)
    etat.antenne = service.antenne_de(etat.antennes, antenne)
    etat.associations = service.associations_de(etat.antenne["code"]) if etat.antenne else []
    return etat


@require_GET
def preinscription_lieu(request):
    """Fragment HTMX : antennes ouvertes de la coordination choisie (et association remise à zéro)."""
    etat = _etat_lieu(request.GET.get("coordination", "")[:20])
    return _finir(render(request, "partials/_preins_antenne_reponse.html", {"etat": etat}))


@require_GET
def preinscription_antenne(request):
    """Fragment HTMX : prochaine date de l'antenne choisie, adresse du bureau et associations membres de l'antenne."""
    code = request.GET.get("antenne", "")[:20]
    antennes, hors = service.lire_antennes()
    etat = service.Etat()
    etat.valeurs = {"coordination": "", "antenne": code}
    if not hors:
        etat.antenne = service.antenne_de(antennes, code)
        etat.associations = service.associations_de(code) if etat.antenne else []
    return _finir(render(request, "partials/_preins_date_reponse.html", {"etat": etat}))


@require_GET
def preinscription_captcha(request):
    """Fragment HTMX « Autre image » : une épreuve neuve (la précédente est abandonnée)."""
    etat = service.Etat()
    etat.captcha = service.nouveau_captcha(limites.ip_client(request.META))
    return _finir(render(request, "partials/_preins_captcha.html", {"etat": etat}))


@require_http_methods(["GET", "POST"])
def preinscription_suivi(request):
    """Suivi (S-16) : code et téléphone ne voyagent qu'en POST. Le lien du QR de la convocation porte le code dans le fragment
    `#code=` : le navigateur ne l'envoie pas au serveur (aucun journal ne le voit) ; `static/js/suivi-preinscription.js` le lit.
    Un `?code=` éventuel est ignoré."""
    if request.method == "POST":
        etat = service.traiter_suivi(request.POST, limites.ip_client(request.META))
    else:
        etat = service.afficher_suivi()
    reponse = _page(
        request, "pages/preinscription_suivi.html", {"etat": etat},
        _("Suivre un pré-enregistrement"),
        _("État d'un pré-enregistrement pour la carte de membre de la FENAMO-RDC, à partir de son code de suivi et du téléphone donné lors de l'envoi."),
        noindex=True,
    )
    reponse.status_code = etat.status if request.method == "POST" else 200
    return _finir(reponse, etat)


@require_GET
def preinscription_formulaire(request):
    """Formulaire vierge à imprimer (S-15 b) : une page A4, aucun appel à l'API."""
    reponse = _page(
        request, "pages/preinscription_formulaire.html", {"cases_nom": range(22), "confidentialite": settings.SITE_URL + "/confidentialite/"},
        _("Formulaire papier de demande de carte"),
        _("Formulaire de demande de carte de membre de la FENAMO-RDC à imprimer, remplir à la main et apporter au bureau de l'antenne."),
        noindex=True,
    )
    return _finir(reponse)
