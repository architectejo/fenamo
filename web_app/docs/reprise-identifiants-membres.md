# Reprise des identifiants de membre (F-20)

Décision du 2026-11-29 : identifiant `<code officiel de la coordination>/<7 chiffres>` (ex. `KN-E/0000123`), compteur propre à chaque
coordination (`Province.compteur_membres`), attribué une fois pour toutes. L'ancien `identifiant_mbr` n'est pas touché.

## Ce que font les migrations

| Migration | Rôle | Réversible |
|---|---|---|
| `0073_f20_identifiant_schema` | ajoute `Membre.identifiant` (nul, non unique) et `Province.compteur_membres` | oui (supprime les colonnes) |
| `0074_f20_identifiant_donnees` | donne un identifiant à tous les membres existants (supprimés logiquement compris) dont la coordination a un code officiel ; fixe les compteurs | oui, mais le retour arrière ne défait rien (les colonnes disparaissent avec 0073) |
| `0075_f20_identifiant_unicite` | unicité de `identifiant` (plusieurs NULL permis) | oui |
| `0076_verification_mode_libelle` | libellé du mode de vérification publique | oui |

Règles de 0074 : coordination du membre = celle de son antenne si elle en a une, sinon `province` ; ordre = date de création
(`updated`, auto_now_add, NULL en premier) puis pk ; traitement par lots de 500 ; un numéro déjà pris est sauté ; un membre dont la
coordination n'a pas de code reste sans identifiant (il n'est jamais deviné). ORM seulement.

## Procédure

1. **Avant** : arrêter l'application (ou la passer en maintenance), puis sauvegarder.
   - SQLite : copier `db.sqlite3` (ex. `db.sqlite3.avant-0073`).
   - MySQL : `mysqldump --single-transaction --default-character-set=utf8mb4 base > avant-0073.sql`.
   Relever les effectifs : `Membre.objects.count()`, `Province.objects.count()`, nombre de coordinations sans code
   (`Province.objects.filter(code__isnull=True) | Province.objects.filter(code='')`).
2. **Codifier d'abord** les coordinations (annexe C) : un membre dont la coordination n'a pas de code reste sans identifiant.
3. **Migrer** : `python manage.py migrate coptapp` (0073 à 0076). MySQL : le DDL n'est pas transactionnel ; en cas d'interruption pendant
   0074, relancer `migrate` : seules les lignes encore sans identifiant sont traitées, les numéros déjà pris sont sautés.
4. **Compléter** (coordinations codifiées après coup) :
   `python manage.py attribuer_identifiants_membres --dry-run` pour voir, puis sans `--dry-run`. Idempotent ; la sortie ne contient que
   des pk et des totaux. **À relancer après chaque codification d'une coordination** (ajout ou correction d'un code officiel) : les
   membres déjà rattachés à cette coordination n'ont pas d'identifiant tant que la commande n'est pas passée.
5. **Contrôles** (doivent tous être vrais) :
   - aucun doublon : `Membre.objects.exclude(identifiant=None).values('identifiant').annotate(n=Count('pk')).filter(n__gt=1)` est vide ;
   - `avec identifiant + sans identifiant = total` d'avant la reprise ; les « sans » sont exactement les membres des coordinations sans
     code (liste à remettre à l'utilisateur) ;
   - pour chaque coordination codifiée : `compteur_membres` = plus grand numéro attribué (= nombre de membres, sauf numéros déjà pris
     sautés) ;
   - format `^[A-Z0-9-]{1,5}/\d{7}$` pour tous ;
   - `python manage.py makemigrations --check --dry-run` : « No changes detected ».
6. **Retour arrière** : `python manage.py migrate coptapp 0072` supprime `identifiant` et `compteur_membres` (les identifiants attribués
   sont perdus ; les anciens `MBR` sont intacts). Pour repartir de zéro, relancer `migrate coptapp`. Après le retour arrière, si le code
   applicatif F-20 est encore déployé, il échouera : revenir aussi à la version précédente du code. Si le retour arrière n'est plus
   possible (données saisies depuis), restaurer la sauvegarde de l'étape 1.

## Résultats des essais (copie de la base de développement, 2026-11-29)

- 74 membres, 4 coordinations concernées, 4 antennes : 74 identifiés, 0 sans identifiant, 0 doublon, numéros 1..n sans trou dans
  l'ordre (date de création, pk), compteurs égaux aux effectifs (15, 27, 23, 9).
- Migration 0073 à 0076 : environ 4 s ; retour à 0072 : environ 8 s ; nouvelle montée : environ 11 s (temps dominés par la
  reconstruction de tables SQLite). Commande rejouée : 0 attribué.
- Jeu fictif de 5 200 membres (dont 1 identifiant préexistant en collision, dates de création à égalité ou nulles, une coordination sans
  code, une antenne rattachée à une coordination sans code) : 3 813 identifiés, 1 387 laissés sans identifiant (attendu), 0 doublon,
  ordre respecté, compteurs justes ; 0074 à 0076 en 12 s ; commande rejouée : 0 attribué.
- MySQL : non testé en exécution (aucun serveur MySQL disponible sur la machine de développement). Revue de code : ORM seulement, lots
  de 500 (`bulk_update`), tri déterministe (`updated` puis pk, `nulls_first` émulé par Django sur MySQL), colonne unique de 20
  caractères (utf8mb4 : 80 octets d'index), NULL multiples permis par l'unicité MySQL. À rejouer sur une copie MySQL avant la mise en
  production, avec les contrôles de l'étape 5.
