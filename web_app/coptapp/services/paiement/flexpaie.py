"""Adaptateur FlexPaie (mobile money, RDC). TOUT ce qui dépend du format FlexPaie est ici.

HYPOTHESES (la documentation marchande n'est pas dans le dépôt : à confirmer avec le contrat FlexPaie, seul ce fichier change) :

1. Initiation : ``POST {FLEXPAIE_URL}/paymentService``, en-tête ``Authorization: Bearer {FLEXPAIE_JETON}``, corps JSON
   ``{merchant, type: 1 (mobile money), phone: '243XXXXXXXXX' (sans +), reference (référence INTERNE), amount (texte), currency: 'CDF',
   callbackUrl}``. Réponse JSON ``{code: '0' (demande acceptée), message, orderNumber}`` ; ``orderNumber`` devient ``reference_fournisseur``.
2. Vérification : ``GET {FLEXPAIE_URL}/check/{orderNumber}`` (même jeton). Réponse JSON
   ``{code: '0', message, transaction: {status: '0' payé | '1' échoué | '2' en attente, amount, currency, reference}}``.
3. Rappel (webhook) : ``POST`` JSON portant ``reference`` et/ou ``orderNumber``. Le corps BRUT est signé HMAC-SHA256 (hexadécimal) avec
   ``FLEXPAIE_SECRET_RAPPEL`` dans l'en-tête ``X-Flexpaie-Signature``. Sans secret configuré, tout rappel est refusé (échec fermé).
4. Quelle que soit la signature, le service REVÉRIFIE l'état par l'appel (2) avant toute écriture : l'état annoncé par le rappel n'est pas cru.
5. Un « payé » n'est accepté que si la réponse de vérification porte le montant, la devise ET la référence interne (``transaction.reference``) et
   que les trois concordent avec le Paiement. Une valeur différente rend le paiement ``echoue`` ; une valeur absente le laisse en attente
   (journalisé). Jamais de « payé » sur la seule foi du statut.

Les identifiants viennent de l'environnement (``FLEXPAIE_*``) ; aucun n'est journalisé.
"""
import hashlib
import hmac
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal, InvalidOperation

from django.conf import settings

from .erreurs import FournisseurIndisponible, FournisseurNonAutorise, RappelInvalide
from .fournisseurs import EtatFournisseur, Fournisseur, Initiation, Rappel
from .simulation import lire_entete

journal = logging.getLogger(__name__)
ENTETE_SIGNATURE = 'X-Flexpaie-Signature'
ETATS = {'0': 'reussi', '1': 'echoue', '2': 'en_attente'}


def signer(corps, secret):
    return hmac.new(secret.encode(), corps, hashlib.sha256).hexdigest()


class FournisseurFlexPaie(Fournisseur):
    nom = 'flexpaie'

    def __init__(self):
        self.url = (getattr(settings, 'FLEXPAIE_URL', '') or '').rstrip('/')
        self.marchand = getattr(settings, 'FLEXPAIE_MARCHAND', '')
        self.jeton = getattr(settings, 'FLEXPAIE_JETON', '')
        self.secret_rappel = getattr(settings, 'FLEXPAIE_SECRET_RAPPEL', '')
        self.url_rappel = getattr(settings, 'FLEXPAIE_URL_RAPPEL', '')
        self.delai = float(getattr(settings, 'FLEXPAIE_DELAI_SECONDES', 10))
        if not (self.url and self.marchand and self.jeton):
            raise FournisseurNonAutorise("FlexPaie n'est pas configuré (FLEXPAIE_URL, FLEXPAIE_MARCHAND, FLEXPAIE_JETON).")
        if not self.url.startswith('https://') and not settings.DEBUG:
            raise FournisseurNonAutorise('FLEXPAIE_URL doit être en https.')

    def _appeler(self, methode, chemin, donnees=None):
        """Seul point d'accès réseau (remplacé dans les tests). Erreur réseau ou réponse illisible : FournisseurIndisponible."""
        corps = json.dumps(donnees).encode() if donnees is not None else None
        requete = urllib.request.Request(f'{self.url}/{chemin}', data=corps, method=methode, headers={
            'Authorization': f'Bearer {self.jeton}', 'Content-Type': 'application/json', 'Accept': 'application/json'})
        try:
            with urllib.request.urlopen(requete, timeout=self.delai) as reponse:  # noqa: S310 - URL fixée par l'administrateur, https exigé
                return json.loads(reponse.read(65536))
        except (urllib.error.URLError, OSError, ValueError) as erreur:
            journal.warning('FlexPaie injoignable ou réponse illisible (%s)', type(erreur).__name__)
            raise FournisseurIndisponible('FlexPaie ne répond pas.') from erreur

    def initier(self, paiement, telephone):
        reponse = self._appeler('POST', 'paymentService', {
            'merchant': self.marchand, 'type': 1, 'phone': telephone.lstrip('+'), 'reference': paiement.reference,
            'amount': str(paiement.montant), 'currency': paiement.devise, 'callbackUrl': self.url_rappel})
        if not isinstance(reponse, dict) or str(reponse.get('code')) != '0' or not reponse.get('orderNumber'):
            journal.warning('FlexPaie a refusé la demande du paiement %s', paiement.reference)
            raise FournisseurIndisponible('FlexPaie a refusé la demande.')
        return Initiation(reference_fournisseur=str(reponse['orderNumber'])[:100])

    def verifier(self, paiement):
        if not paiement.reference_fournisseur:
            return EtatFournisseur('en_attente')
        reponse = self._appeler('GET', 'check/' + urllib.parse.quote(paiement.reference_fournisseur, safe=''))
        transaction = reponse.get('transaction') if isinstance(reponse, dict) else None
        if not isinstance(transaction, dict):
            raise FournisseurIndisponible('Réponse de vérification inattendue.')
        etat = ETATS.get(str(transaction.get('status')))
        if etat is None:
            raise FournisseurIndisponible('État de paiement inconnu du fournisseur.')
        try:  # Decimal : « 100.5 » reste différent de 100 (aucune troncature)
            montant = Decimal(str(transaction['amount']).strip()) if transaction.get('amount') not in (None, '') else None
            if montant is not None and not montant.is_finite():
                raise InvalidOperation
        except (TypeError, ValueError, InvalidOperation):
            raise FournisseurIndisponible('Montant illisible.')
        devise = str(transaction['currency']).strip().upper() if transaction.get('currency') else None
        reference = str(transaction['reference']).strip() if transaction.get('reference') else None
        return EtatFournisseur(etat, montant=montant, devise=devise, reference=reference)

    def lire_rappel(self, corps, entetes):
        recu = lire_entete(entetes, ENTETE_SIGNATURE)
        if not self.secret_rappel or not recu or not hmac.compare_digest(recu, signer(corps, self.secret_rappel)):
            raise RappelInvalide('Signature FlexPaie absente ou fausse.')
        try:
            donnees = json.loads(corps)
            rappel = Rappel(reference=str(donnees.get('reference') or ''), reference_fournisseur=str(donnees.get('orderNumber') or ''))
        except (ValueError, AttributeError):
            raise RappelInvalide('Corps du rappel illisible.')
        if not (rappel.reference or rappel.reference_fournisseur):
            raise RappelInvalide('Rappel sans référence.')
        return rappel
