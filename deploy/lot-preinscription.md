# Déploiement du lot « pré-enregistrement des demandeurs de carte »

Fonctions : F-17, F-17b, F-20b à F-20e (application web) et S-14 à S-16 (site). Décisions : `webapp/docs/decisions.md`, entrée du 2026-11-30.
**Compléments du 2026-12-02** (F-69, S-17, S-18 et S-19, nouveau code de suivi, fériés annuels, cartes à 9 par page) : voir `deploy/lot-remarques-2.md` (migrations `coptapp/0079_feries_annuels` et `virtrine/0024_abonne_newsletter`, variables `.env`, site déployé avant l'application).
Ce document complète le guide général de déploiement cPanel ; il ne s'exécute pas tout seul : **l'utilisateur** lance chaque commande, rien n'est fait à distance.

Dans tout ce document, `UTILISATEUR` est le compte cPanel, `APP` le dossier de l'application web (par exemple `/home/UTILISATEUR/app.fenamordc.cd`)
et `SITE` celui du site. Le dossier du virtualenv cPanel (`/home/UTILISATEUR/virtualenv/...`) est celui que cPanel affiche dans « Setup Python App ».

## 1. Ce que contient le lot

| Élément | Où | Effet en production |
| --- | --- | --- |
| Migrations `0077` (tables `ConfigPreinscriptionAntenne`, `JourFerme`, `Preinscription`, colonne `Membre.origine`), `0078` (jours fériés 2026 à 2032) | `webapp/coptapp/migrations/` | Additives. L'ancien code les ignore ; `Membre.origine` a une valeur par défaut (`interne`). |
| Commandes `cloturer_rendez_vous`, `purger_preinscriptions` | `webapp/coptapp/management/commands/` | À brancher en cron (§ 5). |
| Points d'accès `/api/v1/site/preinscription/...` | `webapp/api/` | Protégés par la clé du site ; pièces en `multipart`. |
| Pages `/preinscription/...` | `website/` | Relais en mémoire, aucune écriture de pièce sur disque. |
| Dossier privé `PRIVATE_MEDIA_ROOT/preinscription/` | disque | Photos et pièces d'identité des demandeurs (§ 6). |

**Rien n'est visible du public tant qu'un validateur d'antenne n'a pas ouvert l'accueil** : `ConfigPreinscriptionAntenne.actif` est faux par défaut. C'est le
« interrupteur » naturel du lot (voir le retour arrière, § 9).

## 2. Ordre de déploiement

1. **Prérequis** : la reprise des identifiants F-20 (migrations `0073` à `0076`, `webapp/docs/reprise-identifiants-membres.md`) est déjà jouée en production. Sinon, la jouer d'abord.
2. Sauvegarde complète (§ 7) **avant** toute migration.
3. Essai à blanc des migrations sur une **copie MySQL** (§ 4). Pas de production tant que cet essai n'est pas réussi.
4. Déployer `webapp/` (code, `.env`, `migrate`, `collectstatic`, redémarrage), puis les crons, puis vérifier (§ 8.2).
5. Déployer `website/` **après** l'application web, puis vérifier le parcours complet.
6. Faire valider par la FENAMO les points du § 10 **avant** d'ouvrir l'accueil d'une première antenne.
7. Ouvrir une antenne pilote, observer une semaine, puis ouvrir les suivantes.

## 3. Variables `.env`

Ne jamais recopier de valeur réelle dans un dépôt. Les modèles commentés sont `webapp/.env.example` et `website/.env.example`.

### 3.1 `webapp/.env`

| Variable | Défaut | Rôle | À décider |
| --- | --- | --- | --- |
| `PREINSCRIPTION_PIECE_MAX_MO` | 2 | plafond d'une pièce (photo, pièce d'identité) après compression par le navigateur | non |
| `API_PREINSCRIPTION_CORPS_MAX_MO` | 5 | plafond du corps total d'un dépôt (champs + 2 pièces) ; **doit rester égal** à `PREINSCRIPTION_CORPS_MAX_MO` du site | non |
| `PREINSCRIPTION_DEPOTS_PAR_HEURE` | 120 | plafond global de dépôts par heure, toutes antennes | oui, FENAMO |
| `PREINSCRIPTION_REPORTS_MAX` | 2 | reports que le demandeur peut demander lui-même | non (décidé) |
| `PREINSCRIPTION_EXPIRATION_JOURS` | 30 | jours après l'absence avant expiration | non (recommandation retenue) |
| `PREINSCRIPTION_CONSERVATION_CLOTURE_JOURS` | 90 | jours de conservation après la clôture (absent, annulé, expiré) | **oui, FENAMO** |
| `PREINSCRIPTION_CONSERVATION_CONFIRMEE_JOURS` | 30 | jours de conservation après la création de la fiche membre (confirmé) | **oui, FENAMO** |
| `PREINSCRIPTION_CLOTURE_HEURE` | 20 | heure de Kinshasa à partir de laquelle `cloturer_rendez_vous` clôt aussi le jour même | non |
| `SITE_API_LIMITE_POST` | 30 | dépôts (POST) par minute **et par clé** | **à relever** (§ 3.3) |
| `PRIVATE_MEDIA_ROOT` | `APP/media_prive` | dossier privé des pièces, **hors** de la racine web | oui, chemin absolu (§ 6) |
| `SITE_API_KEY`, clés créées par `creer_cle_site` | — | clé du site | déjà en place |

Le plafond de dépôts **par antenne et par jour** (décision du 2026-11-30) n'a pas encore de variable `.env` : voir le § 10.

### 3.2 `website/.env`

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `PREINSCRIPTION_LIMITE_IP` | 3 | dépôts acceptés par adresse IP et par fenêtre |
| `PREINSCRIPTION_LIMITE_FENETRE` | 86400 | fenêtre en secondes (un jour) |
| `PREINSCRIPTION_SUIVI_LIMITE_IP` | 30 | essais de suivi par IP et par fenêtre (se reporter à `website/services/preinscription.py` pour les actions liées) |
| `PREINSCRIPTION_PIECE_MAX_MO` | 2 | plafond d'une pièce relayée (égal à celui de l'application web) |
| `PREINSCRIPTION_CORPS_MAX_MO` | 5 | plafond de l'envoi complet (égal à `API_PREINSCRIPTION_CORPS_MAX_MO`) |
| `API_TIMEOUT_PREINSCRIPTION` | 20 | délai de l'envoi avec images, en secondes (les autres appels gardent `API_TIMEOUT`, 5 s) |
| `CACHE_TTL_PREINSCRIPTION` | 300 | cache de la liste des antennes ouvertes, en secondes |
| `CONTACT_PROXY_COUNT`, `CONTACT_IP_HEADER` | 0, `HTTP_X_FORWARDED_FOR` | **à régler avec soin** : les limites par IP ne valent que si l'adresse du visiteur est bien lue (§ 3.3) |

### 3.3 Limites, clé unique et adresse IP

- **Une seule clé pour tous les visiteurs** : le site appelle l'API avec sa clé ; l'API compte donc **tous** les dépôts du site dans un seul compteur
  (`SITE_API_LIMITE_POST` par minute). Les POST comprennent contact, adhésion, paiement, pré-enregistrement, suivi, report et annulation. Avec la valeur par défaut
  (30), quelques visiteurs simultanés suffisent à provoquer des réponses 429 pour tout le monde. **Relever la valeur en production** (proposition de départ : 120,
  à ajuster d'après le journal) ; la protection individuelle contre l'abus reste assurée par les limites par IP du site (`PREINSCRIPTION_LIMITE_IP`…) et par le captcha.
- **Adresse IP du visiteur** : si le site est derrière un mandataire (proxy) cPanel, `REMOTE_ADDR` peut être l'adresse du mandataire : tous les visiteurs partageraient alors
  la limite « 3 dépôts par jour » et seuls trois pré-enregistrements par jour passeraient. Vérifier avec deux téléphones sur deux réseaux différents (§ 8.3) et, au besoin,
  régler `CONTACT_PROXY_COUNT` (nombre de rangs depuis la droite dans `CONTACT_IP_HEADER`). Ne jamais mettre une valeur sans avoir constaté l'en-tête réel.
- **Taille de requête du serveur** : le corps d'un dépôt atteint 5 Mo. Vérifier que `LimitRequestBody` (Apache / LiteSpeed, cPanel) accepte au moins 6 Mo pour le site **et** pour l'application web.
  Une limite plus basse coupe la requête avant Django : le visiteur voit une erreur de réseau, pas le message d'erreur du site.
- **Heure** : l'application calcule les jours en heure de Kinshasa (`TIME_ZONE = 'Africa/Kinshasa'`, UTC+1, sans changement d'heure), quel que soit le fuseau du serveur.

## 4. Migrations 0077 et 0078 : à jouer et à rejouer sur une copie MySQL

MySQL ne rend pas le DDL transactionnel : une migration interrompue laisse un état partiel. **Ne jamais découvrir un problème en production.**

Essai sur une copie, depuis `APP`, virtualenv activé :

1. Dans cPanel (« MySQL Databases »), créer une base **vide** de test (`UTILISATEUR_essai`, utf8mb4) et lui donner un utilisateur. Ne jamais pointer l'essai sur la base de production.
2. Exporter la production : `mysqldump --single-transaction --default-character-set=utf8mb4 -u UTILISATEUR_prod -p UTILISATEUR_base > /home/UTILISATEUR/sauvegardes/avant-0077.sql`
3. Importer dans la base de test : `mysql --default-character-set=utf8mb4 -u UTILISATEUR_essai -p UTILISATEUR_essai < /home/UTILISATEUR/sauvegardes/avant-0077.sql`
4. Préparer un `.env` d'essai (copie de `.env`, avec `DATABASE_URL=mysql://UTILISATEUR_essai:MOTDEPASSE@127.0.0.1:3306/UTILISATEUR_essai` et un `PRIVATE_MEDIA_ROOT` d'essai). Lancer les commandes ci-dessous avec ce `.env`, jamais avec celui de production.
5. Contrôler le plan : `python manage.py showmigrations coptapp | tail -8` (0076 cochée, 0077 et 0078 vides), puis `python manage.py migrate coptapp --plan`.
6. **Jouer** : `time python manage.py migrate coptapp --settings=fenamo.settings.prod`. Noter la durée. Vérifier : 63 lignes de jours fériés nationaux (9 jours par an sur 2026 à 2032) :
   `python manage.py shell --settings=fenamo.settings.prod -c "from coptapp.models import JourFerme; print(JourFerme.objects.filter(antenne__isnull=True).count())"`
7. **Rejouer** (retour arrière puis remontée) : `python manage.py migrate coptapp 0076 --settings=fenamo.settings.prod`, puis `python manage.py migrate coptapp --settings=fenamo.settings.prod`.
   Le retour à 0076 supprime les trois tables et `Membre.origine` ; la remontée doit recréer les mêmes éléments et les mêmes fériés **sans erreur ni doublon**.
8. Vérifier que le schéma colle au code : `python manage.py makemigrations --check --dry-run --settings=fenamo.settings.prod` ne doit rien proposer.
9. Lancer les contrôles : `python manage.py check --deploy --settings=fenamo.settings.prod`, `python manage.py cloturer_rendez_vous --simulation --settings=fenamo.settings.prod`, `python manage.py purger_preinscriptions --simulation --settings=fenamo.settings.prod`.
10. Supprimer la base de test **et** son utilisateur, ainsi que le `.env` d'essai (il contient un mot de passe de base).

Pièges à surveiller dans le résultat : une erreur « Specified key was too long » (index sur un champ texte en utf8mb4), un « Duplicate entry » sur `jourferme_date_antenne_unique` à la remontée,
ou une durée de 0077 anormalement longue (l'ajout de `Membre.origine` réécrit la table des membres : prévoir plusieurs minutes si elle est grosse). Noter les durées mesurées pour fixer la fenêtre de la production.

Production : seulement après un essai propre, hors des heures d'usage, application **verrouillée** si la durée l'exige (verrouillage F-07, réservé aux SU), avec la sauvegarde du § 7 faite juste avant :
`python manage.py migrate --settings=fenamo.settings.prod`.

## 5. Tâches cron (cPanel, « Cron Jobs »)

Les deux commandes sont **rejouables sans risque** : une exécution manquée est rattrapée par la suivante. `manage.py` utilise `fenamo.settings.dev` par défaut :
**toujours passer `--settings=fenamo.settings.prod`** dans le cron.

Vérifier d'abord le fuseau du serveur (une fois, dans le « Terminal » cPanel) : `date` puis `date -u`. Kinshasa est UTC+1 toute l'année.

```text
# Clôture des rendez-vous : chaque soir à 21 h 00, heure de Kinshasa (après PREINSCRIPTION_CLOTURE_HEURE, 20 h par défaut).
#   Serveur à l'heure de Kinshasa (UTC+1) :
0 21 * * * cd /home/UTILISATEUR/app.fenamordc.cd && /home/UTILISATEUR/virtualenv/app.fenamordc.cd/3.XX/bin/python manage.py cloturer_rendez_vous --settings=fenamo.settings.prod >> /home/UTILISATEUR/journaux/cloturer_rendez_vous.log 2>&1
#   Serveur en UTC (21 h à Kinshasa = 20 h UTC) : remplacer « 0 21 » par « 0 20 ».

# Purge RGPD des pré-enregistrements et de leurs pièces : chaque nuit à 2 h 30 (l'heure exacte importe peu).
30 2 * * * cd /home/UTILISATEUR/app.fenamordc.cd && /home/UTILISATEUR/virtualenv/app.fenamordc.cd/3.XX/bin/python manage.py purger_preinscriptions --settings=fenamo.settings.prod >> /home/UTILISATEUR/journaux/purger_preinscriptions.log 2>&1
```

- Remplacer `3.XX` par la version affichée dans « Setup Python App » et vérifier que le chemin de l'interpréteur existe (`ls /home/UTILISATEUR/virtualenv/app.fenamordc.cd/`).
- Créer le dossier des journaux **hors** de la racine web : `mkdir -p /home/UTILISATEUR/journaux`. Les sorties ne contiennent que des nombres (absents, expirés, purgés), jamais de donnée personnelle.
- **L'heure de clôture compte** : `cloturer_rendez_vous` ne clôt le jour même qu'à partir de `PREINSCRIPTION_CLOTURE_HEURE` (heure de Kinshasa). Lancé plus tôt, il ne clôt que les jours **passés** (sans erreur), et le rendez-vous du jour reste « à accueillir » jusqu'au lendemain soir.
  Si vous changez cette heure, déplacez le cron en conséquence (toujours **après** l'heure de clôture).
- La même commande envoie la notification de synthèse quotidienne aux agents des antennes ; la lancer **une seule fois** par soir (pas de doublon de cron).
- Essai manuel avant d'activer les crons : lancer chaque commande avec `--simulation`. Elle n'écrit rien et affiche les nombres concernés.
  `python manage.py cloturer_rendez_vous --simulation --settings=fenamo.settings.prod` / `python manage.py purger_preinscriptions --simulation --settings=fenamo.settings.prod`.
- Après la première nuit : lire les deux journaux et vérifier une ligne par commande, sans traceback.
- Les crons déjà en place (`purger_verifications`, `purger_demandes_abandonnees`, `relancer_paiements_en_attente`, `alertes_mandats`, `clearsessions`) ne changent pas.

## 6. Stockage privé des pièces

Les photos et pièces d'identité des demandeurs sont rangées dans `PRIVATE_MEDIA_ROOT/preinscription/`, **jamais** sous `/media/` ni dans `public_html`.

1. **Emplacement** : `PRIVATE_MEDIA_ROOT=/home/UTILISATEUR/app.fenamordc.cd/media_prive` (chemin absolu, dans `.env`), à l'extérieur du dossier que le serveur web publie (`public_html` ou la racine de domaine du sous-domaine).
   Vérifier que le sous-domaine `app.fenamordc.cd` ne publie pas `APP` lui-même : une URL de test `https://app.fenamordc.cd/media_prive/preinscription/` doit répondre 404, pas 403 ni un listing.
2. **Droits** : le dossier appartient au compte cPanel qui exécute Passenger et les crons. `chmod 700 media_prive` ; les fichiers créés par l'application doivent rester `600` ou `640` au plus.
   Ne jamais mettre `777` ni `755` sur ce dossier.
3. **Accès** : uniquement par la vue contrôlée `/fichiers/preinscription/<id>/<champ>/` (connexion, rôle, périmètre : l'AT voit les pièces de toutes les demandes de **son antenne**, le VA celles de son antenne, les niveaux supérieurs celles de leur périmètre).
   `/fichiers/` doit passer par Passenger, jamais par un alias statique.
4. **Sauvegarde** : le dossier entier `media_prive/` est dans la sauvegarde (§ 7). Il contient des données personnelles : l'archive reste hors de la racine web, avec les mêmes droits.
5. **Purge** : `purger_preinscriptions` supprime la ligne **et** les fichiers. Contrôle mensuel : le nombre de fichiers du dossier doit égaler le nombre de pièces référencées en base.
   `find /home/UTILISATEUR/app.fenamordc.cd/media_prive/preinscription -type f | wc -l`, à comparer à
   `python manage.py shell --settings=fenamo.settings.prod -c "from coptapp.models import Preinscription as P; print(P.objects.exclude(photo='').count() + P.objects.exclude(piece_identite='').count())"`
   (les colonnes vides sont `''` ou `NULL` selon l'historique : au besoin, ajouter `.exclude(photo__isnull=True)`). Un écart durable signale des fichiers orphelins à examiner **avant** toute suppression à la main.
6. **Espace disque** : une pièce compressée pèse environ 300 Ko, au plus 2 Mo. À titre d'ordre de grandeur, 1 000 pré-enregistrements avec deux pièces représentent environ 600 Mo avant purge ; surveiller le quota cPanel.
7. **Aucune pièce sur le site** : le site relaie en mémoire. Si un fichier de pièce apparaît sous `SITE/var/` ou `SITE/tmp/`, c'est une anomalie à signaler.

## 7. Sauvegarde et restauration (spécifiques au lot)

Sauvegarde **avant** la migration et ensuite à la fréquence habituelle : base MySQL (`mysqldump --single-transaction --default-character-set=utf8mb4`), `media/`, **`media_prive/`**, `.env` (copié à part, jamais dans l'archive publique).
Voir aussi `webapp/docs/exploitation-pieces-privees-et-mobile.md` § 4.

- **Restauration d'une base ancienne** : elle **ressuscite** des pré-enregistrements que la purge avait effacés. Après toute restauration, relancer **immédiatement**
  `python manage.py purger_preinscriptions --settings=fenamo.settings.prod` (d'abord avec `--simulation`) pour que la conservation de 90 / 30 jours soit de nouveau respectée.
- **Durée de conservation des sauvegardes** : une sauvegarde garde les données au-delà de la purge. Fixer une durée de conservation des archives (par exemple 30 jours glissants) ; **à faire valider par la FENAMO** (§ 10).
- **Cohérence** : restaurer la base et `media_prive/` de la **même date**. Une base plus récente que les fichiers laisse des pièces manquantes (les liens de pièces ne s'ouvrent plus) ;
  des fichiers plus récents que la base laissent des orphelins (contrôle du § 6, point 5).

## 8. Listes de contrôle

### 8.1 Avant la mise en production

- [ ] Reprise des identifiants F-20 jouée (migrations 0073 à 0076) et vérifiée.
- [ ] Sauvegarde complète faite et **ouverte** pour vérification (base, `media/`, `media_prive/`, `.env`).
- [ ] Essai des migrations 0077 et 0078 sur copie MySQL : montée, retour à 0076, remontée, `makemigrations --check` propre (§ 4). Durées notées.
- [ ] `python manage.py check --deploy --settings=fenamo.settings.prod` sans avertissement bloquant.
- [ ] `python manage.py collectstatic --noinput --settings=fenamo.settings.prod` réussi.
- [ ] `.env` de `webapp/` : tableau du § 3.1 complété ; **`SITE_API_LIMITE_POST` relevé** ; durées de conservation confirmées par la FENAMO ; `PRIVATE_MEDIA_ROOT` absolu et hors racine web.
- [ ] `.env` de `website/` : tableau du § 3.2 ; tailles identiques à celles de l'application web ; `CONTACT_PROXY_COUNT` vérifié.
- [ ] `LimitRequestBody` d'au moins 6 Mo sur les deux domaines.
- [ ] Dossier `media_prive/` en `700`, non publié par le serveur (§ 6).
- [ ] Dossier de journaux de cron créé, hors racine web.
- [ ] Points du § 10 validés par la FENAMO (au minimum : durées de conservation et jours fériés).

### 8.2 Après le déploiement de l'application web

- [ ] `python manage.py showmigrations coptapp` : 0077 et 0078 cochées.
- [ ] Un VN, un PR ou un SU voit **Jours fériés** (menu **Réglages**), avec les jours de 2026 à 2032 ; un AT ne le voit pas.
- [ ] Sur la fiche d'une antenne, l'onglet **Pré-enregistrements** s'ouvre ; le VA peut **Régler l'accueil**, l'AT est en lecture seule.
- [ ] Le menu **Rendez-vous** s'affiche pour l'AT et le VA (et les niveaux supérieurs, dans leur périmètre), jamais pour un visiteur (VI) ni un éditeur (ED) ; l'AT et le VA ne voient que les rendez-vous de leur antenne.
- [ ] `cloturer_rendez_vous --simulation` et `purger_preinscriptions --simulation` répondent sans erreur ; les deux crons sont installés.
- [ ] `GET /api/v1/site/preinscription/antennes/` avec la clé du site répond 200 et une liste **vide** (aucune antenne ouverte) ; sans clé, 401.
- [ ] Les membres existants sont inchangés : même effectif, même répartition par état ; `Membre.origine = interne` pour tous.

### 8.3 Après le déploiement du site (antenne pilote ouverte)

- [ ] La page de pré-enregistrement liste l'antenne pilote avec son adresse et ses horaires ; **la capacité n'est visible nulle part**.
- [ ] Un dépôt de test (téléphone de l'équipe, avec photo et pièce) renvoie un code de suivi du format `K482915` (une lettre et six chiffres, affiché « K 482 915 »), un jour de rendez-vous et un numéro d'ordre ; le rendez-vous est **J+1 ouvrable au plus tôt**.
- [ ] Le même dépôt refait aussitôt est refusé comme doublon ; un dépôt avec un champ piège rempli reçoit un faux succès **sans** créer de ligne.
- [ ] Le suivi avec code + bon téléphone fonctionne ; avec un mauvais téléphone, la réponse est identique à celle d'un code inconnu.
- [ ] La pièce reçue apparaît en vert dans **Rendez-vous du jour** de l'antenne ; elle s'ouvre pour l'AT et le VA de cette antenne et **pas** pour ceux d'une autre antenne.
- [ ] La confirmation crée une fiche membre à l'état « saisi » avec son identifiant `<code>/<7 chiffres>` ; le pré-enregistrement passe à « confirmé ».
- [ ] Deux téléphones sur **deux réseaux différents** peuvent chacun déposer (la limite par IP n'est pas partagée par erreur, § 3.3).
- [ ] Aucun fichier de pièce n'est apparu sous les dossiers du site ; aucun journal du site ne contient de nom, de téléphone ni de code complet.
- [ ] Le lendemain matin : journaux de cron lus (§ 5), sans erreur.

## 9. Plan de retour arrière

Les migrations sont **additives** : revenir à l'ancien code **sans** défaire les migrations est sans danger (les nouvelles tables sont ignorées ; `Membre.origine` a une valeur par défaut).
Du plus léger au plus lourd :

1. **Arrêter l'arrivée de demandeurs, sans rien défaire** : fermer l'accueil de chaque antenne ouverte (**Fermer l'accueil**) ; le site ne propose plus d'antenne, les rendez-vous déjà donnés sont gardés.
   En urgence sur le site seul : retirer les pages en revenant à la version précédente de `website/` (§ 2) ; l'application web continue de fonctionner.
2. **Arrêter les crons** : commenter les deux lignes du § 5 (aucune donnée n'est perdue : les commandes rattrapent à la reprise). Ne **pas** laisser la purge désactivée longtemps : les données personnelles s'accumuleraient au-delà de la durée décidée.
3. **Revenir au code précédent** (`webapp/` puis `website/`) : restaurer l'ancienne version des fichiers, `touch APP/tmp/restart.txt`. La base reste en 0078 ; l'ancien code fonctionne. Vérifier la liste du § 8.2 (première ligne exceptée).
4. **Défaire les migrations** (dernier recours, **perte des pré-enregistrements**) : seulement si le schéma pose un problème. Dans l'ordre :
   1. mettre l'application en verrouillage (F-07) ;
   2. sauvegarder la base **et** `media_prive/` (les pré-enregistrements seront perdus de la base ; les fichiers restent sur disque) ;
   3. `python manage.py migrate coptapp 0076 --settings=fenamo.settings.prod` : supprime `Preinscription`, `JourFerme`, `ConfigPreinscriptionAntenne`, `rendez_vous_initial` et `Membre.origine` ; les fiches membres déjà créées par confirmation **restent**, sans l'indication d'origine ;
   4. restaurer le code précédent, redémarrer, déverrouiller ;
   5. si les demandeurs avaient transmis des pièces, **les effacer du dossier** `media_prive/preinscription/` une fois la sauvegarde sûre (les fichiers n'ont plus de ligne qui les référence).
5. **Restauration complète** (si une migration a échoué en cours de route sur MySQL) : réimporter la sauvegarde du § 7 faite juste avant, restaurer `media_prive/` de la même date, redémarrer, puis reprendre depuis l'essai sur copie (§ 4).

Ne jamais défaire `0073` à `0076` (identifiants F-20) pour retirer ce lot : voir `webapp/docs/reprise-identifiants-membres.md`.

## 10. Points à faire valider par la FENAMO avant l'ouverture

1. **Durées de conservation** : 90 jours après la clôture (absent, annulé, expiré) et 30 jours après la création de la fiche membre (confirmé). Propositions, à confirmer ou remplacer dans `.env`.
2. **Jours fériés nationaux préchargés** (2026 à 2032) : fêtes légales à date fixe seulement (Nouvel An, 4 janvier, 16 et 17 janvier, Fête du travail, 17 mai, 30 juin, 1er août, Noël).
   Les jours variables et les jours décrétés sont à ajouter par un VN, un PR ou un SU. Valider la liste et désigner qui la tient à jour chaque année.
3. **Plafond de dépôts par antenne et par jour**, et **plafond global par heure** (120 par défaut) : valeurs à fixer. Le plafond par antenne n'a pas encore de réglage `.env`.
4. **Durée de conservation des sauvegardes** qui contiennent des pré-enregistrements (§ 7).
5. **Liste des pièces à apporter** au bureau, figée dans le code : à confirmer.
6. **Heure de clôture** (20 h, Kinshasa) et capacité par défaut des antennes (50 par jour avant réglage par le VA).
7. **Antenne pilote** et personne chargée de répondre aux demandeurs qui n'ont pas d'e-mail (aucun SMS n'est envoyé).

## Annexe : Config du site et administration technique (S-18, S-19)

À faire une fois sur le serveur du site, après `migrate` (terminal cPanel, dans le virtualenv du site) :

1. `python manage.py migrate --settings=site_fenamo.settings.prod` : crée les tables `auth`, `admin`, `contenttypes` et `reglages` dans la SQLite du site (`var/site.sqlite3`).
2. `python manage.py createsuperuser --settings=site_fenamo.settings.prod` : seul compte autorisé à `https://fenamordc.cd/gestion-technique/` (jamais `/admin/`). Mot de passe long, jamais recopié dans un dépôt.
3. Se connecter, ouvrir « Config du site ». Champs vides = repli sur `.env`. `SITE_API_KEY` reste dans `.env`, jamais en base.
4. Carte de la page Contact : Google Maps > Partager > Intégrer une carte, coller le code. Seule l'adresse `https://www.google.com/maps/embed…` est conservée.
5. Le site ne propose aucun lien vers `/gestion-technique/` ; ne pas l'ajouter à `robots.txt` ni au plan du site.
6. `NEWSLETTER_DESINSCRIPTION_LIMITE_IP` (10 par défaut) : POST de désinscription par IP et par heure, avant tout appel à l'API.
