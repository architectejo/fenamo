"""Erreurs du paiement en ligne. Les vues d'``api`` les traduisent en codes HTTP (indiqués pour chacune)."""


class PaiementErreur(Exception):
    """Racine des erreurs du paiement."""


class PaiementDesactive(PaiementErreur):
    """L'interrupteur F-65 est éteint : HTTP 503."""


class TarifAbsent(PaiementErreur):
    """Aucun montant en vigueur pour un frais à payer (F-66) : HTTP 503."""


class TelephoneInvalide(PaiementErreur):
    """Numéro de téléphone refusé (format +243 et 9 chiffres) : HTTP 422."""


class FournisseurNonAutorise(PaiementErreur):
    """Fournisseur inconnu, mal configuré, ou simulation demandée hors DEBUG : HTTP 503."""


class FournisseurIndisponible(PaiementErreur):
    """Le fournisseur n'a pas répondu ou a refusé la demande : HTTP 502."""


class RappelInvalide(PaiementErreur):
    """Rappel forgé : signature absente ou fausse, corps illisible : HTTP 400, aucun effet."""


class PaiementIntrouvable(PaiementErreur):
    """Référence inconnue : HTTP 404."""


class ConflitPaiement(PaiementErreur):
    """Base des conflits : HTTP 409."""


class PaiementDejaEffectue(ConflitPaiement):
    """Le frais est déjà payé."""


class PaiementEnCours(ConflitPaiement):
    """Un paiement est déjà en cours pour ce frais."""
