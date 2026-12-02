"""F-22 : contrôle transversal de la compression sur TOUS les champs de fichiers (modèles) et temps de traitement. Données fictives."""
import time

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from coptapp.services import compression
from tests.test_plan_url import hachage_rapide, jeu  # noqa: F401
from tests.utiles_compression import jpeg, octets, ouvrir, pdf, photo, sans_metadonnees, texte_pdf


@pytest.fixture(autouse=True)
def stockage_temporaire(settings, tmp_path):
    settings.PRIVATE_MEDIA_ROOT = tmp_path / 'prive'
    settings.MEDIA_ROOT = tmp_path / 'media'


CHAMPS_IMAGE = [
    ('membre', 'fiche_id'), ('membre', 'photo'), ('moto', 'photo'),
    ('association', 'piece_statuts'), ('association', 'piece_agrement'), ('association', 'piece_paiement'),
    ('association', 'capture_justice'), ('association', 'preuve_de_paiement'), ('association', 'logo'),
]


@pytest.mark.parametrize('objet,champ', CHAMPS_IMAGE)
def test_F22_exif_gps_retires_et_jamais_plus_gros_sur_chaque_champ(jeu, objet, champ):
    cible = jeu[objet]
    source = jpeg(1400, 1000, qualite=92, orientation=1)
    assert b'MarqueFictive' in source
    setattr(cible, champ, SimpleUploadedFile('x.jpg', source, 'image/jpeg'))
    cible.save()
    cible.refresh_from_db()
    with getattr(cible, champ).open('rb') as f:
        enregistre = f.read()
    assert enregistre and sans_metadonnees(enregistre)
    assert b'MarqueFictive' not in enregistre and b'Exif' not in enregistre[:200]
    assert len(enregistre) <= len(source)


@pytest.mark.parametrize('objet,champ', [('membre', 'fiche_id'), ('association', 'piece_statuts'), ('association', 'piece_agrement'), ('association', 'piece_paiement')])
def test_F22_pdf_sur_les_champs_pieces_meme_texte(jeu, objet, champ):
    cible = jeu[objet]
    source = pdf(pages=3)
    setattr(cible, champ, SimpleUploadedFile('x.pdf', source, 'application/pdf'))
    cible.save()
    with getattr(cible, champ).open('rb') as f:
        enregistre = f.read()
    assert len(enregistre) <= len(source) and texte_pdf(enregistre) == texte_pdf(source)


def test_F22_bombe_de_decompression_refusee_a_l_enregistrement_d_une_piece(jeu):
    from coptapp import validators
    bombe = octets(Image.new('L', (12000, 12000), 0), 'PNG')
    with pytest.raises(ValidationError):
        validators.valider_piece(SimpleUploadedFile('b.png', bombe, 'image/png'))


def test_F22_duree_pdf_100_pages_et_image_25_mpx(capsys):
    document = pdf(pages=100)
    t = time.perf_counter()
    sortie, rapport = compression.compresser(document, 'PDF', 'piece')
    duree_pdf = time.perf_counter() - t
    grande = octets(photo(5000, 5000), 'JPEG', quality=92)
    t = time.perf_counter()
    resultat, _ = compression.compresser(grande, 'JPEG', 'piece')
    duree_img = time.perf_counter() - t
    with capsys.disabled():
        print(f'\n[MESURE] pdf 100 pages: {duree_pdf:.2f} s ({len(document)} -> {len(sortie)} octets, {rapport["decision"]}); image 25 Mpx: {duree_img:.2f} s ({len(grande)} -> {len(resultat)})')
    assert len(sortie) <= len(document) and len(resultat) <= len(grande)
    assert duree_pdf < 60 and duree_img < 60
