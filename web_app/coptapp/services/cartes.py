"""Carte de membre imprimable (F-27) : sélection, conditions de délivrance, données de carte, journal.

Droits : VN, PR et SU seulement (cahier des charges F-27), dans leur périmètre (``membres_du_perimetre``). Une sélection compte
8 cartes au plus (une page A4), sans doublon ; un identifiant inconnu, hors périmètre ou mal formé donne la MÊME réponse (404),
pour ne pas révéler l'existence d'un membre.

Conditions de délivrance (F-27, art. 11) : membre actif, identification de l'année valide, cotisation annuelle payée.
Aujourd'hui seule la première est appliquée. POINTS D'EXTENSION : ``condition_identification_valide`` (F-29) et
``condition_cotisation_payee`` (F-80, F-81) sont déjà écrites et branchées dans ``CONDITIONS_A_VENIR`` ; quand F-29 et F-80
existent, il suffit d'implémenter leur corps et de les déplacer dans ``CONDITIONS`` (voir docs/decisions.md).

Le QR encode ``<SITE_PUBLIC_URL>/v/<jeton_qr>/`` : jamais la clé interne ni l'identifiant MBR.
"""
from django.conf import settings
from django.http import Http404
from django.urls import reverse
from django.utils.safestring import mark_safe
from django.utils.text import capfirst

from compte import roles
from compte.models import JournalAction
from compte.services.droits import associations_du_compte, membres_du_perimetre, profil_de
from compte.services.journal import journaliser

PLAFOND = 8
NOM_LONG = 40            # au-delà (environ deux lignes sur la carte), l'association s'affiche par son sigle
DEVISE = "Unité, Discipline et Progrès"
COULEUR_QR = "#121a26"   # segno refuse currentColor ; la feuille d'impression impose cette couleur
MOTIF_NON_ACTIF = "Carte indisponible : membre non actif"
LIBELLES_QUALITE = {'MOTARD': 'Motard', 'PROPRIETAIRE': 'Propriétaire', 'MOTARD ET PROPRIETAIRE': 'Motard, propriétaire'}


class SelectionInvalide(Exception):
    """Sélection refusée (400) : vide, plus de 8 cartes, doublon ou membre dont la carte est indisponible."""


class QrIndisponible(RuntimeError):
    """La bibliothèque segno manque : aucune carte n'est produite (jamais de QR approximatif)."""


# ---------------------------------------------------------------- droits

def peut_imprimer_cartes(user):
    """VN, PR (nomination active) ou SU. Les droits hérités (privilèges) et les autres rôles n'impriment pas de cartes."""
    profil = profil_de(user)
    return profil.mode == 'su' or (profil.mode == 'nomination' and profil.role in (roles.VN, roles.PR))


# ---------------------------------------------------------------- conditions de délivrance

def condition_actif(membre):
    """Motif de refus ou '' : seul un membre actif reçoit une carte."""
    return '' if membre.etat == 'actif' else MOTIF_NON_ACTIF


def condition_identification_valide(membre):
    """F-29 (identification de l'année valide) : pas encore implémentée, donc non appliquée."""
    return ''


def condition_cotisation_payee(membre):
    """F-80 / F-81 (cotisation annuelle payée) : pas encore implémentée, donc non appliquée."""
    return ''


CONDITIONS = (condition_actif,)
CONDITIONS_A_VENIR = (condition_identification_valide, condition_cotisation_payee)  # à déplacer dans CONDITIONS avec F-29 et F-80


def motif_indisponibilite(membre):
    """Premier motif qui empêche la carte, ou '' si elle est délivrable."""
    for condition in CONDITIONS:
        motif = condition(membre)
        if motif:
            return motif
    return ''


def annoter_eligibilite(membres):
    """Pose ``carte_delivrable`` et ``carte_motif`` sur chaque membre (liste de sélection : case désactivée avec le motif)."""
    for membre in membres:
        membre.carte_motif = motif_indisponibilite(membre)
        membre.carte_delivrable = not membre.carte_motif
    return membres


# ---------------------------------------------------------------- QR

def adresse_verification(membre):
    """Adresse encodée dans le QR : ``<SITE_PUBLIC_URL>/v/<jeton_qr>/`` (le jeton n'est pas l'identifiant interne)."""
    return f"{settings.SITE_PUBLIC_URL.rstrip('/')}/v/{membre.jeton_qr}/"


def qr_svg(adresse):
    """QR en SVG inline (niveau de correction M, sans agrandissement automatique). Échec clair si segno manque."""
    try:
        import segno
    except ImportError as erreur:
        raise QrIndisponible("La bibliothèque segno est absente : installez requirements.txt. Aucune carte n'est produite sans QR fiable.") from erreur
    return mark_safe(segno.make(adresse, error="m", boost_error=False).svg_inline(border=2, omitsize=True, dark=COULEUR_QR))


# ---------------------------------------------------------------- préparation

def _identifiants_valides(identifiants):
    liste = [str(i).strip() for i in identifiants or []]
    if not liste:
        raise SelectionInvalide("Choisissez au moins une carte.")
    if len(liste) > PLAFOND:
        raise SelectionInvalide(f"{PLAFOND} cartes au plus par impression.")
    if len(set(liste)) != len(liste):
        raise SelectionInvalide("Un membre ne peut être choisi qu'une fois.")
    return liste


def _association(membre):
    association = membre.structure
    if association is None:
        return {'nom': '', 'sigle': '', 'affiche': '', 'logo_url': None}
    nom, sigle = association.nom or '', association.sigle or ''
    affiche = sigle if (len(nom) > NOM_LONG and sigle) else nom
    logo = reverse('fichier', args=['association', association.pk, 'logo']) if association.logo else None
    return {'nom': nom, 'sigle': sigle, 'affiche': affiche, 'logo_url': logo}


def _carte(membre):
    association = _association(membre)
    coordination = membre.antenne.coordination if membre.antenne_id and membre.antenne.coordination_id else membre.province
    qualite = (membre.qualite or '').strip()
    return {
        'nom': membre.nom or '',
        'identifiant': membre.identifiant_mbr,
        'qualite': LIBELLES_QUALITE.get(qualite.upper(), capfirst(qualite.lower())),
        'association': association['affiche'],        # nom, ou sigle si le nom dépasse deux lignes ; '' sans association
        'association_nom': association['nom'],
        'association_sigle': association['sigle'],
        'logo_association': association['logo_url'],  # vue privée contrôlée ; None sans logo ou sans association
        'coordination': coordination.nom if coordination else '',
        'antenne': membre.antenne.nom if membre.antenne_id else '',
        'photo': reverse('fichier', args=['membre', membre.pk, 'photo']) + '?vignette=1' if membre.photo else None,
        'validite': None,                              # dates de validité : F-29 / F-80
        'qr_svg': qr_svg(adresse_verification(membre)),
        'devise': DEVISE,
    }


def preparer(user, identifiants):
    """Liste de dicts de carte, dans l'ordre demandé. Lève ``PermissionDenied`` (403), ``SelectionInvalide`` (400) ou ``Http404``."""
    from django.core.exceptions import PermissionDenied
    if not peut_imprimer_cartes(user):
        raise PermissionDenied
    liste = _identifiants_valides(identifiants)
    trouves = {m.identifiant_mbr: m for m in membres_du_perimetre(user)
               .filter(identifiant_mbr__in=liste).select_related('antenne__coordination', 'province', 'structure')}
    if len(trouves) != len(liste):
        raise Http404  # inconnu, hors périmètre ou mal formé : même réponse
    membres = [trouves[i] for i in liste]
    indisponibles = [m.identifiant_mbr for m in membres if motif_indisponibilite(m)]
    if indisponibles:
        raise SelectionInvalide(f"{MOTIF_NON_ACTIF} ({', '.join(indisponibles)}).")
    return [_carte(m) for m in membres]


def journaliser_impression(user, cartes):
    """Une ligne F-70 par aperçu généré : auteur, nombre de cartes, identifiants MBR. Aucune autre donnée personnelle."""
    identifiants = [c['identifiant'] for c in cartes]
    return journaliser(user, JournalAction.Action.IMPRESSION_CARTES, libelle=f"{len(cartes)} carte(s) de membre",
                       apres={'nombre': len(cartes), 'identifiants': identifiants})
