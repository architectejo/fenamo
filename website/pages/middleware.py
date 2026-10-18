"""Intergiciels du site : suivi de l'API par requête (S-12) et langues inactives (§ 7)."""
import re

from django.conf import settings
from django.core.files.uploadhandler import MemoryFileUploadHandler
from django.http import HttpResponseRedirect

from services import api_client, langues


class SuiviApiMiddleware:
    """Remet à zéro, à chaque requête, ce que la page doit signaler du mode dégradé (copie, verrou, panne)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        api_client.demarrer_suivi()
        return self.get_response(request)


class LangueInactiveMiddleware:
    """Redirige (302) /<code>/... vers la version française si <code> n'est pas actif.

    Placé avant LocaleMiddleware. Réversible : activer la langue (configuration de l'API ou ACTIVE_LANGUAGES
    en repli) suffit à rendre son préfixe à nouveau servi. N'interroge la configuration que pour un préfixe
    de langue connu autre que le français.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        segments = request.path_info.split("/", 2)
        if len(segments) > 1:
            code = segments[1]
            connus = {c for c, _n in settings.LANGUAGES}
            if code in connus and code != settings.LANGUAGE_CODE and code not in langues.langues_actives():
                reste = segments[2] if len(segments) > 2 else ""
                cible = "/" + reste
                if request.META.get("QUERY_STRING"):
                    cible += "?" + request.META["QUERY_STRING"]
                return HttpResponseRedirect(cible)
        return self.get_response(request)


class PermissionsPolicyMiddleware:
    """En-tête Permissions-Policy : caméra permise à la page elle-même sur les pages de vérification (S-13), interdite ailleurs."""

    PAGES_VERIFICATION = {"verifier", "verifier-qr"}

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        reponse = self.get_response(request)
        correspondance = getattr(request, "resolver_match", None)
        camera = "(self)" if correspondance and correspondance.url_name in self.PAGES_VERIFICATION else "()"
        reponse["Permissions-Policy"] = f"camera={camera}, microphone=(), geolocation=()"
        return reponse


class UploadEnMemoireVerificationMiddleware:
    """Sur /verifier/ et /v/<jeton>/, n'accepte que le gestionnaire d'upload en mémoire (S-13).

    Ces pages ne reçoivent jamais de fichier : le QR est décodé dans le navigateur. Par défaut, au-delà de 2,5 Mo,
    Django écrirait l'upload dans un fichier temporaire du disque, y compris pour le contrôle CSRF. Avec le seul
    gestionnaire mémoire, un fichier plus gros n'est tout simplement pas retenu, et un petit n'est jamais écrit.
    Doit précéder CsrfViewMiddleware (qui lit le corps avant la vue).
    """

    RE_CHEMIN = re.compile(r"^/(?:(?:ln|sw|lua|kg)/)?(?:verifier|v/[^/]+)/?$")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "POST" and self.RE_CHEMIN.match(request.path_info):
            request.upload_handlers = [MemoryFileUploadHandler(request)]
        return self.get_response(request)
