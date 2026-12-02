"""Configuration commune. Les valeurs sensibles viennent du .env (django-environ)."""
from pathlib import Path

import environ
from django.conf.locale import LANG_INFO
from django.utils.translation import gettext_lazy as _

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("SECRET_KEY", default="")
DEBUG = env.bool("DEBUG", default=False)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
SITE_URL = env("SITE_URL", default="http://localhost:8001").rstrip("/")
SITE_NOINDEX = env.bool("SITE_NOINDEX", default=False)
# Espace des utilisateurs (application web de gestion) : lien du pied de page et du menu
APP_URL = env("APP_URL", default="https://app.fenamordc.cd/")

INSTALLED_APPS = [
    # Administration technique (S-18) : seulement la Config du site, pour le superutilisateur, à /gestion-technique/
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.messages",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "pages",
    "reglages",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "pages.middleware.SuiviApiMiddleware",
    "pages.middleware.GestionTechniqueMiddleware",
    "pages.middleware.PolitiqueContenuMiddleware",
    "pages.middleware.PermissionsPolicyMiddleware",
    "pages.middleware.UploadEnMemoireVerificationMiddleware",
    "pages.middleware.LangueInactiveMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "site_fenamo.urls"
# Les anciennes adresses (annexe B) et /_purge/ sont hors préfixe de langue : pas de redirection automatique
APPEND_SLASH = True
WSGI_APPLICATION = "site_fenamo.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.template.context_processors.i18n",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "pages.context_processors.site",
            ],
        },
    }
]

# --- Base locale : sessions et compteurs seulement, aucune donnée métier ---
# var/ n'est pas versionné : on le crée au démarrage (dépôt neuf, déploiement).
VAR_DIR = BASE_DIR / "var"
(VAR_DIR / "cache").mkdir(parents=True, exist_ok=True)
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": VAR_DIR / "site.sqlite3",
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
FORMS_URLFIELD_ASSUME_HTTPS = True  # champs URL de l'administration
SESSION_ENGINE = "django.contrib.sessions.backends.db"

# --- Cache Django sur fichiers (pas de Redis sur mutualisé) ---
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": str(VAR_DIR / "cache"),
    }
}

# --- API de l'application web (§ 6) ---
API_BASE_URL = env("API_BASE_URL", default="http://localhost:8000/api/v1/site/")
SITE_API_KEY = env("SITE_API_KEY", default="")
API_TIMEOUT = env.float("API_TIMEOUT", default=5)
# Sonde du verrou F-07 : vide = dérivée de API_BASE_URL (…/api/v1/site/ -> …/api/v1/sante/)
API_SANTE_URL = env("API_SANTE_URL", default="")
API_SANTE_INTERVALLE = env.int("API_SANTE_INTERVALLE", default=30)  # secondes entre deux sondes
PURGE_SECRET = env("PURGE_SECRET", default="")
PURGE_TOLERANCE = 300  # secondes d'écart admis entre l'horodatage signé et l'heure du site
PURGE_LIMITE_PAR_MINUTE = 10
GOOGLE_MAPS_KEY = env("GOOGLE_MAPS_KEY", default="")
# S-13 : hôtes dont le lien d'un QR scanné est accepté (l'hôte de SITE_URL doit y figurer : vérifié par `manage.py check --deploy`)
QR_HOTES_ACCEPTES = [h.strip().lower() for h in env.list("QR_HOTES_ACCEPTES", default=["fenamordc.cd"]) if h.strip()]

# Adresse de l'administration technique (S-18) : jamais /admin/, sans lien public
GESTION_TECHNIQUE_URL = "gestion-technique/"

# Durées de cache par point d'accès, en secondes (§ 6.1). Repli : la Config du site (S-18) a la priorité (services/reglages.py)
CACHE_TTL = {
    "config": env.int("CACHE_TTL_CONFIG", default=15 * 60),
    "articles": env.int("CACHE_TTL_ARTICLES", default=5 * 60),
    "galerie": env.int("CACHE_TTL_GALERIE", default=15 * 60),
    "comite": env.int("CACHE_TTL_COMITE", default=60 * 60),
    "coordinations": env.int("CACHE_TTL_COORDINATIONS", default=24 * 60 * 60),
    "associations": env.int("CACHE_TTL_ASSOCIATIONS", default=60 * 60),
    "statistiques": env.int("CACHE_TTL_STATISTIQUES", default=60 * 60),
    "preinscription": env.int("CACHE_TTL_PREINSCRIPTION", default=5 * 60),  # antennes ouvertes (S-14)
}
# Copie de secours conservée plus longtemps pour le mode dégradé (S-12)
CACHE_STALE_TTL = env.int("CACHE_STALE_TTL", default=30 * 24 * 60 * 60)

# --- Langues (§ 7) ---
LANGUAGE_CODE = "fr"
LANGUAGES = [
    ("fr", _("Français")),
    ("ln", _("Lingala")),
    ("sw", _("Kiswahili")),
    ("lua", _("Tshiluba")),
    ("kg", _("Kikongo")),
]
# Repli seulement : les langues actives viennent de la configuration de l'API (config.langues_actives) et ne
# sont proposées que si leur fichier .po est complet (services/langues.py). Ce réglage sert quand l'API ne
# répond pas et qu'aucune copie de la configuration n'existe ; le français est toujours actif.
ACTIVE_LANGUAGES = list(dict.fromkeys(["fr", *env.list("ACTIVE_LANGUAGES", default=["fr"])]))
LOCALE_PATHS = [BASE_DIR / "locale"]
USE_I18N = True
USE_TZ = True
TIME_ZONE = "Africa/Kinshasa"

# Django ne connaît pas ln, lua ni kg : sans cette déclaration, get_supported_language_variant()
# les rejette et LocaleMiddleware ne les active pas. update() modifie le dictionnaire global
# de Django au chargement des réglages : acceptable ici, le projet n'en dépend que pour ces trois codes
# (fr et sw existent déjà).
LANG_INFO.update(
    {
        "ln": {"bidi": False, "code": "ln", "name": "Lingala", "name_local": "Lingála"},
        "lua": {"bidi": False, "code": "lua", "name": "Luba-Lulua", "name_local": "Tshiluba"},
        "kg": {"bidi": False, "code": "kg", "name": "Kongo", "name_local": "Kikongo"},
    }
)

# --- Fichiers statiques (HTMX et Alpine servis en local, aucun CDN) ---
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# --- Formulaire de contact (S-07) : limite par adresse IP, à la charge du site (l'API ne voit que le serveur du site) ---
CONTACT_LIMITE_IP = env.int("CONTACT_LIMITE_IP", default=5)  # envois par fenêtre et par adresse IP
CONTACT_LIMITE_FENETRE = env.int("CONTACT_LIMITE_FENETRE", default=3600)  # secondes
# Adresse IP du visiteur (services/limites.py). CONTACT_PROXY_COUNT = nombre de proxys de CONFIANCE entre le visiteur et
# le site : 0 (défaut) = REMOTE_ADDR seul, l'en-tête est ignoré. Avec N >= 1, on lit dans CONTACT_IP_HEADER (ex.
# HTTP_X_FORWARDED_FOR) l'adresse située N rangs depuis la DROITE : ce que le visiteur écrit à gauche n'est jamais lu.
CONTACT_PROXY_COUNT = env.int("CONTACT_PROXY_COUNT", default=0)
CONTACT_IP_HEADER = env("CONTACT_IP_HEADER", default="HTTP_X_FORWARDED_FOR")

# --- Captcha local (S-03) : blocage temporaire d'une adresse (secondes) ---
CAPTCHA_MAX_ECHECS = env.int("CAPTCHA_MAX_ECHECS", default=5)  # réponses fausses par fenêtre avant blocage
CAPTCHA_MAX_DEMANDES = env.int("CAPTCHA_MAX_DEMANDES", default=20)  # images demandées par fenêtre avant blocage
CAPTCHA_FENETRE = env.int("CAPTCHA_FENETRE", default=900)
CAPTCHA_BLOCAGE = env.int("CAPTCHA_BLOCAGE", default=900)

# --- Vérification publique (S-03) : 20 vérifications par heure et par adresse IP, puis captcha local ---
VERIFICATION_LIMITE_IP = env.int("VERIFICATION_LIMITE_IP", default=20)
VERIFICATION_LIMITE_FENETRE = env.int("VERIFICATION_LIMITE_FENETRE", default=3600)  # secondes

# --- Adhésion, suivi et paiement (S-04 à S-06) : limites par adresse IP, à la charge du site ---
ADHESION_LIMITE_IP = env.int("ADHESION_LIMITE_IP", default=5)  # demandes envoyées par fenêtre
ADHESION_LIMITE_DEPOTS_IP = env.int("ADHESION_LIMITE_DEPOTS_IP", default=40)  # pièces déposées par fenêtre
SUIVI_LIMITE_IP = env.int("SUIVI_LIMITE_IP", default=20)  # consultations du suivi par fenêtre
PAIEMENT_LIMITE_IP = env.int("PAIEMENT_LIMITE_IP", default=10)  # demandes de paiement par fenêtre
FORMULAIRES_LIMITE_FENETRE = env.int("FORMULAIRES_LIMITE_FENETRE", default=3600)  # secondes
# Pièces de l'adhésion (art. 9) : PDF, JPG ou PNG ; limites alignées sur celles de l'API (5 Mo par fichier, 12 Mo en tout)
PIECES_TAILLE_MAX = int(env.float("PIECES_TAILLE_MAX_MO", default=5) * 1024 * 1024)
PIECES_TOTAL_MAX = int(env.float("PIECES_TOTAL_MAX_MO", default=12) * 1024 * 1024)
# Dossier de dépôt temporaire des pièces entre les étapes : vidé à l'envoi (succès ou erreur) et par la purge des dépôts abandonnés
DEPOTS_DIR = Path(env("DEPOTS_DIR", default=str(VAR_DIR / "depots")))
DEPOTS_DUREE_MAX = env.int("DEPOTS_DUREE_MAX", default=3600)  # secondes : au-delà, un dépôt abandonné est effacé
# Délai de l'envoi d'une demande d'adhésion avec ses pièces (les lectures et autres dépôts gardent API_TIMEOUT)
API_TIMEOUT_ADHESION = env.float("API_TIMEOUT_ADHESION", default=20)
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 2 * 60 * 60  # la seule session du site garde la saisie de l'adhésion : 2 h au plus

# Lettre d'information (S-17) : inscriptions par fenêtre et par adresse IP ; au-delà, le captcha local est exigé
NEWSLETTER_LIMITE_IP = env.int("NEWSLETTER_LIMITE_IP", default=5)
NEWSLETTER_LIMITE_FENETRE = env.int("NEWSLETTER_LIMITE_FENETRE", default=24 * 3600)
NEWSLETTER_DESINSCRIPTION_LIMITE_IP = env.int("NEWSLETTER_DESINSCRIPTION_LIMITE_IP", default=10)  # POST de désinscription par fenêtre et par adresse IP (avant l'appel à l'API)

# --- Pré-enregistrement des demandeurs de carte (S-14 à S-16) ---
# Dépôts par adresse IP et par jour (comptés après un dépôt accepté par l'API) ; suivi : essais par adresse IP et par fenêtre
PREINSCRIPTION_LIMITE_IP = env.int("PREINSCRIPTION_LIMITE_IP", default=3)
PREINSCRIPTION_LIMITE_FENETRE = env.int("PREINSCRIPTION_LIMITE_FENETRE", default=24 * 3600)
PREINSCRIPTION_SUIVI_LIMITE_IP = env.int("PREINSCRIPTION_SUIVI_LIMITE_IP", default=30)
# Photo et pièce d'identité : réduites par le navigateur (~300 Ko) ; le site les relaie EN MÉMOIRE, sans fichier temporaire.
# Mêmes plafonds que l'API : 2 Mo par fichier, 5 Mo pour tout le corps.
PREINSCRIPTION_PIECE_MAX = int(env.float("PREINSCRIPTION_PIECE_MAX_MO", default=2) * 1024 * 1024)
PREINSCRIPTION_CORPS_MAX = int(env.float("PREINSCRIPTION_CORPS_MAX_MO", default=5) * 1024 * 1024)
API_TIMEOUT_PREINSCRIPTION = env.float("API_TIMEOUT_PREINSCRIPTION", default=20)

# --- Journaux : le jeton de désinscription (S-17) est masqué dans les messages de Django ---
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"masquer_jeton": {"()": "pages.journaux.MasquerJetonDesinscription"}},
    "loggers": {
        "django.request": {"filters": ["masquer_jeton"]},
        "django.security.csrf": {"filters": ["masquer_jeton"]},
    },
}
