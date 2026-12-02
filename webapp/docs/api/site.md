# API `/api/v1/site/` : points d'accès en lecture du site public (lot 2a)

Référence : cahier des charges application web § 2.4 et F-60 à F-64 ; cahier des charges du site § 6. Erreurs communes : `erreurs.md`.
Exemples de réponses (conformes, utilisés par les tests du site) : `website/tests/fixtures/api_site_*.json`.
Livrés : lectures du lot 2a, dépôt de contact, annuaire des associations, vérification publique, demande d'adhésion, suivi et paiement des frais (lot 3, A1 à A4). Les routes inconnues sous `/api/v1/site/` répondent 404 JSON.

## Règles communes

- **Lectures : GET seulement** (405 `Allow: GET` sinon) ; **dépôts : POST seulement** (405 `Allow: POST`). Pas de HEAD ni d'OPTIONS.
- **Ordre des contrôles** : verrou F-07 (503, avant tout) puis clé (401) puis limite de débit (429) puis méthode (405) puis **interrupteur « données réelles » (403 `inactif`)** puis, pour l'initiation d'un paiement seulement, **interrupteur F-65 (403 `paiement_inactif`)**, puis paramètres ou corps (413, 400), puis introuvable (404), puis limite par expéditeur (429).
- **Données réelles ou jeu d'exemple** : `Config.donnees_reelles_actif` (faux par défaut ; seul un super-utilisateur le change, écran « Contenu du site », `POST /contenu-site/donnees-reelles/`, journalisé, purge du cache du site). Faux : le site affiche son jeu d'exemple et **tous** les points d'accès de données (`articles/`, `articles/<slug>/`, `galerie/`, `comite/`, `coordinations/`, `statistiques/`) répondent `403 {"statut": "inactif", "detail": "Données réelles désactivées."}` ; `config/` reste disponible mais minimale. Défense en profondeur : une erreur du site ne peut jamais exposer de donnée réelle.
- **Aucun cookie ni session** ; `Cache-Control: no-cache` sur toutes les réponses (le cache est celui du site, voir S-12).
- **Clé du site** : en-tête `X-Site-Key: fsk_<prefixe>_<jeton>`.
- **Langue** : `?lang=fr|ln|sw|lua|kg`. Une valeur inconnue, ou une langue non activée dans la configuration (F-64), donne le français.
- **Pagination** (articles, galerie) : `?page=1&taille=12` (taille de 1 à 50, 12 par défaut). Réponse `{"total", "page", "pages", "resultats"}`. Une page au-delà de `pages` répond 404 ; la page 1 d'une liste vide est valide (`pages` = 0).
- **Dates** : instants en ISO 8601 avec fuseau (`2026-10-01T09:30:00+01:00`, heure de Kinshasa) ; dates calendaires en `AAAA-MM-JJ`.
- **Fichiers** : adresses absolues bâties sur `PUBLIC_MEDIA_BASE_URL` (stockage public seulement ; jamais le stockage privé). Une image est `{"url", "vignette", "largeur", "hauteur"}` ; sans vignette stockée, `vignette` vaut `url`.
- **Jamais exposés** : identifiants internes, auteur, `is_delete`, brouillons, `integration_code`, chemins disque, données de compte ou de membre, clés.
- **Erreurs de paramètre** (400) : `{"champ": ["message"]}`. Introuvable (404) : `{"detail": "Introuvable."}`, identique pour « n'existe pas » et « non publié ».

## Points d'accès

| Chemin | Paramètres | Contenu |
| --- | --- | --- |
| `config/` | | Configuration publique |
| `articles/` | `lang`, `type` (`article` ou `communique`), `q` (2 à 100 caractères), `page`, `taille` | Articles publiés dont la date de publication est passée, du plus récent au plus ancien |
| `articles/<slug>/` | `lang` | Détail ; recherche par slug uniquement, jamais par clé primaire |
| `galerie/` | `type` (`photo` ou `video`), `page`, `taille` | Éléments publiés (hors supprimés et images principales d'articles) |
| `comite/` | | Comité exécutif national |
| `coordinations/` | | Coordinations avec code, et leurs antennes avec code ; non paginé |
| `statistiques/` | | Agrégats seulement |
| `associations/` | `q` (2 à 100 caractères : nom ou sigle), `coordination` (code), `antenne` (code), `qualite` (art. 8), `page`, `taille` | Annuaire public des associations membres |
| `associations/<slug>/` | | Fiche d'une association ; recherche par slug uniquement |

### `config/`

Toujours disponible, avec `donnees_reelles` (booléen). **Faux** : réponse minimale `{"nom": "FENAMO-RDC", "devise": "Unité, Discipline et Progrès", "langues_actives": ["fr"], "donnees_reelles": false}` (aucune donnée saisie dans l'application web, sauf les langues activées). **Vrai** : réponse complète ci-dessous, plus `"donnees_reelles": true`. Fixture du site : `website/tests/fixtures/api_site_inactif.json`.

`{nom, nom_complet, devise, message_accueil, logo, image_fond, siege, email, telephones[{libelle, numero}], reseaux{facebook, x, youtube, instagram, linkedin}, partenaires[{nom, lien, logo}], langues_actives, paiement_en_ligne, frais{enregistrement, adhesion, devise, date_effet} | null, documents[{titre, type, url, taille, date}], application{version, url, taille, date, notice} | null, mise_a_jour}`

`frais` (ajouté au lot 3, compatible v1) : montants en vigueur des frais d'enregistrement et d'adhésion (F-66, entiers en francs congolais, `devise` = `CDF`) ; `date_effet` est la plus récente des deux dates d'effet ; `null` tant qu'un des deux montants n'est pas fixé ou pas encore en vigueur. Le site additionne les deux pour afficher le total à payer ; le serveur calcule de toute façon le montant réel. `nom` vaut toujours « FENAMO-RDC ». `reseaux` et `lien` : seulement des adresses http(s), sinon `null`. `application` est `null` sans APK ou sans version. `taille` en octets. `mise_a_jour` : dernière modification d'un article publié (`null` s'il n'y en a pas). Le téléphone et l'e-mail ici sont ceux de l'association, saisis dans la configuration du site.

### `articles/`

Élément : `{slug, type, titre, resume, image | null, date_publication, langue, traduit}`. `langue` est la langue réellement servie ; `traduit` est faux seulement quand la langue demandée (active) n'a pas de traduction et que le français est servi (le site affiche alors la mention discrète).

### `articles/<slug>/`

Élément ci-dessus, plus `texte` (HTML à liste blanche, nettoyé à l'enregistrement et de nouveau à la sortie), `video` (`{fournisseur, identifiant}` ou `null`), `galerie` (éléments comme ci-dessous, `article` à `null`), `langues_disponibles` (français + traductions existantes des langues activées) et `mise_a_jour`. Fournisseurs : `youtube` (identifiant de la vidéo) et `facebook` (identifiant = adresse https complète, Facebook n'ayant pas d'identifiant court). Aucun code d'intégration n'est jamais fourni : le site fabrique le lecteur.

### `galerie/`

Élément : `{type, image | null, video | null, legende, date, article}` ; `image` pour une photo, `video` pour une vidéo, l'autre à `null` ; `article` est le slug d'un article publié qui contient l'élément, sinon `null`.

### `comite/`

`{mandat{debut, fin}, membres[{nom, fonction, fonction_code, photo, ordre}]}`. Aucun identifiant de membre, téléphone ni e-mail. `mandat` vaut `{null, null}` tant que F-63 ne saisit pas de dates de mandat (le modèle n'en a pas encore).

### `coordinations/`

`[{code, nom, ordre, antennes[{code, nom, type}]}]`. Sont listées les coordinations qui ont un code officiel et les antennes qui ont un code (le code sert de valeur au formulaire d'adhésion).

### `statistiques/`

`{date_calcul, membres_actifs, engins_actifs, engins_par_type, associations_membres, coordinations, par_coordination[{code, nom, membres_actifs, associations_membres, antennes, engins_actifs}]}`. `engins_actifs` et `engins_par_type` valent `null` tant que les états des engins ne sont pas faits (F-30, F-32) : le site ne doit afficher aucun chiffre d'engins.

### `associations/` et `associations/<slug>/` (lot 3)

Annuaire : seulement les associations à l'état « actif » **et** dont la charte est « active » (art. 10) ; les dossiers en cours, renvoyés, supprimés, suspendus, démissionnaires, exclus ou dissous n'apparaissent pas. Tri par nom. Fixtures : `api_site_associations.json`, `api_site_association_detail.json`.

Élément : `{slug, nom, sigle, f92, qualite, coordination{code, nom} | null, etat, logo | null}`. `f92` est le numéro de l'acte de reconnaissance (récépissé F92 ou arrêté). `qualite` : `fondateur`, `cofondateur`, `effectif`, `sympathisant`, `honneur` (ou vide). `etat` : statut de la charte (toujours `active` ici). `coordination` : celle de l'antenne, à défaut celle de l'association. `logo` : image `{url, vignette, largeur, hauteur}`.

Fiche : l'élément, plus `ville_siege` (la ville seulement), `membres_actifs` (nombre de membres à l'état « actif » de l'association) et `mise_a_jour`. Inconnue, inactive ou charte non active : 404 identique. Le slug est l'adresse publique stable (jamais la clé primaire).

**Jamais exposés** : adresse précise du siège, téléphone, e-mail, responsable, pièces, comptes, identifiants internes, adresse du demandeur, motif de renvoi.

## Vérification publique (lot 3, S-03)

`GET verifier/membre/<x>/` et `GET verifier/engin/<x>/`. Mêmes contrôles que les lectures (verrou 503, clé 401, débit 429, méthode 405, données réelles 403 `inactif`) puis recherche. **Jamais de cache** : `Cache-Control: no-store` (le site ne met rien en cache non plus). Tout ce que le public voit est décidé par `coptapp/services/verification_publique.py` (liste blanche, aucun champ n'y passe par défaut).

- **Nouvel identifiant (F-20, ajout en v1)** : `GET verifier/membre/<code>/<numero>/`, motif `^site/verifier/membre/(?P<code>[A-Za-z0-9-]{1,5})/(?P<numero>\d{7})/$`. Exemple : `verifier/membre/KN-E/0000123/`. L'identifiant `KN-E/0000123` est coupé en deux segments (aucun `%2F` dans le chemin) ; le serveur reconstitue `CODE/NNNNNNN` en majuscules (`kn-e` accepté) et cherche dans `Membre.identifiant`. Mêmes contrôles, même ordre, même réponse que ci-dessous (200 `trouve` / `non_valide`, 404 identique pour inconnu et non actif, `no-store`, comptage en mode `identifiant` sans la valeur). Forme invalide (numéro non à 7 chiffres, etc.) : 404 de route. Le point d'accès `verifier/membre/<x>/` ne change pas et accepte toujours les anciens `MBR…` et les jetons QR. Dans la réponse, `donnees.identifiant` est le nouvel identifiant s'il est attribué, sinon l'ancien `MBR…`.
- `x` : motif de route `[A-Za-z0-9_-]{1,64}` (autre chose : 404 de route, sans appel du service). Membre : identifiant public `MBR` + chiffres (insensible à la casse) ou jeton QR. Engin : numéro FENAMO (moins de 16 caractères) ou jeton QR (16 caractères ou plus). La clé primaire n'ouvre jamais rien ; un jeton d'engin demandé comme membre (et l'inverse) est inconnu.
- **200 `trouve`** (états `actif` et `a_renouveler`) : `{resultat, objet, consulte_le, donnees}`. Membre : `donnees = {identifiant, nom, qualite, association, coordination, antenne, parking, etat, validite_carte, photo}` ; `photo` est une vignette WebP en data URI base64 (15 Ko au plus) ou `null` ; `validite_carte` est `null` tant que F-27 n'existe pas. Engin : `donnees = {numero, type, marque, couleur, plaque, proprietaire, motard, etat, validite_identification}` ; `validite_identification` est `null` tant que l'identification annuelle n'existe pas. Un engin actif dont l'abonnement est échu est `a_renouveler`.
- **200 `non_valide`** (dossier supprimé) : `{resultat, objet, consulte_le}` et rien d'autre.
- **404** `{"detail": "Introuvable."}` : identifiant ou jeton inconnu **et** dossier non actif (saisi, en cours de validation, renvoyé) : réponse strictement identique, pour ne pas révéler qu'un dossier est en cours.
- **Jamais exposés** : adresse, téléphone, e-mail, date et lieu de naissance, filiation, n° d'électeur, n° de permis, pièces jointes, famille, historique, paiements, moteur, châssis, identifiant interne, jeton QR.
- **Comptage** : chaque appel qui atteint le service écrit une ligne `VerificationPublique` (date, objet, mode, résultat) : ni adresse IP, ni valeur saisie. Purge : `manage.py purger_verifications`. **Alerte** : au-delà de `VERIFICATION_ALERTE_INCONNU_PAR_HEURE` (`.env`, 100 par défaut, 0 = aucune) réponses « inconnu » dans l'heure, une ligne d'avertissement du journal `api.verification` et une notification (sans valeur saisie), une fois par heure.
- La limite par adresse IP (20 par heure) reste au site, qui voit les adresses.

Fixtures : `api_site_verifier_membre.json`, `api_site_verifier_engin.json`, `api_site_verifier_non_valide.json`, `api_site_verifier_inconnu.json`.

## Dépôt : `POST /api/v1/site/adhesion/` et `adhesion/suivi/` (lot 3, S-04, S-05, F-12b)

Mêmes contrôles que le contact (verrou 503, clé 401, débit par clé 429 sur le seau `POST`, méthode 405, données réelles 403 `inactif`, puis corps). Réponses personnelles : `Cache-Control: no-store`. **Mode exemple : tout répond 403 `inactif`** (le jeu d'exemple ne crée jamais de demande réelle).

### `POST adhesion/`

Corps **multipart** (`multipart/form-data`) ; autre type : 400 `non_field_errors`. Au plus 13 Mo (12 Mo de pièces, `UPLOAD_PIECES_ASSOCIATION_TOTAL_MAX_MO`, + 1 Mo de champs) : 413 sinon, avant toute lecture du corps. Champs inconnus ignorés (jamais écrits : l'état, la référence, le slug, l'origine sont posés par le serveur).

**Limites de dépôt** (429, `Retry-After`) : 3 demandes par heure pour un même e-mail ou numéro d'acte, **et** un plafond GLOBAL de dépôts avec pièces par heure (`API_DEPOTS_PIECES_PAR_HEURE`, 30 par défaut). Le contrat ne prévoit pas d'en-tête transmettant l'adresse du visiteur : l'API ne voit que l'adresse du serveur du site, donc une limite par adresse IP est impossible ici. Elle reste à la charge du site (cahier du site § 8) ; le plafond global empêche seulement de submerger l'analyse des PDF en changeant d'e-mail. Compromis : une rafale d'abus peut retarder les dépôts légitimes jusqu'à la fin de l'heure. Si le site transmet un jour l'adresse (en-tête signé), ajouter une limite par empreinte de cette adresse.

| Champ | Règle |
| --- | --- |
| `nom`, `sigle`, `num_acte`, `ville_siege`, `adresse_siege`, `nom_responsable` | obligatoires ; 255, 50, 50, 100, 255, 255 caractères au plus ; texte brut (toute balise HTML retirée) |
| `type_acte` | `f92` (récépissé) ou `arrete` |
| `telephone` | contact de la demande : `+243` suivi de **8 à 15 chiffres** (espaces, points, tirets et parenthèses tolérés ; D10). Règle volontairement plus large que celle du paiement (`paiement/`, 9 chiffres dont le premier non nul) : un numéro à 9 chiffres accepté par le site l'est toujours ici |
| `mail` | e-mail valide, 100 caractères au plus (celui du suivi) |
| `charte_acceptee` | `true`, `1`, `on` ou `oui` : obligatoire |
| `coordination` | **code** de la coordination (celui de `coordinations/`), jamais la clé primaire |
| `antenne` | **code** d'une antenne **de cette coordination** (celui de `coordinations/`) |
| `piece_statuts`, `piece_agrement` | obligatoires (statuts avec récépissé F92 ou arrêté ; certificat d'enregistrement ou agrément) ; PDF, JPEG ou PNG (type réel contrôlé), 5 Mo au plus |
| `piece_paiement` | facultative, mêmes règles |
| `ouvert_le` | horodatage Unix (secondes) de l'affichage du formulaire, posé par le site côté serveur ; mêmes règles que le contact (moins de 3 s : `non_field_errors` ; plus de 24 h ou futur : `ouvert_le`) |
| `site_web` | **champ piège** : doit rester vide ; rempli, la réponse est un faux 201 (référence plausible mais fictive, rien d'enregistré) |

Réponses :

- **201** `{"statut": "recue", "reference": "ADH-XXXXXXXXXX", "detail": "<accusé>"}` : aucun écho des données saisies. La demande est une association membre à l'état « saisi », origine `site`, rattachée à l'antenne choisie ; le validateur d'antenne est notifié (F-12b) ; un e-mail d'accusé part au demandeur. Fixture : `api_site_adhesion_recue.json`.
- **400** `{"champ": ["message"]}` : tous les champs en erreur d'un coup (`api_site_adhesion_invalide.json`).
- **409** `{"num_acte": ["Ce numéro d'acte est déjà enregistré."]}` : doublon, casse et espaces ignorés (`api_site_adhesion_doublon.json`).
- **413** `{"detail": "Requête trop volumineuse."}` (`api_site_adhesion_trop_gros.json`).
- **429** `{"detail": "Trop de demandes envoyées : réessayez plus tard."}` : 3 demandes **valides** par heure pour un même e-mail ou un même numéro d'acte (empreintes dans le cache `limites`) ; les dépôts refusés en 400 ne comptent pas ; `Retry-After` (`api_site_adhesion_limite.json`).

### `POST adhesion/suivi/`

Corps JSON (objet, 2 000 octets au plus) ou formulaire encodé : `{reference, mail}` (obligatoires, textes ; référence 30 caractères au plus, e-mail 254).

- **200** `{reference, etat, niveau, motif, mise_a_jour, paiement_recu}` : `etat` = `recue`, `en_verification`, `renvoyee` ou `acceptee` ; `niveau` = `demandeur` (à corriger par l'association), `coordination`, `national` ou vide (acceptée) ; `motif` seulement pour une demande `renvoyee` au demandeur (les renvois internes restent invisibles) ; `paiement_recu` : frais payés en ligne. Jamais de nom de validateur ni de note interne. Fixture : `api_site_adhesion_suivi.json`.
- **404** `{"detail": "Introuvable."}` strictement identique pour une référence inconnue et pour un e-mail qui ne correspond pas (comparaison à temps constant, casse ignorée) ; une demande supprimée ou saisie dans l'application est introuvable aussi (`api_site_adhesion_suivi_introuvable.json`).
- **429** : 10 essais par heure et par **couple (référence, e-mail)** (`api_site_adhesion_suivi_limite.json`), et 30 **échecs 404** par heure pour une même référence (frein aux essais d'e-mails différents). **Écart voulu avec l'ordre général** : ces limites sont lues **avant** la recherche (donc avant le 404), sinon elles ne freineraient pas les essais d'adresses e-mail sur une référence existante ; elles ne révèlent rien (elles comptent la valeur reçue, qu'elle existe ou non). Le compteur par couple (empreinte de la référence et de l'e-mail) ne laisse pas un tiers bloquer le propriétaire d'une référence : il faut connaître son e-mail pour épuiser son compteur. Seul le plafond d'échecs 404 par référence, plus haut (30 par heure, les succès ne comptent pas), reste partagé : un tiers qui connaît la référence peut donc, au prix de 30 essais, geler les essais **de cette référence** pendant le reste de l'heure ; le demandeur est informé par e-mail à chaque décision.
- 400 `{"champ": ["message"]}` (champ absent ou qui n'est pas un texte) ; 413 au-delà de 2 000 octets.

## Paiement des frais (lot 3, S-06, F-65, F-66)

### `POST paiement/`

Ordre : verrou 503, clé 401, débit 429, méthode 405, données réelles 403 `inactif`, **F-65 éteint : 403 `{"statut": "paiement_inactif", "detail": "Le paiement en ligne est désactivé."}`** (avant la lecture du corps ; `config/` donne `paiement_en_ligne`), corps 413 et 400, limite par référence 429, introuvable 404, conflits. Corps JSON (objet, 2 000 octets au plus) ou formulaire encodé : `{reference_adhesion, mail, telephone}` (textes obligatoires). **Aucun montant n'est lu dans la requête** : le serveur le calcule (`enregistrement` + `adhesion` en vigueur, F-66). Champs inconnus ignorés.

- **202** `{"statut": "en_attente", "reference": "PAY-…", "montant": 50000, "devise": "CDF", "detail": "…"}` : la demande est partie vers l'opérateur (mobile money) ; le client confirme sur son téléphone. `reference` (aléatoire) sert à suivre le paiement. Fixture : `api_site_paiement_en_attente.json`. Refus F-65 : `api_site_paiement_inactif.json`.
- **400** `{"champ": ["message"]}` (`api_site_paiement_invalide.json`) ; **413** au-delà de 2 000 octets.
- **404** `{"detail": "Introuvable."}` identique pour une référence d'adhésion inconnue et pour un e-mail qui ne correspond pas (seules les demandes venues du site se paient).
- **409** `{"statut": "deja_paye" | "en_cours", "detail": "…"}` : frais déjà payés, ou paiement en attente depuis moins d'une heure (`api_site_paiement_conflit.json`).
- **422** `{"telephone": ["…"]}` : format `+243` suivi de 9 chiffres (`api_site_paiement_telephone.json`).
- **429** : 5 initiations par heure et par **couple (référence, e-mail)**, et 30 **échecs 404** par heure pour une même référence, lus **avant** la recherche (même écart voulu que le suivi, voir `adhesion/suivi/`) ; `Retry-After` (`api_site_paiement_limite.json`).
- **502** `{"statut": "fournisseur_indisponible"}` : l'opérateur n'a pas répondu, a refusé la demande, ou n'est pas configuré (`api_site_paiement_fournisseur.json`) ; le paiement passe à `echoue`, le client peut réessayer. **503** `{"statut": "indisponible"}` : aucun tarif en vigueur. Ce 503 n'est pas le verrou F-07 (celui-ci porte `statut: "suspendu"`).

### `GET paiement/<reference>/`

`reference` : `PAY-` + 16 caractères (autre forme : 404). 200 `{reference, montant, devise, statut, confirme_le}` ; `statut` = `initie`, `en_attente`, `reussi`, `echoue` ou `expire` ; `confirme_le` renseigné seulement si `reussi`. Un paiement en attente est **revérifié chez le fournisseur** à chaque appel ; s'il ne répond pas, l'état connu est renvoyé. Reste disponible même si F-65 est éteint ensuite (un paiement lancé doit pouvoir être suivi) ; mode exemple : 403 `inactif`. Ni téléphone, ni référence du fournisseur, ni identité. Fixture : `api_site_paiement_statut.json`. Le site interroge cette adresse (par exemple toutes les 5 s pendant 2 minutes) : **la confirmation ne vient jamais du navigateur**.

### Rappel du fournisseur : `POST /api/v1/paiement/flexpaie/rappel/`

**Hors `/site/` et sans clé du site** : FlexPaie n'en a pas. L'authentification est la **signature** HMAC-SHA256 (hexadécimale) du **corps brut** avec `FLEXPAIE_SECRET_RAPPEL`, dans l'en-tête `X-Flexpaie-Signature` ; sans secret configuré, tout rappel est refusé. Après signature, l'état est **revérifié chez FlexPaie** : l'état annoncé par le rappel n'est jamais cru, un montant ou une devise différents rendent le paiement `echoue`. Corps : JSON portant `orderNumber` (ou `reference`), 10 000 octets au plus. Adresse à déclarer chez FlexPaie (`FLEXPAIE_URL_RAPPEL`) : `https://app.fenamordc.cd/api/v1/paiement/flexpaie/rappel/`.

- **200** `{"statut": "ok"}` : traité, **rejouable sans effet de plus** (une ligne de journal par changement d'état). Répond aussi en mode exemple et F-65 éteint : l'argent déjà pris doit être enregistré.
- **403** `{"detail": "Signature invalide."}` : signature absente ou fausse, corps modifié ou illisible ; **aucun effet**. La simulation (signature `X-Simulation-Signature`) n'existe qu'avec `DEBUG=True`.
- **404** paiement inconnu ; **405** (`Allow: POST`) ; **413** ; **502** FlexPaie injoignable pour la revérification (il rejouera) ; **503** FlexPaie non configuré, ou verrou F-07 (corps `statut: "suspendu"`, FlexPaie rejouera ; la commande cron `relancer_paiements_en_attente` rattrape aussi les confirmations manquées).
- Aucun cookie, aucune session ; `Cache-Control: no-store`.

## Dépôt : `POST /api/v1/site/contact/` (S-07, F-62)

Même clé `X-Site-Key`, mêmes contrôles que ci-dessus avec `POST` pour seule méthode permise (405 `Allow: POST` sinon). Ordre : verrou F-07 (503) puis clé (401) puis limite de débit par clé (429, seau `POST`) puis méthode (405) puis **données réelles (403 `inactif`)** puis corps (413, 400) puis limite par expéditeur (429). **Mode exemple : refusé en 403 `inactif`**, le cahier ne disant rien ; sinon le jeu d'exemple alimenterait la boîte réelle des éditeurs. Le site doit alors afficher « formulaire indisponible » sans appeler l'API (il le sait par `config/`).

Corps : JSON (`Content-Type: application/json`, objet) ou formulaire encodé ; au plus 20 000 octets (413 sinon). Champs ignorés s'ils sont inconnus (jamais écrits en base).

| Champ | Règle |
| --- | --- |
| `nom` | obligatoire, 2 à 100 caractères |
| `mail` | e-mail valide, 254 caractères au plus, **ou** `telephone` (au moins l'un des deux) |
| `telephone` | chiffres, espaces, `+ . - ( )`, 8 à 15 chiffres, 20 caractères au plus |
| `objet` | obligatoire, 100 caractères au plus |
| `message` | obligatoire, 10 à 3 000 caractères, deux liens (`http://`, `https://`, `www.`) au plus ; les retours à la ligne sont gardés |
| `ouvert_le` | **obligatoire** : horodatage Unix (secondes) de l'affichage du formulaire, posé par le site côté serveur (dans un champ signé ou la session, pas modifiable par le navigateur) ; envoi moins de 3 s après : 400 `non_field_errors` ; plus de 24 h ou dans le futur : 400 `ouvert_le` |
| `site_web` | **champ piège** : invisible, doit rester vide. Rempli : réponse 201 identique à un succès, rien n'est enregistré (le robot ne sait pas qu'il est détecté) |

Texte brut seulement : toute balise HTML est retirée (contenu de `script` et `style` effacé), les entités sont décodées puis `<` et `>` supprimés, les caractères de contrôle retirés, les espaces normalisés. `nom`, `objet` tiennent sur une ligne. Un champ qui n'est pas un texte (liste, objet) est refusé. Le site échappe quand même à l'affichage.

Réponses :

- **201** `{"statut": "recu", "detail": "<accusé à afficher>"}` : aucun identifiant ni écho des données. Fixture : `api_site_contact_recu.json`.
- **400** `{"champ": ["message"]}` (champs `nom`, `mail`, `telephone`, `objet`, `message`, `ouvert_le`, `non_field_errors`) ; plusieurs champs à la fois. Corps illisible : `non_field_errors`. Fixture : `api_site_contact_invalide.json`.
- **413** `{"detail": "Requête trop volumineuse."}` (`api_site_contact_trop_gros.json`).
- **429** `{"detail": "Trop de requêtes."}` (limite de la clé, `SITE_API_LIMITE_POST`) ou `{"detail": "Trop de messages envoyés : réessayez plus tard."}` (3 messages par heure pour un même e-mail ou téléphone, compteur du cache `limites`, empreinte seulement) ; `Retry-After` en secondes (`api_site_contact_limite.json`).
- 401, 403 `inactif`, 405, 503 : voir `erreurs.md`.

La limite **par adresse IP** (cahier du site § 8) reste au site : l'API ne voit que l'adresse du serveur du site.

Côté application web : le message est stocké (`virtrine.Contact`, colonnes additives `cree_le`, `traite_par`, `traite_le`, migration 0023 réversible), une ligne F-70 `creation` est écrite **sans donnée personnelle** (origine, présence d'un e-mail ou téléphone, taille du message ; auteur vide) et une notification (`Notification`, sans destinataire nominatif, texte sans donnée) est créée : SU et président la voient (matrice § 4.3). Les éditeurs (ED), qui n'ont pas de panneau de notifications selon la matrice, voient le compteur « à traiter » de l'écran des messages.

Consultation (F-62, SU et ED seulement ; 403 pour les autres, redirection vers la connexion pour un anonyme ; les messages sont nationaux, sans périmètre) :

- `contact` : `GET /contenu-site/messages/`. Contexte : `contacts` (= `page_obj`, 20 par page, `?page=`, plus récent d'abord), `page_obj`, `nb_a_traiter`. Éléments : `nom`, `mail`, `phone`, `raison` (objet), `description` (message), `traiter`, `cree_le`, `traite_par`, `traite_le`.
- `contact-view` : `GET /contenu-site/messages/<id>/` (lecture, ne modifie rien) ; `POST` (CSRF) marque « traité » : idempotent, journal F-70 `modification` (`avant` `{traiter: false}`, `après` `{traiter: true}`), auteur et date conservés. Contexte : `contact`.

## Pré-enregistrement des demandeurs de carte (F-17, F-20b à F-20e ; S-14 à S-16)

Le pré-enregistrement n'est **pas** un membre : aucun identifiant F-20 n'est consommé. Le membre n'est créé (état « saisi ») qu'à la confirmation au bureau. Fixtures : `website/tests/fixtures/api_site_preinscription_{antennes,programmee,reprogrammee,invalide,doublon,complet,fermee,limite,occupe,suivi,suivi_introuvable,annulee}.json`.

Ordre des contrôles : verrou F-07 (503) puis clé (401) puis débit par clé (429) puis méthode (405 `Allow`) puis données réelles (403 `inactif`, **mode exemple : rien n'est créé**) puis corps (413, 400) puis accueil fermé (403 `preinscription_fermee`) puis champs (400) puis **doublon d'identité** (409 `doublon`) puis **plafond de dépôts de l'antenne** (409 `complet`) puis agenda plein (409 `complet`) puis plafond global horaire (429) ; base occupée : 503 avec `Retry-After`. C'est l'ordre du code (`api/views_preinscription.py` et `services.preinscriptions.recevoir_preinscription`). `Cache-Control: no-store` partout sauf `GET preinscription/antennes/` (`no-cache` : le site la garde 5 minutes). Aucun cookie.

### `GET preinscription/antennes/`

Antennes dont l'accueil est ouvert (F-17), triées par nom : `[{code, nom, type, coordination{code, nom} | null, adresse_bureau, horaires, prochaine_date}]`. `type` : `commune`, `territoire` ou `null`. `prochaine_date` (`AAAA-MM-JJ`, au plus tôt J+1) vaut `null` quand l'horizon est plein : le site affiche « complet ». **La capacité n'est jamais donnée.** Fixture : `antennes`.

### `GET associations/?antenne=<code>`

Paramètre ajouté (compatible) : associations actives **de l'antenne de ce code et de sa coordination** (même périmètre que la modale de confirmation au bureau) (`[A-Za-z0-9_-]{1,20}`, sinon 400 `{"antenne": [...]}`). Le formulaire envoie ensuite le **slug** de l'association choisie.

### `POST preinscription/` (S-14)

Multipart (ou formulaire encodé), **5 Mo au plus** pour tout le corps (`API_PREINSCRIPTION_CORPS_MAX_MO`, 5 par défaut ; 413 sinon, contrôlé avant la lecture) : deux pièces compressées par le navigateur (environ 300 Ko), 2 Mo au plus chacune (`PREINSCRIPTION_PIECE_MAX_MO`).

| Champ | Règle |
| --- | --- |
| `nom`, `prenom` | obligatoires, 40 caractères au plus ; `postnom` facultatif |
| `genre` | `homme` ou `femme` |
| `date_naissance` | `AAAA-MM-JJ`, 18 ans ou plus |
| `telephone` | obligatoire, `+243` et 9 chiffres (`0812345678`, `243…`, séparateurs tolérés) |
| `mail` | facultatif |
| `qualite` | `motard`, `proprietaire` ou `les_deux` |
| `coordination` | code (facultatif ; s'il est donné, l'antenne doit lui appartenir) |
| `antenne` | **obligatoire**, code d'une antenne ouverte |
| `association` | facultatif, **slug** de l'association (`associations/?antenne=`) |
| `parking` | facultatif, texte libre, 100 caractères au plus |
| `photo`, `piece_identite` | facultatifs, fichiers JPEG ou PNG (type réel vérifié, EXIF et GPS retirés, recompression, stockage privé) |
| `consentement` | `true` obligatoire |
| `ouvert_le` | obligatoire, horodatage Unix de l'affichage du formulaire (règles du contact : 3 s au moins, 24 h au plus) |
| `site_web` | **champ piège** : rempli, faux 201 de même forme (code fictif, rien d'enregistré) |

Réponses :

- **201** `{statut: "programmee", code: "K482915", rendez_vous, ordre, antenne{code, nom, adresse_bureau, horaires}, pieces_a_apporter[], pieces_a_apporter_libelles[], detail, detail_code}` : `pieces_a_apporter` donne des **codes stables** que le site traduit (`piece_identite`, `jeton_residence`, `photo`, plus `permis` pour un motard) ; `pieces_a_apporter_libelles` donne les mêmes pièces, dans le même ordre, en français (compatibilité, ajouté) ; `detail` reste le texte français de l'accusé et `detail_code` (ajouté) son code stable `preinscription_enregistree`. Aucun écho des données personnelles (`programmee`). Le rendez-vous est au premier jour ouvrable libre à partir de J+1, par ordre d'arrivée.
- **400** `{"champ": ["message"]}`, tous les champs d'un coup, y compris `photo` / `piece_identite` refusées (le dépôt entier est refusé, rien n'est écrit) et `non_field_errors` (corps illisible, envoi trop rapide) (`invalide`).
- **403** `{"statut": "preinscription_fermee", "detail"}` : accueil fermé ou non configuré ; prime sur les erreurs de champ (`fermee`).
- **409** `{"statut": "doublon"}` : un pré-enregistrement actif existe pour la **même identité** (nom, date de naissance et téléphone identiques) ; le message ne parle jamais du téléphone (`doublon`). `{"statut": "complet"}` : aucun jour libre dans l'horizon, **ou** l'antenne a déjà reçu ce jour autant de dépôts que sa capacité du jour (plafond par antenne, quel que soit l'état des dépôts) ; choisir une autre antenne ou réessayer demain (`complet`). Un téléphone déjà utilisé avec une **autre identité** est **accepté** et seulement signalé à l'agent ; un doublon avec un **membre** déjà inscrit est accepté sans le révéler (signalé à l'agent dans l'application, avec l'identifiant seulement si le membre est dans son périmètre).
- **413** `{"detail": "Requête trop volumineuse."}`.
- **429** : filet global horaire (`PREINSCRIPTION_DEPOTS_PAR_HEURE`, 600 par défaut ; le premier verrou est le plafond par antenne), `Retry-After` jusqu'à l'heure pleine (`limite`).
- **503** `{"detail"}` avec `Retry-After: 5` : base momentanément occupée après quatre essais (`occupe`).

La limite de 3 dépôts par jour et par IP et le captcha restent au site (qui voit les adresses).

### `POST preinscription/suivi/`, `preinscription/annuler/`, `preinscription/reporter/` (S-16)

Corps JSON ou formulaire, 2 000 octets au plus : `{code, telephone}`. Le code est toléré en minuscules, avec espaces ou tirets (`k 482-915` = `K482915`) ; le téléphone est normalisé. **Code de suivi** : nouveau format `^[A-Z][0-9]{6}$` (lettre = première lettre du code officiel de la coordination de l'antenne, 6 chiffres tirés au hasard, zéros de tête compris) ; les anciens `PRE-XXXXX-XXXXX` restent acceptés.

- **200** `{code, etat, rendez_vous, ordre, date_initiale, antenne{code, nom, adresse_bureau, horaires}, reports_restants, mise_a_jour}` (même corps pour les trois). `etat` : `programmee`, `reprogrammee`, `confirmee`, `absente`, `annulee`, `expiree`. `reprogrammee` : le rendez-vous est toujours programmé mais l'antenne en a changé la date (fermeture, jour férié, report au bureau) sans demande du demandeur ; le site l'affiche comme un rendez-vous programmé en précisant le changement. `date_initiale` (ajouté, compatible v1) : date du premier rendez-vous donné quand la date a changé depuis (report demandé ou reprogrammation), sinon `null` ; un report demandé par le demandeur garde `etat` = `programmee` avec `date_initiale` renseignée. Fixtures : `api_site_preinscription_suivi.json`, `api_site_preinscription_reprogrammee.json`. `annuler/` renvoie `annulee` ; `reporter/` renvoie le nouveau rendez-vous (placé après l'ancien, en fin de file du jour) et décompte un report (2 au plus) (`suivi`, `annulee`).
- **404** `{"detail": "Introuvable."}` **strictement identique** pour un code inconnu et pour un téléphone qui ne concorde pas (`suivi_introuvable`).
- **409** `{"statut": "non_modifiable"}` (déjà confirmé, annulé, expiré), `{"statut": "reports_epuises"}`, ou `{"statut": "complet"}` (report sans jour libre). 
- **429** : 10 essais par heure et par **couple (code, téléphone)**, et 30 **échecs 404** par heure et par code (suivi, annulation et report confondus), lus **avant** la recherche ; empreintes seulement dans le cache `limites` ; `Retry-After` (`limite`). Les essais d'un autre couple ne sont pas bloqués par ceux d'un tiers.
- **429 par téléphone et par visiteur** (le code court n'ayant que ~20 bits de hasard) : au-delà de **10 échecs 404 par heure** ou **30 par jour** pour un même COUPLE (téléphone, visiteur) (empreinte du numéro normalisé ; suivi, annulation et report confondus ; `PREINSCRIPTION_ECHECS_TELEPHONE_PAR_HEURE` et `_PAR_JOUR`), et, comme filet, au-delà de **100 échecs par jour** pour le téléphone tous visiteurs confondus (`PREINSCRIPTION_ECHECS_TELEPHONE_PAR_JOUR_GLOBAL`). Réponse `{"detail": "Trop d'essais : réessayez plus tard ou présentez-vous au bureau de l'antenne."}` avec `Retry-After`, lue avant la recherche : le bon code lui-même attend la fin de la fenêtre. Seuls les échecs comptent. Le 404 reste strictement identique pour un code inconnu et un téléphone différent.
- **En-tête `X-Visiteur`** (envoyé par le site sur suivi, annulation et report) : empreinte du visiteur = HMAC-SHA256 salé (sel propre au site) du préfixe IP (/24 en IPv4, /64 en IPv6), en **32 caractères hexadécimaux** (minuscules). Absent ou mal formé : valeur `inconnu` (tous les visiteurs sans empreinte partagent alors un même compteur). Un tiers n'épuise ainsi que son propre compteur, pas celui du demandeur.
- **400** `{"code": [...], "telephone": [...]}` : champ absent ou trop long.

**Jamais exposés** (dans aucune réponse) : nom, postnom, prénom, date de naissance, genre, téléphone, e-mail, association, parking, pièces, identifiants internes, empreinte de doublon, capacité de l'antenne. Le code et le téléphone voyagent dans le corps, jamais dans l'adresse : le journal des requêtes n'en contient donc aucun (`fenamo/journal.py` n'a pas besoin de masque pour ces chemins).

Réglages `.env` : `PREINSCRIPTION_ECHECS_TELEPHONE_PAR_HEURE`, `PREINSCRIPTION_ECHECS_TELEPHONE_PAR_JOUR`, `PREINSCRIPTION_ECHECS_TELEPHONE_PAR_JOUR_GLOBAL`, `API_PREINSCRIPTION_CORPS_MAX_MO`, `PREINSCRIPTION_PIECE_MAX_MO`, `PREINSCRIPTION_DEPOTS_PAR_HEURE`, `PREINSCRIPTION_REPORTS_MAX`.

## Lettre d'information : `POST /api/v1/site/newsletter/` et `newsletter/desinscription/` (S-17, F-69)

**Collecte seulement** : l'application n'envoie rien. Mêmes contrôles et même ordre que `contact/` : verrou 503, clé 401, débit par clé 429 (seau `POST`), méthode 405 (`Allow: POST`), **données réelles 403 `inactif`** (y compris pour la désinscription), corps (413, 400), limite par e-mail (429). `Cache-Control: no-store`. Corps JSON (objet) ou formulaire encodé, 4 000 octets au plus. Jamais d'e-mail ni de jeton dans l'adresse ni dans les journaux.

### `POST newsletter/`

Corps : `{mail, consentement: "true", langue, source, ouvert_le, site_web: ""}`.

| Champ | Règle |
| --- | --- |
| `mail` | obligatoire, e-mail valide, 254 caractères au plus ; enregistré en minuscules |
| `consentement` | `true`, `1`, `on` ou `oui` : obligatoire |
| `langue` | `fr`, `ln`, `sw`, `lua` ou `kg` ; une valeur absente ou inconnue donne `fr` (jamais une erreur) |
| `source` | obligatoire : `article` ou `communique` |
| `ouvert_le` | obligatoire, horodatage Unix de l'affichage du formulaire (règles du contact : 3 s au moins, 24 h au plus) |
| `site_web` | **champ piège** : rempli, faux 201 identique, rien n'est enregistré |

- **201** `{"statut": "recu", "detail": "Inscription enregistrée."}` : **strictement identique** pour un nouvel abonné, un e-mail déjà inscrit (aucune ligne créée) et un désinscrit réinscrit (réactivé, nouveau consentement, nouveau jeton). Aucun écho de l'e-mail, aucun identifiant, aucun jeton.
- **400** `{"mail": [...], "consentement": [...], "source": [...], "ouvert_le": [...], "non_field_errors": [...]}` : tous les champs en erreur d'un coup (`non_field_errors` : corps illisible, envoi trop rapide).
- **413** `{"detail": "Requête trop volumineuse."}`.
- **429** : limite de la clé (`{"detail": "Trop de requêtes."}`) ou **3 essais par heure pour un même e-mail** (empreinte dans le cache `limites`) `{"detail": "Trop de demandes : réessayez plus tard."}` ; `Retry-After`.

### `POST newsletter/desinscription/`

Corps : `{"jeton": "<43 caractères>"}` (`[A-Za-z0-9_-]`, jamais dans l'adresse). **200** `{"statut": "desinscrit", "detail": "…"}` que le jeton soit valide, inconnu ou déjà utilisé (idempotent, aucun indice). **400** `{"jeton": [...]}` si le jeton est absent ou mal formé. 413 et 429 (clé) comme ci-dessus. Le jeton est celui du lien du fichier d'export (`<SITE_PUBLIC_URL><NEWSLETTER_CHEMIN_DESINSCRIPTION><jeton>/`, réglage `.env`, `/lettre/desinscription/` par défaut) : la page du site demande une confirmation puis envoie le jeton en POST.

Côté application : modèle `virtrine.AbonneNewsletter` (migration 0024, additive), service `virtrine/services/newsletter.py`, écran F-69 `/contenu-site/abonnes/` (SU, ED, PR) et export CSV `POST /contenu-site/abonnes/export/` (journalisé F-70 sans donnée personnelle).

## Clés du site

- Modèle `api.CleSite` : nom, préfixe (8 caractères hexadécimaux, unique), empreinte SHA-256 de la clé entière, `active`, `cree_le`, `revoquee_le`, `derniere_utilisation` (écrite au plus une fois par heure). La clé en clair n'est jamais stockée ni journalisée ; un refus est journalisé (adresse, chemin, préfixe s'il est bien formé).
- Créer : `python manage.py creer_cle_site --nom "Site public"` (la clé n'est affichée qu'une fois). Révoquer : `python manage.py revoquer_cle_site <prefixe>` (effet immédiat).
- **Deux clés actives au plus.** Rotation sans coupure : (1) créer la nouvelle clé ; (2) la mettre dans `SITE_API_KEY` du `.env` du site et recharger l'application du site ; (3) vérifier que le site répond ; (4) révoquer l'ancienne clé. Une troisième création est refusée tant qu'une clé n'est pas révoquée.
- **`SITE_API_KEY` du `.env` de `webapp`** : repli de développement, accepté **seulement si `DEBUG=True`**. En production il n'ouvre plus rien ; seules les clés `CleSite` comptent.

## Limite de débit

Par clé, fenêtre fixe d'une minute : `SITE_API_LIMITE_GET` (300 par défaut) et `SITE_API_LIMITE_POST` (30 par défaut, pour les dépôts des lots suivants), réglables dans `.env`. Au-delà : 429 `{"detail": "Trop de requêtes."}` avec `Retry-After` en secondes. Une requête sans clé valide (401) n'use aucun compteur. Les compteurs sont dans le cache `limites` (`DatabaseCache`, table `cache_limites`), partagé entre les processus de Passenger : **lancer une fois `python manage.py createcachetable`** à l'installation et après chaque base neuve (les tests la créent seuls). Si la table manque, la limite est inactive et l'erreur est journalisée (`api.limites`).

## Réglages

`PUBLIC_MEDIA_BASE_URL` (production : `https://app.fenamordc.cd/media/`) ; vide, l'adresse est déduite de la requête. Voir `.env.example`.

## Compatibilité

Ajouter un champ est compatible ; retirer ou renommer un champ, ou changer son sens, impose `/api/v2/`. Le site doit ignorer les champs inconnus.
