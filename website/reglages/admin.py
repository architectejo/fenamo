"""Administration technique du site (S-18) : /gestion-technique/, réservée au SUPERUTILISATEUR.

Jamais /admin/. Aucun lien public, hors `i18n_patterns`, `noindex` (pages.middleware.GestionTechniqueMiddleware),
limite d'essais de connexion, session courte. Compte créé par `python manage.py createsuperuser`.
"""
from django import forms
from django.contrib import admin
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.admin.sites import AdminSite
from django.core.exceptions import ValidationError
from django.http import HttpResponse, HttpResponseRedirect
from django.urls import reverse

from services import api_client, limites

from .models import Config

ESSAIS_MAX = 5  # échecs de connexion par adresse IP et par fenêtre
FENETRE_ESSAIS = 15 * 60  # secondes
SESSION_DUREE = 30 * 60  # une session d'administration expire après 30 minutes


class FormulaireConnexionSuper(AdminAuthenticationForm):
    """Refuse tout compte qui n'est pas superutilisateur, avec le même message qu'un mot de passe faux."""

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_superuser:
            raise ValidationError(self.error_messages["invalid_login"], code="invalid_login", params={"username": self.username_field.verbose_name})


class SiteTechnique(AdminSite):
    site_header = "Gestion technique FENAMO-RDC"
    site_title = "Gestion technique"
    index_title = "Réglages du site"
    login_form = FormulaireConnexionSuper
    enable_nav_sidebar = False

    def has_permission(self, request):
        u = request.user
        return bool(u.is_active and u.is_staff and u.is_superuser)

    def login(self, request, extra_context=None):
        ip = limites.ip_client(request.META)
        if request.method == "POST":
            fait, _attente = limites.lire(ip, "gestion-connexion", FENETRE_ESSAIS)
            if fait >= ESSAIS_MAX:
                return HttpResponse("Trop d'essais. Réessayez plus tard.", status=429, content_type="text/plain; charset=utf-8", headers={"Retry-After": str(FENETRE_ESSAIS)})
        reponse = super().login(request, extra_context)
        if request.method == "POST":
            if request.user.is_authenticated and request.user.is_superuser:
                request.session.set_expiry(SESSION_DUREE)
            elif getattr(reponse, "status_code", 302) == 200:
                limites.compter(ip, "gestion-connexion", FENETRE_ESSAIS)  # échec : un essai de plus
        return reponse


site_technique = SiteTechnique(name="gestion_technique")


class ConfigForm(forms.ModelForm):
    class Meta:
        model = Config
        fields = "__all__"
        widgets = {"carte_iframe": forms.Textarea(attrs={"rows": 4, "spellcheck": "false"}), "texte_contact": forms.Textarea(attrs={"rows": 3})}


class ConfigAdmin(admin.ModelAdmin):
    form = ConfigForm
    fieldsets = (
        ("Application (API)", {"fields": ("url", "delai_api")}),
        ("Durées de cache (secondes)", {"fields": tuple(f"cache_{n}" for n in ("config", "articles", "galerie", "comite", "coordinations", "associations", "statistiques", "preinscription")),
                                        "description": "Champ vide : durée du fichier .env, sinon valeur par défaut du cahier des charges (§ 6.1)."}),
        ("Textes et coordonnées", {"fields": ("texte_contact", "email_contact", "telephone_contact", "lien_facebook", "lien_x", "lien_youtube", "lien_instagram", "lien_linkedin")}),
        ("Carte de la page Contact", {"fields": ("carte_iframe",)}),
    )

    def has_add_permission(self, request):
        return not Config.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        # Une seule ligne : on va directement à son formulaire (ou à sa création)
        existante = Config.objects.filter(pk=1).first()
        if existante:
            return HttpResponseRedirect(reverse("gestion_technique:reglages_config_change", args=[existante.pk]))
        return HttpResponseRedirect(reverse("gestion_technique:reglages_config_add"))

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if "url" in form.changed_data:
            api_client.purger_cache()  # les copies lues à l'ancienne adresse ne doivent plus servir de contenu frais


site_technique.register(Config, ConfigAdmin)
