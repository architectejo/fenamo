"""Carte de membre imprimable (F-27) : sélection, conditions de délivrance, données de carte, journal.

Droits : VN, PR et SU seulement (cahier des charges F-27), dans leur périmètre (``membres_du_perimetre``). Deux modes
(décision du 2026-11-29) : ``plusieurs`` (une carte par membre, 9 au plus, sans doublon) et ``repete`` (un seul membre, 9 exemplaires
sur la planche A4 portrait 3 × 3). Un identifiant inconnu, hors périmètre ou mal formé donne la MÊME réponse (404), pour ne pas
révéler l'existence d'un membre. La carte ne porte plus de logo d'association : le sigle (Asbl) est en texte.

Conditions de délivrance (F-27, art. 11) : membre actif, identification de l'année valide, cotisation annuelle payée.
Aujourd'hui seule la première est appliquée. POINTS D'EXTENSION : ``condition_identification_valide`` (F-29) et
``condition_cotisation_payee`` (F-80, F-81) sont déjà écrites et branchées dans ``CONDITIONS_A_VENIR`` ; quand F-29 et F-80
existent, il suffit d'implémenter leur corps et de les déplacer dans ``CONDITIONS`` (voir docs/decisions.md).

Le QR encode ``<SITE_PUBLIC_URL>/v/<jeton_qr>/`` : jamais la clé interne ni l'identifiant de membre.
"""
import logging
import time

from django.conf import settings
from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import staticfiles_storage
from django.http import Http404
from django.urls import reverse
from django.utils.safestring import mark_safe
from django.utils.text import capfirst
from django.utils.translation import gettext_lazy as _

from compte import roles
from compte.models import JournalAction
from compte.services.droits import associations_du_compte, membres_du_perimetre, profil_de
from compte.services.journal import journaliser
from coptapp.services import signature
from coptapp.services.identifiants import coordination_du_membre, normaliser_identifiant

journal = logging.getLogger(__name__)

PLAFOND = 9              # cartes par planche A4 portrait (grille 3 × 3 pleine)
MODE_PLUSIEURS = 'plusieurs'
MODE_REPETE = 'repete'
MODES = (MODE_PLUSIEURS, MODE_REPETE)
ASBL_MAX = 22            # sans sigle, le nom de l'association est abrégé à 22 caractères au plus (« … » compris)
COULEUR_QR = "#121a26"   # segno refuse currentColor ; la feuille d'impression impose cette couleur
MOTIF_NON_ACTIF = _("Carte indisponible : membre non actif")
MOTIF_SANS_IDENTIFIANT = _("Carte indisponible : identifiant non attribué")


class SelectionInvalide(Exception):
    """Sélection refusée (400) : mode inconnu, vide, plus de 9 cartes, doublon, plus d'un membre en mode ``repete`` ou membre dont la
    carte est indisponible."""


class QrIndisponible(RuntimeError):
    """La bibliothèque segno manque : aucune carte n'est produite (jamais de QR approximatif)."""


# ---------------------------------------------------------------- droits

def peut_imprimer_cartes(user):
    """VN, PR (nomination active) ou SU. Les droits hérités (privilèges) et les autres rôles n'impriment pas de cartes."""
    profil = profil_de(user)
    return profil.mode == 'su' or (profil.mode == 'nomination' and profil.role in (roles.VN, roles.PR))


# ---------------------------------------------------------------- conditions de délivrance

def condition_identifiant(membre):
    """Motif de refus ou '' : la carte porte l'identifiant F-20 (N° de la carte) ; un membre sans coordination codifiée n'en a pas encore
    (il le reçoit dès son rattachement à une coordination codifiée). Un ancien MBR seul ne suffit pas : la carte porte le nouvel identifiant."""
    return '' if membre.identifiant else MOTIF_SANS_IDENTIFIANT


def condition_actif(membre):
    """Motif de refus ou '' : seul un membre actif reçoit une carte."""
    return '' if membre.etat == 'actif' else MOTIF_NON_ACTIF


def condition_identification_valide(membre):
    """F-29 (identification de l'année valide) : pas encore implémentée, donc non appliquée."""
    return ''


def condition_cotisation_payee(membre):
    """F-80 / F-81 (cotisation annuelle payée) : pas encore implémentée, donc non appliquée."""
    return ''


CONDITIONS = (condition_identifiant, condition_actif)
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


# ---------------------------------------------------------------- signature du président et marque « SPÉCIMEN » (décision du 2026-12-07)

SIGNATURE_DUREE_CACHE = 60   # secondes : le fichier déposé en cours d'exécution apparaît au plus tard une minute après
_cache_signature = {}        # {nom du fichier: (instant, URL ou '')}
HOTES_LOCAUX = ('localhost', '127.0.0.1', '::1')
SUFFIXES_LOCAUX = ('.localhost', '.test')


def vider_cache_signature():
    _cache_signature.clear()
    finders.get_finder.cache_clear()  # les tests changent STATICFILES_DIRS


def url_signature():
    """URL de la signature du président : celle déposée par le président (vue protégée), sinon le fichier statique par défaut, ou '' tant que le fichier ``CARTE_SIGNATURE_PRESIDENT`` n'existe pas (résultat gardé
    ``SIGNATURE_DUREE_CACHE`` secondes). La décision se prend ici, jamais dans le gabarit."""
    deposee = signature.signature_active()
    if deposee:  # déposée par le président : servie par la vue protégée ; ?v= renouvelle le cache du navigateur à chaque nouveau dépôt
        return f"{reverse('cartes-signature')}?v={deposee.pk}"
    nom = (getattr(settings, 'CARTE_SIGNATURE_PRESIDENT', '') or '').strip().lstrip('/')
    if not nom:
        return ''
    maintenant = time.monotonic()
    memo = _cache_signature.get(nom)
    if memo and maintenant - memo[0] < SIGNATURE_DUREE_CACHE:
        return memo[1]
    url = ''
    if finders.find(nom):
        try:
            url = staticfiles_storage.url(nom)
        except ValueError:  # stockage à manifeste : fichier absent du manifeste (collectstatic à relancer)
            journal.warning("Signature du président trouvée mais absente du manifeste statique : %s (lancez collectstatic).", nom)
    _cache_signature[nom] = (maintenant, url)
    return url


def hote_local(hote):
    """Vrai pour localhost, 127.0.0.1, ::1 et les noms en .localhost ou .test (port ignoré)."""
    hote = (hote or '').strip().lower()
    if hote.startswith('['):
        hote = hote[1:].split(']', 1)[0]
    elif hote.count(':') == 1:
        hote = hote.split(':', 1)[0]
    return hote in HOTES_LOCAUX or hote.endswith(SUFFIXES_LOCAUX)


def est_specimen(request):
    """Marque « SPÉCIMEN » : ``CARTE_SPECIMEN`` = 'oui' (toujours), 'non' (jamais) ou 'auto' (défaut, toute autre valeur) : hôte local.
    Seul ``request.get_host()`` compte (validé par ALLOWED_HOSTS) ; jamais X-Forwarded-Host."""
    reglage = str(getattr(settings, 'CARTE_SPECIMEN', 'auto') or 'auto').strip().lower()
    if reglage in ('oui', 'non'):
        return reglage == 'oui'
    return hote_local(request.get_host())


def marquer(cartes, request):
    """Pose ``specimen`` et ``signature`` sur chaque carte. La signature (déposée, sinon par défaut) figure aussi sur un spécimen (décision du 2026-12-14). Renvoie ``specimen``."""
    specimen = est_specimen(request)
    url = url_signature()
    nom = signature.nom_du_president()
    for carte in cartes:
        carte['specimen'] = specimen
        carte['signature'] = url
        carte['signature_nom'] = nom
    return specimen


# ---------------------------------------------------------------- préparation

def _identifiants_valides(identifiants, mode=MODE_PLUSIEURS):
    if mode not in MODES:
        raise SelectionInvalide(str(_("Mode d'impression inconnu.")))
    liste = [normaliser_identifiant(i) or str(i).strip() for i in identifiants or []]  # saisie tolérante : « kn-e/123 » = « KN-E/0000123 »
    if not liste:
        raise SelectionInvalide(str(_("Choisissez au moins une carte.")))
    if mode == MODE_REPETE and len(liste) != 1:
        raise SelectionInvalide(str(_("L'impression en 9 exemplaires porte sur un seul membre : choisissez un seul membre.")))
    if len(liste) > PLAFOND:
        raise SelectionInvalide(str(_("%(n)s cartes au plus par impression.")) % {'n': PLAFOND})
    if len(set(liste)) != len(liste):
        raise SelectionInvalide(str(_("Un membre ne peut être choisi qu'une fois.")))
    return liste


def _abreger(nom, limite=ASBL_MAX):
    """Nom abrégé à un MOT ENTIER : `limite` caractères au plus, « … » compris. Un nom qui tient est rendu tel quel ; un premier mot trop long est coupé."""
    nom = ' '.join((nom or '').split())
    if len(nom) <= limite:
        return nom
    mots, abrege = nom.split(' '), ''
    for mot in mots:
        candidat = f'{abrege} {mot}'.strip()
        if len(candidat) + 1 > limite:
            break
        abrege = candidat
    return f'{abrege}…' if abrege else f'{mots[0][:limite - 1]}…'


def _association(membre):
    """{'asbl': sigle (ou nom abrégé si l'association n'a pas de sigle ; '' sans association), 'nom': nom complet}.
    Plus de logo d'association sur la carte (décision du 2026-11-29)."""
    association = membre.structure
    if association is None:
        return {'asbl': '', 'nom': ''}
    nom, sigle = association.nom or '', (association.sigle or '').strip()
    return {'asbl': sigle or _abreger(nom), 'nom': nom}


def qualite_accordee(qualite, genre):
    """Libellé de la qualité accordé au genre (FEMME : « Conductrice »). Valeurs du formulaire : MOTARD, PROPRIETAIRE, MOTARD ET PROPRIETAIRE ;
    toute autre valeur est reprise telle quelle (première lettre en capitale), vide : ''."""
    qualite = (qualite or '').strip()
    conducteur = 'Conductrice' if (genre or '').strip().upper() == 'FEMME' else 'Conducteur'
    return {'MOTARD': conducteur, 'PROPRIETAIRE': 'Propriétaire',
            'MOTARD ET PROPRIETAIRE': f'{conducteur} et propriétaire'}.get(qualite.upper(), capfirst(qualite.lower()))


def decouper_numero(numero):
    """N° de la carte en « plaque » (guide § 8.8) : ``(code, suite)``. ``KN-E/0000123`` (identifiant F-20) donne ``('KN-E', '0000123')``
    (le gabarit remet la barre oblique) ; un numéro sans « / » ou vide (jamais émis pour une carte, qui exige l'identifiant F-20 ;
    cas de repli défensif) donne ``('', numero)`` : pas de plaque, le numéro est affiché tel quel. Découpage d'affichage seulement."""
    numero = (numero or '').strip()
    code, barre, suite = numero.partition('/')
    if barre and code.strip() and suite.strip():
        return code.strip(), suite.strip()
    return '', numero


def _carte(membre):
    """Dict de carte pour ``components/_carte_imprimable.html``. « Fonction » : champ ``Membre.fonction`` (Membre simple, Membre du comité,
    Associe), tel quel ; vide : '' (le gabarit affiche « — »)."""
    association = _association(membre)
    coordination = coordination_du_membre(membre)
    code, suite = decouper_numero(membre.identifiant)
    return {
        'numero': membre.identifiant or '',
        'code': code,                                 # code de coordination de la plaque ('' sans « / » : pas de plaque)
        'numero_suite': suite,                        # partie après « / » (ou numéro entier sans « / »)
        'nom': membre.nom or '',
        'qualite': qualite_accordee(membre.qualite, membre.genre),
        'fonction': (membre.fonction or '').strip(),
        'antenne': membre.antenne.nom if membre.antenne_id else '',
        'asbl': association['asbl'],                  # sigle, ou nom abrégé sans sigle ; '' sans association
        'province': coordination.nom if coordination else '',
        'photo': reverse('fichier', args=['membre', membre.pk, 'photo']) + '?vignette=1' if membre.photo else None,
        'qr_svg': qr_svg(adresse_verification(membre)),
    }


def preparer(user, identifiants, mode=MODE_PLUSIEURS):
    """Liste de dicts de carte, dans l'ordre demandé. ``mode`` : ``plusieurs`` (une carte par membre, 9 au plus, sans doublon) ou
    ``repete`` (exactement un identifiant, 9 copies de sa carte). Mêmes conditions de délivrance dans les deux modes.
    Lève ``PermissionDenied`` (403), ``SelectionInvalide`` (400 : mode inconnu, sélection invalide, carte indisponible) ou ``Http404``."""
    from django.core.exceptions import PermissionDenied
    if not peut_imprimer_cartes(user):
        raise PermissionDenied
    liste = _identifiants_valides(identifiants, mode)
    trouves = {m.identifiant: m for m in membres_du_perimetre(user)
               .filter(identifiant__in=liste).select_related('antenne__coordination', 'province', 'structure')}
    if len(trouves) != len(liste):
        raise Http404  # inconnu, hors périmètre ou mal formé : même réponse
    membres = [trouves[i] for i in liste]
    indisponibles = [(m.identifiant, motif_indisponibilite(m)) for m in membres if motif_indisponibilite(m)]
    if indisponibles:
        raise SelectionInvalide(f"{indisponibles[0][1]} ({', '.join(i for i, _motif in indisponibles)}).")
    if mode == MODE_REPETE:
        carte = _carte(membres[0])  # un seul QR calculé, 9 copies indépendantes
        return [dict(carte) for _ in range(PLAFOND)]
    return [_carte(m) for m in membres]


def journaliser_impression(user, cartes, mode=MODE_PLUSIEURS):
    """Une ligne F-70 par aperçu généré : auteur, mode, nombre de cartes, identifiants (sans répétition, dans l'ordre).
    Aucune autre donnée personnelle."""
    identifiants = list(dict.fromkeys(c['numero'] for c in cartes))
    return journaliser(user, JournalAction.Action.IMPRESSION_CARTES, libelle=f"{len(cartes)} carte(s) de membre",
                       apres={'mode': mode, 'nombre': len(cartes), 'identifiants': identifiants})
