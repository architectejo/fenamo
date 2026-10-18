"""Outils communs des tests de compression (F-22, F-60) : images avec texture, EXIF/GPS, PDF de test, PSNR. Données fictives."""
import io
import math

from PIL import Image, ImageChops, ImageStat

GPS = {1: 'S', 2: (4.0, 19.0, 0.0), 3: 'E', 4: (15.0, 18.0, 0.0)}  # Kinshasa, fictif


def photo(largeur=1600, hauteur=1200, graine=1):
    """Image RGB « photographique » : dégradés, relief doux et grain léger (pas du bruit pur : un JPEG réel ne l'est pas)."""
    relief = Image.effect_noise((max(largeur // 8, 1), max(hauteur // 8, 1)), 50 + graine).convert('RGB').resize((largeur, hauteur), Image.Resampling.BICUBIC)
    horizontal = Image.linear_gradient('L').rotate(90).resize((largeur, hauteur))
    vertical = Image.linear_gradient('L').resize((largeur, hauteur))
    base = Image.merge('RGB', (horizontal, vertical, relief.split()[0]))
    grain = Image.effect_noise((largeur, hauteur), 5).convert('RGB')
    return ImageChops.add(base, grain, 1, -128)


def exif_gps(orientation=None):
    exif = Image.Exif()
    exif[0x010F] = 'MarqueFictive'
    exif[0x0110] = 'ModeleFictif'
    exif[0x8825] = GPS
    if orientation:
        exif[0x0112] = orientation
    return exif.tobytes()


def octets(image, format_='JPEG', **options):
    tampon = io.BytesIO()
    image.save(tampon, format_, **options)
    return tampon.getvalue()


def jpeg(largeur=1600, hauteur=1200, qualite=95, avec_exif=True, orientation=None, graine=1):
    options = {'quality': qualite}
    if avec_exif:
        options['exif'] = exif_gps(orientation)
    return octets(photo(largeur, hauteur, graine), 'JPEG', **options)


def psnr(a, b):
    """PSNR en dB entre deux images de même taille (99 si identiques)."""
    ecart = ImageChops.difference(a.convert('RGB'), b.convert('RGB'))
    eqm = sum(ImageStat.Stat(ImageChops.multiply(ecart, ecart)).mean) / 3
    return 99.0 if eqm == 0 else 10 * math.log10(255 * 255 / eqm)


def ouvrir(donnees):
    image = Image.open(io.BytesIO(donnees))
    image.load()
    return image


def sans_metadonnees(donnees):
    """Vrai si ni EXIF, ni GPS, ni marque d'appareil, ni XMP, ni texte ne subsistent dans les octets ni dans l'image relue."""
    image = ouvrir(donnees)
    if dict(image.getexif()) or {'exif', 'icc_profile', 'comment', 'xmp'} & set(image.info) or 'Raw profile' in str(image.info):
        return False
    return not any(marque in donnees for marque in (b'Exif', b'MarqueFictive', b'ModeleFictif', b'GPS', b'<x:xmpmeta', b'tEXt', b'iTXt', b'eXIf'))


# ---------------------------------------------------------------- PDF

def pdf(pages=2, titre='Titre confidentiel', auteur='Auteur Fictif', lignes=80):
    """PDF valide avec flux de contenu NON compressés, /Info et XMP, deux objets identiques (pypdf du test)."""
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, TextStringObject

    ecrivain = PdfWriter()
    police = ecrivain._add_object(DictionaryObject({
        NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')}))
    for numero in range(pages):
        page = ecrivain.add_blank_page(595, 842)
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): police})})
        texte = '\n'.join(f'BT /F1 11 Tf 40 {800 - i * 9} Td (Page {numero} ligne {i} : attestation fictive de la FENAMO-RDC) Tj ET' for i in range(lignes))
        flux = DecodedStreamObject()
        flux.set_data(texte.encode('latin-1'))
        page[NameObject('/Contents')] = ecrivain._add_object(flux)
    ecrivain.add_metadata({'/Title': titre, '/Author': auteur, '/Creator': 'LogicielFictif'})
    xmp = DecodedStreamObject()
    xmp.set_data(b'<?xpacket begin="x"?><x:xmpmeta xmlns:x="adobe:ns:meta/"><dc:creator>AuteurXmp</dc:creator></x:xmpmeta><?xpacket end="w"?>')
    xmp.update({NameObject('/Type'): NameObject('/Metadata'), NameObject('/Subtype'): NameObject('/XML')})
    ecrivain._root_object[NameObject('/Metadata')] = ecrivain._add_object(xmp)
    tampon = io.BytesIO()
    ecrivain.write(tampon)
    return tampon.getvalue()


def pdf_signe():
    """PDF qui porte un dictionnaire de signature (/Type /Sig, /ByteRange) : doit être stocké tel quel."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject

    ecrivain = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf())))
    signature = ecrivain._add_object(DictionaryObject({
        NameObject('/Type'): NameObject('/Sig'), NameObject('/Filter'): NameObject('/Adobe.PPKLite'),
        NameObject('/ByteRange'): ArrayObject([NumberObject(0), NumberObject(10), NumberObject(20), NumberObject(30)])}))
    ecrivain._root_object[NameObject('/SignatureFictive')] = signature
    tampon = io.BytesIO()
    ecrivain.write(tampon)
    return tampon.getvalue()


def texte_pdf(donnees):
    from pypdf import PdfReader
    return [page.extract_text() for page in PdfReader(io.BytesIO(donnees)).pages]
