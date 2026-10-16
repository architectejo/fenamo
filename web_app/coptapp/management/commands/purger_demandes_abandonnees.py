"""Purge RGPD des demandes d'adhésion du site refusées ou abandonnées, et de leurs pièces. À lancer par cron (une fois par mois suffit)."""
from django.core.management.base import BaseCommand, CommandError

from coptapp.services import purge_demandes as service


class Command(BaseCommand):
    help = ("Supprime les demandes d'adhésion du site renvoyées ou supprimées, sans changement depuis plus de --mois mois (réglage "
            "DEMANDES_ABANDONNEES_CONSERVATION_MOIS, 12 par défaut : durée à fixer par la FENAMO), avec leurs pièces. --dry-run compte sans supprimer.")

    def add_arguments(self, parser):
        parser.add_argument('--mois', type=int, default=None, help='Durée de conservation en mois (au moins 1).')
        parser.add_argument('--dry-run', action='store_true', help="N'efface rien : affiche le nombre de demandes concernées.")

    def handle(self, *args, **options):
        try:
            r = service.purger_demandes_abandonnees(mois=options['mois'], simulation=options['dry_run'])
        except ValueError as erreur:
            raise CommandError(str(erreur))
        mois = options['mois'] if options['mois'] is not None else service.duree_conservation_mois()
        if options['dry_run']:
            self.stdout.write(f"{r['concernees']} demande(s) seraient purgées (sans changement depuis plus de {mois} mois).")
            return
        self.stdout.write(f"{r['purgees']} demande(s) purgée(s) sur {r['concernees']} concernée(s), {r['pieces']} pièce(s) effacée(s), "
                          f"{r['conservees']} conservée(s) car rattachées à des données (plus de {mois} mois).")
