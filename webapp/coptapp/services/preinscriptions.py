"""Pré-enregistrement des demandeurs de carte (F-20b, F-20c, F-20d, F-20e) : réception, programmation, suivi, annulation, report,
confirmation au bureau (création du membre), absence, clôture des journées, synthèse quotidienne.

Règles
- Le pré-enregistrement n'est PAS un membre : aucun identifiant F-20, aucun effet sur les effectifs, le circuit § 4.4 ou ``mobapp``. Le
  membre est créé (état « saisi », origine ``preinscription_site``) par ``confirmer_preinscription``, qui attribue son identifiant à ce
  moment-là (``Membre.save`` -> ``services.identifiants``) et reprend les pièces.
- Programmation sous ``select_for_update`` sur la ligne ``ConfigPreinscriptionAntenne`` : jamais deux fois le même (antenne, jour, ordre)
  (contrainte d'unicité en dernier garde-fou ; nouvel essai borné après une collision ou un « database is locked » de SQLite).
- Doublon = IDENTITÉ (nom + date de naissance + téléphone ensemble). Un téléphone déjà utilisé avec une autre identité est ACCEPTÉ et
  seulement signalé à l'agent (``telephones_partages``).
- Plafonds de dépôts, dans l'ordre : par ANTENNE et par jour (dépôts reçus <= capacité du jour de l'antenne x facteur, 409 ``complet``), puis global
  par heure (``PREINSCRIPTION_DEPOTS_PAR_HEURE``, filet, 429). Les images ne sont compressées qu'APRÈS ces contrôles.
- Pièces facultatives (photo, pièce d'identité) : JPEG ou PNG, plafond ``PREINSCRIPTION_PIECE_MAX_MO``, type réel vérifié, EXIF et GPS
  supprimés, recompression comme F-22 (``services.compression``) ; stockage privé. Une pièce refusée refuse le dépôt entier (400) AVANT
  toute écriture.
- Journal F-70 SANS donnée personnelle : le libellé est le code de suivi (aléatoire) ; jamais nom, téléphone, e-mail ni pièce.
- Le suivi public se fait par (code, téléphone) : même ``PreinscriptionIntrouvable`` si le code est inconnu ou si le téléphone ne
  concorde pas. Les limites de débit (10/h par couple, 30 échecs/h par code, 3 dépôts/jour/IP, captcha, champ piège) sont celles de l'API.
- Heure de Kinshasa pour tous les calculs de jour.
"""
import hashlib
import hmac
import logging
import re
import unicodedata
import uuid
import time
from dataclasses import dataclass
from datetime import date, datetime, time as heure, timedelta

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.core.validators import validate_email
from django.db import IntegrityError, OperationalError, transaction
from django.db.models import Count, Max, Q
from django.utils import timezone
from django.utils.translation import gettext as _

from compte import roles
from compte.models import JournalAction, Nomination
from compte.services import droits
from compte.services.journal import journaliser
from coptapp.models import (
    Antenne, AssociationMembre, ConfigPreinscriptionAntenne, Membre, Notification, Preinscription, Province, generer_code_suivi,
)
from coptapp.services import compression
from coptapp.services.calendrier_antenne import FUSEAU, jour_local, prochaine_date_disponible
from coptapp.validators import COTE_MAX, nom_vignette

journal = logging.getLogger(__name__)

ETATS_ACTIFS = ('programmee', 'absente')  # un pré-enregistrement « actif » peut encore aboutir (une absente peut demander une autre date)
AGE_MINIMUM = 18
GENRES = {'homme': 'homme', 'h': 'homme', 'm': 'homme', 'masculin': 'homme', 'femme': 'femme', 'f': 'femme', 'feminin': 'femme', 'féminin': 'femme'}
QUALITES = ('motard', 'proprietaire', 'les_deux')
QUALITE_MEMBRE = {'motard': 'MOTARD', 'proprietaire': 'PROPRIETAIRE', 'les_deux': 'MOTARD ET PROPRIETAIRE'}
CHAMPS_PIECES = ('photo', 'piece_identite')
# Pièces à apporter au bureau (liste figée, décision du 2026-11-30 ; libellés à faire valider par la FENAMO, F-22 et art. 7.2 de la charte).
# L'API donne les CODES (stables, traduits par le site) ; les libellés français restent donnés pour compatibilité.
CODE_PIECE_IDENTITE, CODE_JETON_RESIDENCE, CODE_PHOTO, CODE_PERMIS = 'piece_identite', 'jeton_residence', 'photo', 'permis'
LIBELLES_PIECES = {
    CODE_PIECE_IDENTITE: "Une pièce d'identité en cours de validité",
    CODE_JETON_RESIDENCE: "Le jeton de résidence signé par le chef d'avenue et de quartier",
    CODE_PHOTO: "Une photo d'identité récente",
    CODE_PERMIS: "Le permis de conduire (pour un motard)",
}
CODES_PIECES_A_APPORTER = (CODE_PIECE_IDENTITE, CODE_JETON_RESIDENCE, CODE_PHOTO)
CHAMPS_MEMBRE_MODIFIABLES = ('nom', 'date_naissance', 'lieux_naissance', 'genre', 'titre', 'adresse', 'telephone', 'mail', 'qualite',
                             'code_parking', 'structure', 'nation', 'etat_civil', 'permis', 'categorie', 'brevet', 'village', 'territoire')
_RE_TELEPHONE = re.compile(r'^(?:\+?243|00243|0)?([1-9][0-9]{8})$', re.ASCII)
_RE_NOM = re.compile(r"^[^\d\x00-\x1f<>@#$%^&*=+_{}\[\]|\\/~`]+$")


# ---------------------------------------------------------------- exceptions (codes HTTP de l'API entre parenthèses)

class PreinscriptionInvalide(Exception):
    """Données refusées (400). ``erreurs`` = {champ: [messages]}."""

    def __init__(self, erreurs):
        super().__init__('; '.join(f'{c}: {m}' for c, m in erreurs.items()))
        self.erreurs = erreurs


class PreinscriptionFermee(Exception):
    """L'accueil de l'antenne est fermé ou n'existe pas (403 ``preinscription_fermee``)."""


class DoublonPreinscription(Exception):
    """Un pré-enregistrement actif existe déjà pour cette IDENTITÉ (nom, date de naissance et téléphone identiques ; 409 ``doublon``)."""


class AgendaComplet(Exception):
    """Aucun jour libre dans l'horizon (409 ``complet`` : choisir une autre antenne)."""


class PlafondAntenneAtteint(AgendaComplet):
    """Plafond de dépôts reçus par l'antenne ce jour atteint (409 ``complet``, comme un agenda plein : l'API répond pareil)."""


class ServiceOccupe(Exception):
    """Base occupée (verrou SQLite) après les essais bornés : à réessayer dans quelques secondes (503 avec ``Retry-After``)."""


class PlageInvalide(Exception):
    """Plage horaire d'annulation en lot invalide (début et fin obligatoires, fin après le début)."""


class PlafondHoraireAtteint(Exception):
    """Plafond global de dépôts par heure atteint (429)."""


class PreinscriptionIntrouvable(Exception):
    """Code inconnu OU téléphone non concordant (404, réponse identique dans les deux cas)."""


class NonModifiable(Exception):
    """L'état du pré-enregistrement ne permet pas l'action (409 ``non_modifiable``)."""


class ReportsEpuises(Exception):
    """Le demandeur a déjà utilisé tous ses reports (409 ``reports_epuises``)."""


class MotifRequis(Exception):
    """Un motif est obligatoire pour cette action."""


class DoublonMembre(Exception):
    """À la confirmation : un membre aux mêmes nom, naissance et téléphone existe (``membre``). Rejouer avec ``ignorer_doublon=True``."""

    def __init__(self, membre):
        super().__init__(_('Un membre identique existe déjà.'))
        self.membre = membre


@dataclass
class PreinscriptionRecue:
    """Résultat d'un dépôt. ``doublon_membre`` est INTERNE : ne jamais le renvoyer au demandeur."""
    code: str
    rendez_vous: date
    ordre: int
    antenne: Antenne
    pieces_a_apporter: list
    preinscription: Preinscription
    pieces_codes: list
    doublon_membre: bool = False


# ---------------------------------------------------------------- normalisations

def normaliser_telephone(telephone):
    """``+243`` suivi de 9 chiffres (formes ``0812345678``, ``243…``, ``00243…``, séparateurs tolérés) ; None si invalide."""
    nettoye = re.sub(r'[\s.\-()]', '', str(telephone or ''))
    trouve = _RE_TELEPHONE.match(nettoye)
    return f'+243{trouve.group(1)}' if trouve else None


def normaliser_code(code):
    """Forme canonique d'un code saisi (casse, espaces et tirets tolérés) ; None si ce n'est pas un code. Deux formats : le nouveau
    ``K482915`` (une lettre, six chiffres) et l'ancien ``PRE-XXXXX-XXXXX``, toujours accepté."""
    brut = re.sub(r'[^A-Za-z0-9]', '', str(code or '')).upper()
    if re.fullmatch(r'[A-Z][0-9]{6}', brut):
        return brut
    return f'PRE-{brut[3:8]}-{brut[8:]}' if re.fullmatch(r'PRE[A-Z0-9]{10}', brut) else None


TIRAGES_CODE_MAX = 20  # tirages d'un code de suivi avant de renoncer (une collision est improbable : 10**6 codes par lettre)


def lettre_code_suivi(antenne):
    """Première lettre (A-Z) du code officiel de la coordination de l'antenne ; ``X`` si elle n'en a pas."""
    code = antenne.coordination.code if antenne.coordination_id and antenne.coordination.code else ''
    code = _sans_accents(code).strip().upper()
    return code[:1] if code[:1].isalpha() and code[:1].isascii() else 'X'


def tirer_code_suivi(antenne):
    """Code de suivi libre pour une antenne : jusqu'à 20 tirages, chacun vérifié contre la base (à appeler sous le verrou de l'antenne ;
    la contrainte unique du modèle reste le filet pour deux antennes de la même lettre). Lève IntegrityError si tout est pris."""
    lettre = lettre_code_suivi(antenne)
    for _i in range(TIRAGES_CODE_MAX):
        code = generer_code_suivi(lettre)
        if not Preinscription.objects.filter(code_suivi=code).exists():
            return code
    raise IntegrityError('Aucun code de suivi libre après %d tirages.' % TIRAGES_CODE_MAX)


def _sans_accents(texte):
    return ''.join(c for c in unicodedata.normalize('NFKD', texte) if not unicodedata.combining(c))


def _mots(texte):
    """Mots d'un nom, sans accents, en majuscules, triés : l'ordre nom, postnom, prénom ne compte pas."""
    return sorted(re.findall(r'[A-Z]+', _sans_accents(str(texte or '')).upper()))


def calculer_empreinte(nom_complet, date_naissance, telephone):
    """Empreinte de doublon : nom (mots triés) + date de naissance + 9 derniers chiffres du téléphone."""
    chiffres = re.sub(r'\D', '', str(telephone or ''))[-9:]
    base = '|'.join([' '.join(_mots(nom_complet)), date_naissance.isoformat() if date_naissance else '', chiffres])
    return hashlib.sha256(base.encode()).hexdigest()


def _texte(donnees, champ):
    valeur = donnees.get(champ)
    return re.sub(r'\s+', ' ', valeur).strip() if isinstance(valeur, str) else ''


def codes_pieces_a_apporter(qualite=None):
    """CODES figés des pièces à apporter au bureau ; ``permis`` s'ajoute pour un motard (qualité motard ou les deux)."""
    codes = list(CODES_PIECES_A_APPORTER)
    if qualite in ('motard', 'les_deux'):
        codes.append(CODE_PERMIS)
    return codes


def pieces_a_apporter(qualite=None):
    """Libellés français des pièces à apporter (même ordre que ``codes_pieces_a_apporter``), pour la convocation et la compatibilité de l'API."""
    return [LIBELLES_PIECES[code] for code in codes_pieces_a_apporter(qualite)]


# ---------------------------------------------------------------- pièces

def _plafond_piece():
    return int(float(getattr(settings, 'PREINSCRIPTION_PIECE_MAX_MO', 2)) * 1024 * 1024)


def _controler_piece(fichier):
    """(octets, type réel) d'une pièce envoyée après contrôle de la taille et du type réel ; ValidationError sinon. Ni compression ni écriture
    (la compression, coûteuse, n'a lieu qu'après les contrôles de plafond et de doublon : ``_compresser_pieces``)."""
    plafond = _plafond_piece()
    fichier.seek(0)
    octets = fichier.read(plafond + 1)
    fichier.seek(0)
    if len(octets) > plafond:
        raise ValidationError(_('Fichier trop lourd : %(max)s Mo au maximum.') % {'max': ('%g' % (plafond / 1024 / 1024)).replace('.', ',')})
    type_reel = compression.detecter_type(octets)
    if type_reel not in ('JPEG', 'PNG'):
        raise ValidationError(_('Format refusé : utilisez une image JPEG ou PNG.'))
    return octets, type_reel


def _compresser_pieces(controlees):
    """{champ: (octets compressés sans métadonnées, extension)} des pièces contrôlées. PreinscriptionInvalide si une image est illisible."""
    sortie, erreurs = {}, {}
    for champ, (octets, type_reel) in controlees.items():
        try:
            resultat, rapport = compression.compresser(octets, type_reel, 'defaut' if champ == 'photo' else 'piece',
                                                       cote_max=COTE_MAX if champ == 'photo' else None)
        except ValidationError as e:
            erreurs[champ] = [' '.join(e.messages)]
        else:
            sortie[champ] = (resultat, compression.extension_de(rapport['type_sortie']))
    if erreurs:
        raise PreinscriptionInvalide(erreurs)
    return sortie


def _enregistrer_pieces(pre, pieces):
    """Écrit les pièces préparées dans le stockage privé (comme le récepteur pre_save de F-22 : nom aléatoire, vignette de la photo).
    Appelé APRÈS la validation de la transaction : TOUTE panne (disque, image, base) est journalisée sans donnée personnelle et le dépôt
    reste valable (pièces à apporter au bureau). Retourne les champs réellement enregistrés."""
    champs = {}
    for champ, (octets, extension) in pieces.items():
        try:
            fichier = getattr(pre, champ)
            fichier.save(f'{uuid.uuid4().hex}.{extension}', ContentFile(octets), save=False)
            champs[champ] = fichier.name
        except Exception as erreur:  # noqa: BLE001 - aucune panne de pièce ne doit faire perdre un dépôt déjà validé
            journal.exception('Pièce de pré-enregistrement non enregistrée (%s, champ %s)', type(erreur).__name__, champ)
            continue
        if champ == 'photo':
            try:
                fichier.storage.save(nom_vignette(fichier.name), ContentFile(compression.vignette(octets)))
            except Exception as erreur:  # noqa: BLE001 - la photo reste enregistrée sans vignette
                journal.exception('Vignette de pré-enregistrement non enregistrée (%s)', type(erreur).__name__)
    if champs:
        try:
            Preinscription.objects.filter(pk=pre.pk).update(**champs)
        except Exception as erreur:  # noqa: BLE001
            journal.exception('Pièces de pré-enregistrement non rattachées (%s)', type(erreur).__name__)
            return []
    return sorted(champs)


# ---------------------------------------------------------------- validation et réception

def _resoudre_association(valeur):
    """Association membre ACTIVE désignée par son adresse publique (slug) ou, pour un appel interne, son numéro ; None sinon."""
    if valeur in (None, '', 0):
        return None
    if isinstance(valeur, int) and not isinstance(valeur, bool):
        return AssociationMembre.objects.actives().filter(pk=valeur).first()
    texte = str(valeur).strip()
    return AssociationMembre.objects.actives().filter(slug=texte).first()


def _date_naissance(valeur):
    if isinstance(valeur, datetime):
        return valeur.date()
    if isinstance(valeur, date):
        return valeur
    try:
        return date.fromisoformat(str(valeur).strip())
    except ValueError:
        return None


def valider_preinscription(donnees, fichiers=None, aujourdhui=None):
    """Valide un dépôt SANS rien écrire. Retourne les valeurs nettoyées (dont ``antenne``, ``config``, ``association`` et ``pieces`` : pièces contrôlées, non compressées).

    Ordre : si l'antenne est connue mais son accueil fermé, ``PreinscriptionFermee`` AVANT toute erreur de champ ; sinon
    ``PreinscriptionInvalide`` avec tous les champs en erreur d'un coup. `donnees` : nom, postnom, prenom, genre (homme|femme),
    date_naissance (AAAA-MM-JJ, 18 ans ou plus), telephone, mail (facultatif), qualite (motard|proprietaire|les_deux), coordination (code),
    antenne (code), association (adresse publique, facultative), parking (texte libre, facultatif), consentement (True obligatoire).
    `fichiers` : photo, piece_identite (facultatifs)."""
    donnees = donnees or {}
    fichiers = {c: f for c, f in (fichiers or {}).items() if f}
    aujourdhui = aujourdhui or jour_local()
    erreurs, v = {}, {}

    def erreur(champ, message):
        erreurs.setdefault(champ, []).append(message)

    code_antenne = _texte(donnees, 'antenne')
    antenne = Antenne.objects.select_related('coordination').filter(code=code_antenne).first() if code_antenne else None
    config = ConfigPreinscriptionAntenne.objects.filter(antenne=antenne).first() if antenne else None
    if antenne is not None and (config is None or not config.actif):
        raise PreinscriptionFermee(_('Le pré-enregistrement est fermé pour cette antenne.'))
    if antenne is None:
        erreur('antenne', _('Antenne inconnue.'))
    code_coordination = _texte(donnees, 'coordination')
    if code_coordination:
        coordination = Province.objects.filter(code=code_coordination.upper()).first()
        if coordination is None:
            erreur('coordination', _('Coordination inconnue.'))
        elif antenne is not None and antenne.coordination_id != coordination.pk:
            erreur('antenne', _("Cette antenne n'appartient pas à la coordination choisie."))
    v['antenne'], v['config'] = antenne, config

    for champ, obligatoire in (('nom', True), ('postnom', False), ('prenom', True)):
        v[champ] = _texte(donnees, champ)
        if obligatoire and not v[champ]:
            erreur(champ, _('Ce champ est obligatoire.'))
        elif len(v[champ]) > 40:
            erreur(champ, _('40 caractères au plus.'))
        elif v[champ] and not _RE_NOM.match(v[champ]):
            erreur(champ, _('Caractères non autorisés.'))
    v['genre'] = GENRES.get(_texte(donnees, 'genre').lower())
    if v['genre'] is None:
        erreur('genre', _('Choisir « homme » ou « femme ».'))
    naissance = _date_naissance(donnees.get('date_naissance'))
    v['date_naissance'] = naissance
    if naissance is None:
        erreur('date_naissance', _('Date de naissance invalide (AAAA-MM-JJ).'))
    else:
        age = aujourdhui.year - naissance.year - ((aujourdhui.month, aujourdhui.day) < (naissance.month, naissance.day))
        if naissance.year < 1900 or naissance > aujourdhui:
            erreur('date_naissance', _('Date de naissance invalide.'))
        elif age < AGE_MINIMUM:
            erreur('date_naissance', _('Il faut avoir %(n)d ans ou plus.') % {'n': AGE_MINIMUM})
    v['telephone'] = normaliser_telephone(donnees.get('telephone'))
    if v['telephone'] is None:
        erreur('telephone', _('Format attendu : +243 suivi de 9 chiffres.'))
    v['mail'] = _texte(donnees, 'mail').lower()
    if v['mail']:
        try:
            if len(v['mail']) > 100:
                raise ValidationError('mail')
            validate_email(v['mail'])
        except ValidationError:
            erreur('mail', _('Adresse e-mail invalide.'))
    v['qualite'] = _texte(donnees, 'qualite').lower()
    if v['qualite'] not in QUALITES:
        erreur('qualite', _('Choisir motard, propriétaire ou les deux.'))
    v['parking_libre'] = _texte(donnees, 'parking')
    if len(v['parking_libre']) > 100:
        erreur('parking', _('100 caractères au plus.'))
    v['association'] = _resoudre_association(donnees.get('association'))
    if donnees.get('association') not in (None, '', 0) and v['association'] is None:
        erreur('association', _('Association membre inconnue.'))
    if donnees.get('consentement') is not True:
        erreur('consentement', _("Le consentement au traitement des données est obligatoire."))

    v['pieces'] = {}
    for champ in sorted(set(fichiers) - set(CHAMPS_PIECES)):
        erreur(champ, _('Pièce inconnue.'))
    for champ in CHAMPS_PIECES:
        if champ in fichiers:
            try:
                v['pieces'][champ] = _controler_piece(fichiers[champ])
            except ValidationError as e:
                erreur(champ, ' '.join(e.messages))
    if erreurs:
        raise PreinscriptionInvalide(erreurs)
    return v


def depots_recents(instant=None):
    """Nombre de dépôts reçus durant la dernière heure (toutes antennes)."""
    instant = instant or timezone.now()
    return Preinscription.objects.filter(recue_le__gte=instant - timedelta(hours=1)).count()


def depots_du_jour(antenne, instant=None):
    """Nombre de dépôts REÇUS aujourd'hui (heure de Kinshasa) par l'antenne, quel que soit leur état : une annulation ne libère pas de
    place dans ce plafond (sinon un robot pourrait déposer, annuler et recommencer)."""
    instant = instant or timezone.now()
    debut = datetime.combine(jour_local(instant), heure.min, tzinfo=FUSEAU)
    return Preinscription.objects.filter(antenne=antenne, recue_le__gte=debut, recue_le__lt=debut + timedelta(days=1)).count()


def _journaliser(auteur, pre, action, avant=None, apres=None, motif=''):
    return journaliser(auteur, action, pre, avant=avant, apres=apres, motif=motif, libelle=pre.code_suivi, antenne=pre.antenne,
                       coordination=pre.antenne.coordination)


def plafond_depots_jour(config):
    """Dépôts qu'une antenne peut RECEVOIR par jour : sa capacité du jour × ``PREINSCRIPTION_DEPOTS_JOUR_FACTEUR`` (5 par défaut). Le
    débordement vers les jours ouvrables suivants joue donc jusqu'à ce plafond, qui borne un robot qui viserait une antenne."""
    return config.capacite_jour * max(1, int(getattr(settings, 'PREINSCRIPTION_DEPOTS_JOUR_FACTEUR', 5)))


def _controler_depot(config, empreinte, instant):
    """Contrôles d'un dépôt, dans l'ordre du contrat : doublon d'IDENTITÉ (409 ``doublon``), plafond de l'ANTENNE par jour (409 ``complet``),
    puis plafond global horaire (429). Appelé une première fois sans verrou (avant la compression des pièces), puis sous le verrou de la
    configuration (valeur qui fait foi)."""
    if Preinscription.objects.filter(etat__in=ETATS_ACTIFS, empreinte_doublon=empreinte).exists():
        raise DoublonPreinscription(_('Un pré-enregistrement existe déjà avec ces informations.'))
    if depots_du_jour(config.antenne_id, instant) >= plafond_depots_jour(config):
        raise PlafondAntenneAtteint(_("Cette antenne a reçu tous les dépôts du jour : choisissez une autre antenne ou réessayez demain."))
    if depots_recents(instant) >= int(getattr(settings, 'PREINSCRIPTION_DEPOTS_PAR_HEURE', 600)):
        raise PlafondHoraireAtteint(_('Trop de dépôts : réessayez plus tard.'))


ESSAIS_PROGRAMMATION = 4  # collisions (unicité) ou verrous SQLite : nouvel essai borné


def recevoir_preinscription(donnees, fichiers=None, instant=None):
    """F-20b + F-20c : enregistre un pré-enregistrement et programme son rendez-vous (premier jour ouvrable libre à partir de J+1).

    Lève PreinscriptionFermee (403), PreinscriptionInvalide (400), DoublonPreinscription (409 doublon : même identité seulement),
    PlafondAntenneAtteint ou AgendaComplet (409 complet), PlafondHoraireAtteint (429), ServiceOccupe (503). Ordre : accueil fermé, champs,
    doublon, plafond de l'antenne, agenda complet, plafond global. Un téléphone déjà utilisé avec une AUTRE identité est accepté et signalé
    à l'agent (``telephones_partages``) ; un doublon avec un MEMBRE existant est accepté sans le révéler (``doublon_membre``, interne).
    Les pièces sont compressées après les contrôles de plafond et de doublon. Retourne ``PreinscriptionRecue``."""
    instant = instant or timezone.now()
    aujourdhui = jour_local(instant)
    v = valider_preinscription(donnees, fichiers, aujourdhui)
    nom_complet = ' '.join(x for x in (v['nom'], v['postnom'], v['prenom']) if x)
    empreinte = calculer_empreinte(nom_complet, v['date_naissance'], v['telephone'])
    _controler_depot(v['config'], empreinte, instant)  # refus rapide, sans verrou, AVANT la compression
    pieces = _compresser_pieces(v['pieces']) if v['pieces'] else {}
    doublon_membre = chercher_membre(nom_complet, v['date_naissance'], v['telephone']) is not None
    pre = None
    for essai in range(ESSAIS_PROGRAMMATION):
        try:
            with transaction.atomic():
                config = ConfigPreinscriptionAntenne.objects.select_for_update().select_related('antenne', 'antenne__coordination').get(pk=v['config'].pk)
                if not config.actif:
                    raise PreinscriptionFermee(_('Le pré-enregistrement est fermé pour cette antenne.'))
                _controler_depot(config, empreinte, instant)  # sous verrou : seule valeur qui fait foi
                jour = prochaine_date_disponible(config, aujourdhui=aujourdhui)
                if jour is None:
                    raise AgendaComplet(_("Plus de rendez-vous disponible : choisissez une autre antenne."))
                dernier = Preinscription.objects.filter(antenne=config.antenne, rendez_vous=jour).aggregate(m=Max('ordre'))['m'] or 0
                pre = Preinscription.objects.create(
                    code_suivi=tirer_code_suivi(config.antenne), antenne=config.antenne, association=v['association'], nom=v['nom'], postnom=v['postnom'], prenom=v['prenom'],
                    genre=v['genre'], date_naissance=v['date_naissance'], telephone=v['telephone'], mail=v['mail'], qualite=v['qualite'],
                    parking_libre=v['parking_libre'], rendez_vous=jour, ordre=dernier + 1, recue_le=instant,
                    empreinte_doublon=empreinte, doublon_membre=doublon_membre, consentement_le=instant)
                _journaliser(None, pre, JournalAction.Action.CREATION, apres={'etat': 'programmee', 'rendez_vous': jour, 'ordre': pre.ordre,
                                                                              'nb_joints': len(pieces), 'doublon_membre': doublon_membre},
                             motif='Pré-enregistrement reçu du site (F-20b)')
            break
        except IntegrityError:
            if essai == ESSAIS_PROGRAMMATION - 1:
                raise
        except OperationalError as erreur:
            # SQLite (développement) : « database is locked » quand deux dépôts écrivent ensemble ; MySQL : verrou perdu. Nouvel essai borné.
            if essai == ESSAIS_PROGRAMMATION - 1:
                journal.error('Dépôt abandonné après %d essais : base occupée (%s)', ESSAIS_PROGRAMMATION, type(erreur).__name__)
                raise ServiceOccupe(_('Service occupé : réessayez dans quelques secondes.')) from erreur
            time.sleep(0.05 * (essai + 1))
    enregistrees = _enregistrer_pieces(pre, pieces) if pieces else []
    if set(pieces) - set(enregistrees):
        journal.warning('Pré-enregistrement %s : %d pièce(s) non enregistrée(s), à apporter au bureau', pre.code_suivi, len(set(pieces) - set(enregistrees)))
    return PreinscriptionRecue(code=pre.code_suivi, rendez_vous=pre.rendez_vous, ordre=pre.ordre, antenne=pre.antenne,
                               pieces_a_apporter=pieces_a_apporter(pre.qualite), pieces_codes=codes_pieces_a_apporter(pre.qualite),
                               preinscription=pre, doublon_membre=doublon_membre)


# ---------------------------------------------------------------- membres déjà inscrits

def chercher_membre(nom_complet, date_naissance, telephone):
    """Membre non supprimé aux mêmes nom (mots, quel que soit l'ordre), date de naissance et téléphone (9 derniers chiffres), ou None."""
    chiffres = re.sub(r'\D', '', str(telephone or ''))[-9:]
    mots = _mots(nom_complet)[:12]
    if not chiffres or not mots or date_naissance is None:
        return None
    candidats = Membre.objects.exclude(etat='supprime').filter(date_naissance=date_naissance).exclude(telephone__isnull=True)
    for membre in candidats.only('id', 'nom', 'telephone'):
        if re.sub(r'\D', '', membre.telephone or '')[-9:] == chiffres and _mots(membre.nom)[:12] == mots:
            return membre
    return None


def telephones_partages(lignes):
    """Ensemble des téléphones des `lignes` (pré-enregistrements actifs) qui servent aussi à un AUTRE pré-enregistrement actif d'une identité
    différente (toutes antennes). Signal interne pour l'agent, jamais donné au demandeur ni au site : un téléphone partagé est accepté."""
    telephones = {pre.telephone for pre in lignes if pre.etat in ETATS_ACTIFS}
    if not telephones:
        return set()
    identites = (Preinscription.objects.filter(etat__in=ETATS_ACTIFS, telephone__in=telephones).values('telephone')
                 .annotate(n=Count('empreinte_doublon', distinct=True)))
    return {ligne['telephone'] for ligne in identites if ligne['n'] > 1}


# ---------------------------------------------------------------- suivi public

def etat_affiche(pre):
    """État montré au demandeur. « reprogrammee » (non stocké) : le rendez-vous est encore programmé mais l'antenne en a changé la date
    (fermeture, jour férié, report au bureau) sans que le demandeur ait demandé de report ; un report demandé reste « programmee »."""
    if pre.etat == 'programmee' and pre.rendez_vous_initial and pre.rendez_vous_initial != pre.rendez_vous and pre.nb_reports == 0:
        return 'reprogrammee'
    return pre.etat


def suivi_public(pre):
    """Vue publique d'un pré-enregistrement : jamais nom, téléphone, e-mail, association, parking, pièces ni identifiant interne.
    ``date_initiale`` : premier rendez-vous donné si la date a changé depuis (report ou reprogrammation), sinon None."""
    config = ConfigPreinscriptionAntenne.objects.filter(antenne_id=pre.antenne_id).first()
    maximum = int(getattr(settings, 'PREINSCRIPTION_REPORTS_MAX', 2))
    return {
        'code': pre.code_suivi, 'etat': etat_affiche(pre), 'rendez_vous': pre.rendez_vous, 'ordre': pre.ordre,
        'date_initiale': pre.rendez_vous_initial if pre.rendez_vous_initial and pre.rendez_vous_initial != pre.rendez_vous else None,
        'antenne': {'code': pre.antenne.code, 'nom': pre.antenne.nom, 'adresse_bureau': config.adresse_bureau if config else '',
                    'horaires': config.horaires if config else ''},
        'reports_restants': max(0, maximum - pre.nb_reports) if pre.etat in ETATS_ACTIFS else 0,
        'mise_a_jour': pre.mise_a_jour,
    }


def _trouver(code, telephone):
    code = normaliser_code(code)
    tel = normaliser_telephone(telephone)
    pre = Preinscription.objects.select_related('antenne', 'antenne__coordination').filter(code_suivi=code).first() if code else None
    attendu = pre.telephone if pre else '+243000000000'
    concorde = hmac.compare_digest(attendu.encode(), (tel or '').encode())
    if pre is None or tel is None or not concorde:
        raise PreinscriptionIntrouvable(_('Pré-enregistrement introuvable.'))
    return pre


def suivre_preinscription(code, telephone):
    """Suivi par (code, téléphone). PreinscriptionIntrouvable (404) si le code est inconnu OU si le téléphone ne concorde pas."""
    return suivi_public(_trouver(code, telephone))


# ---------------------------------------------------------------- annulation, report, absence

def _verrouiller(pre):
    """Configuration de l'antenne puis ligne du pré-enregistrement, verrouillées dans CET ordre (comme la programmation)."""
    config = ConfigPreinscriptionAntenne.objects.select_for_update().filter(antenne_id=pre.antenne_id).first()
    return config, Preinscription.objects.select_for_update().select_related('antenne', 'antenne__coordination').get(pk=pre.pk)


def _clore(pre, etat, auteur, motif, instant):
    avant = {'etat': pre.etat, 'rendez_vous': pre.rendez_vous}
    Preinscription.objects.filter(pk=pre.pk).update(etat=etat, cloturee_le=instant, traitee_par=auteur, traitee_le=instant, motif=motif,
                                                    mise_a_jour=instant)
    pre.refresh_from_db()
    _journaliser(auteur, pre, JournalAction.Action.MODIFICATION, avant=avant, apres={'etat': etat}, motif=motif)


def _annuler(pre, auteur, motif, instant):
    with transaction.atomic():
        _config, pre = _verrouiller(pre)
        if pre.etat not in ETATS_ACTIFS:
            raise NonModifiable(_("Ce pré-enregistrement ne peut plus être annulé."))
        _clore(pre, 'annulee', auteur, motif, instant)
    return pre


def annuler_preinscription(code, telephone, instant=None):
    """Annulation par le demandeur (code + téléphone). NonModifiable si déjà traitée, annulée ou expirée. Retourne le suivi public."""
    pre = _annuler(_trouver(code, telephone), None, 'Annulée par le demandeur', instant or timezone.now())
    return suivi_public(pre)


def annuler_au_bureau(auteur, pre, motif, instant=None):
    """F-20d : annulation au bureau, motif OBLIGATOIRE (MotifRequis). PermissionDenied hors du périmètre de l'agent."""
    if not droits.peut_accueillir(auteur, pre.antenne):
        raise PermissionDenied
    motif = (motif or '').strip()
    if not motif:
        raise MotifRequis(_('Le motif est obligatoire.'))
    return _annuler(pre, auteur, motif, instant or timezone.now())


def annuler_plage(auteur, antenne, debut, fin, motif, instant=None):
    """Annulation EN LOT (réponse à un dépôt massif) des pré-enregistrements actifs d'une antenne REÇUS entre `debut` (inclus) et `fin` (exclu),
    deux datetimes aware. Réservée à qui configure l'accueil (VA, VP, VN, PR, SU ; l'AT ne le peut pas : PermissionDenied). Motif OBLIGATOIRE
    (MotifRequis) ; PlageInvalide si la plage est vide ou inversée. Les confirmés ne sont jamais touchés. Chaque annulation écrit sa ligne de
    journal (code de suivi, motif) et une ligne de synthèse est écrite sur l'accueil de l'antenne. Retourne le nombre d'annulations."""
    if not droits.peut_configurer_accueil(auteur, antenne):
        raise PermissionDenied
    motif = ' '.join((motif or '').split())
    if not motif:
        raise MotifRequis(_('Le motif est obligatoire.'))
    if debut is None or fin is None or fin <= debut:
        raise PlageInvalide(_("Choisissez une plage horaire valide : l'heure de fin doit suivre l'heure de début."))
    instant = instant or timezone.now()
    with transaction.atomic():
        config = ConfigPreinscriptionAntenne.objects.select_for_update().filter(antenne=antenne).first()
        lignes = list(Preinscription.objects.select_for_update().select_related('antenne', 'antenne__coordination')
                      .filter(antenne=antenne, etat__in=ETATS_ACTIFS, recue_le__gte=debut, recue_le__lt=fin).order_by('pk'))
        for pre in lignes:
            _clore(pre, 'annulee', auteur, motif, instant)
        if lignes and config is not None:
            journaliser(auteur, JournalAction.Action.MODIFICATION, config, apres={'annulees': len(lignes), 'debut': debut.isoformat(), 'fin': fin.isoformat()},
                        libelle=antenne.nom or str(antenne.pk), motif=f'Annulation en lot des dépôts reçus : {motif}', antenne=antenne,
                        coordination=antenne.coordination)
    return len(lignes)


def _reporter(pre, auteur, motif, compter, instant):
    aujourdhui = jour_local(instant)
    maximum = int(getattr(settings, 'PREINSCRIPTION_REPORTS_MAX', 2))
    with transaction.atomic():
        config, pre = _verrouiller(pre)
        if pre.etat not in ETATS_ACTIFS or config is None:
            raise NonModifiable(_("Ce pré-enregistrement ne peut plus être reporté."))
        if compter and pre.nb_reports >= maximum:
            raise ReportsEpuises(_('Vous avez déjà utilisé vos reports.'))
        jour = prochaine_date_disponible(config, apres=max(pre.rendez_vous, aujourdhui), aujourdhui=aujourdhui)
        if jour is None:
            raise AgendaComplet(_('Plus de rendez-vous disponible.'))
        dernier = Preinscription.objects.filter(antenne_id=pre.antenne_id, rendez_vous=jour).aggregate(m=Max('ordre'))['m'] or 0
        avant = {'etat': pre.etat, 'rendez_vous': pre.rendez_vous, 'ordre': pre.ordre, 'nb_reports': pre.nb_reports}
        Preinscription.objects.filter(pk=pre.pk).update(
            etat='programmee', rendez_vous=jour, ordre=dernier + 1, cloturee_le=None, mise_a_jour=instant,
            rendez_vous_initial=pre.rendez_vous_initial or pre.rendez_vous,
            nb_reports=pre.nb_reports + (1 if compter else 0), traitee_par=auteur if auteur else pre.traitee_par_id,
            traitee_le=instant if auteur else pre.traitee_le)
        pre.refresh_from_db()
        _journaliser(auteur, pre, JournalAction.Action.MODIFICATION, avant=avant,
                     apres={'etat': 'programmee', 'rendez_vous': jour, 'ordre': pre.ordre, 'nb_reports': pre.nb_reports},
                     motif=motif or ('Report demandé par le demandeur' if compter else 'Report au bureau'))
    return pre


def reporter_preinscription(code, telephone, instant=None):
    """Report demandé par le demandeur (2 au plus : ReportsEpuises) à la première date libre APRÈS le rendez-vous actuel (ou à partir de
    J+1 si le rendez-vous est passé). NonModifiable ; AgendaComplet. Retourne le suivi public."""
    return suivi_public(_reporter(_trouver(code, telephone), None, '', True, instant or timezone.now()))


def reporter_au_bureau(auteur, pre, motif='', instant=None):
    """F-20d : report au premier jour libre par un agent (ne consomme pas les reports du demandeur)."""
    if not droits.peut_accueillir(auteur, pre.antenne):
        raise PermissionDenied
    return _reporter(pre, auteur, (motif or '').strip(), False, instant or timezone.now())


def marquer_absente(auteur, pre, motif='', instant=None):
    """F-20d : le demandeur ne s'est pas présenté. Possible seulement le jour du rendez-vous ou après (NonModifiable avant). Le
    pré-enregistrement reste « actif » : il peut demander une nouvelle date, sinon il expire (``cloturer_rendez_vous``)."""
    if not droits.peut_accueillir(auteur, pre.antenne):
        raise PermissionDenied
    instant = instant or timezone.now()
    with transaction.atomic():
        _config, pre = _verrouiller(pre)
        if pre.etat != 'programmee':
            raise NonModifiable(_("Seul un rendez-vous programmé peut être déclaré absent."))
        if pre.rendez_vous > jour_local(instant):
            raise NonModifiable(_("Le rendez-vous n'a pas encore eu lieu : il ne peut pas être déclaré absent."))
        _clore(pre, 'absente', auteur, (motif or '').strip() or 'Absent au rendez-vous', instant)
    return pre


# ---------------------------------------------------------------- confirmation au bureau (F-20d)

def donnees_membre_depuis(pre):
    """Valeurs de préremplissage du formulaire F-20 d'après le pré-enregistrement (clés = champs de ``Membre``)."""
    return {
        'nom': pre.nom_complet[:50], 'date_naissance': pre.date_naissance, 'genre': pre.genre.upper(), 'telephone': pre.telephone,
        'mail': pre.mail or None, 'qualite': QUALITE_MEMBRE[pre.qualite], 'code_parking': pre.parking_libre or None,
        'structure': pre.association,
    }


def _copier_piece(pre, membre, source, cible):
    """Reprend une pièce reçue (F-22) : copie des octets vers la fiche du membre ; le récepteur pre_save du membre la traite à l'enregistrement."""
    fichier = getattr(pre, source)
    if not fichier:
        return False
    try:
        with fichier.storage.open(fichier.name, 'rb') as f:
            octets = f.read()
    except OSError as erreur:
        journal.error('Pièce de pré-enregistrement illisible à la confirmation (%s, champ %s)', type(erreur).__name__, source)
        return False
    extension = fichier.name.rsplit('.', 1)[-1]
    setattr(membre, cible, ContentFile(octets, name=f'{uuid.uuid4().hex}.{extension}'))
    return True


def confirmer_preinscription(auteur, pre, champs=None, fichiers=None, ignorer_doublon=False, instant=None):
    """F-20d : confirme le demandeur au bureau et CRÉE le membre à l'état « saisi » (origine ``preinscription_site``, rattaché à l'antenne et
    à sa coordination). L'identifiant F-20 est attribué à ce moment (``Membre.save``, compteur de la coordination sous verrou) ; photo et
    pièce d'identité reçues sont reprises (``photo``, ``fiche_id``). `champs` : corrections de l'agent (liste blanche
    ``CHAMPS_MEMBRE_MODIFIABLES``). `fichiers` : pièces prises au bureau (``photo``, ``piece_identite``), qui REMPLACENT celles reçues en ligne ;
    elles sont attachées au membre dans la même transaction que sa création (un seul ``Membre.save``). Contrôle de doublon F-20 (nom + naissance + téléphone) : DoublonMembre sauf ``ignorer_doublon``.
    PermissionDenied hors périmètre ; NonModifiable si le pré-enregistrement n'est pas programmé ou absent. Retourne le Membre."""
    if not droits.peut_accueillir(auteur, pre.antenne):
        raise PermissionDenied
    instant = instant or timezone.now()
    with transaction.atomic():
        _config, pre = _verrouiller(pre)
        if pre.etat not in ETATS_ACTIFS or pre.membre_id:
            raise NonModifiable(_("Ce pré-enregistrement ne peut plus être confirmé."))
        valeurs = donnees_membre_depuis(pre)
        valeurs.update({k: v for k, v in (champs or {}).items() if k in CHAMPS_MEMBRE_MODIFIABLES})
        if not ignorer_doublon:
            existant = chercher_membre(valeurs.get('nom'), valeurs.get('date_naissance'), valeurs.get('telephone'))
            if existant is not None:
                raise DoublonMembre(existant)
        membre = Membre(antenne=pre.antenne, province=pre.antenne.coordination, user=auteur, origine='preinscription_site', etat='saisi', **valeurs)
        fichiers = {c: f for c, f in (fichiers or {}).items() if f and c in CHAMPS_PIECES}
        for source, cible in (('photo', 'photo'), ('piece_identite', 'fiche_id')):
            if source in fichiers:
                setattr(membre, cible, fichiers[source])
            else:
                _copier_piece(pre, membre, source, cible)
        membre.save()
        avant = {'etat': pre.etat}
        Preinscription.objects.filter(pk=pre.pk).update(etat='confirmee', membre=membre, traitee_par=auteur, traitee_le=instant,
                                                        cloturee_le=instant, mise_a_jour=instant)
        pre.refresh_from_db()
        _journaliser(auteur, pre, JournalAction.Action.MODIFICATION, avant=avant, apres={'etat': 'confirmee', 'membre': membre.pk},
                     motif='Confirmé au bureau (F-20d) : fiche membre créée')
        journaliser(auteur, JournalAction.Action.CREATION, membre, apres={'etat': 'saisi', 'origine': 'preinscription_site'},
                    libelle=membre.identifiant or f'membre {membre.pk}', motif='Création depuis un pré-enregistrement (F-20d)')
    return membre


# ---------------------------------------------------------------- écran « Rendez-vous du jour »

def rendez_vous_du_jour(user, antenne, jour=None, recherche='', etats=('programmee', 'confirmee', 'absente')):
    """Pré-enregistrements d'une antenne un jour donné (aujourd'hui à Kinshasa par défaut), dans l'ordre d'arrivée. Recherche par code,
    téléphone ou nom. PermissionDenied si `user` n'a pas l'accueil de cette antenne (la vue la traduit en 404 ou 403)."""
    if not droits.peut_accueillir(user, antenne):
        raise PermissionDenied
    liste = Preinscription.objects.filter(antenne=antenne, rendez_vous=jour or jour_local(), etat__in=etats).order_by('ordre')
    recherche = (recherche or '').strip()
    if recherche:
        chiffres = re.sub(r'\D', '', recherche)
        # Chaque mot doit figurer dans le nom, le postnom ou le prénom (ET entre les mots, OU entre les champs)
        mots = Q()
        for mot in recherche.split():
            mots &= Q(nom__icontains=mot) | Q(postnom__icontains=mot) | Q(prenom__icontains=mot)
        filtre = mots | Q(code_suivi__icontains=recherche)
        code = normaliser_code(recherche)  # « k 482-915 » retrouve K482915 ; un ancien code se retrouve aussi sans tirets
        if code:
            filtre |= Q(code_suivi=code)
        if len(chiffres) >= 4:
            filtre |= Q(telephone__contains=chiffres[-9:])
        liste = liste.filter(filtre)
    return liste


# ---------------------------------------------------------------- clôture des journées et synthèse (cron)

def cloturer_rendez_vous(instant=None, simulation=False):
    """F-20e, chaque soir : un rendez-vous passé et non confirmé devient « absent » ; un absent depuis ``PREINSCRIPTION_EXPIRATION_JOURS`` jours
    expire. Les rendez-vous du jour ne sont clos qu'à partir de ``PREINSCRIPTION_CLOTURE_HEURE`` (heure de Kinshasa). Journalisé (code de suivi
    seulement). Envoie ensuite la synthèse quotidienne (F-42). Retourne {absentes, expirees, notifications}."""
    instant = instant or timezone.now()
    aujourdhui = jour_local(instant)
    heure = timezone.localtime(instant, FUSEAU).hour
    limite = aujourdhui if heure >= int(getattr(settings, 'PREINSCRIPTION_CLOTURE_HEURE', 20)) else aujourdhui - timedelta(days=1)
    expiration = instant - timedelta(days=int(getattr(settings, 'PREINSCRIPTION_EXPIRATION_JOURS', 30)))
    resultat = {'absentes': 0, 'expirees': 0, 'notifications': 0}
    a_marquer = Preinscription.objects.filter(etat='programmee', rendez_vous__lte=limite)
    a_expirer = Preinscription.objects.filter(etat='absente', cloturee_le__lt=expiration)
    if simulation:
        resultat['absentes'], resultat['expirees'] = a_marquer.count(), a_expirer.count()
        return resultat
    for pk in list(a_marquer.values_list('pk', flat=True)):
        with transaction.atomic():
            pre = Preinscription.objects.select_for_update().select_related('antenne', 'antenne__coordination').get(pk=pk)
            if pre.etat != 'programmee':
                continue
            avant = {'etat': 'programmee', 'rendez_vous': pre.rendez_vous}
            Preinscription.objects.filter(pk=pk).update(etat='absente', cloturee_le=instant, mise_a_jour=instant, motif='Absent au rendez-vous')
            pre.refresh_from_db()
            _journaliser(None, pre, JournalAction.Action.MODIFICATION, avant=avant, apres={'etat': 'absente'}, motif='Clôture de la journée (F-20e)')
            resultat['absentes'] += 1
    for pk in list(a_expirer.values_list('pk', flat=True)):
        with transaction.atomic():
            pre = Preinscription.objects.select_for_update().select_related('antenne', 'antenne__coordination').get(pk=pk)
            if pre.etat != 'absente':
                continue
            # cloturee_le garde la date de l'absence : la purge compte à partir d'elle
            Preinscription.objects.filter(pk=pk).update(etat='expiree', mise_a_jour=instant, motif='Expiré faute de nouvelle date demandée')
            pre.refresh_from_db()
            _journaliser(None, pre, JournalAction.Action.MODIFICATION, avant={'etat': 'absente'}, apres={'etat': 'expiree'},
                         motif='Expiration (F-20e)')
            resultat['expirees'] += 1
    resultat['notifications'] = notifier_syntheses(aujourdhui)
    return resultat


def notifier_syntheses(jour=None):
    """F-42 : UNE notification de synthèse par jour et par antenne aux VA et AT de l'antenne : pré-enregistrements reçus ce jour et rendez-vous du
    prochain jour d'accueil. Sans donnée personnelle ; rejouable sans doublon (même titre le même jour pour le même compte). Retourne le
    nombre de notifications créées. Le VI ne reçoit que des agrégats, jamais de notification nominative (aucune n'est créée pour lui)."""
    jour = jour or jour_local()
    creees = 0
    suivant = jour + timedelta(days=1)
    for config in ConfigPreinscriptionAntenne.objects.filter(actif=True).select_related('antenne'):
        antenne = config.antenne
        recues = Preinscription.objects.filter(antenne=antenne, recue_le__date=jour).count()
        a_venir = Preinscription.objects.filter(antenne=antenne, etat='programmee', rendez_vous__gte=suivant).order_by('rendez_vous') \
            .values_list('rendez_vous', flat=True).first()
        if not recues and a_venir is None:
            continue
        demain = Preinscription.objects.filter(antenne=antenne, etat='programmee', rendez_vous=a_venir).count() if a_venir else 0
        titre = f'Pré-enregistrements du {jour:%d/%m/%Y} : {antenne.nom}'[:255]
        texte = f'{recues} nouveau(x) pré-enregistrement(s) reçu(s) aujourd\'hui.'
        if a_venir:
            texte += f' Prochain jour d\'accueil chargé : {a_venir:%d/%m/%Y}, {demain} rendez-vous.'
        comptes = (Nomination.objects.filter(active=True, compte__is_active=True, antenne=antenne, role__in=(roles.VA, roles.AT))
                   .values_list('compte_id', flat=True).distinct())
        for compte_id in comptes:
            if not Notification.objects.filter(user_id=compte_id, titre=titre).exists():
                Notification.objects.create(user_id=compte_id, titre=titre, description=texte)
                creees += 1
    return creees
