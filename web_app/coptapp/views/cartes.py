"""Aperçu des cartes de membre imprimables (F-27) : GET, lecture seule. Règles dans ``coptapp.services.cartes``."""
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from coptapp.services import cartes as service


def _page_erreur(request, statut):
    """Page d'erreur utilisable, au même code HTTP. Texte unique pour 400 et 404 (rien ne dit quel identifiant pose problème) ;
    texte propre au 403. En-têtes no-store et noindex dans tous les cas.
    Le drapeau ``data-cartes-purger`` fait effacer la sélection mémorisée par fenamo.js."""
    reponse = render(request, 'coptapp/cartes/apercu_erreur.html', {'refus': statut == 403}, status=statut)
    reponse['Cache-Control'] = 'private, no-store'
    reponse['X-Robots-Tag'] = 'noindex, nofollow'
    return reponse


@require_GET
@never_cache
def apercu(request):
    """``GET /membres/cartes/apercu/?m=MBR…&m=…`` : 8 identifiants au plus.

    403 sans le rôle VN, PR ou SU ; 400 si la sélection est vide, dépasse 8, répète un membre ou contient un membre dont la carte est
    indisponible ; 404 identique pour un identifiant inconnu ou hors périmètre ; 503 si segno manque.
    Contexte : ``cartes`` (liste de dicts, voir ``service._carte``), ``nombre``, ``emplacements_libres``, ``plafond``,
    ``sans_photo`` (noms des membres sans photo). Chaque aperçu généré est journalisé (F-70). En-têtes : no-store, private, noindex."""
    try:
        cartes = service.preparer(request.user, request.GET.getlist('m'))
    except PermissionDenied:
        return _page_erreur(request, 403)
    except service.SelectionInvalide:
        return _page_erreur(request, 400)
    except Http404:
        return _page_erreur(request, 404)
    except service.QrIndisponible as erreur:
        return HttpResponse(str(erreur), status=503, content_type='text/plain; charset=utf-8')
    service.journaliser_impression(request.user, cartes)
    reponse = render(request, 'coptapp/cartes/apercu.html', {
        'cartes': cartes, 'nombre': len(cartes), 'plafond': service.PLAFOND,
        'emplacements_libres': service.PLAFOND - len(cartes),
        'sans_photo': [c['nom'] for c in cartes if not c['photo']],
    })
    reponse['Cache-Control'] = 'private, no-store'
    reponse['X-Robots-Tag'] = 'noindex, nofollow'
    return reponse
