"""Vérification publique (S-03) : `/verifier/` (saisie) et `/v/<jeton>/` (lien du QR code). Vues minces :
tout se décide dans `services/verification.py`.

Pages `noindex`, jamais mises en cache (ni par le navigateur, ni par un relais) : un résultat vaut pour l'instant de la consultation.
"""
import base64
import functools
import hashlib

from django.conf import settings
from django.contrib.staticfiles import finders
from django.shortcuts import render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_http_methods

from services import limites, verification

from .views import _court


@functools.lru_cache(maxsize=1)
def _integrite_decodeur():
    """Empreinte SRI (sha256) de jsQR, pour que le navigateur refuse un fichier altéré ; vide si le fichier est introuvable."""
    chemin = finders.find("vendor/jsqr.min.js")
    if not chemin:
        return ""
    with open(chemin, "rb") as f:
        return "sha256-" + base64.b64encode(hashlib.sha256(f.read()).digest()).decode()


def _rendre(request, etat):
    titre = _("Vérifier une carte ou un engin")
    if etat.cas == "suspendu":
        # Verrou F-07 : la page « service suspendu » avec le message du super-utilisateur (échappé par le gabarit)
        reponse = render(
            request, "pages/service_suspendu.html",
            {"cas": "suspendu", "message": etat.message_verrou, "fonction": "verifier", "page_title": titre,
             "page_description": _court(_("Vérification d'une carte de membre ou d'un engin de la FENAMO-RDC.")), "noindex": True},
        )
    else:
        reponse = render(
            request, "pages/verifier.html",
            {"etat": etat, "limite": settings.VERIFICATION_LIMITE_IP, "qr_hotes": ",".join(settings.QR_HOTES_ACCEPTES),
             "qr_integrity": _integrite_decodeur() if etat.cas == "saisie" else "", "page_title": titre,
             "page_description": _court(_("Vérification d'une carte de membre ou d'un engin de la FENAMO-RDC.")), "noindex": True},
        )
    reponse.status_code = etat.status
    reponse["Cache-Control"] = "no-store"
    if etat.cas == "bloque" and etat.attente:
        reponse["Retry-After"] = str(etat.attente)
    return reponse


def _demande(request, valeur, par_jeton):
    """Applique la limite par IP et interroge l'API ; la soumission du captcha arrive en POST."""
    ip = limites.ip_client(request.META)
    if request.method == "POST":
        corps = request.POST
        return verification.verifier(
            valeur if valeur is not None else corps.get("numero", ""), ip, par_jeton=par_jeton,
            jeton_captcha=corps.get("captcha_jeton", ""), saisie_captcha=corps.get("captcha", ""),
            autre_image=bool(corps.get("autre_image")),
        )
    return verification.verifier(valeur, ip, par_jeton=par_jeton)


@require_http_methods(["GET", "POST"])
def verifier(request):
    """Saisie d'un numéro : `?numero=` en GET (lien partageable) ; le captcha, après la limite, se soumet en POST."""
    if request.method == "POST":
        etat = _demande(request, None, par_jeton=False)
    elif request.GET.get("numero"):
        etat = _demande(request, request.GET.get("numero"), par_jeton=False)
    else:
        etat = verification.accueil()
    return _rendre(request, etat)


@require_http_methods(["GET", "POST"])
def qr(request, jeton):
    """Lien du QR code : le résultat s'ouvre directement, sans menu à parcourir."""
    return _rendre(request, _demande(request, jeton, par_jeton=True))
