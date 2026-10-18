"""Compresse sans perte visible les fichiers déjà enregistrés (images : métadonnées EXIF/GPS retirées ; PDF allégés)."""
from django.core.management.base import BaseCommand, CommandError

from coptapp.services.compression_existants import compresser_existants


def _mo(octets):
    return f'{octets / 1024 / 1024:.2f} Mo'


class Command(BaseCommand):
    help = ("Simulation par défaut : affiche le gain possible sans rien écrire. --appliquer remplace les fichiers en place et "
            "exige --sauvegarde-faite (copie de media/, media_prive/ et de la base faite avant). Rejouable : un fichier déjà "
            "compressé ne change plus. Passage cron conseillé : compresse aussi les PDF trop lourds ou trop longs pour le dépôt "
            "(nettoyés au dépôt, compressés ici).")

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help="Simulation (comportement par défaut).")
        parser.add_argument('--appliquer', action='store_true', help="Remplacer réellement les fichiers (exige --sauvegarde-faite).")
        parser.add_argument('--sauvegarde-faite', action='store_true',
                            help="Confirme qu'une sauvegarde de media/, media_prive/ et de la base existe.")
        parser.add_argument('--sauvegarde', action='store_true',
                            help="Avec --appliquer : copie datée de chaque fichier avant remplacement, dans sauvegardes_compression/ "
                                 "(hors de media/). Se supprime à la main une fois le résultat vérifié.")
        parser.add_argument('--limite', type=int, help="Nombre maximal de fichiers examinés.")
        parser.add_argument('--modele', help="Un seul modèle (ex. Membre ou coptapp.Membre).")
        parser.add_argument('--champ', help="Un seul champ (ex. fiche_id).")

    def handle(self, *args, **options):
        if options['appliquer'] and options['dry_run']:
            raise CommandError("--appliquer et --dry-run s'excluent.")
        if options['appliquer'] and not options['sauvegarde_faite']:
            raise CommandError("Refusé : faites d'abord une sauvegarde de media/, media_prive/ et de la base "
                               "(docs/exploitation-pieces-privees-et-mobile.md § 4), puis ajoutez --sauvegarde-faite.")
        if options['sauvegarde'] and not options['appliquer']:
            raise CommandError("--sauvegarde s'utilise avec --appliquer.")
        if options['limite'] is not None and options['limite'] < 1:
            raise CommandError('--limite doit être un entier positif.')
        appliquer = options['appliquer']
        bilan = compresser_existants(appliquer=appliquer, limite=options['limite'], modele=options['modele'], champ=options['champ'],
                                    sauvegarde=options['sauvegarde'])
        prefixe = '' if appliquer else 'Simulation (rien écrit) : '
        for etiquette, ligne in bilan['champs'].items():
            if ligne['examines'] or ligne['ignores'] or ligne['erreurs']:
                self.stdout.write(f"  {etiquette} : {ligne['examines']} examiné(s), {ligne['modifies']} à modifier, "
                                  f"{ligne['ignores']} ignoré(s), {ligne['erreurs']} invalide(s), "
                                  f"{_mo(ligne['avant'])} -> {_mo(ligne['apres'])}")
        t = bilan['total']
        gain = t['avant'] - t['apres']
        self.stdout.write(f"{prefixe}{t['examines']} fichier(s) examiné(s), {t['modifies']} {'modifié(s)' if appliquer else 'à modifier'}, "
                          f"gain {_mo(gain)} sur {_mo(t['avant'])}.")
        if bilan['sauvegarde']:
            self.stdout.write(f"Copies des fichiers remplacés : {bilan['sauvegarde']}")
        if not appliquer and t['modifies']:
            self.stdout.write("Pour appliquer : python manage.py compresser_fichiers_existants --appliquer --sauvegarde-faite")
