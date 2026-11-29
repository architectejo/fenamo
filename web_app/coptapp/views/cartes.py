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
    """``GET /membres/cartes/apercu/?m=KN-E/0000123&m=…`` (mode ``plusieurs``, défaut : 8 identifiants au plus, sans doublon) ou
    ``GET /membres/cartes/apercu/?mode=repete&m=KN-E/0000123`` (un seul membre, 8 exemplaires).

    403 sans le rôle VN, PR ou SU ; 400 si le mode est inconnu, si la sélection est vide, dépasse 8, répète un membre, compte plus d'un
    membre en mode ``repete`` ou contient un membre dont la carte est indisponible ; 404 identique pour un identifiant inconnu ou hors
    périmètre ; 503 si segno manque.
    Contexte : ``cartes`` (liste de dicts, voir ``service._carte`` ; plus de clé ``logo_association``), ``mode`` (``plusieurs`` ou
    ``repete``), ``nombre``, ``emplacements_libres``, ``plafond``, ``sans_photo`` (noms des membres sans photo, sans répétition).
    Chaque aperçu généré est journalisé (F-70 : mode, nombre, identifiants). En-têtes : no-store, private, noindex."""
    mode = request.GET.get('mode') or service.MODE_PLUSIEURS
    try:
        cartes = service.preparer(request.user, request.GET.getlist('m'), mode)
    except PermissionDenied:
        return _page_erreur(request, 403)
    except service.SelectionInvalide:
        return _page_erreur(request, 400)
    except Http404:
        return _page_erreur(request, 404)
    except service.QrIndisponible as erreur:
        return HttpResponse(str(erreur), status=503, content_type='text/plain; charset=utf-8')
    service.journaliser_impression(request.user, cartes, mode)
    reponse = render(request, 'coptapp/cartes/apercu.html', {
        'cartes': cartes, 'mode': mode, 'nombre': len(cartes), 'plafond': service.PLAFOND,
        'emplacements_libres': service.PLAFOND - len(cartes),
        'sans_photo': list(dict.fromkeys(c['nom'] for c in cartes if not c['photo'])),
    })
    reponse['Cache-Control'] = 'private, no-store'
    reponse['X-Robots-Tag'] = 'noindex, nofollow'
    return reponse
