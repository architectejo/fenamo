"""Lot 3 du site public, étape 1/3 : colonnes et tables NEUVES seulement (additif ; ``mobapp`` ne les lit pas).

Les colonnes qui doivent devenir uniques ou non nulles (slug, identifiant MBR, jetons QR) naissent NULLES et sans contrainte :
l'étape 2 (0066) les remplit ligne par ligne, l'étape 3 (0067) pose l'unicité. Un ``default`` appelable posé directement sur une
colonne ajoutée à une table remplie donnerait la MÊME valeur à toutes les lignes.
"""
import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models

import coptapp.validators
import fenamo.storage

ETATS_MEMBRE = [('saisi', 'Saisi'), ('valide_antenne', 'Validé antenne'), ('valide_province', 'Validé province'), ('actif', 'Actif'),
                ('renvoye', 'Renvoyé'), ('a_renouveler', 'À renouveler'), ('supprime', 'Supprimé')]


def piece():
    return models.FileField(blank=True, null=True, storage=fenamo.storage.stockage_prive, upload_to='./association/',
                            validators=[coptapp.validators.valider_piece_association])


class Migration(migrations.Migration):

    dependencies = [
        ('coptapp', '0064_communiques_donnees'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        # --- association membre
        migrations.AddField('associationmembre', 'slug', models.SlugField(blank=True, editable=False, max_length=80, null=True)),
        migrations.AddField('associationmembre', 'qualite', models.CharField(blank=True, choices=[('fondateur', 'Fondateur'), ('cofondateur', 'Co-fondateur'), ('effectif', 'Effectif'), ('sympathisant', 'Sympathisant'), ('honneur', "D'honneur")], default='', max_length=20, verbose_name='qualité (art. 8)')),
        migrations.AddField('associationmembre', 'statut_charte', models.CharField(choices=[('active', 'Active'), ('suspendue', 'Suspendue'), ('demissionnaire', 'Démissionnaire'), ('exclue', 'Exclue'), ('dissoute', 'Dissoute')], default='active', max_length=20, verbose_name='statut (art. 10)')),
        migrations.AddField('associationmembre', 'ville_siege', models.CharField(blank=True, default='', max_length=100, verbose_name='ville du siège')),
        migrations.AddField('associationmembre', 'adresse_siege', models.CharField(blank=True, default='', max_length=255, verbose_name='adresse du siège')),
        migrations.AddField('associationmembre', 'etat', models.CharField(choices=[('saisi', 'Saisie'), ('valide_province', 'Validée par la coordination'), ('actif', 'Active'), ('renvoye', 'Renvoyée'), ('supprime', 'Supprimée')], db_index=True, default='saisi', max_length=20)),
        migrations.AddField('associationmembre', 'etat_precedent', models.CharField(blank=True, default='', max_length=20)),
        migrations.AddField('associationmembre', 'motif_renvoi', models.TextField(blank=True, default='')),
        migrations.AddField('associationmembre', 'piece_statuts', piece()),
        migrations.AddField('associationmembre', 'piece_agrement', piece()),
        migrations.AddField('associationmembre', 'piece_paiement', piece()),
        migrations.AddField('associationmembre', 'verif_statuts', models.BooleanField(default=False)),
        migrations.AddField('associationmembre', 'verif_agrement', models.BooleanField(default=False)),
        migrations.AddField('associationmembre', 'verif_adresse', models.BooleanField(default=False)),
        migrations.AddField('associationmembre', 'verif_paiement', models.BooleanField(default=False)),
        migrations.AddField('associationmembre', 'origine', models.CharField(choices=[('interne', "Saisie dans l'application"), ('site', 'Demande venue du site')], default='interne', max_length=10)),
        migrations.AddField('associationmembre', 'reference_suivi', models.CharField(blank=True, editable=False, max_length=20, null=True, unique=True)),
        migrations.AddField('associationmembre', 'charte_acceptee_le', models.DateTimeField(blank=True, null=True)),
        migrations.AddField('associationmembre', 'mail_demandeur', models.EmailField(blank=True, default='', max_length=100)),
        # --- membre : identifiant MBR et jeton QR (remplis par 0066, uniques par 0067)
        migrations.AddField('membre', 'identifiant_mbr', models.CharField(blank=True, editable=False, max_length=20, null=True)),
        migrations.AddField('membre', 'jeton_qr', models.CharField(editable=False, max_length=32, null=True)),
        # --- engin : type, état minimal, jeton QR
        migrations.AddField('moto', 'type_engin', models.CharField(choices=[('moto', 'Moto (deux roues)'), ('tricycle', 'Tricycle (trois roues)')], default='moto', max_length=10)),
        migrations.AddField('moto', 'etat', models.CharField(choices=ETATS_MEMBRE, db_index=True, default='actif', max_length=20)),
        migrations.AddField('moto', 'jeton_qr', models.CharField(editable=False, max_length=32, null=True)),
        # --- tables neuves
        migrations.CreateModel(
            name='VerificationPublique',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('horodatage', models.DateTimeField(db_index=True, default=django.utils.timezone.now)),
                ('objet', models.CharField(choices=[('membre', 'Membre'), ('engin', 'Engin'), ('inconnu', 'Inconnu')], max_length=10)),
                ('mode', models.CharField(choices=[('identifiant', 'Identifiant MBR'), ('numero', "Numéro d'engin"), ('jeton', 'Lien du QR code')], max_length=12)),
                ('resultat', models.CharField(choices=[('trouve', 'Trouvé'), ('non_valide', 'Non valide'), ('inconnu', 'Inconnu')], max_length=12)),
            ],
            options={'verbose_name': 'vérification publique', 'verbose_name_plural': 'vérifications publiques', 'ordering': ['-horodatage', '-id']},
        ),
        migrations.CreateModel(
            name='TarifFrais',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('type', models.CharField(choices=[('enregistrement', "Frais d'enregistrement"), ('adhesion', "Frais d'adhésion"), ('carte', 'Frais de carte'), ('numerotation', 'Frais de numérotation'), ('cotisation', 'Cotisation annuelle')], max_length=20)),
                ('montant_cdf', models.PositiveIntegerField(verbose_name='montant (CDF)')),
                ('date_effet', models.DateField()),
                ('cree_le', models.DateTimeField(default=django.utils.timezone.now)),
                ('auteur', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={'verbose_name': 'tarif de frais', 'verbose_name_plural': 'tarifs de frais', 'ordering': ['type', '-date_effet', '-id']},
        ),
        migrations.AddConstraint('tariffrais', models.UniqueConstraint(fields=('type', 'date_effet'), name='tarif_unique_par_type_et_date')),
    ]
