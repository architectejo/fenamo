"""Fournisseur de SIMULATION : développement et recette seulement (``obtenir_fournisseur`` le refuse si DEBUG est faux).

Aucun argent ne circule. L'issue est posée par ``manage.py simuler_rappel_paiement`` dans ``Paiement.issue_simulee`` ; ``verifier`` la relit,
comme le ferait un vrai fournisseur. Rappel : JSON ``{"reference": "PAY-..."}`` signé HMAC-SHA256 (clé SECRET_KEY) dans ``X-Simulation-Signature``.
"""
import hashlib
import hmac
import json
import secrets

from django.conf import settings

from .erreurs import RappelInvalide
from .fournisseurs import EtatFournisseur, Fournisseur, Initiation, Rappel

ENTETE_SIGNATURE = 'X-Simulation-Signature'


def signer(corps):
    return hmac.new(settings.SECRET_KEY.encode(), corps, hashlib.sha256).hexdigest()


def lire_entete(entetes, nom):
    """Valeur d'un en-tête sans tenir compte de la casse (dict simple ou ``request.headers``)."""
    for cle, valeur in dict(entetes or {}).items():
        if str(cle).lower() == nom.lower():
            return str(valeur)
    return ''


class FournisseurSimulation(Fournisseur):
    nom = 'simulation'

    def initier(self, paiement, telephone):
        return Initiation(reference_fournisseur='SIM-' + secrets.token_hex(6))

    def verifier(self, paiement):
        if paiement.issue_simulee in ('reussi', 'echoue'):
            return EtatFournisseur(paiement.issue_simulee, montant=paiement.montant, devise=paiement.devise,
                                   reference=paiement.reference)
        return EtatFournisseur('en_attente')

    def lire_rappel(self, corps, entetes):
        recu = lire_entete(entetes, ENTETE_SIGNATURE)
        if not recu or not hmac.compare_digest(recu, signer(corps)):
            raise RappelInvalide('Signature de simulation fausse.')
        try:
            donnees = json.loads(corps)
            reference = str(donnees['reference'])
        except (ValueError, KeyError, TypeError):
            raise RappelInvalide('Corps du rappel illisible.')
        return Rappel(reference=reference)
