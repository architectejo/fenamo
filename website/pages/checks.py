"""Contrôles de déploiement (`manage.py check --deploy`)."""
from urllib.parse import urlsplit

from django.conf import settings
from django.core.checks import Error, Tags, register


@register(Tags.security, deploy=True)
def hote_du_site_dans_les_hotes_qr(app_configs, **kwargs):
    """S-13 : le lien d'un QR de carte pointe vers l'hôte public du site ; s'il n'est pas dans QR_HOTES_ACCEPTES, tout scan est refusé."""
    hote = (urlsplit(settings.SITE_URL).hostname or "").lower()
    hotes = {h.strip().lower() for h in settings.QR_HOTES_ACCEPTES}
    if hote and hote in hotes:
        return []
    return [
        Error(
            f"L'hôte de SITE_URL ({hote or 'vide'}) ne figure pas dans QR_HOTES_ACCEPTES ({', '.join(sorted(hotes)) or 'vide'}) : "
            "le scan d'un QR code de carte serait refusé.",
            hint="Ajouter cet hôte à QR_HOTES_ACCEPTES dans .env (il doit être l'hôte de SITE_PUBLIC_URL de l'application web).",
            id="site.E001",
        )
    ]
