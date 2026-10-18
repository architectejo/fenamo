"""Validation et traitement des images téléversées (cahier des charges web § 9.2 et F-22).

- `valider_image` : validateur réutilisable (``validators=[valider_image]`` sur un champ, ou appel direct dans une
  vue qui affecte un fichier à la main). Contrôle la taille et le TYPE RÉEL avec Pillow (JPEG, PNG, WebP) ; un SVG,
  un HTML ou tout autre fichier renommé en .jpg est refusé. L'extension envoyée n'est jamais crue.
- `traiter_image` : compresse l'image sans perte visible (coptapp.services.compression : métadonnées EXIF/GPS toujours supprimées),
  impose l'extension du format réel, donne un nom aléatoire, réduit à 1200 px de côté au plus et fabrique une vignette de 160 px.
  Les pièces jointes (PDF, JPEG, PNG) passent par la même compression (``_traiter_fichiers``).
- `traiter_images_avant_enregistrement` : récepteur ``pre_save`` branché sur les modèles qui portent des images
  (voir ``coptapp.apps``) : tout nouveau fichier image est ainsi traité, y compris quand une vue l'affecte directement.

Réglage : ``UPLOAD_IMAGE_MAX_MO`` (variable d'environnement, 3 par défaut).
"""
import re
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import models, transaction
from django.utils.translation import gettext_lazy as _
from PIL import Image, UnidentifiedImageError

from coptapp.services import compression
from coptapp.services.compression import PIXELS_MAX

# Format réel détecté par Pillow -> extension imposée.
FORMATS = {'JPEG': 'jpg', 'PNG': 'png', 'WEBP': 'webp'}
COTE_MAX = 1200
COTE_VIGNETTE = 160
# Pièces à lire en détail (scans) ou fonds d'écran : côté maximal plus grand, par nom de champ.
COTE_MAX_PAR_CHAMP = {'capture_justice': 2000, 'preuve_de_paiement': 2000, 'image_background': 1920}
USAGE_PAR_CHAMP = {'capture_justice': 'scan', 'preuve_de_paiement': 'scan', 'image_background': 'fond'}
SUFFIXE_VIGNETTE = '_vignette'


def taille_max_octets():
    return int(float(getattr(settings, 'UPLOAD_IMAGE_MAX_MO', 3)) * 1024 * 1024)


def _ouvrir(fichier):
    """Ouvre et décode `fichier` UNE fois avec Pillow ; retourne (image décodée, format réel normalisé).

    Un MPO (JPEG multi-images des téléphones) est ramené à JPEG. Les dimensions sont contrôlées avant le décodage.
    """
    try:
        fichier.seek(0)
        image = Image.open(fichier)
        if image.width * image.height > PIXELS_MAX:
            raise ValidationError(_("Image trop grande (nombre de pixels)."), code='image_trop_grande')
        format_reel = 'JPEG' if image.format == 'MPO' else image.format
        image.load()  # décode : une image tronquée ou piégée échoue ici
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, EOFError, Image.DecompressionBombError):
        raise ValidationError(_("Le fichier n'est pas une image valide (JPEG, PNG ou WebP)."), code='image_invalide')
    finally:
        try:
            fichier.seek(0)
        except (OSError, ValueError):
            pass  # fichier déjà fermé : rien à repositionner
    return image, format_reel


def _controler_taille(fichier):
    if fichier.size > taille_max_octets():
        raise ValidationError(
            _("Image trop lourde : %(max)s Mo au maximum."), code='image_trop_lourde',
            params={'max': ('%g' % float(getattr(settings, 'UPLOAD_IMAGE_MAX_MO', 3))).replace('.', ',')},
        )


def valider_image(fichier):
    """Validateur Django : taille <= UPLOAD_IMAGE_MAX_MO et type réel JPEG / PNG / WebP.

    Un fichier déjà enregistré (non remplacé) n'est pas revalidé.
    """
    if not fichier or getattr(fichier, '_committed', False):
        return
    _controler_taille(fichier)
    format_reel = _ouvrir(fichier)[1]
    if format_reel not in FORMATS:
        raise ValidationError(_("Format refusé : utilisez une image JPEG, PNG ou WebP."), code='image_format')


def _lire(fichier):
    fichier.seek(0)
    octets = fichier.read()
    fichier.seek(0)
    return octets


def traiter_image(fichier, cote_max=COTE_MAX, usage='defaut', sortie=None):
    """Image compressée sans perte visible et sans métadonnées. Retourne (octets, octets de la vignette, extension).

    Contrôle la taille et le type réel AVANT toute compression (``coptapp.services.compression.compresser`` : orientation appliquée,
    EXIF/GPS retirés, réduction au plafond sans agrandissement, JPEG qualité 85, PNG optimisé sans perte). Lève ValidationError.
    """
    _controler_taille(fichier)
    octets = _lire(fichier)
    type_reel = compression.detecter_type(octets)
    if type_reel not in FORMATS:
        raise ValidationError(_("Format refusé : utilisez une image JPEG, PNG ou WebP."), code='image_format')
    principale, rapport = compression.compresser(octets, type_reel, usage, cote_max=cote_max, sortie=sortie)
    type_sortie = rapport['type_sortie']
    return principale, compression.vignette(principale), FORMATS[type_sortie]


def nom_vignette(nom):
    """Nom de la vignette stockée à côté de l'image `nom` : ``abc.jpg`` -> ``abc_vignette.jpg``."""
    racine, _point, extension = nom.rpartition('.')
    return f'{racine}{SUFFIXE_VIGNETTE}.{extension}' if racine else f'{nom}{SUFFIXE_VIGNETTE}'


def _champs_fichiers(modele, images=True, pieces=True):
    for champ in modele._meta.concrete_fields:
        if isinstance(champ, models.ImageField):
            if images:
                yield champ
        elif isinstance(champ, models.FileField) and pieces:
            yield champ


def _encore_utilise(nom):
    """Vrai si un autre enregistrement (de n'importe quel modèle à fichiers) référence encore `nom`."""
    from django.apps import apps
    for modele in apps.get_models():
        for champ in _champs_fichiers(modele):
            if modele._default_manager.filter(**{champ.attname: nom}).exists():
                return True
    return False


def planifier_suppression(stockage, nom, avec_vignette=True):
    """Supprime le fichier `nom` (et sa vignette) APRÈS validation de la transaction, s'il n'est plus utilisé."""
    if not nom:
        return

    def supprimer():
        if _encore_utilise(nom):
            return
        for cible in ((nom, nom_vignette(nom)) if avec_vignette else (nom,)):
            stockage.delete(cible)  # ne lève rien si le fichier n'existe plus

    transaction.on_commit(supprimer)


def _anciens_fichiers(sender, instance, champs):
    """{attname: ancien nom} des champs de `instance` enregistrés en base (vide pour une nouvelle ligne)."""
    if not instance.pk:
        return {}
    return sender._default_manager.filter(pk=instance.pk).values(*[c.attname for c in champs]).first() or {}


def _traiter_fichiers(sender, instance, images):
    champs = list(_champs_fichiers(sender, images=images, pieces=not images))
    anciens = None
    for champ in champs:
        if getattr(champ, 'traitement_propre', False):
            continue  # champ traité par son propre récepteur (virtrine.services.medias : WebP, PDF public, APK)
        fichier = getattr(instance, champ.attname)
        nouveau = bool(fichier) and not getattr(fichier, '_committed', True)
        if fichier and not nouveau:
            continue
        if nouveau:
            if images:
                principale, vignette, extension = traiter_image(
                    fichier, COTE_MAX_PAR_CHAMP.get(champ.name, COTE_MAX), usage=USAGE_PAR_CHAMP.get(champ.name, 'defaut'))
                fichier.save(f'{uuid.uuid4().hex}.{extension}', ContentFile(principale), save=False)
                champ.storage.save(nom_vignette(fichier.name), ContentFile(vignette))
            else:
                valider_piece(fichier, champ.name)  # type réel et taille TOUJOURS avant la compression
                extension = type_reel_piece(fichier)
                octets, _rapport = compression.compresser(_lire(fichier), {'pdf': 'PDF', 'jpg': 'JPEG', 'png': 'PNG'}[extension], 'piece')
                fichier.save(f'{uuid.uuid4().hex}.{extension}', ContentFile(octets), save=False)
        if anciens is None:
            anciens = _anciens_fichiers(sender, instance, champs)
        ancien = anciens.get(champ.attname)
        if ancien and ancien != (fichier.name if fichier else None):
            planifier_suppression(champ.storage, ancien, avec_vignette=images)


def traiter_images_avant_enregistrement(sender, instance, **kwargs):
    """Récepteur pre_save : traite chaque nouveau fichier des ImageField de `instance` (type réel, nom aléatoire,
    1200 px, vignette) et supprime, après validation de la transaction, l'ancien fichier remplacé ou retiré."""
    _traiter_fichiers(sender, instance, images=True)


def supprimer_fichiers_apres_suppression(sender, instance, **kwargs):
    """Récepteur post_delete : supprime les fichiers de la ligne effacée, après validation de la transaction."""
    for champ in _champs_fichiers(sender):
        planifier_suppression(champ.storage, getattr(instance, champ.attname).name or None,
                              avec_vignette=isinstance(champ, models.ImageField))


def erreur_image(fichier):
    """Message d'erreur (texte) si `fichier` est refusé par `valider_image`, sinon None. Pour les vues qui affectent un
    fichier à la main (hors formulaire) : à appeler AVANT toute modification des données."""
    try:
        valider_image(fichier)
    except ValidationError as erreur:
        return ' '.join(erreur.messages)
    return None


# ---------------------------------------------------------------- pièces jointes (PDF, JPEG, PNG)

EXTENSIONS_PIECES = {'pdf': 'pdf', 'JPEG': 'jpg', 'PNG': 'png'}


# Pièces plus lourdes que la norme (3 Mo) : statuts, agrément et preuve de paiement d'une association membre (art. 9), 5 Mo chacune
# (réglage UPLOAD_PIECE_ASSOCIATION_MAX_MO) ; le total par association est borné à part (services.associations, 12 Mo).
CHAMPS_PIECES_ASSOCIATION = ('piece_statuts', 'piece_agrement', 'piece_paiement')


def plafond_mo_champ(nom_champ=None):
    """Plafond en Mo d'une pièce : celui des pièces d'association pour leurs champs, sinon ``UPLOAD_PIECE_MAX_MO``."""
    if nom_champ in CHAMPS_PIECES_ASSOCIATION:
        return float(getattr(settings, 'UPLOAD_PIECE_ASSOCIATION_MAX_MO', 5))
    return float(getattr(settings, 'UPLOAD_PIECE_MAX_MO', 3))


def taille_max_piece_octets(nom_champ=None):
    return int(plafond_mo_champ(nom_champ) * 1024 * 1024)


# Éléments actifs d'un PDF refusés : noms PDF comparés EN ENTIER (``/AA`` et ``/JS`` exacts : une police ``/AAAAAA+Arial``
# ou une clé ``/JSON`` ne sont pas touchées).
_FIN_NOM = r'(?![^\s/<>\[\](){}%])'  # le nom se termine ici : on compare le nom ENTIER, pas un préfixe
_INTERDIT_EXACT = re.compile(rb'/(?:JavaScript|JS|Launch|OpenAction|EmbeddedFile|AA)' + _FIN_NOM.encode())
_NOM_AVEC_CODE = re.compile(rb'/[^\s/<>\[\](){}%]*#[^\s/<>\[\](){}%]*')
_CODE_HEXA = re.compile(rb'#([0-9A-Fa-f]{2})')
PDF_INTERDITS = frozenset({b'/JavaScript', b'/JS', b'/Launch', b'/OpenAction', b'/EmbeddedFile', b'/AA'})
PDF_CODES_PAR_NOM_MAX = 64      # un vrai nom contient quelques codes #xx : au-delà, fichier hostile
PDF_CODES_TOTAL_MAX = 50_000    # nombre de « # » toléré dans tout le fichier (les flux compressés en contiennent un peu)
PDF_FIN_MAX = 2048              # %%EOF doit apparaître dans les derniers octets


def controler_pdf(fichier):
    """Refuse un PDF qui contient du script, un lancement, une action à l'ouverture ou un fichier embarqué, ou qui est
    tronqué (pas de ``%%EOF`` dans les 2048 derniers octets, espaces et retours tolérés).

    Seuls les NOMS PDF sont comparés, en entier (``/AA`` et ``/JS`` exacts : ``/AAAAAA+Arial`` ou ``/JSON`` passent).
    Les noms écrits avec des codes ``#xx`` (``/Java#53cript``) sont décodés, avec un plafond par nom et sur le nombre
    total de ``#`` (au-delà : refus, contre les fichiers piégés). Le travail est linéaire (expressions régulières, pas de
    boucle sur chaque nom). Le résultat est mémorisé sur l'objet fichier : UN seul contrôle par envoi.

    LIMITES : recherche sur les noms en clair ; les objets compressés (flux ``/ObjStm``) ne sont pas ouverts. La vraie
    protection est de servir les pièces par une vue contrôlée (droits, ``Content-Type`` fixe,
    ``X-Content-Type-Options: nosniff``, ``Content-Disposition``) : sous-lot 2c.
    """
    cible = getattr(fichier, 'file', fichier)
    if getattr(cible, '_pdf_controle', False):
        return
    fichier.seek(0)
    contenu = fichier.read(max(taille_max_piece_octets(), taille_max_piece_octets(CHAMPS_PIECES_ASSOCIATION[0])) + 1)
    fichier.seek(0)
    if b'%%EOF' not in contenu[-PDF_FIN_MAX:]:
        raise ValidationError(_("PDF incomplet ou endommagé."), code='pdf_tronque')
    if contenu.count(b'#') > PDF_CODES_TOTAL_MAX:
        raise ValidationError(_("PDF refusé : structure suspecte."), code='pdf_suspect')
    actif = _INTERDIT_EXACT.search(contenu) is not None
    if not actif:
        for trouve in _NOM_AVEC_CODE.finditer(contenu):
            nom = trouve.group()
            if nom.count(b'#') > PDF_CODES_PAR_NOM_MAX:
                raise ValidationError(_("PDF refusé : structure suspecte."), code='pdf_suspect')
            if _CODE_HEXA.sub(lambda m: bytes([int(m.group(1), 16)]), nom) in PDF_INTERDITS:
                actif = True
                break
    if actif:
        raise ValidationError(_("PDF refusé : il contient des éléments actifs (script, lancement, fichier joint)."),
                              code='pdf_actif')
    try:
        cible._pdf_controle = True
    except AttributeError:
        pass  # objet sans __dict__ : le contrôle sera simplement refait


def type_reel_piece(fichier):
    """Extension imposée ('pdf', 'jpg' ou 'png') d'après le CONTENU du fichier ; ValidationError sinon."""
    fichier.seek(0)
    debut = fichier.read(1024)
    fichier.seek(0)
    if debut.lstrip(b'\x00\t\r\n ').startswith(b'%PDF-'):
        controler_pdf(fichier)
        return 'pdf'
    format_reel = _ouvrir(fichier)[1]
    if format_reel in ('JPEG', 'PNG'):
        return EXTENSIONS_PIECES[format_reel]
    raise ValidationError(_("Format refusé : utilisez un PDF, une image JPEG ou PNG."), code='piece_format')


def valider_piece(fichier, nom_champ=None):
    """Validateur d'une pièce jointe (fiche d'identité…) : taille <= plafond du champ (``UPLOAD_PIECE_MAX_MO``, 3 Mo ; pièces
    d'association : 5 Mo), type réel PDF / JPEG / PNG."""
    if not fichier or getattr(fichier, '_committed', False):
        return
    if fichier.size > taille_max_piece_octets(nom_champ):
        raise ValidationError(
            _("Fichier trop lourd : %(max)s Mo au maximum."), code='piece_trop_lourde',
            params={'max': ('%g' % plafond_mo_champ(nom_champ)).replace('.', ',')},
        )
    type_reel_piece(fichier)


def valider_piece_association(fichier):
    """Validateur des pièces de l'art. 9 d'une association membre (5 Mo, PDF / JPEG / PNG)."""
    valider_piece(fichier, CHAMPS_PIECES_ASSOCIATION[0])


def erreur_piece(fichier):
    """Comme `erreur_image`, pour une pièce jointe."""
    try:
        valider_piece(fichier)
    except ValidationError as erreur:
        return ' '.join(erreur.messages)
    return None


def traiter_pieces_avant_enregistrement(sender, instance, **kwargs):
    """Récepteur pre_save des FileField qui ne sont pas des images : valide, impose l'extension, nom aléatoire,
    et supprime après validation de la transaction l'ancien fichier remplacé ou retiré."""
    _traiter_fichiers(sender, instance, images=False)


def mime_reel(chemin):
    """Type MIME réel (d'après les premiers octets) d'un fichier stocké : PDF, JPEG, PNG ou WebP ; None sinon."""
    with open(chemin, 'rb') as f:
        debut = f.read(16)
    if debut.lstrip(b'\x00\t\r\n ').startswith(b'%PDF-'):
        return 'application/pdf'
    if debut.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if debut.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if debut[:4] == b'RIFF' and debut[8:12] == b'WEBP':
        return 'image/webp'
    return None
