"""Attribue l'identifiant F-20 (``<code>/<7 chiffres>``) aux membres qui n'en ont pas encore : ceux dont la coordination vient d'être
codifiée, ou rattachés par une voie qui n'a pas déclenché l'attribution. Ordre : date de création, puis clé primaire. Idempotent.

    python manage.py attribuer_identifiants_membres [--dry-run]

La sortie ne contient que des clés (pk) et des totaux : aucun nom ni identifiant de membre."""
from django.core.management.base import BaseCommand
from django.db.models import F

from coptapp.models import Membre
from coptapp.services.identifiants import attribuer_identifiant, code_de_coordination, coordination_du_membre


class Command(BaseCommand):
    help = "Attribue l'identifiant de membre (F-20) aux membres sans identifiant dont la coordination est codifiée."

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help="n'écrit rien : liste les clés qui recevraient un identifiant")

    def handle(self, *args, dry_run=False, **options):
        membres = (Membre.objects.filter(identifiant__isnull=True).select_related('antenne__coordination', 'province')
                   .order_by(F('updated').asc(nulls_first=True), 'pk'))
        attribuables, sans_coordination = [], 0
        for membre in membres.iterator():
            if code_de_coordination(coordination_du_membre(membre)) is None:
                sans_coordination += 1
            else:
                attribuables.append(membre)
        for membre in attribuables:
            if dry_run:
                self.stdout.write(f'pk {membre.pk} : recevrait un identifiant')
            elif attribuer_identifiant(membre):
                self.stdout.write(f'pk {membre.pk} : identifiant attribué')
        verbe = 'à attribuer' if dry_run else 'attribués'
        self.stdout.write(f'{len(attribuables)} identifiant(s) {verbe} ; {sans_coordination} membre(s) sans coordination codifiée.')
