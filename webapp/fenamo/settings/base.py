"""Réglages communs à tous les environnements (FENAMO-RDC, application web).

Les valeurs sensibles ou propres à un environnement viennent du fichier `.env`
(voir `.env.example`) ou de variables d'environnement, lues avec django-environ.
Les réglages `dev.py` et `prod.py` complètent ce module.
"""

from datetime import timedelta
from pathlib import Path

import environ

# webapp/ : fenamo/settings/base.py -> fenamo/settings -> fenamo -> webapp
BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR / '.env')

# SECRET_KEY est définie dans dev.py (valeur de développement) et prod.py (obligatoire).

DEBUG = env.bool('DEBUG', default=False)

ALLOWED_HOSTS = env.list('ALLOWED_HOSTS', default=[])
CSRF_TRUSTED_ORIGINS = env.list('CSRF_TRUSTED_ORIGINS', default=[])


# Applications

INSTALLED_APPS = [
    'fenamo.apps.FenamoAdminConfig',  # remplace django.contrib.admin : accès réservé aux SU
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django_htmx',
    'axes',
    'mobapp',
    'compte',
    'coptapp',
    'virtrine',
    'api',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'django_htmx.middleware.HtmxMiddleware',
    'fenamo.htmx.HtmxSessionMessagesMiddleware',
    # Verrouillage (F-07) : avant LoginRequiredMiddleware, lu en base à chaque requête.
    'compte.middleware.VerrouApplicationMiddleware',
    # Après HtmxSessionMessagesMiddleware : sa redirection vers /connexion/ devient un HX-Redirect en HTMX.
    # Toute vue exige la connexion, sauf celles marquées @login_not_required (connexion, santé, /mob/).
    'django.contrib.auth.middleware.LoginRequiredMiddleware',
    'compte.middleware.ChangementMotDePasseMiddleware',
    'fenamo.csp.CspReportOnlyMiddleware',
    'axes.middleware.AxesMiddleware',  # en dernier (documentation django-axes)
]

# Messages en session (jamais dans un cookie : un message peut contenir une information sensible).
MESSAGE_STORAGE = 'django.contrib.messages.storage.session.SessionStorage'

ROOT_URLCONF = 'fenamo.urls'
WSGI_APPLICATION = 'fenamo.wsgi.application'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'fenamo.contexte.textes_interface',
                'fenamo.contexte.coque',
                'fenamo.contexte.droits_menu',
                'fenamo.contexte.compteurs_menu',
                'fenamo.contexte.verrou_application',
            ],
            'libraries': {'design': 'fenamo.balises'},
        },
    },
]


# Base de données : SQLite en développement, MySQL en production.
# Exemple MySQL : DATABASE_URL=mysql://utilisateur:motdepasse@127.0.0.1:3306/base

DATABASES = {
    'default': env.db('DATABASE_URL', default=f'sqlite:///{BASE_DIR / "db.sqlite3"}'),
}
if DATABASES['default']['ENGINE'] == 'django.db.backends.mysql':
    DATABASES['default'].setdefault('OPTIONS', {})['charset'] = 'utf8mb4'


# Mots de passe

# Verrou anti force brute (django-axes) : 5 échecs consécutifs sur le même nom d'utilisateur, d'où qu'ils viennent.
AUTHENTICATION_BACKENDS = [
    'axes.backends.AxesStandaloneBackend',
    'django.contrib.auth.backends.ModelBackend',
]
AXES_FAILURE_LIMIT = env.int('AXES_FAILURE_LIMIT', default=5)
# Blocage par identifiant seul : une attaque qui change d'adresse IP à chaque essai ne contourne plus le verrou (le blocage par adresse IP
# seule est géré à part, IP_ECHECS_MAX). Contrepartie : un tiers peut bloquer 30 minutes un identifiant connu (docs/decisions.md).
AXES_LOCKOUT_PARAMETERS = ['username']
SILENCED_SYSTEM_CHECKS = ['axes.W006']  # blocage par adresse IP seule volontairement plus haut (IP_ECHECS_MAX) : voir ci-dessus
# Nom normalisé (strip + minuscules) : « Admin » et « admin  » comptent pour le même verrou.
AXES_USERNAME_CALLABLE = 'compte.services.verrou.nom_utilisateur_normalise'
# Journal des échecs, base du seuil par adresse IP seule (compte/services/verrou.py).
AXES_ENABLE_ACCESS_FAILURE_LOG = True
# Verrou par adresse IP seule (rotation de pseudos) : seuil plus haut, car plusieurs agents peuvent partager
# une même adresse (cybercafé, antenne de téléphonie).
IP_ECHECS_MAX = env.int('IP_ECHECS_MAX', default=30)
AXES_COOLOFF_TIME = timedelta(minutes=env.int('AXES_COOLOFF_MINUTES', default=30))
AXES_RESET_ON_SUCCESS = True
AXES_LOCKOUT_TEMPLATE = 'compte/verrou.html'

# Durée de validité (jours) du mot de passe initial ou temporaire : au-delà, la connexion est refusée tant qu'un supérieur ne l'a pas réinitialisé.
MOT_DE_PASSE_INITIAL_JOURS = env.int('MOT_DE_PASSE_INITIAL_JOURS', default=7)

# Sessions : expiration après inactivité (secondes), prolongée à chaque requête.
SESSION_COOKIE_AGE = env.int('SESSION_COOKIE_AGE', default=1800)
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'

# Politique de sécurité du contenu, en mode rapport seulement (aucun blocage) le temps de la mettre au point.
# Alpine.js (version standard) exige 'unsafe-eval' ; les styles en ligne sont encore présents dans les gabarits hérités.
CSP_REPORT_ONLY_POLICY = env('CSP_REPORT_ONLY_POLICY', default=(
    "default-src 'self'; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
    "base-uri 'self'; form-action 'self'"
))

AUTH_USER_MODEL = 'compte.Compte'
LOGIN_URL = 'application'
LOGIN_REDIRECT_URL = 'tableau-bord'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]


# Internationalisation

LANGUAGE_CODE = 'fr'
TIME_ZONE = 'Africa/Kinshasa'
USE_I18N = True
USE_TZ = True


# Fichiers statiques et médias (bibliothèques front servies en local, sans CDN)

STATIC_URL = 'static/'
# STATIC_ROOT et MEDIA_ROOT : chemins absolus lus dans .env (§ 7.2) ; en production, mettre les médias
# hors du dossier de l'application pour qu'un déploiement ne les écrase pas.
STATIC_ROOT = Path(env('STATIC_ROOT', default='') or BASE_DIR / 'staticfiles')
STATICFILES_DIRS = [d for d in (BASE_DIR / 'static',) if d.is_dir()]
# Guide utilisateur : textes Markdown dans docs/guide/ ; captures (WebP + captures.json) physiquement dans static/guide/img/, servies sous
# /static/guide/img/ (runserver, WhiteNoise) sans entrée STATICFILES_DIRS (inopérante sous Windows).
GUIDE_DIR = BASE_DIR / 'docs' / 'guide'
GUIDE_IMG_DIR = BASE_DIR / 'static' / 'guide' / 'img'

MEDIA_URL = '/media/'
MEDIA_ROOT = Path(env('MEDIA_ROOT', default='') or BASE_DIR / 'media')
# Pièces et photos des membres : stockage PRIVÉ, hors de la racine web et hors de MEDIA_ROOT (§ 9.4). Jamais servi sous /media/.
PRIVATE_MEDIA_ROOT = Path(env('PRIVATE_MEDIA_ROOT', default='') or BASE_DIR / 'media_prive')
# Taille maximale d'une image téléversée, en Mo (coptapp.validators, § 9.2).
UPLOAD_IMAGE_MAX_MO = env.float('UPLOAD_IMAGE_MAX_MO', default=3)
# Droits hérités (privilege1 à privilege5) pour les comptes SANS nomination active. True : comportement d'avant les rôles (développement,
# transition). False : un compte sans nomination ne voit que sa propre fiche. À passer à False en production quand les nominations sont créées.
FENAMO_DROITS_HERITES = env.bool('FENAMO_DROITS_HERITES', default=True)
# « Valider tout le monde » : nombre maximal de membres validés par appel (le reste est signalé, on relance).
VALIDER_TOUS_PLAFOND = env.int('VALIDER_TOUS_PLAFOND', default=100)
# Déplacement en lot vers une autre association membre (F-24) : membres au plus par opération (tout ou rien au-delà : refus).
DEPLACEMENT_LOT_PLAFOND = env.int('DEPLACEMENT_LOT_PLAFOND', default=100)
# Contenu public du site : taille maximale d'un PDF (documents) et de l'APK de l'application mobile, en Mo.
UPLOAD_PDF_MAX_MO = env.float('UPLOAD_PDF_MAX_MO', default=10)
UPLOAD_APK_MAX_MO = env.float('UPLOAD_APK_MAX_MO', default=80)
# Antirobot de l'inscription mobile (/mob/register/) : inscriptions par heure et par adresse IP.
MOB_INSCRIPTIONS_PAR_HEURE = env.int('MOB_INSCRIPTIONS_PAR_HEURE', default=5)
# Compression sans perte visible des fichiers téléversés (coptapp.services.compression). Les métadonnées des images (EXIF, GPS) sont
# retirées même quand COMPRESSION_ACTIVE est faux. Gain minimal (en %) pour remplacer l'original ; limites du traitement PDF.
COMPRESSION_ACTIVE = env.bool('COMPRESSION_ACTIVE', default=True)
COMPRESSION_JPEG_QUALITE = env.int('COMPRESSION_JPEG_QUALITE', default=85)
COMPRESSION_GAIN_MIN_POURCENT = env.float('COMPRESSION_GAIN_MIN_POURCENT', default=5)
COMPRESSION_PDF_PAGES_MAX = env.int('COMPRESSION_PDF_PAGES_MAX', default=100)
COMPRESSION_PDF_DUREE_MAX_S = env.float('COMPRESSION_PDF_DUREE_MAX_S', default=3)
# PDF : le traitement tourne dans un sous-processus tué à DUREE_MAX + DEMARRAGE (démarrage de Python et de pypdf compris). Au-delà de
# OCTETS_MAX, de PAGES_MAX ou de DUREE_MAX, le PDF est seulement nettoyé (/Info, XMP) au dépôt ; la commande compresser_fichiers_existants
# (cron) le compresse ensuite avec les bornes DIFFERE. Bornes de décompression : par flux, par page, total.
COMPRESSION_PDF_SOUS_PROCESSUS = env.bool('COMPRESSION_PDF_SOUS_PROCESSUS', default=True)
COMPRESSION_PDF_DEMARRAGE_S = env.float('COMPRESSION_PDF_DEMARRAGE_S', default=2)
COMPRESSION_PDF_OCTETS_MAX = env.int('COMPRESSION_PDF_OCTETS_MAX', default=4_000_000)
COMPRESSION_PDF_FLUX_MAX_OCTETS = env.int('COMPRESSION_PDF_FLUX_MAX_OCTETS', default=20_000_000)
COMPRESSION_PDF_FLUX_PAR_PAGE_MAX = env.int('COMPRESSION_PDF_FLUX_PAR_PAGE_MAX', default=50)
COMPRESSION_PDF_TOTAL_MAX_OCTETS = env.int('COMPRESSION_PDF_TOTAL_MAX_OCTETS', default=60_000_000)
COMPRESSION_PDF_DIFFERE_PAGES_MAX = env.int('COMPRESSION_PDF_DIFFERE_PAGES_MAX', default=1000)
COMPRESSION_PDF_DIFFERE_DUREE_MAX_S = env.float('COMPRESSION_PDF_DIFFERE_DUREE_MAX_S', default=60)
# Dépôts d'adhésion avec pièces : plafond GLOBAL par heure (l'API voit l'adresse du serveur du site, pas celle du visiteur).
API_DEPOTS_PIECES_PAR_HEURE = env.int('API_DEPOTS_PIECES_PAR_HEURE', default=30)
# Taille maximale d'une pièce jointe (PDF, JPEG, PNG), en Mo.
UPLOAD_PIECE_MAX_MO = env.float('UPLOAD_PIECE_MAX_MO', default=3)
# Pièces de l'art. 9 d'une association membre : par fichier, et au total par association (en Mo).
UPLOAD_PIECE_ASSOCIATION_MAX_MO = env.float('UPLOAD_PIECE_ASSOCIATION_MAX_MO', default=5)
UPLOAD_PIECES_ASSOCIATION_TOTAL_MAX_MO = env.float('UPLOAD_PIECES_ASSOCIATION_TOTAL_MAX_MO', default=12)
# Conservation des comptages de vérification publique (jours) : purge par « manage.py purger_verifications ».
VERIFICATIONS_CONSERVATION_JOURS = env.int('VERIFICATIONS_CONSERVATION_JOURS', default=365)
# Conservation des demandes d'adhésion du site refusées ou abandonnées, pièces comprises (mois) : purge par « manage.py purger_demandes_abandonnees ».
# 12 mois est une PROPOSITION : durée à fixer par la FENAMO (docs/decisions.md).
DEMANDES_ABANDONNEES_CONSERVATION_MOIS = env.int('DEMANDES_ABANDONNEES_CONSERVATION_MOIS', default=12)
# Alerte d'abus de la vérification publique : au-delà de ce nombre de réponses « inconnu » dans l'heure, une alerte est journalisée et notifiée (0 = pas d'alerte).
VERIFICATION_ALERTE_INCONNU_PAR_HEURE = env.int('VERIFICATION_ALERTE_INCONNU_PAR_HEURE', default=100)

# Pré-enregistrement des demandeurs de carte (F-17, F-20b à F-20e). Durées PROPOSÉES, à fixer par la FENAMO.
PREINSCRIPTION_PIECE_MAX_MO = env.float('PREINSCRIPTION_PIECE_MAX_MO', default=2)
API_PREINSCRIPTION_CORPS_MAX_MO = env.float('API_PREINSCRIPTION_CORPS_MAX_MO', default=5)
PREINSCRIPTION_DEPOTS_PAR_HEURE = env.int('PREINSCRIPTION_DEPOTS_PAR_HEURE', default=600)  # filet global ; le premier verrou est le plafond par antenne (capacité du jour)
PREINSCRIPTION_DEPOTS_JOUR_FACTEUR = env.int('PREINSCRIPTION_DEPOTS_JOUR_FACTEUR', default=5)  # dépôts reçus par antenne et par jour = capacité du jour x ce facteur
PREINSCRIPTION_ECHECS_TELEPHONE_PAR_HEURE = env.int('PREINSCRIPTION_ECHECS_TELEPHONE_PAR_HEURE', default=10)  # échecs (404) par téléphone, suivi/annulation/report confondus
PREINSCRIPTION_ECHECS_TELEPHONE_PAR_JOUR = env.int('PREINSCRIPTION_ECHECS_TELEPHONE_PAR_JOUR', default=30)  # par couple (téléphone, visiteur)
PREINSCRIPTION_ECHECS_TELEPHONE_PAR_JOUR_GLOBAL = env.int('PREINSCRIPTION_ECHECS_TELEPHONE_PAR_JOUR_GLOBAL', default=100)  # filet : par téléphone, tous visiteurs
PREINSCRIPTION_REPORTS_MAX = env.int('PREINSCRIPTION_REPORTS_MAX', default=2)
PREINSCRIPTION_EXPIRATION_JOURS = env.int('PREINSCRIPTION_EXPIRATION_JOURS', default=30)
PREINSCRIPTION_CONSERVATION_CLOTURE_JOURS = env.int('PREINSCRIPTION_CONSERVATION_CLOTURE_JOURS', default=90)
PREINSCRIPTION_CONSERVATION_CONFIRMEE_JOURS = env.int('PREINSCRIPTION_CONSERVATION_CONFIRMEE_JOURS', default=30)
PREINSCRIPTION_CLOTURE_HEURE = env.int('PREINSCRIPTION_CLOTURE_HEURE', default=20)

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Caches : `default` reste en mémoire locale (comportement de Django) ; `limites` sert à la limite de débit de l'API du site et doit
# être partagé entre les processus de Passenger, donc en base. Créer la table une fois : `python manage.py createcachetable`
# (les tests la créent seuls).
CACHES = {
    'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'},
    'limites': {'BACKEND': 'django.core.cache.backends.db.DatabaseCache', 'LOCATION': 'cache_limites'},
}


# Liaison avec le site public (website/) : clé d'accès à l'API et purge du cache.
# Laisser vide tant que le site n'est pas branché.

# Repli de développement : en DEBUG seulement, SITE_API_KEY est acceptée comme clé du site. Les clés réelles sont celles du modèle
# api.CleSite (commande `creer_cle_site`) ; en production (DEBUG faux), SITE_API_KEY n'ouvre plus rien.
SITE_API_KEY = env('SITE_API_KEY', default='')
# Limite de débit de l'API du site, par clé et par minute (fenêtre fixe) : lectures (GET) et dépôts (POST).
SITE_API_LIMITE_GET = env.int('SITE_API_LIMITE_GET', default=300)
SITE_API_LIMITE_POST = env.int('SITE_API_LIMITE_POST', default=30)
# Lettre d'information (F-69) : chemin de la page de désinscription du site ; le lien du CSV = SITE_PUBLIC_URL + ce chemin + <jeton>/
NEWSLETTER_CHEMIN_DESINSCRIPTION = env('NEWSLETTER_CHEMIN_DESINSCRIPTION', default='/lettre/desinscription/')
# Adresse publique (absolue, avec « / » final) des médias servis aux visiteurs : https://app.fenamordc.cd/media/ en production.
# Vide : l'adresse est déduite de la requête (développement). Ne jamais y mettre le stockage privé.
PUBLIC_MEDIA_BASE_URL = env('PUBLIC_MEDIA_BASE_URL', default='')
# Adresse publique du site (QR des cartes de membre : <SITE_PUBLIC_URL>/v/<jeton_qr>/).
# Carte de membre (F-27). Signature du président : fichier statique (image sans arrière-plan), la place reste vide tant qu'il manque.
# Marque « SPÉCIMEN » : 'auto' (hôte local : localhost, 127.0.0.1, ::1, *.localhost, *.test), 'oui' (toujours), 'non' (jamais).
CARTE_SIGNATURE_PRESIDENT = env('CARTE_SIGNATURE_PRESIDENT', default='img/signature-president.png')
CARTE_SPECIMEN = env('CARTE_SPECIMEN', default='auto')

SITE_PUBLIC_URL = env('SITE_PUBLIC_URL', default='https://fenamordc.cd')
SITE_PURGE_URL = env('SITE_PURGE_URL', default='')
SITE_PURGE_SECRET = env('SITE_PURGE_SECRET', default='')


# Journalisation : sortie standard (récupérée par Passenger dans les journaux cPanel)

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'simple': {'format': '{asctime} {levelname} {name} {message}', 'style': '{'},
    },
    'filters': {
        # Audit F4 : ni identifiant de membre ni jeton de QR dans les journaux (chemins /api/v1/site/verifier/… et /v/…)
        'masquer_verification': {'()': 'fenamo.journal.MasquerVerificationPublique'},
    },
    'handlers': {
        'console': {'class': 'logging.StreamHandler', 'formatter': 'simple', 'filters': ['masquer_verification']},
    },
    'root': {'handlers': ['console'], 'level': env('LOG_LEVEL', default='INFO')},
}

# Paiement en ligne (F-65) : fournisseur « flexpaie » ou « simulation » (simulation : DEBUG seulement ; `check --deploy` échoue sinon).
# Vide = « simulation » en DEBUG, « flexpaie » sinon. Identifiants FlexPaie : uniquement dans .env.
PAIEMENT_FOURNISSEUR = env('PAIEMENT_FOURNISSEUR', default='')
PAIEMENT_DELAI_EXPIRATION_MINUTES = env.int('PAIEMENT_DELAI_EXPIRATION_MINUTES', default=60)
FLEXPAIE_URL = env('FLEXPAIE_URL', default='')
FLEXPAIE_MARCHAND = env('FLEXPAIE_MARCHAND', default='')
FLEXPAIE_JETON = env('FLEXPAIE_JETON', default='')
FLEXPAIE_SECRET_RAPPEL = env('FLEXPAIE_SECRET_RAPPEL', default='')
FLEXPAIE_URL_RAPPEL = env('FLEXPAIE_URL_RAPPEL', default='')
FLEXPAIE_DELAI_SECONDES = env.float('FLEXPAIE_DELAI_SECONDES', default=10)
