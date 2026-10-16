"""Purge des vérifications publiques anciennes (comptage sans identité, conservation limitée). À lancer par cron."""
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from coptapp.models import VerificationPublique


class Command(BaseCommand):
    help = ("Supprime les lignes de VerificationPublique plus anciennes que --jours (réglage VERIFICATIONS_CONSERVATION_JOURS, "
            "365 par défaut). --dry-run compte sans supprimer.")

    def add_arguments(self, parser):
        parser.add_argument('--jours', type=int, default=None, help='Durée de conservation en jours (au moins 1).')
        parser.add_argument('--dry-run', action='store_true', help="N'efface rien : affiche le nombre de lignes concernées.")

    def handle(self, *args, **options):
        jours = options['jours'] if options['jours'] is not None else int(getattr(settings, 'VERIFICATIONS_CONSERVATION_JOURS', 365))
        if jours < 1:
            raise CommandError('--jours doit valoir au moins 1.')
        anciennes = VerificationPublique.objects.filter(horodatage__lt=timezone.now() - timedelta(days=jours))
        nombre = anciennes.count()
        if options['dry_run']:
            self.stdout.write(f'{nombre} vérification(s) seraient supprimées (plus de {jours} jours).')
            return
        anciennes.delete()
        self.stdout.write(f'{nombre} vérification(s) supprimée(s) (plus de {jours} jours).')
