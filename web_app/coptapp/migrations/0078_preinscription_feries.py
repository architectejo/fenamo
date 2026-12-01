"""F-17b : jours fériés nationaux de la RDC préchargés pour les années 2026 à 2032.

LISTE À FAIRE VALIDER PAR LA FENAMO : elle ne reprend que les fêtes légales à date fixe (Code du travail et textes sur les jours
fériés légaux). Les jours variables (ex. fêtes religieuses fixées par décret) et les jours exceptionnels décrétés (deuil national…) sont à
ajouter par un VN, un PR ou un SU depuis l'écran des jours fériés.

Le 6 avril et le 2 août ne sont pas des jours fériés en RDC (précision de la FENAMO, 2026-12-01) : ils ne sont pas préchargés. Le 1er août
(« Fête des parents ») est retenu. Les libellés des 16 et 17 janvier sont ceux des textes consultés ; à aligner si la FENAMO les nomme
autrement. Aucun libellé n'est inventé ici.
"""
from datetime import date

from django.db import migrations

ANNEES = range(2026, 2033)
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


def precharger(apps, schema_editor):
    JourFerme = apps.get_model('coptapp', 'JourFerme')
    for annee in ANNEES:
        for mois, jour, libelle in FERIES:
            JourFerme.objects.get_or_create(date=date(annee, mois, jour), antenne=None, defaults={'libelle': libelle})


def retirer(apps, schema_editor):
    JourFerme = apps.get_model('coptapp', 'JourFerme')
    JourFerme.objects.filter(antenne__isnull=True, cree_par__isnull=True, libelle__in=[f[2] for f in FERIES],
                             date__year__in=list(ANNEES)).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('coptapp', '0077_preinscription_schema'),
    ]

    operations = [
        migrations.RunPython(precharger, retirer),
    ]
