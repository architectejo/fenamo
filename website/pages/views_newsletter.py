"""Lettre d'information (S-17), collecte seulement : vues minces, tout se décide dans `services/newsletter.py`.

- `/lettre/` : inscription (POST, CSRF). HTMX remplace le bloc du formulaire (toujours servi en 200, htmx n'échange pas un
  4xx) ; sans JavaScript, la page complète porte le vrai code d'état.
- `/lettre/desinscription/<jeton>/` : GET = un bouton seulement ; l'action est un POST (CSRF) qui appelle l'API.
  Pages `noindex`, jamais mises en cache. Le jeton est dans l'adresse : `Referrer-Policy: same-origin` (rien ne part vers
  un autre site ; `no-referrer` ferait envoyer `Origin: null` au POST et le contrôle CSRF de Django le refuserait), et la
  réponse est marquée « déjà journalisée » pour que `django.request` n'écrive pas l'adresse (donc le jeton) dans les journaux
  d'un 4xx ou 5xx. Le jeton n'est jamais journalisé par le site.
"""
from django.shortcuts import render
from django.utils.cache import patch_vary_headers
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_http_methods

from services import limites
from services import newsletter as service

from .views import _page


def _htmx(request) -> bool:
    return bool(request.headers.get("HX-Request")) and not request.headers.get("HX-History-Restore-Request")


def _finir(reponse, attente=None, politique="same-origin"):
    reponse["Cache-Control"] = "no-store"
    reponse["Referrer-Policy"] = politique
    if attente:
        reponse["Retry-After"] = str(attente)
    patch_vary_headers(reponse, ["HX-Request"])
    return reponse


@require_http_methods(["GET", "HEAD", "POST"])
def lettre(request):
    ip = limites.ip_client(request.META)
    if request.method == "POST":
        etat = service.traiter(request.POST, ip)
    else:
        etat = service.afficher(request.GET.get("source"))
    if _htmx(request):
        reponse = render(request, "partials/_lettre_formulaire.html", {"etat": etat})
    else:
        reponse = _page(
            request, "pages/lettre.html", {"etat": etat},
            _("Lettre d'information"),
            _("Recevoir les actualités de la FENAMO-RDC par e-mail."),
            noindex=True,
        )
        reponse.status_code = etat.status if request.method == "POST" else 200
    return _finir(reponse, etat.attente)


@require_GET
def lettre_captcha(request):
    """Fragment « Autre image »."""
    etat = service.nouvelle_epreuve(limites.ip_client(request.META))
    reponse = render(request, "partials/_lettre_captcha.html", {"etat": etat})
    return _finir(reponse)


@require_http_methods(["GET", "HEAD", "POST"])
def desinscription(request, jeton):
    if request.method == "POST":
        etat = service.desinscrire(jeton, limites.ip_client(request.META))
    else:
        etat = service.afficher_desinscription(jeton)
    reponse = _page(
        request, "pages/lettre_desinscription.html", {"etat": etat, "jeton": jeton if etat.cas in ("bouton", "indisponible") else ""},
        _("Se désinscrire de la lettre d'information"),
        _("Se désinscrire de la lettre d'information de la FENAMO-RDC."),
        noindex=True,
    )
    reponse.status_code = etat.status
    reponse._has_been_logged = True  # django.request n'écrit pas l'adresse (jeton) dans les journaux
    return _finir(reponse, etat.attente)
