"""Montants des frais statutaires (F-66) : historique par type, jamais de modification d'une ligne existante.

``fixer_tarif`` (PR et SU seulement) AJOUTE une ligne avec sa date d'effet (aujourd'hui ou plus tard : l'histoire passée ne se réécrit pas) ;
``tarif_en_vigueur`` donne le montant applicable à une date. Chaque fixation est journalisée (F-70).
"""
from datetime import date, datetime

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from compte import roles
from compte.models import JournalAction
from compte.services.droits import profil_de
from compte.services.journal import journaliser
from coptapp.models import TarifFrais

TYPES = tuple(code for code, _libelle in TarifFrais.TYPES)
MONTANT_MAX = 2_000_000_000  # tient dans l'entier positif de la base ; bien au-delà de tout frais réel


def peut_fixer_tarifs(user):
    """PR et SU seulement (§ 5.7, F-66)."""
    profil = profil_de(user)
    return profil.mode == 'su' or (profil.mode == 'nomination' and profil.role == roles.PR)


def tarif_en_vigueur(type_frais, a_la_date=None):
    """Ligne de TarifFrais applicable à `a_la_date` (aujourd'hui par défaut) : la plus récente dont la date d'effet est atteinte ;
    None si aucun montant n'est encore fixé pour ce type."""
    a_la_date = a_la_date or timezone.localdate()
    return TarifFrais.objects.filter(type=type_frais, date_effet__lte=a_la_date).order_by('-date_effet', '-id').first()


@transaction.atomic
def fixer_tarif(auteur, type_frais, montant_cdf, date_effet, decision_reference='', decision_date=None):
    """Ajoute un montant (francs congolais, entier > 0) pour `type_frais` à partir de `date_effet`. PermissionDenied sauf PR et SU ;
    ValidationError si le type est inconnu, le montant invalide, la date passée ou déjà utilisée pour ce type. Journalisé (CREATION :
    avant = montant en vigueur, après = nouveau montant)."""
    if not peut_fixer_tarifs(auteur):
        raise PermissionDenied
    if type_frais not in TYPES:
        raise ValidationError(_('Type de frais inconnu.'), code='type_inconnu')
    if isinstance(montant_cdf, bool) or not isinstance(montant_cdf, int) or not 0 < montant_cdf <= MONTANT_MAX:
        raise ValidationError(_('Le montant doit être un nombre entier de francs congolais, supérieur à zéro.'), code='montant_invalide')
    if not isinstance(date_effet, date) or isinstance(date_effet, datetime) or date_effet < timezone.localdate():
        raise ValidationError(_("La date d'effet ne peut pas être dans le passé."), code='date_passee')
    decision_reference = (decision_reference or '').strip()
    if len(decision_reference) > 100:
        raise ValidationError(_('La référence de la décision est limitée à 100 caractères.'), code='decision_trop_longue')
    if decision_date is not None and (not isinstance(decision_date, date) or isinstance(decision_date, datetime)):
        raise ValidationError(_('Date de décision invalide.'), code='decision_date_invalide')
    en_vigueur = tarif_en_vigueur(type_frais)
    try:
        with transaction.atomic():
            tarif = TarifFrais.objects.create(type=type_frais, montant_cdf=montant_cdf, date_effet=date_effet, auteur=auteur,
                                              decision_reference=decision_reference, decision_date=decision_date)
    except IntegrityError:
        raise ValidationError(_("Un montant existe déjà pour ce type à cette date d'effet."), code='date_deja_utilisee')
    journaliser(auteur, JournalAction.Action.CREATION, tarif,
                avant={'montant_cdf': en_vigueur.montant_cdf, 'date_effet': en_vigueur.date_effet} if en_vigueur else None,
                apres={'type': type_frais, 'montant_cdf': montant_cdf, 'date_effet': date_effet,
                                                'decision_reference': decision_reference, 'decision_date': decision_date}, libelle=str(tarif))
    return tarif
