"""Paiement en ligne (F-65, F-66) : voir ``service`` pour les règles, ``flexpaie`` et ``simulation`` pour les fournisseurs."""
from .erreurs import (ConflitPaiement, FournisseurIndisponible, FournisseurNonAutorise, PaiementDejaEffectue, PaiementDesactive,  # noqa: F401
                      PaiementEnCours, PaiementErreur, PaiementIntrouvable, RappelInvalide, TarifAbsent, TelephoneInvalide)
from .service import (confirmer_paiement, consulter_paiement, initier_paiement, masquer_telephone, montant_du,  # noqa: F401
                      normaliser_telephone, paiement_adhesion_recu, paiement_en_ligne_actif, relancer_paiements_en_attente, traiter_rappel)
