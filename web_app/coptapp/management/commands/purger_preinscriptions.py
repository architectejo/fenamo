"""Purge RGPD des pré-enregistrements et de leurs pièces (F-20e). À lancer par cron (chaque nuit ou chaque semaine)."""
from django.core.management.base import BaseCommand, CommandError

from coptapp.services import purge_preinscriptions as service


class Command(BaseCommand):
    help = ("Efface, pièces comprises, les pré-enregistrements absents, annulés ou expirés depuis plus de "
            "PREINSCRIPTION_CONSERVATION_CLOTURE_JOURS jours (90) et les confirmés depuis plus de PREINSCRIPTION_CONSERVATION_CONFIRMEE_JOURS "
            "jours (30). Durées à fixer par la FENAMO. --simulation compte sans effacer.")

    def add_arguments(self, parser):
        parser.add_argument('--simulation', action='store_true', help="N'efface rien : affiche le nombre de pré-enregistrements concernés.")

    def handle(self, *args, **options):
        try:
            r = service.purger_preinscriptions(simulation=options['simulation'])
        except ValueError as erreur:
            raise CommandError(str(erreur))
        if options['simulation']:
            self.stdout.write(f"{r['concernees']} pré-enregistrement(s) seraient purgés.")
            return
        self.stdout.write(f"{r['purgees']} pré-enregistrement(s) purgé(s) sur {r['concernees']} concerné(s), {r['pieces']} pièce(s) effacée(s).")
