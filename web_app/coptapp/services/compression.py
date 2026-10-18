"""Compression sans perte visible des fichiers téléversés (instructions.md : « tout fichier uploadé doit être compressé sans
perdre la qualité »), service UNIQUE appelé par ``coptapp.validators`` (images et pièces) et ``virtrine.services.medias``
(WebP et PDF publics) ainsi que par la commande ``compresser_fichiers_existants``.

``compresser(octets, type_reel, usage) -> (octets, rapport)``. La validation (type réel, taille) est faite AVANT par l'appelant.

Images
- Les métadonnées (EXIF dont GPS, XMP, commentaires, profils, textes PNG, vignette EXIF) sont TOUJOURS retirées, même sans
  gain de poids ; l'orientation EXIF est appliquée aux pixels avant. Quand les pixels n'ont pas à changer, le retrait se fait
  sans réencodage (segments JPEG, blocs PNG, blocs RIFF WebP supprimés tels quels : aucune perte).
- JPEG : qualité 85, tables optimisées, progressif, sous-échantillonnage d'origine conservé. Un JPEG dont la qualité estimée
  (tables de quantification) est déjà <= 85 et qui tient dans le plafond n'est PAS réencodé.
- PNG : optimisation sans perte ; palette seulement si l'image compte <= 256 couleurs et que le résultat est identique pixel
  pour pixel ; jamais converti en JPEG.
- WebP : seulement en sortie des médias publics (``sortie='WEBP'``) ; une source WebP n'est réencodée que si elle dépasse le plafond.
- Jamais d'agrandissement ; plafond de côté selon l'usage (``COTES_PAR_USAGE``).

PDF (pypdf, bibliothèque facultative : absente, l'original est conservé)
- flux de contenu recompressés, objets identiques fusionnés et orphelins retirés, /Info et XMP retirés ; AUCUNE recompression des
  images internes ; PDF signé ou chiffré, plus de ``COMPRESSION_PDF_PAGES_MAX`` pages ou plus de ``COMPRESSION_PDF_DUREE_MAX_S``
  secondes : original conservé.

Autres types (APK…) : renvoyés tels quels.

Garde-fous : on garde l'original si le résultat est plus gros, si le gain est inférieur à ``COMPRESSION_GAIN_MIN_POURCENT`` %,
ou si le résultat est invalide (image relue avec les mêmes dimensions ; PDF avec le même nombre de pages et ``controler_pdf`` OK).
Exception : les métadonnées d'une image sont retirées dans tous les cas.

Journal : type, usage, tailles, durée, décision. Jamais le nom d'origine ni un identifiant.
"""
import io
import logging
import re
import struct
import time

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _
from PIL import Image, ImageChops, ImageOps, JpegImagePlugin

logger = logging.getLogger('coptapp.compression')

PIXELS_MAX = 25_000_000  # au-delà : bombe de décompression probable (un appareil de 24 Mpx passe)
Image.MAX_IMAGE_PIXELS = PIXELS_MAX  # aligné : Pillow avertit au-delà et refuse au-delà du double

# Plafond du plus grand côté, en pixels, selon l'usage (plafonds d'origine conservés).
COTES_PAR_USAGE = {
    'defaut': 1200,
    'scan': 2000,      # captures de justice, preuves de paiement
    'piece': 2000,     # fiche d'identité, pièces d'association (images)
    'fond': 1920,      # image de fond du site
    'comite': 800,     # photos du comité
    'site': 1600,      # images publiques du site
}
COTE_VIGNETTE = 160
EXTENSIONS = {'JPEG': 'jpg', 'PNG': 'png', 'WEBP': 'webp', 'PDF': 'pdf'}

_JPEG_STANDARD = [  # table de luminance de l'annexe K de la norme JPEG (ordre naturel)
    16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56, 14, 17, 22, 29, 51, 87, 80, 62,
    18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92, 49, 64, 78, 87, 103, 121, 120, 101,
    72, 92, 95, 98, 112, 100, 103, 99,
]
_PNG_BLOCS_RETIRES = {b'tEXt', b'zTXt', b'iTXt', b'eXIf', b'iCCP', b'tIME'}


# ---------------------------------------------------------------- réglages

def _reglage(nom, defaut):
    return getattr(settings, nom, defaut)


def active():
    return bool(_reglage('COMPRESSION_ACTIVE', True))


def qualite_jpeg():
    return int(_reglage('COMPRESSION_JPEG_QUALITE', 85))


def gain_min():
    return float(_reglage('COMPRESSION_GAIN_MIN_POURCENT', 5)) / 100.0


def cote_pour(usage):
    return COTES_PAR_USAGE.get(usage, COTES_PAR_USAGE['defaut'])


# ---------------------------------------------------------------- détection

def detecter_type(octets):
    """'JPEG', 'PNG', 'WEBP', 'PDF' d'après les premiers octets ; None sinon (APK, inconnu)."""
    debut = octets[:16]
    if debut.lstrip(b'\x00\t\r\n ').startswith(b'%PDF-'):
        return 'PDF'
    if debut.startswith(b'\xff\xd8\xff'):
        return 'JPEG'
    if debut.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'PNG'
    if debut[:4] == b'RIFF' and debut[8:12] == b'WEBP':
        return 'WEBP'
    return None


def extension_de(type_reel):
    return EXTENSIONS.get(type_reel)


def _normaliser_type(type_reel):
    t = (type_reel or '').upper().lstrip('.')
    return {'JPG': 'JPEG', 'MPO': 'JPEG'}.get(t, t)


# ---------------------------------------------------------------- retrait des métadonnées sans réencodage

def _retirer_jpeg(octets):
    """(octets sans métadonnées, modifié ?) ou None si le fichier n'est pas analysable. Supprime APP1 à APP13, APP15, les
    commentaires, les profils et les JFIF/JFXX avec vignette ; tout ce qui suit le premier EOI (images MPO, données ajoutées)."""
    n = len(octets)
    if octets[:2] != b'\xff\xd8':
        return None
    sortie = bytearray(b'\xff\xd8')
    modifie = False
    i = 2
    while i + 4 <= n:
        if octets[i] != 0xFF:
            return None
        m = octets[i + 1]
        if m == 0xFF:  # octet de remplissage
            i += 1
            modifie = True
            continue
        if m == 0xD9:
            return bytes(sortie) + b'\xff\xd9', modifie or n > i + 2
        if m == 0x01 or 0xD0 <= m <= 0xD8:
            sortie += octets[i:i + 2]
            i += 2
            continue
        longueur = struct.unpack('>H', octets[i + 2:i + 4])[0]
        fin = i + 2 + longueur
        if longueur < 2 or fin > n:
            return None
        if m == 0xDA:  # début des données : on copie jusqu'à l'EOI (FF D9 ne peut pas apparaître dans les données)
            eoi = octets.find(b'\xff\xd9', fin)
            if eoi < 0:
                return None
            return bytes(sortie) + octets[i:eoi + 2], modifie or n > eoi + 2
        segment = octets[i:fin]
        garder = m == 0xEE or not (0xE0 <= m <= 0xEF or m == 0xFE)
        if m == 0xE0:  # JFIF sans vignette : on garde ; JFXX ou JFIF avec vignette : on retire
            garder = segment[4:9] == b'JFIF\x00' and len(segment) >= 18 and segment[16] == 0 and segment[17] == 0
        if garder:
            sortie += segment
        else:
            modifie = True
        i = fin
    return None


def _retirer_png(octets):
    if octets[:8] != b'\x89PNG\r\n\x1a\n':
        return None
    sortie = bytearray(octets[:8])
    modifie = False
    i = 8
    n = len(octets)
    while i + 12 <= n:
        longueur = struct.unpack('>I', octets[i:i + 4])[0]
        genre = octets[i + 4:i + 8]
        fin = i + 12 + longueur
        if fin > n:
            return None
        if genre in _PNG_BLOCS_RETIRES:
            modifie = True
        else:
            sortie += octets[i:fin]
        i = fin
        if genre == b'IEND':
            return bytes(sortie), modifie or n > i
    return None


def _retirer_webp(octets):
    if octets[:4] != b'RIFF' or octets[8:12] != b'WEBP':
        return None
    taille = struct.unpack('<I', octets[4:8])[0] + 8
    if taille > len(octets) or taille < 20:
        return None
    corps = bytearray()
    modifie = taille < len(octets)
    i = 12
    while i + 8 <= taille:
        genre = octets[i:i + 4]
        longueur = struct.unpack('<I', octets[i + 4:i + 8])[0]
        fin = i + 8 + longueur + (longueur & 1)
        if fin > taille + 1:
            return None
        bloc = bytearray(octets[i:min(fin, taille)])
        if genre in (b'EXIF', b'XMP ', b'ICCP'):
            modifie = True
        else:
            if genre == b'VP8X' and len(bloc) >= 9:
                bloc[8] &= ~(0x20 | 0x08 | 0x04) & 0xFF  # ICC, EXIF, XMP
            corps += bloc
        i = fin
    return b'RIFF' + struct.pack('<I', len(corps) + 4) + b'WEBP' + bytes(corps), modifie


_RETRAITS = {'JPEG': _retirer_jpeg, 'PNG': _retirer_png, 'WEBP': _retirer_webp}


# ---------------------------------------------------------------- images

def _qualite_estimee(image):
    """Qualité JPEG (1 à 100) estimée d'après la table de quantification de luminance ; None si inconnue."""
    tables = getattr(image, 'quantization', None)
    if not tables or 0 not in tables:
        return None
    mesure = sorted(tables[0])
    if len(mesure) != 64:
        return None
    meilleur, ecart_min = None, None
    for q in range(1, 101):
        echelle = 5000 / q if q < 50 else 200 - 2 * q
        candidate = sorted(min(255, max(1, int((v * echelle + 50) // 100))) for v in _JPEG_STANDARD)
        ecart = sum(abs(a - b) for a, b in zip(mesure, candidate))
        if ecart_min is None or ecart < ecart_min:
            meilleur, ecart_min = q, ecart
    return meilleur


def _refus(message, code):
    raise ValidationError(message, code=code)


def _ouvrir_octets(octets):
    """(image Pillow non décodée, format réel normalisé). ValidationError si ce n'est pas une image JPEG, PNG ou WebP valide."""
    try:
        image = Image.open(io.BytesIO(octets))
        format_reel = 'JPEG' if image.format == 'MPO' else image.format
        if format_reel not in ('JPEG', 'PNG', 'WEBP'):
            _refus(_("Format refusé : utilisez une image JPEG, PNG ou WebP."), 'image_format')
        if image.width * image.height > PIXELS_MAX:
            _refus(_("Image trop grande (nombre de pixels)."), 'image_trop_grande')
    except ValidationError:
        raise
    except (OSError, SyntaxError, ValueError, EOFError, Image.DecompressionBombError):
        _refus(_("Le fichier n'est pas une image valide (JPEG, PNG ou WebP)."), 'image_invalide')
    return image, format_reel


def _pixels_seuls(image):
    """Copie de `image` sans aucune métadonnée. Retourne (image, transparence de palette ou None)."""
    transparence = image.info.get('transparency')
    mode = image.mode
    if mode == 'P':
        copie = image.copy()
        copie.info = {}
        return copie, transparence
    if mode in ('RGB', 'L') and transparence is not None:
        mode = 'RGBA' if mode == 'RGB' else 'LA'
    elif mode not in ('1', 'L', 'LA', 'RGB', 'RGBA'):
        mode = 'RGBA' if ('A' in image.getbands() or transparence is not None) else 'RGB'
    copie = image.convert(mode) if mode != image.mode or transparence is not None else image.copy()
    copie.info = {}
    return copie, None


def _palette_sans_perte(image):
    """Version à palette de `image` (RGB ou RGBA) si elle compte <= 256 couleurs ET se relit à l'identique ; sinon None."""
    if image.mode not in ('RGB', 'RGBA') or image.width * image.height > 8_000_000 or image.getcolors(256) is None:
        return None
    if image.mode == 'RGB':
        palette = image.convert('P', palette=Image.Palette.ADAPTIVE, colors=256)
    else:
        palette = image.quantize(colors=256, method=Image.Quantize.FASTOCTREE)
    if ImageChops.difference(palette.convert(image.mode), image).getbbox() is not None:
        return None
    palette.info = {}
    return palette


def _encoder_webp(image):
    if image.mode not in ('RGB', 'RGBA'):
        image = image.convert('RGBA' if 'A' in image.getbands() else 'RGB')
    tampon = io.BytesIO()
    image.save(tampon, 'WEBP', quality=qualite_jpeg(), method=6 if image.width * image.height <= 2_500_000 else 4)
    return tampon.getvalue()


def _encoder_jpeg(image, sous_echantillonnage, progressif=True):
    if image.mode not in ('RGB', 'L'):
        image = image.convert('RGB')
    options = {'quality': qualite_jpeg(), 'optimize': True, 'progressive': progressif}
    if image.mode == 'RGB' and sous_echantillonnage is not None and sous_echantillonnage >= 0:
        options['subsampling'] = sous_echantillonnage
    tampon = io.BytesIO()
    image.save(tampon, 'JPEG', **options)
    return tampon.getvalue()


def _encoder_png(image, transparence=None):
    candidats = []
    options = {'optimize': True, 'compress_level': 9}
    if transparence is not None and image.mode == 'P':
        options['transparency'] = transparence
    tampon = io.BytesIO()
    image.save(tampon, 'PNG', **options)
    candidats.append((tampon.getvalue(), image))
    palette = _palette_sans_perte(image) if image.mode in ('RGB', 'RGBA') else None
    if palette is not None:
        tampon = io.BytesIO()
        palette.save(tampon, 'PNG', optimize=True, compress_level=9, **({'transparency': palette.info['transparency']} if 'transparency' in palette.info else {}))
        candidats.append((tampon.getvalue(), palette))
    return min(candidats, key=lambda c: len(c[0]))[0]


def _relire_identique(octets, image, sans_perte):
    """Vrai si `octets` se relit avec les dimensions de `image` (et, pour un PNG, pixel pour pixel)."""
    try:
        relue = Image.open(io.BytesIO(octets))
        relue.load()
        if relue.size != image.size:
            return False
        if sans_perte:
            mode = 'RGBA'
            return ImageChops.difference(relue.convert(mode), image.convert(mode)).getbbox() is None
    except (OSError, SyntaxError, ValueError, EOFError, Image.DecompressionBombError):
        return False
    return True


def _compresser_image(octets, format_reel_demande, usage, cote_max, sortie):
    image, format_reel = _ouvrir_octets(octets)
    cible = _normaliser_type(sortie) if sortie else format_reel
    if cible not in ('JPEG', 'PNG', 'WEBP'):
        cible = format_reel
    cote = cote_max or cote_pour(usage)
    taille_source = image.size
    plus_grand = max(taille_source) > cote
    qualite = _qualite_estimee(image) if format_reel == 'JPEG' else None
    sous_echantillonnage = None
    if format_reel == 'JPEG':
        try:
            sous_echantillonnage = JpegImagePlugin.get_sampling(image)
        except (AttributeError, KeyError, TypeError):
            sous_echantillonnage = None
    try:
        orientation = int(image.getexif().get(0x0112, 1) or 1)
    except (OSError, ValueError, SyntaxError, struct.error):
        orientation = 1
    if format_reel == 'JPEG' and plus_grand:
        image.draft(None, (cote, cote))  # décodage réduit : bien plus rapide et sobre en mémoire pour un gros cliché
    try:
        image.load()
    except (OSError, SyntaxError, ValueError, EOFError):
        _refus(_("Le fichier n'est pas une image valide (JPEG, PNG ou WebP)."), 'image_invalide')

    retire = _RETRAITS[format_reel](octets)
    base, modifie = retire if retire else (None, False)
    if base is not None:  # le résultat du retrait doit se rouvrir avec les mêmes dimensions
        try:
            controle = Image.open(io.BytesIO(base))
            if controle.size != taille_source:
                base = None
        except (OSError, SyntaxError, ValueError):
            base = None
    obligatoire = plus_grand or orientation > 1 or base is None
    essayer = obligatoire or (active() and (
        format_reel == 'PNG' or (format_reel == 'JPEG' and (qualite is None or qualite > qualite_jpeg())) or (cible == 'WEBP' and format_reel != 'WEBP')
    ))

    reencode = None
    if essayer:
        prepare = ImageOps.exif_transpose(image) if orientation > 1 else image
        if plus_grand:
            if prepare.mode == 'P':
                prepare = prepare.convert('RGBA' if 'transparency' in prepare.info else 'RGB')
            prepare = prepare.copy() if prepare is image else prepare
            prepare.thumbnail((cote, cote), Image.Resampling.LANCZOS)
        prepare, transparence = _pixels_seuls(prepare)
        if cible == 'WEBP':
            reencode = _encoder_webp(prepare)
        elif cible == 'JPEG':
            reencode = _encoder_jpeg(prepare, sous_echantillonnage)
        else:
            reencode = _encoder_png(prepare, transparence)
        if not _relire_identique(reencode, prepare, sans_perte=(cible == 'PNG' and not plus_grand)):
            reencode = None
            if base is None:
                _refus(_("Le fichier n'est pas une image valide (JPEG, PNG ou WebP)."), 'image_invalide')

    if obligatoire and reencode is not None:
        choisi, genre, type_sortie = reencode, 'reencode', cible
    else:
        reference = base if base is not None else octets
        if reencode is not None and len(reencode) <= len(reference) * (1 - gain_min()):
            choisi, genre, type_sortie = reencode, 'reencode', cible
        else:
            choisi, genre, type_sortie = reference, ('metadonnees' if modifie else 'original'), format_reel
    return choisi, {
        'decision': genre, 'type_sortie': type_sortie, 'reencode': genre == 'reencode',
        'metadonnees_retirees': genre != 'original', 'qualite_estimee': qualite,
    }


def vignette(octets, cote=COTE_VIGNETTE):
    """Vignette (octets, dans le même format que `octets`, sans métadonnées) d'une image déjà validée."""
    image, format_reel = _ouvrir_octets(octets)
    if format_reel == 'JPEG':
        image.draft(None, (cote, cote))
    image.load()
    if image.mode == 'P':
        image = image.convert('RGBA' if 'transparency' in image.info else 'RGB')
    image.thumbnail((cote, cote), Image.Resampling.LANCZOS)
    propre, transparence = _pixels_seuls(image)
    if format_reel == 'JPEG':
        return _encoder_jpeg(propre, None, progressif=False)
    if format_reel == 'WEBP':
        return _encoder_webp(propre)
    tampon = io.BytesIO()
    propre.save(tampon, 'PNG', optimize=True)
    return tampon.getvalue()


# ---------------------------------------------------------------- PDF

def _compresser_pdf(octets):
    """(octets, rapport partiel). Les motifs de conservation de l'original sont donnés par rapport['raison']."""
    try:
        from pypdf import PdfReader, PdfWriter
    except ImportError:
        logger.warning("compression PDF ignorée : pypdf n'est pas installé")
        return octets, {'decision': 'original', 'raison': 'pypdf_absent'}
    from coptapp import validators

    if b'/Encrypt' in octets:
        return octets, {'decision': 'original', 'raison': 'chiffre'}
    if b'/ByteRange' in octets or re.search(rb'/Sig(?![A-Za-z0-9])', octets):
        return octets, {'decision': 'original', 'raison': 'signe'}
    debut = time.monotonic()
    duree_max = float(_reglage('COMPRESSION_PDF_DUREE_MAX_S', 3))
    pages_max = int(_reglage('COMPRESSION_PDF_PAGES_MAX', 100))
    try:
        lecteur = PdfReader(io.BytesIO(octets), strict=False)
        if lecteur.is_encrypted:
            return octets, {'decision': 'original', 'raison': 'chiffre'}
        pages = len(lecteur.pages)
        if pages > pages_max:
            return octets, {'decision': 'original', 'raison': 'trop_de_pages'}
        auteur = PdfWriter(clone_from=lecteur)
        for page in auteur.pages:
            page.compress_content_streams(level=9)
            if time.monotonic() - debut > duree_max:
                return octets, {'decision': 'original', 'raison': 'delai'}
        racine = auteur._root_object
        if '/Metadata' in racine:
            del racine['/Metadata']  # XMP
        auteur._info = None  # dictionnaire /Info (auteur, logiciel, dates)
        # En dernier : retire les objets devenus orphelins (XMP, /Info) et fusionne les objets identiques.
        auteur.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
        if time.monotonic() - debut > duree_max:
            return octets, {'decision': 'original', 'raison': 'delai'}
        tampon = io.BytesIO()
        auteur.write(tampon)
        resultat = tampon.getvalue()
        relu = PdfReader(io.BytesIO(resultat), strict=False)
        if len(relu.pages) != pages:
            return octets, {'decision': 'original', 'raison': 'resultat_invalide'}
        validators.controler_pdf(io.BytesIO(resultat))
    except ValidationError:
        return octets, {'decision': 'original', 'raison': 'resultat_invalide'}
    except Exception as erreur:  # noqa: BLE001 - analyseur tiers face à un fichier hostile : on garde l'original et on journalise
        logger.warning("compression PDF abandonnée (%s)", type(erreur).__name__)
        return octets, {'decision': 'original', 'raison': 'pdf_illisible'}
    if len(resultat) > len(octets) * (1 - gain_min()):
        return octets, {'decision': 'original', 'raison': 'gain_insuffisant'}
    return resultat, {'decision': 'reencode', 'raison': 'ok', 'metadonnees_retirees': True}


# ---------------------------------------------------------------- point d'entrée

def compresser(octets, type_reel, usage='defaut', *, cote_max=None, sortie=None):
    """(octets compressés, rapport). `type_reel` : 'JPEG', 'PNG', 'WEBP' ou 'PDF' (type RÉEL, déjà validé par l'appelant).

    `cote_max` remplace le plafond de l'usage ; `sortie='WEBP'` convertit une image publique en WebP si c'est plus léger.
    Le rapport contient : type, type_sortie, usage, avant, apres, decision ('reencode', 'metadonnees', 'original'),
    metadonnees_retirees, duree_ms. Lève ValidationError si une image est invalide ou dépasse ``PIXELS_MAX``.
    """
    debut = time.monotonic()
    type_ = _normaliser_type(type_reel)
    rapport = {'type': type_, 'type_sortie': type_, 'usage': usage, 'avant': len(octets), 'decision': 'original',
               'metadonnees_retirees': False}
    if type_ in ('JPEG', 'PNG', 'WEBP'):
        resultat, details = _compresser_image(octets, type_, usage, cote_max, sortie)
    elif type_ == 'PDF' and active():
        resultat, details = _compresser_pdf(octets)
    else:
        resultat, details = octets, {'decision': 'original', 'raison': 'type_non_compressible' if type_ != 'PDF' else 'desactive'}
    rapport.update(details)
    rapport['apres'] = len(resultat)
    rapport['duree_ms'] = int((time.monotonic() - debut) * 1000)
    logger.info('compression type=%s usage=%s avant=%d apres=%d decision=%s duree_ms=%d',
                type_, usage, rapport['avant'], rapport['apres'], rapport['decision'], rapport['duree_ms'])
    return resultat, rapport
