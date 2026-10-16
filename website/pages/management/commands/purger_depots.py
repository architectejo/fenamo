"""Efface les pièces d'adhésion abandonnées (S-04) : déposées sur le serveur du site entre deux étapes puis jamais envoyées.

À lancer par cron (par exemple toutes les heures) : `python manage.py purger_depots`. Les dépôts sont aussi purgés
à chaque nouveau dépôt de pièce ; cette commande couvre le cas où plus personne ne dépose rien.
"""
from django.core.management.base import BaseCommand

from services import adhesion


class Command(BaseCommand):
    help = "Efface les pièces d'adhésion déposées depuis plus de DEPOTS_DUREE_MAX secondes (dépôts abandonnés)."

    def add_arguments(self, parser):
        parser.add_argument("--age-max", type=int, default=None, help="Âge maximal en secondes (défaut : DEPOTS_DUREE_MAX ; 0 efface tout).")

    def handle(self, *args, **options):
        efface = adhesion.purger_depots(options["age_max"])
        self.stdout.write(f"{efface} pièce(s) abandonnée(s) effacée(s).")
