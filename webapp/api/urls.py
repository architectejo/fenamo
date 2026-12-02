"""API `/api/v1/` : santé, puis points d'accès du site public sous `site/` (clé du site obligatoire)."""
from django.urls import path, re_path

from api import views, views_depots, views_newsletter, views_paiement, views_preinscription, views_site, views_verification

app_name = 'api'

urlpatterns = [
    path('sante/', views.sante, name='sante'),  # adresse du contrat
    path('', views.sante, name='racine'),  # conservée : sondes de supervision déjà configurées
    path('site/config/', views_site.config, name='site-config'),
    path('site/articles/', views_site.articles, name='site-articles'),
    path('site/articles/<str:slug>/', views_site.article, name='site-article'),
    path('site/galerie/', views_site.galerie, name='site-galerie'),
    path('site/comite/', views_site.comite, name='site-comite'),
    path('site/coordinations/', views_site.coordinations, name='site-coordinations'),
    path('site/statistiques/', views_site.statistiques, name='site-statistiques'),
    path('site/associations/', views_site.associations, name='site-associations'),
    re_path(r'^site/associations/(?P<slug>[-a-z0-9]{1,80})/$', views_site.association, name='site-association'),
    re_path(r'^site/verifier/membre/(?P<code>[A-Za-z0-9-]{1,5})/(?P<numero>\d{7})/$', views_verification.membre_identifiant,
            name='site-verifier-membre-identifiant'),
    re_path(r'^site/verifier/membre/(?P<x>[A-Za-z0-9_-]{1,64})/$', views_verification.membre, name='site-verifier-membre'),
    re_path(r'^site/verifier/engin/(?P<x>[A-Za-z0-9_-]{1,64})/$', views_verification.engin, name='site-verifier-engin'),
    path('site/adhesion/', views_depots.adhesion, name='site-adhesion'),
    path('site/adhesion/suivi/', views_depots.suivi, name='site-adhesion-suivi'),
    path('site/preinscription/antennes/', views_preinscription.antennes, name='site-preinscription-antennes'),
    path('site/preinscription/', views_preinscription.preinscription, name='site-preinscription'),
    path('site/preinscription/suivi/', views_preinscription.suivi, name='site-preinscription-suivi'),
    path('site/preinscription/annuler/', views_preinscription.annuler, name='site-preinscription-annuler'),
    path('site/preinscription/reporter/', views_preinscription.reporter, name='site-preinscription-reporter'),
    path('site/paiement/', views_paiement.paiement, name='site-paiement'),
    re_path(r'^site/paiement/(?P<reference>[A-Za-z0-9-]{1,40})/$', views_paiement.paiement_statut, name='site-paiement-statut'),
    path('paiement/flexpaie/rappel/', views_paiement.rappel_flexpaie, name='paiement-flexpaie-rappel'),  # rappel du fournisseur : hors /site/, signé
    path('site/contact/', views_site.contact, name='site-contact'),
    path('site/newsletter/', views_newsletter.inscription, name='site-newsletter'),
    path('site/newsletter/desinscription/', views_newsletter.desinscription, name='site-newsletter-desinscription'),
    re_path(r'^site/(?P<reste>.*)$', views_site.inconnu, name='site-inconnu'),  # 404 JSON, après la clé
]
