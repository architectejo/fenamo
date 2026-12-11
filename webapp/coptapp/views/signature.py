"""Signature du président sur la carte de membre (F-27, décision du 2026-12-11) : page et modale de dépôt (PR seulement), image servie
aux comptes qui impriment les cartes (VN, PR, SU). Règles dans ``coptapp.services.signature``."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_http_methods

from coptapp.services import cartes, signature as service
from coptapp.validators import mime_reel
from fenamo.htmx import reponse_succes, veut_fragment

EVENEMENT = 'signatureModifiee'
MODALE = 'coptapp/cartes/partials/_modale_signature.html'
ZONE = 'coptapp/cartes/partials/_signature_zone.html'
CHAMP_DE_L_ERREUR = {'nom_trop_long': 'nom'}  # les autres erreurs portent sur l'image


def _exiger(user):
    if not service.peut_deposer_signature(user):
        raise PermissionDenied


def _contexte():
    actuelle = service.signature_active()
    return {'actuelle': actuelle, 'url': cartes.url_signature(), 'nom': service.nom_du_president()}


@require_GET
def signature(request):
    """Signature en usage (déposée, sinon par défaut) et bouton de dépôt. Fragment HTMX : la zone seule (rafraîchie après un dépôt)."""
    _exiger(request.user)
    return render(request, ZONE if veut_fragment(request) else 'coptapp/cartes/signature.html', _contexte())


@require_http_methods(['GET', 'POST'])
def signature_deposer(request):
    """GET : modale. POST (multipart) : ``fichier`` (PNG ou WebP, 2 Mo au plus), ``nom`` (facultatif : nom du compte par défaut)."""
    _exiger(request.user)
    valeurs = {'nom': request.POST.get('nom', '') if request.method == 'POST' else service.nom_du_president()}
    contexte = {'action': request.path, 'multipart': True, 'valeurs': valeurs, 'erreurs': {}}
    if request.method == 'GET':
        return render(request, MODALE, contexte)
    try:
        service.deposer(request.user, request.FILES.get('fichier'), valeurs['nom'])
    except ValidationError as e:
        champ = CHAMP_DE_L_ERREUR.get(e.code, 'fichier')
        return render(request, MODALE, {**contexte, 'erreurs': {champ: ' '.join(e.messages)}}, status=422)
    if request.htmx:
        return reponse_succes(_('Signature enregistrée'), evenements=[EVENEMENT],
                              detail=_('Elle apparaît sur les prochaines cartes imprimées.'))
    return redirect('cartes-signature-page')


@require_GET
def signature_image(request):
    """Image de la signature déposée : connexion (middleware) + rôle d'impression des cartes (VN, PR, SU). 404 sans dépôt (la carte utilise
    alors le fichier statique par défaut). Type fixé d'après le contenu réel, jamais mis en cache partagé."""
    if not cartes.peut_imprimer_cartes(request.user):
        raise PermissionDenied
    actuelle = service.signature_active()
    if actuelle is None or not actuelle.fichier or not actuelle.fichier.storage.exists(actuelle.fichier.name):
        raise Http404
    mime = mime_reel(actuelle.fichier.storage.path(actuelle.fichier.name))
    if mime != 'image/png':
        raise Http404
    reponse = FileResponse(actuelle.fichier.storage.open(actuelle.fichier.name, 'rb'), content_type=mime)
    reponse['Content-Disposition'] = 'inline; filename="signature.png"'
    reponse['X-Content-Type-Options'] = 'nosniff'
    reponse['Cache-Control'] = 'private, max-age=3600'  # l'adresse change (?v=) à chaque dépôt
    return reponse
