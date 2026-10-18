"""Guide utilisateur (instructions.md ligne 24, design § 8.10) : page de lecture, filtrée par rôle côté serveur."""
from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils.cache import patch_cache_control
from django.views.decorators.http import require_GET

from coptapp.services.guide import guide_pour


@login_required
@require_GET
def guide(request):
    """GET /aide/guide/ : tout compte connecté (ED compris) ; aucune écriture, aucun paramètre de rôle (le rôle vient du compte).
    Contexte : ``role_code``, ``role_libelle``, ``perimetre``, ``sections`` ({id, titre, resume, icone, mots_cles, html, images}),
    ``sommaire`` ({id, titre, resume, icone}), ``votre_role`` (en-tête du rôle ou None). Cache navigateur privé de 60 s."""
    reponse = render(request, 'guide/guide.html', guide_pour(request.user))
    patch_cache_control(reponse, private=True, max_age=60)
    return reponse
