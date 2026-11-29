"""Vérification publique d'un membre ou d'un engin (S-03, cahier du site § 10.2) : SEUL endroit qui décide ce que le public voit.

LISTE BLANCHE : le résultat est construit champ par champ, puis filtré par ``_liste_blanche`` ; aucun champ de la fiche ne passe « par
défaut ». Jamais exposés : adresse, téléphone, e-mail, naissance, filiation, état civil, n° d'électeur, n° de permis, pièces jointes,
famille, historique, paiements, identifiants internes (clé primaire), jeton QR.

États (propositions à confirmer, docs/decisions.md) :
- ``actif`` et ``a_renouveler`` : affichés ;
- ``supprime`` : « non_valide », sans autre détail ;
- tout autre état (saisi, valide_*, renvoye) : « inconnu », IDENTIQUE à un identifiant qui n'existe pas (on ne révèle pas qu'un dossier
  est en cours) ;
- validité de la carte et de l'identification : ``None`` tant que F-27 (carte) et l'identification annuelle n'existent pas.

Chaque appel est compté dans ``VerificationPublique`` (date, objet, mode, résultat) : ni adresse IP, ni valeur saisie, ni lien vers la fiche.
La limite par adresse IP (20 par heure) est celle du site, qui voit les adresses.

Photo : vignette WebP encodée en base64 (environ 15 Ko au plus), jamais une adresse publique.
"""
import base64
import hmac
import io
import logging
import re

from django.utils import timezone
from PIL import Image, ImageOps, UnidentifiedImageError

from django.db.models import Q

from coptapp.models import Membre, Moto, VerificationPublique
from coptapp.services.identifiants import coordination_du_membre, normaliser_identifiant
from coptapp.validators import nom_vignette

logger = logging.getLogger(__name__)

MODES = ('identifiant', 'numero', 'jeton')
ETATS_AFFICHES = ('actif', 'a_renouveler')
PHOTO_MAX_OCTETS = 15_000
COTES_PHOTO = (128, 112, 96, 80, 64)
QUALITES_PHOTO = (70, 55, 40)

# Champs que le public peut voir : toute autre clé est retirée par ``_liste_blanche``.
CHAMPS_MEMBRE = ('identifiant', 'nom', 'qualite', 'association', 'coordination', 'antenne', 'parking', 'etat', 'validite_carte', 'photo')
CHAMPS_ENGIN = ('numero', 'type', 'marque', 'couleur', 'plaque', 'proprietaire', 'motard', 'etat', 'validite_identification')
CHAMPS_ENVELOPPE = ('resultat', 'objet', 'consulte_le', 'donnees')

_RE_NUMERO = re.compile(r'^[0-9A-Z-]{3,20}$')
_RE_JETON = re.compile(r'^[A-Za-z0-9_-]{16,32}$')


def _liste_blanche(donnees, autorises):
    return {cle: valeur for cle, valeur in donnees.items() if cle in autorises}


def vignette_webp_base64(fichier, max_octets=PHOTO_MAX_OCTETS):
    """Vignette WebP (data URI base64) de `fichier` (FieldFile), au plus `max_octets` d'image ; None si absente, illisible ou trop lourde
    même au plus petit réglage. Lit la vignette 160 px déjà fabriquée si elle existe, sinon l'image."""
    if not fichier:
        return None
    nom = fichier.name
    candidate = nom_vignette(nom)
    nom = candidate if fichier.storage.exists(candidate) else nom
    if not fichier.storage.exists(nom):
        return None
    try:
        with fichier.storage.open(nom, 'rb') as f:
            image = ImageOps.exif_transpose(Image.open(f))
            image.load()
    except (UnidentifiedImageError, OSError, ValueError) as erreur:
        logger.warning('Vignette de vérification illisible (%s)', type(erreur).__name__)
        return None
    image = image.convert('RGB')  # aucune métadonnée ne suit : seuls les pixels sont réencodés
    for cote in COTES_PHOTO:
        copie = image.copy()
        copie.thumbnail((cote, cote))
        for qualite in QUALITES_PHOTO:
            tampon = io.BytesIO()
            copie.save(tampon, 'WEBP', quality=qualite)
            if tampon.tell() <= max_octets:
                return 'data:image/webp;base64,' + base64.b64encode(tampon.getvalue()).decode('ascii')
    return None


# ---------------------------------------------------------------- recherche

def _membre(mode, valeur):
    if mode == 'identifiant':
        cle = normaliser_identifiant(valeur)  # nouveau format ``KN-E/0000123`` ou ancien ``MBR0000001``
        if cle is None:
            return None
        return (Membre.objects.select_related('antenne__coordination', 'province', 'structure')
                .filter(Q(identifiant=cle) | Q(identifiant_mbr=cle)).first())
    if mode == 'jeton' and _RE_JETON.match(valeur):
        trouve = Membre.objects.select_related('antenne__coordination', 'province', 'structure').filter(jeton_qr=valeur).first()
        return trouve if trouve and hmac.compare_digest(trouve.jeton_qr, valeur) else None  # MySQL compare sans tenir compte de la casse
    return None


def _engin(mode, valeur):
    if mode == 'numero':
        cle = valeur.strip().upper()
        if not _RE_NUMERO.match(cle):
            return None
        trouves = list(Moto.objects.select_related('proprietaire').filter(numero__iexact=cle)[:2])
        return trouves[0] if len(trouves) == 1 else None  # numéro ambigu : traité comme inconnu
    if mode == 'jeton' and _RE_JETON.match(valeur):
        trouve = Moto.objects.select_related('proprietaire').filter(jeton_qr=valeur).first()
        return trouve if trouve and hmac.compare_digest(trouve.jeton_qr, valeur) else None
    return None


# ---------------------------------------------------------------- présentation

def etat_public_membre(membre):
    """'actif', 'a_renouveler', 'non_valide' (supprimé) ou None (inconnu pour le public)."""
    if membre.etat == 'supprime' or membre.is_delete:
        return 'non_valide'
    return membre.etat if membre.etat in ETATS_AFFICHES else None


def etat_public_engin(moto, aujourdhui=None):
    """Même vocabulaire pour un engin ; un engin actif dont l'abonnement est échu s'affiche « à renouveler »."""
    if moto.etat == 'supprime' or moto.is_delete:
        return 'non_valide'
    if moto.etat == 'a_renouveler':
        return 'a_renouveler'
    if moto.etat == 'actif':
        aujourdhui = aujourdhui or timezone.localdate()
        return 'a_renouveler' if moto.abonnement and moto.abonnement < aujourdhui else 'actif'
    return None


def _donnees_membre(membre, etat):
    antenne = membre.antenne
    coordination = coordination_du_membre(membre)
    association = membre.structure
    return _liste_blanche({
        'identifiant': membre.identifiant or membre.identifiant_mbr,
        'nom': membre.nom,
        'qualite': membre.qualite,
        'association': (association.sigle or association.nom) if association and association.etat != 'supprime' else None,
        'coordination': coordination.nom if coordination else None,
        'antenne': antenne.nom if antenne else None,
        'parking': membre.code_parking,
        'etat': etat,
        'validite_carte': None,  # F-27 pas encore livrée
        'photo': vignette_webp_base64(membre.photo),
    }, CHAMPS_MEMBRE)


def _donnees_engin(moto, etat):
    proprietaire = moto.proprietaire
    motard = None
    if moto.motard_id and str(moto.motard_id).isdigit():
        motard = Membre.objects.exclude(etat='supprime').filter(pk=int(moto.motard_id)).values_list('nom', flat=True).first()
    return _liste_blanche({
        'numero': moto.numero,
        'type': moto.type_engin,
        'marque': moto.marque,
        'couleur': moto.couleur,
        'plaque': moto.num_plaque,
        'proprietaire': proprietaire.nom if proprietaire and proprietaire.etat != 'supprime' else None,
        'motard': motard,
        'etat': etat,
        'validite_identification': None,  # identification annuelle des engins : pas encore livrée
    }, CHAMPS_ENGIN)


def _enveloppe(resultat, objet, maintenant, donnees=None):
    reponse = {'resultat': resultat, 'objet': objet, 'consulte_le': maintenant.isoformat()}
    if donnees is not None:
        reponse['donnees'] = donnees
    return _liste_blanche(reponse, CHAMPS_ENVELOPPE)


def verifier(mode, valeur, objet=None):
    """Vérifie `valeur` selon `mode` ('identifiant' de membre, 'numero' d'engin ou 'jeton' du QR) et retourne le résultat PUBLIC.

    {'resultat': 'trouve', 'objet': 'membre'|'engin', 'consulte_le': ISO, 'donnees': {liste blanche}}, ou
    {'resultat': 'non_valide', 'objet': ..., 'consulte_le'} (sans autre détail), ou {'resultat': 'inconnu', 'objet': 'inconnu',
    'consulte_le'}. ``objet`` ('membre' ou 'engin') limite la recherche à cet objet : un jeton d'engin demandé comme membre est « inconnu »
    (un lien de membre ne doit jamais afficher un engin). ValueError si le mode ou l'objet est inconnu. La vérification est comptée (``VerificationPublique``) : date, objet, mode, résultat."""
    if mode not in MODES:
        raise ValueError(f'Mode de vérification inconnu : {mode!r}')
    if objet not in (None, 'membre', 'engin'):
        raise ValueError(f'Objet de vérification inconnu : {objet!r}')
    valeur = valeur if isinstance(valeur, str) else ''
    valeur = valeur[:64]  # borne avant toute recherche
    maintenant = timezone.now()
    reponse = None
    if mode in ('identifiant', 'jeton') and objet in (None, 'membre'):
        membre = _membre(mode, valeur)
        if membre is not None:
            etat = etat_public_membre(membre)
            if etat == 'non_valide':
                reponse = _enveloppe('non_valide', 'membre', maintenant)
            elif etat:
                reponse = _enveloppe('trouve', 'membre', maintenant, _donnees_membre(membre, etat))
    if reponse is None and mode in ('numero', 'jeton') and objet in (None, 'engin'):
        moto = _engin(mode, valeur)
        if moto is not None:
            etat = etat_public_engin(moto, timezone.localdate())
            if etat == 'non_valide':
                reponse = _enveloppe('non_valide', 'engin', maintenant)
            elif etat:
                reponse = _enveloppe('trouve', 'engin', maintenant, _donnees_engin(moto, etat))
    if reponse is None:
        reponse = _enveloppe('inconnu', 'inconnu', maintenant)
    VerificationPublique.objects.create(horodatage=maintenant, objet=reponse['objet'], mode=mode, resultat=reponse['resultat'])
    return reponse
