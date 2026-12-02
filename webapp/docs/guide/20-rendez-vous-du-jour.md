---
titre: Accueillir les demandeurs de carte (rendez-vous du jour)
resume: Recevoir au bureau les personnes pré-enregistrées sur le site, puis confirmer, reporter ou annuler leur rendez-vous.
roles: SU PR VN VP VA AT
icone: calendar-clock
mots_cles: rendez-vous, pré-enregistrement, demandeur, convocation, confirmer, absent, reporter, annuler, doublon, pièces reçues, code PRE, liste du jour, imprimer
fonctions: F-20b F-20c F-20d F-20e
---
Une personne peut se pré-enregistrer sur le site fenamordc.cd pour obtenir un rendez-vous dans votre antenne. Un pré-enregistrement
**n'est pas un membre** : il ne devient une fiche de membre que lorsque vous le **confirmez** au bureau.

Le demandeur vient avec sa convocation imprimée ou son code de suivi (une lettre et six chiffres, par exemple **K 482 915**). Les rendez-vous sont donnés par jour,
sans heure, dans l'ordre d'arrivée des demandes : le **numéro d'ordre** indique le passage dans la journée.

### Ouvrir la liste du jour

1. Touchez **Rendez-vous** dans le menu.
2. La page **Rendez-vous du jour** de votre antenne s'affiche, dans l'ordre de passage.
3. Touchez **Autre jour** pour voir une autre date, ou une puce de filtre (**À accueillir**, **Confirmé**, **Absent**…) pour réduire la liste.
4. Pour retrouver quelqu'un, tapez dans **Rechercher par code, téléphone ou nom** : les 4 derniers chiffres du téléphone ou une partie du code suffisent.

:::: pour VP VN PR SU
Vous voyez plusieurs antennes : choisissez d'abord l'antenne, puis le jour.
::::

Dans la colonne **Reçues en ligne**, une pièce en vert a déjà été envoyée par le demandeur (photo, pièce d'identité) : touchez-la pour l'agrandir.
Les pièces sont facultatives en ligne : si elles manquent, vous les prenez au bureau.

Touchez **Imprimer la liste du jour** pour obtenir la liste sur une page A4.

::: attention
Les pièces et les coordonnées d'un demandeur sont des données personnelles. Ne les montrez pas à un tiers et n'imprimez la liste que pour le travail du jour.
:::

### Confirmer le demandeur

Faites-le quand la personne est devant vous et que vous avez vérifié sa pièce d'identité.

1. Sur sa ligne, touchez **Confirmer**.
2. Le formulaire du membre s'ouvre déjà rempli. **Vérifiez l'identité sur la pièce d'identité** : nom, postnom, prénom, date de naissance, **Sexe**, qualité.
3. Contrôlez le rattachement : antenne, association membre et parking. Corrigez-les si le demandeur s'est trompé.
4. Dans **Pièces**, regardez ce qui a été reçu en ligne. Touchez **Agrandir** pour contrôler, **Reprendre** pour remplacer, **Photographier** si la pièce manque.
   Le jeton de résidence est toujours à vérifier sur l'original.
5. Touchez **Créer la fiche membre**.

La fiche part à l'état **saisi** et suit le circuit habituel de validation. Son identifiant est attribué à ce moment-là, pas avant.

::: astuce
Le nom de la fiche est limité à 50 caractères (nom, postnom et prénom ensemble). Le formulaire affiche le nombre de caractères utilisés : raccourcissez au besoin.
:::

### Quand l'application signale un doublon

- **Doublon possible avec un membre** : un membre existe déjà avec la même identité ou le même téléphone. Ouvrez sa fiche (son nom et son identifiant sont indiqués)
  et comparez. Si c'est la même personne, **annulez** le pré-enregistrement avec le motif **Déjà membre**.
- **Un membre identique existe déjà** : l'enregistrement est refusé tant que vous n'avez pas coché **Ce n'est pas la même personne : créer la fiche quand même**.
  Ne cochez cette case qu'après avoir comparé les deux identités sur la pièce.

Le site ne révèle jamais ce doublon au demandeur : c'est à vous de le repérer ici.

### Marquer absent

Si la personne s'en va sans avoir été reçue, ouvrez le menu des actions de sa ligne, touchez **Absent**, puis confirmez.
Le soir, les rendez-vous du jour non confirmés passent d'eux-mêmes à **Absent** : ce bouton sert seulement à le faire plus tôt.

Un demandeur absent peut demander une autre date depuis le suivi du site (deux fois au plus). S'il ne le fait pas,
son pré-enregistrement **expire** au bout de 30 jours.

### Reporter le rendez-vous

1. Dans le menu des actions de la ligne, touchez **Reporter** (le bouton est aussi proposé directement sur un demandeur absent).
2. L'application propose le **premier jour libre** de l'antenne. Vérifiez la date.
3. Confirmez le report.

Le demandeur voit la nouvelle date dans son suivi. S'il a donné une adresse e-mail, il la reçoit aussi. Sinon, **dites-lui la date et son code** :
aucun SMS n'est envoyé. Un report fait au bureau ne compte pas dans les deux reports que le demandeur peut demander lui-même.

### Annuler un pré-enregistrement

1. Dans le menu des actions de la ligne, touchez **Annuler**.
2. Choisissez un **Motif** (obligatoire) : déjà membre, pré-enregistrement en double, à la demande du demandeur, pièces fausses ou d'une autre personne, ou autre motif.
   Ajoutez une précision si utile.
3. Touchez **Annuler le pré-enregistrement**.

Le demandeur voit seulement « Annulé » dans son suivi, **sans le motif**. Ses données et ses pièces sont effacées quelques semaines plus tard.
Le motif est gardé dans le journal.

::: attention
Une annulation ne se défait pas. Le demandeur devra refaire un pré-enregistrement sur le site, ou être enregistré directement au bureau.
:::

### Annuler les dépôts d'une plage horaire

:::: pour VA
Si un robot ou un envoi massif remplit vos places (par exemple des centaines de demandes en quelques minutes), vous pouvez annuler **d'un coup** tous les pré-enregistrements reçus pendant une plage horaire. Cette action est réservée au validateur d'antenne et aux rôles supérieurs.

1. Sur l'écran des rendez-vous, ouvrez l'action **Annuler les dépôts d'une plage horaire**.
2. Choisissez le **Jour de réception**, puis l'heure **De** et l'heure **À (exclu)**, en heure de Kinshasa.
3. Écrivez le **Motif** (obligatoire).
4. Touchez le bouton rouge pour confirmer.

Seuls les pré-enregistrements encore actifs reçus pendant cette plage sont annulés. Les demandeurs déjà confirmés au bureau ne sont **jamais** touchés. Chaque annulation est notée dans le journal avec le motif, et les places libérées sont de nouveau disponibles pour les vrais demandeurs.

::: attention
Une annulation en lot ne se défait pas. Vérifiez bien le jour et les heures avant de confirmer.
:::
::::

### Un demandeur sans rendez-vous

Une personne qui se présente sans pré-enregistrement est reçue normalement : voir [Saisir un membre](#saisir-un-membre).

:::: pour AT
::: interdit
Vous accueillez les demandeurs de toute votre antenne, mais vous ne réglez ni la capacité ni les jours d'ouverture : demandez-le au validateur d'antenne.
Voir [Régler l'accueil d'une antenne](#accueil-antenne).
:::
::::
