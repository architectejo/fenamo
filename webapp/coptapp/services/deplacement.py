"""Déplacement en lot de membres vers une autre association membre (F-24, décision du 2026-11-29).

Règles :
- au plus ``DEPLACEMENT_LOT_PLAFOND`` membres par opération (réglage, 100 par défaut, Q17) ; au-delà : refus, rien ne change ;
- réservé aux validateurs (``peut_deplacer`` : droit de valider ET de modifier ; jamais l'agent de terrain, même sur ses saisies) ;
- chaque membre doit être visible ET modifiable par l'auteur (``membre_pour(..., 'peut_modifier')`` : 404 hors périmètre ou supprimé,
  403 sans droit) ; la destination doit être rattachable par l'auteur (``cible_rattachable(user, 'structure', ...)`` : 403) et être
  ACTIVE (comme la liste proposée) ; les membres sont contrôlés AVANT la destination (pas d'énumération), puis REFAITS sous verrou ;
- tout ou rien : tous les contrôles passent avant la première écriture, puis une seule transaction ;
- décision de l'utilisateur du 2026-11-29 : SEULE l'association membre (``structure``) change ; l'antenne, la ville, la coordination
  (``province``) et le parking (``code_parking``) du membre restent inchangés, comme l'état de validation et l'identifiant (on n'appelle
  donc PAS ``geographie.rattacher_association``, qui recale la géographie sur la destination) ; une ligne de journal RATTACHEMENT par
  membre (même forme que ``actions.rattacher`` : ``structure`` et ``structure_libelle`` avant / après), avec ``apres['lot']`` =
  identifiant commun du lot ; le journal est l'historique du membre (``historique_objet``) ;
- les membres déjà dans l'association de destination sont ignorés (ni écriture ni journal).
"""
import uuid

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.db import transaction
from django.db.models import Count, Q
from django.utils.translation import gettext as _, ngettext

from compte.models import JournalAction
from compte.services.droits import associations_du_compte, cible_rattachable, droits_membre, membre_pour
from compte.services.journal import journaliser
from coptapp.models import AssociationMembre, Membre
from coptapp.services import actions

PLAFOND_PAR_DEFAUT = 100
ASSOCIATIONS_MAX = 50  # associations proposées à la fois ; au-delà, l'utilisateur affine la recherche
Q_MAX = 60


class LotInvalide(Exception):
    """Lot refusé (400) : vide, identifiant illisible, plafond dépassé ou destination supprimée. Rien n'a changé."""


def plafond():
    """Membres au plus par déplacement en lot (réglage DEPLACEMENT_LOT_PLAFOND, 100 par défaut, 1 au minimum)."""
    return max(int(getattr(settings, 'DEPLACEMENT_LOT_PLAFOND', PLAFOND_PAR_DEFAUT)), 1)


def entier_ascii(valeur):
    """Entier lu dans `valeur` (chiffres ASCII seulement : « ² » ou les chiffres d'autres écritures ne passent pas) ; None si absent
    ou illisible. Une seule fonction pour toutes les entrées de clé du déplacement (vues et service)."""
    texte = str(valeur if valeur is not None else '').strip()
    if texte and texte.isascii() and texte.isdigit():
        return int(texte)
    return None


def identifiants(ids):
    """Clés primaires distinctes, dans l'ordre reçu ; LotInvalide si vide, illisible ou au-delà du plafond."""
    lues = [entier_ascii(i) for i in ids or []]
    if any(i is None for i in lues):
        raise LotInvalide(_("Sélection illisible."))
    liste = list(dict.fromkeys(lues))
    if not liste:
        raise LotInvalide(_("Choisissez au moins un membre."))
    if len(liste) > plafond():
        raise LotInvalide(ngettext("%(n)s membre au plus par déplacement.", "%(n)s membres au plus par déplacement.",
                                   plafond()) % {'n': plafond()})
    return liste


def peut_deplacer(user):
    """Vrai si le compte peut déplacer des membres en lot (F-24 : « validateurs dans leur périmètre »). Un agent de terrain (AT), même
    sur ses propres saisies non validées, ne le peut pas : il faut le droit de valider, celui de modifier et au moins une association
    membre de destination rattachable. Le contrôle réel reste fait membre par membre."""
    droits = droits_membre(user)
    if not (droits.get('peut_valider') and droits.get('peut_modifier')):
        return False
    return bool(associations_destination(user)[0])


def associations_destination(user, q=''):
    """(associations, tronque) : associations membres ACTIVES du périmètre, rattachables par le compte, filtrées par nom, sigle ou
    antenne ; chacune porte ``nb_membres`` (membres non supprimés). ``tronque`` : il y en a plus que ``ASSOCIATIONS_MAX``."""
    associations = (associations_du_compte(user).filter(etat='actif')
                    .select_related('antenne__coordination', 'province')
                    .annotate(nb_membres=Count('membre', filter=~Q(membre__etat='supprime'), distinct=True))
                    .order_by('sigle', 'nom'))
    q = (q or '').strip()[:Q_MAX]
    if q:
        associations = associations.filter(Q(nom__icontains=q) | Q(sigle__icontains=q) | Q(antenne__nom__icontains=q))
    retenues = [a for a in associations[:ASSOCIATIONS_MAX + 1] if cible_rattachable(user, 'structure', a)]
    return retenues[:ASSOCIATIONS_MAX], len(retenues) > ASSOCIATIONS_MAX


def rattacher_association_seule(auteur, membre, association, lot):
    """Change la SEULE association membre de `membre` (colonnes ``structure`` et ``mise_a_jour``) et journalise avant / après avec le lot.
    Antenne, ville, coordination, parking, état et identifiant ne sont jamais écrits : on n'appelle donc pas
    ``geographie.rattacher_association``, qui recale la géographie. Même écriture et même journal que ``actions.rattacher``."""
    return actions.rattacher(auteur, membre, 'structure', association, extra_apres={'lot': lot})


def _destination(auteur, association):
    """Association membre de destination : l'objet, ou sa clé résolue dans le périmètre de l'auteur (Http404 si illisible ou hors périmètre)."""
    if isinstance(association, AssociationMembre):
        return association
    if association is None or str(association).strip() == '':
        raise LotInvalide(_("Association membre de destination à choisir : choisissez une association membre active."))
    pk = entier_ascii(association)
    if pk is None or not AssociationMembre.objects.filter(pk=pk).exists():  # clé absente, illisible ou inexistante : refus clair (422)
        raise LotInvalide(_("Association membre de destination introuvable : choisissez une association membre active."))
    trouvee = associations_du_compte(auteur).filter(pk=pk).first()
    if trouvee is None:  # existe mais hors périmètre : 404 inchangé
        raise Http404
    return trouvee


def _exiger_destination_active(association):
    """Le serveur n'accepte que ce que l'interface propose (``associations_destination`` : associations ACTIVES) : une destination
    supprimée, saisie, renvoyée ou en cours de validation est refusée (LotInvalide, 422 en HTMX)."""
    if association.etat == 'supprime':
        raise LotInvalide(_("L'association membre de destination est supprimée."))
    if association.etat != 'actif':
        raise LotInvalide(_("L'association membre de destination n'est pas active : choisissez une association membre active."))


def deplacer_en_lot(auteur, ids, association):
    """Rattache les membres `ids` (clés primaires) à `association` (objet ou clé). Retourne ``{'deplaces': n, 'ignores': m}``.

    Ordre des contrôles : 1) la sélection (``LotInvalide``) ; 2) CHAQUE membre (visible : ``Http404``, modifiable : ``PermissionDenied``) ;
    3) seulement ensuite la destination (clé hors périmètre : ``Http404`` ; non rattachable : ``PermissionDenied`` ; supprimée :
    ``LotInvalide``), pour ne rien révéler d'une association à qui n'a pas le droit de déplacer ; 4) sous verrou, les droits et le
    périmètre sont REFAITS sur les membres verrouillés. Au moindre échec, aucun membre n'est déplacé."""
    liste = identifiants(ids)
    for pk in liste:  # contrôle de chaque membre AVANT la destination et avant toute écriture
        membre_pour(auteur, pk, 'peut_modifier')
    association = _destination(auteur, association)
    if not cible_rattachable(auteur, 'structure', association):
        raise PermissionDenied
    _exiger_destination_active(association)
    lot = uuid.uuid4().hex
    deplaces = ignores = 0
    with transaction.atomic():
        membres = (Membre.objects.select_for_update().select_related('structure')
                   .filter(pk__in=liste).exclude(etat='supprime').order_by('pk'))
        trouves = {m.pk: m for m in membres}
        if len(trouves) != len(liste):  # supprimé entre le contrôle et le verrou : tout le lot est refusé
            raise LotInvalide(_("Un membre de la sélection a changé entre-temps : recommencez."))
        destination = AssociationMembre.objects.select_for_update().get(pk=association.pk)
        _exiger_destination_active(destination)
        for pk in liste:  # état verrouillé : le droit et le périmètre peuvent avoir changé depuis le premier contrôle
            membre_pour(auteur, pk, 'peut_modifier')
        for pk in liste:
            membre = trouves[pk]
            if membre.structure_id == destination.pk:
                ignores += 1
                continue
            rattacher_association_seule(auteur, membre, destination, lot)
            deplaces += 1
    return {'deplaces': deplaces, 'ignores': ignores}
