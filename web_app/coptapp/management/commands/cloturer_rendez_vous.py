"""Clôture des journées d'accueil (F-20e) : à lancer par cron chaque soir (après PREINSCRIPTION_CLOTURE_HEURE, heure de Kinshasa)."""
from django.core.management.base import BaseCommand

from coptapp.services import preinscriptions as service


class Command(BaseCommand):
    help = ("Marque « absents » les rendez-vous passés non confirmés, fait expirer les absents sans nouvelle date, puis envoie la synthèse "
            "quotidienne aux agents des antennes. --simulation compte sans rien modifier.")

    def add_arguments(self, parser):
        parser.add_argument('--simulation', action='store_true', help="N'écrit rien : affiche les nombres concernés.")

    def handle(self, *args, **options):
        r = service.cloturer_rendez_vous(simulation=options['simulation'])
        if options['simulation']:
            self.stdout.write(f"{r['absentes']} rendez-vous seraient marqués absents, {r['expirees']} pré-enregistrements expireraient.")
            return
        self.stdout.write(f"{r['absentes']} absent(s), {r['expirees']} expiré(s), {r['notifications']} notification(s) de synthèse.")
