"""Série temporelle du circuit de validation (graphique en courbes du tableau de bord).

Pour chaque date d'un pas (jour, semaine ou mois), nombre de membres DU PÉRIMÈTRE de l'utilisateur dans chacun des états
saisi, valide_antenne, valide_province, actif, renvoye. Même périmètre et mêmes droits que ``indicateurs_tableau_bord`` : qui voit
les membres voit le graphique ; ED (et tout compte sans lecture des membres) est refusé (PermissionDenied).

Source : ``HistoriqueEtatMembre`` (voir ce modèle pour les limites avant le déploiement). Une date d prend l'état à la FIN du jour d
(ou à l'instant présent pour aujourd'hui). Le périmètre est celui d'AUJOURD'HUI : un membre muté vers une autre antenne est compté
dans la nouvelle pour tout son passé ; un membre supprimé n'apparaît plus.

Une SEULE requête agrège toutes les dates et tous les états (agrégats conditionnels : ni boucle par membre, ni fonction de date
propre à un moteur, donc identique sous SQLite et MySQL).
"""
from datetime import date, datetime, time, timedelta

from django.core.exceptions import PermissionDenied
from django.db.models import Count, Min, Q
from django.utils import timezone

from coptapp.models import HistoriqueEtatMembre
from compte.services.droits import membres_du_perimetre, voit_membres

ETATS_SERIE = ('saisi', 'valide_antenne', 'valide_province', 'actif', 'renvoye')
PERIODES = {'30j': 'jour', '90j': 'semaine', '12m': 'mois', 'tout': 'mois'}
POINTS_MAX = 120  # « tout » : au plus 120 mois (10 ans) de points


class PeriodeInvalide(ValueError):
    """Période inconnue (hors 30j, 90j, 12m, tout) : HTTP 400."""


def _fin_de_mois(jour):
    suivant = date(jour.year + (jour.month == 12), jour.month % 12 + 1, 1)
    return suivant - timedelta(days=1)


def _mois_precedent(jour):
    return date(jour.year - (jour.month == 1), (jour.month - 2) % 12 + 1, 1)


def _dates_mensuelles(aujourdhui, nombre):
    """`nombre` dates, une par mois : fin de chaque mois, et aujourd'hui pour le mois courant."""
    dates, mois = [aujourdhui], date(aujourdhui.year, aujourdhui.month, 1)
    for _ in range(nombre - 1):
        mois = _mois_precedent(mois)
        dates.append(_fin_de_mois(mois))
    return dates[::-1]


def dates_de_la_serie(periode, aujourdhui, premiere_date=None):
    """Dates (croissantes) des points de la période ; `premiere_date` (début de l'historique) borne la période « tout »."""
    if periode == '30j':
        return [aujourdhui - timedelta(days=n) for n in range(29, -1, -1)]
    if periode == '90j':
        return [aujourdhui - timedelta(days=7 * n) for n in range(12, -1, -1)]
    if periode == '12m':
        return _dates_mensuelles(aujourdhui, 12)
    mois = 1
    if premiere_date is not None:
        mois = (aujourdhui.year - premiere_date.year) * 12 + aujourdhui.month - premiere_date.month + 1
    return _dates_mensuelles(aujourdhui, max(1, min(mois, POINTS_MAX)))


def _fin_du_jour(jour, maintenant):
    instant = timezone.make_aware(datetime.combine(jour, time.max))
    return min(instant, maintenant)


def serie(user, periode):
    """Série du circuit pour `user` : {'periode', 'pas', 'dates', 'series', 'derniere_mise_a_jour'}.

    PermissionDenied si `user` ne lit pas les membres (ED, compte inactif) ; PeriodeInvalide si `periode` est inconnue."""
    if periode not in PERIODES:
        raise PeriodeInvalide(periode)
    if not voit_membres(user):
        raise PermissionDenied
    maintenant = timezone.now()
    aujourdhui = timezone.localdate(maintenant)
    historique = HistoriqueEtatMembre.objects.filter(membre__in=membres_du_perimetre(user).values('pk'))
    premiere = None
    if periode == 'tout':
        debut = historique.aggregate(debut=Min('depuis'))['debut']
        premiere = timezone.localdate(debut) if debut else None
    dates = dates_de_la_serie(periode, aujourdhui, premiere)
    annotations = {}
    for i, jour in enumerate(dates):
        instant = _fin_du_jour(jour, maintenant)
        present = Q(depuis__lte=instant) & (Q(jusqu_a__isnull=True) | Q(jusqu_a__gt=instant))
        for etat in ETATS_SERIE:
            annotations[f'p{i}_{etat}'] = Count('pk', filter=present & Q(etat=etat))
    comptes = historique.aggregate(**annotations)
    return {
        'periode': periode,
        'pas': PERIODES[periode],
        'dates': [jour.isoformat() for jour in dates],
        'series': {etat: [comptes[f'p{i}_{etat}'] for i in range(len(dates))] for etat in ETATS_SERIE},
        'derniere_mise_a_jour': maintenant.isoformat(),
    }
