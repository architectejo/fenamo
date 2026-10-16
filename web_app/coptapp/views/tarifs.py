"""Tarifs des frais (F-66) : écran en lecture (PR et SU), modale « Fixer un nouveau montant » (POST + CSRF).

Un montant enregistré ne se modifie jamais : ``fixer_tarif`` ajoute une ligne avec sa date d'effet et journalise.
"""
import re
from datetime import date

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_http_methods

from coptapp.models import TarifFrais
from coptapp.services import tarifs as service
from fenamo.htmx import reponse_succes, veut_fragment

EVENEMENT = 'tarifsModifies'
MODALE = 'coptapp/tarifs/partials/_modale_tarif.html'
CHAMP_DE_L_ERREUR = {'date_passee': 'date_effet', 'date_deja_utilisee': 'date_effet', 'montant_invalide': 'montant_cdf',
                     'decision_trop_longue': 'decision', 'type_inconnu': 'type'}


def _exiger(user):
    if not service.peut_fixer_tarifs(user):
        raise PermissionDenied


def _espace(nombre):
    """15000 -> « 15 000 » (espace insécable) pour préremplir et afficher un montant."""
    return f'{nombre:,}'.replace(',', ' ')


@require_GET
def tarifs(request):
    """Montants en vigueur, prochain montant et historique. Fragment HTMX : la zone seule (rafraîchie après une fixation)."""
    _exiger(request.user)
    contexte = {'lignes': service.tableau_des_tarifs(), 'historique': service.historique_des_tarifs(), 'aujourdhui': timezone.localdate()}
    modele = 'coptapp/tarifs/partials/_zone.html' if veut_fragment(request) else 'coptapp/tarifs/tarifs.html'
    return render(request, modele, contexte)


@require_http_methods(['GET', 'POST'])
def tarif_fixer(request):
    """GET : modale (``?type=cotisation`` préremplit le frais). POST : ``type``, ``montant_cdf``, ``date_effet`` (AAAA-MM-JJ), ``decision``."""
    _exiger(request.user)
    source = request.POST if request.method == 'POST' else request.GET
    type_choisi = source.get('type') if source.get('type') in service.TYPES else service.TYPES[0]
    valeurs = {'type': type_choisi, 'montant_cdf': source.get('montant_cdf', ''),
               'date_effet': source.get('date_effet') or service.date_effet_par_defaut().isoformat(), 'decision': source.get('decision', '')}
    types = [{'code': code, 'libelle': libelle, 'en_vigueur': service.tarif_en_vigueur(code)} for code, libelle in TarifFrais.TYPES]
    contexte = {'action': request.path, 'types': types, 'valeurs': valeurs, 'erreurs': {}, 'aujourdhui': timezone.localdate()}
    if request.method == 'GET':
        return render(request, MODALE, contexte)
    erreurs = {}
    brut = re.sub(r'[\s  .]', '', valeurs['montant_cdf'])
    montant = int(brut) if brut.isdigit() else None
    try:
        jour = date.fromisoformat(valeurs['date_effet'])
    except ValueError:
        jour = None
        erreurs['date_effet'] = _("Choisissez une date d'effet.")
    if montant is None:
        erreurs['montant_cdf'] = _('Saisissez un nombre entier de francs congolais, supérieur à zéro.')
    if not erreurs:
        try:
            tarif = service.fixer_tarif(request.user, type_choisi, montant, jour, decision_reference=valeurs['decision'])
        except ValidationError as e:
            champ = CHAMP_DE_L_ERREUR.get(e.code, 'montant_cdf')
            texte = (_("Choisissez une date à partir d'aujourd'hui : un montant passé ne se change pas.") if e.code == 'date_passee'
                     else ' '.join(e.messages))
            erreurs[champ] = texte
        else:
            detail = _('%(frais)s : %(montant)s FC dès le %(date)s.') % {
                'frais': tarif.get_type_display(), 'montant': _espace(tarif.montant_cdf), 'date': tarif.date_effet.strftime('%d/%m/%Y')}
            if request.htmx:
                return reponse_succes(_('Montant fixé'), evenements=[EVENEMENT], detail=detail)
            messages.success(request, detail)
            return redirect('tarifs')
    return render(request, MODALE, {**contexte, 'erreurs': erreurs}, status=422)
