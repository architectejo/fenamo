"""Contrôles de déploiement propres à FENAMO-RDC (``python manage.py check --deploy``)."""
from django.conf import settings
from django.core.checks import Error, Tags, Warning, register


@register(Tags.security, deploy=True)
def droits_herites_en_production(app_configs, **kwargs):
    """Avertit quand les droits hérités (privilege1 à privilege5) restent actifs : en production, un compte sans nomination ne doit
    voir que sa propre fiche (FENAMO_DROITS_HERITES=False) une fois les nominations créées."""
    if getattr(settings, 'FENAMO_DROITS_HERITES', False):
        return [Warning(
            "FENAMO_DROITS_HERITES est actif : les comptes sans nomination gardent les droits hérités (privilege1 à privilege5).",
            hint="Créer les nominations (commande attribuer_roles_initiaux, écran Utilisateurs) puis mettre FENAMO_DROITS_HERITES=False dans .env.",
            id='fenamo.W001')]
    return []


@register(Tags.security, deploy=True)
def simulation_paiement_en_production(app_configs, **kwargs):
    """ERREUR si le fournisseur de paiement de simulation est actif hors DEBUG (FlexPaie mal configuré échoue à l'usage, jamais en silence)."""
    from coptapp.services.paiement.fournisseurs import nom_fournisseur_configure
    nom = nom_fournisseur_configure()
    if nom == 'simulation' and not settings.DEBUG:
        return [Error("Le fournisseur de paiement « simulation » est actif en production : aucun paiement réel ne serait encaissé.",
                      hint="Mettre PAIEMENT_FOURNISSEUR=flexpaie dans .env (et les variables FLEXPAIE_*).", id='fenamo.E002')]
    return []


def problemes_site_public_url(valeur):
    """Liste les défauts d'une SITE_PUBLIC_URL (adresse imprimée dans les QR des cartes de membre) ; vide si elle est valide."""
    from urllib.parse import urlsplit
    if not valeur or not str(valeur).strip():
        return ["la variable n'est pas définie"]
    valeur = str(valeur)
    problemes = []
    if valeur != valeur.strip() or any(c.isspace() for c in valeur):
        problemes.append("elle contient un espace")
    try:
        morceaux = urlsplit(valeur.strip())
        hote = (morceaux.hostname or '').lower()
    except ValueError:
        return problemes + ["elle n'est pas une adresse valide"]
    if morceaux.scheme != 'https':
        problemes.append("elle doit commencer par https://")
    if not hote:
        problemes.append("le nom de domaine est absent")
    elif hote in ('localhost', '0.0.0.0', '::1') or hote.endswith('.localhost') or hote.startswith('127.'):
        problemes.append("elle désigne la machine locale (localhost, 127.0.0.1)")
    if morceaux.path or morceaux.query or morceaux.fragment:
        problemes.append("elle ne doit comporter aucun chemin, aucune barre finale « / », aucun paramètre")
    return problemes


@register(Tags.security, deploy=True)
def site_public_url_en_production(app_configs, **kwargs):
    """ERREUR si SITE_PUBLIC_URL est absente ou erronée : cette adresse est imprimée dans les QR des cartes et ne se rattrape pas."""
    problemes = problemes_site_public_url(getattr(settings, 'SITE_PUBLIC_URL', ''))
    if not problemes:
        return []
    return [Error("SITE_PUBLIC_URL invalide : " + " ; ".join(problemes) + ". Cette adresse est imprimée dans les QR des cartes de membre.",
                  hint="Définir dans .env une adresse du type SITE_PUBLIC_URL=https://fenamordc.cd (https, sans chemin ni espace).",
                  id='fenamo.E003')]


@register(Tags.compatibility)
def dependances_du_guide(app_configs, **kwargs):
    """ERREUR au démarrage si le convertisseur du guide utilisateur (markdown-it-py, mdit-py-plugins) n'est pas installé."""
    try:
        import markdown_it  # noqa: F401
        from mdit_py_plugins.container import container_plugin  # noqa: F401
    except ImportError as exc:
        return [Error(f"Le convertisseur du guide utilisateur est introuvable : {exc}.",
                      hint="pip install -r requirements.txt (markdown-it-py, mdit-py-plugins).", id='fenamo.E004')]
    return []
