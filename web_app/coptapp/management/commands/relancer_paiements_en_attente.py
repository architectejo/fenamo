"""Relance des paiements en attente (cron, toutes les 5 à 15 minutes) : revérification chez le fournisseur, puis expiration après le délai."""
from django.core.management.base import BaseCommand

from coptapp.services.paiement import relancer_paiements_en_attente


class Command(BaseCommand):
    help = ("Revérifie chaque paiement initié ou en attente auprès du fournisseur ; ceux sans issue après PAIEMENT_DELAI_EXPIRATION_MINUTES "
            "passent à « expiré ».")

    def handle(self, *args, **options):
        c = relancer_paiements_en_attente()
        self.stdout.write(f"{c['verifies']} paiement(s) vérifié(s) : {c['reussis']} réussi(s), {c['echoues']} échoué(s), "
                          f"{c['expires']} expiré(s), {c['erreurs']} erreur(s) du fournisseur.")
