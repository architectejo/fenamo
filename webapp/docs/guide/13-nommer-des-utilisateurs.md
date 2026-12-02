---
titre: Nommer et gérer les utilisateurs
resume: Donner un rôle à un membre actif, réinitialiser un mot de passe, désactiver un compte, renouveler un mandat.
roles: SU PR VN VP VA
icone: user-check
mots_cles: nommer, nomination, utilisateur, compte, rôle, agent, validateur, visiteur, éditeur, mot de passe, réinitialiser, désactiver, réactiver, mandat, renouveler
fonctions: F-02 F-03 F-05 F-06
---
Un utilisateur est un membre à qui vous donnez un rôle dans l'application, dans votre périmètre.

:::: pour VA
Vous nommez des **agents de terrain** dans votre antenne.
::::
:::: pour VP
Vous nommez des **validateurs d'antenne** et des **agents de terrain** dans votre coordination provinciale.
::::
:::: pour VN
Vous nommez des **validateurs provinciaux**, des **validateurs d'antenne** et des **agents de terrain**.
::::
:::: pour PR
Vous nommez des validateurs (national, provincial, d'antenne), des agents de terrain et des visiteurs.
::::
:::: pour SU
Vous nommez tous les rôles, sauf super-utilisateur. Vous seul créez les comptes d'éditeur.
::::

### Nommer un membre

Seul un membre **actif**, sans nomination en cours, peut être nommé.

1. Touchez **Utilisateurs**, puis **Nommer un membre**.
2. Cherchez le membre par son nom ou son identifiant MBR, choisissez-le, puis **Continuer**.
3. Choisissez son **Rôle**, puis son périmètre (coordination ou antenne, selon le rôle).
4. Vérifiez les dates du mandat. La fin est proposée selon la charte : 3 ans pour une antenne, 4 ans pour une coordination, 5 ans
   pour le comité national.
5. Touchez **Nommer le membre**.

::: capture nommer-va-360
L'étape 1 sur 2 : le membre.
Chercher un membre actif par son nom ou son identifiant MBR.
Continuer vers l'étape 2 : rôle et mandat.
:::

L'application affiche **une seule fois** son identifiant et son mot de passe de départ.

::: attention
Transmettez l'identifiant au membre **tout de suite**, en personne ou par téléphone. Il doit se connecter dans les 7 jours et
choisir son propre mot de passe. Tant qu'il ne l'a pas fait, quelqu'un qui devine l'identifiant pourrait prendre le compte.
:::

::: astuce
Nommez le membre quand il est à côté de vous, avec son téléphone : il se connecte et change son mot de passe sur-le-champ.
:::

:::: pour PR SU
### Créer un compte externe

Un visiteur (par exemple le ministère des Transports) ou un éditeur du site n'est pas forcément membre.

1. Touchez **Ajouter un compte externe**.
2. Choisissez le **Type de compte**, écrivez le nom, l'organisme et le téléphone.
3. Pour un visiteur, choisissez **Ce qu'il peut consulter** : tout le pays, une coordination ou une antenne.
4. Touchez **Créer le compte**, puis transmettez l'identifiant et le mot de passe affichés.
::::

### Gérer un compte

:::: pour PR SU
::: capture utilisateurs-pr
Nommer un membre.
Ajouter un compte externe.
Les onglets Comptes et Mandats à traiter.
Les actions d'une ligne : rôle, mot de passe, désactiver.
:::
::::

Sur la ligne d'un utilisateur que vous avez nommé (ou nommé par un rôle en dessous du vôtre, dans votre périmètre) :

- **Mot de passe** : crée un nouveau mot de passe temporaire. L'ancien cesse de marcher tout de suite.
- **Rôle** : change son rôle ou son périmètre. L'ancienne nomination reste dans l'historique.
- **Désactiver** : le compte ne peut plus se connecter, avec un motif. Les données sont gardées ; **Réactiver** le rouvre.

### Les mandats

L'onglet **Mandats à traiter** liste les mandats échus et ceux qui finissent dans les 60 jours. Touchez **Renouveler** pour
prolonger, ou **Désactiver** si la personne quitte sa fonction. Un mandat échu ne coupe pas l'accès : c'est à vous de décider.

:::: pour PR VN VP VA
::: interdit
Vous ne nommez que des rôles situés en dessous du vôtre, dans votre périmètre. Vous ne pouvez pas modifier votre propre compte
depuis cette page.
:::
::::
