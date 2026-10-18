"""Historique des états des membres (table ``HistoriqueEtatMembre``), source du graphique du circuit de validation.

Une seule règle : ``enregistrer_etat(pks, etat)`` met les membres dans `etat` À CET INSTANT. Pour chaque membre dont l'intervalle ouvert
n'est pas déjà dans cet état, l'intervalle ouvert est fermé (``jusqu_a`` = maintenant) et un nouveau est ouvert (``depuis`` = maintenant).
Idempotente : appelée deux fois de suite, elle n'écrit rien la deuxième fois. Nombre de requêtes constant, quel que soit le nombre de membres.
"""
from django.db import transaction
from django.utils import timezone

from coptapp.models import HistoriqueEtatMembre


def enregistrer_etat(pks, etat, instant=None, using=None):
    """Ouvre un intervalle `etat` pour les membres `pks` dont l'état enregistré est différent ; retourne le nombre de membres changés."""
    pks = list(pks)
    if not pks:
        return 0
    instant = instant or timezone.now()
    with transaction.atomic(using=using):
        # Verrou sur les intervalles ouverts : deux écritures simultanées sur un même membre se suivent au lieu de s'entremêler
        # (sans effet sous SQLite, qui sérialise déjà les écritures ; la contrainte d'unicité conditionnelle sert de filet).
        base = HistoriqueEtatMembre.objects.using(using) if using else HistoriqueEtatMembre.objects
        ouverts = dict(base.select_for_update().filter(membre_id__in=pks, jusqu_a__isnull=True).order_by('pk').values_list('membre_id', 'etat'))
        a_changer = [pk for pk in pks if ouverts.get(pk) != etat]
        if not a_changer:
            return 0
        base.filter(membre_id__in=a_changer, jusqu_a__isnull=True).update(jusqu_a=instant)
        base.bulk_create(
            [HistoriqueEtatMembre(membre_id=pk, etat=etat, depuis=instant) for pk in a_changer])
    return len(a_changer)
