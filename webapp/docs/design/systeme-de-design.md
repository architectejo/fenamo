# Système de design FENAMO-RDC — application web

Ce document est la référence de `frontend-htmx` : il applique ce qui est écrit ici, sans réinventer. Les deux projets (application web, puis site public) partagent les mêmes jetons. Cette phase couvre l'application web.

| Élément | Emplacement |
| --- | --- |
| Jetons (couleurs, typo, espacements, rayons, ombres, durées) | `static/css/tokens.css` |
| Feuille unique de l'application (base, coque, composants, mouvement) | `static/css/app.css` |
| Micro-interactions (bulles, modale, tiroir, compteurs, retrait de dossier) | `static/js/design.js` |
| Thème avant affichage (évite l'éclair blanc) | `static/js/theme.js` (repris du brouillon) |
| Polices `woff2` + licences OFL | `static/fonts/` |
| Icônes (sprite) + licence ISC | `static/img/icons.svg`, `static/img/LICENCE-ICONES.txt` |
| Gabarits de composants documentés | `templates/components/` |
| Maquettes statiques (utilisent les vrais fichiers ci-dessus) | `docs/design/maquettes/` (ouvrir `index.html`) |
| Captures des maquettes, 360 px et 1280 px, clair et sombre | `docs/design/captures/` |
| Captures des écrans intégrés (application réelle), 360 px et 1280 px | `docs/design/captures-integration/` |

Pour ouvrir les maquettes avec les polices : depuis `webapp/`, `python -m http.server 8078`, puis `http://localhost:8078/docs/design/maquettes/`. Paramètres utiles : `?theme=sombre`, `?modale=modale-renvoi`, `?menu=ouvert`, `?bulle=1`, `?etat=invalide` (vérification) ; écran Utilisateurs : `?onglet=mandats`, `?filtres=ouverts`, `?modale=modale-nommer&etape=2` ; verrouillage : `?etat=verrouillee`, `?modale=modale-verrouiller&remplir=1`, `&erreur=1` (message manquant) ; connexion : `?verrou=1` ; lot 3 (demandes d'adhésion, tarifs, paiement en ligne) : § 8.7 ; cartes de membre et sélection commune : `?choix=0..12`, `&deplacer=1`, `?cas=3|sans-photo|repete`, `&verso=1` (§ 8.8) ; graphique du circuit : `?modale=modale-graphique`, `&periode=30j|90j|12m|tout`, `&etat=vide`, `&basculer=actif`, `&tableau=ouvert` (§ 8.9) ; guide utilisateur : `?role=AT|VA|…`, `?q=carte`, `?sommaire=ouvert` (§ 8.10).

---

## 1. Plan

### 1.1 Palette : six couleurs nommées

| Nom | Hex (clair) | Hex (sombre) | Usage |
| --- | --- | --- | --- |
| Encre | `#121a26` | `#eceff3` (texte) | Texte, bouton principal, icônes, chiffres. Le bouton principal est **encre**, pas bleu. |
| Papier | `#f4f2ed` | `#0e141d` (fond) | Fond de l'application. Blanc cassé chaud, celui du carton d'une carte de membre. Les panneaux sont blancs (`#ffffff`). |
| Ciel | `#0a62b0` | `#7cbcf5` | Liens, information, état « validé antenne / province ». Dérivé du bleu ciel du drapeau, assombri pour 6,2:1 sur blanc. |
| Jaune | `#f2c200` | idem | Le repère « gilet » : élément actif du menu, halo de focus, étape en cours, bouton du bloc « À traiter ». **Jamais du texte sur fond clair** (variante texte : `#6b4f00`). |
| Rouge | `#bf1230` | `#ff8f9e` | Renvoi, suppression, erreur, pastille de compteur. |
| Vert | `#0f6e3d` | `#74d6a0` | Actif, succès, bouton « Valider ». |

Les trois couleurs exactes du drapeau (`--drapeau-ciel`, `--drapeau-jaune`, `--drapeau-rouge`) sont **réservées aux objets officiels** : carte de membre et plaque d'engin. Nulle part ailleurs (pas de bandeau, pas de liseré décoratif).

La **bande réfléchissante du gilet** (jaune, argent `--gilet-reflet`, jaune) est réservée aux pages hors coque : connexion (`.porte-gilet`, panneau de gauche sur ordinateur), « Application suspendue » et espace mobile suspendu (`.bande-gilet`, pleine largeur sous l'en-tête sur téléphone). Jamais dans la coque.

### 1.2 Couleurs d'état du circuit

| État | Texte / fond (clair) | Marque non colorée |
| --- | --- | --- |
| Saisi | `#3e4756` / `#e9e6df` | 3 pastilles vides |
| Validé antenne | `#0a4f8f` / `#e3eef8` | 1 pastille pleine sur 3 |
| Validé province | `#0a4f8f` / `#cfe2f5` | 2 pastilles pleines sur 3 |
| Actif | `#0b5e33` / `#ddf2e5` | 3 pastilles pleines |
| Renvoyé | `#a3102a` / `#fbe3e6` | icône retour |
| À renouveler | `#6b4f00` / `#ffedb0` | icône horloge |
| Supprimé | `#4f5868` / transparent, bordure tiretée | icône corbeille |

L'état se lit sans la couleur : libellé + pastilles (qui comptent les validations obtenues) ou icône. Contrastes du texte de badge : 6,3:1 à 7,5:1 (clair), 6,6:1 à 9,3:1 (sombre).

**Séries des courbes** (modale « Graphique » du tableau de bord, § 8.9). Mêmes couleurs que les barres `.barres .barre--*`, donc aucune nouvelle couleur ; le second signe est le trait et le marqueur, repris à l'identique dans la légende, l'infobulle et l'échantillon SVG.

| Étape | Jeton (clair / sombre) | Trait | Marqueur Chart.js |
| --- | --- | --- | --- |
| Saisi | `--etat-saisi-fg` (`#3e4756` / `#c9d0da`) | pointillé `[2, 4]` | rond `circle` |
| Validé antenne | `--ciel` (`#0a62b0` / `#7cbcf5`) | tirets `[9, 5]` | triangle `triangle` |
| Validé province | `--ciel` | plein | carré `rect` |
| Actif | `--vert` (`#0f6e3d` / `#74d6a0`) | plein, 3 px | losange `rectRot` |
| Renvoyé | `--rouge` (`#bf1230` / `#ff8f9e`) | tiret-point `[12, 4, 2, 4]` | croix `crossRot` |

Les deux bleus sont voulus (les barres et les badges confondent déjà les deux validations par la couleur et les distinguent par les pastilles) : ici, tirets et triangle contre trait plein et carré. Contraste des traits sur la surface : 4,9:1 au moins (exigé : 3:1).

### 1.3 Typographie : deux familles, trois fichiers (47 Ko)

| Famille | Fichiers | Rôle |
| --- | --- | --- |
| **Atkinson Hyperlegible Next** (OFL) | 400 et 700, sous-ensemble latin (12 + 13 Ko) | Tout le texte. Dessinée pour la lisibilité (I/l/1 et 0/O distincts) : agent en plein soleil, policier qui lit une carte. Le zéro barré est voulu. |
| **Barlow Condensed** (OFL) | 600 (22 Ko) | Chiffres clés, identifiants (`MBR0004127`), numéros d'engin et de gilet, titres de page. Esprit des numéros de gilet et des autocollants ; condensée, elle loge les mots longs du français. |

Échelle (`--t-1` à `--t-7`) : 13, 14, **16** (texte et champs, jamais moins sur mobile), 18, 22, 28→36 (titre de page, fluide), 38→52 (chiffre clé, fluide). Interlignage 1,5 ; 1,15 pour les titres.

### 1.4 Espacements, rayons, ombres

- Espacements (base 4 px) : `--e-1` 4 · `--e-2` 8 · `--e-3` 12 · `--e-4` 16 · `--e-5` 20 · `--e-6` 24 · `--e-7` 32 · `--e-8` 48 · `--e-9` 64.
- Rayons, du plus officiel au plus doux : `--r-plaque` 4 px (badges, plaques, identifiants), `--r-champ` 8 px (champs, boutons), `--r-panneau` 12 px, `--r-feuille` 20 px (réservé), `--r-rond` (avatars, puces).
- Ombres, **seulement pour ce qui flotte** : `--o-0` aucune (les panneaux ont une bordure, pas d'ombre) ; `--o-1` survol d'un bouton ; `--o-2` menus, bulles, carte de membre ; `--o-3` modale et tiroir.
- Cibles tactiles : `--cible` 44 px minimum ; `--cible-confort` 48 px pour les champs et les boutons principaux sur téléphone.

### 1.5 Mise en page

Téléphone (360 px) d'abord : une colonne, l'action principale pleine largeur sous le titre, navigation au pouce en bas.

```
┌──────────────────────────────┐
│ (logo) [ Rechercher     ] 🔔 GT│ barre haute 56 px, sur papier
├──────────────────────────────┤
│ Titre de page (Barlow)       │
│ ⌖ Antenne de Lemba · parking │ périmètre de l'utilisateur
│ [ Action principale        ] │ pleine largeur, 48-64 px
│ ...une colonne...            │
├──────────────────────────────┤
│ Accueil  Membres  À valider³  Menu │ barre basse 64 px
└──────────────────────────────┘
```

Ordinateur (dès 992 px) : menu latéral clair fixe de 264 px, contenu limité à 1 120 px, colonne de contexte à droite sur les fiches.

```
┌──────────┬───────────────────────────────────────────┐
│ logo     │ [ Rechercher            ]      🔔  CM ▾    │
│ FENAMO   ├───────────────────────────────────────────┤
│▌Tableau  │ Titre (Barlow)           [Exporter][Action]│
│ File  24 │ ┌──────────────────────────┐ ┌───────────┐ │
│ Membres  │ │ contenu principal (2/3)  │ │ contexte  │ │
│ Engins   │ │                          │ │ (1/3)     │ │
│ ...      │ └──────────────────────────┘ └───────────┘ │
│┄périmètre┄│                                           │
└──────────┴───────────────────────────────────────────┘
```

Le bas du menu rappelle toujours **le rôle et le périmètre** (« Validateur provincial · Coordination Kinshasa-Est ») : chaque droit s'exerce dans un périmètre, l'utilisateur doit le voir.

---

## 2. Contre-relecture : ce qui faisait « modèle » et ce qui a changé

Comparaison du premier jet (et du brouillon trouvé dans le dépôt) avec ce qu'on produirait pour n'importe quel tableau de bord :

| Réflexe générique | Remplacé par | Pourquoi |
| --- | --- | --- |
| Menu latéral bleu nuit en dégradé | Menu clair, repère jaune de 4 px sur l'élément actif | Le menu sombre est la signature des gabarits d'administration ; un fond clair se lit mieux en plein soleil. Le jaune vient du gilet. |
| Bouton principal bleu | Bouton principal **encre** ; vert réservé à « Valider », rouge à « Renvoyer / Supprimer » | Le bleu primaire est celui de Bootstrap ; ici la couleur porte un sens métier. |
| Bandeau « Bienvenue » en dégradé avec rayures tricolores | Bloc **« À traiter »** : le nombre de dossiers en attente à mon niveau + un bouton | Un tableau de bord sert à agir. Le seul bloc sombre de l'écran est celui de l'action. |
| Quatre cartes de chiffres avec icône dans un carré coloré et cercle décoratif | **Tableau d'affichage** : chiffres en Barlow, séparés par des filets, sous un trait d'encre | Le chiffre est l'image. Pas d'icône, pas de cadre. |
| Grille de « raccourcis » (cartes identiques) | Supprimée | Elle doublait le menu. |
| Toutes les cartes avec la même ombre grise | Bordures fines ; ombre seulement pour ce qui flotte | Hiérarchie lisible : ce qui a une ombre est au-dessus. |
| Plus Jakarta Sans (police « SaaS » à la mode) | Atkinson Hyperlegible Next + Barlow Condensed | Choix fonctionnels : lisibilité des identifiants, place pour le français. |
| Étiquettes de groupe en MAJUSCULES espacées dans le menu | Petits titres en casse normale | Tic d'interface générée. |
| Badges d'état « pilule colorée » | Badge rectangulaire (rayon 4 px) + pastilles de progression | Lisible sans la couleur ; montre où en est le circuit. |
| Avatars d'initiales multicolores | Avatars neutres | La couleur est réservée aux états. |
| Liseré tricolore en bas de la page de connexion | **Retiré** à la vérification visuelle | Ornement : le drapeau reste sur les objets officiels. |

**L'élément audacieux, un seul** : la typographie des numéros. Chiffres clés, identifiants, numéros d'engin et de gilet en Barlow Condensed, et la **plaque d'engin** qui reprend l'autocollant vinyle (cadre encre, code de coordination en négatif, liseré du drapeau). Tout le reste est sobre.

---

## 3. Jetons (`static/css/tokens.css`)

- **Fichier partagé avec le site public** : `website/static/css/tokens.css` en est une copie octet pour octet (polices aussi). Modifier ici, puis copier ; `website/tests/test_design_jetons.py` échoue tant que les copies diffèrent. Les jetons propres au site (section « Site public » : `--t-8`, `--mesure`, `--sur-encre-*`, `--bande-gilet`, `--gilet-*`, `--echelle-*`) n'ont pas d'effet sur l'application. Guide du site : `website/docs/design/systeme-de-design.md`.
- Toute couleur, taille, durée, ombre, rayon ou plan (`z-index`) vient d'une variable. Aucune valeur en dur dans les gabarits ni dans une autre feuille.
- Thème sombre : attribut `data-theme="sombre"` sur `<html>`, posé par `theme.js` (choix enregistré dans `localStorage` sous la clé `fn-theme`, sinon préférence du système). Bascule : tout élément portant `data-theme-basculer` (géré par `design.js`, qui émet l'événement `themechange` pour Chart.js).
- `prefers-reduced-motion: reduce` met toutes les durées à 0 (jetons `--d-*`) et `app.css` neutralise les animations restantes.
- **Jetons d'impression** (section « Impression » de `tokens.css`, ajoutée pour F-27) : géométrie de la carte ID-1 et de la planche A4 en millimètres (`--a4-largeur`, `--a4-hauteur`, carte **portrait** depuis le 2026-11-29 : `--carte-largeur` 53,98 mm, `--carte-hauteur` 85,6 mm, `--carte-marge` 2,5 mm, `--carte-fond-perdu` 1 mm, `--carte-photo` = `--carte-qr` 21 mm, `--carte-logo` 8,5 mm, `--carte-signature-hauteur` 7,5 mm et `--carte-signature-largeur` 22 mm (signature du président), `--carte-repere-epaisseur` 0,6 (sans unité : repères de coupe de 0,6 mm, au moins 2 px, encre sombre), `--carte-contour` 2 px (contour d'écran seulement), `--carte-specimen-taille` 10 mm, `--planche-colonnes` et `--planche-rangees` 3, `--planche-gouttiere` 8 mm), typographie en points (`--ti-1` 6 pt à `--ti-4` 13 pt, `--ti-denomination` 6,5 pt ; tableau au § 8.8) et cinq couleurs **fixes** (`--imp-papier`, `--imp-encre`, `--imp-doux` 7,2:1, `--imp-trait`, `--imp-specimen` rouge du filigrane) que le thème sombre ne touche pas : un objet imprimé ne s'assombrit pas. Nécessaires parce qu'une carte se mesure en millimètres, pas en `rem`.
- Le pont temporaire `--fn-*` du brouillon est supprimé : `base.html` charge `tokens.css` puis `app.css`, aucune variable `--fn-*` ne subsiste.

Variables les plus utilisées :

| Rôle | Variable |
| --- | --- |
| Fond, panneau, panneau calme, creux | `--fond`, `--surface`, `--surface-2`, `--surface-creuse` |
| Séparateur, bordure de champ (3,4:1) | `--trait`, `--trait-fort` |
| Texte, texte secondaire (6,4:1), lien | `--texte`, `--texte-doux`, `--lien` |
| Bouton principal | `--action`, `--action-survol`, `--action-texte` |
| Retours | `--succes-fg/bg`, `--danger-fg/bg`, `--alerte-fg/bg`, `--info-fg/bg` |
| États | `--etat-<code>-fg`, `--etat-<code>-bg` (codes du § 1.2) |

---

## 4. Composants

Chaque gabarit de `templates/components/` documente ses paramètres en tête de fichier. Les classes CSS correspondantes sont dans `app.css` ; la page `maquettes/composants.html` les montre toutes.

| Gabarit | Classes | Variantes / notes |
| --- | --- | --- |
| `_icone.html` | `.ic`, `.ic--petite`, `.ic--grande` | Sprite Lucide (`i-<nom>`). Équivaut à `{% icone %}` de `fenamo/balises.py`. |
| `_bouton.html` | `.bouton` | `--principal` (encre, une fois par zone), `--valider` (vert, circuit uniquement), `--danger` (contour rouge), `--danger-plein` (confirmation de suppression), `--discret`, `--petit`, `--bloc`. Roue de chargement intégrée (`.roue`, visible avec `.htmx-request` ou `aria-busy="true"`). `.bouton-icone` pour les boutons sans texte (avec `aria-label`). |
| `_champ.html` | `.champ`, `.champ-libelle`, `.champ-aide`, `.champ-erreur`, `.champ-prefixe` | Rend `{{ champ }}` tel quel ; `app.css` style les widgets Django dans `.champ`. « (facultatif) » plutôt que des astérisques. Tuiles de choix : `.choix` (radio ou case, 56 px). Dépôt de photo avec aperçu : `.depot`. Cases : `.case`. |
| `modale_base.html` | `.feuille`, `.feuille-tete`, `.feuille-corps`, `.feuille-pied`, `.etapes` | Gabarit à étendre pour chaque formulaire. `large=True` : 840 px. Pied : Annuler puis l'action. Formulaire long : `.etapes` (3 barres) et un bloc par étape. |
| `_modale_conteneur.html` | `.modale`, `.modale-voile`, `.modale-contenu` | Inclus une fois dans `base.html`. |
| `_bulles.html` | `.bulles`, `.bulle--succes/danger/alerte/info` | Zone des toasts + conversion des messages Django. |
| `_badge_etat.html` | `.etat`, `.etat--<code>` | 7 états ; `change=True` : animation « tampon » après une validation. |
| `_circuit.html` | `.circuit` | 4 étapes : `fait`, `courant`, `renvoi`, à venir. |
| `_plaque.html` | `.plaque`, `.plaque--grande` | Numéro + code de coordination (format fixé par F-31). |
| `_carte_membre.html` | `.carte-membre` | Aperçu écran sur la fiche. Seulement si la carte est délivrable ; sinon alerte info qui dit ce qui manque. `qr_svg` marqué sûr côté Python. À remplacer à terme par `_carte_imprimable.html` (même carte, taille réelle : 323 px à l'écran). |
| `_carte_imprimable.html` | `.carte-imp`, `--verso` | Carte ID-1 imprimable (F-27), § 8.8. **Portrait.** Recto : logo FENAMO-RDC centré, dénomination complète, photo et QR, N° en plaque (`code` + `numero_suite`), Nom, Qualité, Fonction, Antenne, Asbl (sigle en texte, plus de logo d'association), Province. Variantes : sans association (ligne Asbl omise), sans photo (cadre « Photo »), valeur vide (« — »). `verso=True` (décision du 2026-12) : logo FENAMO en **filigrane** (balise `<img>` absolue, `.carte-imp-verso-filigrane`, opacité 0,12 ; un fond CSS ne s'imprime pas), au centre le sigle **« FENAMO RDC »** (sans tiret, voulu par le président, 16 pt gras) et la dénomination complète (7 pt, 3 lignes au plus), en bas la devise « Unité, Discipline et Progrès ». Ni QR, ni liseré, ni donnée personnelle. **Décisions du 2026-12-07** : au recto, bloc `.carte-imp-signature` en bas (`carte.signature` : URL préparée par le service, vide = trait et libellé « Président National » seuls ; `<img>` en `object-fit: contain` et `mix-blend-mode: multiply`) ; `carte.specimen` (recto et verso) : `.carte-imp-specimen`, « SPÉCIMEN » en diagonale, texte réel, `aria-hidden`, rouge translucide à contour plein ; repères de coupe de la planche à 0,6 mm. |
| `_planche_cartes.html` | `.planche`, `--verso`, `.planche-libre` | A4 portrait 3 × 3 : 9 emplacements (`None` = emplacement libre) ; verso aux colonnes inversées ; mode `repete` = la même carte 9 fois. |
| `_reperes_coupe.html` | `.planche-reperes` | Repères de coupe en SVG (mm), liés aux jetons de la planche. |
| `_case_membre.html` | `.choix-membre-case` (ex-`.choix-carte`) | Case commune de la liste des membres (cartes et déplacement) ; désactivée seulement au plafond de 100 ; `data-sans-carte` si la carte n'est pas délivrable. |
| `_selection_membres.html` | `.selection-membres` (ex-`.selection-cartes`), `.planchette` | Barre collante commune : « Imprimer les cartes (n/9) », « Imprimer 9 exemplaires » (un seul membre), « Changer d'association membre (n) » (100 au plus) ; § 8.8. |
| `_modale_deplacer.html` | `.deplacer-membres`, `.choix--associations` | Modale « Changer d'association membre » (F-24 en lot), § 8.8. |
| `_dossier.html` | `.file`, `.dossier` | Ligne de file de validation : boutons Valider / Renvoyer (ou « Corriger le dossier » pour l'agent), motif du renvoi, ancienneté (rouge si trop longue). |
| `tableau_base.html` | `.liste-enveloppe`, `.liste` | Tableau → cartes sous 576 px. Chaque `<td>` porte `data-libelle` et **une seule enveloppe** de contenu ; `data-role="titre"` et `data-role="actions"`. |
| `_pagination.html` | `.pages` | Garde les filtres (`{% querystring %}`), HTMX si `cible`. Numéros dès 768 px. |
| `_etat_vide.html` | `.vide` | Raison + action suivante. |
| `_erreur.html` | `.alerte--danger/alerte/info/succes`, `.alerte-titre` | Bouton « Réessayer » intégré (connexion perdue). |
| `_squelette.html` | `.squelette`, `--ligne`, `--chiffre`, `--titre`, `--champ` | `lignes`, `chiffres`, `modale`. |
| `_chiffre.html` | `.affichage`, `.chiffre-valeur`, `.chiffre-libelle`, `.chiffre-ecart` | Compteur animé (`data-compteur`). 4 chiffres au plus par rangée. |
| `_badge_role.html` | `.role`, `.role-code`, `.role-libelle`, `.role--externe` | Code de deux lettres en négatif (esprit du numéro de gilet) + libellé. **Neutre** : pas de couleur par rôle. VI et ED (comptes sans fiche membre) : bordure et code en tirets. En tuile de choix : `.choix--roles` (une colonne sur téléphone, deux dès 576 px). Tuile indisponible : `<input disabled>` + raison en `.choix-sous` (bordure tiretée, cadenas). |
| `_badge_compte.html` | `.etat--actif`, `.etat--a_renouveler`, `.etat--supprime` | État d'un compte : « Actif » (circle-check), « Mot de passe temporaire » (key-round), « Désactivé » (ban). Toujours une icône, jamais les pastilles (réservées au circuit). `change=True` : tampon. |
| `_mandat.html` | `.mandat`, `--bientot`, `--echu`, `--sans`, `.mandat-jauge` | Date de fin + phrase (« dans 37 jours », « échu depuis 14 jours ») + jauge du temps écoulé (`.part-*`). « Bientôt » = 60 jours (`JOURS_ALERTE`). `jauge=False` dans les listes d'échéances. |
| `_mot_de_passe_temporaire.html` | `.mdp-temp`, `.mdp-temp-valeur`, `.mdp-temp-identifiant` | Lecture unique : identifiant, mot de passe en 3 groupes de 4 (chiffres en `<b>`, bleus), bouton Copier (`data-copier`), alerte « Affiché une seule fois ». Pied : un seul bouton « J'ai transmis le mot de passe ». |
| `_message_su.html` | `.message-su`, `.message-su-auteur`, `.texte-saisi` | Message du super-utilisateur pendant le verrouillage (F-07) : citation à filet d'encre, « Message de la FENAMO-RDC · date ». `sans_auteur=True` sur l'écran du SU. Texte échappé ; retours à la ligne gardés par `.texte-saisi` (`white-space: pre-line`), jamais `linebreaks` ni `safe`. |
| `_bandeau_verrou.html` | `.bandeau-verrou` | Bandeau jaune « gilet » du SU tant que l'application est verrouillée : sous la barre haute, collant, non refermable, lien « Gérer » vers l'écran du verrou (`courant=True` sur cet écran). « depuis 07 h 40 » le jour même, « depuis le 14/10 » sinon. |
| `_choix_membre.html` | `.choix-membre`, `.choix-membre-raison`, `.membre-retenu` | Résultats de recherche en radios de 64 px ; un membre non nommable reste visible, désactivé, avec sa raison. `.membre-retenu` : rappel du membre choisi à l'étape 2, avec « Changer ». |
| `_courbes.html` | `.courbes`, `.courbes-periode`, `.courbes-toile`, `.courbes-legende`, `.courbes-cle`, `.courbes-donnees`, `.courbes-tableau`, `.courbes-vide` | Courbes dans le temps d'une répartition par état (§ 8.9) : puces de période, graphique Chart.js (`static/js/courbes.js`), légende-boutons sous le graphique, tableau des chiffres replié, état vide, alerte si Chart.js ne se charge pas. Données en `json_script`. |

Motifs ajoutés pour le verrouillage (F-07) : `.verrou-tete` + `.verrou-sceau` + `.verrou-etat` (cadenas dans un carré + état en Barlow ; `.verrou--ferme` sur le panneau : cadre d'encre de 2 px, sceau en négatif, jaune sur encre en clair, encre sur jaune en sombre), `.verrou-effets` (ce qui est ouvert ou suspendu, une ligne par accès, badge `.etat--actif` « Ouverte / En service » ou `.etat--a_renouveler` « Fermée / Suspendue » avec icône), `.verrou-intertitre`, `.consequences` (liste dans une alerte), `.compte-caracteres` (compteur `n / 500`, `.est-proche` à 90 %, `.est-plein` à la limite), `.bande-gilet`, `.porte--suspendue`, `.mob--suspendu`, `.suspendu-pied`, `.bouton--bloc-mobile` (pleine largeur sous 576 px), `.u-mb-6`. Sous 576 px, les boutons du pied de modale passent à la ligne plutôt que de sortir de l'écran. Icônes ajoutées au sprite : `lock-open`, `unplug`.

Motifs ajoutés pour l'écran Utilisateurs : `.nomination` (rôle, périmètre et « nommé par » dans une seule cellule), `.actions-ligne` + `.action-ligne` (icônes avec `title` sur grand écran ; trois boutons libellés de 56 px en bas de la carte sous 576 px ; `.action-ligne--danger`, `.actions-ligne--seule`), `.filtres-plus` (filtres secondaires repliés derrière le bouton `.filtres-deplier` sous 768 px, en ligne au-dessus), `.section-titre` (intertitre + effectif).

Autres motifs CSS prêts, montrés dans les maquettes : `.page-tete` (titre + contexte + actions), `.fil` (fil d'Ariane), `.panneau`, `.grille--principale` (2/3 + 1/3), `.grille--2`, `.definitions` (liste clé/valeur), `.a-traiter`, `.barres` (répartition sans Chart.js), `.onglets`, `.puce` (filtres), `.defile-horizontal`, `.historique`, `.journal` (+ `.journal-diff` avant/après), `.flottant` + `.notif` (notifications), `.recherche` + `.recherche-resultats`, `.porte` (connexion), `.verif` (vérification), `.chargement` (barre de requête), `.bandeau-reseau`, `.zone-rafraichie`.

---

## 5. Mouvement

Durées : `--d-court` 120 ms (survol, appui), `--d-moyen` 200 ms (bulles, tiroir, changement de page), `--d-long` 320 ms (modale), `--d-compteur` 700 ms. Courbes : `--courbe-sortie` pour ce qui arrive, `--courbe-entree` pour ce qui part (plus court). Rien n'apparaît en cascade bloc par bloc.

| Interaction | Comportement | Déclencheur | Mouvement réduit |
| --- | --- | --- | --- |
| Changement d'écran (`hx-boost`) | Le contenu glisse de 6 px et apparaît (200 ms) | `[data-page]` dans `.contenu`, animation CSS à l'insertion | Instantané |
| Requête en cours | Barre de 3 px en haut ; la zone rafraîchie pâlit à 45 % | `.chargement`, `.zone-rafraichie` + `.htmx-request` | Barre fixe, sans glissement |
| Chargement lent (> 300 ms) | Squelettes avec reflet | `_squelette.html` comme `hx-indicator` | Reflet figé |
| Modale | Téléphone : feuille qui monte du bas (320 ms) ; ordinateur : boîte qui grandit de 98 % à 100 % ; fermeture plus rapide (200 ms) ; focus sur le premier champ, piégé, rendu au déclencheur ; Échap ferme | `FenamoDesign.ouvrirModale('#modale')` / `fermerModale()` | Instantané |
| Bulle (toast) | Glisse depuis le haut (téléphone) ou en bas à droite ; barre de délai (5 s, 9 s pour une erreur), en pause au survol | `FenamoDesign.bulle({message, detail, niveau})`, événement `toast` | Pas de barre ; retrait après le délai |
| Validation dans la file | Le bouton tourne ; le badge passe à l'état suivant (« tampon ») ; la ligne flashe en vert puis glisse à droite et se replie ; les compteurs du menu et de l'onglet diminuent avec un rebond | `FenamoDesign.retirerDossier(ligne, 'traite')`, `majCompteur(el, n)` | Retrait immédiat |
| Renvoi | Idem en rouge, glissement à gauche | `retirerDossier(ligne, 'renvoye')` | Retrait immédiat |
| Erreur de champ | Le message tremble une fois (3 px) | `.champ-erreur` à l'insertion | Aucun |
| Chiffres clés | Montent de 0 à la valeur (700 ms, une seule fois) | `[data-compteur]` au chargement et après `htmx:afterSettle` | Valeur affichée directement |
| Barres de répartition | Se remplissent depuis la gauche | `.barres .barre span` | Instantané |
| Menu latéral (téléphone) | Tiroir depuis la gauche + voile ; focus dans le menu ; Échap ou voile ferment | `data-menu-ouvrir`, `data-menu-fermer` | Instantané |
| Notifications | Le panneau se déroule ; la pastille rebondit quand le nombre change | `.flottant`, `majCompteur()` | Instantané |
| Appui | Bouton enfoncé de 1 px | `:active` | Aucun |
| Copier (mot de passe, identifiant) | Le libellé passe à « Copié » et l'icône à une coche pendant 2 s ; le cadre `.mdp-temp` devient vert | `data-copier="#cible"` (valeur : `data-valeur` de la cible, sinon son texte sans espaces) ; `data-copier-fait`, `data-copier-message` (bulle) facultatifs ; `FenamoDesign.copier(bouton)`. Repli `execCommand` hors HTTPS ; échec : bulle « Copie impossible » | Pas de transition |
| Compteur de caractères (motif, message) | « n / 500 » sous le champ ; jaune foncé et gras à 90 %, rouge à la limite ; seule l'arrivée à la limite est annoncée au lecteur d'écran | `<textarea maxlength="500" data-compte-caracteres="#cible">` ; cible `.champ-aide.compte-caracteres` contenant `[data-compte-valeur]` et un `.lecteur[aria-live=polite][data-compte-annonce]` ; initialisé au chargement et après `htmx:afterSettle` ; `FenamoDesign.compterCaracteres(champ)` | Identique (pas d'animation) |
| Verrouillage, déverrouillage (F-07) | Le panneau d'état est remplacé ; le sceau et le mot « Verrouillée » / « Déverrouillée » font le « tampon » ; le bandeau jaune se déroule sous la barre haute ; l'entrée du journal apparaît en tête (`.apparait`) | Fragment renvoyé par la vue avec la classe `change` sur `.verrou-sceau` et `.verrou-etat` ; bulle « Application verrouillée » / « Application déverrouillée » | Immédiat |
| Bande du gilet (pages hors coque) | Se déroule de gauche à droite une fois (700 ms) | `.porte-gilet`, `.bande-gilet` | Affichée directement |
| Déplier un bloc (filtres sur téléphone) | Le bloc se déroule (200 ms), focus sur son premier champ | `data-deplier="#bloc"` + `aria-expanded` + `aria-controls` ; classe `.est-deplie` ; `FenamoDesign.deplier(bouton)` | Instantané |
| Désactivation, réactivation d'un compte | Le badge d'état change avec le « tampon » ; dans l'onglet Mandats, la ligne glisse et se replie | Fragment de ligne renvoyé avec `change=True` ; `retirerDossier()` dans l'onglet Mandats | Immédiat |

---

## 6. Règles d'usage

- **Une action principale par zone.** Sur téléphone, elle est pleine largeur et au moins à 48 px.
- **Le vert ne sert qu'à valider, le rouge qu'à renvoyer ou supprimer, le jaune qu'à signaler « ici ».** Pas de couleur pour décorer.
- **Le drapeau n'apparaît que sur la carte de membre et la plaque d'engin.** Sur la carte imprimée : le liseré du recto seulement (le verso n'a que le logo en filigrane, sans drapeau).
- **Ce qui s'imprime est clair** : fond blanc, aucun aplat sauf le liseré, couleurs `--imp-*`, jamais celles du thème.
- **Panneaux sans ombre** ; une ombre signifie « au-dessus de la page ».
- **Identifiants toujours en `.ident`** (Barlow) : `MBR0004127`, codes de parking, numéros de gilet ; numéros d'engin toujours en `_plaque.html`.
- **Tableaux** : jamais de défilement horizontal sur téléphone ; ils deviennent des cartes. Seule exception : le tableau de chiffres qui double un graphique (`.courbes-tableau`, une matrice dates × étapes) défile dans son cadre, première colonne et en-têtes figés ; la page, elle, ne défile jamais de côté.
- **Pas de Bootstrap sur les nouveaux écrans.** `app.css` couvre la grille, les utilitaires et les composants. Bootstrap ne reste chargé que par `base-app.html` (écrans hérités) jusqu'à leur migration.
- **Graphiques** : préférer `.barres` (CSS) pour une répartition du jour ; Chart.js (3.9.1, `static/vendor/chartjs/chart.min.js`, aucune autre bibliothèque) seulement pour une évolution dans le temps : courbes du circuit (§ 8.9), F-51. Chart.js est chargé à la demande (`data-chartjs`), jamais dans `base.html`. Couleurs lues dans les jetons au dessin et relues à l'événement `themechange`. Légende en HTML sous le graphique (boutons `aria-pressed`, jamais la légende du canevas), infobulle en mode `index`, axe du temps en échelle `category` (pas d'adaptateur de dates : le serveur fournit les libellés), animation coupée si `prefers-reduced-motion`. Chaque série a un second signe que la couleur (trait, marqueur). Toujours une alternative en tableau et un état vide.

### Écriture

- Phrases courtes, verbes actifs, casse de phrase. Pas de point d'exclamation.
- Un bouton dit ce qu'il fait, la bulle reprend le même verbe : « Valider le membre » → « Membre validé » ; « Renvoyer à l'antenne » → « Dossier renvoyé à l'antenne » ; « Enregistrer l'engin » → « Engin enregistré ».
- Le détail d'une bulle dit la suite : « Il attend maintenant la validation nationale. »
- Une erreur dit quoi faire, sans s'excuser : « Saisissez 9 chiffres après +243, par exemple 812 345 678. »
- Vocabulaire de la charte : association membre, engin (moto ou tricycle), coordination provinciale, antenne, parking. Jamais « structure », jamais « ville », jamais « COPTAM ».
- Formats : téléphone `+243 812 345 678`, dates `JJ/MM/AAAA`, milliers avec espace fine (`48 216`).

---

## 7. Accessibilité et performance (vérifiées)

- Contrastes : texte principal 15,6:1 sur papier ; texte secondaire 6,4:1 ; liens 5,5:1 ; textes de badge ≥ 6,3:1 ; bordures de champ 3,4:1. Page de vérification : verdict blanc sur vert 7,9:1 et sur rouge 7,9:1, aucun texte atténué (AAA).
- Focus clavier : anneau encre de 2 px + halo jaune de 5 px, visible en clair comme en sombre. Lien « Aller au contenu ». Focus piégé dans la modale, rendu au déclencheur.
- Cibles : 44 px minimum, 48 px pour champs et boutons principaux sur téléphone ; tuiles de choix de 56 px.
- 360 px : aucun débordement horizontal sur les 10 maquettes (vérifié automatiquement) ; aucun libellé coupé.
- Poids de la page de connexion : HTML 4 Ko + `tokens.css` 10 Ko + `app.css` 61 Ko (12 Ko compressé) + `design.js` 10 Ko + polices 47 Ko + logo 10 Ko ≈ **145 Ko** ; avec HTMX, Alpine et `fenamo.js` ≈ **290 Ko** (< 500 Ko). Le gain principal vient du retrait de Bootstrap (≈ 190 Ko) sur les nouveaux écrans.

---

## 8. Intégration par `frontend-htmx`

### 8.1 Socle (à faire en premier)

1. **`templates/base.html`** : charger `tokens.css` puis `app.css` (et plus `bootstrap.min.css`, `base.css`, `layout.css`, `components.css`, `pages.css`, `animations.css`) ; précharger `atkinson-hyperlegible-next-400.woff2` et `barlow-condensed-600.woff2` ; `theme.js` dans `<head>` sans `defer` ; puis `htmx.min.js`, `design.js`, `fenamo.js`, `alpine.min.js` en `defer`. Poser `data-sprite="{% static 'img/icons.svg' %}"` sur `<html>`. Structure de la coque : copier celle des maquettes (`.coque` > `nav.menu` + `.voile--menu` + `.corps` > `header.haut` + `main.contenu#contenu` > `div[data-page]` + `footer.pied`, puis `nav.bas`). Inclure `components/_modale_conteneur.html` et `components/_bulles.html` une fois. `<meta name="theme-color" content="#f4f2ed">`.
2. **Menus** : réécrire `partials/_menu.html`, `_haut.html`, `_menu_bas.html` sur le modèle de la coque des maquettes (liens par rôle, compteur de la file dans le menu et la barre basse, bloc « périmètre » en bas du menu, bouton de thème dans la barre haute sur ordinateur et dans le menu sur téléphone). `aria-current="page"` sur le lien actif.
3. **`fenamo.js`** : garder la plomberie HTMX (HX-Trigger, bandeau réseau et « Réessayer », verrouillage des envois, `HX-Redirect`) et brancher l'affichage sur `design.js` :
   - modale : après un échange dont la cible est `#modale-contenu`, appeler `FenamoDesign.ouvrirModale('#modale')` ; sur l'événement `modaleFermer`, `FenamoDesign.fermerModale('#modale')` ; pendant le chargement, insérer `_squelette.html` variante `modale` ;
   - bulles : l'événement `toast` est déjà écouté par `design.js` ; convertir `#messages-django` avec `FenamoDesign.bulle()` ;
   - file : sur `htmx:beforeSwap` dont la cible est un `.dossier` et la réponse vide, ajouter la classe `est-traite` (ou `est-renvoye`) ; le bouton porte `hx-swap="outerHTML swap:900ms"` ; mettre à jour les compteurs avec `FenamoDesign.majCompteur()` à partir d'un HX-Trigger `fileMaj` ;
   - supprimer les composants Alpine `coque`, `toasts` et `compteur` (remplacés par `design.js`) ; garder `onglets` ; adapter `graphique` (couleurs lues dans `--etat-*` et `--encre`) ; **retirer `listeFiltrable`** (filtrage côté navigateur : la recherche et la pagination passent par le serveur, F-28).
   - bandeau réseau : classes `.bandeau-reseau` + `.bouton`.
4. **Supprimer le pont `--fn-*`** à la fin de `tokens.css` une fois les étapes 1 à 3 faites.
5. Les maquettes contiennent quelques attributs `style="…"` qui n'utilisent que des jetons (`var(--e-6)`…) : ce sont des raccourcis de maquette. Dans les gabarits, les remplacer par les classes existantes (`.pile`, `.rangee`, `.meta`…) ou par une classe utilitaire ajoutée à `app.css` ; jamais de valeur en dur. Largeur des barres `.barres` : classes de palier `.part-0` à `.part-100` (pas de 5), avec le filtre `palier_5` de `balises.py` ; aucun `style="--part:…"`.
6. `maquettes.js` et `maquettes-theme.js` simulent le serveur : **ne pas les intégrer**.

### 8.2 Écran par écran

| Écran | Maquette | À intégrer |
| --- | --- | --- |
| Connexion (`compte/pages-login.html`) | `connexion.html` | Page hors coque `.porte` : panneau devise (ordinateur seulement), formulaire `.porte-cadre` ; erreur en `_erreur.html` au-dessus du formulaire ; bouton afficher/masquer le mot de passe (`aria-pressed`) ; le bouton « Auto-identification » du brouillon ne correspond à aucune fonction du cahier des charges : ne pas le reprendre sans accord de l'utilisateur. Mêmes gabarits pour `verrou.html` (message du SU dans une `.alerte--alerte`) et pour les pages 400/403/404/500 (`.porte` + `.vide`). |
| Tableau de bord du président / des validateurs (F-16) | `tableau-de-bord-president.html` | `.page-tete` avec périmètre et année ; bloc `.a-traiter` (dossiers en attente à mon niveau, détail, bouton vers la file) ; `.affichage` de 4 `_chiffre.html` ; panneaux « Dossiers en attente par niveau » et « Membres actifs par coordination » en `.barres` ; colonne « Activité récente » (`.historique`) et « Mandats bientôt échus ». Changement d'année : `hx-get` sur la zone, squelette `chiffres`. |
| Tableau de bord de l'agent | `tableau-de-bord-agent.html` | Salutation + antenne/parking ; deux grandes actions (enregistrer un membre, un engin) ouvrant la modale ; alerte des renvois ; 4 chiffres de la semaine ; « Mes derniers dossiers » en `_dossier.html` (bouton « Corriger le dossier » pour un renvoi). |
| File de validation (F-23, F-32, F-13) | `file-de-validation.html` | Onglets Membres / Engins / Associations membres avec compteurs ; puces par antenne (HTMX, squelette) ; `_dossier.html` ; modale de renvoi : motif obligatoire, suggestions en `.puce` qui complètent le texte, bouton « Renvoyer à l'antenne » (le libellé nomme le niveau inférieur réel : agent, antenne ou coordination) ; état vide « File à jour » ; `_pagination.html`. |
| Fiche membre (page pilote) | `fiche-membre.html` | `.fil`, en-tête (photo, nom, identifiant, qualité, gilet, badge) et actions selon le droit ; `_circuit.html` ; onglets Identité / Engins / Famille / Pièces / Paiements ; panneaux `.definitions` avec « Modifier » / « Changer » ouvrant la modale ; engins en `tableau_base.html` + `_plaque.html` ; colonne droite : carte de membre (ou alerte de ce qui manque) et historique (nouvel événement inséré avec `.apparait`). |
| Liste des membres (F-28) | `liste-membres.html` | Recherche pendant la frappe (`hx-trigger="input changed delay:300ms"`), bouton Filtres (modale), puces d'état avec effectifs, résumé « 1 à 25 sur 12 018 », `tableau_base.html` (cartes sous 576 px), `_pagination.html`, export. |
| Enregistrer un membre (F-20) | `modale-enregistrer-membre.html` | `modale_base.html` avec `large=True` et `.etapes` : 1 Identité (nom, postnom, prénom, naissance, sexe en tuiles, téléphone avec préfixe +243, qualité en tuiles), 2 Rattachement (antenne, parking facultatif, association membre ; alerte de doublon possible), 3 Pièces (photo avec aperçu, cases des pièces). Bouton « Continuer » puis « Enregistrer le membre ». Même gabarit pour la nomination (F-02) : membre actif, rôle en tuiles, périmètre, dates de mandat. |
| Journal d'activités (F-70, F-71) | `journal.html` | Filtres en puces + recherche ; jours en intertitres collants ; entrées `.journal` (heure, auteur, rôle, type d'action, objet, lieu) et `.journal-diff` pour l'avant/après ; pagination « Plus récent / Plus ancien ». |
| Utilisateurs (F-02, F-03, F-05, F-06, § 4.2) | `utilisateurs.html` | Voir § 8.4. |
| Vérification d'une carte (aperçu, futur site) | `verification.html` | `.verif` : verdict plein (valide / non valide) en titre, photo, nom, identifiant, gilet, validité, coordination, engin en plaque ; **aucune donnée personnelle** au-delà (§ API) ; contraste AAA. |

### 8.3 État de l'intégration (application web)

**Écrans intégrés** (gabarits sur la coque des maquettes, captures dans `docs/design/captures-integration/`) : connexion, verrou, changement de mot de passe, compte créé, erreurs 400/403/404/500, tableau de bord (variante président), liste des membres (recherche, puces d'état au pluriel, filtres en modale, pagination serveur), fiche membre et ses fragments, modales de la fiche (modifier, demande de modification, privilèges, attribution d'engin, suppression et restauration avec motif).

**Socle** : `base.html`, `partials/_menu.html`, `_haut.html`, `_menu_bas.html` ; `static/js/fenamo.js` (plomberie HTMX branchée sur `FenamoDesign`) ; `fenamo/balises.py` (`icone`, `badge_etat`, `avatar`, filtres d'état lisant `coptapp.services.etats`) ; `static/js/theme.js`, `envoi-unique.js` (écrans hérités).

**Composants utilisés par les écrans intégrés** : `components/modale_post.html` (envoi ordinaire, CSRF), `modale_confirmation.html` et `_confirmer.html` (confirmation avec motif, action explicite, réponse 409 en bulle), `_champ`, `_bouton`, `_erreur`, `_etat_vide`, `_pagination`, `_badge_etat`, `_plaque`, `_icone`, `_squelette`, `_bulles`, `_modale_conteneur`, `_chiffre`. Codes d'état en snake_case partout (classes CSS, jetons, URLs) ; libellés dans `coptapp.services.etats.LIBELLES`.

**Fichiers du brouillon jetés** : `base.css`, `layout.css`, `components.css`, `pages.css`, `animations.css`, Plus Jakarta Sans et sa licence, `partials/composants/*`, `_raccourcis.html`, `partials/_modale.html`, `_modale_confirmation.html`, `_bouton_confirmer.html`.

**Encore en service pour les écrans hérités** : `base-app.html` (Bootstrap) et `partials/_bouton_post.html` (bouton POST ordinaire avec CSRF, utilisé aussi par la fiche et la liste), jusqu'à la migration de ces écrans.

**Écrans restants (phase 2)** : tout ce qui étend `base-app.html` (associations membres, communiqués, notifications, contenu du site avec sa modale de suppression d'article en Bootstrap, ajout et fiche d'engin, famille, comptes, résultats de recherche) ; faute de vue ou de données : file de validation et renvoi avec motif (F-23), journal (F-70, F-71), vérification d'une carte, modale d'enregistrement d'un membre en 3 étapes (F-20), tableau de bord de l'agent, circuit détaillé et carte de membre sur la fiche (F-27), plaque d'engin avec code de coordination (F-31), compteurs sur les puces d'état, export de la liste.

Points à garder en tête : l'aide des pièces jointes (« PDF, JPEG ou PNG, 3 Mo ») est écrite en dur dans les pages d'ajout héritées, la limite `UPLOAD_PIECE_MAX_MO` n'étant pas exposée aux gabarits.

### 8.5 Verrouillage de l'application (F-07)

Maquettes : `maquettes/verrou-application.html` (écran du SU, deux états, deux modales), `application-suspendue.html` (503), `connexion.html?verrou=1`, `mob-suspendu.html`. Captures : `captures/verrou-application-{360,1280}.png` (déverrouillée), `verrou-application-verrouillee-{360,1280}[-sombre].png` (avec le bandeau), `modale-verrouiller-{360,1280}.png`, `modale-verrouiller-erreur-360.png`, `modale-deverrouiller-{360,1280}.png`, `application-suspendue-{360,1280}[-sombre].png`, `connexion-verrouillee-{360,1280}.png`, `mob-suspendu-360[-sombre].png`.

| Écran | À intégrer |
| --- | --- |
| **Verrouillage de l'application** (SU seulement ; lien « Verrouillage » dans un groupe « Administration » du menu, icône `lock-open` ou `lock` selon l'état) | `.page-tete` (titre, « Application web, API et espace mobile · réservé aux super-utilisateurs ») ; `.grille--principale`. Colonne principale : un seul `.panneau` d'état, fragment rafraîchi par HTMX après chaque changement. **Déverrouillée** : sceau `lock-open`, « Déverrouillée », « Tous les comptes actifs peuvent se connecter. », `.verrou-effets` (connexion, sessions ouvertes avec leur nombre, API et site public, espace mobile : `.etat--actif`), dernière période de verrouillage en `.meta`, pied : « Verrouiller l'application » (`bouton--danger bouton--bloc-mobile`, `lock`). **Verrouillée** : `.panneau.verrou--ferme`, sceau `lock`, « Verrouillée », « Depuis le JJ/MM/AAAA à HH h MM (durée), par Nom » ; « Message affiché aux utilisateurs » (`_message_su.html` avec `sans_auteur=True`) ; « Motif interne (super-utilisateurs seulement) » en `.texte-saisi` ; `.verrou-effets` en `.etat--a_renouveler` (Fermée, Fermées, Suspendue, Suspendu ; icônes `lock`, `log-out`, `unplug`) ; « Les données ne sont ni modifiées ni supprimées. » ; pied : « Déverrouiller l'application » (`bouton--principal bouton--bloc-mobile`, `lock-open`). Colonne de droite : « Changements d'état récents » en `.historique` (5 derniers ; verrouillage : point neutre `lock` ; déverrouillage : `point--vert` `lock-open` ; date, durée, motif ou « Sans motif ») + lien vers le journal. |
| Modale **Verrouiller l'application** (`modale_base.html`, POST + CSRF) | Sous-titre « Application web, API et espace mobile ». `.alerte--danger` « Dès que vous confirmez : » + `.consequences` (le nombre réel de sessions ouvertes hors SU ; connexion réservée aux SU ; API « service suspendu », plus de vérification des cartes ; espace mobile suspendu) + « Aucune donnée n'est modifiée. Un formulaire non envoyé est perdu. ». Champ **Message affiché aux utilisateurs** obligatoire (aide : où il apparaît, « Dites pourquoi et quand l'application rouvrira. »), `maxlength=500`, compteur ; erreur : « Écrivez le message : il dit aux utilisateurs pourquoi l'application est fermée et quand elle rouvrira. ». Champ **Motif interne** (facultatif), 500, compteur. Pied : Annuler, « Verrouiller l'application » (`bouton--danger-plein`). Réponse : fragment du panneau d'état (avec `change`), bandeau, bulle « Application verrouillée » + « N sessions fermées. Vous restez connecté. » |
| Modale **Déverrouiller l'application** | Sous-titre « Verrouillée depuis 2 h 15 ». Phrase de conséquence, `.definitions` (verrouillée le, par), **Motif** (facultatif), 500, compteur. Pied : Annuler, « Déverrouiller l'application » (`bouton--principal`). Réponse : fragment, retrait du bandeau, bulle « Application déverrouillée » + « Les comptes peuvent de nouveau se connecter. » |
| **Bandeau du SU** | `components/_bandeau_verrou.html`, inclus par `base.html` juste après `partials/_haut.html`, si l'utilisateur est SU et que le verrou est actif (processeur de contexte). |
| **Application suspendue** (réponse 503 du middleware, avec `Retry-After`) | Gabarit **autonome** (pas `base.html` : pas de coque, pas de script, pas de processeur de contexte qui interroge la base) : `.porte.porte--suspendue` ; panneau de gauche identique à la connexion (marque, devise, `.porte-gilet`) ; à droite : en-tête mobile, `.bande-gilet`, titre `.page-titre` « Application suspendue », phrase rassurante, `_message_su.html` avec la date du verrouillage, « Les sessions ouvertes ont été fermées. Revenez plus tard… », bouton « Réessayer » (lien vers l'adresse demandée), « Vous êtes super-utilisateur ? Aller à la connexion », « code 503 ». Pour une requête HTMX : réponse 503 + `HX-Redirect` vers cette page (sinon le fragment s'insère dans la page). |
| **Connexion pendant le verrouillage** | `pages-login.html` : l'alerte existante (`verrou_message`) passe **avant le titre**, `niveau="alerte"`, icône `lock-keyhole`, titre « Application suspendue », message en `.texte-saisi`, puis « Pendant la suspension, seuls les super-utilisateurs peuvent se connecter. » (`.petit`). Rôle `status`, pas `alert`. |
| **Espace mobile suspendu** (`mob/suspendu.html`, 503) | Étend `base-mob.html` ; `.mob--suspendu` sur `<main>` ; `.bande-gilet` sous l'en-tête ; titre « Espace membre suspendu » ; `_message_su.html` ; « Revenez plus tard : votre mot de passe ne change pas. » ; « Réessayer » (`bouton--principal bouton--bloc`). Aucun script ni icône. |

- **API** : le corps JSON de la réponse 503 reprend le message du SU (contrat à fixer par `api` ; le site public affiche alors ce message au lieu du résultat de vérification).
- **Points à trancher avec l'utilisateur** : motif interne facultatif au verrouillage (la maquette le propose facultatif) ; modification du message sans déverrouiller (non prévue) ; nombre d'entrées du journal sur l'écran (5).

### 8.4 Écran Utilisateurs (sous-lot 2e)

Maquette : `maquettes/utilisateurs.html` ; captures `captures/utilisateurs-*.png`, `captures/modale-{nommer-etape-1,nommer-etape-2,compte-externe,mot-de-passe,reinitialiser,desactiver,reactiver,changer-role,renouveler}-*.png`, `captures/interaction-*.png` (désactivation avec motif manquant puis réussie, mot de passe copié). Vue type : président, périmètre national.

- **En-tête** : titre, périmètre et effectif ; « Nommer un membre » (principal, `badge-check`) et « Ajouter un compte externe » (secondaire, `user-plus`), ce dernier **seulement pour PR et SU** ; la tuile « Éditeur » n'est active que pour le SU, sinon désactivée avec « Créé par le super-utilisateur seulement ».
- **Onglets** `.onglets` : « Comptes » (effectif) et « Mandats à traiter » (échus + fin dans 60 jours). Ce nombre figure aussi sur le lien « Utilisateurs » du menu. Flèches gauche / droite au clavier. Dans l'application : `?onglet=mandats` servi par HTMX (ou Alpine `onglets`).
- **Comptes** : recherche (nom, identifiant, MBR) pendant la frappe ; filtres rôle, lieu, mandat en `.filtres-plus` (le bouton « Filtres » affiche le nombre de filtres actifs) ; puces d'état (Tous, Actifs, Mot de passe temporaire, Désactivés) ; `tableau_base.html` à **quatre colonnes** : Compte (avatar, nom, identifiant de connexion et MBR, ou « compte externe » + organisme ; `_badge_compte.html` dessous), Nomination (`.nomination`), Mandat (`_mandat.html`), actions (`.actions-ligne` : Rôle, Mot de passe, Désactiver). Sous 576 px : cartes. Les actions n'apparaissent que si l'utilisateur en a le droit (celui qui a nommé, ou un rôle supérieur dans le même périmètre, § 4.2) ; sa propre ligne affiche « Votre compte » sans action ; un compte désactivé n'a que « Réactiver ».
- **Mandats à traiter** : `.affichage` (échus, fin dans 60 jours, en cours, sans date de fin), alerte info « Un mandat échu ne coupe pas l'accès… » (décision FENAMO, `Nomination.est_echue`), puis deux listes `.file` de `.dossier` : « Mandats échus » (le plus ancien d'abord) et « Fin dans les 60 jours » (le plus proche d'abord), actions « Renouveler » et « Désactiver ».
- **Modales** (toutes sur `modale_base.html`, POST avec CSRF) :

| Id maquette | Titre | Contenu | Bouton → retour |
| --- | --- | --- | --- |
| `modale-nommer` (`large=True`, `.etapes` à 2 barres) | Nommer un membre | Étape 1 : recherche + `_choix_membre.html`. Étape 2 : `.membre-retenu` ; rôle en `.choix--roles` (seulement `roles.roles_nommables_par(mon rôle)`) ; périmètre selon le rôle (VN : aucun ; VP : coordination ; VA : antenne ; AT : antenne + association membre facultative) ; début et fin du mandat (fin préremplie avec `roles.duree_par_defaut`, aide citant la charte, art. 72 à 75) ; alerte info sur le mot de passe | « Continuer » puis « Nommer le membre » → modale du mot de passe titrée « Membre nommé » |
| `modale-externe` | Ajouter un compte externe | Type (Visiteur / Éditeur), nom et postnom, prénom, organisme ou fonction, téléphone +243, e-mail facultatif, périmètre du visiteur en tuiles (tout le pays, une coordination, une antenne) + liste, identifiant proposé, fin d'accès facultative | « Créer le compte » → modale du mot de passe titrée « Compte créé » |
| `modale-mdp` | Membre nommé / Compte créé / Mot de passe réinitialisé | `_mot_de_passe_temporaire.html` | « J'ai transmis le mot de passe » (ferme) |
| `modale-reinitialiser` | Réinitialiser le mot de passe | Conséquence (l'ancien cesse tout de suite) + rappel du journal | « Réinitialiser le mot de passe » → modale du mot de passe |
| `modale-desactiver` | Désactiver le compte | Alerte (ne pourra plus se connecter, données conservées, réactivable), motif obligatoire (500 caractères, compteur, suggestions en `.puce`) | « Désactiver le compte » (`danger-plein`) → bulle « Compte désactivé » |
| `modale-reactiver` | Réactiver le compte | Rôle et périmètre retrouvés, case « Créer un mot de passe temporaire » | « Réactiver le compte » → bulle « Compte réactivé » (puis modale du mot de passe si la case est cochée) |
| `modale-changer` | Changer de rôle ou de périmètre | Rôle et périmètre actuels (`.definitions`), nouveau rôle en tuiles, périmètre, dates du nouveau mandat, motif facultatif, alerte « la nomination actuelle prend fin aujourd'hui et reste dans l'historique » | « Enregistrer le changement » → bulle « Changement enregistré » |
| `modale-renouveler` | Renouveler le mandat | Fin passée, nouvelles dates (durée de la charte) ; rôle et périmètre inchangés | « Renouveler le mandat » → bulle « Mandat renouvelé » |

- **Mot de passe temporaire** : généré par le service (12 caractères, alphabet sans `0 O 1 l I`) ; affiché une seule fois dans la réponse au POST (`Cache-Control: no-store`, `hx-history="false"`), jamais relu ensuite. Pas de bulle en plus : le titre de la modale reprend le verbe.
- **Points à trancher avec l'utilisateur** (le cahier des charges ne les fixe pas ; la maquette propose) : motif obligatoire à la désactivation ; case « Créer un mot de passe temporaire » à la réactivation ; « Renouveler » comme action distincte du changement de rôle.

### 8.6 Communiqués (F-40), données réelles du site (F-67, DR-01), messages reçus (F-62)

Maquettes : `maquettes/communiques.html` (liste, états vides, modale `modale-publier`), `communique.html` (lecture), `donnees-reelles.html` (écran Contenu du site, deux états, modales `modale-activer` et `modale-exemple`), `messages-contact.html`, `message-contact.html`. Règles nouvelles : `maquettes/communication.css`, à reporter dans `app.css` (jetons seulement). Captures : `captures/communiques-*.png`, `communique-lecture-*.png`, `donnees-reelles-*.png`, `messages-contact-*.png`, `message-contact-*.png`. Écarts avec l'intégration actuelle : `docs/design/ecarts-communiques-donnees-reelles.md`.

- **Étiquette de portée** `.portee` : à qui s'adresse un communiqué. Trait encre comme la plaque d'engin ; « National » porte la bande du drapeau (`.portee--national`) ; « Coordination Kinshasa-Est » suivie du code officiel en `.portee-code` (KN-E) ; « Antenne de Lemba » sans code. Elle apparaît dans la liste, la lecture et le résumé des destinataires de la modale : c'est le seul élément nouveau, le reste réutilise les composants existants.
- **Ligne de communiqué** `.communique-ligne` (pas `.dossier`) : portée et date en tête, titre, aperçu sur deux lignes, carte entière cliquable. Non lu : surface blanche, bande jaune, titre gras, pastille « Non lu ». Lu : à plat sur le papier, titre en graisse normale. Aucune animation d'apparition. L'auteur n'est pas répété dans la liste ; il signe la lecture (nom, rôle).
- **Modale de publication** : l'ordre est celui d'une enveloppe : destinataires (`.choix.choix--cibles`, une colonne), puis coordination ou antenne (antennes groupées par coordination dans un seul `<select>` à `<optgroup>`), résumé `.destinataires` qui suit le choix, titre (compteur 120), message (compteur 5 000). Pied : Annuler, « Publier ». Bulle : « Communiqué publié » + destinataires.
- **Données réelles** : même grammaire que le verrouillage (`.verrou-tete`, `.verrou-effets`, `.historique`). Mot d'état « Données d'exemple » (sceau `circle-dashed`) ou « Données réelles » (`.verrou--ferme`, sceau `globe`). Activer = `bouton--danger` puis `bouton--danger-plein` dans une modale à alerte rouge ; revenir à l'exemple = bouton neutre puis alerte jaune.
- **Messages reçus** : `tableau_base.html` à quatre colonnes (Objet + aperçu, Expéditeur, Reçu le, État en `data-role="etat"`), puces « À traiter » (par défaut), « Traités », « Tous ». Détail : titre = objet, message en `.message-su`, panneau « Expéditeur » avec `tel:` et `mailto:` en boutons, puis « Marquer comme traité » (`bouton--valider`) dans le même panneau : on répond d'abord, on marque ensuite.
- Typographie française : espace insécable avant `: ; ? ! »` et après `«` dans les textes fixes (sinon la ponctuation tombe seule en début de ligne à 360 px).

### 8.7 Lot 3 : demandes d'adhésion (F-12b, F-13), tarifs (F-66), paiement en ligne (F-65)

Maquettes : `maquettes/demandes-adhesion.html`, `demande-adhesion.html` (modale `modale-renvoi-demande`), `tarifs.html` (modale `modale-tarif`), `paiement-en-ligne.html` (modales `modale-activer-paiement`, `modale-desactiver-paiement`). Règles nouvelles : `maquettes/adhesion-paiement.css`, à reporter dans `app.css` (jetons seulement, aucun jeton ajouté, aucune icône ajoutée). Simulation : `maquettes-adhesion-paiement.js` (ne pas intégrer ; paramètres en tête du fichier et dans `index.html`). Captures : `captures/demandes-adhesion-*.png`, `demande-adhesion-*.png`, `modale-renvoi-demande-erreur-360.png`, `tarifs-*.png`, `modale-tarif-*.png`, `paiement-en-ligne-*.png`, `modale-activer-paiement-360.png`.

Menu : « Demandes d'adhésion » (icône `inbox`, nombre à traiter à mon niveau) dans « Dossiers », pour VA et au-dessus ; « Paiement en ligne » (`wallet`) dans « Site public », **SU seulement** ; « Tarifs des frais » (`list-filter`) dans « Administration », **PR et SU**.

| Écran | À intégrer |
| --- | --- |
| **Demandes d'adhésion** (liste) | `.page-tete` avec le périmètre et le niveau (« Coordination Kinshasa-Ouest · 1re validation »). Puces-liens : À valider (à mon niveau, par défaut), Renvoyées, Chez le national (ou « Chez la coordination » vu du national), Acceptées, Toutes, avec effectifs. `tableau_base.html` à cinq colonnes : Association (nom, sigle, référence `ADH-` si venue du site, origine), Antenne, Pièces (`.pieces-mini` : quatre cases statuts, agrément, adresse, paiement ; pleine = fournie ; `aria-label` qui dit les manquantes), Reçue (date + `.dossier-attente`, `--longue` au-delà de 5 jours), État (`data-role="etat"`). Plus anciennes en premier, pagination. |
| **Badge d'état d'une association** | Codes existants `saisi`, `valide_province`, `actif`, `renvoye`, libellés de `ETATS_ASSOCIATION_CHOICES` (« Saisie », « Validée par la coordination », « Active », « Renvoyée »). **Deux pastilles** (deux validations : coordination, national) au lieu de trois ; renvoi : icône `undo-2`. |
| **Fiche d'une demande** | `.fil` (référence en `.ident`), `.page-tete.page-tete--haut` (avatar `building-2`, nom, sigle, origine, antenne, badge). Actions : au niveau coordination « Valider pour la coordination » (`bouton--valider`) + « Renvoyer » ; au national « Accepter l'association » + « Renvoyer ». `.circuit.circuit--3` : Reçue → Coordination → Comité national. Colonne principale : panneau « Pièces de l'article 9 » (`.pieces-verif` : une `.case` par pièce `verif_statuts`, `verif_agrement`, `verif_adresse`, `verif_paiement`, nom du fichier, taille, bouton « Ouvrir » vers la vue privée du fichier ; la ligne non cochée porte un trait jaune) avec, en pied, `.pieces-compte` (`aria-live`) « 2 pièces cochées sur 4. Cochez les 4 pour valider. » ; le bouton de validation reste `aria-disabled="true"` (et `aria-describedby` vers ce compte) tant qu'une pièce manque, et le serveur refuse aussi (F-13). Chaque case s'enregistre par `hx-post` (CSRF). Puis panneau « Association » (`.definitions`, « Corriger » pour le validateur). Colonne de droite : « Demandeur » (responsable, `tel:`, `mailto:`, charte acceptée le) et « Historique » (reçue du site, paiement FlexPaie, décisions, e-mails envoyés). Renvoyée : `.alerte--danger` avec auteur, date et motif en `.texte-saisi`, « Motif envoyé par e-mail à l'association et visible dans son suivi en ligne. » |
| **Modale Renvoyer la demande** | `modale_base.html`, POST + CSRF. Sous-titre « sigle · référence ». Phrase : la demande revient au niveau inférieur réel (antenne pour la coordination, coordination pour le national) ; **l'association lit le motif** (e-mail et suivi S-05) : « écrivez pour elle ». Suggestions en `.puce` (Agrément expiré, Statuts sans le récépissé F92, Pièce illisible, Frais non payés), motif obligatoire, 500 caractères, compteur ; erreur « Écrivez le motif : l'association doit savoir quoi corriger. ». Bouton « Renvoyer la demande » (`danger-plein`) → bulle « Demande renvoyée » + « L'association reçoit le motif par e-mail. ». Validation → « Demande validée » + « Elle attend maintenant la décision du comité national. » ; acceptation → « Association acceptée » + « AMOBAN devient association membre active. Un e-mail l'informe. » |
| **Tarifs des frais** (F-66) | `.page-tete` (« Francs congolais · règlement administratif du comité national (article 9) »), action « Fixer un nouveau montant ». Panneau « Montants en vigueur » daté : `tableau_base.html` (Frais + à quoi il s'applique, Montant en `.montant`, En vigueur depuis, Prochain montant en `.a-venir` avec `calendar-clock`, bouton « Changer » ou « Fixer » si `.montant--absent` « Non fixé »). Pied : « Un montant enregistré ne se modifie pas : on en fixe un nouveau, avec sa date d'effet. » Panneau « Historique des montants » (`.historique`, ancien montant entre parenthèses, auteur, décision). |
| **Modale Fixer un nouveau montant** | Frais (`<select>`, prérempli par la ligne), montant actuel en aide, nouveau montant en `.champ-suffixe` « FC » (entier), date d'effet (`type="date"`, par défaut le 1er du mois suivant), décision du comité national (facultatif), alerte info (affichage sur le site à la date d'effet ; un paiement en ligne déjà lancé garde l'ancien montant). Erreur de date passée : « Choisissez une date à partir d'aujourd'hui : un montant passé ne se change pas. » Bouton « Fixer le montant » → bulle « Montant fixé » + « Cotisation annuelle : 15 000 FC dès le 01/01/2027. ». Crée une **nouvelle** ligne `TarifFrais`, jamais une modification. |
| **Paiement en ligne** (F-65, SU) | Même grammaire que « Données réelles » : `.verrou-tete`, `.verrou-effets`, `.historique`. Désactivé : sceau `circle-dashed`, « Désactivé » ; effets : page « Payer les frais » masquée, API de paiement fermée (403), montant demandé (lu dans F-66), prestataire FlexPaie prêt ou non ; bouton « Activer le paiement en ligne » (`bouton--danger`). Activé : `.panneau.verrou--ferme`, sceau `wallet`, « Activé », depuis, par ; nombre de paiements reçus et en attente ; bouton neutre « Désactiver le paiement en ligne ». **Activation impossible** (`?etat=incomplet`) : alerte jaune qui dit quoi faire (montant non fixé → lien vers les tarifs ; clés FlexPaie absentes du `.env` → hébergeur), bouton `aria-disabled`. Modale d'activation : alerte rouge (conséquences, montant total), motif facultatif, `danger-plein` → bulle « Paiement en ligne activé ». Modale de désactivation : alerte jaune (paiement en attente quand même enregistré), bouton `principal` → « Paiement en ligne désactivé ». Changement journalisé, purge du cache du site (config). |

Points à trancher avec l'utilisateur : place de l'antenne dans le circuit d'une demande (F-12b écrit « antenne → coordination → national », `CIRCUIT_ASSOCIATION` et la consigne du lot passent de « saisi » à la coordination : la maquette suit le modèle) ; décision du comité national comme champ du tarif (facultatif dans la maquette, absent du modèle `TarifFrais`) ; liste des opérateurs FlexPaie.

Autocritique : corrigé à la vérification visuelle, montants coupés entre les milliers dans l'historique (insécables) et code de fonction (« S-04, S-06 ») affiché aux utilisateurs (retiré). Ornement écarté : une icône par type de frais dans le tableau (le libellé suffit).

### 8.8 Cartes de membre imprimables (F-27, portrait, décision du 2026-11-29) et sélection commune de la liste des membres (F-28, F-24 en lot)

Cette section **remplace** la carte paysage 2 × 4 d'octobre 2026. Maquettes : `maquettes/carte-membre.html` (carte seule, variantes : conducteur sans fonction, conductrice et propriétaire avec fonction, nom très long en capitales avec association sans sigle, code le plus long `KOC`, sans association membre, sans photo, verso), `maquettes/cartes-apercu.html` (`?cas=8|3|sans-photo|repete`, `&verso=1`), `maquettes/cartes-selection.html` (`?choix=0..12`, `&cent=1` plafond atteint, `&deplacer=1` ouvre la modale, `&asso=0..6`, `&erreur=vide|perimetre`). Règles : `maquettes/cartes-membre.css`, qui **remplace intégralement** la section « 16 quinquies. Cartes de membre » de `app.css` ; son bloc 0 contient les jetons à reporter dans `tokens.css` (section « Impression »). Les deux dernières règles (`.apercu-zoom`, `.apercu-variantes`) ne servent qu'à la maquette. Simulation : `maquettes-cartes.js` (ne pas intégrer).

Captures (`captures/`) : carte `carte-membre-portrait-{360,1280}.png` ; aperçu `cartes-apercu-portrait-{360,1280}.png`, `cartes-apercu-portrait-1280-sombre.png` (3 cartes), `cartes-apercu-repete-1280.png` ; impression (média « print », A4) `cartes-impression-portrait-{8,3,repete,sans-photo}.png` et `.pdf` (deux pages A4, recto puis verso, sauf `sans-photo`) ; sélection `cartes-selection-commune-{1,3,12}-360.png`, `cartes-selection-commune-{1,5,9}-1280.png`, `cartes-selection-commune-cent-1280-sombre.png` ; modale `modale-deplacer-{360,1280}.png`, `modale-deplacer-choisie-360.png`, `modale-deplacer-erreur-360.png`, `modale-deplacer-refus-1280.png`. Les anciennes captures `cartes-*.png` et `carte-membre-*.png` sans « portrait » ni « commune » montrent la carte paysage abandonnée.

#### Jetons « Impression » (à reporter dans `tokens.css`)

| Jeton | Paysage (ancien) | Portrait (nouveau) | Rôle |
| --- | --- | --- | --- |
| `--carte-largeur` / `--carte-hauteur` | 85.6mm / 53.98mm | **53.98mm / 85.6mm** | ID-1 debout |
| `--carte-logo` | 9mm | **10mm** | logo FENAMO-RDC centré (`logo-160.webp`, environ 400 ppp) |
| `--carte-photo` | = `--carte-qr` | = `--carte-qr` | photo CARRÉE, même côté que le QR (22 mm) |
| `--carte-qr` | 19mm | **22mm** | 37 modules : 0,59 mm par module (jamais sous 15 mm, niveau M) |
| `--carte-logo-verso` | 46mm | 46mm | verso : logo en filigrane, centré derrière le sigle |
| `--ti-sigle` | 16pt | 16pt | verso : sigle « FENAMO RDC », gras |
| `--planche-colonnes` / `--planche-rangees` | — | **3 / 3** | nouveaux |
| `--planche-gouttiere` | 8mm | 8mm | porte les repères de coupe |
| `--ti-1`, `--ti-2`, `--ti-3` | 6 / 7,5 / 9 pt | inchangés | libellés / valeurs / nom |
| `--ti-4` | 14pt | **8pt** | N° en plaque (Barlow) |
| `--ti-denomination` | — | **7pt** | dénomination, gras (nouveau) |

`--carte-marge` (2,5 mm), `--carte-fond-perdu` (1 mm), `--a4-*` et les quatre couleurs `--imp-*` ne changent pas.

#### Carte (recto, portrait)

```
┌──────────────────────────┐ liseré du drapeau (ciel 60 %, jaune 10 %, rouge 30 %), 1,25 mm + 1 mm de fond perdu
│         ( logo )         │ logo FENAMO-RDC 10 mm, centré
│ Fédération Nationale des │ dénomination complète, 7 pt gras, centrée,
│ Associations des Motocy- │ lignes équilibrées (2 mesurées, 3 au plus)
│ clistes Taximen de la RDC│
│ ┌───────┐   ▓▓▓▓▓▓▓▓▓    │ photo 20 × 26,7 mm à gauche, QR 22 mm à droite,
│ │ photo │   ▓▓▓ QR ▓▓    │ bas alignés
│ │  3:4  │   ▓▓▓▓▓▓▓▓▓    │
│ └───────┘ Scanner pour vérifier   légende 6 pt sous le QR
│    N° [KN-E]/0000123     │ plaque : code de coordination en réserve, Barlow 8 pt
│ Nom      Héritier Mukendi│ 9 pt gras, 2 lignes au plus
│ Qualité  Conducteur      │ valeurs 7,5 pt ; libellés 6 pt gris (colonne de 4,2 em)
│ Fonction —               │
│ Antenne  Lemba           │
│ Asbl     ALEMO           │ sigle en texte ; ligne omise sans association membre
│ Province Kinshasa-Est    │
└──────────────────────────┘
```

Mesuré dans le rendu : bas du contenu à 78,8 mm (cas courant) et **82,4 mm au pire** (nom en capitales sur deux lignes), pour une limite de 83,1 mm (85,6 mm moins la zone de sécurité de 2,5 mm). Il n'y a donc **pas de place pour une ligne de plus** : ni devise, ni « Carte de membre », ni validité, ni gilet, sans retirer autre chose. La devise et l'adresse du site ont quitté le recto (point à valider).

Choix et raisons :
- **Ordre de lecture** : qui délivre (logo, dénomination), qui porte la carte (photo), comment vérifier (QR), puis le N° et les six lignes dans l'ordre de F-27. Le policier compare d'abord le visage, puis lit le N°.
- **N° en plaque** (le seul élément audacieux de la carte) : le code de coordination en blanc sur encre, puis `/0000123`, dans un cadre de 0,3 mm, comme l'autocollant vinyle des engins (`.plaque` de l'application). Le texte reste `KN-E/0000123` d'un seul tenant (deux `<span>` collés) : copie, recherche et lecteur d'écran lisent le bon identifiant. Largeur mesurée : 26,9 mm (`HK/0000231`) à 30,8 mm (`KN-E/0000123`) ; 13 caractères tiennent (environ 33 mm pour 49 mm utiles).
- **QR agrandi à 22 mm** : la colonne de droite le permet ; 0,59 mm par module se lit mieux avec un téléphone d'entrée de gamme en plein soleil.
- **Plus de logo d'association** : l'Asbl est le sigle en texte (règle d'abréviation inchangée).
- **Tailles minimales à l'impression** : 6 pt pour les libellés et la légende du QR (rien en dessous), 7 pt gras pour la dénomination, 7,5 pt pour les valeurs, 9 pt pour le nom, 13 pt pour le N°. Encre `--imp-encre` (17,5:1), libellés `--imp-doux` (7,2:1, AAA).

Règles d'affichage (inchangées, sauf le N°) :

| Information | Source | Règle |
| --- | --- | --- |
| N° | identifiant F-20 (`KN-E/0000123`) | Plaque : `carte.code` dans `.carte-imp-ident-code`, `/` + `carte.numero_suite` dans `.carte-imp-ident-suite`. Pas de carte sans identifiant (« identifiant non attribué »). |
| Nom | nom complet | Deux lignes au plus, puis ellipse ; le nom complet reste dans l'`aria-label`. |
| Qualité | `qualite` + `genre` | Libellé accordé par le service (Conducteur, Conductrice, Propriétaire, Conducteur et propriétaire, Conductrice et propriétaire). |
| Fonction, Antenne, Province | — | Une ligne, ellipse ; absente : « — » gris. |
| Asbl | association membre | Sigle seul ; sans sigle, nom abrégé par le service (22 caractères, mot entier, « … ») ; sans association : ligne omise. |

**Verso** : inchangé, le logo FENAMO-RDC seul (36 mm), centré, sans texte ni liseré (`logo-impression.webp`).

#### Planche A4 portrait, 3 × 3, 9 cartes

Page 210 × 297 mm sans marge (`@page planche`) ; trois colonnes et trois rangées de cases de 53,98 × 85,6 mm, gouttières de 8 mm, bloc centré : **marges de 16,03 mm à gauche et à droite, 12,1 mm en haut et en bas**. Repères de coupe de 0,2 mm (48 traits à 2 mm des cartes : 5 mm dans les marges, 4 mm au milieu des gouttières) : SVG `viewBox="0 0 210 297"` à reprendre tel quel de la maquette. **Les 9 cases peuvent recevoir une carte** (décision du 2026-12, plus de case « non utilisée »). Les cases que la sélection ne remplit pas sont des `.planche-libre` (« Emplacement libre »).

Recto-verso : `.planche--verso` garde `direction: rtl`. Au retournement sur le bord long, la colonne 1 passe en colonne 3 et celle du milieu ne bouge pas : chaque verso tombe derrière son recto. Chaque planche a donc toujours **9 enfants** (après le SVG) : cartes ou cases libres.

Deux modes :
- **plusieurs** (`?mode=plusieurs&m=…`, 1 à 9 membres sans doublon) : une carte par membre, dans l'ordre de la sélection ; titre « Cartes de membre », contexte « 3 cartes · 6 emplacements libres · A4 portrait, 3 × 3 », bouton « Imprimer les 3 cartes » (« Imprimer la carte » pour une seule).
- **repete** (`?mode=repete&m=<id>`, exactement un membre) : la même carte dans les 9 cases ; titre « Carte de Héritier Mukendi Kasongo », contexte « 9 exemplaires · page complète », bouton « Imprimer les 9 exemplaires ». Mêmes conditions de délivrance.

Écran étroit (zone de moins de 210 mm) : les cartes s'empilent à taille réelle, plusieurs par rangée si la place le permet, sans repères ni cases libres. Le reste de la page d'aperçu (fil, en-tête, alertes « sans photo » et « Dans la fenêtre d'impression », case « Imprimer aussi le verso », `data-ecran-seulement`) ne change pas.

#### Sélection commune de la liste des membres

La case de la première colonne sert maintenant aux **deux** actions. La colonne s'affiche si l'utilisateur a au moins un des deux droits (cartes : VN, PR, SU ; déplacement : validateurs dans leur périmètre) ; chaque bouton n'apparaît que pour qui a le droit correspondant. Classes renommées : `.choix-carte` → `.choix-membre-case`, `.choix-carte-texte` → `.choix-membre-texte`, `.selection-cartes*` → `.selection-membres*`, formulaire `#form-selection` ; en-tête de colonne : icône `list-checks`. Libellé sur téléphone : « Choisir ». La case n'est plus désactivée pour un membre non actif (on peut le déplacer) : la ligne porte `.sans-carte` (icône `ban` + « Sans carte ») dans la cellule d'état et `data-sans-carte` sur la case.

Barre `.selection-membres` (masquée à 0) : planchette 3 × 3 (cases debout, toutes utilisables), titre « n membre(s) choisi(s) », aide `#selection-aide` (`aria-live`), bouton « Voir » (icône seule sous 576 px), puis trois actions :

| Bouton | Actif si | Sinon |
| --- | --- | --- |
| « Imprimer les cartes (n/9) » (`bouton--principal`, `printer`, `name="mode" value="plusieurs"`) | 1 ≤ n ≤ 9 et tous délivrables | `aria-disabled="true"` + `title` ; raison dans l'aide |
| « Imprimer 9 exemplaires » (`copy`, `value="repete"`) | n = 1 et délivrable | inactif ; **masqué sous 992 px** quand il est inactif (la barre reste basse) |
| « Changer d'association membre (n) » (`building-2`) | 1 ≤ n ≤ 100 | à 100, les cases non cochées se désactivent |

Aide, par priorité : « Plafond atteint : 100 membres au plus par déplacement. Cartes : 9 au plus. » ; « Cartes : 1 membre choisi n'est pas actif. Retirez-le pour imprimer. » ; « Cartes : 9 au plus par page. Retirez-en 4 pour imprimer. » ; « Sa carte seule, ou 9 exemplaires sur une page A4. » (n = 1) ; « Page A4 complète : 9 cartes. » ; « Une page A4 : encore 5 emplacements libres. ». Les trois premières passent en `--alerte-fg` gras (`.est-limite`) ; la planchette prend `.est-deborde` au-delà de 9. Un bouton inactif reste focalisable (`aria-disabled`, pas `disabled`) : un appui affiche une bulle `alerte` avec la raison ; la soumission est bloquée côté client **et** refusée côté serveur (400). Puces de « Voir » : `.est-sans-carte` (bordure pointillée) pour un membre sans carte. Hauteur mesurée de la barre : 185 px à 360 px pour n ≥ 2, 237 px pour n = 1 (trois boutons) ; 137 px sur ordinateur (état sur une ligne, actions dessous). Composant Alpine : liste `[{id, nom, asso, sans_carte}]` en `sessionStorage`, plafonnée à 100, réappliquée aux cases après `htmx:afterSettle`, vidée après un déplacement réussi ou une impression.

#### Modale « Changer d'association membre » (F-24 en lot)

`modale_base.html`, POST + CSRF vers `membres-deplacer` (`/membres/deplacer/`), plein écran sur téléphone.
- Tête : « Changer d'association membre », sous-titre « 5 membres choisis ».
- « Membres à déplacer » : `.deplacer-membres` (nom, association actuelle à droite), trois lignes puis « Voir les 5 membres » (`.est-deplie`). Une fois la destination choisie, les membres qui y sont déjà passent en gris (`.est-deja`).
- « Association membre de destination » (`fieldset`) : recherche « Nom, sigle ou antenne » (`hx-get` pendant la frappe, `delay:300ms`), aide « Seules les associations membres actives de votre périmètre sont proposées. », liste `.choix.choix--associations` (une colonne, défilante ; nom, sigle s'il diffère, « Antenne · Coordination · n membres »). Aucun résultat : `.choix-vide` « Aucune association membre ne correspond. Vérifiez l'orthographe ou cherchez par antenne. »
- Résumé (`.destinataires`, `aria-live`) : « 4 membres passent à LITATSHA asbl. 1 membre y est déjà : inchangé. » puis « Chaque membre garde son état de validation et son N°. Une ligne d'historique est ajoutée pour chacun. Si un seul membre ne peut pas être déplacé, aucun ne l'est. »
- Pied : « Annuler », « Déplacer les 4 membres » (le nombre suit le résumé ; « Déplacer le membre » pour un seul).
- Erreur de champ : « Choisissez l'association membre qui reçoit les membres. » Refus du serveur (tout ou rien) : `alerte--danger` « Aucun membre n'a été déplacé. » + la cause nommée et quoi faire (ex. « Rodrigue Mbala Kiese a été supprimé depuis votre sélection. Retirez-le de la sélection, puis recommencez. ») ; la modale reste ouverte.
- Succès : modale fermée, bulle « 4 membres déplacés » / « Rattachés à LITATSHA asbl. 1 membre y était déjà. » (d'après `{deplaces, ignores}`), sélection vidée, `.zone-rafraichie` rechargée.

#### Ce que le serveur doit fournir (dict « carte »)

| Clé | Contenu | Vide |
| --- | --- | --- |
| `code` | code de coordination de l'identifiant (`KN-E`) | jamais vide (sinon pas de carte) |
| `numero_suite` | les 7 chiffres (`0000123`) | jamais vide |
| `numero` | identifiant complet (`KN-E/0000123`), pour l'`aria-label` | jamais vide |
| `nom`, `qualite`, `fonction`, `antenne`, `asbl`, `province`, `photo`, `qr_svg` | inchangés (tableau ci-dessus) | idem |

`logo_association` est **retiré**. Le QR reste produit par segno (`svg_inline(border=2, omitsize=True, dark="#121a26")`), avec le jeton seulement, jamais l'identifiant ni `pk`.

Balisage du recto (`components/_carte_imprimable.html`) :

```html
<article class="carte-imp" aria-label="Carte de membre de {{ carte.nom }}, N° {{ carte.numero }}">
  <header class="carte-imp-tete"><img class="carte-imp-logo" src="{% static 'img/logo-160.webp' %}" alt="Logo de la FENAMO-RDC"><p class="carte-imp-denomination">Fédération Nationale des Associations des Motocyclistes Taximen de la RDC</p></header>
  <div class="carte-imp-visuels">[.carte-imp-photo ou .carte-imp-photo--vide]<div class="carte-imp-qr">{{ carte.qr_svg }}<span class="carte-imp-qr-legende">Scanner pour vérifier</span></div></div>
  <p class="carte-imp-numero"><span class="carte-imp-libelle">N°</span><strong class="carte-imp-ident"><span class="carte-imp-ident-code">{{ carte.code }}</span><span class="carte-imp-ident-suite">/{{ carte.numero_suite }}</span></strong></p>
  <dl class="carte-imp-infos">[Nom (dd.carte-imp-nom, une seule ligne, taille adaptée à la longueur), Qualité, Fonction, Antenne, Asbl si rempli, Province]</dl>
</article>
```

Aucun espace ni retour à la ligne entre les deux `<span>` du N° (sinon « KN-E /0000123 »).

**Points à valider avec l'utilisateur** : devise et adresse du site retirées du recto faute de place ; « Imprimer 9 exemplaires » masqué sur téléphone quand il est inactif ; membre non actif sélectionnable (pour le déplacer) mais bloquant l'impression tant qu'il est dans la sélection ; antenne et parking des membres déplacés (inchangés, ou repris de l'association de destination ? le cahier des charges ne le dit pas) ; journalisation de l'impression ; numéro de gilet (absent de la carte).

### 8.9 Graphique du circuit de validation (tableau de bord, instructions.md)

Maquette : `maquettes/graphique-circuit.html` (panneau avec le bouton ; `?modale=modale-graphique` pour la modale ; `&periode=30j`, `&etat=vide`, `&basculer=actif`, `&tableau=ouvert`, `&theme=sombre`). Captures : `captures/graphique-*.png` (360 et 1 280 px, clair et sombre).

```
Panneau du tableau de bord                       Modale (feuille sur téléphone, 840 px dès 576 px)
┌────────────────────────────────────────────┐   ┌──────────────────────────────────────────────┐
│ Membres par étape du circuit [↗ Graphique] │   │ Évolution des membres par étape           [x]│
│ Saisi                                  109 │   │ Coordination provinciale Kinshasa-Est         │
│ ▮▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯ │   │ (30 jours)(90 jours)(12 mois)(Tout)           │
│ …                                          │   │ Un point par semaine · effectif à la fin…     │
└────────────────────────────────────────────┘   │ ┌ 300 ┬────────────────────────────────────┐ │
                                                 │ │     │ ··•·· saisi      ─▲─ validé antenne │ │ 232 px (téléphone)
                                                 │ │   0 └────────────────────────────────────┘ │ 300 px (≥ 576 px)
                                                 │ [··•·· Saisi 109] [─▲─ Validé antenne 119] … │ légende-boutons
                                                 │ « Actif » est masqué au départ : …           │
                                                 │ Voir les chiffres en tableau ⌄               │ <details>
                                                 ├──────────────────────────────────────────────┤
                                                 │                                     [Fermer] │
                                                 └──────────────────────────────────────────────┘
```

**Contrat des données** : JSON de la vue `circuit-serie` (`GET /tableau-de-bord/circuit/serie/?periode=30j|90j|12m|tout`, service `coptapp.services.serie_circuit.serie`), lu par `courbes.js` ; la maquette intercepte `fetch` et renvoie exactement cette forme.

```json
{
  "periode": "30j",
  "pas": "jour",
  "dates": ["2026-09-18", "2026-09-19", "…", "2026-10-17"],
  "series": {
    "saisi":           [118, 121, "…", 109],
    "valide_antenne":  [107, 112, "…", 119],
    "valide_province": [24, 24, "…", 18],
    "actif":           [9010, 9023, "…", 9414],
    "renvoye":         [19, 19, "…", 17]
  },
  "derniere_mise_a_jour": "2026-10-17T16:42:00+01:00"
}
```

- `dates` : ISO, du plus ancien au plus récent ; une valeur par date et par étape = effectif dans l'état **à la fin du jour** (maintenant pour aujourd'hui), entier ; `null` accepté (la courbe enjambe le trou, le tableau affiche « — »).
- `series` : les cinq états, clés `saisi`, `valide_antenne`, `valide_province`, `actif`, `renvoye` ; `courbes.js` les remet dans l'ordre du circuit avec les libellés de `LIBELLES` (« Saisi », « Validé antenne », « Validé province », « Actif », « Renvoyé », les mêmes que les barres).
- Pas : `30j` → jour (30 points) ; `90j` → tous les 7 jours jusqu'à aujourd'hui (13 points) ; `12m` → fin de chaque mois, aujourd'hui pour le mois en cours (12 points) ; `tout` → idem depuis le premier relevé. Libellés écrits par `courbes.js` (`Intl`, fr-FR) : axe « 12 oct. » ou « oct. 2026 » ; infobulle et tableau « Mardi 6 octobre 2026 », « Semaine jusqu'au 6 oct. 2026 », « Octobre 2026 (en cours) ».
- Les pas d'avant le premier relevé (toutes les étapes à zéro) sont retirés ; s'il reste moins de deux pas : « Pas encore assez d'historique », puces de période masquées.
- Période inconnue : la vue répond 400 ; `courbes.js` affiche l'alerte « Le graphique ne s'affiche pas » (même alerte si le réseau ou Chart.js manquent).
- Variante sans requête, gardée pour un autre usage : un `<script type="application/json">` (`json_script`) dans la zone, même forme, ou forme prête `{labels, titres, series: [{etat, libelle, valeurs}]}` (voir `normaliser()`).

**À intégrer** :

| Élément | Consigne |
| --- | --- |
| Bouton (`_corps.html`, en-tête du panneau `titre-repartition`, seulement dans la branche où il y a des chiffres) | `{% include "components/_bouton.html" with libelle=_("Graphique") icone="trending-up" hx_get=url_courbes modale=True etiquette=_("Graphique : évolution des membres par étape") %}` ; bouton secondaire de 44 px ; le titre (`flex: 1 1 14rem`) le pousse à droite et passe à la ligne avant lui sur téléphone. |
| Fragment de la modale (`tableau_bord/partials/_circuit_graphique.html`, vue `circuit-graphique`, GET, lecture seule : il **n'étend pas** `modale_base.html`, qui est un formulaire POST avec CSRF) | `<div class="feuille feuille--large">` ; `.feuille-tete` avec `<h2 id="modale-titre">Évolution des membres par étape<span class="sous-titre">{{ périmètre }}</span></h2>` et le bouton Fermer `data-ferme-modale` ; `.feuille-corps` contenant `{% include "components/_courbes.html" with url_serie=url_serie periode=periode %}` ; `.feuille-pied` avec un seul bouton « Fermer » (`data-ferme-modale`). |
| Changement de période | Puces radio de `_courbes.html` (pas de formulaire envoyé) : `courbes.js` redemande `url_serie?periode=…`, ignore une réponse arrivée après un nouveau choix, garde le focus sur la puce ; la phrase `.courbes-pas` (`aria-live`) annonce le nouveau pas. |
| `static/js/courbes.js` | Copie de `maquettes/courbes.js`, chargé par `base.html` après `design.js` (18 Ko, 6 Ko compressé, sans dépendance). Il monte la zone après `htmx:afterSettle` (le fragment arrive dans `#modale-contenu`), charge Chart.js une seule fois depuis `data-chartjs`, construit légende et tableau, redessine à `themechange`. |
| `app.css` | Reporter `maquettes/courbes.css` (section 5, après `.barres`). |
| Accessibilité (déjà dans la maquette, à ne pas perdre) | Focus piégé et Échap par `design.js` (modale commune), focus rendu au bouton « Graphique » ; focus initial sur la puce cochée ; `canvas role="img"` avec un résumé (période, pas, dernières valeurs) ; légende en boutons `aria-pressed` de 44 px ; tableau `<details>` avec `caption`, `th scope`, zone défilante focalisable. |
| Poids | Fragment ≈ 4 Ko ; JSON ≈ 1 Ko (30 points × 5) ; `courbes.js` 18 Ko (6 Ko compressé) ; Chart.js 199 Ko (68 Ko compressé), une fois, mis en cache : ni Chart.js ni le JSON ne sont demandés tant que le bouton « Graphique » n'est pas touché. |

**Règles de ce graphique** : « Actif » est masqué au départ quand son maximum dépasse cinq fois celui des autres étapes (sinon les quatre courbes du circuit s'écrasent sur l'axe) ; la phrase d'aide le dit, sa valeur reste lisible dans la légende et le tableau. Axe vertical toujours à partir de zéro. Un marqueur tous les k points (au plus 7 par courbe, toujours sur le dernier). Règle verticale sous le pas survolé. 4 graduations de temps sous 480 px, 8 au-delà, sans rotation.

### 8.10 Guide utilisateur selon le rôle (instructions.md, ligne 24)

Maquette : `maquettes/guide-utilisateur.html` (`?role=SU|PR|VN|VP|VA|AT|VI|ED`, AT par défaut ; `?theme=sombre`, `?q=carte`, `?sommaire=ouvert`, `#valider-un-membre`), **générée** depuis les sources du guide par `maquettes/generer_maquette_guide.py` (gabarit `guide-utilisateur.gabarit.html`) : c'est aussi le prototype du rendu serveur. Règles nouvelles : `maquettes/guide.css` (à reporter dans `app.css`, section « Guide utilisateur », jetons seulement, aucun jeton ni icône ajouté). Comportement : `maquettes/guide.js` (à copier tel quel dans `static/js/guide.js`). Simulation du rôle : `maquettes-guide.js` (ne pas intégrer). Contenu : `docs/guide/*.md` (19 sections + l'en-tête de rôle) et `static/guide/img/` (48 captures réelles et `captures.json`), décrits dans `docs/guide/LISEZMOI.md`. Captures de la maquette : `captures/guide-utilisateur-{360,1280}[-sombre].png`, `guide-utilisateur-{editeur,visiteur,super-utilisateur}-1280.png`, `guide-section-{valider-1280,saisir-360,se-reperer-360,cartes-1280-sombre}.png`, `guide-recherche-{360,1280}.png`, `guide-recherche-vide-360.png`, `guide-sommaire-ouvert-360.png`, rendu imprimé `guide-impression-agent.png` et `guide-impression-agent.pdf`.

```
Téléphone (360)                         Ordinateur (≥ 992)
┌──────────────────────────────┐        ┌───────┬────────────────────────────────────────────────┐
│ Guide utilisateur (Barlow)   │        │ menu  │ Guide utilisateur          [Imprimer le guide] │
│ [AT|Agent de terrain] ⌖Lemba │        │ …     │ [VA|Validateur d'antenne] ⌖ Antenne de Lemba   │
│ [ Imprimer le guide        ] │        │ Aide  │ Ce que vous pouvez faire (3/5) │ Votre rôle (2/5)│
│ Ce que vous pouvez faire     │        │▌Guide │ ─────────────────────────────  │ mission         │
│ ─ tâche ─ tâche ─ tâche …    │        │       │ tâche      │ tâche             │ ┆ne pouvez pas┆ │
│ Votre rôle ┆ne pouvez pas ┆  │        │       ├────────────┬───────────────────────────────────┤
├──────────────────────────────┤ collant│       │ [Chercher] │ Section (h2) + chapeau            │
│ [Chercher    ] [Sommaire v]  │        │       │ Sommaire   │ ▣1 étape  ▣2 étape                │
├──────────────────────────────┤        │       │ ▌section   │ ┌ capture ①②③ ┐  ① légende…       │
│ Section : étapes ▣1 ▣2 …     │        │       │  section   │ Attention · Astuce · Interdit     │
│ capture ①② + légende         │        │       │ (collant)  │ Retour en haut du guide           │
└──────────────────────────────┘        └───────┴────────────┴───────────────────────────────────┘
```

**Menu** (`partials/_menu.html`) : nouveau groupe « Aide » **après** « Mon compte », un seul lien pour tous les rôles : « Guide utilisateur », icône `circle-help`, `aria-current="page"` sur la page du guide. Adresse proposée : `/aide/guide/` (nom `guide-utilisateur`), GET seulement, connexion exigée, aucune écriture, aucun paramètre de rôle dans l'URL (le rôle vient du compte, jamais de la requête). Pas de lien dans la barre basse (déjà pleine).

**Structure de données recommandée (une source, pas huit guides)** : un fichier Markdown **par tâche** dans `docs/guide/` (en-tête : `titre`, `resume`, `roles`, `icone`, `mots_cles`, `fonctions`) ; les rôles qui voient la section entière sont dans `roles` ; les variantes à l'intérieur d'une section sont des blocs `:::: pour VA VP`. Le texte commun n'est écrit qu'une fois ; ajouter un rôle ou un écran = modifier un fichier. Options écartées : huit guides séparés (texte dupliqué, divergences assurées) ; un gabarit Django par section avec des `{% if %}` (le contenu se mêle au code, la FENAMO ne peut plus relire ni corriger le texte).

**Rendu serveur** (`backend-django` puis `frontend-htmx`) :

| Élément | Consigne |
| --- | --- |
| Service `coptapp/services/guide.py` | `sections_pour(user)` : lit `docs/guide/[0-9][0-9]-*.md` une fois (cache mémoire invalidé par la date de modification), garde les sections dont `roles` contient le rôle du compte (`droits.role_de(user)` ; SU par `profil.mode == 'su'`), retire les blocs `pour` des autres rôles **avant** la conversion (rien n'est envoyé au navigateur puis masqué), convertit le reste. `en_tete_pour(user)` : le bloc du rôle dans `00-votre-role.md`. Compte sans rôle : 403. |
| Convertisseur | **markdown-it-py** (MIT, Python pur) avec `html=False` (tout HTML écrit dans un `.md` est échappé), `linkify=False`, liens limités aux ancres `#…` par `validateLink` ; **mdit-py-plugins** `container` pour `attention`, `astuce`, `interdit`, `figure`, `capture`, `pour`. Deux dépendances à ajouter à `requirements.txt` (aucune extension compilée : compatible cPanel). Repli sans dépendance : le sous-ensemble est petit (`generer_maquette_guide.py` le convertit en 150 lignes, texte échappé d'abord). À choisir avec l'utilisateur. La sortie n'est marquée sûre qu'après une conversion sans HTML. |
| Tests | En-tête complet ; `roles` limité aux 8 codes ; chaque `figure` existe dans `templates/guide/figures/` ; chaque `capture` existe dans `captures.json` et a autant de légendes que de pastilles ; aucun `#` ni `##` dans un corps ; lien vers une section absente pour le rôle rendu en texte ; pour chaque rôle, la page se rend et ne contient aucun bloc d'un autre rôle (l'agent ne lit jamais « Valider pour la coordination »). |
| Gabarits | `templates/guide/guide.html` (en-tête, « Ce que vous pouvez faire », rôle, outils, sections), `guide/_section.html`, `guide/_capture.html`, `guide/figures/_circuit.html` (inclut `components/_circuit.html`), `_etats.html` (inclut `_badge_etat.html`), `_barre-basse.html`, `_planche.html`, `_piece-cochee.html`. Balisage copié de la maquette (classes `guide-*`). Textes fixes en `{% translate %}`. |
| Captures | fichiers physiquement dans `static/guide/img/` (aucune entrée `STATICFILES_DIRS`) ; `<img src="{% static 'guide/img/…' %}" width height loading="lazy" decoding="async" alt="…">` ; pastilles dans un `<svg viewBox="0 0 W H" aria-hidden="true">` superposé (`circle` et `text` positionnés par attributs : **aucun style en ligne**), rayon `max(14, W/58)` ; légende `ol.guide-legende` dans le `figcaption` ; lien « Voir l’image en grand » (indispensable sur téléphone pour une capture d'ordinateur). |

**Composants de la page** (`guide.css`) : `.guide-qui` (badge `_badge_role.html` + périmètre), `.guide-tete` (2 colonnes dès 992 px), `.guide-taches` (titres seuls, filets, 2 colonnes dès 576 px : pas de cartes), `.guide-interdit` (« Ce que vous ne pouvez pas faire avec votre rôle » : bordure tiretée, `ban`, neutre : ce n'est pas une erreur), `.guide` (outils + texte), `.guide-outils` (barre collante sous la barre haute sur téléphone ; colonne collante de 15 rem sur ordinateur), `.guide-recherche`, `.guide-sommaire` + `.guide-sommaire-bouton` (`aria-expanded`, `aria-controls`), `.guide-resultat` (`aria-live`), `.guide-section` (`id` = identifiant, `h2 tabindex="-1"`, `scroll-margin-top`), `.guide-chapeau`, `.guide-etapes` (**l'élément mémorable** : le numéro d'étape en plaque, chiffre Barlow en négatif comme le code de rôle et le numéro de gilet, relié par un filet), encadrés existants `alerte--alerte` (« Attention ») et `alerte--info` (« Astuce »), `.guide-figure`, `.guide-capture` (`--telephone` : 360 px au plus ; `--ordinateur` : pleine largeur), `.guide-pastille`, `.guide-legende` (pastilles jaunes cerclées d'encre, les mêmes que sur l'image), `.guide-aucun` (état vide de la recherche), `.guide-haut`, `.guide-imprime` (ligne d'en-tête imprimée seulement).

**Comportement** (`guide.js`, sans requête serveur) : recherche locale pendant la frappe (150 ms), insensible aux accents et à la casse, sur le texte affiché et `data-mots` (mots-clés de l'en-tête) ; une section reste si elle contient **tous** les mots ; mots surlignés (`mark`), sections et entrées du sommaire masquées ; annonce (`data-txt-aucun`, `data-txt-un`, `data-txt-plusieurs`, à traduire dans le gabarit) ; Échap vide le champ ; `?q=` le préremplit. Sommaire replié sur téléphone (Échap ou un lien le referment, focus sur le premier lien à l'ouverture) ; un lien d'ancre amène le focus sur le `h2` (défilement doux, instantané si mouvement réduit) ; section en cours repérée dans le sommaire (trait jaune, `aria-current`). « Imprimer le guide » : `window.print()`.

**Impression** : coque, outils, « Voir l’image en grand » et « Retour en haut » masqués ; toutes les sections imprimées même pendant une recherche ; ligne d'en-tête (guide, rôle, périmètre, version, adresse) ; étapes et pastilles imprimées en encre et jaune (`print-color-adjust: exact`) ; captures limitées à 150 mm (60 mm pour un téléphone) ; aucun bloc coupé entre deux pages.

**Accessibilité** : `h1` > `h2` (section) > `h3` (sous-tâche) ; ancres stables (identifiant du fichier) ; focus visible sur le titre atteint ; cibles de 44 à 48 px ; texte alternatif descriptif sur chaque capture, pastilles `aria-hidden` (la légende numérotée porte le sens) ; aucun débordement horizontal à 360 px (contrôlé par `?mesure=1`).

**Décidé** : convertisseur markdown-it-py (`html=False`) + mdit-py-plugins, voir `docs/decisions.md` (convertisseur Markdown du guide). **À trancher avec l'utilisateur** : adresse `/aide/guide/` ; écarts de l'application relevés par les captures (§ 9).

### 8.11 Pré-enregistrements : accueil des antennes, jours fériés, rendez-vous du jour (F-17, F-17b, F-20b à F-20e, décision du 2026-11-30)

Maquettes : `maquettes/antenne-accueil.html` (F-17, dans la fiche d'une antenne), `maquettes/jours-feries.html` (F-17b), `maquettes/rendez-vous-du-jour.html` (F-20d), `maquettes/rendez-vous-confirmer.html` (modale « Confirmer », formulaire F-20 prérempli), `maquettes/rendez-vous-liste-imprimable.html` (liste du jour A4). Règles : `maquettes/preinscriptions.css`, à reporter dans `app.css` comme section « 16 octies. Pré-enregistrements » (avec les deux utilitaires de fin de fichier, `.u-mt-4` et `.masque-mobile-texte`, absents d'`app.css`). Simulation : `maquettes-preinscriptions.js` (ne pas intégrer ; le menu « Autres » et `[data-imprimer]` sont à reprendre dans `fenamo.js`). Paramètres : voir `index.html`. Le site public (S-14 à S-16) est décrit dans `website/docs/design/systeme-de-design.md` § 12.

**Jetons ajoutés** à `tokens.css` (les deux copies, section « Impression : documents A4 ») : `--a4-marge`, `--ta-1` à `--ta-6` (8 à 54 pt), `--case-ecriture`, `--qr-convocation`. La liste du jour utilise `--ta-1` à `--ta-5` et `--imp-*`.

Captures (`captures/`) : `preinscriptions-antenne-accueil-{360,1280}.png`, `preinscriptions-antenne-accueil-lecture-ferme-360.png` (AT, accueil fermé), `preinscriptions-modale-accueil-{360,1280}.png`, `preinscriptions-modale-fermeture-360.png` ; `jours-feries-{360,1280}.png`, `jours-feries-modale-ajouter-360.png` ; `rendez-vous-du-jour-{360,1280}.png`, `rendez-vous-du-jour-sombre-1280.png`, `rendez-vous-du-jour-menu-1280.png`, `rendez-vous-du-jour-vide-360.png`, `rendez-vous-modale-{absent,reporter}-360.png`, `rendez-vous-modale-annuler-erreur-360.png`, `rendez-vous-modale-annuler-1280.png`, `rendez-vous-confirmer-{360,1280}.png` ; `rendez-vous-liste-1280.png`, `rendez-vous-liste-impression.png` et `.pdf` (A4, 2 pages, en-tête de tableau répété, « Page n sur N » en pied).

#### Le numéro d'ordre : `.ordre`

Le dossard du site en petit (44 px, 64 px en `.ordre--grand`) : plaque encre, chiffre Barlow, bande jaune de 4 px. Il ouvre chaque ligne du jour, la modale de confirmation et les rappels des modales. C'est le seul élément nouveau ; le reste reprend `.liste`, `.etat`, `.puce`, `.panneau`, `.definitions`, `.feuille`.

#### Fiche d'une antenne : onglet « Pré-enregistrements » (F-17)

| Zone | Contenu |
| --- | --- |
| Panneau « Accueil des pré-enregistrements » | État en `.etat` (« Ouvert » `etat--actif` ; « Fermé » `etat--supprime`, avec qui et quand, et « les N rendez-vous déjà donnés sont gardés ») ; prochaine date donnée ; `.definitions` : capacité, jours d'ouverture en `.jours` (L M M J V S D, plaques pleines = ouvert, tiretées = fermé, `aria-label` en toutes lettres), premier rendez-vous (jours ouvrables), horizon, **adresse et horaires marqués « (publics) »** (ils partent sur le site et la convocation) ; actions « Régler l'accueil » (principal), « Fermer l'accueil » ou « Ouvrir l'accueil » ; date et auteur de la dernière modification |
| Panneau « Fermetures exceptionnelles » | `.fermetures` : `.date-plaque` (jour + mois), motif, auteur, nombre de rendez-vous reprogrammés ; « Ajouter une fermeture » ; corbeille par ligne ; rappel du prochain jour férié |
| Panneau « Remplissage des 10 prochains jours ouvrables » | `.remplissage` : jour, barre (`.part-NN` existant, encre si complet, hachures si fermé), « 14 / 40 » ; total sur l'horizon ; lien vers les rendez-vous du jour. Information interne : la capacité n'est **jamais** envoyée au site |
| Agent de terrain | Même écran sans aucun bouton (`?role=at`) + `.lecture-seule` « Le validateur d'antenne règle l'accueil » |

Modales (POST + CSRF, journal F-70) :

- **Régler l'accueil** : Ouvert / Fermé en `.choix` ; capacité en `.champ-suffixe` « demandeurs » (1 à 2 000) ; si la capacité baisse, alerte jaune calculée par le serveur (« Capacité baissée de 40 à 30. Les rendez-vous déjà donnés restent à leur date… ») ; jours en `.jours-choix` (7 cases-boutons, **dimanche `disabled`**, samedi possible) ; premier rendez-vous et horizon en `.champ-suffixe` ; adresse (`textarea`) et horaires, avec l'aide « Affichée sur le site ». « Enregistrer l'accueil » → bulle « Accueil enregistré ».
- **Ajouter une fermeture** : date, motif (visible des agents seulement), alerte jaune **calculée dès la saisie de la date** (`hx-get` sur la date) : « 14 rendez-vous sont fixés ce jour-là. Ils passent au premier jour ouvert suivant, dans le même ordre… » ; « Ajouter la fermeture » → « Fermeture ajoutée » + « 14 rendez-vous du jeudi 03/12 reprogrammés à partir du vendredi 04/12. »
- **Fermer l'accueil** : conséquences (le site ne propose plus l'antenne ; rendez-vous gardés) → « Accueil fermé ». La réouverture se fait sans modale (bouton POST) → « Accueil ouvert ».

#### Jours fériés (F-17b, VN, PR, SU)

Menu « Réglages » → « Jours fériés ». Alerte info permanente tant que la liste n'est pas validée : « Liste préchargée, à faire valider par la FENAMO-RDC. » Onglets « À venir » / « Passés ». `.liste` : `.date-plaque`, nom du jour férié, jour de la semaine (« dimanche : aucun effet » quand c'est le cas), origine (« Préchargé » ou « Ajouté par … le … »), nombre de rendez-vous déjà fixés ce jour-là (toutes antennes), « Retirer ». Modale **Ajouter un jour férié** : date, nom (« tel qu'il figure dans le décret »), alerte calculée « 86 rendez-vous dans 9 antennes… » → « Jour férié ajouté » + « 86 rendez-vous reprogrammés dans 9 antennes. » Modale **Retirer** : « Les rendez-vous déjà déplacés ne reviennent pas » (`bouton--danger-plein`) → « Jour férié retiré ».

#### Rendez-vous du jour (F-20d, AT et VA de l'antenne)

Entrée de menu « Rendez-vous » (avec le nombre à accueillir) et dans la barre basse du téléphone (à la place de « Notifications » pour AT et VA). Page :

1. `.page-tete` « Rendez-vous du jour », antenne et coordination ; « Imprimer la liste du jour ».
2. `.jour-nav` : date en Barlow, jour précédent, `input type="date"`, jour suivant (sur téléphone : la date sur sa ligne, les flèches autour du champ).
3. Recherche (`hx-get`, `delay:300ms`) par code (avec ou sans espaces, casse indifférente ; anciens codes `PRE-…` acceptés), téléphone (9 chiffres ou fin du numéro) ou nom.
4. Puces-liens : À accueillir · Confirmés · Absents · Annulés · Tous (avec nombres) ; résumé « Dans l'ordre de passage », « 1 à 10 sur 38 ».
5. `.liste.rendez-vous`, triée par numéro d'ordre, **20 par page** (la maquette en montre 10) : `.ordre` + nom (lien vers le détail) + code de suivi (`K 482 915`) en `.code-pre` + qualité ; signal **`.signal-doublon`** « Doublon possible : KN-E/0000812 » (seulement pour l'agent, jamais au site) ; téléphone (`tel:`) ; « Reçues en ligne » en `.recue--oui` / `.recue--non` (Photo, Pièce) ; état ; actions.

| État | Badge | Actions |
| --- | --- | --- |
| À accueillir (`programme`) | `etat-rdv--programme` (`calendar`) | **Confirmer** (principal) + `…` (menu « Autres » : Absent, Reporter, Annuler en rouge) |
| Reprogrammé | `etat-rdv--reprogramme` (`calendar-clock`), « venu du 27/11 (fermeture) » sous le nom | idem |
| Confirmé | `etat-rdv--confirme` | lien « Fiche KN-E/0004126 » |
| Absent | `etat-rdv--absent` (`user-x`) | Reporter |
| Annulé, expiré | tirets | aucune ; motif sous le nom |

Sous 576 px, chaque ligne devient une carte (règles `.liste` existantes) : l'état passe en ligne « État » (pas dans le coin : il écrasait le nom), « Confirmer » prend la largeur, `…` à côté. Ligne traitée : texte en `--texte-doux`. États vides : « Aucun rendez-vous ce jour » (+ « Jour suivant avec des rendez-vous ») ; jour férié (`?etat=ferie`) avec son nom.

Modales :

- **Marquer absent** : rappel (`.rappel-rdv` : ordre, nom, code, date) ; « pourra demander une autre date (2 fois au plus) ; sinon expire le … » ; « Marquer absent » → « Demandeur marqué absent ». Le soir, la commande `cloturer_rendez_vous` fait la même chose pour les rendez-vous non confirmés.
- **Reporter** : `.nouvelle-date` calculée par le serveur (premier jour libre, nouveau numéro, raison : « les 01/12 et 02/12 sont complets »), consigne de dire la date de vive voix si aucun e-mail ; bouton qui porte la date (« Reporter au 03/12 ») → « Rendez-vous reporté » + « … : jeudi 03/12, n° 15. »
- **Annuler** : motif **obligatoire** (`<select>` : Déjà membre, Pré-enregistrement en double, À la demande du demandeur, Pièces fausses ou d'une autre personne, Autre motif) + précision facultative ; erreur « Choisissez un motif : il est gardé dans le journal. » ; « le demandeur voit « Annulé » sans le motif » ; `bouton--danger-plein` « Annuler le pré-enregistrement » → « Pré-enregistrement annulé ». Pour éviter l'ambiguïté avec l'action, le bouton de fermeture de ces modales s'appelle **« Retour »**, jamais « Annuler ».
- **Confirmer et créer la fiche membre** (`feuille--large`, plein écran sur téléphone) : rappel (`.ordre--grand`, heure de réception en ligne, code, date) ; **alerte doublon** jaune si l'empreinte correspond à un membre (nom, naissance, « même téléphone », identifiant en lien vers la fiche, antenne, et la conduite à tenir : annuler avec « Déjà membre ») ; **Identité** « à vérifier sur la pièce d'identité » : nom, postnom, prénom, date de naissance préremplis et modifiables, ligne « Nom sur la fiche : Mukendi Kasongo Héritier · 24 caractères sur 50 » (concaténation dans `Membre.nom`, 50 caractères), sexe, téléphone, qualité (Conducteur / Propriétaire, cases) ; **Rattachement** : antenne fixe, association membre préremplie, parking choisi dans la liste de l'antenne, avec sous chaque champ `.donnee-site` « Écrit en ligne : « rond point ngaba » » (le texte libre du demandeur n'est jamais recopié tel quel) ; **Pièces** (F-22) : `.piece-recue` pour la photo reçue (vignette, « Reçue en ligne · 286 Ko · métadonnées retirées », Agrandir, Reprendre), la pièce d'identité (reçue ou « Pas envoyée en ligne » + Photographier), le jeton de résidence, le numéro de permis (motard) ; case « J'ai vu les originaux… » ; alerte info « L'identifiant est attribué à l'enregistrement… état « saisi » ». Focus initial sur « Nom » (`autofocus`), pas sur le lien de l'alerte. « Créer la fiche membre » → bulle « Fiche membre créée » + « KN-E/0004127 · Mukendi Kasongo Héritier, état « saisi ». » ; la ligne passe à « Confirmé » avec le lien vers la fiche. Erreur de doublon F-20 au serveur : la modale reste ouverte, alerte rouge en tête.

#### Liste du jour imprimable

Page `…/rendez-vous/<date>/imprimer/` dans la coque (masquée à l'impression), `@page liste-jour` A4 portrait, marges 12 × 10 mm, « Page n sur N » en pied (boîte de marge, Chrome ≥ 131 ; ailleurs le pied HTML suffit). En-tête : logo 14 mm, « Rendez-vous du jour », antenne et coordination, date en Barlow et nombre de rendez-vous. Tableau (en-tête répété sur chaque page, lignes insécables) : N°, code, NOM Postnom Prénom + qualité, téléphone, reçu en ligne, cases **Arrivé** et **Confirmé**, Observations (« Doublon possible : voir l'écran », « Absent », « Annulé », « Reprogrammé du 27/11 »). Pied : imprimée le … par …, « Document interne : données personnelles, à détruire en fin de journée ». Toute la journée, sans pagination de l'écran.

#### Points à faire valider

- Un **report fait au bureau** compte-t-il dans les 2 reports du demandeur ? (maquette : non.)
- Retirer un jour férié ne ramène pas les rendez-vous déjà déplacés (maquette) ; une fermeture d'antenne retirée non plus.
- Nom de l'onglet de la fiche antenne (« Pré-enregistrements ») et place de « Jours fériés » dans un groupe « Réglages ».
- Liste des jours fériés préchargés (dates du calendrier légal, à faire valider par la FENAMO) ; samedis ouverts par antenne.
- Autocritique : corrigé à la vérification visuelle : noms écrasés sur trois lignes par l'état dans le coin des cartes (état passé en ligne) ; téléphone et pièces coupés sur deux lignes à 1 280 px ; « Confirmer » et « Autres » empilés ; jours d'ouverture sur deux lignes dans la modale à 360 px (grille de 7) ; intitulé de menu sur deux lignes (« Rendez-vous ») ; bouton de l'état vide qui débordait à 360 px ; jour de la semaine répété dans les jours fériés. **Ornement retiré** : le bloc de quatre compteurs du jour (Prévus, Confirmés…), qui répétait les nombres des puces. Ce qui peut encore faire « modèle » : la succession de trois panneaux blancs de la fiche antenne ; acceptable, chacun a une action différente.

## 9. Autocritique après captures

- Corrigé à la vérification visuelle : fond du menu interrompu sur les pages longues ; marque coupée en deux lignes dans la barre haute à 360 px ; icône de contexte isolée sur sa ligne ; pagination repliée à 360 px ; formulaire de modale étiré sur toute la hauteur ; focus initial de la modale sur « Fermer » au lieu du premier champ ; en-tête de tableau collant qui masquait la première ligne ; QR code qui chevauchait le texte de la carte ; cellules à deux valeurs mal alignées en mode carte.
- Ornement retiré : le liseré tricolore de la page de connexion.
- Ce qui peut encore faire « modèle » : la succession de panneaux blancs de même rayon sur la fiche membre. Acceptable parce qu'ils portent des titres d'action différents et pas d'ombre ; à surveiller quand la fiche engin et la fiche association membre s'ajouteront.
- Écran Utilisateurs : la première version à 7 colonnes (rôle, périmètre, « nommé par » et état séparés) débordait à 1 280 px (menu de 264 px) et coupait les actions ; ramenée à 4 colonnes (état sous le nom, nomination regroupée). Corrigé aussi : le texte `.lecteur` d'un en-tête de tableau sortait du défilement (`.liste-enveloppe` est maintenant `position: relative`). Ornements retirés : les jauges de l'onglet « Mandats à traiter » (toutes pleines, elles n'apprenaient rien) et la bulle « Membre nommé » qui masquait le mot de passe à 360 px.
- Verrouillage (F-07) : corrigé à la vérification visuelle : heures coupées en fin de ligne (« 07 h » / « 40 ») : espaces insécables dans les heures, y compris dans les gabarits (`date:"H"` + `&nbsp;h&nbsp;` + `date:"i"`) ; libellé « Déverrouiller l'application » qui sortait du pied de modale à 360 px (règle générale : les boutons du pied passent à la ligne) ; alerte des conséquences trop longue qui repoussait le champ obligatoire sous le pli à 360 px (phrases raccourcies) ; champ en erreur hors de vue. Ornements retirés : icônes des boutons de pied de modale (les autres modales n'en ont pas) ; case « Je confirme… » envisagée puis écartée (la modale est déjà la confirmation, l'alerte rouge dit les conséquences). Choix : pas de rayures « chantier » pour l'état verrouillé (cliché) ; la bande du gilet reste hors de la coque.
- Communication et site public (F-40, F-67, F-62) : corrigé à la vérification visuelle : « Rechercher » coupé dans la barre haute à 360 px une fois le mégaphone ajouté (espacement resserré sous 400 px) ; titres coupés par des traits d'union automatiques (« ou-verture ») ; deux-points seuls en début de ligne ; tuiles de ciblage sur trois colonnes qui coupaient « Une coordination » (une colonne) ; libellé « Publier le communiqué » sur deux lignes à 360 px ; classe `.a-traiter` déjà prise par le bandeau du tableau de bord (renommée `.ligne--a-traiter`) ; adresses e-mail qui débordaient des cartes. Ornements retirés : l'avatar mégaphone répété sur chaque communiqué, la ligne d'auteur de la liste, l'icône du bouton « Publier ».
- Cartes de membre (F-27) : corrigé à la vérification visuelle : bande blanche de 5 mm entre le corps et le pied de la carte (photo portée à 20 mm, QR à 19 mm) ; libellé « Imprimer les cartes (3/8) » sur deux lignes à 360 px (« Vider » déplacé dans la liste dépliée) ; message « page complète » sur quatre lignes à 360 px (raccourci) ; liste des choisis qui couvrait la moitié de l'écran à 1 280 px (repliée derrière « Voir » partout) ; guillemet fermant seul en début de ligne (insécables). Ornements retirés : le liseré du drapeau et le filet vertical du verso (de l'encre sans utilité), puis tout le contenu du verso sauf le logo (consigne du président, 2026-10-17). Le nom long d'une association (« Association des motocyclistes de Kampemba asbl ») est coupé à deux lignes : préférer le sigle.
- Graphique du circuit (§ 8.9) : corrigé à la vérification visuelle : les quatre courbes du circuit écrasées sur l'axe par « Actif » (9 414 contre 18 à 119) : « Actif » masqué au départ, et dit ; puce « Tout » renvoyée seule sur une deuxième ligne à 360 px (puces en grille de quatre colonnes sous 576 px) ; focus initial sur la mauvaise puce quand la période venait de l'adresse. Écartés : deux axes verticaux (lecture trompeuse des croisements), échelle logarithmique (illisible pour un validateur), légende du canevas (ni clavier ni lecteur d'écran). Ornement retiré : le reflet animé du bloc de chargement (un aplat suffit, le chargement n'a lieu qu'une fois).
- Points ouverts : format exact du numéro d'engin (F-31) ; délai à partir duquel une attente passe en rouge (5 jours dans les maquettes). La photo sur la page de vérification est conforme au cahier des charges du site (données affichées : photo, nom, identifiant, qualité, association membre, coordination, antenne, parking, état, validité).
- Guide utilisateur (§ 8.10) : corrigé à la vérification visuelle : titres répétés avec leur résumé dans « Ce que vous pouvez faire » et dans le sommaire (l'en-tête ne garde que les titres ; le résumé devient le chapeau de la section) ; indication du champ de recherche coupée à 360 px (« Chercher ») ; message « 0 sections » remplacé par « Aucune section ne parle de… » ; captures prises pendant un défilement doux ou rognées en coordonnées de fenêtre (défilement instantané, rognage en coordonnées du document) ; pastille rabattue sur la barre du bas quand la zone était sous le pli (le script refuse désormais une zone hors de l'image) ; noms des comptes de démonstration différents de leur fiche membre (alignés, sur la copie). Ornement retiré : la figure « planche » de la section des cartes, remplacée par la capture réelle de l'aperçu. Écarts de l'application relevés par les captures (à traiter par `frontend-htmx` ou `backend-django`, le guide ne promet rien de plus que l'écran) : « Ajouter une association » n'apparaît que pour SU, PR et VN (`peut_ecrire_referentiel`) alors que la matrice donne « C » au validateur d'antenne et que `peut_creer_association` l'autorise côté serveur ; dans la modale « Ajouter un membre », les noms longs d'association débordent à 360 px ; « Définir un mot de passe mobile » ne s'affiche qu'avec `peut_creer_membre` (PR, AT) ; libellés bruts dans le formulaire d'ajout d'un membre (« Fiche id », « Lieux naissance ») ; la barre basse propose « Membres » à l'éditeur, qui n'y a pas accès.
