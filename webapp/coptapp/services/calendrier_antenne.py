"""Calendrier d'accueil d'une antenne (F-17, F-17b, F-20c) : jours ouvrables, première date, capacité, fermetures, reprogrammation.

- Tout se calcule à l'heure de Kinshasa (``FUSEAU``), jamais à celle du serveur.
- Un jour est OUVRABLE si l'antenne l'ouvre (lundi à vendredi par défaut, samedi possible, dimanche jamais), s'il n'est ni férié national
  (F-17b) ni fermé par l'antenne (F-17).
- ``prochaine_date_disponible`` : premier jour ouvrable respectant le délai minimal (à partir de J+1) et dont le nombre de rendez-vous
  (programmés ou confirmés) est inférieur à la capacité ; ``None`` si l'horizon est plein.
- La PROGRAMMATION elle-même (verrou ``select_for_update`` sur la ligne ``ConfigPreinscriptionAntenne``) est faite par
  ``services.preinscriptions`` ; la reprogrammation après une fermeture est faite ici, sous le même verrou.
- Un férié national peut être ANNUEL (``JourFerme.annuel``) : sa ``date`` est l'année de départ, le jour et le mois reviennent chaque année
  sans limite, sauf les années levées (``ExceptionFerie``). Le 29 février ne peut pas être annuel.
- Journal F-70 sans donnée personnelle : les lignes portent le code de suivi, jamais le nom ni le téléphone.
"""
import logging
from collections import Counter
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Max, Prefetch, Q
from django.utils import timezone
from django.utils.translation import gettext as _

from compte.models import JournalAction
from compte.services import droits
from compte.services.journal import journaliser
from coptapp.models import Antenne, ConfigPreinscriptionAntenne, ExceptionFerie, JourFerme, Preinscription

journal = logging.getLogger(__name__)
FUSEAU = ZoneInfo('Africa/Kinshasa')
ETATS_OCCUPANTS = ('programmee', 'confirmee')  # états qui occupent une place du jour
CAPACITE_MIN, CAPACITE_MAX = 1, 2000
DELAI_MIN, DELAI_MAX = 1, 30
HORIZON_MIN, HORIZON_MAX = 1, 180
LIBELLE_MAX = 120


def maintenant():
    return timezone.now()


def jour_local(instant=None):
    """Date du jour à Kinshasa (`instant` : datetime aware, maintenant par défaut)."""
    return timezone.localtime(instant or maintenant(), FUSEAU).date()


class DonneesAccueilInvalides(Exception):
    """Réglage refusé : ``erreurs`` = {champ: message}."""

    def __init__(self, erreurs):
        super().__init__('; '.join(f'{c}: {m}' for c, m in erreurs.items()))
        self.erreurs = erreurs


# ---------------------------------------------------------------- jours ouvrables

def config_de(antenne, creer=False):
    """Configuration d'accueil de l'antenne, ou None (créée fermée si `creer`). Création sûre en concurrence : la contrainte d'unicité
    (une configuration par antenne) départage deux créations simultanées, la perdante relit la ligne de la gagnante."""
    config = ConfigPreinscriptionAntenne.objects.filter(antenne=antenne).first()
    if config is None and creer:
        try:
            with transaction.atomic():
                config = ConfigPreinscriptionAntenne.objects.create(antenne=antenne)
        except IntegrityError:
            config = ConfigPreinscriptionAntenne.objects.get(antenne=antenne)
    return config


def config_verrouillee(antenne):
    """Configuration de l'antenne VERROUILLÉE (``select_for_update``, à appeler dans une transaction), créée fermée si elle n'existe pas."""
    config = config_de(antenne, creer=True)
    return ConfigPreinscriptionAntenne.objects.select_for_update().get(pk=config.pk)


def occurrences_annuelles(ferie, debut, fin):
    """Dates, entre `debut` et `fin` inclus, où le férié annuel `ferie` tombe (année de départ comprise, années levées exclues)."""
    levees = {e.annee for e in ferie.exceptions.all()}
    for annee in range(max(debut.year, ferie.date.year), fin.year + 1):
        if annee in levees:
            continue
        try:
            jour = date(annee, ferie.date.month, ferie.date.day)
        except ValueError:  # 29 février : pas d'occurrence les années non bissextiles
            continue
        if debut <= jour <= fin:
            yield jour


def jours_fermes(antenne_id, debut, fin):
    """Ensemble des dates fermées entre `debut` et `fin` inclus : fériés nationaux (ponctuels et annuels) et fermetures de l'antenne.
    Une seule lecture de ``JourFerme`` (plus celle des années levées)."""
    filtre = (Q(antenne__isnull=True, annuel=True, date__lte=fin)
              | (Q(annuel=False, date__range=(debut, fin)) & (Q(antenne__isnull=True) | Q(antenne_id=antenne_id))))
    fermes = set()
    for ligne in JourFerme.objects.filter(filtre).prefetch_related(Prefetch('exceptions', queryset=ExceptionFerie.objects.all())):
        if ligne.annuel:
            fermes.update(occurrences_annuelles(ligne, debut, fin))
        else:
            fermes.add(ligne.date)
    return fermes


def ferie_national_du(jour):
    """Férié national (ponctuel, sinon annuel non levé cette année-là) qui tombe le `jour`, ou None."""
    ponctuel = JourFerme.objects.filter(date=jour, antenne__isnull=True, annuel=False).first()
    if ponctuel is not None:
        return ponctuel
    return (JourFerme.objects.filter(antenne__isnull=True, annuel=True, date__month=jour.month, date__day=jour.day, date__year__lte=jour.year)
            .exclude(exceptions__annee=jour.year).first())


def prochaine_occurrence(ferie, aujourdhui=None):
    """Prochaine date (aujourd'hui incluse) d'un férié national : celle d'un ponctuel (None si passé) ou la prochaine année non levée d'un annuel."""
    aujourdhui = aujourdhui or jour_local()
    if not ferie.annuel:
        return ferie.date if ferie.date >= aujourdhui else None
    return next(occurrences_annuelles(ferie, aujourdhui, aujourdhui + timedelta(days=366 * 8)), None)


def est_ouvrable(config, jour, fermes=None):
    """Vrai si `jour` est un jour d'accueil de l'antenne de `config`."""
    if jour.weekday() not in config.jours_ouverts_liste:
        return False
    if fermes is None:
        fermes = jours_fermes(config.antenne_id, jour, jour)
    return jour not in fermes


def occupation(antenne_id, debut, fin):
    """Compteur {date: nombre de rendez-vous qui occupent une place}."""
    lignes = (Preinscription.objects.filter(antenne_id=antenne_id, rendez_vous__range=(debut, fin), etat__in=ETATS_OCCUPANTS)
              .values('rendez_vous').annotate(n=Count('pk')))
    return Counter({ligne['rendez_vous']: ligne['n'] for ligne in lignes})


def date_minimale(config, aujourdhui=None, fermes=None):
    """Première date permise par le délai minimal : le ``delai_min_jours``-ième jour ouvrable APRÈS aujourd'hui (donc à partir de J+1)."""
    aujourdhui = aujourdhui or jour_local()
    limite = aujourdhui + timedelta(days=config.horizon_jours * 2 + 30)
    fermes = jours_fermes(config.antenne_id, aujourdhui, limite) if fermes is None else fermes
    compte, jour = 0, aujourdhui
    while jour < limite:
        jour += timedelta(days=1)
        if est_ouvrable(config, jour, fermes):
            compte += 1
            if compte >= config.delai_min_jours:
                return jour
    return None


def prochaine_date_disponible(config, apres=None, aujourdhui=None, etendu=False, charge=None, fermes=None):
    """Premier jour ouvrable libre, ou None si l'horizon est plein.

    `apres` : le résultat est strictement postérieur à cette date (report, reprogrammation). `etendu` : horizon doublé (reprogrammation de
    rendez-vous déjà donnés). `charge` : compteur d'occupation déjà calculé (modifié par l'appelant au fil des affectations). `fermes` : jours
    fermés déjà lus (couvrant jusqu'à la limite + ``horizon * 2 + 30`` jours) pour éviter une requête par appel."""
    aujourdhui = aujourdhui or jour_local()
    limite = aujourdhui + timedelta(days=config.horizon_jours * (2 if etendu else 1))
    if fermes is None:
        fermes = jours_fermes(config.antenne_id, aujourdhui, limite + timedelta(days=config.horizon_jours * 2 + 30))
    premier = date_minimale(config, aujourdhui, fermes)
    if premier is None:
        return None
    jour = max(premier, apres + timedelta(days=1)) if apres else premier
    charge = occupation(config.antenne_id, jour, limite) if charge is None else charge
    while jour <= limite:
        if est_ouvrable(config, jour, fermes) and charge[jour] < config.capacite_jour:
            return jour
        jour += timedelta(days=1)
    return None


def prochaine_date(antenne, aujourdhui=None):
    """Prochaine date offerte par l'antenne (liste publique) ; None si l'accueil est fermé ou complet."""
    config = config_de(antenne)
    if config is None or not config.actif:
        return None
    return prochaine_date_disponible(config, aujourdhui=aujourdhui)


def antennes_ouvertes(coordination=None, aujourdhui=None):
    """Liste de dicts {antenne, config, prochaine_date} des antennes dont l'accueil est ouvert (``prochaine_date`` None : complet).
    Ne donne JAMAIS la capacité aux appelants publics : l'API n'expose que ``prochaine_date``."""
    configs = ConfigPreinscriptionAntenne.objects.filter(actif=True).select_related('antenne', 'antenne__coordination').order_by('antenne__nom')
    if coordination is not None:
        configs = configs.filter(antenne__coordination=coordination)
    return [{'antenne': c.antenne, 'config': c, 'prochaine_date': prochaine_date_disponible(c, aujourdhui=aujourdhui)} for c in configs]


# ---------------------------------------------------------------- configuration (F-17)

def _entier(valeur, nom, mini, maxi, erreurs):
    try:
        nombre = int(valeur)
        if isinstance(valeur, bool) or not mini <= nombre <= maxi:
            raise ValueError
        return nombre
    except (TypeError, ValueError):
        erreurs[nom] = f'Un nombre entier de {mini} à {maxi} est attendu.'
        return None


def _jours(valeur, erreurs):
    if isinstance(valeur, str):
        valeur = [v for v in valeur.split(',') if v.strip()]
    try:
        jours = sorted({int(j) for j in valeur})
    except (TypeError, ValueError):
        erreurs['jours_ouverts'] = 'Jours invalides.'
        return None
    if not jours or any(j < 0 or j > 5 for j in jours):
        erreurs['jours_ouverts'] = _("Choisir au moins un jour, du lundi au samedi : le dimanche est toujours fermé.")
        return None
    return ','.join(str(j) for j in jours)


CHAMPS_CONFIG = ('actif', 'capacite_jour', 'jours_ouverts', 'delai_min_jours', 'horizon_jours', 'adresse_bureau', 'horaires')


def _instantane(config):
    return {c: getattr(config, c) for c in CHAMPS_CONFIG}


@transaction.atomic
def configurer_accueil(auteur, antenne, donnees):
    """F-17 : enregistre les réglages fournis dans `donnees` (clés de ``CHAMPS_CONFIG``, toutes facultatives). PermissionDenied sans droit ;
    DonneesAccueilInvalides si une valeur est refusée (rien n'est écrit). Une baisse de capacité NE déplace PAS les rendez-vous donnés.
    Un accueil actif a toujours une adresse de bureau (affichée au demandeur) : tout réglage qui laisserait un accueil actif sans adresse est refusé. Journalisé. Retourne la configuration."""
    if not droits.peut_configurer_accueil(auteur, antenne):
        raise PermissionDenied
    config = config_verrouillee(antenne)
    avant = _instantane(config)
    erreurs = {}
    if 'actif' in donnees:
        config.actif = bool(donnees['actif'])
    if 'capacite_jour' in donnees and (v := _entier(donnees['capacite_jour'], 'capacite_jour', CAPACITE_MIN, CAPACITE_MAX, erreurs)) is not None:
        config.capacite_jour = v
    if 'delai_min_jours' in donnees and (v := _entier(donnees['delai_min_jours'], 'delai_min_jours', DELAI_MIN, DELAI_MAX, erreurs)) is not None:
        config.delai_min_jours = v
    if 'horizon_jours' in donnees and (v := _entier(donnees['horizon_jours'], 'horizon_jours', HORIZON_MIN, HORIZON_MAX, erreurs)) is not None:
        config.horizon_jours = v
    if 'jours_ouverts' in donnees and (v := _jours(donnees['jours_ouverts'], erreurs)) is not None:
        config.jours_ouverts = v
    for champ, maxi in (('adresse_bureau', 255), ('horaires', 120)):
        if champ in donnees:
            texte = ' '.join(str(donnees[champ] or '').split())
            if len(texte) > maxi:
                erreurs[champ] = f'{maxi} caractères au plus.'
            else:
                setattr(config, champ, texte)
    if config.actif and not config.adresse_bureau:
        erreurs['adresse_bureau'] = "L'adresse du bureau est obligatoire pour ouvrir le pré-enregistrement."
    if erreurs:
        raise DonneesAccueilInvalides(erreurs)
    config.modifie_par = auteur
    config.save()
    apres = _instantane(config)
    if apres != avant:
        journaliser(auteur, JournalAction.Action.MODIFICATION, config, avant=avant, apres=apres, libelle=antenne.nom or str(antenne.pk),
                    motif="Accueil des pré-enregistrements (F-17)", coordination=antenne.coordination)
    return config


# ---------------------------------------------------------------- fermetures et fériés (F-17, F-17b)

def _libelle(libelle):
    texte = ' '.join(str(libelle or '').split())
    if not texte or len(texte) > LIBELLE_MAX:
        raise DonneesAccueilInvalides({'libelle': f'Un libellé de 1 à {LIBELLE_MAX} caractères est obligatoire.'})
    return texte


def _date(valeur):
    if isinstance(valeur, datetime):
        return valeur.date()
    if isinstance(valeur, date):
        return valeur
    try:
        return date.fromisoformat(str(valeur))
    except ValueError:
        raise DonneesAccueilInvalides({'date': 'Date invalide.'})


def _refuser_dimanche(jour):
    """Le dimanche est toujours fermé : une fermeture exceptionnelle ou un jour férié ce jour-là n'a pas de sens (refus clair)."""
    if jour.weekday() == 6:
        raise DonneesAccueilInvalides({'date': _("Le dimanche est toujours fermé : choisissez un autre jour.")})


@transaction.atomic
def ajouter_fermeture(auteur, antenne, jour, libelle):
    """F-17 : ferme l'antenne un jour donné et reprogramme les rendez-vous de ce jour. Retourne ``(JourFerme, rapport)`` ; le rapport est celui de
    ``reprogrammer_jour``. PermissionDenied sans droit ; DonneesAccueilInvalides (date passée ou déjà fermée, libellé)."""
    if not droits.peut_configurer_accueil(auteur, antenne):
        raise PermissionDenied
    jour, libelle = _date(jour), _libelle(libelle)
    if jour < jour_local():
        raise DonneesAccueilInvalides({'date': 'Une fermeture ne peut pas être dans le passé.'})
    _refuser_dimanche(jour)
    config = config_verrouillee(antenne)
    if jour in jours_fermes(antenne.pk, jour, jour):
        raise DonneesAccueilInvalides({'date': 'Ce jour est déjà fermé.'})
    ferme = JourFerme.objects.create(date=jour, antenne=antenne, libelle=libelle, cree_par=auteur)
    journaliser(auteur, JournalAction.Action.CREATION, ferme, apres={'date': jour, 'antenne': antenne.pk}, libelle=libelle,
                motif='Fermeture exceptionnelle (F-17)', antenne=antenne, coordination=antenne.coordination)
    return ferme, reprogrammer_jour(config, jour, auteur=auteur, motif=f'Fermeture : {libelle}')


@transaction.atomic
def retirer_fermeture(auteur, ferme):
    """F-17 : retire une fermeture d'antenne (les rendez-vous déjà reprogrammés ne reviennent pas). Journalisé."""
    if ferme.antenne_id is None or not droits.peut_configurer_accueil(auteur, ferme.antenne):
        raise PermissionDenied
    journaliser(auteur, JournalAction.Action.SUPPRESSION_DEFINITIVE, ferme, avant={'date': ferme.date, 'antenne': ferme.antenne_id},
                libelle=ferme.libelle, motif='Fermeture retirée (F-17)', antenne=ferme.antenne, coordination=ferme.antenne.coordination)
    ferme.delete()


def _reprogrammer_feries(jours, auteur, libelle):
    """Reprogramme, antenne par antenne, les rendez-vous programmés des `jours` devenus fériés. Retourne la liste des rapports."""
    rapports = []
    for jour in jours:
        antennes = Preinscription.objects.filter(rendez_vous=jour, etat='programmee').values_list('antenne_id', flat=True).distinct()
        for config in ConfigPreinscriptionAntenne.objects.select_for_update().filter(antenne_id__in=list(antennes)).select_related('antenne'):
            rapports.append(reprogrammer_jour(config, jour, auteur=auteur, motif=f'Jour férié : {libelle}'))
    return rapports


def _jours_a_reprogrammer(ferie, aujourdhui=None):
    """Occurrences d'un férié encore dans l'horizon des rendez-vous (au plus 2 x l'horizon maximal, reprogrammation étendue comprise)."""
    aujourdhui = aujourdhui or jour_local()
    fin = aujourdhui + timedelta(days=HORIZON_MAX * 2 + 1)
    if ferie.annuel:
        return list(occurrences_annuelles(ferie, aujourdhui, fin))
    return [ferie.date] if aujourdhui <= ferie.date <= fin else []


@transaction.atomic
def ajouter_ferie(auteur, jour, libelle, annuel=False):
    """F-17b : ajoute un jour férié national (VN, PR, SU) et reprogramme, antenne par antenne, les rendez-vous de ce jour. Retourne
    ``(JourFerme, [rapport par antenne])``.

    `annuel` : le jour férié revient chaque année (``jour`` = année de départ, aujourd'hui ou plus tard). Refusés : date passée, doublon
    (ponctuel ou annuel, même jour et même mois), 29 février annuel. Un férié annuel un dimanche est accepté (il tombera d'autres jours
    les années suivantes) ; un férié ponctuel un dimanche est refusé."""
    if not droits.peut_gerer_feries(auteur):
        raise PermissionDenied
    jour, libelle = _date(jour), _libelle(libelle)
    if jour < jour_local():
        raise DonneesAccueilInvalides({'date': 'Un jour férié ne peut pas être ajouté dans le passé.'})
    nationaux = JourFerme.objects.filter(antenne__isnull=True)
    if annuel:
        if (jour.month, jour.day) == (2, 29):
            raise DonneesAccueilInvalides({'date': "Le 29 février ne peut pas être un jour férié annuel : ajoutez-le pour chaque année bissextile."})
        if (nationaux.filter(date=jour).exists()
                or nationaux.filter(annuel=True, date__month=jour.month, date__day=jour.day).exists()
                or nationaux.filter(annuel=False, date__gte=jour, date__month=jour.month, date__day=jour.day).exists()):
            raise DonneesAccueilInvalides({'date': 'Ce jour férié existe déjà (ponctuel ou annuel).'})
    else:
        _refuser_dimanche(jour)
        if nationaux.filter(date=jour).exists() or ferie_national_du(jour) is not None:
            raise DonneesAccueilInvalides({'date': 'Ce jour férié existe déjà.'})
    ferie = JourFerme.objects.create(date=jour, antenne=None, libelle=libelle, annuel=bool(annuel), cree_par=auteur)
    journaliser(auteur, JournalAction.Action.CREATION, ferie, apres={'date': jour, 'national': True, 'annuel': bool(annuel)}, libelle=libelle,
                motif='Jour férié annuel (F-17b)' if annuel else 'Jour férié (F-17b)')
    return ferie, _reprogrammer_feries(_jours_a_reprogrammer(ferie), auteur, libelle)


@transaction.atomic
def retirer_ferie(auteur, ferie):
    """F-17b : retire un jour férié national (VN, PR, SU) ; pour un férié annuel, il est retiré POUR TOUTES LES ANNÉES (voir
    ``lever_ferie_annee`` pour une seule année). Journalisé."""
    if ferie.antenne_id is not None or not droits.peut_gerer_feries(auteur):
        raise PermissionDenied
    journaliser(auteur, JournalAction.Action.SUPPRESSION_DEFINITIVE, ferie,
                avant={'date': ferie.date, 'national': True, 'annuel': ferie.annuel}, libelle=ferie.libelle,
                motif='Jour férié annuel retiré pour toutes les années (F-17b)' if ferie.annuel else 'Jour férié retiré (F-17b)')
    ferie.delete()


def _occurrence_de_annee(ferie, annee):
    """(année, date de l'occurrence) de `ferie` en `annee`, après contrôle (férié national annuel, pas avant l'année de départ)."""
    if not ferie.annuel or ferie.antenne_id is not None:
        raise DonneesAccueilInvalides({'annee': "Seul un jour férié annuel se lève pour une année."})
    try:
        annee = int(annee)
    except (TypeError, ValueError, OverflowError):
        raise DonneesAccueilInvalides({'annee': 'Année invalide.'})
    courante = jour_local().year
    if not courante - 1 <= annee <= courante + 10:
        raise DonneesAccueilInvalides({'annee': "Année invalide : entre %d et %d." % (courante - 1, courante + 10)})
    jour = date(annee, ferie.date.month, ferie.date.day)
    if annee < ferie.date.year:
        raise DonneesAccueilInvalides({'annee': "Ce jour férié ne commence qu'en %d." % ferie.date.year})
    return annee, jour


@transaction.atomic
def lever_ferie_annee(auteur, ferie, annee):
    """F-17b : lève un férié national ANNUEL pour la seule année `annee` (le jour redevient ouvrable cette année-là ; les autres années
    ne changent pas). Refusé si l'occurrence est passée ou déjà levée. Retourne l'``ExceptionFerie``. Les rendez-vous ne bougent pas.
    Journalisé."""
    if ferie.antenne_id is not None or not droits.peut_gerer_feries(auteur):
        raise PermissionDenied
    annee, jour = _occurrence_de_annee(ferie, annee)
    if jour < jour_local():
        raise DonneesAccueilInvalides({'annee': 'Ce jour est déjà passé : rien à lever.'})
    exception, cree = ExceptionFerie.objects.get_or_create(jour=ferie, annee=annee, defaults={'cree_par': auteur})
    if not cree:
        raise DonneesAccueilInvalides({'annee': 'Ce jour férié est déjà levé cette année-là.'})
    journaliser(auteur, JournalAction.Action.MODIFICATION, ferie, avant={'annee': annee, 'ferie': True}, apres={'annee': annee, 'ferie': False},
                libelle=ferie.libelle, motif=f'Jour férié levé pour {annee} seulement (F-17b)')
    return exception


@transaction.atomic
def retablir_ferie_annee(auteur, ferie, annee):
    """F-17b : annule une levée (le jour redevient férié cette année-là) et reprogramme les rendez-vous de ce jour. Retourne la liste
    des rapports par antenne. Refusé si l'année n'est pas levée ou si le jour est passé."""
    if ferie.antenne_id is not None or not droits.peut_gerer_feries(auteur):
        raise PermissionDenied
    annee, jour = _occurrence_de_annee(ferie, annee)
    if jour < jour_local():
        raise DonneesAccueilInvalides({'annee': 'Ce jour est déjà passé.'})
    supprimees, _detail = ExceptionFerie.objects.filter(jour=ferie, annee=annee).delete()
    if not supprimees:
        raise DonneesAccueilInvalides({'annee': "Ce jour férié n'est pas levé cette année-là."})
    journaliser(auteur, JournalAction.Action.MODIFICATION, ferie, avant={'annee': annee, 'ferie': False}, apres={'annee': annee, 'ferie': True},
                libelle=ferie.libelle, motif=f'Jour férié rétabli pour {annee} (F-17b)')
    return _reprogrammer_feries([jour], auteur, ferie.libelle)


# ---------------------------------------------------------------- reprogrammation (F-20c)

@transaction.atomic
def reprogrammer_jour(config, jour, auteur=None, motif='', aujourdhui=None):
    """Déplace les rendez-vous programmés de `jour` (devenu fermé) vers les prochains jours libres, EN GARDANT L'ORDRE (par ordre
    croissant ; ils passent après les rendez-vous déjà inscrits ces jours-là). Verrouille la configuration. Chaque rendez-vous déplacé est
    journalisé (code de suivi seulement). Retourne ``{'deplaces': n, 'sans_date': [codes]}`` : ``sans_date`` = rendez-vous qu'aucun jour
    libre de l'horizon doublé n'a pu accueillir (laissés en place, à traiter par un agent)."""
    config = ConfigPreinscriptionAntenne.objects.select_for_update().get(pk=config.pk)
    aujourdhui = aujourdhui or jour_local()
    a_deplacer = list(Preinscription.objects.select_for_update().filter(antenne_id=config.antenne_id, rendez_vous=jour, etat='programmee')
                      .order_by('ordre', 'pk'))
    rapport = {'deplaces': 0, 'sans_date': []}
    if not a_deplacer:
        return rapport
    limite = aujourdhui + timedelta(days=config.horizon_jours * 2)
    charge = occupation(config.antenne_id, jour, limite)
    fermes = jours_fermes(config.antenne_id, aujourdhui, limite + timedelta(days=config.horizon_jours * 2 + 30))  # une seule lecture
    ordres = {d: n for d, n in Preinscription.objects.filter(antenne_id=config.antenne_id, rendez_vous__range=(jour, limite))
              .values('rendez_vous').annotate(n=Max('ordre')).values_list('rendez_vous', 'n')}
    for pre in a_deplacer:
        cible = prochaine_date_disponible(config, apres=jour, aujourdhui=aujourdhui, etendu=True, charge=charge, fermes=fermes)
        if cible is None:
            rapport['sans_date'].append(pre.code_suivi)
            continue
        avant = {'rendez_vous': pre.rendez_vous, 'ordre': pre.ordre}
        ordres[cible] = ordres.get(cible, 0) + 1
        charge[cible] += 1
        Preinscription.objects.filter(pk=pre.pk).update(rendez_vous=cible, ordre=ordres[cible],
                                                        rendez_vous_initial=pre.rendez_vous_initial or pre.rendez_vous)
        journaliser(auteur, JournalAction.Action.MODIFICATION, pre, avant=avant, apres={'rendez_vous': cible, 'ordre': ordres[cible]},
                    libelle=pre.code_suivi, motif=motif or 'Reprogrammation (F-20c)', antenne=config.antenne,
                    coordination=config.antenne.coordination)
        rapport['deplaces'] += 1
    return rapport

