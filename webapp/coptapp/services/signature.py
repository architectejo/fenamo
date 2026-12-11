"""Signature du président national imprimée sur la carte de membre (F-27, décision du 2026-12-11).

Le président (rôle PR, jamais SU ni un autre rôle) dépose son image ; la plus récente ligne ``active`` de ``SignaturePresident`` sert,
avec son nom. Sans dépôt, la carte garde la signature par défaut (fichier statique ``CARTE_SIGNATURE_PRESIDENT``).

L'image envoyée n'est jamais conservée telle quelle : on vérifie le type RÉEL (PNG ou WebP), les dimensions et le poids, on rend le fond
blanc transparent si l'image est pleine (le président envoie souvent une photo de sa signature), on rogne les marges vides, on réduit à
``LARGEUR_MAX`` et on réécrit un PNG neuf (ni métadonnées ni contenu caché). Chaque dépôt est journalisé (sans l'image : F-70).
"""
import logging
from io import BytesIO

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils.translation import gettext as _
from PIL import Image, ImageChops, UnidentifiedImageError

from compte import roles
from compte.models import JournalAction, Nomination
from compte.services.droits import profil_de
from compte.services.journal import journaliser
from coptapp.models import SignaturePresident

journal = logging.getLogger(__name__)

POIDS_MAX = 2 * 1024 * 1024      # octets envoyés
COTE_MAX = 4000                  # px : au-delà, refusé avant tout décodage complet
COTE_MIN = 60                    # px : en dessous, illisible une fois imprimé
LARGEUR_MAX = 1200               # px après réduction (la carte imprime ~22 mm : très largement suffisant)
FORMATS = ('PNG', 'WEBP')
NOM_MAX = 120
SEUIL_ENCRE, SEUIL_FOND = 150, 245   # un pixel plus sombre que SEUIL_ENCRE reste plein ; plus clair que SEUIL_FOND disparaît


def peut_deposer_signature(user):
    """Le président seulement : nomination active de rôle PR."""
    profil = profil_de(user)
    return profil.mode == 'nomination' and profil.role == roles.PR


def nom_du_compte(compte):
    """Nom à imprimer pour un compte : nom du membre lié à sa nomination, sinon nom complet du compte. JAMAIS l'identifiant de connexion
    (c'est le mot de passe initial tant qu'il n'est pas changé)."""
    nomination = Nomination.objects.filter(compte=compte, active=True).select_related('membre').first()
    membre = nomination.membre if nomination else None
    return ((membre.nom if membre and membre.nom else '') or compte.get_full_name() or '').strip()


def signature_active():
    return SignaturePresident.objects.filter(active=True).first()


def nom_du_president():
    """Nom imprimé sous la signature : celui du dernier dépôt, sinon celui du compte qui porte la nomination PR en cours."""
    actuelle = signature_active()
    if actuelle and actuelle.nom:
        return actuelle.nom
    nomination = Nomination.objects.filter(role=roles.PR, active=True).select_related('compte', 'membre').first()
    return nom_du_compte(nomination.compte) if nomination else ''


def _fond_transparent(image):
    """Image RGBA dont le fond blanc devient transparent si elle est entièrement opaque ; rognée au contenu visible."""
    image = image.convert('RGBA')
    rouge, vert, bleu, alpha = image.split()
    if alpha.getextrema()[0] == 255:  # aucune transparence : le « fond » est la couleur claire dominante
        plus_sombre = ImageChops.darker(ImageChops.darker(rouge, vert), bleu)
        alpha = plus_sombre.point(lambda v: 255 if v <= SEUIL_ENCRE else max(0, (SEUIL_FOND - v) * 255 // (SEUIL_FOND - SEUIL_ENCRE)))
        image.putalpha(alpha)
    boite = alpha.point(lambda v: 255 if v > 8 else 0).getbbox()
    if boite is None:
        raise ValidationError(_("L'image est vide : aucune signature visible."), code='vide')
    marge = 4
    gauche, haut, droite, bas = boite
    return image.crop((max(0, gauche - marge), max(0, haut - marge), min(image.width, droite + marge), min(image.height, bas + marge)))


def preparer_image(fichier):
    """Fichier envoyé -> octets d'un PNG propre. ValidationError (codes : vide, trop_lourd, format, dimensions) sinon."""
    if fichier is None or not getattr(fichier, 'size', 0):
        raise ValidationError(_('Choisissez une image de votre signature.'), code='vide')
    if fichier.size > POIDS_MAX:
        raise ValidationError(_("L'image dépasse 2 Mo."), code='trop_lourd')
    try:
        fichier.seek(0)
        image = Image.open(fichier)
        if image.format not in FORMATS:
            raise ValidationError(_("Envoyez une image PNG ou WebP (de préférence sans arrière-plan)."), code='format')
        largeur, hauteur = image.size
        if max(largeur, hauteur) > COTE_MAX or min(largeur, hauteur) < COTE_MIN:
            raise ValidationError(_("L'image doit mesurer au moins %(min)s px de côté et au plus %(max)s px.") % {'min': COTE_MIN, 'max': COTE_MAX}, code='dimensions')
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError, ValueError):
        raise ValidationError(_("Ce fichier n'est pas une image PNG ou WebP lisible."), code='format')
    image = _fond_transparent(image)
    if image.width > LARGEUR_MAX:
        image = image.resize((LARGEUR_MAX, max(1, round(image.height * LARGEUR_MAX / image.width))), Image.LANCZOS)
    sortie = BytesIO()
    image.save(sortie, format='PNG', optimize=True)
    return sortie.getvalue()


@transaction.atomic
def deposer(auteur, fichier, nom=''):
    """Enregistre la nouvelle signature du président et désactive la précédente (conservée). PermissionDenied sauf PR ;
    ValidationError si l'image ou le nom est refusé. `nom` vide : nom du compte. Retourne la ligne créée."""
    if not peut_deposer_signature(auteur):
        raise PermissionDenied
    nom = ' '.join((nom or '').split())
    if len(nom) > NOM_MAX:
        raise ValidationError(_('Le nom est limité à %(n)s caractères.') % {'n': NOM_MAX}, code='nom_trop_long')
    nom = nom or nom_du_compte(auteur)
    contenu = preparer_image(fichier)
    precedente = signature_active()
    if precedente:
        SignaturePresident.objects.filter(pk=precedente.pk).update(active=False)
    nouvelle = SignaturePresident(nom=nom, active=True, deposee_par=auteur)
    nouvelle.fichier.save('signature.png', ContentFile(contenu), save=False)
    nouvelle.save()
    journaliser(auteur, JournalAction.Action.MODIFICATION, nouvelle, avant={'nom': precedente.nom} if precedente else None,
                apres={'nom': nom}, libelle=_('Signature du président'))
    return nouvelle
