"""Config du site (S-18) : réglages techniques et textes modifiables sans redémarrage, par le seul super-utilisateur.

Ce n'est PAS une base métier : aucune donnée de membre, d'association ou d'engin. La clé du site (SITE_API_KEY) reste
dans `.env` et n'est jamais enregistrée ici. Une seule ligne (singleton) ; un champ vide = repli sur `.env`
ou sur la valeur actuelle du code.
"""
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from services import carte_google

# Points d'accès dont la durée de cache se règle ici (clés de settings.CACHE_TTL, § 6.1 du cahier)
POINTS_CACHE = (
    ("config", "Configuration publique"),
    ("articles", "Actualités"),
    ("galerie", "Galerie"),
    ("comite", "Comité exécutif"),
    ("coordinations", "Coordinations"),
    ("associations", "Associations membres"),
    ("statistiques", "Statistiques"),
    ("preinscription", "Antennes ouvertes au pré-enregistrement"),
)
CHEMIN_API = "/api/v1/site/"
HOTES_LOCAUX = {"localhost", "127.0.0.1", "::1"}


def normaliser_adresse_api(valeur: str) -> str:
    """Adresse de l'application ou de son API -> base de l'API (…/api/v1/site/). Vide si `valeur` est vide."""
    valeur = (valeur or "").strip()
    if not valeur:
        return ""
    morceaux = urlsplit(valeur)
    chemin = morceaux.path.rstrip("/")
    if not chemin.endswith(CHEMIN_API.rstrip("/")):
        chemin += CHEMIN_API.rstrip("/")
    return f"{morceaux.scheme}://{morceaux.netloc}{chemin}/"


def valider_adresse_api(valeur: str) -> None:
    morceaux = urlsplit(valeur)
    if morceaux.scheme not in ("http", "https") or not morceaux.hostname:
        raise ValidationError("L'adresse doit commencer par https:// (ou http:// pour un essai local).")
    if morceaux.username or morceaux.password or morceaux.query or morceaux.fragment:
        raise ValidationError("L'adresse ne doit contenir ni identifiant, ni paramètres, ni ancre.")
    if morceaux.scheme == "http" and morceaux.hostname not in HOTES_LOCAUX:
        raise ValidationError("https:// est obligatoire (http:// n'est admis que pour localhost).")


class Config(models.Model):
    url = models.URLField(
        "Adresse de l'application", max_length=300, blank=True,
        help_text="Adresse de l'application web, par exemple https://app.fenamordc.cd (le chemin /api/v1/site/ est ajouté). "
                  "Tous les appels à l'API l'utilisent, sans redémarrage. Vide : valeur API_BASE_URL du fichier .env.",
    )
    delai_api = models.FloatField(
        "Délai maximal d'un appel à l'API (secondes)", null=True, blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(30)],
        help_text="Au-delà, le site passe en mode dégradé. Vide : 5 secondes (ou API_TIMEOUT du .env).",
    )
    # Durées de cache en secondes ; vide = valeur du .env ou valeur par défaut (§ 6.1)
    cache_config = models.PositiveIntegerField("Cache : configuration publique (s)", null=True, blank=True, validators=[MaxValueValidator(30 * 86400)])
    cache_articles = models.PositiveIntegerField("Cache : actualités (s)", null=True, blank=True, validators=[MaxValueValidator(30 * 86400)])
    cache_galerie = models.PositiveIntegerField("Cache : galerie (s)", null=True, blank=True, validators=[MaxValueValidator(30 * 86400)])
    cache_comite = models.PositiveIntegerField("Cache : comité exécutif (s)", null=True, blank=True, validators=[MaxValueValidator(30 * 86400)])
    cache_coordinations = models.PositiveIntegerField("Cache : coordinations (s)", null=True, blank=True, validators=[MaxValueValidator(30 * 86400)])
    cache_associations = models.PositiveIntegerField("Cache : associations membres (s)", null=True, blank=True, validators=[MaxValueValidator(30 * 86400)])
    cache_statistiques = models.PositiveIntegerField("Cache : statistiques (s)", null=True, blank=True, validators=[MaxValueValidator(30 * 86400)])
    cache_preinscription = models.PositiveIntegerField("Cache : antennes du pré-enregistrement (s)", null=True, blank=True, validators=[MaxValueValidator(30 * 86400)])

    texte_contact = models.TextField("Texte d'introduction de la page Contact", max_length=600, blank=True,
                                     help_text="Texte simple (aucun HTML). Vide : texte par défaut.")
    email_contact = models.EmailField("E-mail de contact", blank=True, help_text="Remplace l'e-mail venant de l'application web s'il est rempli.")
    telephone_contact = models.CharField("Téléphone de contact", max_length=40, blank=True, help_text="Remplace les téléphones venant de l'application web s'il est rempli.")
    lien_facebook = models.URLField("Facebook", blank=True)
    lien_x = models.URLField("X", blank=True)
    lien_youtube = models.URLField("YouTube", blank=True)
    lien_instagram = models.URLField("Instagram", blank=True)
    lien_linkedin = models.URLField("LinkedIn", blank=True)

    carte_iframe = models.TextField(
        "Carte Google Maps (page Contact)", max_length=3000, blank=True,
        help_text="Google Maps > Partager > Intégrer une carte, puis collez le code (ou seulement l'adresse https://www.google.com/maps/embed…). "
                  "Seule l'adresse de la carte est conservée ; tout code contenant autre chose qu'un cadre Google Maps est refusé. Vide : aucune carte.",
    )

    class Meta:
        verbose_name = "Config du site"
        verbose_name_plural = "Config du site"
        constraints = [models.CheckConstraint(condition=Q(pk=1), name="config_singleton")]

    def __str__(self):
        return "Config du site"

    def clean(self):
        erreurs = {}
        if self.url:
            try:
                valider_adresse_api(self.url.strip())
            except ValidationError as exc:
                erreurs["url"] = exc
        if self.carte_iframe:
            try:
                self.carte_iframe = carte_google.nettoyer(self.carte_iframe)  # seule l'adresse autorisée est conservée
            except ValidationError as exc:
                erreurs["carte_iframe"] = exc
        for champ in ("lien_facebook", "lien_x", "lien_youtube", "lien_instagram", "lien_linkedin"):
            if getattr(self, champ) and not getattr(self, champ).startswith(("http://", "https://")):
                erreurs[champ] = "L'adresse doit commencer par http:// ou https://."
        if erreurs:
            raise ValidationError(erreurs)

    def save(self, *args, **kwargs):
        """Une seule ligne (pk=1). Les contrôles s'appliquent aussi hors administration : une carte ou une adresse
        refusée par le formulaire ne peut pas entrer en base par un autre chemin."""
        self.pk = 1
        self.full_clean(validate_unique=False)  # pk=1 existe peut-être déjà : la ligne est alors remplacée
        super().save(*args, **kwargs)
