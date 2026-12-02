"""Données de présentation des écrans « pré-enregistrements » (F-17, F-17b, F-20d) : remplissage, alertes des modales, propositions de report.

Aucune écriture : seulement des lectures qui s'appuient sur ``calendrier_antenne`` et ``preinscriptions`` (les règles de programmation,
de report et de reprogrammation y restent). Heure de Kinshasa pour tous les jours.
"""
from collections import Counter, namedtuple
from datetime import timedelta

from django.conf import settings
from django.db.models import Count, Max
from django.utils.translation import gettext_lazy as _

from compte.services import droits
from coptapp.models import JourFerme, Preinscription
from coptapp.services import calendrier_antenne as calendrier

# Puces de filtre de « Rendez-vous du jour » : code -> états
FILTRES = {
    'accueillir': ('programmee',),
    'confirmes': ('confirmee',),
    'absents': ('absente',),
    'annules': ('annulee', 'expiree'),
    'tous': ('programmee', 'confirmee', 'absente', 'annulee', 'expiree'),
}
FILTRE_DEFAUT = 'tous'
MOTIFS_ANNULATION = (
    ('deja_membre', _('Déjà membre')),
    ('double', _('Pré-enregistrement en double')),
    ('demande', _('À la demande du demandeur')),
    ('pieces', _("Pièces fausses ou d'une autre personne")),
    ('autre', _('Autre motif')),
)


def _config(antenne):
    return calendrier.config_de(antenne)


def jours_ouvrables_et_fermes(config, nombre=10):
    """Les `nombre` prochains jours (à partir de J+1) qui figurent dans les jours d'ouverture de l'antenne, fermés ou non."""
    aujourdhui = calendrier.jour_local()
    jours, jour = [], aujourdhui
    limite = aujourdhui + timedelta(days=366)
    while len(jours) < nombre and jour < limite:
        jour += timedelta(days=1)
        if jour.weekday() in config.jours_ouverts_liste:
            jours.append(jour)
    return jours


def remplissage(antenne, config, nombre=10):
    """Panneau « Remplissage » : {lignes: [{jour, n, capacite, part, complet, ferme}], total, places}. Information interne."""
    if config is None:
        return {'lignes': [], 'total': 0, 'places': 0}
    jours = jours_ouvrables_et_fermes(config, nombre)
    aujourdhui = calendrier.jour_local()
    horizon = aujourdhui + timedelta(days=config.horizon_jours)
    fermes = calendrier.jours_fermes(antenne.pk, aujourdhui, horizon)
    charge = calendrier.occupation(antenne.pk, aujourdhui, horizon)
    lignes = []
    for jour in jours:
        ferme = jour in fermes
        n = charge[jour]
        part = min(100, round(n * 100 / config.capacite_jour / 5) * 5) if config.capacite_jour else 0
        lignes.append({'jour': jour, 'n': n, 'capacite': config.capacite_jour, 'part': part, 'ferme': ferme,
                       'complet': (not ferme) and n >= config.capacite_jour})
    ouvrables = 0
    jour = aujourdhui
    while jour < horizon:
        jour += timedelta(days=1)
        if calendrier.est_ouvrable(config, jour, fermes):
            ouvrables += 1
    return {'lignes': lignes, 'total': sum(n for d, n in charge.items() if aujourdhui < d <= horizon),
            'places': ouvrables * config.capacite_jour}


def nombre_rendez_vous(antenne, jour, etat='programmee'):
    return Preinscription.objects.filter(antenne=antenne, rendez_vous=jour, etat=etat).count()


def nombre_a_gerer(antenne):
    """Rendez-vous à venir (programmés) d'une antenne : « les N rendez-vous déjà donnés sont gardés »."""
    return Preinscription.objects.filter(antenne=antenne, etat='programmee', rendez_vous__gte=calendrier.jour_local()).count()


def prochain_jour_ouvert(config, apres):
    """Premier jour ouvrable de l'antenne strictement après `apres` (sans tenir compte de la capacité), ou None."""
    fin = apres + timedelta(days=90)
    fermes = calendrier.jours_fermes(config.antenne_id, apres, fin)
    jour = apres
    while jour < fin:
        jour += timedelta(days=1)
        if calendrier.est_ouvrable(config, jour, fermes):
            return jour
    return None


def alerte_capacite(antenne, config, nouvelle):
    """Effet d'une baisse de capacité : {baisse, de, a, jours: [(date, n)]} ; les rendez-vous donnés ne bougent pas."""
    if config is None or nouvelle is None or nouvelle >= config.capacite_jour:
        return None
    aujourdhui = calendrier.jour_local()
    charge = calendrier.occupation(antenne.pk, aujourdhui, aujourdhui + timedelta(days=config.horizon_jours))
    jours = sorted((d, n) for d, n in charge.items() if n > nouvelle and d > aujourdhui)
    return {'de': config.capacite_jour, 'a': nouvelle, 'jours': jours}


def alerte_fermeture(antenne, jour):
    """Effet d'une fermeture exceptionnelle : {jour, n, vers} ; `vers` = premier jour ouvert suivant (ou None)."""
    n = nombre_rendez_vous(antenne, jour)
    config = _config(antenne)
    vers = prochain_jour_ouvert(config, jour) if config and n else None
    return {'jour': jour, 'n': n, 'vers': vers}


def alerte_ferie(jour):
    """Effet d'un jour férié national : {jour, n, antennes}."""
    lignes = Preinscription.objects.filter(rendez_vous=jour, etat='programmee')
    return {'jour': jour, 'n': lignes.count(), 'antennes': lignes.values('antenne_id').distinct().count()}


def rendez_vous_par_jour(jours):
    """{date: nombre de rendez-vous programmés (toutes antennes)} pour les jours donnés (jours fériés)."""
    if not jours:
        return {}
    lignes = (Preinscription.objects.filter(rendez_vous__in=list(jours), etat='programmee').values('rendez_vous')
              .annotate(n=Count('pk')))
    return {ligne['rendez_vous']: ligne['n'] for ligne in lignes}


def proposition_report(pre):
    """Nouvelle date d'un report au bureau, calculée comme ``reporter_au_bureau`` : {date, ordre, complets} ou None si l'horizon est plein.
    `complets` : jours ouvrables complets entre le rendez-vous actuel et la nouvelle date (raison affichée à l'agent)."""
    config = _config(pre.antenne)
    if config is None:
        return None
    aujourdhui = calendrier.jour_local()
    depart = max(pre.rendez_vous, aujourdhui)
    cible = calendrier.prochaine_date_disponible(config, apres=depart, aujourdhui=aujourdhui)
    if cible is None:
        return None
    fermes = calendrier.jours_fermes(config.antenne_id, depart, cible)
    charge = calendrier.occupation(config.antenne_id, depart, cible)
    complets, jour = [], depart
    while jour < cible:
        jour += timedelta(days=1)
        if jour < cible and calendrier.est_ouvrable(config, jour, fermes) and charge[jour] >= config.capacite_jour:
            complets.append(jour)
    dernier = Preinscription.objects.filter(antenne_id=pre.antenne_id, rendez_vous=cible).aggregate(m=Max('ordre'))['m'] or 0
    return {'date': cible, 'ordre': dernier + 1, 'complets': complets}


def date_expiration(instant=None):
    """Date d'expiration d'un demandeur marqué absent (aujourd'hui + ``PREINSCRIPTION_EXPIRATION_JOURS``)."""
    return calendrier.jour_local(instant) + timedelta(days=int(getattr(settings, 'PREINSCRIPTION_EXPIRATION_JOURS', 30)))


def compteurs_filtres(base):
    """Nombres des puces de filtre pour un queryset de rendez-vous d'un jour : {code: n}."""
    par_etat = Counter({ligne['etat']: ligne['n'] for ligne in base.order_by().values('etat').annotate(n=Count('pk'))})
    return {code: sum(par_etat[e] for e in etats) for code, etats in FILTRES.items()}


def nombre_a_accueillir(user):
    """Nombre du menu : rendez-vous d'aujourd'hui encore à accueillir dans l'antenne de l'AT ou du VA ; 0 pour les autres rôles."""
    if not droits.voit_rendez_vous_menu(user):
        return 0
    return Preinscription.objects.filter(antenne__in=droits.antennes_accueil_du_compte(user), rendez_vous=calendrier.jour_local(),
                                         etat='programmee').count()


def feries_nationaux():
    """Tous les fériés nationaux (ponctuels et annuels)."""
    return JourFerme.objects.filter(antenne__isnull=True).select_related('cree_par')


def feries_ponctuels():
    """Fériés nationaux d'une seule date (``annuel`` faux)."""
    return feries_nationaux().filter(annuel=False)


def feries_annuels(aujourdhui):
    """Fériés nationaux annuels, du plus proche au plus lointain. Chaque ligne porte ``prochaine_date`` (prochaine occurrence non levée,
    ou None), ``annees_levees`` (années, de l'année en cours à venir, pour lesquelles le jour est levé ; croissantes)."""
    lignes = list(feries_nationaux().filter(annuel=True).prefetch_related('exceptions'))
    for ligne in lignes:
        ligne.prochaine_date = calendrier.prochaine_occurrence(ligne, aujourdhui)
        ligne.annees_levees = sorted(e.annee for e in ligne.exceptions.all() if e.annee >= aujourdhui.year)
    return sorted(lignes, key=lambda ligne: (ligne.prochaine_date is None, ligne.prochaine_date or aujourdhui, ligne.pk))


ProchainFerie = namedtuple('ProchainFerie', 'libelle date ferie annuel')


def prochain_ferie_national(aujourdhui):
    """Prochain jour férié national à partir d'aujourd'hui (inclus), ponctuel ou annuel, ou None : ``ProchainFerie(libelle, date, ferie, annuel)``."""
    candidats = [ProchainFerie(f.libelle, calendrier.prochaine_occurrence(f, aujourdhui), f, f.annuel)
                 for f in feries_nationaux().filter(annuel=True).prefetch_related('exceptions')]
    ponctuel = feries_ponctuels().filter(date__gte=aujourdhui).order_by('date').first()
    if ponctuel is not None:
        candidats.append(ProchainFerie(ponctuel.libelle, ponctuel.date, ponctuel, False))
    candidats = [c for c in candidats if c.date is not None]
    return min(candidats, key=lambda c: c.date) if candidats else None


def fermetures_a_venir(antenne, aujourdhui):
    """Fermetures exceptionnelles de l'antenne à partir d'aujourd'hui, la plus proche d'abord."""
    return JourFerme.objects.filter(antenne=antenne, date__gte=aujourdhui).select_related('cree_par').order_by('date')


def ferie_du_jour(antenne, jour):
    """Fermeture (férié national, sinon fermeture de l'antenne) qui explique un jour sans rendez-vous, ou None."""
    return calendrier.ferie_national_du(jour) or JourFerme.objects.filter(date=jour, antenne=antenne, annuel=False).first()


def prochain_jour_avec_rendez_vous(antenne, jour):
    """Prochain jour, après `jour`, où l'antenne a des pré-enregistrements (tous états), ou None."""
    return (Preinscription.objects.filter(antenne=antenne, rendez_vous__gt=jour, etat__in=FILTRES['tous'])
            .order_by('rendez_vous').values_list('rendez_vous', flat=True).first())
