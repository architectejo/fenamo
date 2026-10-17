"""Tableau de bord. Les indicateurs par périmètre définitif arrivent avec le sous-lot 2e (F-16, F-51)."""
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils.cache import add_never_cache_headers
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_GET

from compte.permissions import membres_lecture_requise
from coptapp.services.serie_circuit import PERIODES, PeriodeInvalide, serie
from coptapp.services.tableau_bord import indicateurs_tableau_bord

PERIODES_LIBELLES = [('30j', _('30 jours')), ('90j', _('90 jours')), ('12m', _('12 mois')), ('tout', _('Tout'))]


@login_required
def tableau_bord(request):
    """Page d'accueil. Contexte : ``indicateurs`` (dictionnaire de coptapp.services.tableau_bord.indicateurs_tableau_bord :
    actifs, valides_antenne, valides_province, saisis, renvoyes, en_attente_total, engins, associations, en_attente, graphique),
    calculé dans le périmètre du compte (rôle ou droits hérités). Le gabarit n'appelle plus de balise pour les obtenir."""
    return render(request, 'coptapp/tableau_bord/tableau_bord.html', {'indicateurs': indicateurs_tableau_bord(request.user)})


@login_required
@membres_lecture_requise
@require_GET
def circuit_graphique(request):
    """Fragment (modale) du graphique du circuit : toujours un fragment, même hors HTMX (contrat F-21). Lecture seule.
    Droit : celui du tableau de bord (tout rôle qui lit les membres, donc pas ED) ; les chiffres viennent de ``circuit-serie``."""
    reponse = render(request, 'coptapp/tableau_bord/partials/_circuit_graphique.html', {
        'periodes': [(code, str(libelle)) for code, libelle in PERIODES_LIBELLES], 'periode': '30j',
        'url_serie': reverse('circuit-serie'),
    })
    add_never_cache_headers(reponse)
    return reponse


@login_required
@membres_lecture_requise
@require_GET
def circuit_serie(request):
    """JSON de la série du circuit (``serie_circuit.serie``) pour ``?periode=30j|90j|12m|tout`` (30j par défaut) ; 400 si inconnue."""
    try:
        donnees = serie(request.user, request.GET.get('periode', '30j'))
    except PeriodeInvalide:
        reponse = JsonResponse({'erreur': 'periode_invalide', 'periodes': list(PERIODES)}, status=400)
    else:
        reponse = JsonResponse(donnees)
    reponse['Cache-Control'] = 'private, no-store'
    return reponse
