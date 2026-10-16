"""Circuit d'une association membre (F-12, F-13, F-18) : SEUL endroit qui écrit ``AssociationMembre.etat``.

Circuit (matrice § 4.3, § 4.4, décision du 2026-10-16) : saisi -> valide_province (VP, V1) -> actif (VN, V2, finale). PR et SU
enchaînent les deux étapes. Le validateur d'antenne (VA) enregistre et corrige mais NE valide PAS, y compris pour une demande venue
du site : il en est seulement notifié (``comptes_a_notifier``).

Renvoi : au niveau juste en dessous, avec motif. valide_province -> saisi (retour à la coordination), saisi -> renvoye (retour à
l'antenne). ``soumettre`` remet une association renvoyée dans le circuit.

Pièces de l'art. 9 : statuts (récépissé F92 ou arrêté), agrément, adresse du siège, preuve de paiement. Le validateur COCHE chaque
pièce (``cocher_pieces``) ; une pièce absente ou non cochée bloque toute validation (``PiecesManquantes``).

Chaque fonction : ``select_for_update`` sur la ligne, droits relus, UNE ligne de journal (F-70) par changement (auteur, avant / après, motif).
"""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils.translation import gettext as _

from compte import roles
from compte.models import JournalAction, Nomination
from compte.services.droits import associations_du_compte, profil_de
from compte.services.journal import journaliser
from coptapp.models import CIRCUIT_ASSOCIATION, QUALITES_ASSOCIATION_CHOICES, AssociationMembre, Notification
from coptapp.services import adhesion
from coptapp.validators import CHAMPS_PIECES_ASSOCIATION, valider_piece

MOTIF_MAX = 500
TOTAL_PIECES_MAX_MO = 12  # par association, tous fichiers confondus (réglage UPLOAD_PIECES_ASSOCIATION_TOTAL_MAX_MO)
# Recul d'un cran lors d'un renvoi.
RECUL = {'valide_province': 'saisi', 'saisi': 'renvoye'}
# Pièce de l'art. 9 -> (case cochée, champ du fichier, ancien champ lu en repli). L'adresse du siège n'a pas de fichier.
PIECES = {
    'statuts': ('verif_statuts', 'piece_statuts', 'capture_justice'),
    'agrement': ('verif_agrement', 'piece_agrement', None),
    'adresse': ('verif_adresse', None, None),
    'paiement': ('verif_paiement', 'piece_paiement', 'preuve_de_paiement'),
}
LIBELLES_PIECES = {'statuts': 'statuts et récépissé F92 (ou arrêté)', 'agrement': "certificat d'enregistrement ou agrément",
                   'adresse': 'adresse du siège', 'paiement': "preuve de paiement des frais d'enregistrement et d'adhésion"}


class EtatIncoherent(Exception):
    """L'action ne correspond pas à l'état courant de l'association : HTTP 409."""


class PiecesManquantes(Exception):
    """Une pièce de l'art. 9 est absente ou non cochée : la validation est bloquée. ``manquantes`` : codes de PIECES."""

    def __init__(self, manquantes):
        super().__init__(', '.join(manquantes))
        self.manquantes = list(manquantes)


# ---------------------------------------------------------------- droits

def _coordination_de(association):
    if association.antenne_id and association.antenne.coordination_id:
        return association.antenne.coordination_id
    return association.province_id


def droits_association(user, association):
    """Droits de `user` sur `association` (périmètre contrôlé) : ``peut_enregistrer`` (corriger, téléverser, soumettre : VA et au-dessus),
    ``peut_valider`` (étape courante : VP sur « saisi », VN sur « valide_province », PR et SU sur les deux), ``peut_renvoyer`` (même droit),
    ``peut_cocher`` (même droit), ``peut_qualifier`` (F-18 : VN, PR, SU), ``peut_supprimer`` (PR, SU)."""
    nul = {'peut_enregistrer': False, 'peut_valider': False, 'peut_renvoyer': False, 'peut_cocher': False, 'peut_qualifier': False,
           'peut_supprimer': False}
    profil = profil_de(user)
    if profil.mode not in ('su', 'nomination'):
        return nul  # droits hérités et propre fiche : aucun droit sur le circuit des associations (réservé aux rôles)
    if profil.mode == 'nomination' and profil.role not in (roles.VA, roles.VP, roles.VN, roles.PR):
        return nul
    if not associations_du_compte(user).filter(pk=association.pk).exists():
        return nul
    role = profil.role
    en_cours = association.etat in ('saisi', 'valide_province')
    etape = (role in (roles.SU, roles.PR) and en_cours) or (role == roles.VP and association.etat == 'saisi') \
        or (role == roles.VN and association.etat == 'valide_province')
    return {
        'peut_enregistrer': association.etat != 'supprime',
        'peut_valider': etape, 'peut_renvoyer': etape, 'peut_cocher': etape,
        'peut_qualifier': role in (roles.SU, roles.PR, roles.VN) and association.etat != 'supprime',
        'peut_supprimer': role in (roles.SU, roles.PR) and association.etat != 'supprime',
    }


def _verrouiller(association):
    return AssociationMembre.objects.select_for_update().select_related('antenne').get(pk=association.pk)


def _ecrire(association, etat, precedent='', **champs):
    association.etat = etat
    association.etat_precedent = precedent
    for nom, valeur in champs.items():
        setattr(association, nom, valeur)
    association.save(update_fields=['etat', 'etat_precedent', 'mise_a_jour', *champs])


# ---------------------------------------------------------------- pièces de l'art. 9

def pieces_manquantes(association):
    """Codes des pièces de l'art. 9 qui bloquent la validation : fichier absent (ou adresse vide) OU case non cochée."""
    manquantes = []
    for code, (case, _champ, _ancien) in PIECES.items():
        if not _piece_presente(association, code) or not getattr(association, case):
            manquantes.append(code)
    return manquantes


def _piece_presente(association, code):
    """Pièce de l'art. 9 présente : fichier (ou ancien champ), adresse du siège renseignée, ou frais payés EN LIGNE (preuve de paiement)."""
    _case, champ, ancien = PIECES[code]
    if champ is None:
        return bool(association.adresse_siege.strip())
    if getattr(association, champ) or (ancien and getattr(association, ancien)):
        return True
    if code == 'paiement':
        from coptapp.services.paiement import paiement_adhesion_recu
        return paiement_adhesion_recu(association)
    return False


def piece_fournie(association, code):
    """Vrai si la pièce `code` (clé de PIECES) est fournie : fichier, adresse du siège renseignée, ou frais payés en ligne. Lecture seule."""
    return _piece_presente(association, code)


@transaction.atomic
def cocher_pieces(auteur, association, cochees):
    """Coche (ou décoche) les pièces de l'art. 9 : `cochees` = {'statuts': True, ...} (codes de PIECES ; codes inconnus : ValueError).
    Droit : ``peut_cocher`` (PermissionDenied sinon). Cocher une pièce ABSENTE est refusé (ValidationError). Journalisé (avant / après)."""
    association = _verrouiller(association)
    if not droits_association(auteur, association)['peut_cocher']:
        raise PermissionDenied
    inconnues = set(cochees) - set(PIECES)
    if inconnues:
        raise ValueError(f'Pièce inconnue : {sorted(inconnues)}')
    avant, apres = {}, {}
    for code, valeur in cochees.items():
        case = PIECES[code][0]
        valeur = bool(valeur)
        if valeur and not _piece_presente(association, code):
            raise ValidationError(_('Impossible de cocher une pièce absente : %(piece)s.') % {'piece': _(LIBELLES_PIECES[code])})
        if getattr(association, case) != valeur:
            avant[case], apres[case] = getattr(association, case), valeur
            setattr(association, case, valeur)
    if apres:
        association.save(update_fields=list(apres))
        journaliser(auteur, JournalAction.Action.MODIFICATION, association, avant=avant, apres=apres, libelle=association.nom or association.sigle,
                    motif=_('Pièces de l\'art. 9 cochées'))
    return pieces_manquantes(association)


def _taille_pieces(association, remplacees):
    total = 0
    for champ in CHAMPS_PIECES_ASSOCIATION:
        if champ in remplacees:
            total += remplacees[champ].size
        else:
            fichier = getattr(association, champ)
            if fichier and fichier.storage.exists(fichier.name):
                total += fichier.storage.size(fichier.name)
    return total


@transaction.atomic
def enregistrer_pieces(auteur, association, fichiers):
    """Remplace des pièces : `fichiers` = {'piece_statuts': fichier, ...} (champs de CHAMPS_PIECES_ASSOCIATION).

    PDF, JPEG ou PNG au TYPE RÉEL vérifié, 5 Mo par fichier (``UPLOAD_PIECE_ASSOCIATION_MAX_MO``), 12 Mo au total pour l'association
    (ValidationError sinon, avant toute écriture). Remplacer une pièce décoche sa vérification. Droit : ``peut_enregistrer``.
    Journalisé : les champs remplacés (jamais le contenu ni le nom du fichier)."""
    from django.conf import settings
    association = _verrouiller(association)
    if not droits_association(auteur, association)['peut_enregistrer']:
        raise PermissionDenied
    inconnus = set(fichiers) - set(CHAMPS_PIECES_ASSOCIATION)
    if inconnus:
        raise ValueError(f'Champ inconnu : {sorted(inconnus)}')
    for champ, fichier in fichiers.items():
        valider_piece(fichier, champ)  # taille par fichier + type réel : refus AVANT d'écrire quoi que ce soit
    plafond = int(float(getattr(settings, 'UPLOAD_PIECES_ASSOCIATION_TOTAL_MAX_MO', TOTAL_PIECES_MAX_MO)) * 1024 * 1024)
    if _taille_pieces(association, fichiers) > plafond:
        raise ValidationError(_('Les pièces dépassent %(max)s Mo au total.') % {'max': plafond // (1024 * 1024)})
    remplacees = []
    for champ, fichier in fichiers.items():
        setattr(association, champ, fichier)
        case = next(c for c, ch, _a in PIECES.values() if ch == champ)
        setattr(association, case, False)
        remplacees.append(champ.removeprefix('piece_'))
    association.save()
    journaliser(auteur, JournalAction.Action.MODIFICATION, association, avant=None, apres={'televersees': remplacees},
                libelle=association.nom or association.sigle, motif=_('Pièces téléversées'))
    return association


# ---------------------------------------------------------------- notifications

def comptes_a_notifier(association, niveau):
    """Comptes prévenus selon le niveau : 'antenne' -> les VA de l'antenne ; à défaut (aucun VA, ou pas d'antenne) les VP de la
    coordination ; 'coordination' -> les VP ; 'national' -> les VN. Repli (proposition à confirmer) : sans destinataire à ce niveau,
    les VP de la coordination. Comptes actifs seulement."""
    coordination = _coordination_de(association)

    def comptes(role, **filtre):
        return list(Nomination.objects.filter(active=True, compte__is_active=True, role=role, **filtre)
                    .values_list('compte_id', flat=True).distinct())

    ids = []
    if niveau == 'antenne' and association.antenne_id:
        ids = comptes(roles.VA, antenne_id=association.antenne_id)
    elif niveau == 'national':
        ids = comptes(roles.VN)
    elif niveau == 'coordination' and coordination:
        ids = comptes(roles.VP, coordination_id=coordination)
    if not ids and coordination and niveau != 'national':
        ids = comptes(roles.VP, coordination_id=coordination)
    return ids


def _notifier(association, niveau, titre, description=''):
    for compte_id in comptes_a_notifier(association, niveau):
        Notification.objects.create(user_id=compte_id, titre=titre[:255], description=description)


# ---------------------------------------------------------------- transitions

@transaction.atomic
def valider(auteur, association):
    """Valide `association` à l'étape de `auteur` et retourne la liste des ÉTATS atteints (vide : rien à valider). PR et SU franchissent
    toutes les étapes restantes, une ligne de journal par étape. Bloquée par ``PiecesManquantes`` si une pièce de l'art. 9 manque ou
    n'est pas cochée (rien n'est écrit). PermissionDenied sans droit. Le VA ne valide jamais."""
    association = _verrouiller(association)
    if association.etat not in ('saisi', 'valide_province'):
        return []
    if not droits_association(auteur, association)['peut_valider']:
        raise PermissionDenied
    manquantes = pieces_manquantes(association)
    if manquantes:
        raise PiecesManquantes(manquantes)
    role = profil_de(auteur).role
    suite = CIRCUIT_ASSOCIATION[CIRCUIT_ASSOCIATION.index(association.etat) + 1:]
    etapes = list(suite) if role in (roles.SU, roles.PR) else list(suite[:1])
    courant = association.etat
    for etape in etapes:
        journaliser(auteur, JournalAction.Action.VALIDATION, association, avant={'etat': courant}, apres={'etat': etape},
                    libelle=association.nom or association.sigle)
        courant = etape
    _ecrire(association, courant, motif_renvoi='')
    adhesion.annoncer_decision(association)
    if courant == 'valide_province':
        _notifier(association, 'national', _('Association à valider : %(nom)s') % {'nom': association.nom or association.sigle})
    return etapes


@transaction.atomic
def renvoyer(auteur, association, motif):
    """Renvoie `association` un cran en arrière avec motif obligatoire ; retourne 'renvoye', 'motif_requis' ou 'motif_trop_long'.
    Droit : celui de valider à l'étape courante, PermissionDenied sinon. Journal RENVOI ; le niveau destinataire est notifié."""
    association = _verrouiller(association)
    if association.etat not in RECUL:
        raise EtatIncoherent("Seule une association saisie ou validée par la coordination peut être renvoyée.")
    if not droits_association(auteur, association)['peut_renvoyer']:
        raise PermissionDenied
    motif = (motif or '').strip()
    if not motif:
        return 'motif_requis'
    if len(motif) > MOTIF_MAX:
        return 'motif_trop_long'
    cible = RECUL[association.etat]
    journaliser(auteur, JournalAction.Action.RENVOI, association, avant={'etat': association.etat}, apres={'etat': cible}, motif=motif,
                libelle=association.nom or association.sigle)
    _ecrire(association, cible, motif_renvoi=motif)
    adhesion.annoncer_decision(association)
    niveau = 'antenne' if cible == 'renvoye' else 'coordination'
    _notifier(association, niveau, _('Association renvoyée : %(nom)s') % {'nom': association.nom or association.sigle}, motif)
    return 'renvoye'


@transaction.atomic
def soumettre(auteur, association):
    """Remet une association RENVOYÉE dans le circuit (renvoye -> saisi) après correction. Droit : ``peut_enregistrer``."""
    association = _verrouiller(association)
    if association.etat != 'renvoye':
        raise EtatIncoherent("L'association n'a pas été renvoyée.")
    if not droits_association(auteur, association)['peut_enregistrer']:
        raise PermissionDenied
    journaliser(auteur, JournalAction.Action.MODIFICATION, association, avant={'etat': 'renvoye'}, apres={'etat': 'saisi'},
                motif=_('Association corrigée : remise dans le circuit.'), libelle=association.nom or association.sigle)
    _ecrire(association, 'saisi', motif_renvoi='')
    _notifier(association, 'coordination', _('Association à valider : %(nom)s') % {'nom': association.nom or association.sigle})
    return association


@transaction.atomic
def supprimer(auteur, association, motif):
    """Suppression LOGIQUE (jamais d'effacement) : PR et SU, motif obligatoire (ValueError sinon). L'état d'avant est gardé."""
    association = _verrouiller(association)
    if association.etat == 'supprime':
        raise EtatIncoherent('Association déjà supprimée.')
    if not droits_association(auteur, association)['peut_supprimer']:
        raise PermissionDenied
    motif = (motif or '').strip()
    if not motif or len(motif) > MOTIF_MAX:
        raise ValueError('Motif obligatoire (500 caractères au plus).')
    journaliser(auteur, JournalAction.Action.SUPPRESSION, association, avant={'etat': association.etat}, apres={'etat': 'supprime'}, motif=motif,
                libelle=association.nom or association.sigle)
    _ecrire(association, 'supprime', precedent=association.etat)
    return association


@transaction.atomic
def definir_qualite(auteur, association, qualite):
    """Qualité de l'association au sein de la FENAMO (F-18, art. 8 : 5 valeurs) : VN, PR, SU. ValueError si la valeur est inconnue."""
    association = _verrouiller(association)
    if not droits_association(auteur, association)['peut_qualifier']:
        raise PermissionDenied
    if qualite not in dict(QUALITES_ASSOCIATION_CHOICES):
        raise ValueError(f'Qualité inconnue : {qualite!r}')
    if association.qualite != qualite:
        journaliser(auteur, JournalAction.Action.MODIFICATION, association, avant={'qualite': association.qualite}, apres={'qualite': qualite},
                    libelle=association.nom or association.sigle)
        association.qualite = qualite
        association.save(update_fields=['qualite'])
    return association
