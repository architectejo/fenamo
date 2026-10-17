"""Charge un jeu de données FICTIVES de démonstration (voir ``coptapp.services.donnees_demo``).

    python manage.py charger_donnees_demo                          (idempotente : sans effet si la démo est déjà chargée)
    python manage.py charger_donnees_demo --reinitialiser          (supprime UNIQUEMENT les objets marqués DEMO, puis recharge)
    python manage.py charger_donnees_demo --graine 7 --associations 20 --membres 150 --engins 100
    python manage.py charger_donnees_demo --sans-etalement         (dates toutes récentes, sans historique étalé)
    python manage.py charger_donnees_demo --activer-paiement       (allume aussi F-65 dans la configuration du site)

Écrit dans la base désignée par la configuration (``DATABASE_URL``) : pour ne pas toucher à ``db.sqlite3``, voir docs/donnees-demo.md.
Refuse de tourner si DEBUG est faux (aucune option ne permet de passer outre).
"""
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from coptapp.services import donnees_demo as demo


class Command(BaseCommand):
    help = "Charge des données FICTIVES de démonstration (réservé à DEBUG=True) : associations membres, membres, engins, comptes par rôle."

    def add_arguments(self, parser):
        parser.add_argument('--graine', type=int, default=demo.GRAINE_DEFAUT, help="Graine du hasard (mêmes données à graine égale ; défaut %(default)s).")
        parser.add_argument('--reinitialiser', action='store_true', help="Supprime les seuls objets marqués DEMO puis recharge.")
        parser.add_argument('--associations', type=int, default=12, help="Nombre d'associations membres (défaut %(default)s).")
        parser.add_argument('--membres', type=int, default=60, help="Nombre de membres, hors les 5 porteurs de rôle (défaut %(default)s).")
        parser.add_argument('--engins', type=int, default=40, help="Nombre d'engins (défaut %(default)s).")
        parser.add_argument('--sans-etalement', action='store_true',
                            help="Garde toutes les dates récentes (par défaut, les membres sont étalés sur ~6 mois avec leur historique d'états).")
        parser.add_argument('--activer-paiement', action='store_true',
                            help="Active aussi le paiement en ligne (F-65) dans la configuration du site ; ce réglage n'est pas purgé.")

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Refus : les données de démonstration ne se chargent qu'avec DEBUG=True (jamais en production).")
        w = self.stdout.write
        base = connection.settings_dict
        w(f"Base utilisée : {connection.vendor}, {base.get('NAME')}")
        # Table du cache « limites » (limitation de débit de l'API, D18) : idempotent, sans effet si elle existe déjà.
        call_command('createcachetable', verbosity=0)
        try:
            if options['reinitialiser']:
                supprimes = demo.purger_demo()
                w("Objets de démo supprimés : " + ', '.join(f'{n} {k}' for k, n in supprimes.items()) + '.')
            elif demo.demo_presente():
                w(self.style.WARNING("La démo est déjà chargée : rien n'a été modifié. Pour repartir de zéro : --reinitialiser "
                                     "(de nouveaux mots de passe seront alors affichés)."))
                return
            bilan = demo.charger(options['graine'], options['associations'], options['membres'], options['engins'], options['activer_paiement'],
                                 etaler=not options['sans_etalement'])
        except demo.ErreurDemo as erreur:
            raise CommandError(str(erreur))
        w('')
        w(self.style.SUCCESS(f"Données de démonstration chargées (FICTIVES, graine {bilan.graine})."))
        w('Créés : ' + ', '.join(f'{n} {k}' for k, n in bilan.crees.items()) + '.')
        for objet, raison in bilan.ignores:
            w(self.style.WARNING(f'  Ignoré : {objet} ({raison})'))
        w('')
        w("Mots de passe TEMPORAIRES (affichés une seule fois, à changer à la première connexion ; non conservés) :")
        w(f'{"Identifiant":<12}{"Rôle":<26}Mot de passe')
        for identifiant, libelle, mdp in bilan.secrets:
            w(f'{identifiant:<12}{libelle:<26}{mdp}')
