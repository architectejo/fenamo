"""Annuaire des associations membres (S-02) : `/associations/` (recherche pendant la frappe, filtres, pagination)
et `/associations/<slug>/` (fiche). Les données viennent de `services.site_api` (cache d'une heure, jeu d'exemple en
mode exemple, copie de secours en mode dégradé)."""
from urllib.parse import urlencode

from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from django.utils.cache import patch_vary_headers
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET

from services import site_api
from services.api_client import ApiErreur

from .views import _court, _numero_page, _page

PAR_PAGE_ANNUAIRE = 20
PUCES = (None, "fondateur", "cofondateur", "effectif", "sympathisant", "honneur")


def _puces(q, coordination, qualite, comptes):
    """Puces de qualité (article 8) : lien conservant la recherche et la coordination, effectif si l'API a répondu."""
    libelles = {
        None: _("Toutes"), "fondateur": _("Fondateurs"), "cofondateur": _("Co-fondateurs"),
        "effectif": _("Effectifs"), "sympathisant": _("Sympathisants"), "honneur": _("D'honneur"),
    }
    puces = []
    for code in PUCES:
        params = {}
        if q:
            params["q"] = q
        if coordination:
            params["coordination"] = coordination
        if code:
            params["qualite"] = code
        puces.append({
            "libelle": libelles[code],
            "url": reverse("pages:associations") + ("?" + urlencode(params) if params else ""),
            "actif": code == qualite,
            "compte": comptes.get(code or "tout") if comptes else None,
        })
    return puces


@require_GET
def associations(request):
    q = " ".join(request.GET.get("q", "").split())[:100]
    coordination = request.GET.get("coordination", "").strip()[:20]
    qualite = request.GET.get("qualite") if request.GET.get("qualite") in site_api.QUALITES else None
    page = _numero_page(request)
    try:
        liste = site_api.associations(q, coordination or None, qualite, page, PAR_PAGE_ANNUAIRE)
    except ApiErreur:
        raise Http404  # page au-delà de la dernière
    coordinations = site_api.coordinations() or []
    nom_coordination = next((c["nom"] for c in coordinations if c["code"] == coordination), "")
    comptes = site_api.comptes_par_qualite(coordination or None) if liste is not None and len(q) < 2 else None
    contexte = {
        "liste": liste,
        "q": q if len(q) >= 2 else "",
        "q_trop_court": 0 < len(q) < 2,
        "coordination": coordination,
        "nom_coordination": nom_coordination,
        "coordinations": coordinations,
        "qualite": qualite,
        "puces": _puces(q if len(q) >= 2 else "", coordination, qualite, comptes),
        "page": page,
        "indisponible": liste is None,
        "filtre": bool(q) or bool(coordination) or bool(qualite),
    }
    if request.headers.get("HX-Request") and not request.headers.get("HX-History-Restore-Request"):
        reponse = render(request, "partials/_annuaire_resultats.html", contexte)
    else:
        reponse = _page(
            request, "pages/associations.html", contexte,
            _("Associations membres"),
            _("L'annuaire des associations de motocyclistes taximen et de propriétaires d'engins admises dans la FENAMO-RDC, par coordination provinciale."),
        )
    patch_vary_headers(reponse, ["HX-Request"])
    return reponse


@require_GET
def association(request, slug):
    try:
        fiche = site_api.association(slug)
    except ApiErreur:
        raise Http404
    if fiche is None:
        reponse = _page(
            request, "pages/indisponible.html", {},
            _("Page momentanément indisponible"),
            _("Cette fiche ne peut pas être affichée pour le moment."), noindex=True,
        )
        reponse.status_code = 503
        return reponse
    return _page(
        request, "pages/association.html", {"fiche": fiche},
        fiche["nom"],
        _court(_("Association membre de la FENAMO-RDC : sigle, numéro d'acte, qualité, coordination provinciale et ville du siège.")),
    )
