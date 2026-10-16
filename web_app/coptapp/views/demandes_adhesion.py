"""Demandes d'adhésion des associations membres (F-12b, F-13) : liste, fiche, cases des pièces, validation, renvoi motivé.

Vues minces : connexion (middleware), rôle (VA, VP, VN, PR, SU), périmètre (404 hors périmètre), puis les services de
``coptapp.services.associations`` (qui journalisent). Toute modification passe par POST avec CSRF.
"""
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from compte import roles
from compte.services.droits import peut_ecrire_referentiel, profil_de
from coptapp.services import associations as circuit
from coptapp.services import demandes_adhesion as service
from fenamo.htmx import ajouter_declencheurs, reponse_succes, veut_fragment

EVENEMENT = 'demandeMaj'
MODALE = 'coptapp/demandes/partials/_modale_renvoi.html'


def _demande_ou_404(user, id):
    if not service.peut_voir_demandes(user):
        raise PermissionDenied
    return get_object_or_404(service.demandes_du_compte(user), pk=id)


def _contexte_fiche(user, association):
    droits = circuit.droits_association(user, association)
    pieces, compte = service.pieces_du_dossier(association, droits['peut_cocher'])
    evenements = service.historique(association)
    role = profil_de(user).role
    if association.etat == 'valide_province':
        action = _("Accepter l'association")
    elif role in (roles.PR, roles.SU):
        action = _("Valider et accepter l'association")
    else:
        action = _('Valider pour la coordination')
    coordination = (association.antenne.coordination if association.antenne_id and association.antenne.coordination_id else association.province)
    return {'association': association, 'droits': droits, 'pieces': pieces, 'compte': compte, 'evenements': evenements,
            'circuit': service.circuit_trois_etapes(association, evenements), 'renvoi': service.renvoi_en_cours(association),
            'action_valider': action, 'coordination': coordination, 'peut_corriger': peut_ecrire_referentiel(user),
            'niveau_national': association.etat == 'valide_province'}


def _echec(request, association, message, statut=409):
    """Refus lisible : toast d'erreur et rafraîchissement (HTMX) ou message et retour à la fiche."""
    if request.htmx:
        reponse = HttpResponse(status=statut)
        return ajouter_declencheurs(reponse, {'toast': {'message': str(message), 'niveau': 'danger'}, EVENEMENT: True})
    messages.error(request, message)
    return redirect('demande-adhesion', id=association.pk)


@require_GET
def demandes_liste(request):
    """Liste par onglet (``etat`` : a_valider par défaut, renvoye, valide_province, saisi, actif, tout), 25 par page, les plus anciennes d'abord."""
    if not service.peut_voir_demandes(request.user):
        raise PermissionDenied
    code, demandes = service.filtrer(request.user, request.GET.get('etat', ''))
    page = Paginator(demandes, service.PAR_PAGE).get_page(request.GET.get('page'))
    for demande in page:
        demande.pieces_mini = service.pieces_mini(demande)
        demande.attente = service.jours_d_attente(demande)
        demande.longue = demande.attente > service.ATTENTE_LONGUE_JOURS
    contexte = {'page_obj': page, 'etat_choisi': code, 'puces': service.puces(request.user), 'niveau': service.niveau(request.user),
                'attente_pertinente': code in ('a_valider', 'saisi', 'valide_province')}
    modele = 'coptapp/demandes/partials/_liste.html' if veut_fragment(request) else 'coptapp/demandes/liste.html'
    return render(request, modele, contexte)


@require_GET
def demande_fiche(request, id):
    association = _demande_ou_404(request.user, id)
    modele = 'coptapp/demandes/partials/_fiche.html' if veut_fragment(request) else 'coptapp/demandes/fiche.html'
    return render(request, modele, _contexte_fiche(request.user, association))


@require_POST
def demande_piece(request, id):
    """Coche ou décoche une pièce (``piece`` : statuts, agrement, adresse, paiement ; ``cochee`` présent = cochée). Renvoie le panneau des
    pièces et, hors bande, les boutons d'action (la validation reste bloquée tant qu'une pièce manque)."""
    association = _demande_ou_404(request.user, id)
    code = request.POST.get('piece', '')
    if code not in circuit.PIECES:
        return HttpResponse(status=400)
    erreur = ''
    try:
        circuit.cocher_pieces(request.user, association, {code: bool(request.POST.get('cochee'))})
    except ValidationError as e:
        erreur = ' '.join(e.messages)
    association = _demande_ou_404(request.user, id)
    if not request.htmx:
        (messages.error if erreur else messages.success)(request, erreur or _('Pièce enregistrée.'))
        return redirect('demande-adhesion', id=association.pk)
    reponse = render(request, 'coptapp/demandes/partials/_pieces_maj.html', _contexte_fiche(request.user, association))
    if erreur:
        ajouter_declencheurs(reponse, {'toast': {'message': erreur, 'niveau': 'danger'}})
    return reponse


@require_POST
def demande_valider(request, id):
    association = _demande_ou_404(request.user, id)
    try:
        etapes = circuit.valider(request.user, association)
    except circuit.PiecesManquantes:
        return _echec(request, association, _("Cochez les 4 pièces de l'article 9 pour valider."), 422)
    if not etapes:
        return _echec(request, association, _("Cette demande n'attend plus de validation."))
    nom = association.sigle or association.nom
    if etapes[-1] == 'actif':
        titre = _('Association acceptée')
        detail = _('%(nom)s devient association membre active.') % {'nom': nom}
        if association.origine == 'site' and association.mail_demandeur:
            detail += ' ' + _("Un e-mail l'informe.")
    else:
        titre, detail = _('Demande validée'), _('Elle attend maintenant la décision du comité national.')
    if request.htmx:
        return reponse_succes(titre, evenements=[EVENEMENT], detail=detail)
    messages.success(request, f'{titre}. {detail}')
    return redirect('demande-adhesion', id=association.pk)


@require_http_methods(['GET', 'POST'])
def demande_renvoyer(request, id):
    """Modale « Renvoyer la demande » : motif obligatoire (500 caractères), lu par l'association."""
    association = _demande_ou_404(request.user, id)
    if not circuit.droits_association(request.user, association)['peut_renvoyer']:
        raise PermissionDenied
    if association.etat == 'saisi':
        destination = association.antenne.nom if association.antenne_id else _("l'antenne")
    else:
        destination = (association.antenne.coordination.nom if association.antenne_id and association.antenne.coordination_id
                       else _('la coordination'))
    contexte = {'action': request.path, 'association': association, 'vers_antenne': association.etat == 'saisi',
                'destination': destination, 'motif_max': circuit.MOTIF_MAX, 'valeurs': {'motif': ''}}
    if request.method == 'GET':
        return render(request, MODALE, contexte)
    motif = request.POST.get('motif', '')
    try:
        resultat = circuit.renvoyer(request.user, association, motif)
    except circuit.EtatIncoherent as e:
        return render(request, MODALE, {**contexte, 'erreur': str(e)}, status=422)
    if resultat != 'renvoye':
        texte = (_("Écrivez le motif : l'association doit savoir quoi corriger.") if resultat == 'motif_requis'
                 else _('Le motif est limité à %(max)s caractères.') % {'max': circuit.MOTIF_MAX})
        return render(request, MODALE, {**contexte, 'erreur_motif': texte, 'valeurs': {'motif': motif}}, status=422)
    detail = _("L'association reçoit le motif par e-mail.") if association.origine == 'site' and association.mail_demandeur else ''
    if request.htmx:
        return reponse_succes(_('Demande renvoyée'), evenements=[EVENEMENT], detail=detail)
    messages.success(request, _('Demande renvoyée.'))
    return redirect('demande-adhesion', id=association.pk)
