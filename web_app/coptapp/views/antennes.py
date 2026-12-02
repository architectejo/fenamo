"""Antennes depuis la fiche de la coordination provinciale (F-11, décision du 2026-11-29). Vues minces : règles dans
``coptapp.services.antennes``.

Chaque vue : connexion (LoginRequiredMiddleware), rôle (``referentiel_ecriture_requis`` : VN, PR, SU), périmètre (coordination ou antenne
hors périmètre : 404). GET n'écrit rien ; écriture en POST + CSRF seulement.
Réponses HTMX : succès 204 (toast, modale fermée, événement ``antennesMaj``) pour l'ajout et la modification ; ``HX-Redirect`` vers la
fiche de la coordination après une suppression ; erreur : la modale (422). Hors HTMX : page de repli, puis redirection.
"""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_http_methods

from compte.permissions import referentiel_ecriture_requis
from compte.services.droits import antennes_du_perimetre, provinces_du_perimetre
from coptapp.forms import AntenneSaisieForm
from coptapp.services import antennes as service
from fenamo.htmx import reponse_succes, veut_fragment

EVENEMENT = 'antennesMaj'
MODALE = 'coptapp/antennes/partials/_modale_antenne.html'
MODALE_SUPPRIMER = 'coptapp/antennes/partials/_modale_supprimer_antenne.html'


def _reporter_erreurs(form, erreur):
    for champ, textes in erreur.message_dict.items():
        for texte in textes:
            form.add_error(champ if champ in form.fields else None, texte)


def _formulaire(request, form, coordination, antenne=None, status=200):
    """Modale de saisie. Contexte : form (AntenneSaisieForm), coordination, antenne (None à l'ajout), action, multipart=False."""
    return render(request, MODALE, {'form': form, 'coordination': coordination, 'antenne': antenne,
                                    'action': request.path}, status=status)


def _succes(request, message, coordination, antenne=None):
    if veut_fragment(request):
        return reponse_succes(message, evenements=[EVENEMENT])
    messages.success(request, message)
    if coordination is None:  # antenne héritée sans coordination : retour à sa fiche
        return redirect('antenne-view', id=antenne.pk)
    return redirect('province-view', id=coordination.pk)


@referentiel_ecriture_requis
@require_http_methods(['GET', 'POST'])
def ajouter(request, id):
    """``/provinces/<id>/antennes/ajouter/`` : GET modale, POST nom, type, zone, code."""
    coordination = get_object_or_404(provinces_du_perimetre(request.user), id=id)
    if request.method == 'GET':
        return _formulaire(request, AntenneSaisieForm(), coordination)
    form = AntenneSaisieForm(request.POST)
    if form.is_valid():
        try:
            antenne = service.creer_antenne(request.user, coordination, form.cleaned_data)
        except ValidationError as erreur:
            _reporter_erreurs(form, erreur)
        else:
            return _succes(request, _("Antenne « %(nom)s » ajoutée.") % {'nom': antenne.nom}, coordination)
    return _formulaire(request, form, coordination, status=422)


@referentiel_ecriture_requis
@require_http_methods(['GET', 'POST'])
def modifier(request, id):
    """``/antennes/<id>/modifier/`` : GET modale préremplie, POST nom, type, zone, code (la coordination ne change pas)."""
    antenne = get_object_or_404(antennes_du_perimetre(request.user).select_related('coordination'), id=id)
    if request.method == 'GET':
        initial = {'nom': antenne.nom, 'type': antenne.type, 'zone': antenne.zone, 'code': antenne.code}
        return _formulaire(request, AntenneSaisieForm(initial=initial), antenne.coordination, antenne)
    form = AntenneSaisieForm(request.POST)
    if form.is_valid():
        try:
            antenne = service.modifier_antenne(request.user, antenne, form.cleaned_data)
        except ValidationError as erreur:
            _reporter_erreurs(form, erreur)
        else:
            return _succes(request, _("Antenne enregistrée."), antenne.coordination, antenne)
    return _formulaire(request, form, antenne.coordination, antenne, status=422)


@referentiel_ecriture_requis
@require_http_methods(['GET', 'POST'])
def supprimer(request, id):
    """``/antennes/<id>/supprimer/`` : GET modale de confirmation (avec les rattachements qui bloquent), POST suppression définitive.
    Contexte de la modale : antenne, rattachements (dict non nul), refus (phrase claire ou ''), action."""
    antenne = get_object_or_404(antennes_du_perimetre(request.user).select_related('coordination'), id=id)
    details = service.rattachements_non_nuls(antenne)
    contexte = {'antenne': antenne, 'rattachements': details, 'action': request.path,
                'refus': service.message_rattachements(details, service.membres_supprimes(antenne)) if details else ''}
    if request.method == 'GET':
        return render(request, MODALE_SUPPRIMER, contexte)
    try:
        coordination = service.supprimer_antenne(request.user, antenne)
    except service.AntenneRattachee as refus:
        if not veut_fragment(request):
            messages.error(request, str(refus))
            return redirect('antenne-view', id=antenne.pk)
        return render(request, MODALE_SUPPRIMER, {**contexte, 'rattachements': refus.details, 'refus': str(refus)}, status=422)
    message = _("Antenne « %(nom)s » supprimée.") % {'nom': antenne.nom}
    messages.success(request, message)
    cible = reverse('province-view', args=[coordination.pk]) if coordination else reverse('tableau-bord')
    if veut_fragment(request):
        reponse = HttpResponse(status=200)
        reponse['HX-Redirect'] = cible  # l'antenne n'existe plus : la page d'origine (sa fiche) ne peut pas être rafraîchie
        return reponse
    return redirect(cible)
