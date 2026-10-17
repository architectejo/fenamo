# Données de démonstration (fictives)

La commande `charger_donnees_demo` remplit une base avec un jeu **entièrement fictif** : associations membres, membres (avec photos générées), engins, communiqués, une demande d'adhésion en cours, un compte par rôle, un tarif par type de frais (F-66). Aucune donnée de l'ancien projet « coptam » n'est copiée : prénoms et noms sont tirés au hasard dans de courtes listes (trois éléments par nom), les images sont dessinées par la commande.

## Utiliser une base séparée (ne pas toucher à `db.sqlite3`)

Le réglage existe déjà : `DATABASE_URL` (django-environ), plus `MEDIA_ROOT` et `PRIVATE_MEDIA_ROOT` pour que les photos et logos générés n'aillent pas dans `media/` ni `media_prive/`. Utiliser des chemins **absolus**.

PowerShell :

```powershell
cd D:\Projects\fenamo\web_app
$env:DATABASE_URL = "sqlite:///D:/Projects/fenamo/demo/demo.sqlite3"
$env:MEDIA_ROOT = "D:/Projects/fenamo/demo/media"
$env:PRIVATE_MEDIA_ROOT = "D:/Projects/fenamo/demo/media_prive"
python manage.py migrate
python manage.py createcachetable   # table cache_limites (limite de débit de l'API) ; charger_donnees_demo le fait aussi
python manage.py charger_donnees_demo
python manage.py runserver 8000      # même fenêtre : la démo tourne sur la base de démo
```

Bash : `export DATABASE_URL=... MEDIA_ROOT=... PRIVATE_MEDIA_ROOT=...` (mêmes valeurs). Fermer la fenêtre (ou supprimer les variables) revient à `db.sqlite3`. Le dossier `demo/` est à créer **hors du dépôt**, ou sous un nom ignoré par Git. La commande affiche en première ligne la base qu'elle utilise : la lire avant de continuer.

**Table `cache_limites`.** Le cache `limites` (limitation de débit de l'API du site) est en base : sans sa table, la limite est inactive et chaque appel journalise une erreur. `python manage.py createcachetable` la crée (sans effet si elle existe) ; `charger_donnees_demo` l'exécute elle-même au début, mais une base de démo qui n'a jamais reçu la commande doit la recevoir une fois à la main.

**Purge du cache du site en local.** Sans `SITE_PURGE_URL` et `SITE_PURGE_SECRET` dans `.env` (ou l'environnement), aucune purge n'est envoyée : le site public garde l'ancien contenu (ou l'ancien mode « exemple / réel », F-67) jusqu'à l'expiration de son cache, soit 15 minutes au plus. Pour une démonstration immédiate, renseigner par exemple `SITE_PURGE_URL=http://localhost:8001/_purge/` (route du site) et le même secret des deux côtés : `SITE_PURGE_SECRET` dans `web_app/.env`, `PURGE_SECRET` dans `website/.env`, puis relancer les deux serveurs ; ou vider à la main le dossier `website/var/cache`. L'échec d'une purge est seulement journalisé (logger `virtrine.purge`), il ne bloque jamais l'éditeur.

## Script de lancement (Windows)

`scripts/lancer_demo.ps1` fait tout d'un trait : il fixe `DATABASE_URL`, `MEDIA_ROOT` et `PRIVATE_MEDIA_ROOT` sur le dossier `demo/` (frère de `web_app/`, créé s'il manque), lance `migrate`, charge le jeu (12 associations, 60 membres, 40 engins, graine 2026 ; sans effet si déjà chargé), puis démarre le serveur. Les variables ne vivent que dans la fenêtre PowerShell : `db.sqlite3` n'est jamais touché.

Deux modes : **base séparée** (défaut) ou **base de l'utilisateur** (`-BaseUtilisateur` : `db.sqlite3`, `media/` et `media_prive/` habituels, sans définir de variable). Dans les deux cas, la commande ne crée que des objets marqués DEMO, et `--reinitialiser` ne supprime que ces objets : les autres comptes (dont l'administrateur), membres, associations et engins ne sont jamais modifiés. Avant de charger sur sa propre base, la sauvegarder (`copy db.sqlite3 db.sqlite3.avant-demo` : les `*.sqlite3.*`, `media/` et `media_prive/` sont ignorés par Git).

```powershell
cd D:\Projects\fenamo\web_app
.\scripts\lancer_demo.ps1 -BaseUtilisateur  # base habituelle : charge le marqué DEMO si absent, serveur
.\scripts\lancer_demo.ps1                  # charge si besoin, serveur sur le port 8000
.\scripts\lancer_demo.ps1 -Reinitialiser   # efface le marqué, recharge (nouveaux mots de passe affichés), serveur
.\scripts\lancer_demo.ps1 -Port 8010       # autre port
```

## Options

| Option | Effet |
|---|---|
| (aucune) | Charge le jeu. **Idempotente** : si des objets marqués existent déjà, ne change rien. |
| `--reinitialiser` | Supprime **uniquement** les objets marqués (voir plus bas), fichiers compris, puis recharge. |
| `--graine N` | Graine du hasard (défaut 2026) : même graine, mêmes données. |
| `--associations N` | Associations membres (défaut 12). |
| `--membres N` | Membres, en plus des 5 porteurs de rôle (défaut 60). |
| `--engins N` | Engins (défaut 40). |
| `--sans-etalement` | Garde toutes les dates récentes. Par défaut, les membres de démo sont **étalés sur environ 6 mois** (voir plus bas). |
| `--activer-paiement` | Active aussi F-65 dans la configuration du site (réglage non purgé). Sans cette option, le tarif est prêt et le super-utilisateur peut l'activer depuis l'écran de contenu du site ; le fournisseur « simulation » est utilisé en DEBUG. |

La commande **refuse de tourner si `DEBUG` est faux**, et aucune option ne permet de passer outre.

## Ce qui est créé

- Les 27 coordinations et les **antennes existantes** sont utilisées telles quelles (jamais modifiées ni supprimées). Si la base n'a aucune antenne, trois antennes de démo (code `DEMO-…`) sont créées et signalées.
- Associations membres : états actif, saisi, validée par la coordination, renvoyée (avec motif) ; qualités de l'art. 8 ; type d'association `PROVINCIALE` ; logo généré une fois sur deux. Plus **deux demandes d'adhésion « venues du site »**, avec leurs trois pièces (PNG fictifs) : une à l'état saisi, une validée par la coordination avec les quatre pièces cochées (le national peut l'accepter).
- Membres : valeurs des listes du formulaire (genre `HOMME` / `FEMME`, qualité `PROPRIETAIRE` / `MOTARD ET PROPRIETAIRE`, catégorie `H` / `F`, titre, fonction, rôle du comité), pour que les listes de modification soient présélectionnées ; tout membre possédant un engin est `PROPRIETAIRE` ou `MOTARD ET PROPRIETAIRE` ; tous les états du circuit (saisi, validé antenne, validé province, actif, renvoyé, à renouveler, supprimé), environ 20 % hors association, environ 70 % avec photo, quelques demandes de suppression en cours, un jeton QR chacun.
- Engins : moto ou tricycle, états variés, numérotés par le vrai service (F-31), identification annuelle échue pour les « à renouveler ».
- Communiqués : un national, un de coordination, un d'antenne, un ancien.
- Comptes `demo.pr`, `demo.vn`, `demo.vp`, `demo.va`, `demo.at`, `demo.vi`, `demo.ed`, chacun avec une nomination valide (VP : coordination de la première antenne ; VA et AT : cette antenne). La commande ne crée **aucun** compte super-utilisateur : en créer un à part (`createsuperuser`, ou un compte `demo.su` à la main comme dans le parcours de test) pour l'interrupteur du site et le verrouillage. Un compte `demo.su` créé à la main porte le préfixe `demo.` : `--reinitialiser` le supprime avec les autres comptes de démo, il faut alors le recréer.
- Un membre `DEMO-MOB` avec mot de passe haché, pour l'espace mobile `/mob/`.

Les **mots de passe temporaires** sont tirés au hasard et **affichés une seule fois** à la fin de la commande ; ils ne sont écrits nulle part (ni fichier, ni dépôt, ni journal). Chaque compte doit le changer à la première connexion. Les perdre : relancer avec `--reinitialiser`.

## Reconnaître et purger les données de démo

| Objet | Marque |
|---|---|
| Compte | identifiant `demo.…` |
| Membre | `idf` commençant par `DEMO` |
| Association membre | numéro de justice commençant par `DEMO` |
| Engin | numéro de châssis commençant par `DEMO` (plaque `DM…`) |
| Communiqué, notification | titre commençant par `[DEMO]` |
| Tarif | référence de décision commençant par `[DEMO]` |
| Antenne (cas sans antenne) | code commençant par `DEMO` |

**Ordre de la purge** (`purger_demo`) : communiqués, notifications, engins, puis les traces du parcours de test qui retiennent (RESTRICT) un objet marqué : paiements et nominations rattachés à une association de démo (ou à un membre ou compte de démo), familles et réactions des membres ou comptes de démo ; ensuite lignes du journal des comptes de démo, comptes, membres, associations membres, antennes de démo, tarifs. Rien qui ne se rattache à un objet marqué n'est supprimé ; une nomination ou un paiement non marqué (compte et association réels) reste.

Formes fictives : téléphones `+243 00 000 …` (préfixe sans opérateur), e-mails en `.invalid`, pièces `DEMO-…`, associations nommées « Association démo NN … ». Un tarif déjà en vigueur n'est jamais remplacé.

## Vérification

`tests/test_demo_charger_donnees.py` couvre le refus hors DEBUG, l'idempotence, le marquage, la purge ciblée, la graine, les mots de passe hachés. Pour vérifier en plus qu'aucune valeur fictive ne coïncide avec l'ancien projet : extraire `fenamo.zip` **hors du dépôt**, puis `FENAMO_ANCIEN_DB=<chemin de la copie de db.sqlite3> pytest tests/test_demo_charger_donnees.py` (sans cette variable, ce test est ignoré). Supprimer la copie extraite ensuite.

## Étalement dans le temps (graphique du circuit)

Par défaut, chaque membre de démo reçoit une date de création tirée sur les 180 derniers jours, puis traverse les étapes du circuit à des dates croissantes (3 à 25 jours entre deux étapes, jamais dans le futur) : saisi, validé antenne, validé province, actif ; les renvoyés repartent à « saisi » (parfois après un passage en validé antenne), les « à renouveler » sont passés par actif, les supprimés s'arrêtent à leur état d'avant suppression puis « supprimé ». L'historique `HistoriqueEtatMembre` est écrit en cohérence (un seul intervalle ouvert par membre, état final = `Membre.etat`), `Membre.updated` (création) et `mise_a_jour` suivent. Cela donne de vraies courbes au graphique « Membres par étape du circuit ». `--reinitialiser` purge aussi ces lignes d'historique. Le hasard de l'étalement est distinct de celui des autres données (graine + 1) : à graine égale, le reste du jeu ne change pas.
