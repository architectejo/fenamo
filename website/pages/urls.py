from django.urls import path

from . import views, views_adhesion, views_associations, views_newsletter, views_preinscription, views_verification

app_name = "pages"

urlpatterns = [
    path("", views.accueil, name="accueil"),
    path("a-propos/", views.a_propos, name="a-propos"),
    path("organisation/comite/", views.comite, name="comite"),
    path("organisation/coordinations/", views.coordinations, name="coordinations"),
    path("documents/", views.documents, name="documents"),
    path("application/", views.application, name="application"),
    path("actualites/", views.actualites, name="actualites"),
    path("actualites/<slug:slug>/", views.article, name="article"),
    path("galerie/", views.galerie, name="galerie"),
    path("contact/", views.contact, name="contact"),
    path("contact/carte/", views.carte_contact, name="contact-carte"),
    path("associations/", views_associations.associations, name="associations"),
    path("associations/<slug:slug>/", views_associations.association, name="association"),
    path("adhesion/", views_adhesion.adhesion, name="adhesion"),
    path("adhesion/antennes/", views_adhesion.adhesion_antennes, name="adhesion-antennes"),
    path("adhesion/piece/<slug:cle>/", views_adhesion.adhesion_piece, name="adhesion-piece"),
    path("adhesion/suivi/", views_adhesion.suivi, name="suivi"),
    path("adhesion/paiement/", views_adhesion.paiement, name="paiement"),
    path("adhesion/paiement/<slug:reference>/", views_adhesion.paiement_attente, name="paiement-attente"),
    path("preinscription/", views_preinscription.preinscription, name="preinscription"),
    path("preinscription/lieu/", views_preinscription.preinscription_lieu, name="preinscription-lieu"),
    path("preinscription/antenne/", views_preinscription.preinscription_antenne, name="preinscription-antenne"),
    path("preinscription/captcha/", views_preinscription.preinscription_captcha, name="preinscription-captcha"),
    path("preinscription/suivi/", views_preinscription.preinscription_suivi, name="preinscription-suivi"),
    path("preinscription/formulaire/", views_preinscription.preinscription_formulaire, name="preinscription-formulaire"),
    path("lettre/", views_newsletter.lettre, name="lettre"),
    path("lettre/captcha/", views_newsletter.lettre_captcha, name="lettre-captcha"),
    path("lettre/desinscription/<str:jeton>/", views_newsletter.desinscription, name="lettre-desinscription"),
    path("verifier/", views_verification.verifier, name="verifier"),
    path("v/<slug:jeton>/", views_verification.qr, name="verifier-qr"),
    path("mentions-legales/", views.mentions_legales, name="mentions-legales"),
    path("confidentialite/", views.confidentialite, name="confidentialite"),
    path("telecharger/<slug:type_>/<slug:slug>/", views.telecharger, name="telecharger"),
]
