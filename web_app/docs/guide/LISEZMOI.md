# Guide utilisateur de l'application web : sources

Ce dossier contient le **texte** du guide utilisateur affiché dans l'application (menu « Aide », lien « Guide utilisateur »). La page est
générée côté serveur **pour l'utilisateur connecté** : il ne voit que les sections et les paragraphes qui correspondent à son rôle
(SU, PR, VN, VP, VA, AT, VI, ED). Mise en page et composants : `docs/design/systeme-de-design.md`, § 8.10 ; maquette :
`docs/design/maquettes/guide-utilisateur.html`.

Un seul guide, pas huit : chaque fichier décrit **une tâche** ; son en-tête dit quels rôles la voient ; à l'intérieur, de petits blocs
`::: pour …` ajoutent ou retirent des paragraphes selon le rôle. On ne recopie jamais un texte d'un rôle à l'autre.

## Règles de rédaction

- On décrit seulement ce qui est **livré** dans l'application. Une fonction du cahier des charges qui n'existe pas encore à l'écran
  (paiements statutaires F-80, renouvellement annuel F-29, rapport hebdomadaire F-52, export F-28, réactions aux communiqués F-41,
  validation des engins F-32, déplacement des agents F-15) n'apparaît pas. On ajoute la section le jour où l'écran est livré.
- Les noms de boutons, de menus et de champs sont écrits **exactement** comme à l'écran, en gras : **Ajouter un membre**.
- Phrases courtes, verbes à l'impératif, « vous ». Un paragraphe = une idée. Pas de jargon informatique (« cliquer » devient
  « touchez » ; « formulaire » reste, « modale » devient « fenêtre »).
- Vocabulaire de la charte : association membre, engin (moto ou tricycle), coordination provinciale, antenne, parking.
  Jamais « structure », jamais « ville ».
- Pas de code de fonction (F-xx) dans le texte affiché : il va dans l'en-tête, champ `fonctions`.

## Format d'un fichier

Nom : `NN-identifiant.md`. `NN` donne l'ordre ; `identifiant` (sans le numéro) devient l'ancre de la section dans la page
(`#saisir-un-membre`). Ne jamais renommer un identifiant publié : d'autres sections y renvoient.

```text
---
titre: Saisir un membre
resume: Enregistrer un nouveau membre, puis corriger votre saisie avant la validation.
roles: SU PR AT
icone: user-plus
mots_cles: enregistrer, inscrire, nouveau membre, ajouter, photo, pièces
fonctions: F-20 F-21 F-22
---
Texte de la section…
```

| Champ | Obligatoire | Rôle |
| --- | --- | --- |
| `titre` | oui | Titre `h2` de la section et entrée du sommaire. Commence par un verbe quand c'est une tâche. |
| `resume` | oui | Une phrase, reprise dans « Ce que vous pouvez faire » en tête du guide. |
| `roles` | oui | Codes séparés par des espaces, ou `tous`. La section entière est absente pour les autres rôles. |
| `icone` | oui | Nom d'une icône du sprite `static/img/icons.svg` (sans `i-`). |
| `mots_cles` | non | Synonymes pour la recherche locale (ce que l'agent tape, pas ce que l'écran affiche). |
| `fonctions` | non | Fonctions du cahier des charges couvertes : pour la maintenance, jamais affiché. |
| `place` | non | `en-tete` : le fichier n'est pas une section ; il alimente l'en-tête du guide (seul `00-votre-role.md`). |

## Ce qu'on peut écrire dans le corps

Markdown simple, **sans HTML** (le convertisseur l'échappe) :

- `###` et `####` pour les intertitres (le titre `h2` vient de `titre` ; `#` et `##` sont interdits dans le corps) ;
- paragraphes, listes à puces, **gras**, liens internes `[texte](#identifiant-de-section)` ;
- listes numérotées `1.` `2.` … pour les **étapes** : affichées en étapes numérotées (une action par étape) ;
- blocs (conteneurs) :

| Bloc | Rendu | Usage |
| --- | --- | --- |
| `::: attention` … `:::` | Encadré « Attention » (jaune, triangle) | Ce qui fait perdre du travail ou bloque un dossier. |
| `::: astuce` … `:::` | Encadré « Astuce » (bleu, info) | Un raccourci, une bonne habitude. |
| `::: interdit` … `:::` | Encadré « Ce que vous ne pouvez pas faire avec votre rôle » (tirets, `ban`) | Une limite du rôle, avec ce qu'il faut faire à la place. |
| `::: capture identifiant` … `:::` | Capture d'écran réelle (`img/identifiant.webp`) avec pastilles numérotées posées dessus ; chaque ligne du bloc est la légende d'une pastille, dans l'ordre | Montrer l'écran tel que le rôle le voit. Autant de lignes que de pastilles (voir `img/captures.json`) : sinon, erreur. |
| `::: figure nom` … `:::` | Figure légère (`templates/guide/figures/_nom.html`), le texte du bloc devient la légende | Schéma en CSS ou SVG, quand une capture n'apporte rien (circuit, états). |
| `:::: pour VA VP` … `::::` | Rien de plus : le contenu n'apparaît que pour ces rôles | Variante d'un paragraphe selon le rôle. Quatre deux-points pour pouvoir y loger un bloc `:::`. |

Un bloc qui en contient d'autres porte **plus** de deux-points que ceux qu'il contient (`::::::` autour de `::::` autour de `:::`) ;
la ligne de fermeture a le même nombre que la ligne d'ouverture.

Figures disponibles : `circuit` (les quatre étapes du circuit), `etats` (les badges d'état), `barre-basse` (la barre de navigation
du téléphone, bouton « Menu » repéré), `planche` (la page A4 de 8 cartes, gardée en réserve), `piece-cochee` (une pièce cochée
et une pièce manquante). Une figure inconnue est une erreur de test, pas un trou silencieux dans la page.

Un lien vers une section que le rôle ne voit pas est rendu comme du texte simple (pas de lien mort).

## Captures d'écran (`img/`)

- `img/<identifiant>.webp` : 48 captures réelles de l'application, en thème clair, 1 280 px (contenu sans le menu, ou fenêtre
  rognée sur une modale) et 360 px (téléphone), WebP de 80 Ko au plus (1,6 Mo en tout). Chaque rôle voit les captures prises
  avec SON compte : un bloc `::: capture` se place dans un bloc `:::: pour …` quand l'écran change selon le rôle (menu, boutons).
- `img/captures.json` : pour chaque capture, le fichier, les dimensions, le rôle du compte utilisé, la section, le **texte
  alternatif** et la position des pastilles (en % de l'image). Écrit par le script, jamais à la main.
- **Régénérer** (après un changement d'écran), depuis `web_app/` : `python docs/guide/generer_captures.py` (toutes) ou
  `--ids liste-membres-va fiche-valider-va` (quelques-unes). Le script travaille sur une **copie** de `db.sqlite3` hors du dépôt
  (données fictives marquées DEMO ; ce qui n'est pas marqué DEMO est retiré de la copie), se connecte avec les comptes `demo.*`
  dont il change le mot de passe sur la copie seulement (mots de passe gardés en mémoire), masque tout identifiant de connexion
  (`demo.…`, `…@fenamordc.hub`) et pilote son propre Chrome sans tête, qu'il arrête par son PID. **Aucune vraie photo** : les
  dossiers `media/` et `media_prive/` ne sont jamais copiés ; chaque photo de membre devient un portrait dessiné par le script,
  chaque photo d'engin une silhouette dessinée, logos et pièces des substituts fictifs ; les jetons QR sont renouvelés et visent
  une adresse en `.invalid`. Il s'arrête en erreur si une
  zone numérotée a disparu de l'écran : corriger alors le sélecteur dans `CAPTURES` et la légende dans le `.md`.
- **Servir** : les images (WebP et `captures.json`) vivent physiquement dans `static/guide/img/` ; `generer_captures.py` y écrit
  directement. Elles sont servies sous `{% static 'guide/img/<fichier>' %}` (runserver, y compris sous Windows ; WhiteNoise après
  `collectstatic`). Aucune entrée `STATICFILES_DIRS` supplémentaire.
- Après une nouvelle capture, regénérer la maquette : `python docs/design/maquettes/generer_maquette_guide.py`.

## Rendu côté serveur (recommandation)

Voir `docs/design/systeme-de-design.md`, § 8.10 : service `coptapp/services/guide.py` qui lit ces fichiers une fois (cache par date de
modification), filtre par rôle, convertit le Markdown avec **markdown-it-py** (`html=False`, liens limités aux ancres `#…`) et
**mdit-py-plugins** (conteneurs), puis rend la page avec les gabarits `templates/guide/`.
