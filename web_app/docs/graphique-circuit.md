# Graphique du circuit de validation (série temporelle), fonction F-53

Service : `coptapp/services/serie_circuit.py` (`serie(user, periode)`). Routes : `circuit-graphique` (fragment) et `circuit-serie` (JSON).

## Pourquoi un historique dédié

Le journal F-70 (`compte.JournalAction`) ne trace que les transitions faites par `coptapp/services/transitions.py` (validation, renvoi,
reprise, suppression, restauration). Il ignore les créations, les `Membre.objects.update(etat=...)` en masse, les écritures héritées des
booléens et la reprise de données : il n'est pas fiable pour rejouer l'histoire. Les membres ont une date de création (`updated`,
posée à la création) et une date de dernière modification (`mise_a_jour`, un jour près), rien de plus.

`HistoriqueEtatMembre` (membre, etat, depuis, jusqu_a) est donc alimenté par `Membre.save` et `MembreQuerySet.update`
(`coptapp/services/historique_etat.py`), qui couvrent `transitions.py`. Au plus un intervalle ouvert par membre : contrainte d'unicité conditionnelle `histetat_un_seul_ouvert_par_membre`
(migration 0072, réversible ; MySQL ne gère pas les contraintes conditionnelles, il s'appuie sur le verrou) et `select_for_update` sur les
intervalles ouverts. Le changement d'état et son historique sont dans une même `transaction.atomic()` : si l'historique échoue, l'état est annulé.

## Approximation avant le déploiement (migration 0071)

Pour chaque membre existant : « saisi » depuis la création jusqu'à la dernière modification, puis l'état courant depuis cette date
(un membre « saisi » : un seul intervalle depuis la création). Les étapes réellement traversées avant le déploiement sont inconnues et
comptées « saisi » ; la date d'entrée dans l'état courant est celle de la dernière modification de la fiche. À partir du déploiement,
la série est exacte.

## Limites

- Périmètre d'aujourd'hui appliqué à tout le passé (mutation d'antenne : le membre est compté dans la nouvelle pour tout son passé).
- Membres supprimés absents (comme au tableau de bord) ; l'état « à renouveler » n'est pas une des cinq courbes.
- Un point = fin du jour (aujourd'hui : l'instant présent). Pas : 30j = jour, 90j = semaine (13 points), 12m = mois, tout = mois (120 au plus).
