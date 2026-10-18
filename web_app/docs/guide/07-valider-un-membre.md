---
titre: Valider ou renvoyer un membre
resume: Contrôler un dossier, le valider à votre étape ou le renvoyer avec un motif.
roles: SU PR VN VP VA
icone: badge-check
mots_cles: valider, validation, approuver, accepter, refuser, renvoyer, renvoi, motif, circuit, étape, en masse, tout le monde
fonctions: F-23
---
Un membre passe par trois validations avant d'être **actif** : l'antenne, puis la coordination provinciale, puis le national.

::: figure circuit
Chaque validateur fait avancer le dossier d'une seule case. Un renvoi le fait reculer d'une case.
:::

:::: pour VA
Vous validez les dossiers **Saisi** de votre antenne. Après vous, ils passent à **Validé antenne** et vont au validateur provincial.
::::
:::: pour VP
Vous validez les dossiers **Validé antenne** de votre coordination provinciale. Après vous, ils passent à **Validé province** et vont
au validateur national.
::::
:::: pour VN
Vous validez les dossiers **Validé province**. Après vous, le membre est **Actif** : il compte dans les effectifs officiels.
::::
:::: pour PR SU
Vous pouvez valider à toutes les étapes. Une seule validation fait franchir au dossier toutes les étapes restantes ; chaque étape
reste notée séparément dans l'historique.
::::

### Contrôler, puis valider

1. Ouvrez la fiche du membre (depuis **Membres** ou depuis le tableau de bord).
2. Vérifiez la photo, le nom, la date de naissance et les pièces jointes. Le nom doit être celui de la pièce d'identité.
3. Si tout est juste, touchez **Valider le membre**. Le message « Membre validé » confirme et le badge change.

::: capture fiche-valider-va
L'état du dossier.
Valider le membre.
Renvoyer, avec un motif.
Modifier, pour corriger vous-même.
:::

Vous pouvez aussi valider directement depuis la liste des membres : bouton **Valider le membre** sur la ligne.

::: astuce
Une petite erreur (une lettre du nom, un parking) ? Corrigez-la vous-même avec **Modifier**, puis validez. C'est plus rapide qu'un
renvoi, et la correction est notée au journal.
:::

### Renvoyer un dossier

Renvoyez quand le dossier ne peut pas être corrigé sans le membre ou sans l'agent : photo floue, pièce manquante, doute sur
l'identité.

1. Sur la fiche, touchez **Renvoyer**.
2. Écrivez le **Motif du renvoi** : ce qui ne va pas, et ce qu'il faut faire. Le motif est obligatoire (500 caractères au plus).
3. Touchez le bouton d'envoi : il nomme le niveau qui reçoit le dossier.

::: capture renvoi-360
Le motif : ce qui ne va pas, et ce qu'il faut faire.
Le bouton d'envoi nomme le niveau qui reçoit le dossier.
:::

Le dossier recule d'une case et les personnes de ce niveau sont prévenues.

:::: pour VA
Votre renvoi rend le dossier à l'agent qui l'a saisi : il passe à **Renvoyé**.
::::
:::: pour VP
Votre renvoi rend le dossier à l'antenne : il redevient **Saisi** et le validateur d'antenne est prévenu.
::::
:::: pour VN
Votre renvoi rend le dossier à la coordination provinciale : il redevient **Validé antenne** et le validateur provincial est prévenu.
::::

::: attention
Écrivez le motif pour la personne qui va corriger : « Photo floue, reprendre une photo de face » plutôt que « Non conforme ».
:::

### Valider plusieurs membres d'un coup

Quand vous avez déjà contrôlé une série de dossiers, la liste des membres propose **Valider tout le monde**.

1. Dans **Membres**, filtrez la liste (antenne, association membre…) pour ne garder que les dossiers contrôlés.
2. Touchez **Valider tout le monde**. La fenêtre dit combien de membres seront validés à votre étape.
3. Confirmez. Le nombre traité en une fois est limité : s'il en reste, relancez.

::: capture valider-tous
Combien de membres seront validés, et avec quels filtres.
Valider tout le monde, pour confirmer.
:::

::: attention
Valider tout le monde engage votre nom sur chaque dossier. Ne le faites jamais sur une liste que vous n'avez pas contrôlée.
:::

:::: pour PR VN VP VA
::: interdit
Vous ne validez jamais votre propre fiche ni un dossier que vous avez saisi vous-même : un autre validateur doit le faire.
:::
::::
