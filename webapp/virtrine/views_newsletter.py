"""Abonnés à la lettre d'information (F-69) : liste paginée, compteurs et export CSV des abonnés actifs. SU, ED et PR (liste nationale).

La collecte seulement : l'application n'envoie rien. L'export est un POST (CSRF) parce qu'il écrit une ligne au journal d'activités (F-70)."""
import datetime

from django.http import HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_http_methods, require_POST

from compte.permissions import abonnes_requis
from fenamo.htmx import veut_fragment
from virtrine.services import newsletter as service


@require_http_methods(['GET'])
@abonnes_requis
def abonnes(request):
    """Liste (25 par page) du plus récent au plus ancien. ``?q=`` (e-mail), ``?etat=`` (``actifs`` par défaut, ``desinscrits``, ``tous``),
    ``?page=``. Contexte : ``page_obj``, ``filtres``, ``nombres`` (actifs, desinscrits, tous selon ``q``), ``nb_actifs``. Fragment HTMX :
    ``virtrine/partials/_abonnes_liste.html``."""
    etat = request.GET.get('etat')
    filtres = {'q': (request.GET.get('q') or '').strip()[:100], 'etat': etat if etat in service.ETATS else 'actifs'}
    page_obj = service.lister(request.GET.get('page'), filtres)
    contexte = {'page_obj': page_obj, 'filtres': filtres, 'nombres': service.nombres(filtres), 'nb_actifs': service.nombre_actifs()}
    return render(request, 'virtrine/partials/_abonnes_liste.html' if veut_fragment(request) else 'app/abonnes.html', contexte)


@require_POST
@abonnes_requis
def abonnes_export(request):
    """Fichier CSV des seuls abonnés actifs (``mail;langue;inscrit_le;lien_desinscription``). Journalisé (F-70) sans donnée personnelle."""
    reponse = HttpResponse(content_type='text/csv; charset=utf-8')
    reponse.write('﻿')  # pour qu'Excel lise l'UTF-8
    service.exporter_csv(reponse, request.user)
    reponse['Content-Disposition'] = f'attachment; filename="abonnes-lettre-{datetime.date.today().isoformat()}.csv"'
    reponse['Cache-Control'] = 'no-store'
    return reponse
