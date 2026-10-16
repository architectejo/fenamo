"""Adhésion (S-04), suivi (S-05) et paiement des frais (S-06) : vues minces, tout se décide dans `services/`.

Aucune de ces pages n'est mise en cache (le formulaire porte la session, le jeton CSRF et le jeton d'ouverture).
Un fragment HTMX est toujours servi en 200 (htmx n'échange pas le contenu d'une réponse 4xx/5xx) ; la page complète
porte le vrai code d'état. Les pages de suivi et de paiement sont `noindex` ; jamais de référence dans une adresse de
suivi ; jamais de modification en GET.
"""
from types import SimpleNamespace

from django.conf import settings
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils.cache import patch_vary_headers
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from services import adhesion as adhesion_service
from services import limites, paiement as paiement_service, site_api, suivi as suivi_service

from .views import _page


def _htmx(request) -> bool:
    return bool(request.headers.get("HX-Request")) and not request.headers.get("HX-History-Restore-Request")


def _finir(reponse, etat=None):
    reponse["Cache-Control"] = "no-store"
    if etat is not None and getattr(etat, "attente", None):
        reponse["Retry-After"] = str(etat.attente)
    patch_vary_headers(reponse, ["HX-Request"])
    return reponse


# ---------- Adhésion ----------

@require_http_methods(["GET", "POST"])
def adhesion(request):
    ip = limites.ip_client(request.META)
    if request.method == "POST":
        try:
            taille = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            taille = 0
        if taille > settings.PIECES_TOTAL_MAX + 1024 * 1024:
            etat = adhesion_service.corps_trop_gros(request.session)
        else:
            etat = adhesion_service.traiter(request.session, request.POST, request.FILES, ip)
    else:
        demandee = request.GET.get("etape", "")
        etat = adhesion_service.afficher(request.session, int(demandee) if demandee.isdigit() else None)
    if _htmx(request):
        # Fragment du formulaire seulement, toujours en 200
        reponse = render(request, "partials/_adhesion_formulaire.html", {"etat": etat})
    else:
        reponse = _page(
            request, "pages/adhesion.html", {"etat": etat},
            _("Adhérer à la fédération"),
            _("Conditions d'adhésion d'une association à la FENAMO-RDC (article 9 de la charte), pièces à préparer et formulaire de demande en ligne."),
        )
        # La page d'information (conditions, pièces, frais) reste une page 200 même quand le formulaire est indisponible
        reponse.status_code = etat.status if request.method == "POST" else 200
    return _finir(reponse, etat)


@require_GET
def adhesion_antennes(request):
    """Liste des antennes de la coordination choisie (fragment HTMX, rechargé au changement de coordination)."""
    coordinations = site_api.coordinations() or []
    code = request.GET.get("coordination", "")[:20]
    antennes = next((c["antennes"] for c in coordinations if c["code"] == code), [])
    etat = SimpleNamespace(antennes=antennes, valeurs={"antenne": "", "coordination": code if antennes or any(c["code"] == code for c in coordinations) else ""}, erreurs={})
    return _finir(render(request, "partials/_adhesion_antennes.html", {"etat": etat}))


@require_POST
def adhesion_piece(request, cle):
    """Dépôt d'une seule pièce dès le choix du fichier (barre de progression) : rend la pièce et le total."""
    if cle not in adhesion_service.PIECES:
        raise Http404
    etat = adhesion_service.deposer_une_piece(request.session, cle, request.FILES.get(f"piece_{cle}"), limites.ip_client(request.META))
    if etat.cas != "formulaire":
        reponse = render(request, "partials/_adhesion_formulaire.html", {"etat": etat})
        reponse["HX-Retarget"] = "#adhesion-zone"
        reponse["HX-Reswap"] = "innerHTML"
    else:
        piece = next(p for p in etat.pieces if p["cle"] == cle)
        reponse = render(request, "partials/_adhesion_piece_reponse.html", {"p": piece, "etat": etat})
    return _finir(reponse)


# ---------- Suivi ----------

@require_http_methods(["GET", "POST"])
def suivi(request):
    """Formulaire (GET) ; la référence et l'e-mail ne voyagent qu'en POST, jamais dans l'adresse."""
    if request.method == "POST":
        etat = suivi_service.traiter(request.POST, limites.ip_client(request.META))
    else:
        etat = suivi_service.afficher()
    reponse = _page(
        request, "pages/suivi.html", {"etat": etat},
        _("Suivre une demande d'adhésion"),
        _("État d'une demande d'adhésion à la FENAMO-RDC, à partir de sa référence et de l'e-mail du demandeur."),
        noindex=True,
    )
    reponse.status_code = etat.status if request.method == "POST" else 200
    return _finir(reponse, etat)


# ---------- Paiement ----------

@require_http_methods(["GET", "POST"])
def paiement(request):
    """Formulaire de paiement (GET) ; lancer le paiement (POST) renvoie vers la page d'attente de ce paiement."""
    if request.method == "POST":
        etat = paiement_service.initier(request.POST, limites.ip_client(request.META))
        if etat.cas == "attente" and etat.reference:
            return _finir(HttpResponseRedirect(reverse("pages:paiement-attente", args=[etat.reference])))
    else:
        etat = paiement_service.afficher()
    reponse = _page(
        request, "pages/paiement.html", {"etat": etat},
        _("Payer les frais d'adhésion"),
        _("Paiement par mobile money des frais d'enregistrement et d'adhésion d'une association à la FENAMO-RDC."),
        noindex=True,
    )
    reponse.status_code = etat.status if request.method == "POST" else 200
    return _finir(reponse, etat)


@require_GET
def paiement_attente(request, reference):
    """Page d'un paiement lancé : attente, réussi ou échoué. Le sondage de 10 s revient ici (fragment HTMX) ; la
    confirmation vient de l'API, jamais du navigateur."""
    etat = paiement_service.suivre(reference)
    if _htmx(request):
        reponse = render(request, "partials/_paiement_etat.html", {"etat": etat})
    else:
        reponse = _page(
            request, "pages/paiement_etat.html", {"etat": etat},
            _("Paiement des frais d'adhésion"),
            _("Suivi d'un paiement mobile money des frais d'adhésion à la FENAMO-RDC."),
            noindex=True,
        )
        reponse.status_code = etat.status
    return _finir(reponse, etat)
