"""Paiement en ligne des frais statutaires (F-65, F-66) : initiation, confirmation idempotente, rappels, expiration.

Règles :
- le MONTANT vient de ``tarifs.tarif_en_vigueur`` (jamais d'une requête) ; ``initier_paiement`` n'accepte aucun montant ;
- l'interrupteur F-65 (``Config.paiement_en_ligne_actif``) doit être allumé pour INITIER ; il n'empêche pas de confirmer un paiement déjà lancé ;
- un rappel n'est jamais cru : sa signature est vérifiée par l'adaptateur, puis l'état est REVÉRIFIÉ auprès du fournisseur avant toute écriture ;
- ``reussi`` et ``echoue`` sont définitifs : un rappel rejoué n'a aucun effet de plus (une seule ligne de journal, un seul effet) ;
  ``expire`` peut encore passer à ``reussi`` (argent reçu après le délai) ;
- le numéro de téléphone n'est jamais stocké ni journalisé en entier.
"""
import logging
import re
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from compte.models import JournalAction
from compte.services.journal import journaliser
from coptapp.models import AssociationMembre, Paiement
from coptapp.services.tarifs import tarif_en_vigueur

from .erreurs import (FournisseurIndisponible, PaiementDejaEffectue, PaiementDesactive, PaiementEnCours, PaiementIntrouvable, TarifAbsent,
                      TelephoneInvalide)
from .fournisseurs import obtenir_fournisseur

journal = logging.getLogger(__name__)
DEVISE = 'CDF'
DELAI_EXPIRATION_MINUTES = 60
TERMINAUX = ('reussi', 'echoue')
EN_COURS = ('initie', 'en_attente')
_TELEPHONE = re.compile(r'^\+243[1-9]\d{8}$')
# Frais composant le paiement d'un type (art. 9 : l'adhésion se règle avec les frais d'enregistrement).
COMPOSANTES = {'adhesion': ('enregistrement', 'adhesion')}


def paiement_en_ligne_actif():
    """État de l'interrupteur F-65 (désactivé par défaut)."""
    from virtrine.models import Config
    return bool(Config.instance().paiement_en_ligne_actif)


def normaliser_telephone(telephone):
    """Numéro au format ``+243`` suivi de 9 chiffres (espaces, points et tirets tolérés) ; TelephoneInvalide sinon."""
    nettoye = re.sub(r'[\s.\-()]', '', str(telephone or ''))
    if not _TELEPHONE.match(nettoye):
        raise TelephoneInvalide('Numéro de téléphone invalide : format +243 suivi de 9 chiffres.')
    return nettoye


def masquer_telephone(telephone):
    """``+243812345678`` -> ``+24381*****78`` : l'opérateur et les deux derniers chiffres seulement."""
    return telephone[:6] + '*' * (len(telephone) - 8) + telephone[-2:]


def montant_du(type_frais):
    """Montant (CDF) dû pour `type_frais`, calculé par ``tarif_en_vigueur`` ; TarifAbsent si un des tarifs n'est pas fixé."""
    total = 0
    for composante in COMPOSANTES.get(type_frais, (type_frais,)):
        tarif = tarif_en_vigueur(composante)
        if tarif is None:
            raise TarifAbsent(f'Aucun montant en vigueur pour : {composante}.')
        total += tarif.montant_cdf
    return total


def _delai_expiration():
    return timedelta(minutes=int(getattr(settings, 'PAIEMENT_DELAI_EXPIRATION_MINUTES', DELAI_EXPIRATION_MINUTES)))


def _journaliser(paiement, avant, apres, motif):
    """Une ligne F-70 par changement d'état : jamais le numéro complet (``telephone_masque`` seulement)."""
    association = paiement.association
    antenne = getattr(association, 'antenne', None) if association else None
    coordination = (antenne.coordination if antenne and antenne.coordination_id else getattr(association, 'province', None)) if association else None
    journaliser(None, JournalAction.Action.PAIEMENT, paiement, avant=avant, apres={
        **apres, 'type': paiement.type, 'montant': paiement.montant, 'devise': paiement.devise, 'fournisseur': paiement.fournisseur,
        'mode': paiement.mode, 'telephone_masque': paiement.telephone_masque}, motif=motif, libelle=paiement.reference,
        coordination=coordination, antenne=antenne)


def paiement_adhesion_recu(association):
    """Vrai si les frais d'adhésion de l'association ont été payés en ligne (paiement réussi)."""
    return Paiement.objects.filter(association=association, type='adhesion', statut='reussi').exists()


# ---------------------------------------------------------------- initiation

def initier_paiement(type_frais, association, telephone, mode='mobile_money'):
    """Crée et lance un paiement du frais `type_frais` pour `association`. AUCUN montant en paramètre : il est calculé (``montant_du``).

    Erreurs : PaiementDesactive (F-65 éteint), TelephoneInvalide, TarifAbsent, PaiementDejaEffectue (déjà payé), PaiementEnCours (un paiement
    récent attend), FournisseurNonAutorise / FournisseurIndisponible (le paiement passe alors à ``echoue``, journalisé). Retourne le Paiement
    en attente (référence interne ``reference`` à donner au client)."""
    if not paiement_en_ligne_actif():
        raise PaiementDesactive('Le paiement en ligne est désactivé.')
    if mode not in dict(Paiement.MODES):
        raise ValueError(f'Mode de paiement inconnu : {mode!r}')
    telephone = normaliser_telephone(telephone)
    montant = montant_du(type_frais)
    fournisseur = obtenir_fournisseur()
    with transaction.atomic():
        AssociationMembre.objects.select_for_update().get(pk=association.pk)  # sérialise les initiations d'une même association
        deja = Paiement.objects.filter(association=association, type=type_frais)
        if deja.filter(statut='reussi').exists():
            raise PaiementDejaEffectue('Ce frais est déjà payé.')
        if deja.filter(statut__in=EN_COURS, cree_le__gte=timezone.now() - _delai_expiration()).exists():
            raise PaiementEnCours('Un paiement est déjà en cours pour ce frais.')
        paiement = Paiement.objects.create(type=type_frais, montant=montant, devise=DEVISE, association=association, mode=mode,
                                           fournisseur=fournisseur.nom, telephone_masque=masquer_telephone(telephone))
    try:
        initiation = fournisseur.initier(paiement, telephone)
    except FournisseurIndisponible:
        _appliquer(paiement.pk, 'echoue', "Le fournisseur a refusé ou n'a pas répondu à la demande.")
        raise
    with transaction.atomic():
        paiement = Paiement.objects.select_for_update().get(pk=paiement.pk)
        if paiement.statut == 'initie':
            paiement.reference_fournisseur = initiation.reference_fournisseur
            paiement.statut = 'en_attente'
            paiement.save(update_fields=['reference_fournisseur', 'statut', 'mise_a_jour'])
            _journaliser(paiement, {'statut': 'initie'}, {'statut': 'en_attente'}, 'Paiement initié')
    return paiement


# ---------------------------------------------------------------- confirmation

def _effets_reussite(paiement):
    """Effet métier d'un paiement réussi (exécuté UNE fois, sous verrou) : la preuve de paiement d'une adhésion est cochée."""
    if paiement.type == 'adhesion' and paiement.association_id:
        association = AssociationMembre.objects.select_for_update().get(pk=paiement.association_id)
        if not association.verif_paiement:
            association.verif_paiement = True
            association.save(update_fields=['verif_paiement', 'mise_a_jour'])
            journaliser(None, JournalAction.Action.MODIFICATION, association, avant={'verif_paiement': False}, apres={'verif_paiement': True},
                        motif='Frais payés en ligne (%s)' % paiement.reference, libelle=association.nom or association.sigle)


def _appliquer(paiement_id, etat, motif=''):
    """Applique `etat` (reussi, echoue, expire) sous verrou. Retourne le Paiement ; rien n'est écrit s'il est déjà définitif."""
    with transaction.atomic():
        paiement = Paiement.objects.select_for_update().select_related('association__antenne__coordination').get(pk=paiement_id)
        if paiement.statut in TERMINAUX or paiement.statut == etat or (paiement.statut == 'expire' and etat != 'reussi'):
            return paiement  # rappel rejoué : aucun effet
        avant = paiement.statut
        paiement.statut = etat
        if etat == 'reussi':
            paiement.confirme_le = timezone.now()
        paiement.save(update_fields=['statut', 'confirme_le', 'mise_a_jour'])
        _journaliser(paiement, {'statut': avant}, {'statut': etat}, motif or {'reussi': 'Paiement confirmé', 'echoue': 'Paiement échoué',
                                                                              'expire': 'Délai dépassé'}[etat])
        if etat == 'reussi':
            _effets_reussite(paiement)
        return paiement


def _concordance(paiement, etat):
    """Compare le « réussi » du fournisseur au Paiement : ``'ok'``, ``'different'`` (une valeur fournie ne concorde pas) ou ``'incomplet'``
    (montant, devise ou référence absent : un succès doit tout porter)."""
    valeurs = ((etat.montant, paiement.montant), (etat.devise, paiement.devise), (etat.reference, paiement.reference))
    if any(recu is not None and recu != attendu for recu, attendu in valeurs):
        return 'different'
    if any(recu is None for recu, _attendu in valeurs):
        return 'incomplet'
    return 'ok'


def _laisser_en_attente(paiement, motif):
    """Succès non prouvé : l'état ne change pas, une ligne de journal explique pourquoi (la relance périodique réessaie, puis l'expiration)."""
    journal.warning('Paiement %s : %s', paiement.reference, motif)
    with transaction.atomic():
        courant = Paiement.objects.select_for_update().select_related('association__antenne__coordination').get(pk=paiement.pk)
        if courant.statut not in TERMINAUX:
            _journaliser(courant, {'statut': courant.statut}, {'statut': courant.statut}, motif)
        return courant


def confirmer_paiement(paiement):
    """Revérifie `paiement` (instance ou référence interne) AUPRÈS DU FOURNISSEUR puis applique le résultat. Idempotent.

    Le fournisseur est interrogé HORS transaction ; l'écriture se fait sous verrou et ne change rien si le paiement est déjà définitif.
    FournisseurIndisponible remonte (aucune écriture)."""
    try:  # toujours relu en base : une instance périmée ne doit jamais décider de l'état
        paiement = Paiement.objects.get(pk=paiement.pk) if isinstance(paiement, Paiement) else Paiement.objects.get(reference=str(paiement))
    except Paiement.DoesNotExist:
        raise PaiementIntrouvable('Paiement inconnu.')
    if paiement.statut in TERMINAUX:
        return paiement
    etat = obtenir_fournisseur(paiement.fournisseur).verifier(paiement)
    if etat.etat == 'reussi':
        refus = _concordance(paiement, etat)
        if refus == 'different':
            journal.warning('Paiement %s : montant, devise ou référence du fournisseur différents de ceux du serveur', paiement.reference)
            return _appliquer(paiement.pk, 'echoue', 'Montant, devise ou référence différents de ceux attendus : paiement refusé.')
        if refus == 'incomplet':
            return _laisser_en_attente(paiement, 'Confirmation du fournisseur sans montant, devise ou référence : paiement laissé en attente.')
    if etat.etat in ('reussi', 'echoue'):
        return _appliquer(paiement.pk, etat.etat)
    return Paiement.objects.get(pk=paiement.pk)


def traiter_rappel(corps, entetes, fournisseur=None):
    """Rappel du fournisseur (corps BRUT en octets, en-têtes). Authentifie (RappelInvalide si forgé : AUCUN effet), retrouve le paiement
    (PaiementIntrouvable), puis ``confirmer_paiement`` qui revérifie l'état chez le fournisseur. Rejouable sans effet de plus. `fournisseur` : nom de l'adaptateur
    qui authentifie le rappel (celui du réglage par défaut)."""
    rappel = obtenir_fournisseur(fournisseur).lire_rappel(corps, entetes)
    paiements = Paiement.objects.all()
    if rappel.reference:
        paiements = paiements.filter(reference=rappel.reference)
    else:
        paiements = paiements.filter(reference_fournisseur=rappel.reference_fournisseur)
    paiement = paiements.first()
    if paiement is None:
        raise PaiementIntrouvable('Paiement inconnu.')
    return confirmer_paiement(paiement)


def consulter_paiement(reference):
    """État public d'un paiement par sa référence interne (aléatoire : elle sert de preuve de possession). Un paiement en attente est
    revérifié chez le fournisseur ; si celui-ci ne répond pas, l'état connu est renvoyé. PaiementIntrouvable si inconnue.
    Retourne {reference, type, montant, devise, statut, confirme_le} : ni téléphone, ni référence du fournisseur."""
    try:
        paiement = Paiement.objects.get(reference=str(reference or '').strip())
    except Paiement.DoesNotExist:
        raise PaiementIntrouvable('Paiement inconnu.')
    if paiement.statut in EN_COURS:
        try:
            paiement = confirmer_paiement(paiement)
        except FournisseurIndisponible:
            journal.warning('Vérification du paiement %s impossible pour le moment', paiement.reference)
    return {'reference': paiement.reference, 'type': paiement.type, 'montant': paiement.montant, 'devise': paiement.devise,
            'statut': paiement.statut, 'confirme_le': paiement.confirme_le}


# ---------------------------------------------------------------- tâche périodique

def relancer_paiements_en_attente(maintenant=None):
    """Tâche périodique (cron) : revérifie chaque paiement initié ou en attente chez le fournisseur ; ceux encore sans issue après le
    délai (``PAIEMENT_DELAI_EXPIRATION_MINUTES``, 60 par défaut) passent à ``expire``. Retourne les compteurs {verifies, reussis, echoues,
    expires, erreurs}. Une erreur de fournisseur sur un paiement n'arrête pas les autres."""
    maintenant = maintenant or timezone.now()
    compteurs = {'verifies': 0, 'reussis': 0, 'echoues': 0, 'expires': 0, 'erreurs': 0}
    for pk in list(Paiement.objects.filter(statut__in=EN_COURS).order_by('id').values_list('pk', flat=True)):
        paiement = Paiement.objects.get(pk=pk)
        compteurs['verifies'] += 1
        try:
            paiement = confirmer_paiement(paiement)
        except Exception as erreur:  # un fournisseur absent ou mal configuré ne bloque pas les autres paiements
            journal.warning('Relance du paiement %s impossible (%s)', paiement.reference, type(erreur).__name__)
            compteurs['erreurs'] += 1
        if paiement.statut == 'reussi':
            compteurs['reussis'] += 1
        elif paiement.statut == 'echoue':
            compteurs['echoues'] += 1
        elif paiement.cree_le <= maintenant - _delai_expiration():
            if _appliquer(paiement.pk, 'expire').statut == 'expire':
                compteurs['expires'] += 1
    return compteurs
