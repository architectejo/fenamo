"""Intergiciels du site : suivi de l'API par requête (S-12) et langues inactives (§ 7)."""
import re

from django.conf import settings
from django.core.files.uploadhandler import MemoryFileUploadHandler
from django.http import HttpResponse, HttpResponseRedirect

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


REFUS_IMMEDIAT_FACTEUR = 4  # corps annoncé > 4 x le plafond : refusé sans lecture (413)


class MemoireSeuleParPlafond(MemoryFileUploadHandler):
    """Gestionnaire d'upload en mémoire dont le plafond est `PREINSCRIPTION_CORPS_MAX` (et non les 2,5 Mo de Django) :
    jamais de fichier temporaire. Au-delà du plafond, le fichier n'est pas retenu (la vue répond « trop volumineux »)."""

    def handle_raw_input(self, input_data, META, content_length, boundary, encoding=None):
        self.activated = content_length is not None and content_length <= settings.PREINSCRIPTION_CORPS_MAX


class UploadEnMemoireVerificationMiddleware:
    """Sur /verifier/, /v/<jeton>/ (S-13) et /preinscription/ (S-14), n'accepte que des gestionnaires d'upload en mémoire.

    Ces pages ne reçoivent jamais de fichier : le QR est décodé dans le navigateur. Par défaut, au-delà de 2,5 Mo,
    Django écrirait l'upload dans un fichier temporaire du disque, y compris pour le contrôle CSRF. Avec le seul
    gestionnaire mémoire, un fichier plus gros n'est tout simplement pas retenu, et un petit n'est jamais écrit.
    Doit précéder CsrfViewMiddleware (qui lit le corps avant la vue).
    """

    RE_CHEMIN = re.compile(r"^/(?:(?:ln|sw|lua|kg)/)?(?:verifier|v/[^/]+)/?$")
    # S-14 : le dépôt du pré-enregistrement reçoit deux images réduites (~300 Ko), relayées en mémoire vers l'API
    RE_PREINSCRIPTION = re.compile(r"^/(?:(?:ln|sw|lua|kg)/)?preinscription/?$")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "POST" and self.RE_CHEMIN.match(request.path_info):
            request.upload_handlers = [MemoryFileUploadHandler(request)]
        elif request.method == "POST" and self.RE_PREINSCRIPTION.match(request.path_info):
            # Un corps annoncé bien au-delà du plafond n'est même pas lu (aucun navigateur du site n'en envoie un tel : les images
            # sont réduites). Entre le plafond et ce seuil, la vue répond avec un message utile et la saisie gardée.
            try:
                annonce = int(request.META.get("CONTENT_LENGTH") or 0)
            except ValueError:
                annonce = 0
            if annonce > REFUS_IMMEDIAT_FACTEUR * settings.PREINSCRIPTION_CORPS_MAX:
                return HttpResponse(status=413, content=b"", headers={"Cache-Control": "no-store", "Connection": "close"})
            request.upload_handlers = [MemoireSeuleParPlafond(request)]
        return self.get_response(request)


class GestionTechniqueMiddleware:
    """S-18 : toute réponse de /gestion-technique/ est `noindex` et sans cache ; aucun lien ne mène à cette adresse."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        reponse = self.get_response(request)
        if request.path_info.startswith("/" + settings.GESTION_TECHNIQUE_URL):
            reponse["X-Robots-Tag"] = "noindex, nofollow, noarchive"
            reponse["Cache-Control"] = "no-store"
            reponse["Referrer-Policy"] = "same-origin"
        return reponse


class PolitiqueContenuMiddleware:
    """Politique de contenu (S-19) : le site n'intègre aucune page tierce sauf la carte Google Maps de la page Contact,
    chargée seulement après un clic. Seule la directive `frame-src` est posée : script-src, style-src et le reste ne sont pas
    restreints (HTMX et Alpine servis en local)."""

    VALEUR = "frame-src 'self' https://www.google.com"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        reponse = self.get_response(request)
        reponse.setdefault("Content-Security-Policy", self.VALEUR)
        return reponse
