"""Simule le rappel du fournisseur de SIMULATION pour un paiement (développement seulement, DEBUG=True)."""
import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from coptapp.models import Paiement
from coptapp.services.paiement import PaiementErreur, traiter_rappel
from coptapp.services.paiement.simulation import ENTETE_SIGNATURE, signer


class Command(BaseCommand):
    help = "Pose l'issue (reussi ou echoue) d'un paiement de simulation puis rejoue le rappel signé par le chemin normal. DEBUG=True seulement."

    def add_arguments(self, parser):
        parser.add_argument('reference', help='Référence interne du paiement (PAY-...).')
        parser.add_argument('issue', choices=['reussi', 'echoue'])

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('Commande réservée au développement (DEBUG=True).')
        try:
            paiement = Paiement.objects.get(reference=options['reference'])
        except Paiement.DoesNotExist:
            raise CommandError('Paiement inconnu.')
        if paiement.fournisseur != 'simulation':
            raise CommandError("Ce paiement n'est pas un paiement de simulation.")
        Paiement.objects.filter(pk=paiement.pk, statut__in=('initie', 'en_attente', 'expire')).update(issue_simulee=options['issue'])
        corps = json.dumps({'reference': paiement.reference}).encode()
        try:
            resultat = traiter_rappel(corps, {ENTETE_SIGNATURE: signer(corps)}, fournisseur='simulation')
        except PaiementErreur as erreur:
            raise CommandError(f'Rappel refusé : {erreur}')
        self.stdout.write(f'Paiement {resultat.reference} : {resultat.statut}.')
