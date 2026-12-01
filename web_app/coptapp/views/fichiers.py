"""Service contrôlé des pièces et photos privées (cahier des charges web § 9.1 et § 9.4).

Aucun de ces fichiers n'est servi sous ``/media/`` : ils vivent sous ``PRIVATE_MEDIA_ROOT`` et ne sortent que par ces vues,
qui exigent la connexion (middleware), le droit et le périmètre, fixent le ``Content-Type`` d'après le contenu réel,
ajoutent ``X-Content-Type-Options: nosniff`` et un ``Content-Disposition`` au nom neutre, et journalisent la
consultation d'une PIÈCE (pas d'une photo, consultée en continu dans les listes).

Droits :
- photo d'un membre : membre dans le périmètre du compte (``membre_pour``) ;
- logo d'une association membre (carte de membre, F-27) : association dans celles du compte, sans droit sur les pièces ;
- pièce d'un membre (``fiche_id``) et pièces d'une association membre (``capture_justice``, ``preuve_de_paiement``) :
  idem plus le droit de voir les pièces (``peut_voir_pieces`` : jamais en lecture seule) ; association dans
  celles du compte (``associations_du_compte``) ;
- pièces reçues en ligne d'un pré-enregistrement (``photo``, ``piece_identite``) : rôle d'accueil (403 sinon : VI, ED, sans nomination), puis
  pré-enregistrement dans le périmètre du compte (404 sinon) et ``peut_accueillir`` ; la pièce d'identité est journalisée comme une pièce de membre.
"""
from urllib.parse import unquote

from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET

from coptapp.models import AssociationMembre, Membre, Preinscription
from compte.services import droits as droits_accueil
from compte.services.droits import associations_du_compte, droits_membre, membre_pour
from coptapp.services.fichiers_prives import reponse_fichier

CHAMPS = {
    'membre': {'photo': False, 'fiche_id': True},  # champ -> est une pièce (journalisée, droit renforcé)
    'association': {'logo': False, 'capture_justice': True, 'preuve_de_paiement': True,
                    'piece_statuts': True, 'piece_agrement': True, 'piece_paiement': True},  # pièces de l'art. 9
    'preinscription': {'photo': False, 'piece_identite': True},  # pièces reçues en ligne (F-20b) : à l'accueil de l'antenne seulement
}


def servir(request, type_objet, id, champ, vignette=False):
    """404 hors périmètre ou pour un type/champ inconnu ; 403 sans droit sur une pièce."""
    if champ not in CHAMPS.get(type_objet, {}):
        raise Http404
    piece = CHAMPS[type_objet][champ]
    user = request.user
    if type_objet == 'preinscription':
        if not droits_accueil.antennes_accueil_du_compte(user).exists():
            raise PermissionDenied  # VI, ED, compte sans nomination d'accueil
        objet = get_object_or_404(droits_accueil.preinscriptions_du_compte(user), id=id)
        if not droits_accueil.peut_accueillir(user, objet.antenne):
            raise PermissionDenied
    elif type_objet == 'membre':
        objet = membre_pour(user, id)
        if piece and not droits_membre(user, objet)['peut_voir_pieces']:
            raise PermissionDenied
    else:
        objet = get_object_or_404(associations_du_compte(user), id=id)
        if piece and not droits_membre(user)['peut_voir_pieces']:
            raise PermissionDenied  # le logo (non-pièce) ne demande que le périmètre : il figure sur les cartes
    return reponse_fichier(request.user, objet, champ, piece, vignette)


@require_GET
def fichier_prive(request, type_objet, id, champ):
    """/fichiers/<type>/<id>/<champ>/ ; ``?vignette=1`` : vignette 160 px d'une photo."""
    return servir(request, type_objet, id, champ, vignette=request.GET.get('vignette') == '1')


@require_GET
def fichier_par_nom(request, nom):
    """/fichiers/nom/<nom stocké> : adresse renvoyée par ``champ.url`` (gabarits hérités) ; mêmes contrôles que ci-dessus."""
    nom = unquote(nom).removeprefix('./')
    candidats = [(False, nom)]
    if '_vignette.' in nom:
        candidats.append((True, nom.replace('_vignette.', '.')))
    for vignette, candidat in candidats:
        for modele, type_objet in ((Membre, 'membre'), (AssociationMembre, 'association'), (Preinscription, 'preinscription')):
            for champ in CHAMPS[type_objet]:
                trouve = modele.objects.filter(**{champ: candidat}).first()
                if trouve is not None:
                    return servir(request, type_objet, trouve.pk, champ, vignette=vignette)
    raise Http404
