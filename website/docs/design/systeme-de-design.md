# Système de design FENAMO-RDC — site public

Référence de `frontend-htmx` et `site-web` pour le site `fenamordc.cd` : appliquer ce qui est écrit ici, sans réinventer. Le site partage les **jetons** de l'application web (couleurs, polices, espacements, rayons, ombres, durées) ; il a sa propre feuille de style et son propre registre : grand public, plus éditorial et plus chaleureux que le back-office.

| Élément | Emplacement |
| --- | --- |
| Jetons partagés (copie exacte de `webapp/static/css/tokens.css`) | `static/css/tokens.css` |
| Feuille unique du site (base, en-tête, composants, pages, mouvement) | `static/css/site.css` |
| Comportements (menu, langue, thème, chiffres, carte, visionneuse, copie, compteur, carte Google à la demande) | `static/js/site.js` |
| Thème avant affichage (même fichier que l'application, clé `fn-theme`) | `static/js/theme.js` |
| Polices `woff2` + licences OFL (copies de l'application) | `static/fonts/` |
| Logo, favicon (copies de l'application), sprite d'icônes Lucide + licence ISC | `static/img/` |
| Maquettes statiques (chargent les vrais fichiers ci-dessus) | `docs/design/maquettes/` (ouvrir `index.html`) |
| Captures 360 px et 1280 px, clair et sombre | `docs/design/captures/` |
| Contrôle des copies (jetons et polices identiques, pas de couleur en dur, sprite complet) | `tests/test_design_jetons.py` |

Ouvrir les maquettes : depuis `website/`, `python -m http.server 8079`, puis `http://localhost:8079/docs/design/maquettes/`. Paramètres : `?theme=sombre`, `?menu=ouvert`, `?langue=ouverte`, `?langue=ln` (article non traduit), `?etat=recherche|vide` (actualités), `?etat=erreur|envoye` (contact), `?visionneuse=1` (galerie), `?code=500` (erreur), `?cas=panne` (service suspendu), `#coord-HK` (coordinations). Lot 3 : § 11.

---

## 1. Plan

### 1.1 Couleurs : celles de l'application, autrement dosées

| Nom (jeton) | Hex clair | Usage sur le site |
| --- | --- | --- |
| Encre `--encre` | `#121a26` | Texte ; **aplat de l'accroche et du pied de page** (le registre « nuit, phares, bande réfléchissante ») ; bouton principal. |
| Papier `--papier` / `--fond` | `#f4f2ed` | Fond de toutes les pages, le carton de la carte de membre. Les formulaires et l'encadré d'adhésion sont blancs (`--surface`). |
| Ciel `--ciel` | `#0a62b0` | Liens ; échelle de la carte des coordinations. |
| Jaune `--jaune` | `#f2c200` | La bande du gilet ; le repère sous la rubrique en cours ; le bouton « Vérifier » **sur aplat encre seulement** (10,4:1) ; halo de focus. Jamais du texte sur fond clair. |
| Rouge `--rouge` | `#bf1230` | Erreurs de formulaire. |
| Vert `--vert` | `#0f6e3d` | Coches des conditions, message envoyé. |

Les couleurs exactes du drapeau (`--drapeau-*`) restent réservées aux objets officiels : sur le site, seulement le liseré du **code de coordination en plaque** (`.plaque-code`), qui est le même objet que l'autocollant de l'engin.

**Jetons ajoutés pour le site** (dans le fichier partagé, sans effet sur l'application) :

| Jeton | Valeur | Rôle |
| --- | --- | --- |
| `--t-8` | 42 → 80 px (fluide) | Accroche de l'accueil, titres des pages d'erreur (Barlow) |
| `--interligne-lecture`, `--mesure` | 1,6 ; 66 caractères | Articles et pages institutionnelles |
| `--sur-encre-fort`, `--sur-encre-doux`, `--sur-encre-trait` | `#f4f2ed` (15,6:1), `#b4bfcc` (9,4:1), filet à 18 % | Texte et filets posés sur l'aplat encre |
| `--bande-gilet` | dégradé à bords nets jaune / argent `--gilet-reflet` / jaune (30 / 40 / 30 %) | La bande réfléchissante |
| `--gilet-une`, `--gilet-pied` | 28 px, 12 px | Hauteurs de la bande (accroche, pied) |
| `--echelle-1` à `--echelle-3` | `#e3eef8`, `#9cc8ee`, `#0a62b0` (sombre : `#14324f`, `#2b6299`, `#7cbcf5`) | Carte des coordinations par effectif |

### 1.2 Typographie

Mêmes fichiers que l'application (47 Ko) : **Atkinson Hyperlegible Next** 400 et 700 pour tout le texte (lisible en plein soleil, I/l/1 et 0/O distincts), **Barlow Condensed** 600 pour les titres de page, les chiffres, les codes et les identifiants. Sur le site, Barlow prend plus de place : accroche (`--t-8`), titres de page et d'article (`--t-7`), devise du pied, nom des rubriques dans le menu du téléphone.

Échelle : `--t-1` 13 · `--t-2` 14 · `--t-3` **16** (texte, champs) · `--t-4` 18 (texte des articles dès 768 px, intertitres courts) · `--t-5` 22 · `--t-6` 28→36 · `--t-7` 38→52 · `--t-8` 42→80.

### 1.3 Espacements, rayons, ombres

Jetons de l'application, sans ajout : espacements `--e-1` (4 px) à `--e-9` (64 px) ; sections du site séparées par `--e-8` (48 px) et un filet. Rayons : `--r-plaque` (types d'article, codes, portraits, vignettes de galerie), `--r-champ` (boutons, champs, puces), `--r-panneau` (photos, formulaire, encadré). **Aucune ombre sur les blocs de page** : seuls le sélecteur de langue (`--o-2`) flotte.

### 1.4 Mise en page

Téléphone (360 px) d'abord : une colonne, l'action de la page pleine largeur, menu plein écran.

```
┌──────────────────────────────┐
│ (logo) FENAMO-RDC [Vérifier] ☰│ en-tête collant 56 px, sur papier
├──────────────────────────────┤
│▓▓▓▓▓▓▓▓▓▓ aplat encre ▓▓▓▓▓▓▓│
│ Chaque conducteur identifié,     │ accroche Barlow 42 px
│ chaque engin numéroté.       │
│ [ MBR0004127 ou 00147 KN-E ] │ vérification immédiate
│ [        Vérifier (jaune)  ] │
│══════════════════════════════│ bande du gilet, bord à bord
│ 54 182 │ 39 267              │ tableau d'affichage (2 × 2)
│ 412    │ 27                  │
│ Actualités : une, puis lignes│ vignette 104 px à gauche
│ ┌ Adhésion (cadre encre) ┐   │
│ Application (téléphone)      │
│══════════════════════════════│ bande du gilet (12 px)
│▓ Unité, Discipline et Progrès│ pied encre
└──────────────────────────────┘
```

Ordinateur (dès 1 100 px pour le menu complet, contenu limité à 1 120 px) :

```
┌──────────────────────────────────────────────────────────────┐
│ (logo) FENAMO-RDC   La FENAMO-RDC  Associations…  Actualités  │
│                     Application mobile  Contact  ◍FR▾ [Vérifier]
├──────────────────────────────────────────────────────────────┤
│▓ Accroche (7/12) + vérification     │ photo 4:5 (5/12)      ▓│
│══════════════════════════════════════════════════════════════│
│ chiffres sur 4 colonnes, filets                                │
│ une : photo 7/12 + titre Barlow 5/12 ; 3 articles en dessous   │
└──────────────────────────────────────────────────────────────┘
Pages intérieures : fil d'Ariane, titre Barlow (--t-7), chapô, sous-navigation
de la rubrique ; lecture en 1 colonne de 66 caractères + colonne de 300 px.
```

Rubriques (5) : **La FENAMO-RDC** (présentation, comité exécutif, coordinations, documents), **Associations membres** (annuaire, adhésion, suivi, paiement : lot 3, § 11), **Actualités** (actualités et communiqués, galerie), **Application mobile**, **Contact**. Le regroupement suit le § 4.1 du cahier des charges ; le schéma « plan du site » du cahier (contenu intégré non lisible dans le Markdown) est à confirmer.

---

## 2. Contre-relecture : ce qui faisait « site institutionnel modèle »

| Réflexe générique | Remplacé par | Pourquoi |
| --- | --- | --- |
| Grande photo plein écran sous un voile sombre, titre centré, deux boutons | Aplat encre, titre aligné à gauche, **la vérification comme action de l'accroche**, photo à côté (ordinateur) et absente sur téléphone | La police et les clients viennent d'abord vérifier ; une photo plein écran coûte 200 Ko en 3G et nuit à la lecture. |
| Trois « cartes de services » avec icône dans un cercle | Supprimées ; l'adhésion est un encadré avec la liste concrète des pièces (art. 9) | Les cartes de services disent des généralités ; la liste dit quoi préparer. |
| Chiffres avec icônes et compteurs dans des cartes | Tableau d'affichage en Barlow, filets, date de mise à jour | Repris de l'application : le chiffre est l'image. |
| Actualités en cartes ombrées identiques | Une à la une, puis une liste ; sur téléphone, vignette carrée à gauche sans résumé | Moins de hauteur et d'octets ; hiérarchie visible. |
| Badges de catégorie en pilules colorées | Plaque (rayon 4 px) : « Actualité » au trait, « Communiqué » en négatif avec un porte-voix | Un communiqué engage la fédération : il se distingue sans couleur. |
| Carrousel de logos de partenaires | Liste de noms dans le pied | Aucun logo fourni ; un carrousel bouge sans raison. |
| Carte de la RDC décorative, dessinée approximativement | **Carte schématique en cases** (une par coordination, son code en Barlow, couleur selon l'effectif) | Exacte par construction, lisible à 360 px, 3 Ko ; elle reprend l'autocollant (code de coordination). |
| Pied de page sombre à quatre colonnes avec rayures tricolores | Pied encre, **devise en grand**, bande du gilet en bordure haute | La devise est demandée dans le pied par le cahier (§ 2) ; le drapeau reste aux objets officiels. |
| Logos de réseaux sociaux | Libellés en clair (« Facebook », « WhatsApp ») | Lucide n'a plus d'icônes de marques ; un libellé est plus lisible et plus léger. |
| Apparition des blocs au défilement, bouton « retour en haut » | Aucun | Tic d'interface ; gêne sur un téléphone lent. |
| Sous-titre long à côté du logo (« Fédération nationale des… ») | **Retiré** à la vérification visuelle | Il passait sur trois lignes et serrait le menu. Le nom complet est dans l'accroche et le pied. |

**L'élément audacieux, un seul : la bande réfléchissante du gilet.** Jaune, argent, jaune, à bords nets, elle traverse l'écran d'un bord à l'autre sous l'accroche (et se déroule une fois), borde le haut du pied de page sur toutes les pages, et ouvre les pages d'erreur. C'est ce qu'on voit d'un conducteur FENAMO-RDC la nuit, dans les phares. Tout le reste est sobre.

---

## 3. Jetons partagés : règle de maintenance

- **Une seule source** : `webapp/static/css/tokens.css`. Le site en a une copie octet pour octet ; les polices aussi.
- Procédure : modifier le fichier de l'application, puis `cp webapp/static/css/tokens.css website/static/css/tokens.css` (et `cp webapp/static/fonts/*.woff2 website/static/fonts/` si les polices changent). `pytest website/tests/test_design_jetons.py` échoue tant que les copies diffèrent (test sauté si `webapp/` est absent, par exemple sur le serveur du site).
- Un jeton propre au site va **quand même** dans le fichier partagé (section « Site public ») : il n'a pas d'effet sur l'application.
- Aucune couleur, taille de texte, durée ou ombre en dur dans `site.css` (le test refuse tout `#hex`, `rgb()` ou nom de couleur). Les attributs `style="…"` des maquettes n'utilisent que des jetons ; dans les gabarits, les remplacer par une classe (`.pile`, `.rangee`, `.meta` ou une classe ajoutée à `site.css`).
- Thème sombre : `data-theme="sombre"` sur `<html>`, posé par `theme.js` avant l'affichage (choix dans `localStorage`, clé `fn-theme`, commune aux deux sites ; sinon préférence du système). Bascule : tout élément `[data-theme-basculer]` (bouton du pied, entrée du menu du téléphone). L'accroche et le pied restent sur encre dans les deux thèmes.

---

## 4. Composants (classes de `site.css`)

| Composant | Classes | Variantes, règles |
| --- | --- | --- |
| En-tête | `.site-tete`, `.site-tete-rangee`, `.site-marque`, `.site-marque-nom`, `.site-nav` | Collant. Menu complet dès 1 100 px, rubrique en cours : `aria-current="page"` (bande jaune de 4 px dessous). En dessous : bouton `[data-menu-site]` (`.masque-large`). Le bouton **« Vérifier »** est toujours visible (`.bouton--principal.bouton--verifier`). |
| Menu du téléphone | `.menu-site`, `.menu-rubrique`, `.menu-site-titre`, `.menu-site-pied` | Plein écran sous l'en-tête ; rubriques en Barlow, sous-pages en dessous ; langues à plat ; « Espace des utilisateurs » ; thème. Focus gardé, Échap ferme, focus rendu au bouton. Sans JavaScript, le pied de page sert de plan du site. |
| Sélecteur de langue (S-11) | `.langue`, `.langue-bouton`, `.langue-liste`, `.langue-choix`, `.langue-code`, `.langue-nom`, `.langue-fr`, `.langue--plat` | Visible seulement si au moins deux langues sont actives (F-64). Chaque langue **dans sa propre langue** (`lang`, `hreflang`) : Français, Lingála, Kiswahili, Cilubà (tshiluba), Kikongo ; nom français en petit dessous ; code en plaque ; langue courante : plaque en négatif + coche + `aria-current`. Flottant dans l'en-tête (ordinateur), à plat dans le menu (téléphone). |
| Boutons | `.bouton`, `--principal`, `--jaune`, `--sur-encre`, `--discret`, `--grand`, `--bloc`, `--bloc-mobile`, `.boutons`, `.roue` | Une action principale par zone. `--jaune` et `--sur-encre` **seulement sur aplat encre**. Pas de flèche ajoutée. Chargement : `aria-busy="true"` ou `.htmx-request` affiche `.roue`. |
| Champs | `.champ`, `.champ-libelle`, `.facultatif`, `.champ-aide`, `.champ-saisie`, `.champ--erreur`, `.champ-erreur`, `.champ-piege`, `.compte-caracteres` | 48 px de haut, 16 px. Erreur : bordure rouge de 2 px + message sous le champ (`aria-describedby`, `aria-invalid`). « (facultatif) » plutôt qu'un astérisque. Champ piège anti-robots : `.champ-piege` + `aria-hidden` + `tabindex="-1"`. |
| Accroche | `.une`, `.une-grille`, `.une-sur`, `.une-titre`, `.une-chapo`, `.une-photo`, `.verif-rapide`, `.verif-rapide-ligne`, `.verif-rapide-aide` | Accueil seulement. Le formulaire envoie vers la vérification (S-03, lot 3) en GET. Saisie en Barlow (comme le numéro imprimé). |
| Bande du gilet | `.gilet`, `--deroule`, `--pied`, `--fin` | Toujours décorative (`aria-hidden="true"`). Trois emplois seulement : sous l'accroche, en haut du pied, en haut des pages d'erreur. Jamais dans le contenu. |
| Chiffres clés (S-09) | `.affichage`, `.chiffre`, `.chiffre-valeur[data-compteur]`, `.chiffre-libelle`, `.affichage-source` | 4 chiffres au plus ; toujours la date (« Chiffres au JJ/MM/AAAA »). La valeur finale est écrite dans le HTML (lue sans JavaScript) ; `data-compteur` la fait monter une fois à l'apparition. |
| En-tête de page | `.page-tete`, `.fil`, `.page-titre`, `.chapo`, `.sous-nav` | Fil d'Ariane en `<ol>` ; sous-navigation de la rubrique avec `aria-current="page"`. |
| Sections | `.section`, `--calme`, `.section-tete`, `.section-titre`, `.section-lien`, `.grille-2`, `.grille-lecture`, `.enveloppe` | `.grille-lecture` : texte 66 caractères + colonne de 300 px (ordinateur). |
| Articles (S-01, S-02) | `.une-article`, `.articles`, `.articles--3`, `.article`, `.article-titre`, `.article-resume`, `.article-meta`, `.type`, `.type--communique`, `.liste-articles` | Sous 576 px, `.articles` passe en lignes (vignette carrée, sans résumé). |
| Recherche et filtres | `.outils-liste`, `.recherche`, `.puces`, `.puce` (+ `.nombre`), `.resultat-resume`, `.zone-rafraichie` | Recherche pendant la frappe : `hx-get` + `hx-trigger="input changed delay:300ms, search"` + `hx-target="#resultats"` + `hx-push-url="true"`. Puces = liens (`aria-current`). Mots trouvés en `<mark>`. |
| Article | `.article-tete`, `.article-figure`, `.texte-long`, `.mention-langue`, `.partage` | Corps nettoyé côté serveur (liste blanche). `.mention-langue` si l'article n'existe pas dans la langue choisie. Partage (S-08) : WhatsApp, Facebook, X en liens de partage, « Copier le lien » (`[data-copier-lien]`, libellé `[data-libelle]` → « Lien copié »). |
| Photos | `.photo`, `--4x5`, `--1x1`, `--3x2`, `--carre`, `.photo-vide`, `.photo-initiales`, `.legende`, `.duree` | Image réelle : `<img loading="lazy" decoding="async" width height alt>` WebP dans `.photo`. Sans image : `.photo-vide` (icône + ce qu'il faut photographier) ; portrait sans photo : `.photo-initiales`. Jamais d'image de démonstration. |
| Adhésion, application | `.appel`, `.coches`, `.etapes-liste`, `.appli`, `.telephone` (+ `-ecran`, `-haut`, `-corps`, `-carte`), `.fiche-technique`, `.qr-telecharger` | `.etapes-liste` seulement pour une vraie suite d'étapes. Le téléphone est dessiné en HTML (aucune capture d'écran à fournir). Le QR de téléchargement n'apparaît que sur ordinateur. |
| Organisation, comité | `.echelons`, `.echelon`, `.dirigeants`, `.dirigeant`, `.dirigeant--tete`, `.mandat`, `.jalons`, `.encart`, `.devise-grande`, `.encart-faits` | Le président en tête sur toute la largeur ; les autres dans l'ordre fixé par les éditeurs (F-63). |
| Coordinations | `.coord-grille`, `.coord-carte`, `.carte-tuiles`, `.tuile`, `.tuile--0..3`, `.legende-carte`, `.coords-tete`, `.coords`, `.coord`, `.coord-nom`, `.coord-effectif`, `.coord-detail`, `.antennes`, `.plaque-code` | Voir § 6. |
| Documents (S-10) | `.documents`, `.document`, `.document-icone`, `.document-titre`, `.groupe-titre` | Type, taille, pages, date, nombre de téléchargements. Bouton « Télécharger » avec `aria-label` complet (« Télécharger la charte (PDF, 3,4 Mo) »). |
| Galerie | `.galerie`, `.galerie-element`, `--video`, `.album-tete`, `.visionneuse` (+ `-haut`, `-image`, `-bas`) | Vignettes `<button data-visionneuse data-legende>` ; la visionneuse (dialogue, focus gardé, Échap, flèches) est incluse une fois dans la page. Vidéo : lien YouTube ou Facebook transformé en lecteur seulement au clic. |
| Contact (S-07) | `.coordonnees`, `.coordonnee`, `.carte-lieu` (+ `[data-carte-charger]`), `.formulaire`, `.formulaire-pied`, `.accuse` | La carte Google Maps ne se charge qu'au clic (« Afficher la carte ») : 3G et vie privée ; l'adresse de l'iframe (clé restreinte) est posée par le gabarit dans `data-carte-charger`. Après envoi : `.accuse` avec la référence en `.ident`. |
| Alertes, vide, pages | `.alerte--info/alerte/danger/succes`, `.alerte-titre`, `.vide`, `.pages`, `.pages-numeros`, `.pages-position` | Numéros de page dès 768 px ; « Page 1 sur 8 » en dessous. |
| Mode dégradé (S-12) | `.bandeau-ferme`, `.message-su`, `.message-su-auteur`, `.verif-suspendue` | Voir § 6. |
| Erreurs | `.erreur`, `.erreur-code`, `.erreur-aide` | 404, 500 ; 400 et 403 sur le même modèle. |
| Pied | `.site-pied`, `.pied-devise`, `.pied-colonnes`, `.pied-titre`, `.pied-liste`, `.pied-adresse`, `.partenaires`, `.pied-bas`, `.pied-theme` | Devise (art. 5), siège (art. 3), liens, réseaux, partenaires (saisis par les éditeurs, F-61), mentions, confidentialité, « Espace des utilisateurs » (`app.fenamordc.cd`), thème. |

---

## 5. Mouvement (sobre)

Durées des jetons ; `prefers-reduced-motion: reduce` met tout à zéro (jetons + règle générale de `site.css`). Rien n'apparaît bloc par bloc au défilement.

| Interaction | Comportement | Déclencheur |
| --- | --- | --- |
| Bande du gilet | Se déroule de gauche à droite, une fois (700 ms, après 150 ms) | `.gilet--deroule` |
| Chiffres clés | Montent de 0 à la valeur à leur apparition, une fois (700 ms) | `[data-compteur]` |
| Menu du téléphone | Glisse de 8 px et apparaît (200 ms) ; se retire plus vite (120 ms) | `[data-menu-site]` |
| Sélecteur de langue | Se déroule depuis le bouton (200 ms) | `[data-langue]` |
| Carte des coordinations | La case passe en encre ; la ligne s'ouvre et défile jusqu'à elle | clic sur `.tuile`, ou `#coord-XX` dans l'adresse |
| Erreur de champ | Le message tremble une fois (3 px) | `.champ-erreur` |
| Recherche | Les anciens résultats pâlissent pendant la requête | `.zone-rafraichie` + `.htmx-request` |
| Appui | Bouton enfoncé de 1 px | `:active` |

---

## 6. Écrans clés : ce qu'il faut intégrer

### 6.1 Socle (`templates/base.html`)

1. Dans `<head>` : `theme.js` (sans `defer`), préchargement de `atkinson-hyperlegible-next-400.woff2` et `barlow-condensed-600.woff2`, puis `tokens.css`, puis `site.css` ; `<meta name="theme-color" content="#f4f2ed">`, `<meta name="color-scheme" content="light dark">`. Garder les balises SEO actuelles (titre, description, canonical, hreflang, Open Graph, `noindex`).
2. En fin de `<body>` : `site.js` en `defer` ; HTMX seulement sur les pages qui en ont besoin (actualités, annuaire, formulaires) ; Alpine.js n'est pas nécessaire aux pages de ce lot.
3. Structure : `a.aller-contenu` → `header.site-tete` → `div.menu-site#menu-site[hidden]` → (`div.bandeau-ferme` seulement si la plateforme est fermée, F-07) → `main#contenu[tabindex=-1]` → `footer.site-pied`. Copier l'en-tête, le menu et le pied de n'importe quelle maquette (identiques partout).
4. `base.html` actuel : remplacer les classes `.entete` / `.pied` provisoires par cette structure. **Attention, test du lot 1** : `test_lot1_selecteur_visible_seulement_si_plusieurs_langues` vérifie qu'aucun `<nav` n'est présent avec une seule langue ; or la navigation principale est un `<nav class="site-nav">`. Le test doit cibler le sélecteur (par exemple `data-langue` ou `aria-label="Langue"`) : à faire adapter par `testeur`, sans retirer le `<nav>` principal. Les autres attentes du lot 1 (devise dans la page, `<html lang>`, hreflang) sont respectées par les maquettes.
5. Langues : les liens du sélecteur viennent de `language_links` (déjà fourni par le processeur de contexte) ; ajouter le nom de chaque langue dans sa langue et son code.
6. Ne pas intégrer `maquettes.js` ni `maquettes-theme.js` (simulation des états).

### 6.2 Pages

| Page (adresse) | Maquette | Données (API) | Points d'intégration |
| --- | --- | --- | --- |
| Accueil `/` | `accueil.html` | statistiques, articles (4 derniers), config | Formulaire de l'accroche en GET vers `/verifier/`. Chiffres : valeur réelle dans le HTML + `data-compteur` ; date des statistiques. Photo de l'accroche : WebP 4:5, `fetchpriority="high"`, seulement dès 992 px (`<picture>` ou `.une-photo`). Bloc adhésion : montant lu dans la config (F-66). |
| La FENAMO-RDC `/a-propos/` | `a-propos.html` | aucune (texte fixe traduit) | **Objectifs (art. 7), catégories de membres (art. 8) et historique : reprendre le texte exact de la charte** ; ceux des maquettes sont des résumés indicatifs. |
| Comité `/organisation/comite/` | `comite.html` | comité, statistiques | Échelons avec les nombres réels (coordinations, antennes, parkings). Dirigeants dans l'ordre des éditeurs ; fonctions de la liste de l'art. 19 (celles des maquettes sont à vérifier). |
| Coordinations `/organisation/coordinations/` | `coordinations.html` | coordinations, statistiques | Voir § 6.3. |
| Documents `/documents/` | `documents.html` | config (fichiers) | Compteur de téléchargements (S-10) : le lien passe par une vue du site qui compte puis redirige. |
| Application `/application/` | `application.html` | config (version, taille, date, APK) | Mode d'emploi en `.etapes-liste` ; QR de l'adresse de téléchargement généré côté serveur (SVG). |
| Actualités `/actualites/` | `actualites.html` | articles | Fragment `#resultats` (liste + pagination) pour HTMX ; état vide ; puces = `?type=`. |
| Article `/actualites/<slug>/` | `actualite.html` | articles | Open Graph avec l'image de l'article (S-08) ; `.mention-langue` quand la traduction manque (S-01). |
| Galerie `/galerie/` | `galerie.html` | galerie | Albums par activité ; vignettes 1:1 WebP 320 px en `loading="lazy"` ; image agrandie 1 280 px chargée seulement à l'ouverture (`data-src`). |
| Contact `/contact/` | `contact.html` | config ; dépôt contact | POST + CSRF + champ piège ; erreurs à côté des champs ; accusé avec la référence ; carte Google à la demande. |
| Mentions `/mentions-legales/`, `/confidentialite/` | `mentions-legales.html` | aucune | Deux adresses, même gabarit (ancre `#confidentialite`) ou deux pages ; texte à valider par la FENAMO (§ 10.3). |
| Erreurs 404, 500 | `erreur.html` | **aucune** | La 500 est autonome : pas d'appel à l'API, pas de processeur de contexte qui l'appelle (en-tête et pied avec des valeurs fixes). |

### 6.3 Coordinations

- Carte : SVG `viewBox="-4 -4 312 436"`, une case de 56 × 56 par coordination à la position (colonne × 62, ligne × 62) donnée dans le tableau ci-dessous ; chaque case est un `<a class="tuile tuile--N" href="#coord-CODE" aria-label="Nom, n membres actifs">` contenant `<rect rx="4">` et `<text>` (code). Classe selon les membres actifs : `0` aucun (bordure tiretée), `1` moins de 1 000, `2` de 1 000 à 5 000, `3` plus de 5 000 (seuils à ajuster quand les effectifs réels seront connus).
- Liste : une ligne `<details class="coord" id="coord-CODE">` par coordination, dans l'ordre de l'annexe C ; `summary` = code en `.plaque-code`, nom, nombre d'antennes, membres actifs ; détail = membres actifs, engins, antennes et effectif par antenne. Sans JavaScript, `:target` met la ligne en évidence.
- Positions (colonne, ligne) : NU (2,0) BU (3,0) HU (4,0) · SU (1,1) MO (2,1) TS (3,1) IT (4,1) · EQ (1,2) TP (2,2) MN (3,2) NK (4,2) · MD (1,3) SA (2,3) LO (3,3) SK (4,3) · KN-O (0,4) KN-E (1,4) KL (2,4) KO (3,4) TG (4,4) · KOC (0,5) KW (1,5) KA (2,5) KC (3,5) HL (4,5) · LW (3,6) HK (4,6). Ces positions sont des données de présentation : les garder dans un dictionnaire du site (pas dans l'API).

### 6.4 Mode dégradé et service suspendu (S-12)

Maquette `service-suspendu.html` (vérification), deux cas :

- **Application verrouillée (F-07)** : alerte `.alerte--alerte` « Vérification suspendue » + message du super-utilisateur reçu dans le corps de la réponse 503 de l'API, affiché en `.message-su` (texte échappé, retours à la ligne gardés, jamais `|safe`) avec « Message de la FENAMO-RDC · date » ; champ et bouton désactivés ; conseil pour le contrôle en attendant. Le reste du site reste en ligne. Même traitement pour les formulaires de contact et d'adhésion (alerte à la place du bouton d'envoi).
- **API injoignable (délai de 5 s dépassé)** : aucun bandeau : les pages sont servies en silence depuis la dernière copie (journal : « Copie servie »). Seul le verrou F-07 affiche `.bandeau-ferme` (« Plateforme momentanément fermée. ») ; vérification et formulaires : « Service momentanément indisponible » + bouton « Réessayer ».

---

## 7. Écriture

- Phrases courtes, verbes actifs, casse de phrase, pas de point d'exclamation, pas de tutoiement. Un bouton dit ce qu'il fait ; l'accusé reprend le verbe : « Envoyer le message » → « Message envoyé » ; « Copier le lien » → « Lien copié ».
- Une erreur dit quoi faire : « Saisissez un téléphone (+243 et 9 chiffres) ou une adresse e-mail. »
- Vocabulaire de la charte : association membre, engin (moto ou tricycle), coordination provinciale, antenne, parking. Jamais « structure », jamais « ville », jamais l'ancien nom du projet.
- **Typographie française** : espace insécable avant `: ; ? !` et à l'intérieur des guillemets « » ; heures « 14 h 00 » avec insécables. Dans les gabarits, écrire `&nbsp;` dans les chaînes à traduire, ou appliquer un filtre aux textes venant de l'API. Sans cela, un deux-points passe en début de ligne dans les titres (constaté sur les maquettes, corrigé).
- **« FENAMO-RDC » ne se coupe jamais** au trait d'union : éviter les libellés courts où le sigle tombe en fin de ligne (pied, boutons), ou l'entourer de `<span class="insecable">`.
- Formats : `+243 812 345 678`, `JJ/MM/AAAA`, milliers avec espace fine insécable (`54 182`), montants « 50 000 FC ».

---

## 8. Accessibilité et performance (mesurées sur les maquettes)

- Contrastes : texte 15,6:1 sur papier ; texte secondaire 6,4:1 ; liens 5,5:1 ; texte sur aplat encre 15,6:1 et 9,4:1 (doux) ; bouton jaune sur encre 10,4:1 ; légendes des emplacements de photo 5,9:1 ; codes de la carte : encre sur `--echelle-1` 14,9:1, sur `--echelle-2` 9,9:1, blanc sur `--echelle-3` 6,2:1 (sombre : 11,4:1, 5,5:1, 8,6:1) ; alerte 6,6:1.
- Focus : anneau de 2 px + halo jaune de 5 px ; sur aplat encre, l'anneau passe en papier. Lien « Aller au contenu ». Focus gardé dans le menu du téléphone et la visionneuse, rendu au déclencheur.
- Cibles : 44 px minimum (liens du pied, de l'aide d'erreur, du sommaire et des pages compris), 48 px pour les champs et boutons principaux.
- 360 px : aucun débordement horizontal sur les 14 maquettes capturées, aucun libellé coupé (contrôle automatique à chaque capture).
- Poids de l'accueil (maquette) : HTML 21 Ko (5 Ko compressé) + `tokens.css` 9 Ko + `site.css` 56 Ko (10 Ko compressé) + `site.js` 13 Ko + sprite 11 Ko + logo 10 Ko + favicon 9 Ko + polices 47 Ko ≈ **176 Ko** sans photos. Budget photos pour rester sous 600 Ko : accroche 4:5 ≤ 80 Ko (ordinateur seulement), une ≤ 60 Ko, vignettes ≤ 25 Ko. Avec ces photos et HTMX (51 Ko) : ≈ 450 Ko.
- Lingala : les lettres ɛ et ɔ ne sont pas dans le sous-ensemble latin des polices ; elles s'affichent avec la police du système. Prévoir un sous-ensemble « latin étendu » d'Atkinson Hyperlegible Next le jour où le lingala est activé.

---

## 9. Autocritique après captures

- Corrigé à la vérification visuelle : quatre grands emplacements de photo empilés sur téléphone (passés en lignes avec vignette) ; initiales qui débordaient dans le téléphone dessiné ; pied de page très long sur téléphone (deux colonnes de liens) ; sous-titre du logo sur trois lignes (retiré) ; deux classes bleues de la carte presque identiques (échelle `--echelle-*` ajoutée) ; ligne ouverte collée au repère jaune ; « membres actifs » répété qui serrait les noms longs (en-tête de colonne) ; deux-points en début de ligne dans un titre (insécables) ; « FENAMO-RDC » coupé au trait d'union dans le pied ; légende répétée sous chaque vignette de galerie ; photo d'article de 630 px de haut sur ordinateur (limitée à 52 rem) ; portraits du comité trop grands (6 colonnes) ; champ de vérification invisible en thème sombre ; icône de panneau absente du sprite.
- Ornement retiré : sous-titre long à côté du logo. Envisagé puis écarté : rayures « chantier » pour le service suspendu, carte de la RDC en contours.
- Ce qui peut encore faire « modèle » : la succession de sections séparées par un filet, de même rythme, sur l'accueil. Acceptable tant que chaque section a un objet différent (chiffres, actualités, adhésion, application) ; ne pas en ajouter une cinquième.

## 10. Points à trancher avec la FENAMO-RDC

- Textes exacts de la charte : objectifs (art. 7), catégories de membres (art. 8), organes (art. 13), fonctions du comité (art. 19).
- Regroupement des cinq rubriques (schéma « plan du site » du cahier non lisible dans le Markdown).
- Seuils de couleur de la carte des coordinations ; carte schématique en cases acceptée à la place d'une carte en contours (le cahier dit « carte de la RDC avec les 27 coordinations ») ?
- Photos réelles (accroche, actualités, dirigeants), avec accord de publication ; nom de l'hébergeur pour les mentions ; durées de conservation.
- Toutes les données des maquettes sont fictives (noms, effectifs, articles, téléphones, frais de 50 000 FC).
- Lot 3 : opérateurs mobile money acceptés par FlexPaie ; « suspendu » de S-03 affiché « Carte non valide » ; place de l'antenne dans le circuit d'une demande (F-12b la cite, le circuit de l'application passe de « saisi » à la coordination).

---

## 11. Lot 3 : fonctions publiques (S-02 annuaire, S-03 vérification, S-04 adhésion, S-05 suivi, S-06 paiement)

Maquettes : `verifier.html`, `associations.html`, `association.html`, `adhesion.html`, `suivi.html`, `paiement.html` (en-tête, menu et pied identiques aux autres pages). Les liens provisoires `index.html#lot-suivant` de toutes les maquettes pointent maintenant vers ces pages ; le bouton « Vérifier » de l'en-tête et le formulaire de l'accroche mènent à `verifier.html`. Règles CSS : `site.css` § 21 (jetons seulement, aucun jeton ajouté). Icônes ajoutées au sprite : `upload`, `wallet`, `loader-circle`, `rotate-ccw` (Lucide 1.55, copiées du sprite de l'application). Captures : `captures/verifier-*.png`, `associations-*.png`, `association-*.png`, `adhesion-*.png`, `suivi-*.png`, `paiement-*.png` (360 px, et 1280 px pour les écrans principaux).

Simulation des états (`maquettes.js`, à ne pas intégrer) : nouvel attribut `data-demo-si="cle=a|b autre="` (visible si chaque paramètre a l'une des valeurs ; valeur vide = paramètre absent). Paramètres : voir `index.html`.

### 11.1 Composants ajoutés

| Composant | Classes | Règles |
| --- | --- | --- |
| Bloc étroit | `.colonne`, `.colonne--large` | 40 rem : formulaires et résultats d'une seule colonne. |
| Tuiles de choix | `.choix` (fieldset), `.choix-coche`, `.choix-sous` | Radios de 56 px (opérateur mobile money). Même nom et même rendu que dans l'application. |
| Case longue | `.case`, `.case--cadre` | Case de 24 px ; cadre pour l'acceptation de la charte (bordure rouge de 2 px en erreur, via `.champ--erreur`). |
| Saisie de numéro | `.champ-saisie--numero`, `.champ-prefixe` | Barlow, majuscules (identifiant MBR, numéro d'engin, référence ADH-) ; `+243` en préfixe. |
| Lignes de champs | `.ligne-champs`, `.groupe-champs` | Deux champs côte à côte dès 576 px ; intertitre de groupe. |
| Référence | `.reference`, `.reference-valeur` | Grande plaque Barlow + « Copier la référence » (`data-copier-lien="ADH-…"` et `data-copier-fait="Référence copiée"`, déjà gérés par `site.js`). |
| Plaque d'engin | `.plaque-engin`, `-numero`, `-code` | Numéro + code de coordination en négatif + liseré du drapeau : le même objet que l'autocollant et que `.plaque` de l'application. |
| Verdict | `.verif-page`, `.verdict` (`--actif`, `--renouveler`, `--non-valide`, `--inconnu`), `.verdict-mot`, `.verdict-detail` | Le verdict est le `<h1>` de la page de résultat (§ 11.2). |
| Fiche vérifiée | `.verif-fiche` (`--engin` sans photo), `.verif-nom`, `.verif-donnees`, `.verif-heure`, `.verif-suite`, `.verif-saisie`, `.verif-exemples`, `.verif-limite` | Vignette 3:4 (WebP ≤ 8 Ko ; `.photo-initiales` sinon). |
| Captcha | `.captcha`, `.captcha-ligne`, `.captcha-image` | Image générée par le site (aucun service extérieur), bouton « Autre image ». |
| Progression | `.progression` (`li.fait`, `li[aria-current="step"]`), `.progression-position`, `.etape-titre`, `.etape-pied`, `.sauvegarde` | Trois barres : encre = faite, jaune = en cours ; « Étape 2 sur 3 » au-dessus. |
| Pièces jointes | `.pieces`, `.piece`, `.piece-titre`, `.piece-aide`, `.depot-fichier`, `.fichier` (`--envoye`, `--erreur`), `.fichier-type`, `.fichier-nom`, `.fichier-etat`, `.progres` (`--fait`), `.total-pieces` | `<progress>` natif par fichier et pour le total. Sous 576 px, le bouton du fichier passe sous le nom. |
| Récapitulatif | `.recap`, `.recap-groupe` | « Modifier » par groupe ramène à l'étape. |
| Circuit public | `.circuit` (`fait`, `courant`, `renvoi`, `.quand`), `.suivi-etat`, `.suivi-motif` | Même objet que `.circuit` de l'application, en trois étapes. |
| Paiement | `.facture` (`.facture-total`), `.facture-source`, `.attente`, `.attente-tete`, `.attente-roue`, `.attente-delai` | Montants en Barlow, insécables (`50&nbsp;000&nbsp;FC`) ; la roue est figée si le mouvement est réduit. |
| Annuaire | `.filtres-annuaire`, `.annuaire`, `.association`, `.association-nom`, `.association-meta`, `.association-lieu`, `.qualite`, `.logo-asso` (`--grand`), `.logo-asso-sigle`, `.fiche-asso-tete`, `.donnees` | Ligne entière cliquable (lien étiré). Sans logo : le sigle en Barlow, jamais une image de démonstration. Qualités au trait, toutes identiques. |

### 11.2 Vérification (S-03) : `/verifier/` et `/v/<jeton>/`

- **Page légère** (mesurée sur la maquette) : HTML 5,7 Ko compressé + `site.css` 14,7 Ko compressé + jetons, `site.js`, sprite, logo et polices ≈ **90 Ko transférés** (< 150 Ko). Aucune image hors vignette. Pas de HTMX : formulaire GET ordinaire. `noindex`.
- **Verdict d'abord**, en `<h1>` pleine largeur, lisible sans la couleur (mot + icône) :

| Cas (API) | Classe | Icône | Mot | Ce qui suit |
| --- | --- | --- | --- | --- |
| Membre actif, carte valide | `verdict--actif` | `circle-check` | Carte valide | Fiche : vignette, nom, identifiant, qualité, association membre, coordination (`.plaque-code`), antenne, parking, validité |
| Membre à renouveler | `verdict--renouveler` (jaune, texte encre) | `clock` | À renouveler | Même fiche + où renouveler |
| Non valide (perdue, suspendue, supprimée) | `verdict--non-valide` | `circle-x` | Carte non valide | **Seulement** le numéro vérifié (§ 10.2) |
| Inconnu | `verdict--inconnu` (tirets) | `search-x` | Numéro inconnu | Format attendu + champ prérempli à corriger |
| Engin | `verdict--actif` (ou `--renouveler`) | `circle-check` | Engin identifié | `.plaque-engin`, type, marque, couleur, plaque, propriétaire, conducteur rattaché, validité |

- Le cahier écrit « suspendu » : affiché « Carte non valide », sans détail (§ 10.2). Une fiche de membre **n'affiche pas ses engins** (non listés au § 10.2) ; un engin se vérifie par son numéro.
- **Heure de consultation** (`.verif-heure`) sous chaque résultat : « Consulté le JJ/MM/AAAA à HH h MM », « Heure de Kinshasa » (la RDC a deux fuseaux ; le serveur affiche celui de Kinshasa). « à HH h MM » en `.insecable`.
- **AAA** : `.verif-page` remplace `--texte-doux` par `--texte` et les liens par du texte souligné ; verdicts blanc sur vert 7,9:1, blanc sur rouge 7,9:1, encre sur jaune 11:1 ; en sombre, encre sur couleur claire (≥ 9:1).
- **Limite** (20 par heure et par IP) : alerte jaune « 20 vérifications en une heure » + `.captcha` en POST + CSRF ; le numéro saisi est gardé.
- **Scanner le QR code (S-13)** : décodage dans le navigateur, image jamais envoyée ni conservée, puis navigation vers `/v/<jeton>/`. Écran de saisie : « Scanner le QR code » (principal), « Choisir une photo ou une capture » (secondaire, principal si pas de caméra), ligne de confidentialité, puis la saisie du numéro (bouton « Vérifier » secondaire). Vue caméra plein écran sur aplat encre, cadre aux coins jaune gilet, conseil contre le reflet du soleil, conseil « Trop sombre », Lampe, Annuler. Messages : refus de caméra, QR illisible, « QR code non reconnu par la FENAMO-RDC » (contenu jamais affiché), caméra indisponible ; texte encre (AAA), la couleur reste au filet et à l'icône. Contrat des `data-qr-*` et règles de lecture : commentaire en tête de `maquettes/verifier.html` ; styles `.qr-*` dans son `<style>`, à reporter dans `site.css` § 21. Captures : `verifier-camera-*.png`, `verifier-camera-sombre-360`, `-camera-refusee-`, `-illisible-`, `-etranger-` (clair et sombre), `-sans-camera-360.png`.
- **API injoignable** : « Service momentanément indisponible », champ désactivé, « Réessayer », jamais de résultat ancien. **Verrou F-07** : `service-suspendu.html`. **Mode exemple** : bandeau d'exemple + « Vérification pas encore ouverte », champ désactivé.

### 11.3 Adhésion (S-04) : `/adhesion/`

- Conditions de l'art. 9 et frais (F-66) dans la colonne de droite (`.encart`, `.facture`) ; sur téléphone, sous le formulaire.
- **Trois étapes** dans un seul `.formulaire` (fragment remplacé par HTMX, `hx-post` par étape, saisie gardée en session) : 1 L'association (identité, F92 ou arrêté, ville et adresse du siège ; coordination puis antenne, liste des antennes rechargée par `hx-get` ; responsable, téléphone +243, e-mail) ; 2 Les pièces ; 3 L'envoi (récapitulatif, case de la charte, champ piège). « Continuer », puis « Envoyer la demande » ; « Retour » discret à gauche.
- **Pièces** : PDF, JPG ou PNG ; **5 Mo par fichier, 12 Mo au total** (aide écrite, contrôlée côté serveur, type réel). Chaque fichier part dès qu'il est choisi (`hx-post`, `hx-encoding="multipart/form-data"`, l'événement `htmx:xhr:progress` met à jour le `<progress>`). États : envoyé (« Remplacer »), en cours (« Annuler »), connexion coupée (« Reprendre », `?reseau=coupe`), refusé (message qui dit quoi faire). « Continuer » attend la fin des envois. Preuve de paiement facultative.
- **Erreurs** : alerte en tête + message sous le champ. F92 déjà enregistré : « Ce numéro est déjà enregistré par une association membre. Vérifiez-le sur le récépissé ; si votre association est déjà membre, contactez votre coordination. » Charte : « Cochez la case : la demande ne part pas sans l'accord de la charte. »
- **Envoyée** : « Demande envoyée », référence `ADH-` + 10 caractères en `.reference` avec « Copier la référence », la suite en `.etapes-liste`, « Payer les frais : 50 000 FC » **seulement si F-65 est actif**, « Suivre ma demande ».
- **Mode exemple** (et verrou) : « Formulaire indisponible » + e-mail et téléphone, comme le contact.

### 11.4 Suivi (S-05) : `/adhesion/suivi/`

Formulaire (référence + e-mail, POST + CSRF + champ piège, `noindex`). Résultat en `.suivi-etat` : nom de l'association, référence, `.circuit` **Reçue → Coordination → Comité national** (circuit `saisi → valide_province → actif` de l'application). Correspondance : `saisi` = « En vérification à la coordination » ; `valide_province` = « En décision au comité national » ; `actif` = « Demande acceptée » (lien vers la fiche de l'annuaire) ; `renvoye` = « Demande à compléter » + motif en `.suivi-motif` (texte du validateur, échappé, `white-space: pre-line`) + « Que faire ? ». Aucune donnée interne (nom du validateur, notes). Introuvable : alerte qui rappelle le format (sans 0, O, 1 ni I). Frais : payés (date, montant) ou lien « Payer en ligne » si F-65 est actif.

### 11.5 Paiement (S-06) : `/adhesion/paiement/`

- Formulaire : référence de la demande (nom de l'association en aide une fois reconnue), opérateur en `.choix` (M-Pesa, Orange Money, Airtel Money, Afrimoney : **à confirmer avec FlexPaie**), numéro +243, « Payer 50 000 FC » (montant lu dans l'API, F-66). Phrase de sécurité : la FENAMO-RDC ne demande jamais le code secret.
- **Attente** : `.attente` (`aria-live="polite"`), trois consignes, heure d'expiration, rafraîchissement `hx-get` toutes les 10 s **et** bouton « Actualiser » (la page marche sans JavaScript). Le résultat vient de l'application (confirmation FlexPaie reçue par elle), jamais du navigateur.
- **Réussi** : « Paiement reçu », référence `PAY-…` en `.reference`, transaction de l'opérateur. **Échoué** : « Paiement non abouti », « Aucun montant n'a été débité », « Réessayer le paiement ». **Inactif** (F-65 désactivé) : la page n'est pas proposée ; son adresse affiche « Paiement en ligne fermé » + payer à la coordination. **Mode exemple** : « Formulaire indisponible ».

### 11.6 Annuaire (S-02) : `/associations/` et `/associations/<sigle>/`

Recherche pendant la frappe (`hx-get`, `delay:300ms`, `hx-push-url`) ; coordination en `<select>` (envoi au changement) ; qualité (art. 8) en puces-liens avec effectifs. Liste `.annuaire` : sigle ou logo, nom (`<h2>`), sigle, F92 ou arrêté, qualité, coordination (`.plaque-code` + nom). 20 par page, `.pages`. État vide qui dit quoi faire. Fiche : `.fiche-asso-tete`, `.donnees` (sigle, F92, qualité, coordination, **siège : ville seulement**), membres actifs en `.chiffre-valeur` daté, « Vérifier la carte d'un membre ». Ni contact, ni nom de responsable.

### 11.7 Autocritique du lot 3

- Corrigé à la vérification visuelle : noms de fichiers coupés lettre à lettre à côté du bouton (bouton passé dessous sur téléphone) ; icône d'état seule sur sa ligne ; « à 10 h 42 » séparé de la date ; sigles longs coupés dans la case du logo ; « Page 1 sur 21 » sur trois lignes (bouton masqué retiré sur téléphone, règle générale) ; roue d'attente pleine ; double filet sous « Montant » ; montants coupés entre les milliers (insécables) ; « F92 F92/18.204 » répété.
- Ornement retiré : qualité « Fondateur » en négatif (hiérarchie inutile entre associations membres).
- Ce qui peut encore faire « modèle » : l'encart de droite des frais se répète sur l'adhésion et le paiement ; acceptable, c'est la même information.

---

## 12. Pré-enregistrement des demandeurs de carte (S-14, S-15, S-16, décision du 2026-11-30)

Maquettes : `preinscription.html` (formulaire, états, rendez-vous obtenu), `preinscription-convocation.html` (aperçu de la convocation A4), `preinscription-formulaire.html` (formulaire papier A4), `preinscription-suivi.html` (suivi). Règles : `maquettes/preinscription.css`, à reporter **tel quel** dans `site.css` comme section « 22. Pré-enregistrement » (jetons seulement). Simulation : `maquettes-preinscription.js` (ne pas intégrer, sauf la règle `[data-imprimer]` → `window.print()`, à ajouter dans `site.js`). Paramètres : voir `index.html`.

Captures (`captures/`) : `preinscription-360`, `-1280`, `-sombre-360`, `-erreur-360` (avec photo refusée), `-envoi-360`, `-complet-360`, `-doublon-360`, `-antenne-fermee-360`, `-sans-antenne-360` (photo non réduite), `-indisponible-360`, `-rendez-vous-360`, `-rendez-vous-1280`, `-rendez-vous-sombre-360` ; impression A4 `preinscription-convocation-impression.png` et `.pdf`, `preinscription-formulaire-impression.png` et `.pdf` (une page chacun), `preinscription-convocation-1280`, `preinscription-formulaire-360` ; suivi `preinscription-suivi-360`, `-programme-360`, `-programme-1280`, `-programme-sombre-360`, `-annuler-360`, `-nouvelle-date-360`, `-reprogramme-360`, `-confirme-360`, `-absent-360`, `-absent-sans-report-360`, `-annule-360`, `-expire-360`, `-introuvable-360`.

### 12.1 Jetons, icônes et corrections générales

- **Jetons ajoutés** dans `tokens.css` (copie identique dans les deux projets), section « Impression : documents A4 » : `--a4-marge` (14 mm), `--ta-1` à `--ta-6` (8, 10, 12, 16, 26, 54 pt), `--case-ecriture` (6,5 mm, une lettre manuscrite), `--qr-convocation` (30 mm). Couleurs d'impression : `--imp-*` (inchangées).
- **Icônes ajoutées au sprite du site** (copiées de l'application, Lucide) : `printer`, `calendar-clock`, `ban`, `user-x`.
- **Deux défauts de `site.css` corrigés** (bloc 22.0, à reporter aussi, ils touchent toutes les pages) : sous 576 px, deux champs d'une `.ligne-champs` cumulaient le `gap` et la marge `.champ + .champ` (40 px au lieu de 20, visible aussi sur l'adhésion) ; `.choix` annulait les utilitaires `.espace-haut-*`.

### 12.2 L'élément fort : le dossard

Le numéro d'ordre est imprimé comme le **numéro d'un gilet** : plaque encre, chiffre Barlow géant (`--t-8` à l'écran, `--ta-6` sur papier), bande jaune de 6 px en tête (`.dossard`). C'est ce que le demandeur retient (« jeudi, numéro 14 ») et ce que l'agent appelle au bureau ; le même objet existe en petit dans l'application (`.ordre`). Fond encre fixe dans les deux thèmes (filet en sombre). Tout le reste reprend les composants existants.

### 12.3 Formulaire `/preinscription/` (S-14)

Un seul écran, une colonne (40 rem) ; encart à droite sur ordinateur (« Comment ça se passe » en `.etapes-liste` de 3 étapes réelles, pièces à apporter, liens vers le formulaire papier et le suivi), sous le formulaire sur téléphone ; l'encart disparaît après l'envoi.

Groupes (`.groupe-champs`), dans cet ordre :

1. **Où vous présenter** : coordination provinciale (`<select>` ; une coordination sans antenne ouverte est `disabled` avec « · aucune antenne ouverte »), puis antenne (rechargée par `hx-get` au changement ; seules les antennes ouvertes de l'API). Sous l'antenne, `.prochaine-date` (`aria-live="polite"`) : « Prochaine date possible », la date en Barlow, adresse et horaires du bureau en `.meta`. Avant le choix : `.prochaine-date--attente`.
2. **Identité** : nom, postnom (côte à côte dès 576 px), prénom, date de naissance (texte `inputmode="numeric"` JJ/MM/AAAA : un sélecteur de date oblige à faire défiler des dizaines d'années sur un petit téléphone), sexe en `.choix`. Le cahier dit « genre » : libellé « Sexe », comme le formulaire F-20.
3. **Pour vous joindre** : téléphone en `.champ-prefixe` +243 (« Il vous sera demandé pour suivre le rendez-vous »), e-mail facultatif (« Aucun SMS n'est envoyé »).
4. **Votre activité** : qualité en `.choix` à 3 tuiles (Motard, Propriétaire, Les deux), association membre facultative (`<select>` filtré par l'antenne, première option « Je ne sais pas, ou aucune »), parking en texte libre facultatif.
5. **Photo et pièce d'identité (facultatif)** : deux `.ajout`. Avant le choix : `.depot-fichier` (« Photographier ou choisir la pièce », attribut `capture`). Après : `.compression`.

| État | Classe | Ce qui s'affiche |
| --- | --- | --- |
| Réduction en cours | `.compression--en-cours` | roue `loader-circle`, « Réduction de la photo… », taille d'origine, « Annuler » |
| Réduite | `.compression--fait` | vignette 3:4, nom tronqué (ellipse), « Photo réduite, prête à partir », **Avant 3,8 Mo · Après 286 Ko**, « Remplacer », « Retirer » |
| Non réduite (navigateur incapable, fichier ≤ 2 Mo) | `.compression--brut` | « Ce navigateur ne sait pas réduire la photo. Elle partira telle quelle : l'envoi sera plus long. » |
| Refusée | `.compression--erreur` | message qui dit quoi faire (format, plus de 2 Mo non réductible) + « Choisir une autre photo » |

   Phrase de confiance au-dessus : la photo est réduite sur le téléphone, sa date et sa position sont retirées (vrai : le ré-encodage par `canvas` ne garde pas l'EXIF). Sous les ajouts : « À envoyer avec le formulaire : 286 Ko ». « Obtenir un rendez-vous » attend la fin des réductions.
6. **Envoi** : consentement en `.case--cadre` (lien vers `/confidentialite/`), captcha (`.captcha-ligne`, comme S-03), champ piège `site_web`, horodatage `ouvert_le` caché, bouton « Obtenir un rendez-vous ».

**Envoi en 3G** (`?etat=envoi`) : bouton `aria-busy` « Envoi en cours » (icône `svg.ic.roue`) + `<progress>` du corps envoyé (`htmx:xhr:progress` ou `xhr.upload.onprogress`) : « 412 Ko sur 598 Ko. Ne fermez pas la page : en 3G, comptez une demi-minute. »

**Réponses refusées** (alerte en tête, `role="alert"` ; saisie **et photos réduites gardées** dans la page) :

| API | Alerte |
| --- | --- |
| 400 | « 4 champs à corriger » + message sous chaque champ (`aria-invalid`, `aria-describedby`) ; âge : « Il faut avoir 18 ans révolus. Vérifiez l'année : 12/04/2010 donne 16 ans. » |
| 403 `preinscription_fermee` | « L'antenne de Lemba ne reçoit plus de pré-enregistrements » : choisir une autre antenne ou passer au bureau |
| 409 `complet` | « Plus de date libre à Lemba » (60 jours) + une antenne voisine et sa `prochaine_date` (lue dans la liste des antennes, jamais une capacité) |
| 409 `doublon` | « Un pré-enregistrement est déjà en cours » + « Suivre mon pré-enregistrement » ; code perdu : passer au bureau avec la pièce d'identité |
| 429 | « 3 pré-enregistrements envoyés aujourd'hui depuis cette connexion » |
| Mode exemple, verrou F-07, API injoignable | `?cas=exemple`, `verrou`, `panne` : alerte à la place du formulaire (même règle que l'adhésion, S-12) |

**Rendez-vous obtenu** (201, `?etat=programme`) : alerte succès « Pré-enregistrement reçu » (focus), `.rdv` (date en Barlow + `.dossard`), code en `.reference` + « Copier le code » (`data-copier-lien`, « Code copié »), `.code-garde` (le code ne s'affichera plus), boutons « Imprimer la convocation » (principal, `data-imprimer`) et « Suivre mon rendez-vous », adresse et horaires du bureau, pièces à apporter en `.coches`, rappel « Ce n'est pas encore une carte de membre ». Aucune donnée personnelle n'est réaffichée à l'écran.

**Poids mesuré** (maquette, qui contient tous les états) : HTML 9,3 Ko compressé + `site.css` 15,4 + `tokens.css` 4,7 + règles du lot 3,7 + `site.js` 4,6 + sprite 3,4 + logo 10,2 + favicon 9,2 + 3 polices 47,1 ≈ **108 Ko** transférés, hors captcha. Budget du script de réduction : 6 Ko au plus, sans bibliothèque, soit moins de 120 Ko au total.

### 12.4 Convocation et formulaire papier (S-15)

- **Convocation** : la feuille `article.feuille-a4` est incluse **dans le fragment de succès**, dans `div.imprime-seulement` (enfant direct de `<main>`), cachée à l'écran ; à l'impression, elle seule sort (`@page` A4 portrait, marge 0 ; la feuille porte sa marge de 14 mm). Elle est remplie avec les données qui viennent d'être envoyées (jamais stockées par le site, jamais redemandées à l'API). Contenu : en-tête (logo 20 mm, FENAMO-RDC, dénomination, « Convocation »), code de suivi en plaque (`--ta-5`) et adresse du suivi en clair, **QR du lien de suivi** (SVG généré par le site, 30 mm, `…/preinscription/suivi/#code=K482915`, le code dans le fragment `#code=` et jamais dans la requête (le fragment n'est pas envoyé au serveur ni aux journaux d'accès), jamais le téléphone), bloc date + dossard, demandeur (NOM POSTNOM Prénom, **sans date de naissance**), antenne et coordination, bureau, date de dépôt, pièces à apporter avec cases, « Bon à savoir » (pas une carte ; autre date ; effacement), zones « Signature du demandeur » et « Réservé au bureau », pied avec la devise. `preinscription-convocation.html` n'est qu'un aperçu de revue.
- **Formulaire papier** `/preinscription/formulaire/` : page du site avec « Imprimer le formulaire » + aperçu de la feuille (défile horizontalement sur téléphone) ; une page A4 : consigne des pièces, une case par lettre pour nom, postnom, prénom (22 cases), date et téléphone +243 en cases, cases à cocher (sexe, qualité, consentement), lignes pour coordination, antenne, e-mail, association, parking, signature, cadre « Réservé au bureau » (date, agent, pièces vérifiées, identifiant attribué). Pas de photo à coller : elle est prise au bureau.

### 12.5 Suivi `/preinscription/suivi/` (S-16)

Formulaire code (`.champ-saisie--numero`, tirets facultatifs) + téléphone (+243), POST + CSRF + piège, `noindex`. Résultat en `.suivi-etat`, **sans aucune donnée personnelle** : code, `.preins-etat`, date et dossard, antenne, adresse, horaires, actions.

| État API | Badge `.preins-etat--…` | Contenu, actions |
| --- | --- | --- |
| `programme` | `programme` (info, `calendar`) « Rendez-vous fixé » | `.rdv`, adresse ; « Demander une autre date » ; « Annuler le rendez-vous » (`.bouton--danger`) puis confirmation **dans la page** (`.confirmer-action`, pas de modale sur le site) : « Annuler le rendez-vous » / « Garder le rendez-vous » ; « Autres dates possibles : 2 au plus » |
| `reprogramme` | `reprogramme` (jaune, `calendar-clock`) « Date changée par l'antenne » | nouvelle date et ordre, raison générique (fermeture ou jour férié), « ne compte pas dans vos 2 demandes » |
| `confirme` | `confirme` (vert) « Reçu au bureau » | « Votre fiche de membre est créée », le circuit en une phrase, effacement du suivi dans 30 jours |
| `absent` | `absent` (rouge, `user-x`) | « Demander une autre date » (principal) + date d'effacement ; `reports_restants = 0` : passer au bureau |
| `annule`, `expire` | tirets (`ban`, `hourglass`), `.suivi-etat--clos` | « Se pré-enregistrer de nouveau » |
| 404 | alerte « Aucun pré-enregistrement ne correspond » (même texte pour code inconnu et téléphone faux) | rappel du format |
| 429 | alerte « Trop d'essais pour ce code » | réessayer dans une heure ; code perdu : bureau |

Accusés : « Nouvelle date obtenue » (alerte succès au-dessus du nouveau rendez-vous), « Rendez-vous annulé ».

### 12.6 Navigation et écriture

- Menu « Associations membres » : entrée « Carte de membre : se pré-enregistrer » ; sous-navigation : Se pré-enregistrer · Suivre un pré-enregistrement · Formulaire papier. **À valider** : rubrique propre, ou lien depuis l'accueil.
- Verbes : « Obtenir un rendez-vous » → « Pré-enregistrement reçu » ; « Demander une autre date » → « Nouvelle date obtenue » ; « Annuler le rendez-vous » → « Rendez-vous annulé » ; « Copier le code » → « Code copié ».
- Pièces à apporter (liste figée, **à valider par la FENAMO**) : pièce d'identité en original (carte d'électeur, passeport ou permis), jeton de résidence signé par le chef d'avenue et le chef de quartier, permis de conduire pour un motard, convocation ou code.

### 12.7 Autocritique

- Corrigé à la vérification visuelle : espace double entre deux champs sur téléphone (défaut général, § 12.1) ; « Sexe » collé à l'aide du champ précédent ; nom de fichier coupé lettre à lettre (ellipse) ; « FENAMO-RDC » coupé au trait d'union dans le consentement ; roue invisible dans « Envoi en cours » ; encart « Comment ça se passe » répété après l'envoi ; signatures collées au pied de la feuille A4 ; titres d'état du suivi collés au paragraphe.
- Ornement retiré : la taille d'origine barrée, moins lisible que « Avant / Après ». Écartée : une barre de progression de la réduction (elle dure moins d'une seconde ; la roue suffit).
- Ce qui peut encore faire « modèle » : les deux cadres `.ajout` dans le cadre du formulaire. Gardés : ils séparent deux fichiers indépendants.
