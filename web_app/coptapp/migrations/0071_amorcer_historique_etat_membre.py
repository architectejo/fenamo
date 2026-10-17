"""Amorce l'historique des états des membres à partir de l'état COURANT (approximation avant le déploiement).

Aucune trace fiable des états passés n'existe (le journal F-70 ne couvre ni les créations, ni les mises à jour en masse, ni les
reprises de données). Règle d'amorçage, par membre n'ayant encore aucune ligne :
- état « saisi » : un seul intervalle, depuis la date de création (``updated``, posée à la création) ;
- tout autre état : « saisi » depuis la création jusqu'à la dernière modification (``mise_a_jour``), puis l'état courant depuis cette
  date. Les états intermédiaires réellement traversés sont donc inconnus et comptés « saisi » ; la date d'entrée dans l'état courant est
  celle de la dernière modification de la fiche (au plus tôt la création) ;
- sans date de création : ``mise_a_jour`` à minuit, à défaut l'instant de la migration.
Réversible : le retour arrière vide la table (elle est ensuite supprimée par 0070). Rejouable : les membres déjà amorcés sont ignorés.
"""
from datetime import datetime, time

from django.db import migrations
from django.utils import timezone

LOT = 1000


def _minuit(jour):
    return timezone.make_aware(datetime.combine(jour, time.min))


def amorcer(apps, schema_editor):
    Membre = apps.get_model('coptapp', 'Membre')
    Historique = apps.get_model('coptapp', 'HistoriqueEtatMembre')
    maintenant = timezone.now()
    deja = set(Historique.objects.values_list('membre_id', flat=True).distinct())
    lignes = []
    for pk, etat, creation, modification in Membre.objects.values_list('pk', 'etat', 'updated', 'mise_a_jour').iterator(chunk_size=LOT):
        if pk in deja:
            continue
        debut = creation or (_minuit(modification) if modification else maintenant)
        if etat == 'saisi':
            lignes.append(Historique(membre_id=pk, etat='saisi', depuis=debut))
        else:
            changement = max(_minuit(modification), debut) if modification else debut
            if changement > debut:
                lignes.append(Historique(membre_id=pk, etat='saisi', depuis=debut, jusqu_a=changement))
            lignes.append(Historique(membre_id=pk, etat=etat, depuis=changement))
        if len(lignes) >= LOT:
            Historique.objects.bulk_create(lignes)
            lignes = []
    if lignes:
        Historique.objects.bulk_create(lignes)


def vider(apps, schema_editor):
    apps.get_model('coptapp', 'HistoriqueEtatMembre').objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [('coptapp', '0070_historique_etat_membre')]
    operations = [migrations.RunPython(amorcer, vider)]
