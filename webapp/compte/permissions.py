"""Décorateurs de droits communs (cahier des charges web § 4). La connexion est exigée par
LoginRequiredMiddleware ; ces décorateurs ajoutent le contrôle du rôle."""
from functools import wraps

from django.core.exceptions import PermissionDenied


def superuser_requis(vue):
    """Réserve la vue aux super-utilisateurs (rôle SU) : 403 sinon."""
    @wraps(vue)
    def enveloppe(request, *args, **kwargs):
        if not (request.user.is_authenticated and request.user.is_active and request.user.is_superuser):
            raise PermissionDenied
        return vue(request, *args, **kwargs)
    return enveloppe


def est_editeur(user):
    """Éditeur du contenu du site : SU, rôle ED, ou champ hérité ``editor`` (compte sans nomination). Voir compte/services/droits.py."""
    from compte.services.droits import est_editeur as regle
    return regle(user)


def peut_ecrire_referentiel(user):
    """Écriture sur la géographie et les associations membres : SU, PR, VN (ou privilege5 hérité). Voir compte/services/droits.py."""
    from compte.services.droits import peut_ecrire_referentiel as regle
    return regle(user)


def editeur_requis(vue):
    """Réserve la vue aux éditeurs du site et aux SU : 403 sinon."""
    @wraps(vue)
    def enveloppe(request, *args, **kwargs):
        if not est_editeur(request.user):
            raise PermissionDenied
        return vue(request, *args, **kwargs)
    return enveloppe


def abonnes_requis(vue):
    """Réserve la vue aux rôles qui voient les abonnés à la lettre d'information (SU, ED, PR ; F-69) : 403 sinon."""
    @wraps(vue)
    def enveloppe(request, *args, **kwargs):
        from compte.services.droits import peut_voir_abonnes
        if not peut_voir_abonnes(request.user):
            raise PermissionDenied
        return vue(request, *args, **kwargs)
    return enveloppe


def referentiel_ecriture_requis(vue):
    """Réserve la vue aux SU et au privilege5 (hors lecture seule) : 403 sinon."""
    @wraps(vue)
    def enveloppe(request, *args, **kwargs):
        if not peut_ecrire_referentiel(request.user):
            raise PermissionDenied
        return vue(request, *args, **kwargs)
    return enveloppe


def association_creation_requise(vue):
    """Réserve la vue aux rôles qui créent une association membre (SU, PR, VN, VA ; matrice § 4.3) : 403 sinon."""
    @wraps(vue)
    def enveloppe(request, *args, **kwargs):
        from compte.services.droits import peut_creer_association
        if not peut_creer_association(request.user):
            raise PermissionDenied
        return vue(request, *args, **kwargs)
    return enveloppe


def association_modification_requise(vue):
    """Réserve la vue aux rôles qui modifient une association membre (SU, PR, VN, VP ; matrice § 4.3) : 403 sinon.
    Le périmètre (association d'une autre coordination : 404) reste à contrôler dans la vue."""
    @wraps(vue)
    def enveloppe(request, *args, **kwargs):
        from compte.services.droits import peut_modifier_association
        if not peut_modifier_association(request.user):
            raise PermissionDenied
        return vue(request, *args, **kwargs)
    return enveloppe


def _lecture_requise(nom_regle):
    def decorateur(vue):
        @wraps(vue)
        def enveloppe(request, *args, **kwargs):
            from compte.services import droits
            if not getattr(droits, nom_regle)(request.user):
                raise PermissionDenied
            return vue(request, *args, **kwargs)
        return enveloppe
    return decorateur


membres_lecture_requise = _lecture_requise('voit_membres')
membres_lecture_requise.__doc__ = "Réserve la vue aux rôles qui lisent membres et engins (tous sauf ED ; matrice § 4.3) : 403 sinon."
associations_lecture_requise = _lecture_requise('voit_associations')
associations_lecture_requise.__doc__ = "Réserve la vue aux rôles qui lisent les associations membres (tous sauf ED) : 403 sinon."
geographie_lecture_requise = _lecture_requise('voit_geographie')
geographie_lecture_requise.__doc__ = "Réserve la vue aux rôles qui lisent coordinations, villes héritées et antennes (tous sauf ED) : 403 sinon."
