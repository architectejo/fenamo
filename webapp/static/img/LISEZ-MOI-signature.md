# Signature du président sur la carte de membre (F-27)

La carte porte, en bas du recto, une place pour la signature du président, au-dessus du libellé « Président National ».

## Fichier à fournir

- Nom : `signature-president.png` dans ce dossier (`webapp/static/img/`). Un autre nom est possible avec le réglage `CARTE_SIGNATURE_PRESIDENT` du `.env` (chemin relatif à `static/`, par exemple `img/signature.webp`).
- Format : PNG ou WebP **transparent**, sans arrière-plan (ni blanc, ni gris, ni damier). Un fond blanc plein cacherait le trait sous la signature.
- Encre sombre (noir ou bleu nuit) sur fond transparent, sans cadre ni texte autour.
- Proportions : environ 22 × 8 mm, soit 2,75 pour 1. Exemple : 660 × 240 px (300 ppp). Une image plus grande, de mêmes proportions, convient ; elle est réduite sans déformation.
- Poids : moins de 100 Ko.

## Comportement

- Tant que le fichier n'existe pas, la place reste vide (trait et libellé seulement) : aucune image cassée.
- Après dépôt du fichier, la présence est revérifiée au plus tard une minute plus tard (ou au redémarrage). En production, lancer `python manage.py collectstatic`.
- Sur un hôte local (localhost, 127.0.0.1, `*.localhost`, `*.test`), la carte est marquée « SPÉCIMEN » et la signature n'est jamais affichée. Réglage `CARTE_SPECIMEN` : `auto` (défaut), `oui`, `non`.

## Dépôt par le président (décision du 2026-12-11)

Le président dépose lui-même sa signature dans l'application (menu « Président » > « Signature sur les cartes ») ; elle est alors stockée en privé et remplace ce fichier sur les cartes. `signature-president.png` n'est plus que la **signature par défaut**, utilisée tant qu'aucun dépôt n'existe (celle-ci vient de `media/signature/signature-1.PNG`, fond blanc rendu transparent).
