"""Contrat commun des fournisseurs de paiement et choix du fournisseur actif.

Un fournisseur (adaptateur) sait : ``initier`` une demande, ``verifier`` l'état d'un paiement AUPRÈS du fournisseur, ``lire_rappel`` (analyser
et authentifier un rappel entrant). Le service (``service.py``) ne dépend que de ce contrat : changer de fournisseur ou de format de rappel
ne touche que l'adaptateur.
"""
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from django.conf import settings

from .erreurs import FournisseurNonAutorise

ETATS_FOURNISSEUR = ('reussi', 'echoue', 'en_attente')


@dataclass(frozen=True)
class Initiation:
    reference_fournisseur: str


@dataclass(frozen=True)
class EtatFournisseur:
    """Etat d'un paiement vu par le fournisseur. Un état « reussi » n'est accepté que si ``montant``, ``devise`` ET ``reference`` (référence
    INTERNE renvoyée par le fournisseur) sont fournis et concordent avec le Paiement (voir ``service.confirmer_paiement``)."""
    etat: str
    montant: Optional[Decimal] = None
    devise: Optional[str] = None
    reference: Optional[str] = None


@dataclass(frozen=True)
class Rappel:
    """Rappel authentifié : au moins une des deux références est renseignée. L'état annoncé n'est JAMAIS cru : il est revérifié."""
    reference: str = ''
    reference_fournisseur: str = ''


class Fournisseur:
    nom = ''

    def initier(self, paiement, telephone):  # pragma: no cover - contrat
        raise NotImplementedError

    def verifier(self, paiement):  # pragma: no cover - contrat
        raise NotImplementedError

    def lire_rappel(self, corps, entetes):  # pragma: no cover - contrat
        raise NotImplementedError


def nom_fournisseur_configure():
    """Réglage ``PAIEMENT_FOURNISSEUR`` ; à défaut « simulation » en DEBUG et « flexpaie » sinon."""
    nom = (getattr(settings, 'PAIEMENT_FOURNISSEUR', '') or '').strip().lower()
    return nom or ('simulation' if settings.DEBUG else 'flexpaie')


def obtenir_fournisseur(nom=None):
    """Adaptateur du fournisseur `nom` (celui du réglage par défaut). La simulation n'existe QUE si DEBUG=True : sinon FournisseurNonAutorise."""
    nom = (nom or nom_fournisseur_configure()).lower()
    if nom == 'simulation':
        if not settings.DEBUG:
            raise FournisseurNonAutorise('Le fournisseur de simulation est interdit hors développement (DEBUG=False).')
        from .simulation import FournisseurSimulation
        return FournisseurSimulation()
    if nom == 'flexpaie':
        from .flexpaie import FournisseurFlexPaie
        return FournisseurFlexPaie()
    raise FournisseurNonAutorise(f'Fournisseur de paiement inconnu : {nom!r}.')
