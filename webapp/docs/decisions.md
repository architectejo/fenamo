# Décisions de l'utilisateur dérogeant ou précisant les cahiers des charges

Ce fichier consigne les décisions explicites de l'utilisateur. Le cahier des charges n'est pas modifié.

## 2026-10-15 : identifiant et mot de passe initial d'un membre nommé (dérogation à F-02)

**F-02** prévoit un mot de passe temporaire aléatoire à changer à la première connexion.

**Décision de l'utilisateur** (prévenu du risque, il a choisi) : à la **nomination d'un membre** (`compte.services.nominations.nommer`, via
`comptes.creer_compte_pour_membre`), le nom d'utilisateur **et** le mot de passe initial sont tous deux `prenom[nombre]@fenamordc.hub` :

- prénom = premier mot du nom du membre, en minuscules ASCII, sans accents, espaces, apostrophes ni tirets (« Jean-Pierre » donne `jeanpierre`,
  « Élise » donne `elise`) ;
- nombre = 4 chiffres (1000 à 9999) tirés avec le module `secrets` (jamais un compteur) ; nouveau tirage en cas de collision, unicité sans tenir
  compte de la casse, 50 tirages au plus puis erreur explicite ;
- un membre qui a déjà un compte garde ses identifiants.

**Inchangé** : F-03 (comptes visiteur et éditeur) et F-05 (réinitialisation) gardent un mot de passe aléatoire de 12 caractères.

**Risque connu** : tant que la première connexion n'a pas eu lieu, le mot de passe est prévisible (déductible du nom d'utilisateur, qui est le
prénom plus 9000 possibilités). Quiconque connaît ou devine l'identifiant peut prendre le compte avant son titulaire.

**Garde-fous**
1. Le compte est créé avec `doit_changer_mot_de_passe=True` ; `ChangementMotDePasseMiddleware` bloque toute autre page (API comprise) tant que
   le mot de passe n'est pas changé ; seules la page de changement, la déconnexion et les fichiers statiques restent accessibles.
2. Le nouveau mot de passe passe `validate_password`, diffère de l'ancien et ne contient ni le nom d'utilisateur ni sa partie avant `@`.
3. L'identifiant et le mot de passe initial sont renvoyés **une seule fois** à l'auteur de la nomination, dans la réponse directe (`no-store`,
   `hx-history=false`) : jamais en messages, en session, en `HX-Trigger` ni au journal ; le journal ne contient jamais le mot de passe, même haché.
4. django-axes continue de limiter les essais de connexion ; l'auteur doit communiquer l'identifiant au membre sans délai.
5. Recommandation : nommer le membre au moment où il peut se connecter immédiatement, et réinitialiser (F-05) un compte jamais utilisé.

### Compléments à la dérogation F-02 (audit sécurité du 2026-10-15)

6. **Jamais affiché** : tant que `doit_changer_mot_de_passe` est vrai, l'identifiant « prenom1234@fenamordc.hub » (qui est le mot de passe initial)
   s'affiche masqué « prenom****@fenamordc.hub » partout sauf dans la réponse unique de la nomination : fiche du membre, vue de l'antenne,
   modales de gestion des comptes, historique, journal, communiqués (`compte.services.journal.identifiant_affichable`, filtre `identifiant_affiche`).
7. **Blocage par identifiant** : `AXES_LOCKOUT_PARAMETERS = ['username']`. Cinq échecs sur un même identifiant bloquent la connexion 30 minutes,
   quelle que soit l'adresse IP (avant : couple identifiant + adresse, contourné en changeant d'adresse). Le blocage par adresse seule reste à part
   (`IP_ECHECS_MAX`, 30). Contrepartie acceptée : un tiers qui connaît un identifiant peut le bloquer 30 minutes (déni de service limité, sans accès).
8. **Durée de validité** : un mot de passe initial ou temporaire (nomination, compte externe, réinitialisation F-05, compte créé par la gestion
   technique) expire au bout de `MOT_DE_PASSE_INITIAL_JOURS` jours (7 par défaut, réglable dans `.env`). Au-delà, la connexion est refusée (403,
   journalisée « mot de passe initial expiré », sans session) jusqu'à ce qu'un supérieur le réinitialise (F-05), ce qui relance le délai. Date de
   référence : `Compte.mot_de_passe_temporaire_le` (vide : date de création du compte). Changer son mot de passe efface la date.

## 2026-10-15 : interrupteur « données réelles » et mode exemple du site (identifiant DR-01)

**Extension demandée par `instructions.md`, point 3** : elle ne figure pas dans le cahier des charges (F-60 désigne les articles et la galerie, F-65
le paiement en ligne) ; elle porte l'identifiant **DR-01** ; elle est désormais entrée au cahier des charges sous **F-67** (décision de l'utilisateur du 2026-10-15).

- `Config.donnees_reelles_actif` (faux par défaut) : tant qu'il est faux, le site public affiche son **jeu d'exemple** (mode exemple) et les points
  d'accès `/api/v1/site/` de données répondent 403 ; vrai, le site affiche les données réelles.
- **Super-utilisateur seul**, par une modale de confirmation (POST + CSRF), motif facultatif de 500 caractères au plus (`contenu.MOTIF_MAX`).
- Chaque changement est journalisé (F-70 : auteur, date, avant / après, motif) puis demande la purge du cache du site.
- La lecture de l'état (`virtrine.services.etat_donnees_reelles`) est en lecture seule : un GET ne crée jamais la ligne de configuration.
- Le site `website/` bascule en mode exemple de son côté quand l'API refuse (voir `website/docs`).

## 2026-10-15 : retrait de `/ancien-site/` (audit sécurité, F-60)

Les routes publiques de l'ancien site (`/ancien-site/`, `activites/`, `article/<id>`, `portail/`, `a-propos-de-nous/`, `confidentiel/`) sont retirées :
elles ignoraient l'interrupteur « données réelles », exposaient les brouillons, donnaient une erreur 500 sur un identifiant inconnu et le portail
créait une association membre sans connexion. Le site public passe uniquement par `/api/v1/site/`. Gabarits, ressources et tests morts supprimés ;
`/contenu-site/configuration/` est conservé (gabarit simplifié). **À noter** : `POST /api/v1/site/contact/` (cahier § 2.4) n'est pas encore
implémenté ; en attendant, plus aucun message de contact ne peut être déposé.

## 2026-10-16 : lot 3 du site public, socle serveur (associations membres, vérification publique, tarifs)

### Décisions de l'utilisateur

1. **Paiement en ligne FlexPaie dans le lot** (fournisseur SIMULÉ en développement). Cela contredit le § 5.9 du cahier des charges
   (« elle n'encaisse rien en ligne dans ce chantier ») : le § 5.9 est corrigé en conséquence. F-65 reste l'interrupteur (SU, désactivé par
   défaut).
2. **Circuit d'adhésion venue du site : coordination, puis national.** Le validateur d'antenne (VA) de l'antenne choisie REÇOIT la
   notification mais NE VALIDE PAS ; la matrice du § 4.3 est conservée (associations membres : VP = V1, VN = V2 finale, VA = créer).
   F-12b est corrigée en conséquence. Circuit implémenté (`coptapp.services.associations`) : saisi -> valide_province (VP) -> actif (VN) ;
   PR et SU enchaînent les deux étapes ; renvoi au niveau juste en dessous avec motif (valide_province -> saisi, saisi -> renvoye).
3. **Vérification d'engin incluse**, avec le minimum de F-30 et F-32 sur l'engin : type `moto` ou `tricycle` (`Moto.type_engin`) et état
   (`Moto.etat`, « actif » par défaut tant que le circuit F-32 n'est pas branché, « supprime » synchronisé avec `is_delete`).
4. **Identifiant MBR enregistré** : champ `Membre.identifiant_mbr`, unique, `MBR` + 7 chiffres tirés de la clé primaire (séquence de la base,
   sans « dernier + 1 »). Migration en trois étapes : 0065 `AddField` nul, 0066 `RunPython` par lots, 0067 `AlterField` unique ; `jeton_qr`
   (membre et engin) a un `default` appelable (`secrets.token_urlsafe(16)`), jamais figé. **Photo** de la vérification publique : vignette
   WebP encodée en base64, environ 15 Ko au plus, aucune adresse publique.

### Propositions de l'architecte appliquées, À CONFIRMER par la FENAMO

- Qualités de l'association (art. 8) : 5 valeurs (fondateur, co-fondateur, effectif, sympathisant, d'honneur).
- États affichés par la vérification : membre ou engin saisi / validé antenne / validé province / renvoyé = réponse « inconnu » IDENTIQUE à un
  identifiant inexistant ; supprimé = « non valide » sans autre détail ; actif et à renouveler affichés. La « carte perdue » n'existe pas encore.
- Validité de la carte (et de l'identification de l'engin) = `null` tant que F-27 n'existe pas.
- Annuaire public : associations ACTIVES seulement (état « actif » et statut de la charte « active »), n° F92 public, adresse de fiche par slug
  (jamais l'identifiant interne). Les associations existantes deviennent « actif » à la migration.
- Notification d'une demande sans validateur d'antenne en poste : repli sur les validateurs provinciaux (VP) de la coordination.
- Pièces de l'art. 9 : PDF, JPG ou PNG, type réel vérifié, 5 Mo par fichier et 12 Mo au total par association (réglages
  `UPLOAD_PIECE_ASSOCIATION_MAX_MO` et `UPLOAD_PIECES_ASSOCIATION_TOTAL_MAX_MO`), stockage privé, servies par la vue contrôlée.
- Comptage des vérifications : date, objet, mode, résultat, sans adresse IP ni lien vers la fiche ; purge par `manage.py purger_verifications`
  (365 jours par défaut, `VERIFICATIONS_CONSERVATION_JOURS`) ; la limite de 20 vérifications par heure et par adresse IP reste celle du site.
- Tarifs (F-66) : un montant est une ligne datée jamais modifiée ; la date d'effet ne peut pas être dans le passé ; PR et SU seulement.

## 2026-10-16 : lot 3, suite serveur (paiement en ligne B4, demande d'adhésion B5)

- Paiement : `coptapp.services.paiement` (fournisseurs `flexpaie` et `simulation`). Le montant vient toujours de `tarif_en_vigueur` ; le paiement
  d'adhésion règle les frais d'enregistrement + d'adhésion (art. 9) : **à confirmer par la FENAMO**. Un rappel n'est jamais cru : signature vérifiée
  puis état revérifié chez le fournisseur. Format FlexPaie (initiation, vérification, signature HMAC du rappel) = **hypothèses** documentées en tête
  de `flexpaie.py`, à confirmer avec la documentation marchande. La simulation n'existe qu'avec DEBUG=True ; `check --deploy` échoue (fenamo.E002) sinon.
- Un paiement d'adhésion réussi coche la preuve de paiement (`verif_paiement`) et tient lieu de pièce de paiement pour le circuit F-13.
- Demande d'adhésion (F-12b) : `coptapp.services.adhesion`. Pièces statuts et agrément obligatoires, paiement facultatif. E-mail au demandeur à
  CHAQUE décision (validation ou renvoi) ; un renvoi interne ne montre jamais son motif. Pas encore de service de correction par le demandeur après
  un renvoi (à définir avec l'architecte).

## 2026-10-16 : corrections de l'audit du lot 3 (paiement, limites, RGPD, circuit des demandes)

- **Paiement** : un statut « réussi » n'est accepté que si FlexPaie renvoie le montant, la devise ET la référence interne, et que les trois
  concordent avec le paiement. Une valeur différente rend le paiement `echoue` ; une valeur absente le laisse en attente ; dans les deux cas une ligne
  est écrite au journal (F-70).
- **Limites par expéditeur du suivi et du paiement** : comptées par couple (référence, e-mail), plus un plafond de 30 échecs 404 par référence et par
  heure. Un tiers ne bloque donc plus une référence avec quelques essais ; il reste un déni de service résiduel d'une heure au prix de 30 échecs.
- **Niveau public d'une demande renvoyée** : `niveau = "demandeur"` (à corriger par l'association), et non plus `"antenne"`, puisque le renvoi
  revient à l'association.
- **RGPD, purge des demandes du site non abouties** (commande `purger_demandes_abandonnees`) : demandes renvoyées ou supprimées, sans changement depuis
  plus de `DEMANDES_ABANDONNEES_CONSERVATION_MOIS` mois, effacées avec leurs pièces ; jamais une demande en cours ni rattachée à un membre, un engin ou
  un paiement. **Durée à fixer par la FENAMO** : 12 mois est une simple proposition par défaut, à confirmer ou remplacer dans `.env` avant la mise en
  production. Chaque purge écrit une ligne de journal sans donnée personnelle (référence de suivi et état seulement).

## 2026-10-16 : cartes de membre imprimables (F-27), partie serveur

- **Service** `coptapp.services.cartes` : `preparer(user, identifiants)` renvoie les dicts de carte ; vue `cartes-apercu` (`GET /membres/cartes/apercu/?m=MBR…`).
  Droits : VN, PR (nomination active) et SU ; ni les droits hérités ni les autres rôles. Périmètre = `membres_du_perimetre`. 8 cartes au plus
  (400 au-delà), sans doublon (400), au moins une (400) ; identifiant inconnu, hors périmètre ou mal formé : 404 identique.
- **Conditions de délivrance** : aujourd'hui seul « membre actif » est appliqué (motif « Carte indisponible : membre non actif », case désactivée dans la
  liste, 400 dans l'aperçu). Les deux autres conditions de F-27 (art. 11) **s'ajouteront avec F-29** (identification de l'année valide) **et F-80/F-81**
  (cotisation payée) : leurs fonctions `condition_identification_valide` et `condition_cotisation_payee` existent déjà (elles ne refusent rien) ; il suffira
  d'écrire leur corps et de les déplacer de `CONDITIONS_A_VENIR` vers `CONDITIONS`. La date de validité de la carte reste `None` jusqu'à F-29/F-80.
- **Journal (décision de l'utilisateur)** : chaque aperçu généré écrit une ligne F-70, action `impression_cartes` (migration compte 0019, simple liste de
  choix) : auteur, nombre de cartes, identifiants MBR, aucune autre donnée personnelle. C'est la seule écriture d'un GET d'aperçu ; aucune donnée métier
  n'est modifiée.
- **QR** : `segno` (Python pur, BSD, ajouté à `requirements.txt`), adresse `SITE_PUBLIC_URL` (défaut `https://fenamordc.cd`) + `/v/<jeton_qr>/`, jamais la
  clé interne ni le MBR. Sans segno : `QrIndisponible`, réponse 503, aucune carte.
- **Logo de l'association** : servi par la vue privée contrôlée `fichier` (champ `logo`, périmètre vérifié, sans droit sur les pièces). Photo : vue existante.
- **Hors périmètre de cette passe** : numéro de gilet (F-27), PDF côté serveur, gabarits et CSS de l'aperçu (gabarit provisoire `coptapp/cartes/apercu.html`,
  à remplacer par frontend-htmx).

## 2026-10 : cartes et graphique

- **Carte (F-27)** : exactement **sept informations** demandées par le président (N°, Nom, Qualité, Fonction, Antenne, Asbl, Province), plus photo, logos et QR.
  Le dict de carte abandonne la validité et la devise (la devise du pied est fixe dans le gabarit) et la clé `asbl_nom` (jamais affichée).
- **« Asbl »** : libellé admis sur la carte seulement ; partout ailleurs, « association membre ». Valeur = sigle, ou nom abrégé à 22 caractères au plus
  (mot entier, « … ») s'il n'y a pas de sigle.
- **Qualité accordée au genre** : Conducteur / Conductrice, Propriétaire, Conducteur(trice) et propriétaire.
- **Verso** : logo FENAMO-RDC seul, centré, 36 mm. **Aperçu qui journalise** : chaque aperçu généré écrit une ligne F-70. Les refus (403, 400, 404)
  rendent la page d'erreur des cartes avec `private, no-store` et `noindex, nofollow`. **Sélection mémorisée** effacée après 30 minutes.
- **Graphique du circuit (F-53)** : courbes par étape, périodes 30 j / 90 j / 12 mois / tout, périmètre du tableau de bord. `HistoriqueEtatMembre`
  est **approximatif avant le déploiement** (migration 0071), exact ensuite ; un seul intervalle ouvert par membre (contrainte conditionnelle, migration
  0072) et écriture atomique avec l'état. **Jeu de démo étalé** dans le temps pour que les courbes soient lisibles.

## 2026-10-18 : compression sans perte des fichiers téléversés (instructions.md, F-22 et § 9.2)

**Exigence** : « tout fichier uploadé doit être compressé sans perdre la qualité (image, PDF et autres) ». Service unique
`coptapp.services.compression.compresser(octets, type_reel, usage)`, appelé par `traiter_image`, `convertir_webp` (site), les pièces
(`_traiter_fichiers`) et les documents publics. La validation (type réel, taille) précède toujours la compression.

**Priorité 1, fuite de données** : les pièces JPEG et PNG (fiche d'identité, pièces d'association, y compris celles envoyées par le site) étaient
stockées brutes avec leur EXIF et leurs coordonnées GPS. Toutes les métadonnées d'image sont désormais retirées, même sans gain de poids
(orientation appliquée avant). Quand les pixels n'ont pas à changer, le retrait se fait sans réencodage (segments JPEG, blocs PNG et RIFF supprimés).

**Décisions Q1 à Q7** (questions du plan de l'architecte ; Q2 à Q7 sont des décisions de l'utilisateur, Q1 confirmée le 2026-10-18)
- Q1, **original non conservé** après compression (aucune copie `.orig`) : **CONFIRMÉ par l'utilisateur le 2026-10-18 (« il ne faut pas occuper l'espace de stockage pour rien »).** Conséquences si c'est confirmé : une
  compression ou un retrait de métadonnées est irréversible ; la sauvegarde de `media/`, `media_prive/` et de la base est obligatoire avant la commande
  sur l'existant (`--sauvegarde-faite`) ; l'option `--sauvegarde` de la commande ajoute une copie datée de chaque fichier remplacé, dans
  `sauvegardes_compression/` (hors de `media/`), à supprimer à la main une fois le résultat vérifié. Si l'utilisateur veut conserver les originaux, il
  faut un champ ou un dossier d'originaux privés (migration) et une purge : à chiffrer avant.
- Q2, **PDF par `pypdf`** (décision de l'utilisateur ; Python pur, épinglé dans `requirements.txt`, import facultatif : absent, l'original est conservé et
  les métadonnées PDF ne sont PAS retirées, avec un avertissement du journal). Traitement dans un **sous-processus** (`coptapp/services/pdf_worker.py`),
  tué au bout de `COMPRESSION_PDF_DUREE_MAX_S` + `COMPRESSION_PDF_DEMARRAGE_S` : vrai délai maximal, sans dépendance nouvelle. Bornes : octets du
  fichier (`COMPRESSION_PDF_OCTETS_MAX`, 4 Mo), pages déclarées puis réelles (100), flux par page (50), taille décodée par flux (20 Mo) et au total (60 Mo).
  **Métadonnées** : `/Info` et XMP racine sont retirés dans TOUS les cas (gain < 5 %, trop de pages, délai dépassé, `COMPRESSION_ACTIVE` faux) ;
  un PDF trop lourd ou trop long est stocké nettoyé mais non compressé, puis compressé plus tard par la commande cron avec des bornes élargies.
  **Exceptions** : un PDF **signé** (`/Sig`, `/ByteRange`) ou **chiffré** n'est pas modifié (le modifier casserait la signature, ou est impossible) ; il garde
  donc ses métadonnées, le fait est journalisé (avertissement). **Limite connue** : les images INTERNES d'un PDF ne sont ni recompressées ni nettoyées
  (EXIF/GPS d'une photo incluse dans un PDF restent). Le contrôle `controler_pdf` s'applique au PDF produit.
- Q3, **JPEG** qualité 85 (décision de l'utilisateur), tables optimisées, progressif, sous-échantillonnage d'origine ; un JPEG de qualité estimée <= 85 (tables
  de quantification) sous le plafond n'est pas réencodé. **PNG** optimisé sans perte, palette seulement si <= 256 couleurs et identique au pixel près, jamais
  converti en JPEG ; plafond de pixels propre au PNG (12 Mpx, décodage en RGBA).
- Q4, **WebP** seulement pour les médias publics déjà concernés (galerie, vignettes d'articles, comité, partenaires) et seulement si plus léger (décision de
  l'utilisateur) ; photos privées et `mobapp` restent en JPEG ou PNG.
- Q5, **plafonds conservés** (décision de l'utilisateur) : 1200 px par défaut, 2000 scans (et pièces jointes images), 1920 fond du site, 800 comité, 1600 site ;
  jamais d'agrandissement ; `Image.MAX_IMAGE_PIXELS` aligné sur `PIXELS_MAX` (25 Mpx, 12 Mpx pour un PNG).
- Q6, **traitement synchrone borné** (décision de l'utilisateur ; images <= 25 Mpx, PDF selon les bornes de Q2), garde-fous : original gardé si le résultat est
  plus gros, si le gain est inférieur à 5 % ou si le résultat est invalide (image relue avec mêmes dimensions ; PDF même nombre de pages et `controler_pdf` OK).
  Exception : les métadonnées d'une image ou d'un PDF non protégé sont retirées dans tous les cas.
- Q7, **DOC, XLSX et ZIP restent refusés** (décision de l'utilisateur) ; l'APK et les types déjà compressés sont stockés tels quels.
- Journal `coptapp.compression` : type, usage, tailles, durée, décision ; jamais le nom d'origine ni un identifiant.
- Réglages : `COMPRESSION_ACTIVE`, `COMPRESSION_JPEG_QUALITE`, `COMPRESSION_GAIN_MIN_POURCENT`, `COMPRESSION_PDF_PAGES_MAX`, `COMPRESSION_PDF_DUREE_MAX_S` et les autres `COMPRESSION_PDF_*` (`.env.example`).
- **Fichiers existants** : commande `compresser_fichiers_existants` (simulation par défaut, `--appliquer --sauvegarde-faite`, `--sauvegarde`, `--limite`, `--modele`,
  `--champ`, rejouable, limitée à `MEDIA_ROOT` et `PRIVATE_MEDIA_ROOT`, droits du fichier remplacé alignés sur l'original). **Passage cron** : elle compresse aussi
  les PDF laissés « différés » au dépôt (trop lourds ou trop longs), avec des bornes élargies. Procédure : `docs/exploitation-pieces-privees-et-mobile.md` § 4.
- **Limite connue** : le profil de couleur ICC est retiré avec les autres métadonnées (couleurs légèrement différentes pour une photo en gamut étendu).

## 2026-10-18 : convertisseur Markdown du guide utilisateur (instructions.md l. 24, design § 8.10)

**Décision de l'utilisateur** : le guide (`docs/guide/`) est converti côté serveur par **markdown-it-py** avec `html=False` et **mdit-py-plugins**
(plugin `container` pour les blocs `:::`). Dépendances Python pures épinglées dans `requirements.txt` : `markdown-it-py==4.2.0`,
`mdit-py-plugins==0.6.1` et `mdurl==0.1.2` (dépendance de markdown-it-py). Import vérifié au démarrage par le contrôle `fenamo.E004`
(`compte/checks.py`, `manage.py check`) et par un test. **Aucun HTML brut du Markdown n'est rendu** (il est échappé) ; liens limités aux
ancres des sections visibles, images limitées à `img/*.webp` ; le HTML d'une section n'est marqué sûr qu'après la conversion.

**Règles posées pour le service `coptapp/services/guide.py`** (à relire)
- Rôle du guide = rôle de la nomination active, ou SU. Un **compte sans nomination** (droits hérités ou propre fiche) a le rôle vide : il reçoit
  seulement les sections `roles: tous` et aucun bloc `:::: pour X` (le rôle hérité n'est pas deviné). Pas de 403 : la page reste utile.
- Les blocs `:::: pour X` des autres rôles sont retirés du **texte avant la conversion** ; les sections non permises sont absentes.
- Cache : sources lues une fois, conversion mémorisée par rôle ; en DEBUG une modification d'un fichier du guide invalide le cache.
- Une source incorrecte (rôle, capture ou figure inconnus, légendes différentes des pastilles, titre `#`/`##`, bloc non fermé) lève `GuideErreur`.
- Page `/aide/guide/` (nom `guide-utilisateur`) : GET, connexion seule (tous les rôles, ED compris), `Cache-Control: private, max-age=60`.
- Réglages : `GUIDE_DIR` (textes) et `GUIDE_IMG_DIR` = `static/guide/img/` (captures). Une entrée `STATICFILES_DIRS` préfixée a été abandonnée : sous
  **Windows**, `runserver` ne la sert pas (préfixe comparé avec `os.sep`). Les images sont physiquement dans `static/`, chemin public inchangé.


## 2026-11-29 : identifiant de membre par coordination (F-20)

**Décision de l'utilisateur** : l'identifiant de membre devient `<code officiel de la coordination, annexe C>/<7 chiffres>` (`KN-E/0000123`),
avec un compteur par coordination ; il remplace `MBR` + 7 chiffres, est attribué une fois pour toutes et ne change pas quand le membre change
de coordination. Tous les membres existants le reçoivent ; l'ancien `MBR` reste enregistré et accepté (recherche, vérification publique,
connexion mobile). Détail de la reprise et des contrôles : `docs/reprise-identifiants-membres.md`.

**Choix retenus**
- Membre sans coordination codifiée : pas d'identifiant à la création, attribué dès le rattachement à une coordination codifiée ou par la
  commande `attribuer_identifiants_membres` (à relancer après chaque codification) ; sa carte est refusée (« identifiant non attribué »).
- Le code d'une coordination est figé dès qu'un engin ou un identifiant de membre a été émis avec ce code.
- **L'identifiant mobile `idf` d'une inscription reste `MBR` + clé primaire, volontairement** : l'application mobile déjà distribuée
  l'attend. La connexion mobile accepte `idf` OU le nouvel identifiant (saisie tolérante) ; le membre inscrit reçoit en plus son
  identifiant F-20. Cette entrée remplace toute référence à une « décision Q5 » dans les tests (Q5 de ce fichier traite des images).
- Limitation des essais de connexion mobile : une clé unique (forme normalisée de l'identifiant), donc `KN-E/123`, `kn-e/0000123` et
  `KN-E / 123` se cumulent ; un identifiant inconnu est limité exactement comme un identifiant connu.

## 2026-11-30 : pré-enregistrement des demandeurs de carte (F-17, F-17b, F-20b à F-20e ; S-14 à S-16)

Les cahiers des charges portent les fonctions ; ce paragraphe consigne les décisions de l'utilisateur et les réponses retenues sur recommandation de l'architecte.

### Décisions de l'utilisateur

1. **Entité distincte** : `Preinscription` n'est **pas** un `Membre`. Aucun identifiant F-20 consommé, aucun effet sur les effectifs, les statistiques (F-53),
   `mobapp` ni le circuit du § 4.4. Le membre n'est créé (état « saisi », `origine = preinscription_site`) qu'à la confirmation au bureau (F-20d).
2. **Pièces facultatives** (photo, pièce d'identité) : compressées **dans le navigateur** avant l'envoi (environ 300 Ko), relayées **en mémoire** par le site
   (aucun fichier temporaire, comme S-13), puis contrôlées par l'application (plafond de 2 Mo, type réel, retrait EXIF et GPS, recompression comme F-22)
   et rangées en stockage **privé** (`PRIVATE_MEDIA_ROOT/preinscription/`), jamais sous `/media/`. Elles sont effacées avec la demande.
3. **Impression en HTML** : aucun PDF produit par le serveur. Deux documents imprimables : le récapitulatif (convocation) et le formulaire vierge.
4. **Rendez-vous** donnés au dépôt, **dès J+1**, un jour sans créneau horaire, **par ordre d'arrivée**, avec débordement sur le jour ouvrable suivant.
   Horizon de 60 jours plein : refus « complet, choisissez une autre antenne » (pas de liste d'attente).
5. **Report fait au bureau** : il ne compte **pas** dans les 2 reports que le demandeur peut demander lui-même.
6. **Libellés** : « Sexe » (et non « genre ») dans les formulaires ; rubrique « Carte de membre » dans les pages du site.
7. **Doublon jugé sur l'identité seulement** (empreinte nom + date de naissance + téléphone) : une identité déjà présente dans un pré-enregistrement actif est
   refusée (409) ; un doublon avec un membre existant est accepté sans le révéler et signalé à l'agent ; un même téléphone peut servir à plusieurs personnes.
8. **QR de la convocation** : le code de suivi est placé dans le **fragment** de l'adresse (`#`), qui n'est jamais envoyé au serveur ni écrit dans ses journaux.
9. **Plafond de dépôts par antenne et par jour** (au-delà : refus « complet »), en plus du plafond global par heure et des limites par adresse IP.
   **Valeur à fixer par la FENAMO** ; au moment de cette entrée, aucun réglage `.env` dédié n'existe encore (à ajouter par `backend-django`).
10. **Accès de l'AT aux pièces** : l'agent de terrain voit les pièces (photo, pièce d'identité) des demandes de **son antenne** entière, pas seulement les siennes.

### Réponses par défaut retenues (recommandations de l'architecte)

- Capacité par jour réglée par le VA (et au-dessus), l'AT en lecture ; jours fériés nationaux gérés par VN, PR, SU ; samedi fermé par défaut, dimanche toujours fermé.
- Absence : jusqu'à **2 reports** demandés par le demandeur, sinon expiration **30 jours** après l'absence ; le demandeur peut annuler.
- Code de suivi `PRE-XXXXX-XXXXX` (10 caractères sans 0, O, 1, I), jamais un compteur ; suivi toujours avec le téléphone, réponse 404 identique ;
  limites de 10 essais par heure et par couple (code, téléphone) et de 30 échecs par heure et par code.
- Captcha obligatoire, 3 dépôts par jour et par adresse IP, un pré-enregistrement actif par identité, plafond global horaire, champ piège et horodatage.
- Pas de SMS ; e-mail seulement s'il est fourni ; une notification de synthèse par jour et par antenne ; le visiteur (VI) ne voit que des agrégats.
- Confirment : AT et VA de l'antenne (et au-dessus dans leur périmètre). Âge minimum 18 ans. Heure de **Kinshasa** pour tous les calculs de date.
- **Conservation (purge RGPD)** : 90 jours après la clôture (absent, annulé, expiré), 30 jours après la création de la fiche membre (confirmé) ;
  réglages `PREINSCRIPTION_CONSERVATION_CLOTURE_JOURS` et `PREINSCRIPTION_CONSERVATION_CONFIRMEE_JOURS`.

### À valider par la FENAMO avant la mise en production

- **Durées de conservation 90 / 30 jours** : simples propositions, à confirmer ou remplacer dans `.env`.
- **Jours fériés nationaux préchargés** (migration 0078, puis 0079 : 9 fériés annuels sans date de fin) : fêtes légales à date fixe seulement (dont le 30 juin, le 1er janvier et le 25 décembre) ;
  le 6 avril et le 2 août ne sont pas des jours fériés en RDC et ne sont pas préchargés ;
  les jours variables et les jours décrétés (deuil national…) s'ajoutent à la main (VN, PR, SU), et les rendez-vous de ce jour sont alors décalés.
- Valeur du **plafond par antenne et par jour** (décision 9) et du **plafond global** (`PREINSCRIPTION_DEPOTS_PAR_HEURE`, 120 par défaut).
- Liste des **pièces à apporter** au bureau (figée dans le code ; sa modification demande un changement de code).
- Ordre de déploiement : la reprise des identifiants (migrations 0073 à 0076, `docs/reprise-identifiants-membres.md`) précède le lot des pré-enregistrements (0077 et 0078).

## Décisions du 2026-12-02

- **Jours fériés annuels (F-17b)** : un jour férié l'est chaque année ; case « Chaque année » cochée par défaut (champ `annuel`) ; `JourFerme.annuel`, la date est l'année de départ ; une année peut être levée seule (`ExceptionFerie`, sans supprimer le férié) ; les 9 dates préchargées (0078) deviennent annuelles sans limite (migration 0079, réversible jusqu'en 2032). Doublon ponctuel/annuel refusé, 29 février annuel refusé, férié annuel un dimanche accepté. Retirer un annuel le retire pour toutes les années.
- **Carte de membre (F-27)** : 9 cartes par planche A4 portrait (grille 3 × 3 pleine, plus de 9e case vide) ; mode répété : 9 exemplaires.
- **Code de suivi du pré-enregistrement (F-20b)** : nouveau format `^[A-Z][0-9]{6}$` (ex. `K482915`), lettre = première lettre du code officiel de la coordination de l'antenne (`X` à défaut), 6 chiffres tirés avec `secrets.randbelow(10**6)`, jamais un compteur ; tirage sous le verrou de l'antenne, unicité vérifiée (20 tirages), contrainte unique en filet. Anciens `PRE-XXXXX-XXXXX` toujours acceptés ; `normaliser_code` tolère casse, espaces et tirets. Le code n'a que ~20 bits : plafond d'**échecs par téléphone** (10 par heure, 30 par jour, suivi, annulation et report confondus, 429 `Retry-After`), réglable en `.env`. Compromis connu : un tiers qui connaît un numéro peut le bloquer en multipliant les échecs ; le demandeur peut se présenter au bureau avec son code.
- **Lettre d'information, collecte seulement (F-69, S-17)** : `virtrine.AbonneNewsletter` (e-mail unique en minuscules, langue, source, consentement daté et versionné, jeton `token_urlsafe(32)`, aucune IP). Réponse d'inscription identique pour nouveau, déjà inscrit et réactivé (pas d'énumération d'e-mails) ; 3 essais par heure et par e-mail ; désinscription par jeton dans le corps, idempotente, même réponse pour jeton valide, inconnu ou déjà utilisé. Écran SU, ED et PR ; export CSV des seuls actifs en POST, journalisé sans donnée personnelle ; lien de désinscription = `SITE_PUBLIC_URL` + `NEWSLETTER_CHEMIN_DESINSCRIPTION` + `<jeton>/` (page du site à confirmer par un bouton, pour qu'un antivirus de messagerie ne désinscrive personne). La désinscription est aussi refusée en 403 `inactif` en mode exemple (mêmes contrôles que le contact) : à rouvrir si la FENAMO veut qu'un désabonnement reste possible site « données réelles » éteint. À valider par la FENAMO : texte et version du consentement (`CONSENTEMENT_VERSION`), conservation des désinscrits.

- **Carte de membre : mise en page (F-27, 2026-12-02)** : 9 cartes par page A4 (grille 3 × 3 pleine ; mode répété : 9 exemplaires). Verso : logo FENAMO en filigrane (balise `<img>`, opacité 0,12), sigle « FENAMO RDC » **sans tiret** (voulu par le président, y compris au recto sous le logo), dénomination complète en petits caractères, devise. Recto : nom en MAJUSCULES sur une seule ligne (taille adaptée), photo **carrée** de même côté que le QR (22 mm) et alignée en haut avec lui, numéro de carte réduit (8 pt). Case « Imprimer aussi le verso » cochée par défaut.
- **Site : bandeau « Service ralenti » supprimé (S-12, 2026-12-02)** : les visiteurs ne voient plus de message de mode dégradé ; seul « Plateforme momentanément fermée » (F-07) reste ; les formulaires et la vérification gardent « momentanément indisponible ».
- **Carte de membre : nom en majuscules (F-27, 2026-12-02)** : le nom affiché au recto est passé en majuscules par le gabarit (`|upper`, accents conservés : « Élie » devient « ÉLIE »). La donnée enregistrée ne change pas.

- **Audit de sécurité du pré-enregistrement (2026-12-02)** : le plafond d'échecs se compte par couple (téléphone, visiteur) et non plus par téléphone seul, pour qu'un tiers ne verrouille pas un demandeur depuis une autre adresse. Le site envoie l'en-tête `X-Visiteur` (HMAC salé du préfixe IP /24 IPv4 ou /64 IPv6, 32 caractères hexadécimaux ; absent ou invalide = `inconnu`). Filet : 100 échecs par jour et par téléphone, tous visiteurs confondus (`PREINSCRIPTION_ECHECS_TELEPHONE_PAR_JOUR_GLOBAL`). Message 429 : « Trop d'essais : réessayez plus tard ou présentez-vous au bureau de l'antenne. » Les empreintes des compteurs (`api/services/depots.py`) sont désormais des HMAC salés par `SECRET_KEY`. Les compteurs restent **approximatifs** : en hébergement mutualisé, le cache `limites` est en base et les incrémentations ne sont pas strictement atomiques entre processus. Année de levée d'un férié annuel bornée à l'année courante -1 à +10 ; téléphone : chiffres ASCII seulement.

- **Carte de membre : nom long (F-27, T-01, 2026-12-02)** : le nom reste sur UNE ligne de 9 pt jusqu'à 6 pt (plancher relevé de 5,5 à 6 pt, lisible à l'impression). Largeur utile du nom ≈ 38 mm, ~0,68 em par majuscule grasse : à 6 pt, 26 caractères au plus tiennent. Au-delà (`carte.nom|length > 26`), le gabarit pose `carte-imp-nom--long` : deux lignes à 6 pt, sans coupe ni ellipse (jamais de troncature silencieuse). Sans JavaScript.
- **Anciens codes PRE-… (F-20b, T-03)** : les anciens codes `PRE-XXXXX-XXXXX` coexistent volontairement avec les nouveaux (`K482915`), par rétrocompatibilité ; ils ne sont pas convertis.
- **Ordre de passage et capacité (F-20c, T-05)** : l'ordre d'un rendez-vous est `max(ordre du jour) + 1` en comptant TOUS les états (annulé, absent, expiré compris : contrainte d'unicité antenne, jour, ordre), alors que la capacité du jour ne compte que les états occupants (programmée, confirmée). Un « ordre 4 » pour une antenne de capacité 3 est donc normal si un rendez-vous du jour a été annulé ou est passé absent : il n'y a jamais plus de 3 personnes actives. Ce n'est pas un bug ; l'ordre est un numéro d'arrivée, pas un rang de présence.
- **Aperçu des cartes : titres d'erreur (F-27, T-06)** : « Cartes introuvables » pour le 404 seulement ; « Impression impossible » pour le 400 (plafond de 9, sélection vide, mode répété avec plusieurs membres, membre non actif).

- **Carte de membre : signature, spécimen, repères (F-27, 2026-12-07)** : (1) bloc « Président National » en bas du recto (signature 22 × 7,5 mm au-dessus d'un fin trait, libellé 6 pt gris) ; l'image `static/img/signature-president.png` (réglage `CARTE_SIGNATURE_PRESIDENT`, PNG/WebP transparent, voir `static/img/LISEZ-MOI-signature.md`) est une balise `<img>` (`object-fit: contain`, `mix-blend-mode: multiply`) ; son existence est décidée par `services/cartes.url_signature()` (finders statiques, cache 60 s), jamais dans le gabarit ; sans fichier, trait et libellé seuls. Pour tenir 7,5 mm de plus sur 85,6 mm : logo 10 à 8,5 mm, photo et QR carrés 22 à 21 mm (0,57 mm par module), dénomination 7 à 6,5 pt (2 lignes), interlignes des infos resserrés ; reste 0,9 mm avec un nom sur deux lignes, zone de sécurité de 2,5 mm intacte. (2) Marque « SPÉCIMEN » (diagonale, rouge translucide à contour plein, `aria-hidden`) au recto et au verso, sans signature, tant que `request.get_host()` (sans port) est localhost, 127.0.0.1, ::1, `*.localhost` ou `*.test` ; `X-Forwarded-Host` jamais lu ; réglage `CARTE_SPECIMEN` : `auto` (défaut), `oui`, `non`. Calculé dans `services/cartes.marquer()`, posé sur chaque carte (`specimen`, `signature`). (3) Repères de coupe : 0,6 mm (jeton `--carte-repere-epaisseur`, sans unité car le SVG est en mm), encre sombre, 4 mm de long, à 2 mm du bord ; contour d'écran de la carte passé à 2 px (`--carte-contour`), absent à l'impression : les repères le remplacent (le contour imprimé tomberait sur le trait de coupe).
- **Signature du président déposée par le président (F-27, 2026-12-11)** : le président (rôle PR seulement : ni SU, ni VN) dépose lui-même l'image de sa signature depuis « Signature sur les cartes » (menu « Président », page `/membres/cartes/signature/`, modale de dépôt, POST multipart + CSRF). Modèle `SignaturePresident` (migration 0080) : une seule ligne `active` (contrainte), les anciennes sont conservées ; fichier en **stockage privé** (`PRIVATE_MEDIA_ROOT/signature/`), jamais sous `/media/`, servi par `cartes-signature` (connexion + VN, PR ou SU, `nosniff`, type lu dans le contenu). L'image est vérifiée (PNG ou WebP réels, 2 Mo, 60 à 4000 px), le fond blanc plein est rendu transparent, les marges rognées, réduite à 1200 px et réécrite en PNG neuf (aucune métadonnée conservée). Le **nom** imprimé sous la signature (au-dessus de « Président National ») est celui saisi au dépôt, sinon celui du compte porteur de la nomination PR (nom du membre ou nom complet, jamais l'identifiant de connexion). Sans dépôt : signature par défaut `static/img/signature-president.png` (tirée de `media/signature/signature-1.PNG`, fond rendu transparent). Le mode « SPÉCIMEN » (hôte local) cache toujours l'image, pas le nom. Dépôt journalisé (F-70, sans l'image).
- **Carte : signature sur le spécimen et mise en page (F-27, 2026-12-14)** : remplace « sans signature » du 2026-12-07. La signature (déposée par le président, sinon par défaut) figure aussi sur les cartes « SPÉCIMEN » ; la marque diagonale reste. « Président National » passe en 7,5 pt gras à l'encre. Pour tenir nom et libellé dans la carte : logo 7,5 mm, photo et QR 20 mm (0,54 mm par module), signature 6,5 mm de haut, marge haute réduite ; le libellé est à 2,5 mm du bord, nom sur deux lignes compris (mesuré dans Chrome).
- **Carte : bordure de 1 px, bloc signature remonté, feuilles de style versionnées (F-27, 2026-12-14)** : cadre imprimé 0,265 mm et contour d'écran 1 px (remplacent 0,35 mm et 2 px ; les repères de coupe restent à 0,6 mm) ; bloc signature remonté de 1 mm (libellé à 3,5 mm du bord ; logo 7 mm, signature 6 mm) ; `base.html` charge `tokens.css` et `app.css` avec `?v=<date du fichier>` (balise `statique_v`) : sans cela le navigateur gardait l'ancienne feuille et imprimait l'ancienne carte.
