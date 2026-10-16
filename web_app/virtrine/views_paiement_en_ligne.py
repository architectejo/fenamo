"""Paiement en ligne (F-65) : écran et interrupteur, super-utilisateur seul, POST + CSRF dans la modale commune.

L'activation est refusée tant que le montant des frais d'adhésion n'est pas fixé (F-66) ou que le prestataire n'est pas configuré.
"""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_http_methods

from compte.permissions import superuser_requis
from fenamo.htmx import reponse_succes, veut_fragment
from virtrine.services import contenu
from virtrine.services.etat_paiement_en_ligne import etat_paiement_en_ligne

EVENEMENT = 'paiementEnLigneModifie'
MODALE = 'virtrine/partials/_modale_paiement_en_ligne.html'


@require_http_methods(['GET'])
@superuser_requis
def paiement_en_ligne(request):
    """Écran (page complète) ou zone d'état seule (fragment rafraîchi par l'événement ``paiementEnLigneModifie``)."""
    modele = 'virtrine/partials/_paiement_en_ligne.html' if veut_fragment(request) else 'virtrine/paiement_en_ligne.html'
    return render(request, modele, {'etat': etat_paiement_en_ligne()})


@require_http_methods(['GET', 'POST'])
@superuser_requis
def paiement_en_ligne_changer(request):
    """GET : modale d'activation ou de désactivation selon l'état. POST ``motif`` facultatif : bascule l'interrupteur (422 si l'activation est impossible)."""
    etat = etat_paiement_en_ligne()
    contexte = {'action': request.path, 'etat': etat, 'cible': not etat['actif'], 'motif_max': contenu.MOTIF_MAX}
    if request.method == 'GET':
        return render(request, MODALE, contexte)
    voulu = not etat['actif']
    if voulu and not etat['peut_activer']:
        return render(request, MODALE, {**contexte, 'erreur': _("Activation impossible : corrigez d'abord ce que l'écran signale.")}, status=422)
    try:
        contenu.definir_paiement_en_ligne(request.user, voulu, request.POST.get('motif', ''))
    except ValidationError as erreur:
        return render(request, MODALE, {**contexte, 'erreur': ' '.join(erreur.messages)}, status=422)
    titre = _('Paiement en ligne activé') if voulu else _('Paiement en ligne désactivé')
    detail = (_('Les associations peuvent payer leurs frais sur le site.') if voulu else _('Le site invite à payer à la coordination.'))
    if request.htmx:
        return reponse_succes(titre, evenements=[EVENEMENT], detail=detail)
    messages.success(request, f'{titre}. {detail}')
    return redirect('paiement-en-ligne')
