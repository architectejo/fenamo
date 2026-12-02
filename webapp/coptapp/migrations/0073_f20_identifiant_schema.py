"""F-20 (2026-11-29), étape 1/3 : colonnes neuves, additives (``mobapp`` ne les lit pas). ``identifiant`` n'est pas encore unique :
l'unicité vient à l'étape 3, une fois les lignes existantes remplies."""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [('coptapp', '0072_historique_un_seul_ouvert')]

    operations = [
        migrations.AddField('membre', 'identifiant', models.CharField(blank=True, editable=False, max_length=20, null=True)),
        migrations.AddField('province', 'compteur_membres', models.PositiveIntegerField(default=0, editable=False)),
    ]
