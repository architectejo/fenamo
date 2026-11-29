"""F-20 (2026-11-29), étape 3/3 : unicité de l'identifiant de membre (plusieurs NULL restent permis)."""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [('coptapp', '0074_f20_identifiant_donnees')]

    operations = [
        migrations.AlterField('membre', 'identifiant', models.CharField(blank=True, editable=False, max_length=20, null=True, unique=True)),
    ]
