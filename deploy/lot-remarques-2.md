# Déploiement du lot « remarques 2 » (compléments au pré-enregistrement)

Fonctions : F-17b (jours fériés annuels), F-20b (nouveau code de suivi), F-27 (carte de membre, 9 par page), **F-69** (lettre d'information, collecte), **S-17** (inscription à la lettre), **S-18** (Config du site) et **S-19** (administration technique), S-12 (bandeau « Service ralenti » supprimé).
Décisions : `webapp/docs/decisions.md`, entrées du 2026-12-02. Ce document complète `deploy/lot-preinscription.md` (même convention : `UTILISATEUR`, `APP`, `SITE`) ; **l'utilisateur** lance chaque commande, rien n'est fait à distance.

## 1. Ordre de déploiement : le site d'abord

1. **Site (`website/`) en premier** : il valide le code de suivi reçu dans la réponse 201 selon les deux formats (`K482915` et l'ancien `PRE-XXXXX-XXXXX`). Un site ancien refuserait un code du nouveau format.
2. Application web ensuite (`webapp/`).
3. Entre les deux, le site continue de fonctionner avec l'ancienne API (les anciens codes restent acceptés). L'inverse (application d'abord) casserait le dépôt de pré-enregistrement.

## 2. Variables `.env`

`webapp/.env` (voir `webapp/.env.example`) :

| Variable | Défaut | Rôle |
|---|---|---|
| `PREINSCRIPTION_ECHECS_TELEPHONE_PAR_HEURE` | 10 | échecs par heure et par couple (téléphone, visiteur) ; 429 au-delà |
| `PREINSCRIPTION_ECHECS_TELEPHONE_PAR_JOUR` | 30 | échecs par jour et par couple (téléphone, visiteur) |
| `PREINSCRIPTION_ECHECS_TELEPHONE_PAR_JOUR_GLOBAL` | 100 | filet : échecs par jour et par téléphone, tous visiteurs confondus |
| `NEWSLETTER_CHEMIN_DESINSCRIPTION` | `/lettre/desinscription/` | chemin de la page du site ; lien du CSV = `SITE_PUBLIC_URL` + chemin + `<jeton>/` |
| `SITE_PUBLIC_URL` | `https://fenamordc.cd` | adresse publique du site, avec `https://`, sans `/` final |

`website/.env` (voir `website/.env.example`) :

| Variable | Rôle |
|---|---|
| `NEWSLETTER_LIMITE_IP`, `NEWSLETTER_LIMITE_FENETRE` | inscriptions par adresse IP et durée de la fenêtre en secondes (5 et 86400 dans l'exemple) |
| `NEWSLETTER_DESINSCRIPTION_LIMITE_IP` | POST de désinscription par IP et par heure (10 par défaut) |

**Relever `SITE_API_LIMITE_POST`** (30 par défaut, par minute et par clé, dans `webapp/.env`) : le site relaie désormais aussi les inscriptions à la lettre et les désinscriptions. Valeur de départ conseillée : voir `deploy/lot-preinscription.md` § 3.3, puis ajouter la marge pour ces deux nouveaux POST.

## 3. Migrations

Sauvegarder la base et `media_prive/` d'abord (`deploy/lot-preinscription.md` § 7).

| Migration | Nature | Effet | Retour arrière |
|---|---|---|---|
| `coptapp/0079_feries_annuels` | **DONNÉES** | ajoute `JourFerme.annuel`, `ExceptionFerie`, et **supprime 54 lignes** de fériés ponctuels préchargés (2026 à 2032), remplacées par 9 fériés annuels sans date de fin | réversible **jusqu'en 2032** (les 54 lignes sont recréées) ; au-delà, des années ne seraient pas recréées |
| `virtrine/0024_abonne_newsletter` | schéma | crée `AbonneNewsletter` | `migrate virtrine 0023` supprime la table (perte des abonnés) |

**Essayer 0079 sur une copie MySQL, dans les deux sens, avant la production** :

1. Importer la dernière sauvegarde dans une base de test (jamais la base de production).
2. `python manage.py migrate coptapp 0079 --settings=fenamo.settings.prod` ; contrôler : 9 fériés annuels, aucun doublon, les fériés ajoutés à la main sont conservés.
3. `python manage.py migrate coptapp 0078 --settings=fenamo.settings.prod` ; contrôler : 54 lignes recréées (comparer avec la copie d'origine).
4. Rejouer `migrate coptapp 0079`, puis `migrate virtrine 0024`.
5. Ensuite seulement, sur la production : `python manage.py migrate --settings=fenamo.settings.prod`, puis `touch APP/tmp/restart.txt`.

## 4. Site : base locale et accès technique (S-18, S-19)

Voir l'annexe de `deploy/lot-preinscription.md`. En résumé, dans le virtualenv du site :

1. `python manage.py migrate --settings=site_fenamo.settings.prod`
2. `python manage.py createsuperuser --settings=site_fenamo.settings.prod` : seul compte de `https://fenamordc.cd/gestion-technique/` (« Config du site »).
3. `touch SITE/tmp/restart.txt`.

## 5. En-tête `X-Visiteur`

Le site envoie `X-Visiteur` (HMAC salé du préfixe IP /24 IPv4 ou /64 IPv6, 32 caractères hexadécimaux) à l'API sur les appels de suivi, d'annulation et de report ; l'application s'en sert pour compter les échecs par couple (téléphone, visiteur). Absent ou invalide : `inconnu`. Vérifier que le proxy ou le pare-feu éventuel ne supprime pas cet en-tête.

## 6. Journaux d'accès et lettre d'information

Le lien de désinscription `https://fenamordc.cd/lettre/desinscription/<jeton>/` contient le jeton dans le chemin : **les journaux d'accès Apache enregistrent donc cette adresse** (inévitable pour un lien cliqué dans un e-mail). Le jeton ne sert qu'à se désinscrire, la désinscription se confirme par un bouton (POST). Limiter l'accès aux journaux (cPanel : « Raw Access ») au personnel technique et ne pas les recopier. Le code de suivi, lui, reste dans le fragment `#code=` du lien de suivi et n'apparaît pas dans les journaux.

## 7. Liste de contrôle

Avant :
- [ ] Sauvegarde base + `media_prive/` faite et testée ; 0079 essayée sur copie MySQL dans les deux sens.
- [ ] `.env` des deux projets complétés (§ 2), `SITE_API_LIMITE_POST` relevé.

Après :
- [ ] Site déployé en premier, puis application ; `tmp/restart.txt` touché pour chacun.
- [ ] Un dépôt de test renvoie un code `K482915` (affiché « K 482 915 ») et le suivi fonctionne avec ou sans espaces ; un ancien code `PRE-…` est encore accepté.
- [ ] Jours fériés : 9 fériés annuels visibles, un férié de décembre bloque les rendez-vous de l'année suivante.
- [ ] Une inscription de test à la lettre, puis sa désinscription par le lien du CSV (F-69) ; la même réponse s'affiche pour un e-mail déjà inscrit.
- [ ] `/gestion-technique/` accessible au seul superutilisateur du site ; aucun bandeau « Service ralenti » ne s'affiche.
- [ ] Impression de cartes : 9 par page, verso avec filigrane, case « Imprimer aussi le verso » cochée.

Retour arrière : code précédent des deux projets (application d'abord, puis site) ; `migrate virtrine 0023` et `migrate coptapp 0078` seulement en dernier recours, après sauvegarde.
