# Site public FENAMO-RDC

Site public (`fenamordc.cd`) qui ne passe que par l'API de l'application web. Référence : `docs/cahier-des-charges-site-web.md`.

## Installation locale

```bash
cd website
python -m venv .venv && source .venv/bin/activate      # Windows : .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                    # SECRET_KEY peut rester vide en dev
python manage.py migrate                                # crée var/ et la base locale (sessions)
python manage.py runserver 8001
```

Le site est alors sur http://localhost:8001. Le port 8001 peut être occupé par un autre programme : choisir un autre port (`runserver 8002`) et adapter `SITE_URL` dans `.env`.

L'application web (API) doit tourner sur `localhost:8000` pour que les contenus s'affichent ; sinon le site passe en mode dégradé (dernier contenu en cache, messages « service momentanément indisponible »).

## Tests

```bash
pytest
```

L'API est toujours simulée ; aucun appel réseau réel n'est possible en test.

## Langues

Les fichiers `locale/*/LC_MESSAGES/django.po` et leurs `django.mo` compilés sont **versionnés** : Django n'active `ln`, `lua` et `kg` que si un `.mo` existe. Recompiler après modification :

```bash
python manage.py makemessages -l ln -l sw -l lua -l kg
python tools/compile_mo.py          # ou compilemessages si GNU gettext est installé
```

Les langues proposées se règlent avec `ACTIVE_LANGUAGES` (le français est toujours actif). Une langue inactive redirige (302) vers la version française.

## Purge du cache (contrat pour l'application web)

`POST /_purge/` (hors préfixe de langue, sans CSRF). En-têtes : `X-Purge-Horodatage` (secondes Unix ; `X-Purge-Timestamp` reste accepté) et `X-Purge-Signature` = HMAC-SHA256 hexadécimal de cet horodatage avec `PURGE_SECRET` (le même secret que `SITE_PURGE_SECRET` de webapp, dont `SITE_PURGE_URL` vise `https://fenamordc.cd/_purge/`). Réponses : 204 (copies fraîches vidées, copies de secours conservées), 403 (signature fausse, absente, horodatage à plus de 300 s, signature déjà utilisée), 429 (plus de 10 appels par minute).

## Mode dégradé et verrou F-07

Panne : dernière copie servie sans bandeau. Verrou (503 `statut: suspendu`) : même copie, sans renouvellement, bandeau « Plateforme momentanément fermée », aucun appel de données pendant le verrou (une sonde de `/api/v1/sante/` toutes les `API_SANTE_INTERVALLE` secondes). Détails : `webapp/docs/api/erreurs.md`.

## Lot 3 : annuaire, vérification, adhésion, suivi, paiement (S-02 à S-06)

- `/associations/` et `/associations/<slug>/` (cache 1 h), `/verifier/` et `/v/<jeton>/` (jamais de cache, `noindex`, 20 vérifications par heure et par IP puis captcha local), `/adhesion/` (3 étapes, session de 2 h), `/adhesion/suivi/` (POST seulement), `/adhesion/paiement/` et `/adhesion/paiement/<ref>/` (seulement si `paiement_en_ligne` est vrai dans `config/`).
- Réglages `.env` : `VERIFICATION_LIMITE_IP`, `ADHESION_LIMITE_IP`, `SUIVI_LIMITE_IP`, `PAIEMENT_LIMITE_IP`, `PIECES_TAILLE_MAX_MO`, `PIECES_TOTAL_MAX_MO`, `DEPOTS_DIR`, `DEPOTS_DUREE_MAX`, `API_TIMEOUT_ADHESION` ; l'adresse IP est `REMOTE_ADDR` par défaut. Derrière N proxys de confiance (`CONTACT_PROXY_COUNT=N`), le site lit dans `CONTACT_IP_HEADER` (`HTTP_X_FORWARDED_FOR`) l'adresse située N rangs depuis la droite : chaque proxy de confiance ajoute à droite l'adresse qui l'a contacté, tout ce qui est à gauche est écrit par le visiteur et n'est jamais lu. `CONTACT_PROXY_COUNT=0` (défaut) ignore l'en-tête. Mal réglé (N trop petit), la limite frappe tous les visiteurs ensemble ; trop grand, l'adresse retombe sur `REMOTE_ADDR`.
- Captcha (S-03) : image PNG générée par le site (aucune dépendance, aucun service extérieur), usage unique, valable 3 minutes ; une adresse est bloquée `CAPTCHA_BLOCAGE` secondes après `CAPTCHA_MAX_ECHECS` réponses fausses ou `CAPTCHA_MAX_DEMANDES` images demandées dans `CAPTCHA_FENETRE` secondes.
- Pièces de l'adhésion : déposées dans `var/depots/` (nom aléatoire) entre les étapes, transmises à l'API puis effacées à l'envoi (succès ou erreur). **Cron conseillé** (toutes les heures) pour les dépôts abandonnés : `python manage.py purger_depots`.
- La session du formulaire d'adhésion (`sessionid`, 2 h) utilise la base SQLite locale : `python manage.py migrate` est nécessaire.

## Traductions

`python tools/extraire_messages.py` met à jour les cinq `django.po` depuis les gabarits (sans GNU gettext), puis `python tools/compile_mo.py`. Une langue n'est proposée que si la configuration de l'API l'active **et** si son `.po` est complet. Lingala : les lettres ɛ et ɔ demandent un sous-ensemble de police « latin étendu » le jour de l'activation.

## Contenus

`docs/contenu/statuts-extraits.md` : extraits de la charte (références d'articles) d'où viennent les textes de la page « La FENAMO-RDC », du comité, de l'adhésion et des mentions. La page Confidentialité est un projet à valider par la FENAMO.

## Administration technique (S-18)

Config du site (adresse de l'application, délai d'appel, durées de cache, coordonnées, carte Google Maps de la page Contact) : `/gestion-technique/`, réservée au superutilisateur. Jamais `/admin/`, aucun lien depuis le site, pages `noindex`.

```bash
python manage.py migrate
python manage.py createsuperuser   # le seul compte autorisé ; le créer en local sur le serveur (terminal cPanel), mot de passe long
```

Les champs vides de la Config retombent sur le `.env`. `SITE_API_KEY` reste dans `.env`. Le changement d'adresse de l'API s'applique en moins d'une minute, sans redémarrage.

## Production (cPanel, Passenger)

- Réglages : `site_fenamo.settings.prod` (déjà choisi par `passenger_wsgi.py`).
- `.env` : `SECRET_KEY` (50 caractères au moins), `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `API_BASE_URL` en https, `SITE_API_KEY`, `PURGE_SECRET`. Le démarrage échoue si l'un d'eux est absent ou invalide.
- `pip install -r requirements.txt`, puis `python manage.py migrate`, `python manage.py createsuperuser` (administration technique, voir plus haut) et `python manage.py collectstatic --noinput`. `SESSION_COOKIE_SECURE` et `CSRF_COOKIE_SECURE` sont actifs en production.
- Fichiers statiques : servis par **WhiteNoise** depuis `staticfiles/` (même choix que `webapp`), sans configuration Apache particulière.
- `var/` (base SQLite des sessions et cache fichiers) est créé au démarrage et n'est pas versionné.

## Logo

`docs/logo/logo.png` : logo officiel de la FENAMO-RDC, à ne jamais déformer ni recolorer.
