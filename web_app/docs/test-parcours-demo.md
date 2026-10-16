# Parcours de test sur la base de démonstration (16/10/2026)

Test « comme un utilisateur » de l'application web (`web_app`, serveur réel `runserver` sur le port 8010) et du site public (`website`, copie hors dépôt servie sur le port 8002, car le port 8001 était déjà occupé par une autre instance), sur la base fictive `demo/demo.sqlite3`. Aucun code applicatif n'a été modifié. Le test d'enregistrement des données de démonstration n'utilise rien de `fenamo.zip`.

## Méthode

- Connexions par le vrai formulaire (POST + CSRF), changement forcé du mot de passe initial pour les 8 comptes `demo.*` et pour un compte créé par nomination. Les mots de passe ne sont écrits nulle part dans le dépôt.
- Requêtes HTTP réelles (Python `requests`), réponses HTMX (fragment) et pages complètes comparées.
- Chrome headless 155 piloté par le protocole DevTools (Node 20) : captures 360 et 1280 px, mesure du débordement horizontal, erreurs JavaScript, trace des mutations du DOM. Les captures sont restées hors dépôt.
- Site public : clé de site créée dans la base de démo, API réelle sur le port 8010, purge du cache du site faite à la main (aucune URL de purge n'est configurée en local).
- Gravité : **Bloquant** (l'écran est inutilisable), **Majeur** (fonction cassée ou règle du cahier des charges violée), **Moyen** (défaut visible, contournable), **Mineur** (libellé, détail).

## Défauts classés par gravité

| N° | Gravité | Route / écran | Défaut | Cause probable |
|---|---|---|---|---|
| D1 | Bloquant | Toutes les pages de l'application, tous rôles connectés | Environ une seconde après le chargement, le contenu de la page disparaît (page vide : seuls l'en-tête, le menu et la barre du bas restent). Vu dans Chrome aux deux largeurs ; invisible en test HTTP. | `templates/partials/_haut.html` ligne 19 : la pastille `hx-get="/communiques/non-lus/"` est dans le lien `<a hx-boost="true" hx-target="#contenu" hx-select="#contenu">` ; elle hérite de `hx-target` et `hx-select`, et le fragment du badge (sans `#contenu`) remplace donc tout `#contenu` par du vide. À corriger avec `hx-target="this"` et `hx-select=""` sur la pastille, ou en la sortant du lien. Agent : `frontend-htmx`. |
| D2 | Majeur (sécurité) | `/contenu-site/configuration/` (rôle ED, SU) | Un éditeur peut cocher « Donnees reelles actif » et « Paiement en ligne actif » et enregistrer : le site public bascule en données réelles sans confirmation, sans journal et sans être SU (F-67, F-65). Vérifié : POST d'ED, le site est passé en « Données réelles », puis rétabli par moi. | `virtrine/forms.py` : `ConfigForm` en `fields = '__all__'`, vue `config` protégée seulement par `@editeur_requis`. Retirer ces champs (et `apk*`) de l'ancien formulaire ou le supprimer. Agents : `backend-django`, puis `securite`. |
| D3 | Majeur | `POST /membres/ajouter/association/<id>/` (AT) | Le membre créé par un agent de terrain n'a pas d'antenne (« Antenne d'enregistrement — ») : la redirection vers sa fiche donne 404, il est invisible pour l'agent, le VA et le VP, donc le circuit ne peut pas démarrer (seuls PR et SU le voient). | `addMembre` ne copie pas l'antenne de l'association (qui l'a pourtant : association 1, antenne 1) ni celle de l'auteur. Agent : `backend-django`. |
| D4 | Majeur | `/contenu-site/` (+ `/contenu-site/articles/<id>/modifier/`), ED/SU | Un article saisi n'atteint jamais le site : il reste en brouillon sans date de publication ; `/api/v1/site/articles/` renvoie toujours 0 résultat, la page Actualités du site est vide. Aucun écran pour publier, choisir article ou communiqué, saisir le résumé. | Formulaire d'article réduit à titre, image, description ; `statut`, `date_publication`, `type`, `resume` absents (F-60). Agents : `architecte` puis `frontend-htmx`/`backend-django`. |
| D5 | Moyen | Menu latéral (PR, VN, VP, VA, AT, VI) et `/contenu-site/` | Le lien « Contenu du site » est proposé à des rôles qui reçoivent un 403 (matrice § 4.3 : SU et ED seulement). L'éditeur voit « Associations membres » (liste vide) et un tableau de bord à zéro avec « Ouvrir la liste des membres » ; `/membres/` répond 200 vide au lieu de 403. | Menu non filtré par rôle ; vues liste sans contrôle de rôle pour ED. Agent : `frontend-htmx`, `backend-django`. |
| D6 | Moyen | `/associations/<id>/modifier/` (VP) et `/associations/ajouter/` (VA) | 403, alors que la matrice § 4.3 donne à VP « V1, modifier » et à VA « C » sur les associations membres. Les boutons correspondants sont absents. | `referentiel_ecriture_requis` plus strict que la matrice. À confirmer par l'architecte (décision ou écart). |
| D7 | Moyen | `/membres/<id>/motos/ajouter/` | Le formulaire d'engin n'a pas de champ « type » : impossible d'enregistrer un tricycle (le modèle a `type_engin`, défaut `moto`). L'engin ajouté par PR est « Actif » tout de suite alors qu'un membre ajouté par PR est « Saisi » : à confirmer. | Formulaire d'ajout sans `type_engin` ; règle d'état à vérifier avec le cahier des charges (F-31). |
| D8 | Moyen | `/notifications/` (PR) | Chaque communiqué apparaît 3 fois dans les notifications du président ; aucune action « marquer lu » ; « Modification d'un membre » et « Ajout d'un membre » sans nom. | Notification créée une fois par nomination ou par rôle cumulé du destinataire ; titres sans le nom. Agent : `backend-django`. |
| D9 | Moyen | `/associations/` et `/associations/<id>/` | Colonne « Antenne » à « — » pour les 13 associations alors qu'elles ont une antenne ; la fiche s'intitule « … · Mon association » même pour un SU ; aucun lien vers la fiche dans la liste (seulement `/modifier/`). | Colonne lue sur `ville` et non `antenne` ; gabarit de la fiche d'association partagé avec « Mon association ». |
| D10 | Moyen | Site `/adhesion/` étape 1 puis envoi | Le site accepte un téléphone (+243 00 000 8001) que l'API refuse (« +243 suivi de 9 chiffres » commençant par 8 ou 9) : l'erreur n'arrive qu'à l'envoi final, les pièces déposées sont effacées (« Par sécurité… ») et il faut les renvoyer. | Validation du site moins stricte que celle de l'API. Agent : `site-web`. |
| D11 | Moyen | Données de démonstration | `genre` « M » et qualité « Motard » ne figurent pas dans les choix du formulaire (HOMME/FEMME, PROPRIETAIRE/MOTARD ET PROPRIETAIRE) : fiches affichées en « M », filtre Qualité (« MOTARD ») incohérent, listes déroulantes de modification sans présélection. Les demandes d'adhésion de démo n'ont aucune pièce (« Non fournie », cases cochées sans fichier) : VN ne peut pas accepter la demande 1 (« Cochez les 4 pièces »). | `charger_donnees_demo` : valeurs hors énumération, pièces absentes. Agent : `backend-django`. |
| D12 | Mineur | Formulaire d'ajout de membre | Libellés bruts : « Fiche id », « Date naissance », « Lieux naissance », « Telephone », « Qualite », « Etat civil », « Numero carte d electeur », « Rôle » (pour le comité) ; options en capitales ; date de naissance en texte libre. | Libellés issus des noms de champs. |
| D13 | Mineur | Formulaire de famille | Erreurs affichées avec les noms de champs (« qualite : », « annee : »), options « L R L/R » incompréhensibles. Article : « Echec de selection d'image » sans accents. | Messages du formulaire non traduits. |
| D14 | Mineur | Listes et fiche membre | « Antenne de Antenne de démonstration 2 » (préfixe doublé). La fiche membre affiche « Engins 2 » sans liste ni lien vers les engins ni bouton « Ajouter un engin ». | Gabarit : préfixe « Antenne de » + nom contenant déjà « Antenne ». |
| D15 | Mineur | `GET` hors HTMX de `/utilisateurs/nommer/?membre=`, `/engins/ajouter/`, `/membres/ajouter/choix-association/` | La page complète renvoie le fragment de modale seul (sans gabarit, sans styles). | Vues de modale sans repli en page complète. |
| D16 | Mineur | `/application/verrou/` | « 115 comptes connectés » sur la page et « 99 comptes connectés » dans la modale de confirmation. | Deux méthodes de comptage. |
| D17 | Mineur | Site `/associations/` en développement | Logos des associations non affichés : l'adresse `/media/logo/…` de l'API répond 302 vers la connexion (blocage ORB dans Chrome) ; l'API renvoie du `http` que le site écarte. Sans doute propre au développement. | `LoginRequiredMiddleware` sur le service de `/media/` en DEBUG. |
| D18 | Information | Base de démo | Table `cache_limites` absente : la limitation de débit de l'API est désactivée et journalise une erreur à chaque appel (à ajouter à `donnees-demo.md` : `createcachetable`). `donnees-demo.md` dit qu'il n'y a pas de compte SU, alors que `demo.su` existe. Aucune URL de purge (`SITE_PURGE_URL`) : le site garde l'ancien mode jusqu'à 15 minutes après l'interrupteur F-67, sans avertissement en local. | Documentation et réglage local. |

## Résultat par écran

Légende : OK = fonctionne ; Défaut = défaut visible (voir n°) ; 500 = aucune erreur serveur observée.

| Écran (route) | Rôle | Résultat | Défaut | Gravité |
|---|---|---|---|---|
| Connexion `/connexion/` (mauvais mot de passe, blocage, 360/1280) | tous | OK | | |
| Changement forcé du mot de passe `/mon-compte/securite/` (mot de passe faible refusé, autres pages redirigées) | 8 comptes + 1 nommé | OK | | |
| Tableau de bord `/` | PR, VN, VP, VA, AT, VI, SU | Défaut | D1 | Bloquant |
| Tableau de bord `/` | ED | Défaut | D1, D5 | Bloquant |
| Liste des membres `/membres/` : filtres, recherche, pagination, fragment et page complète | PR, VN, VP, VA, AT, VI, SU | Défaut | D1, D14 | Bloquant |
| Liste des membres | ED | Défaut | D5 (200 vide) | Moyen |
| Bouton « Ajouter un membre » (modale et page) | PR, SU | OK | D12 | Mineur |
| Bouton « Ajouter un membre » (choix de l'association) | AT | Défaut | D3, D15 | Majeur |
| Bouton « Ajouter un engin » (choix du membre, formulaire, doublon refusé) | PR, SU, AT | Défaut | D7 | Moyen |
| Sélection de cartes et barre « n cartes sur 8 » | PR, VN, SU | OK (VA, VP, AT, VI : pas de sélection, conforme) | | |
| Aperçu A4 `/membres/cartes/apercu/` : 8 cartes, 9 refusé, non actif refusé, logo, photo, QR, CSS d'impression | PR, VN, SU | OK | | |
| Aperçu cartes | VP, VA, AT, VI, ED | 403 conforme | | |
| Fiche membre `/membres/<id>/` | PR, VN, VP, VA, AT, VI | OK (hors périmètre : 404) | D14 | Mineur |
| Ajout d'un membre par POST réel | PR | OK | | |
| Ajout d'un membre par POST réel | AT | Défaut | D3 | Majeur |
| Ajout d'un engin par POST réel | PR | OK | D7 | Moyen |
| Modification et reprise d'un dossier renvoyé (renvoyé vers saisi) | AT | OK | | |
| Famille : modale et POST invalide | PR | Défaut | D13 | Mineur |
| Circuit : valider saisi vers validé antenne | VA | OK | | |
| Circuit : valider vers validé province ; renvoi avec motif | VP | OK | | |
| Circuit : valider vers actif ; renvoi avec motif | VN | OK | | |
| Renvoi sans motif, validation hors étape, validation par AT, GET de validation | VA, VP, AT | Refusés (conforme) | | |
| « Valider tout le monde » | VA, VP, VN | OK (204 + toast, compte exact) | | |
| « Valider tout le monde » | AT, VI | 403 conforme | | |
| Suppression d'un membre (motif, action exécuter) | PR | OK | | |
| Associations : liste | PR, VN, VP, VA, AT, VI, SU | Défaut | D9 | Moyen |
| Associations : liste | ED | OK (vide, conforme) | D5 | Moyen |
| Fiche association `/associations/<id>/` | SU, VN, VP, VA, AT, VI | Défaut | D9 | Moyen |
| Modifier / ajouter une association | SU, VN | OK | | |
| Modifier / ajouter une association | VP, VA | 403 | D6 | Moyen |
| Demandes d'adhésion : liste (onglets), fiche, renvoi avec motif | SU, VN, VP | OK | D11 | Moyen |
| Demande venue du site : pièces ouvertes (PDF, PNG), cases cochées, validation VP puis acceptation VN | VP, VN | OK (l'association devient active) | | |
| Demande hors périmètre | VP, VA | 404 conforme | | |
| Nomination d'un membre utilisateur (modale, validations, mot de passe initial affiché une fois) | PR | OK | D15 | Mineur |
| Connexion du nouveau nommé et changement du mot de passe | AT (nommé) | OK | | |
| Utilisateurs `/utilisateurs/` | PR, VN, VP, VA, SU | OK | | |
| Communiqués : publication ciblée (coordination, antenne, national), publication vide refusée | ED | OK | | |
| Communiqués : visibilité par périmètre, non lus, lecture, marquer lu en POST (GET : 405) | PR, VN, VP, VA, AT, VI | OK | | |
| Publier un communiqué | PR, VN, AT, VI | 403 conforme | | |
| Notifications `/notifications/` | PR, VA, AT | Défaut | D8 | Moyen |
| Notifications | VI, ED | OK (vide) | | |
| Contenu du site : articles | ED, SU | Défaut | D4 | Majeur |
| Contenu du site : ancienne configuration | ED, SU | Défaut | D2 | Majeur |
| Interrupteur des données réelles (modale, activer, rétablir, journal) | SU | OK | D18 | Information |
| Messages de contact reçus, marquer traité | ED, SU | OK | | |
| Tarifs : liste, fixer (valeurs invalides refusées, nouveau montant daté) | PR, SU | OK | | |
| Tarifs | VN, VP, VA, AT, VI, ED | 403 conforme | | |
| Paiement en ligne (page, modale, activer, désactiver) | SU | OK | | |
| Verrouillage : verrouiller, 503 pour PR/ED, API 503, `/mob/` 503, SU passe, déverrouiller | SU | OK | D16 | Mineur |
| Journal `/journal/` (filtre action, recherche, pagination hors limite, sans secret) | SU | OK | | |
| Recherche globale (XSS neutralisé) | PR, AT, VI, ED | OK | | |
| Fiche et modification d'un engin | PR (OK), AT, VI (modification 403) | OK | | |
| `/mob/` connexion avec DEMO-MOB (mot de passe défini depuis la fiche), espace, photo, accès aux autres membres refusés | membre mobile | OK | | |
| Accès anonyme aux écrans internes | anonyme | Redirection connexion, API 401 | | |
| Site, mode exemple (19 pages, bandeau, vérification et formulaires fermés, API 403 `inactif`) | public | OK | | |
| Site, données réelles : accueil, comité, coordinations, actualités, galerie, associations (annuaire, fiche, 404) | public | OK (listes vides faute de données) | D4, D17 | Majeur |
| Site : vérification par numéro (membre, engin, inconnu, XSS) et par QR `/v/<jeton>/`, aucun champ interdit, `noindex`, `no-store`, captcha après la limite | public | OK | | |
| Site : adhésion en 3 étapes, téléversement des pièces, type refusé, envoi, suivi (bonne et mauvaise adresse e-mail) | public | OK | D10 | Moyen |
| Site : paiement simulé (références, montant 75 000 FC, rappel simulé réussi, suivi « Payés en ligne ») | public | OK | | |
| Site : contact (champs invalides, envoi, piège anti-robot, limite de 5 envois par heure) | public | OK (le message arrive chez ED/SU) | | |
| Captures 360 et 1280 : débordement horizontal de page | tous | Aucun débordement ; tableaux défilants en 360 | | |

## Chiffres

- 61 lignes de résultat (écran par rôle) couvrant une soixantaine d'écrans ou fonctions : application web, espace mobile et site public ; 37 lignes sans défaut, 24 avec défaut ou écart.
- 18 défauts consignés : 1 bloquant, 3 majeurs, 7 moyens, 6 mineurs, 1 information (D1 à D18).
- Aucune erreur serveur 500, aucun gabarit cassé, aucune clé de traduction manquante rencontrés.

## Ce qui n'a pas été vérifié

- Le défilement de la page A4 imprimée (impression réelle, recto verso) : seul l'aperçu est vérifié.
- L'envoi non HTMX (sans JavaScript) du contact, du suivi et de l'adhésion : bloqué par la limite de 5 envois par heure, non réessayé.
- L'aspect des écrans après correction de D1 : les captures ont été prises en bloquant la requête fautive, je n'ai regardé en détail que les listes de membres et l'aperçu des cartes ; les autres ne sont mesurées que pour le débordement horizontal (aucune anomalie).
- Le paiement FlexPaie réel, l'envoi réel d'e-mails, la purge automatique du cache du site (aucune URL de purge en local), la production MySQL et cPanel.
- Le comportement de l'application sous HTTPS, derrière proxy, et les durées de session.
- Le mode dégradé du site quand l'API est coupée (hors du périmètre de ce parcours ; couvert par les tests automatiques).

## État laissé dans la base de démo

La base `demo/demo.sqlite3` contient maintenant les traces du test (aucune donnée réelle) : membres créés 66 à 68 (66 supprimé), engin `DMTEST1`, association « Association Parcours Test Fictive » (active) et sa demande, un compte nommé AT, communiqués `[PARCOURS]`, un tarif de frais de carte à venir (6 000 FC au 01/11/2026), un message de contact traité, un article de test, une clé de site « Site public (test parcours) ». Les 8 comptes `demo.*` ont un nouveau mot de passe (inconnu hors de ma session) : pour les retrouver, relancer `charger_donnees_demo --reinitialiser`. L'interrupteur des données réelles et le paiement en ligne ont été remis à « désactivé ». Le dossier `website/var/cache` (non suivi) a été vidé plusieurs fois, ce qui a pu toucher l'instance du site déjà lancée sur le port 8001.
