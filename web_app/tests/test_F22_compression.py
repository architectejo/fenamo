"""F-22 : compression sans perte visible des fichiers téléversés (coptapp.services.compression) et suppression des métadonnées.

Qualité mesurée (PSNR >= 38 dB contre l'original redimensionné à l'identique, PNG identique au pixel près), jamais plus gros, JPEG
léger non réencodé, pas d'agrandissement, EXIF/GPS retirés (y compris sur une pièce JPEG), orientation appliquée, bombe de
décompression refusée, PDF valide (mêmes pages, même texte), PDF signé ou chiffré intact, PDF corrompu -> original. Données fictives.
"""
import io
import logging
import struct

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageChops, ImageDraw
from PIL.PngImagePlugin import PngInfo

from coptapp import validators
from coptapp.services import compression
from tests.test_plan_url import hachage_rapide, jeu  # noqa: F401
from tests.utiles_compression import jpeg, octets, ouvrir, pdf, pdf_signe, photo, psnr, sans_metadonnees, texte_pdf


@pytest.fixture(autouse=True)
def stockage_temporaire(settings, tmp_path):
    settings.PRIVATE_MEDIA_ROOT = tmp_path / 'prive'
    settings.MEDIA_ROOT = tmp_path / 'media'


# ---------------------------------------------------------------- JPEG

def test_F22_jpeg_qualite_mesuree_plus_leger_et_sans_metadonnees():
    source = jpeg(3000, 2000, qualite=97)
    sortie, rapport = compression.compresser(source, 'JPEG', 'defaut')
    image = ouvrir(sortie)
    assert max(image.size) == 1200 and rapport['decision'] == 'reencode'
    assert len(sortie) < len(source) and sans_metadonnees(sortie)
    reference = ouvrir(source).resize(image.size, Image.Resampling.LANCZOS)
    assert psnr(image, reference) >= 38


def test_F22_jpeg_haute_qualite_sous_le_plafond_reencode_a_85_sans_perte_visible():
    source = jpeg(1100, 800, qualite=99)
    sortie, rapport = compression.compresser(source, 'JPEG', 'defaut')
    assert rapport['reencode'] and len(sortie) < len(source) * 0.95
    assert ouvrir(sortie).size == (1100, 800) and psnr(ouvrir(sortie), ouvrir(source)) >= 38 and sans_metadonnees(sortie)


def test_F22_jpeg_leger_n_est_pas_reencode_metadonnees_seules_retirees():
    source = jpeg(1000, 800, qualite=80)
    sortie, rapport = compression.compresser(source, 'JPEG', 'defaut')
    assert rapport['decision'] == 'metadonnees' and not rapport['reencode']
    assert sans_metadonnees(source) is False and sans_metadonnees(sortie)
    assert ImageChops.difference(ouvrir(sortie), ouvrir(source)).getbbox() is None  # pixels strictement identiques
    assert len(sortie) <= len(source)


def test_F22_jpeg_leger_sans_metadonnees_rendu_a_l_identique():
    source = jpeg(1000, 800, qualite=80, avec_exif=False)
    sortie, rapport = compression.compresser(source, 'JPEG', 'defaut')
    assert sortie == source and rapport['decision'] == 'original'


def test_F22_seconde_passe_ne_change_plus_rien():
    premiere, _ = compression.compresser(jpeg(2400, 1800, qualite=97), 'JPEG', 'defaut')
    seconde, rapport = compression.compresser(premiere, 'JPEG', 'defaut')
    assert seconde == premiere and rapport['decision'] == 'original'


def test_F22_qualite_estimee_par_les_tables_de_quantification():
    for q in (60, 85, 95):
        assert compression._qualite_estimee(Image.open(io.BytesIO(octets(photo(200, 200), 'JPEG', quality=q)))) == q


def test_F22_jamais_d_agrandissement():
    source = jpeg(300, 200, qualite=99)
    sortie, _ = compression.compresser(source, 'JPEG', 'scan')
    assert ouvrir(sortie).size == (300, 200)
    sortie, _ = compression.compresser(octets(Image.new('RGB', (120, 90), (10, 20, 30)), 'PNG'), 'PNG', 'scan')
    assert ouvrir(sortie).size == (120, 90)


@pytest.mark.parametrize('usage,cote', [('defaut', 1200), ('scan', 2000), ('fond', 1920), ('comite', 800), ('site', 1600), ('piece', 2000)])
def test_F22_plafonds_par_usage_conserves(usage, cote):
    sortie, _ = compression.compresser(jpeg(2600, 1300, qualite=90, avec_exif=False), 'JPEG', usage)
    assert max(ouvrir(sortie).size) == min(cote, 2600)


@pytest.mark.parametrize('qualite', [30, 60, 80, 85, 90])
def test_F22_jamais_plus_gros(qualite):
    source = jpeg(900, 700, qualite=qualite, avec_exif=False)
    sortie, _ = compression.compresser(source, 'JPEG', 'defaut')
    assert len(sortie) <= len(source)


def test_F22_orientation_exif_appliquee_aux_pixels_puis_retiree():
    source = jpeg(400, 200, qualite=90, orientation=6)  # 6 : rotation de 90 degrés
    sortie, rapport = compression.compresser(source, 'JPEG', 'defaut')
    image = ouvrir(sortie)
    assert image.size == (200, 400) and rapport['reencode'] and sans_metadonnees(sortie)
    assert 0x0112 not in image.getexif()


def test_F22_commentaire_et_segments_retires_sans_reencodage():
    source = jpeg(800, 600, qualite=75, avec_exif=False)
    commentaire = b'\xff\xfe' + struct.pack('>H', 2 + 14) + b'Secret fictif!!'[:14]
    avec = source[:2] + commentaire + source[2:] + b'DONNEES-AJOUTEES'
    sortie, rapport = compression.compresser(avec, 'JPEG', 'defaut')
    assert b'Secret' not in sortie and b'DONNEES-AJOUTEES' not in sortie and rapport['decision'] == 'metadonnees'
    assert ImageChops.difference(ouvrir(sortie), ouvrir(source)).getbbox() is None


def test_F22_mpo_ramene_a_la_premiere_image():
    premiere = jpeg(600, 400, qualite=75, avec_exif=False)
    seconde = jpeg(100, 80, qualite=75, avec_exif=True)
    sortie, _ = compression.compresser(premiere + seconde, 'JPEG', 'defaut')
    assert sortie == premiere and b'MarqueFictive' not in sortie


# ---------------------------------------------------------------- PNG

def test_F22_png_identique_au_pixel_pres_et_sans_texte():
    dessin = Image.new('RGB', (900, 600), (255, 255, 255))
    ImageDraw.Draw(dessin).rectangle((40, 40, 500, 300), fill=(10, 80, 200))
    ImageDraw.Draw(dessin).text((60, 60), 'FENAMO-RDC', fill=(0, 0, 0))
    infos = PngInfo()
    infos.add_text('Author', 'AuteurFictif')
    source = octets(dessin, 'PNG', compress_level=1, pnginfo=infos, exif=dessin.getexif())
    sortie, rapport = compression.compresser(source, 'PNG', 'defaut')
    assert len(sortie) < len(source) and sans_metadonnees(sortie) and b'AuteurFictif' not in sortie
    assert ImageChops.difference(ouvrir(sortie).convert('RGB'), dessin).getbbox() is None
    assert ouvrir(sortie).format == 'PNG' and rapport['type_sortie'] == 'PNG'


def test_F22_png_photo_jamais_converti_en_jpeg_ni_degrade():
    source = octets(photo(700, 500), 'PNG')
    sortie, rapport = compression.compresser(source, 'PNG', 'defaut')
    assert compression.detecter_type(sortie) == 'PNG' and rapport['type_sortie'] == 'PNG' and len(sortie) <= len(source)
    assert ImageChops.difference(ouvrir(sortie).convert('RGB'), ouvrir(source).convert('RGB')).getbbox() is None


def test_F22_png_plus_de_256_couleurs_garde_ses_couleurs():
    degrade = photo(256, 256)
    sortie, _ = compression.compresser(octets(degrade, 'PNG'), 'PNG', 'defaut')
    assert ouvrir(sortie).mode in ('RGB', 'RGBA') and ImageChops.difference(ouvrir(sortie).convert('RGB'), degrade).getbbox() is None


def test_F22_png_transparent_conserve_sa_transparence():
    image = Image.new('RGBA', (300, 200), (0, 0, 0, 0))
    ImageDraw.Draw(image).ellipse((20, 20, 200, 150), fill=(200, 30, 30, 255))
    sortie, _ = compression.compresser(octets(image, 'PNG', compress_level=0), 'PNG', 'defaut')
    assert ImageChops.difference(ouvrir(sortie).convert('RGBA'), image).getbbox() is None


def test_F22_png_a_palette_ne_gonfle_pas():
    palette = Image.new('RGB', (400, 300), (255, 255, 255)).convert('P')
    ImageDraw.Draw(palette).rectangle((10, 10, 100, 100), fill=0)
    source = octets(palette, 'PNG', optimize=True)
    sortie, _ = compression.compresser(source, 'PNG', 'defaut')
    assert len(sortie) <= len(source)


# ---------------------------------------------------------------- WebP

def test_F22_webp_metadonnees_retirees_sans_reencodage():
    exif = octets(photo(500, 400), 'WEBP', quality=80, exif=jpeg_exif())
    assert b'MarqueFictive' in exif
    sortie, rapport = compression.compresser(exif, 'WEBP', 'defaut')
    assert b'MarqueFictive' not in sortie and sans_metadonnees(sortie) and rapport['decision'] == 'metadonnees'
    assert ImageChops.difference(ouvrir(sortie).convert('RGB'), ouvrir(exif).convert('RGB')).getbbox() is None


def jpeg_exif():
    from tests.utiles_compression import exif_gps
    return exif_gps()


def test_F22_conversion_webp_demandee_seulement_si_plus_leger():
    source = jpeg(1000, 700, qualite=92)
    sortie, rapport = compression.compresser(source, 'JPEG', 'site', sortie='WEBP')
    assert rapport['type_sortie'] == 'WEBP' and compression.detecter_type(sortie) == 'WEBP' and len(sortie) < len(source)
    sans_gain = octets(Image.new('RGB', (4, 4), (1, 2, 3)), 'PNG')
    sortie, rapport = compression.compresser(sans_gain, 'PNG', 'site', sortie='WEBP')
    assert len(sortie) <= len(sans_gain)
    assert rapport['type_sortie'] == compression.detecter_type(sortie)


# ---------------------------------------------------------------- refus et réglages

def test_F22_bombe_de_decompression_refusee():
    enorme = octets(Image.new('L', (6000, 6000), 0), 'PNG')  # 36 Mpx, quelques Ko
    assert len(enorme) < 100_000
    with pytest.raises(ValidationError):
        compression.compresser(enorme, 'PNG', 'defaut')
    with pytest.raises(ValidationError):
        validators.traiter_image(SimpleUploadedFile('b.png', enorme, 'image/png'))


def test_F22_pixels_max_aligne_sur_pillow():
    assert Image.MAX_IMAGE_PIXELS == compression.PIXELS_MAX == validators.PIXELS_MAX


def test_F22_fichier_hostile_ou_tronque_refuse_pour_une_image():
    for contenu, type_ in ((b'<svg><script>1</script></svg>', 'PNG'), (jpeg(800, 600)[:3000], 'JPEG'), (b'\x89PNG\r\n\x1a\nxxxx', 'PNG')):
        with pytest.raises(ValidationError):
            compression.compresser(contenu, type_, 'defaut')


def test_F22_validation_avant_compression(monkeypatch, settings):
    appels = []
    monkeypatch.setattr(compression, 'compresser', lambda *a, **k: appels.append(1) or (b'', {}))
    settings.UPLOAD_IMAGE_MAX_MO = 0.001
    with pytest.raises(ValidationError):  # trop lourde
        validators.traiter_image(SimpleUploadedFile('g.jpg', jpeg(1600, 1200), 'image/jpeg'))
    settings.UPLOAD_IMAGE_MAX_MO = 3
    with pytest.raises(ValidationError):  # type réel faux
        validators.traiter_image(SimpleUploadedFile('g.jpg', b'MZ pas une image', 'image/jpeg'))
    settings.UPLOAD_PIECE_MAX_MO = 0.001
    with pytest.raises(ValidationError):
        validators.valider_piece(SimpleUploadedFile('p.pdf', pdf(), 'application/pdf'))
    assert appels == []


def test_F22_compression_desactivee_retire_quand_meme_les_metadonnees(settings):
    settings.COMPRESSION_ACTIVE = False
    source = jpeg(1000, 800, qualite=99)
    sortie, rapport = compression.compresser(source, 'JPEG', 'defaut')
    assert sans_metadonnees(sortie) and not rapport['reencode']
    assert ImageChops.difference(ouvrir(sortie), ouvrir(source)).getbbox() is None
    sortie_pdf, rapport_pdf = compression.compresser(pdf(), 'PDF', 'piece')  # métadonnées retirées même sans compression
    assert rapport_pdf['raison'] == 'desactive' and rapport_pdf['metadonnees_retirees'] and b'Titre confidentiel' not in sortie_pdf


def test_F22_types_deja_compresses_stockes_tels_quels():
    apk = b'PK\x03\x04' + bytes(range(256)) * 4
    sortie, rapport = compression.compresser(apk, 'APK', 'defaut')
    assert sortie == apk and rapport['decision'] == 'original' and compression.detecter_type(apk) is None


def test_F22_journal_sans_nom_ni_identifiant(caplog):
    caplog.set_level(logging.INFO, logger='coptapp.compression')
    compression.compresser(jpeg(1600, 1200), 'JPEG', 'scan')
    ligne = ' '.join(r.getMessage() for r in caplog.records if r.name == 'coptapp.compression')
    assert 'type=JPEG' in ligne and 'usage=scan' in ligne and 'avant=' in ligne and 'apres=' in ligne and 'duree_ms=' in ligne
    assert 'MarqueFictive' not in ligne and '.jpg' not in ligne


# ---------------------------------------------------------------- PDF

def test_F22_pdf_valide_meme_nombre_de_pages_meme_texte_et_plus_leger():
    from pypdf import PdfReader
    source = pdf(pages=3)
    sortie, rapport = compression.compresser(source, 'PDF', 'piece')
    assert rapport['decision'] == 'reencode' and len(sortie) < len(source) * 0.95
    assert len(PdfReader(io.BytesIO(sortie)).pages) == 3 and texte_pdf(sortie) == texte_pdf(source)
    validators.controler_pdf(io.BytesIO(sortie))
    assert sortie.lstrip().startswith(b'%PDF-') and b'%%EOF' in sortie[-2048:]


def test_F22_pdf_info_et_xmp_retires():
    from pypdf import PdfReader
    source = pdf()
    assert PdfReader(io.BytesIO(source)).metadata.get('/Author') == 'Auteur Fictif' and b'AuteurXmp' in source
    sortie, _ = compression.compresser(source, 'PDF', 'piece')
    lecteur = PdfReader(io.BytesIO(sortie))
    assert not lecteur.metadata and b'/Author' not in sortie and b'AuteurXmp' not in sortie and b'LogicielFictif' not in sortie
    assert '/Metadata' not in lecteur.trailer['/Root']


def test_F22_pdf_images_internes_non_recompressees():
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, NameObject, NumberObject
    ecrivain = PdfWriter()
    page = ecrivain.add_blank_page(300, 300)
    flux = DecodedStreamObject()
    flux.set_data(bytes(range(256)) * 40)
    flux.update({NameObject('/Type'): NameObject('/XObject'), NameObject('/Subtype'): NameObject('/Image'), NameObject('/Width'): NumberObject(32),
                 NameObject('/Height'): NumberObject(320), NameObject('/ColorSpace'): NameObject('/DeviceGray'), NameObject('/BitsPerComponent'): NumberObject(8)})
    from pypdf.generic import DictionaryObject
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/XObject'): DictionaryObject({NameObject('/Im0'): ecrivain._add_object(flux)})})
    ecrivain.add_metadata({'/Title': 'x' * 3000})
    tampon = io.BytesIO()
    ecrivain.write(tampon)
    source = tampon.getvalue()
    sortie, _ = compression.compresser(source, 'PDF', 'piece')
    from pypdf import PdfReader
    image_sortie = PdfReader(io.BytesIO(sortie)).pages[0]['/Resources']['/XObject']['/Im0'].get_object()
    assert image_sortie.get_data() == bytes(range(256)) * 40  # mêmes octets d'image : aucune perte


def test_F22_pdf_signe_stocke_tel_quel():
    source = pdf_signe()
    assert b'/ByteRange' in source
    sortie, rapport = compression.compresser(source, 'PDF', 'piece')
    assert sortie == source and rapport['raison'] == 'signe'


def test_F22_pdf_chiffre_stocke_tel_quel():
    from pypdf import PdfReader, PdfWriter
    ecrivain = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf())))
    ecrivain.encrypt('mot-de-passe-fictif')
    tampon = io.BytesIO()
    ecrivain.write(tampon)
    sortie, rapport = compression.compresser(tampon.getvalue(), 'PDF', 'piece')
    assert sortie == tampon.getvalue() and rapport['raison'] == 'chiffre'


def test_F22_pdf_corrompu_garde_l_original_sans_erreur():
    source = pdf(pages=2)
    for abime in (source[:len(source) // 2] + b'%%EOF\n', b'%PDF-1.4\n' + b'\x00\xff' * 400 + b'\n%%EOF\n', b'%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF\n'):
        sortie, rapport = compression.compresser(abime, 'PDF', 'piece')
        assert sortie == abime and rapport['decision'] == 'original'


def test_F22_pdf_corrompu_tronque_refuse_a_l_envoi():
    with pytest.raises(ValidationError):
        validators.valider_piece(SimpleUploadedFile('p.pdf', pdf()[:-200], 'application/pdf'))


def test_F22_pdf_pypdf_absent_garde_l_original(monkeypatch):
    source = pdf()
    monkeypatch.setitem(__import__('sys').modules, 'pypdf', None)
    sortie, rapport = compression.compresser(source, 'PDF', 'piece')
    assert sortie == source and rapport['raison'] == 'pypdf_absent'


def test_F22_pdf_au_dela_du_nombre_de_pages_nettoye_sans_compression(settings):
    settings.COMPRESSION_PDF_PAGES_MAX = 2
    source = pdf(pages=3)
    sortie, rapport = compression.compresser(source, 'PDF', 'piece')
    assert rapport['raison'] == 'trop_de_pages' and rapport['differe'] and b'Titre confidentiel' not in sortie
    assert texte_pdf(sortie) == texte_pdf(source)


def test_F22_pdf_trop_lent_nettoye_sans_compression(settings):
    settings.COMPRESSION_PDF_DUREE_MAX_S = -1
    source = pdf()
    sortie, rapport = compression.compresser(source, 'PDF', 'piece')
    assert rapport['raison'] == 'delai' and b'Titre confidentiel' not in sortie and texte_pdf(sortie) == texte_pdf(source)


def test_F22_pdf_deja_compact_gain_insuffisant_garde_l_original():
    premiere, _ = compression.compresser(pdf(), 'PDF', 'piece')
    seconde, rapport = compression.compresser(premiere, 'PDF', 'piece')
    assert rapport['raison'] == 'gain_insuffisant' and rapport['decision'] == 'metadonnees' and texte_pdf(seconde) == texte_pdf(premiere)


# ---------------------------------------------------------------- enregistrement des modèles

def test_F22_piece_jpeg_du_membre_sans_exif_ni_gps(jeu):
    membre = jeu['membre']
    source = jpeg(1500, 1100, qualite=90)
    assert b'MarqueFictive' in source
    membre.fiche_id = SimpleUploadedFile('fiche.jpg', source, 'image/jpeg')
    membre.save()
    with membre.fiche_id.open('rb') as f:
        enregistre = f.read()
    assert enregistre and sans_metadonnees(enregistre) and membre.fiche_id.name.endswith('.jpg')
    assert max(ouvrir(enregistre).size) <= 2000 and len(enregistre) <= len(source)


def test_F22_piece_png_du_membre_sans_texte(jeu):
    membre = jeu['membre']
    infos = PngInfo()
    infos.add_text('Comment', 'GPS fictif')
    membre.fiche_id = SimpleUploadedFile('fiche.png', octets(photo(300, 200), 'PNG', pnginfo=infos), 'image/png')
    membre.save()
    with membre.fiche_id.open('rb') as f:
        assert sans_metadonnees(f.read())


def test_F22_piece_pdf_du_membre_compressee(jeu):
    membre = jeu['membre']
    source = pdf(pages=2)
    membre.fiche_id = SimpleUploadedFile('fiche.pdf', source, 'application/pdf')
    membre.save()
    with membre.fiche_id.open('rb') as f:
        enregistre = f.read()
    assert membre.fiche_id.name.endswith('.pdf') and len(enregistre) < len(source) and texte_pdf(enregistre) == texte_pdf(source)


def test_F22_image_du_modele_orientee_reduite_sans_exif_avec_vignette(jeu):
    from coptapp.models import Moto
    moto = jeu['moto']
    moto.photo = SimpleUploadedFile('m.jpg', jpeg(2400, 1200, qualite=95, orientation=6), 'image/jpeg')
    moto.save()
    with moto.photo.open('rb') as f:
        principale = f.read()
    image = ouvrir(principale)
    assert image.size == (600, 1200) and sans_metadonnees(principale)
    with moto.photo.storage.open(validators.nom_vignette(moto.photo.name), 'rb') as f:
        vignette = f.read()
    assert max(ouvrir(vignette).size) <= 160 and sans_metadonnees(vignette)
    assert Moto.objects.get(pk=moto.pk).photo.name == moto.photo.name


def test_F22_capture_de_justice_plafond_2000(jeu):
    association = jeu['association']
    association.capture_justice = SimpleUploadedFile('c.jpg', jpeg(2600, 1800, qualite=90), 'image/jpeg')
    association.save()
    with association.capture_justice.open('rb') as f:
        enregistre = f.read()
    assert max(ouvrir(enregistre).size) == 2000 and sans_metadonnees(enregistre)
