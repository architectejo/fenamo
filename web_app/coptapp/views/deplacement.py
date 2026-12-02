"""Déplacement en lot de membres vers une autre association membre (F-24). Vues minces : règles dans ``coptapp.services.deplacement``.

- ``GET /membres/deplacer/choisir/?m=<pk>&m=…`` (``membres-deplacer-choisir``) : la modale « Changer d'association membre »
  (lecture seule) ; ``&liste=1&q=…`` ne renvoie que la liste des associations membres de destination (recherche pendant la frappe).
- ``POST /membres/deplacer/`` (``membres-deplacer``) : le déplacement (CSRF).
"""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils.translation import gettext as _, ngettext
from django.views.decorators.http import require_GET, require_POST

from compte.permissions import membres_lecture_requise
from compte.services.droits import membre_pour
from coptapp.models import AssociationMembre
from coptapp.services import deplacement as service
from fenamo.htmx import reponse_succes, veut_fragment

MODALE = 'coptapp/membres/partials/_modale_deplacer.html'
LISTE = 'coptapp/membres/partials/_deplacer_associations.html'


def _membres(request, liste):
    """Membres choisis, dans l'ordre : chacun visible (404) ET modifiable (403) par le compte, comme au POST."""
    return [membre_pour(request.user, pk, 'peut_modifier') for pk in liste]


def _contexte(request, membres, q='', choisie=None, refus=''):
    associations, tronque = service.associations_destination(request.user, q)
    return {'membres': membres, 'associations': associations, 'tronque': tronque, 'q': q, 'choisie': choisie,
            'refus': refus, 'action': reverse('membres-deplacer'), 'plafond': service.plafond()}


@require_GET
@membres_lecture_requise
def choisir(request):
    """``GET /membres/deplacer/choisir/?m=<pk>&m=…`` : modale du déplacement en lot (aucune écriture).

    Connexion (middleware), rôle (lecture des membres, puis ``peut_deplacer`` : validateurs seulement, 403), périmètre (chaque membre visible : 404, et
    modifiable : 403). Sélection vide, illisible ou au-delà du plafond : 400. ``liste=1`` : seulement la liste des associations membres
    (``q`` : nom, sigle ou antenne ; ``association`` : la case cochée est conservée).
    Contexte de la modale : membres, associations (avec nb_membres), tronque, q, choisie (pk ou None), refus, action, plafond."""
    if not service.peut_deplacer(request.user):
        raise PermissionDenied
    try:
        liste = service.identifiants(request.GET.getlist('m'))
    except service.LotInvalide as refus:
        return HttpResponse(str(refus), status=400, content_type='text/plain; charset=utf-8')
    membres = _membres(request, liste)
    contexte = _contexte(request, membres, request.GET.get('q', ''), service.entier_ascii(request.GET.get('association')))
    return render(request, LISTE if request.GET.get('liste') else MODALE, contexte)


@require_POST
@membres_lecture_requise
def deplacer(request):
    """``POST /membres/deplacer/`` (CSRF) : ``m`` (clés des membres, plusieurs fois) et ``association`` (clé de la destination).

    Connexion (middleware), rôle et périmètre : chaque membre doit être modifiable par le compte (404 / 403), la destination visible
    (404, après les membres) et rattachable (403). Lot refusé (vide, illisible, plafond DEPLACEMENT_LOT_PLAFOND, destination supprimée, membre supprimé
    entre-temps) : rien ne change ; HTMX : 422, la modale reste ouverte avec l'alerte « Aucun membre n'a été déplacé. » et la cause ;
    sinon message et retour à la page d'origine.
    Succès HTMX : 204, toast, modale fermée, événement ``membresMaj`` ; sinon message et retour à la page d'origine."""
    from coptapp.views import _retour
    if not service.peut_deplacer(request.user):  # F-24 : validateurs dans leur périmètre (jamais l'agent de terrain)
        raise PermissionDenied
    choisie = service.entier_ascii(request.POST.get('association'))
    try:  # le service contrôle les membres, puis la destination (clé hors périmètre : 404)
        resultat = service.deplacer_en_lot(request.user, request.POST.getlist('m'), request.POST.get('association'))
    except service.LotInvalide as refus:
        if veut_fragment(request):
            try:
                membres = _membres(request, service.identifiants(request.POST.getlist('m')))
            except (service.LotInvalide, PermissionDenied, Http404):  # membre supprimé ou retiré entre-temps : la cause est dans « refus »
                membres = []
            # la modale reste ouverte : l'alerte « Aucun membre n'a été déplacé. » nomme la cause (pas de toast en double)
            return render(request, MODALE, _contexte(request, membres, choisie=choisie, refus=str(refus)), status=422)
        messages.error(request, str(refus))
        return _retour(request, 'liste-membre')
    deplaces, ignores = resultat['deplaces'], resultat['ignores']
    if not deplaces:  # même association : rien n'a changé, ce n'est pas un succès
        message = _("Aucun changement : les membres sont déjà dans cette association membre.")
        if veut_fragment(request):
            return reponse_succes(message, niveau='info')
        messages.info(request, message)
        return _retour(request, 'liste-membre')
    nom_destination = AssociationMembre.objects.values_list('nom', flat=True).get(pk=choisie)  # déjà contrôlée par le service
    message = ngettext("%(n)s membre déplacé vers « %(nom)s ».", "%(n)s membres déplacés vers « %(nom)s ».",
                       deplaces) % {'n': deplaces, 'nom': nom_destination}
    detail = ngettext("%(n)s membre était déjà dans cette association membre.",
                      "%(n)s membres étaient déjà dans cette association membre.", ignores) % {'n': ignores} if ignores else None
    if veut_fragment(request):
        return reponse_succes(message, evenements=['membresMaj'], detail=detail)
    messages.success(request, f"{message} {detail}" if detail else message)
    return _retour(request, 'liste-membre')
