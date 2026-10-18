"""F-60 : compression des médias publics (images converties en WebP si plus léger, PDF publics allégés, APK intact), sans métadonnées. Données fictives."""
import io
import zipfile

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from tests.utiles_compression import jpeg, octets, ouvrir, pdf, photo, psnr, sans_metadonnees, texte_pdf
from virtrine.models import Config, DocumentPublic, Galery, MembreComite, Partenaire
from virtrine.services import medias


@pytest.fixture(autouse=True)
def media_temporaire(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    return tmp_path


def lire(champ):
    with champ.open('rb') as f:
        return f.read()


def test_F60_image_du_site_webp_plus_legere_sans_exif_et_sans_perte_visible(db):
    source = jpeg(2800, 1800, qualite=95)
    element = Galery.objects.create(image=SimpleUploadedFile('g.jpg', source, 'image/jpeg'), publie=True)
    principale = lire(element.image)
    assert element.image.name.endswith('.webp') and len(principale) < len(source) and sans_metadonnees(principale)
    image = ouvrir(principale)
    assert max(image.size) == 1600 and image.format == 'WEBP'
    assert psnr(image, ouvrir(source).resize(image.size, Image.Resampling.LANCZOS)) >= 38
    vignette = lire(element.vignette)
    assert element.vignette.name.endswith('_vignette.webp') and max(ouvrir(vignette).size) <= 160 and sans_metadonnees(vignette)


def test_F60_image_du_site_jamais_agrandie(db):
    element = Galery.objects.create(image=SimpleUploadedFile('p.jpg', jpeg(500, 300, qualite=95), 'image/jpeg'), publie=True)
    assert ouvrir(lire(element.image)).size == (500, 300)


def test_F60_orientation_exif_appliquee_a_l_image_publique(db):
    element = Galery.objects.create(image=SimpleUploadedFile('p.jpg', jpeg(800, 400, qualite=90, orientation=6), 'image/jpeg'), publie=True)
    principale = lire(element.image)
    assert ouvrir(principale).size == (400, 800) and sans_metadonnees(principale)


def test_F60_photo_du_comite_800_px_webp(db):
    membre = MembreComite.objects.create(nom='Dirigeant Fictif', fonction='Président',
                                         photo=SimpleUploadedFile('c.jpg', jpeg(1600, 1200, qualite=95), 'image/jpeg'))
    principale = lire(membre.photo)
    assert max(ouvrir(principale).size) == 800 and membre.photo.name.endswith('.webp') and sans_metadonnees(principale)


def test_F60_logo_png_du_partenaire_sans_texte_et_sans_agrandissement(db):
    from PIL.PngImagePlugin import PngInfo
    infos = PngInfo()
    infos.add_text('Author', 'AuteurFictif')
    partenaire = Partenaire.objects.create(nom='Partenaire Fictif', logo=SimpleUploadedFile(
        'l.png', octets(Image.new('RGBA', (200, 100), (10, 120, 60, 255)), 'PNG', pnginfo=infos), 'image/png'))
    enregistre = lire(partenaire.logo)
    assert b'AuteurFictif' not in enregistre and ouvrir(enregistre).size == (200, 100)


def test_F60_document_public_pdf_allege_meme_texte_sans_metadonnees(db):
    source = pdf(pages=3)
    document = DocumentPublic.objects.create(titre='Charte', type='charte', fichier=SimpleUploadedFile('c.pdf', source, 'application/pdf'))
    enregistre = lire(document.fichier)
    assert document.fichier.name.endswith('.pdf') and len(enregistre) < len(source) * 0.95
    assert texte_pdf(enregistre) == texte_pdf(source) and b'/Author' not in enregistre and b'AuteurXmp' not in enregistre


def test_F60_apk_stocke_tel_quel(db):
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('AndroidManifest.xml', b'x' * 500)
        archive.writestr('classes.dex', bytes(range(256)) * 20)
    config = Config.instance()
    config.apk = SimpleUploadedFile('f.apk', tampon.getvalue(), 'application/vnd.android.package-archive')
    config.save()
    assert lire(Config.instance().apk) == tampon.getvalue()


def test_F60_convertir_webp_garde_le_format_si_webp_n_apporte_rien(db):
    minuscule = octets(Image.new('RGB', (2, 2), (5, 5, 5)), 'PNG')
    principale, vignette, extension = medias.convertir_webp(SimpleUploadedFile('m.png', minuscule, 'image/png'), 1600)
    assert len(principale) <= len(minuscule) and compression_type(principale) == {'webp': 'WEBP', 'png': 'PNG'}[extension]


def compression_type(donnees):
    from coptapp.services import compression
    return compression.detecter_type(donnees)


def test_F60_image_trop_lourde_ou_fausse_refusee_avant_compression(db, monkeypatch, settings):
    from django.core.exceptions import ValidationError
    from coptapp.services import compression
    appels = []
    monkeypatch.setattr(compression, 'compresser', lambda *a, **k: appels.append(1))
    settings.UPLOAD_IMAGE_MAX_MO = 0.001
    with pytest.raises(ValidationError):
        medias.convertir_webp(SimpleUploadedFile('g.jpg', jpeg(1600, 1200), 'image/jpeg'))
    settings.UPLOAD_IMAGE_MAX_MO = 3
    with pytest.raises(ValidationError):
        medias.convertir_webp(SimpleUploadedFile('g.jpg', b'<svg/>', 'image/jpeg'))
    assert appels == []
