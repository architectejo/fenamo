"""Plan d'URL principal (cahier des charges web § 7.3 et annexe B).

L'application est servie à la racine de son domaine.
"""
from django.conf import settings
from django.contrib import admin
from django.contrib.auth.decorators import login_not_required
from django.urls import include, path, re_path
from django.views.static import serve

urlpatterns = [
    path('gestion-technique/', admin.site.urls),
    path('api/v1/', include('api.urls')),
    path('mob/', include('mobapp.urls')),  # inchangé (§ 2.3)
    path('contenu-site/configuration/', include('virtrine.urls_gestion')),
    path('', include('compte.urls')),
    path('', include('coptapp.urls')),
]

if settings.DEBUG:
    # Développement : /media/ ne contient que les images publiques (logos, articles, galerie) ; les pièces et photos de membres sont dans
    # PRIVATE_MEDIA_ROOT, jamais ici. Sans cette exemption, LoginRequiredMiddleware redirige l'image vers /connexion/ pour le site public.
    urlpatterns.append(re_path(r'^%s(?P<path>.*)$' % settings.MEDIA_URL.lstrip('/'), login_not_required(serve),
                               {'document_root': settings.MEDIA_ROOT}))
