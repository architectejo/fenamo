"""F-17b : jours fériés nationaux annuels (champ ``annuel``) et années levées (``ExceptionFerie``).

Les 9 fériés à date fixe préchargés par 0078 pour 2026 à 2032 (9 x 7 lignes) deviennent 9 fériés annuels sans limite : la ligne de la
première année existante est conservée et marquée annuelle, les lignes des années suivantes sont supprimées. Réversible : la marche arrière
recrée une ligne ponctuelle par année jusqu'en 2032 (hors années levées). Les fériés ajoutés à la main (``cree_par`` renseigné) ne sont
pas touchés. Migration additive : ``mobapp`` ne lit pas ces tables.
"""
import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models

ANNEE_FIN = 2032
FERIES = (
    (1, 1, "Nouvel An"),
    (1, 4, "Journée des martyrs de l'indépendance"),
    (1, 16, "Anniversaire de l'assassinat de Laurent-Désiré Kabila"),
    (1, 17, "Anniversaire de l'assassinat de Patrice Emery Lumumba"),
    (5, 1, "Fête du travail"),
    (5, 17, "Fête de la libération"),
    (6, 30, "Fête de l'indépendance"),
    (8, 1, "Fête des parents"),
    (12, 25, "Noël"),
)


def rendre_annuels(apps, schema_editor):
    JourFerme = apps.get_model('coptapp', 'JourFerme')
    base = JourFerme.objects.filter(antenne__isnull=True, cree_par__isnull=True, annuel=False)
    for mois, jour, libelle in FERIES:
        lignes = list(base.filter(libelle=libelle, date__month=mois, date__day=jour, date__year__range=(2026, ANNEE_FIN)).order_by('date'))
        if not lignes:
            continue
        JourFerme.objects.filter(pk__in=[ligne.pk for ligne in lignes[1:]]).delete()
        JourFerme.objects.filter(pk=lignes[0].pk).update(annuel=True)


def rendre_ponctuels(apps, schema_editor):
    from datetime import date
    JourFerme = apps.get_model('coptapp', 'JourFerme')
    ExceptionFerie = apps.get_model('coptapp', 'ExceptionFerie')
    for ligne in JourFerme.objects.filter(antenne__isnull=True, cree_par__isnull=True, annuel=True, libelle__in=[f[2] for f in FERIES]):
        levees = set(ExceptionFerie.objects.filter(jour=ligne).values_list('annee', flat=True))
        JourFerme.objects.filter(pk=ligne.pk).update(annuel=False)
        for annee in range(ligne.date.year + 1, ANNEE_FIN + 1):
            if annee not in levees:
                JourFerme.objects.get_or_create(date=date(annee, ligne.date.month, ligne.date.day), antenne=None,
                                                defaults={'libelle': ligne.libelle})


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('coptapp', '0078_preinscription_feries'),
    ]

    operations = [
        migrations.AddField(
            model_name='jourferme',
            name='annuel',
            field=models.BooleanField(default=False),
        ),
        migrations.CreateModel(
            name='ExceptionFerie',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('annee', models.PositiveSmallIntegerField()),
                ('cree_le', models.DateTimeField(default=django.utils.timezone.now)),
                ('cree_par', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+',
                                               to=settings.AUTH_USER_MODEL)),
                ('jour', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='exceptions', to='coptapp.jourferme')),
            ],
            options={
                'verbose_name': "année levée d'un jour férié",
                'verbose_name_plural': 'années levées de jours fériés',
                'ordering': ['jour_id', 'annee'],
            },
        ),
        migrations.AddConstraint(
            model_name='exceptionferie',
            constraint=models.UniqueConstraint(fields=('jour', 'annee'), name='exceptionferie_jour_annee_unique'),
        ),
        migrations.RunPython(rendre_annuels, rendre_ponctuels),
    ]
