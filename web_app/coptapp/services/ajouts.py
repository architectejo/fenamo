"""Boutons « Ajouter un membre » et « Ajouter un engin » des listes : où mène l'ajout selon les droits du compte.

Aucune règle de droits nouvelle : tout vient de `compte.services.droits` (droits_membre, voit_tout, périmètres).
Les vues d'ajout (add-fenamo-membre, add-membre, add-moto) revérifient les droits à leur tour.
"""
from dataclasses import dataclass, field

from django.db.models import Q

from coptapp.services.identifiants import filtre_identifiant
from compte.services.droits import associations_du_compte, droits_membre, membres_du_perimetre, voit_tout

MAX_ASSOCIATIONS = 50
MAX_MEMBRES = 10
CANDIDATS_MAX = 60  # membres examinés pour en garder MAX_MEMBRES qui acceptent un engin
Q_LONGUEUR_MAX = 100


@dataclass
class CibleAjoutMembre:
    """``mode`` : ``aucun`` (pas de bouton), ``fenamo`` (membre hors association), ``association`` (une seule) ou ``choix``."""
    mode: str
    association: object = None
    associations: list = field(default_factory=list)


def cible_ajout_membre(user):
    """Où mène « Ajouter un membre » pour `user` : rien sans droit de création ; qui voit tout -> formulaire FENAMO ;
    sinon l'association du périmètre (une seule) ou un choix parmi celles du périmètre."""
    if not droits_membre(user)['peut_creer_membre']:
        return CibleAjoutMembre('aucun')
    if voit_tout(user):
        return CibleAjoutMembre('fenamo')
    associations = list(associations_du_compte(user).order_by('nom')[:MAX_ASSOCIATIONS])
    if not associations:
        return CibleAjoutMembre('aucun')
    if len(associations) == 1:
        return CibleAjoutMembre('association', association=associations[0])
    return CibleAjoutMembre('choix', associations=associations)


def peut_ajouter_engin(user):
    """Le bouton « Ajouter un engin » est proposé si le compte peut ajouter un engin (droit en général ; chaque membre est revérifié)."""
    return bool(droits_membre(user)['peut_ajouter_engin'])


def membres_pour_engin(user, q=''):
    """Membres du périmètre pour lesquels `user` peut ajouter un engin (au plus MAX_MEMBRES), recherchés par nom ou identifiant.

    Retourne une liste de Membre (vide : aucun membre ne convient)."""
    membres = membres_du_perimetre(user).exclude(nom__isnull=True).exclude(nom='').select_related('antenne')
    q = (q or '').strip()[:Q_LONGUEUR_MAX]
    if q:
        membres = membres.filter(Q(nom__icontains=q) | Q(idf__icontains=q) | filtre_identifiant(q))
    resultats = []
    for membre in membres.order_by('nom', 'pk')[:CANDIDATS_MAX]:
        if droits_membre(user, membre)['peut_ajouter_engin']:
            resultats.append(membre)
            if len(resultats) >= MAX_MEMBRES:
                break
    return resultats
