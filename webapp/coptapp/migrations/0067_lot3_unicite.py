"""Lot 3, étape 3/3 : unicité du slug, de l'identifiant MBR et des jetons QR (jetons désormais non nuls, ``default`` appelable)."""
from django.db import migrations, models

import coptapp.models


class Migration(migrations.Migration):

    dependencies = [('coptapp', '0066_lot3_donnees')]

    operations = [
        migrations.AlterField('associationmembre', 'slug', models.SlugField(blank=True, editable=False, max_length=80, null=True, unique=True)),
        migrations.AlterField('membre', 'identifiant_mbr', models.CharField(blank=True, editable=False, max_length=20, null=True, unique=True)),
        migrations.AlterField('membre', 'jeton_qr', models.CharField(default=coptapp.models.generer_jeton, editable=False, max_length=32, unique=True)),
        migrations.AlterField('moto', 'jeton_qr', models.CharField(default=coptapp.models.generer_jeton, editable=False, max_length=32, unique=True)),
    ]
