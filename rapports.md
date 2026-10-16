# Rapport d'avancement — FENAMO-RDC

Rédigé pour : le chef de projet (vous). Il fait suite au test avec données fictives demandé dans `instructions.md` (ligne 10).
État au 17 octobre 2026. Rien n'est en production : tout tourne en local. Dernière passe complète des tests : `web_app` 4364 réussis, 15 ignorés, 0 échec ; `website` 426 réussis, 0 échec. Les derniers commits (lot 3, cartes, correctifs du parcours) ne sont pas poussés sur GitHub.

## 1. Fonctionnalités implémentées

### Application web (`web_app/`)

| Domaine | Ce qui est livré | Fonctions du cahier |
|---|---|---|
| Comptes et rôles | Connexion obligatoire, rôles SU, PR, VN, VP, VA, AT, VI, ED, nominations avec mandats (3, 4 ou 5 ans), règles anti-escalade, alerte à l'échéance | § 4, F-01 à F-03 |
| Nomination depuis la liste des membres | Bouton « Nommer », modale des rôles, identifiant et mot de passe initial `prenom[nombre]@fenamordc.hub` (dérogation à F-02 que vous avez choisie), changement forcé à la première connexion, expiration du mot de passe initial après 7 jours, identifiant masqué partout tant qu'il n'est pas changé | F-02 |
| Géographie | 27 coordinations provinciales avec codes de la charte, antennes, numérotation | F-10, F-31 |
| Membres et engins | Saisie, fiche, état unique du membre, circuit de validation (antenne, coordination, national), renvoi, reprise, suppression, bouton « Valider tout le monde » (plafond 100), type d'engin | F-20 à F-32 |
| Associations membres | Qualité, état, pièces de l'art. 9 (privées), circuit coordination puis national, demandes d'adhésion venues du site | F-12, F-12b, F-13, F-18 |
| Communiqués | Notifications dans l'application (pas de push navigateur, écarté), ciblage par coordination ou antenne, non lus, badge rafraîchi toutes les 2 minutes, publication réservée à l'éditeur et au super-utilisateur | F-40 |
| Cartes de membre | Aperçu A4 de 8 cartes (2 colonnes × 4 rangées), logos, photo, QR vers la vérification publique, sélection jusqu'à 8 membres, impression journalisée | F-27 (partiel) |
| Contenu du site | Articles avec bouton Publier/Retirer, configuration, messages de contact, interrupteur « Données réelles » | F-60 à F-62, F-67 |
| Paiement | Tarifs des frais, interrupteur du paiement en ligne, paiement avec fournisseur simulé et couche FlexPaie (hypothèses à confirmer) | F-65, F-66 |
| Sécurité et exploitation | Verrouillage de l'application (F-07), journal F-70, pièces privées, CSRF partout, aucune écriture en GET, crons documentés (`relancer_paiements_en_attente`, `purger_verifications`, `purger_demandes_abandonnees`, `clearsessions`) | F-07, F-70 |
| Données de démonstration | Commande `charger_donnees_demo` (base séparée, tout marqué `DEMO`, effaçable) | — |

### API `/api/v1/site/`
Configuration, articles, galerie, comité, coordinations, statistiques, contact, annuaire des associations, vérification publique de membre et d'engin (liste blanche, 404 identique pour inconnu et non actif), demande d'adhésion avec pièces, suivi, paiement, rappel FlexPaie signé. Clé de site, limites de débit, ordre des contrôles documenté dans `web_app/docs/api/site.md`.

### Site public (`website/`)
Pages de contenu, mode « données d'exemple » sans aucune donnée réelle (bascule par le super-utilisateur), formulaire de contact, annuaire, vérification publique par QR avec captcha PNG local, adhésion en 3 étapes (pièces effacées après envoi), suivi, paiement avec attente, 5 langues (le français est complet ; lingala, kiswahili, tshiluba et kikongo retombent sur le français).

## 2. Résultats du test avec données fictives

Base de démonstration : 12 associations, 60 membres, 40 engins, 4 communiqués, 2 demandes d'adhésion. Le parcours complet (61 lignes de résultat, détail dans `web_app/docs/test-parcours-demo.md`) a trouvé 18 défauts. Le circuit de validation et le site fonctionnent à tous les niveaux ; aucune erreur 500, aucun gabarit cassé.

| Défaut | Gravité | État |
|---|---|---|
| D1 : le contenu de toutes les pages disparaissait après 1 s (badge des communiqués qui héritait de la cible du lien parent) | Bloquant | Corrigé, vérifié dans Chrome, test de non-régression |
| D2 : un éditeur pouvait activer les données réelles et le paiement | Majeur (sécurité) | Corrigé (liste blanche) |
| D3 : membre créé par un agent de terrain sans antenne | Majeur | Corrigé |
| D4 : impossible de publier un article depuis l'interface | Majeur | Corrigé (route et bouton) |
| D5 à D11 : menu trompeur, droits VP/VA, type d'engin, notifications en triple, colonne Antenne, téléphone, données de démo | Moyen | Corrigés, sauf D10 (voir § 4) |
| D12 à D17 : libellés, modales sans JavaScript, comptes connectés, logo en développement, colonne Actions | Mineur | Corrigés |
| D18 : table de cache et URL de purge manquantes en démo | Info | Corrigé et documenté |

## 3. Erreurs rencontrées pendant le chantier

- **Défaut invisible aux tests HTTP.** D1 n'apparaît que dans un navigateur. Plus de 4000 tests passaient. Le premier parcours dans un vrai navigateur l'a trouvé en quelques minutes.
- **Boutons d'ajout oubliés.** Les formulaires d'ajout de membre et d'engin existaient et étaient testés, mais aucun bouton n'y menait depuis les listes. Vous l'avez vu avant tout test.
- **Agents en parallèle sur le même arbre.** Plusieurs passes de validation ont été interrompues ou faussées parce qu'un autre agent écrivait en même temps (testeur arrêté deux fois, échecs transitoires).
- **Limites de session.** Une dizaine d'agents ont été coupés en cours de route ; leur travail était sauvegardé et reprise par message.
- **Fichiers de l'utilisateur emportés dans un commit** (`git add -A` d'un agent) : l'archive a été retirée du suivi, les agents ajoutent désormais les fichiers par nom.
- **Fermeture de vos fenêtres Chrome** par un `taskkill` global d'un agent.
- **Rapports sans ligne finale.** Plusieurs agents ont lancé pytest en mode très silencieux : pas de ligne « N passed » à citer.
- **Fonctions absentes des cahiers** : l'interrupteur des données réelles a dû être ajouté au cahier (F-67) ; § 5.9 et F-12b contredisaient vos décisions et ont été corrigés.
- **Données de démo incohérentes** : valeurs hors énumérations, demandes sans pièces, qualité d'un propriétaire d'engin.

## 4. Points ouverts qui dépendent de vous ou de la FENAMO

1. **Règle du téléphone (D10).** Le cahier dit « +243 suivi de 9 chiffres ». L'API de demande d'adhésion accepte aujourd'hui 8 à 15 chiffres, le paiement exige 9 chiffres avec un premier chiffre non nul, et le site exige 9 chiffres. Un numéro comme « 000 008 001 » passerait l'adhésion et serait refusé au paiement, après l'envoi des pièces. Recommandation : 9 chiffres partout, premier chiffre de 1 à 9.
2. **FlexPaie** : documentation marchande et clés. Le format d'échange actuel repose sur des hypothèses listées en tête de `coptapp/services/paiement/flexpaie.py`. La liste des opérateurs (M-Pesa, Orange, Airtel, Afrimoney) est retirée tant que l'API n'accepte pas de champ opérateur.
3. **Montant du paiement d'adhésion** : somme des frais d'enregistrement et d'adhésion, à faire confirmer (art. 9).
4. **Champ « Lien » d'un proche** : options « L / R / L/R » sans sens métier connu. Quelle liste faut-il proposer (conjoint, enfant, père, mère…) ?
5. **Durées de conservation** (demandes abandonnées, pièces, vérifications, paiements échoués) : 12 mois par défaut, à fixer.
6. **Correction après renvoi** : le demandeur ne peut pas encore corriger sa demande.
7. **Carte de membre** : conditions F-27 « identification valide » (F-29) et « cotisation payée » (F-80) pas encore faisables ; numéro de gilet non fait ; QR à scanner sur une vraie impression ; journal enregistré à l'aperçu et non au clic sur « Imprimer ».
8. **Anciennes provinces** non rapprochées des 27 coordinations (Kinshasa Est et Ouest) ; pas de vraie carte de la RDC.
9. **Reprise des données de l'ancien projet**, déploiement cPanel, MySQL, HTTPS, sauvegardes : lot 5, pas commencé.
10. **Recette FENAMO** : reportée.
11. **Fichiers `.whl`** : 48 fichiers de `website/docs` toujours sur le disque (jamais suivis par Git), à supprimer si vous êtes d'accord.

## 5. Recommandations pour les agents

1. **Vérifier dans un vrai navigateur avant de déclarer un écran terminé.** Chrome sans interface, attente de 3 s, captures 360 et 1280 px. Les tests HTTP ne voient pas le JavaScript.
2. **Tout élément qui se charge ou se rafraîchit seul** (`hx-get` avec `load` ou `every`) pose son propre `hx-target`, `hx-select` et `hx-swap`. Un test le verrouille.
3. **Un bouton par fonction.** Une fonction livrée n'est terminée que si un utilisateur peut l'atteindre depuis l'interface. Le testeur parcourt la route depuis le menu, pas seulement l'URL.
4. **Un seul agent écrit sur l'arbre pendant une validation.** Le testeur ne démarre qu'avec un `git status` propre ; les autres agents attendent.
5. **Donner la ligne finale de pytest** (« N passed »), sans `-q -q`, et couper la suite en plusieurs exécutions si le délai l'exige.
6. **Ne jamais arrêter tous les processus d'un navigateur.** Garder le PID du processus lancé, ou changer de port.
7. **Ajouter les fichiers par nom** (`git add fichier`), jamais `git add -A`.
8. **Données de démo valides** : valeurs des énumérations du modèle, pièces jointes présentes, cohérence métier (un propriétaire d'engin a la qualité correspondante).
9. **Ne jamais inventer une règle métier** absente du cahier et de la charte : poser la question (exemple du champ « Lien »).
10. **Une règle de validation vit à un seul endroit** (téléphone, tailles de pièces) et se lit des deux côtés (API et site).
11. **Les libellés de l'interface** passent par la traduction, avec accents ; aucun nom de champ brut ne s'affiche.
12. **Reprise après coupure** : vérifier `git status` et `git log` avant de continuer, ne rien refaire de ce qui est commité.
