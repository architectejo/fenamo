"""F-22 : durcissement de la compression (audit sécurité et relecture) : PDF borné dans un sous-processus tué au délai, métadonnées PDF toujours
retirées sauf PDF signé ou chiffré, compression différée par la commande, PNG, JPEG progressif, option --sauvegarde, limite globale des dépôts
avec pièces. Données fictives."""
import io
import os
import re
import stat
import sys
import time
import zlib
from pathlib import Path

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from coptapp.services import compression
from tests.test_F22_commande_compression import lancer, poser_brut, stockage_temporaire  # noqa: F401
from tests.test_lot3_api_adhesion import deposer, monde  # noqa: F401
from tests.test_plan_url import hachage_rapide, jeu  # noqa: F401
from tests.utiles_api_lot3 import cache_propre, cle, corps  # noqa: F401
from tests.utiles_compression import jpeg, pdf, pdf_signe, texte_pdf


def sans_info(donnees):
    from pypdf import PdfReader
    lecteur = PdfReader(io.BytesIO(donnees))
    return not lecteur.metadata and '/Metadata' not in lecteur.root_object and b'Titre confidentiel' not in donnees and b'AuteurXmp' not in donnees


def pdf_bombe(octets_decompresses=3_000_000):
    """PDF dont un flux de contenu (Flate, quelques Ko) se décompresse en `octets_decompresses` octets."""
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, NameObject

    ecrivain = PdfWriter()
    page = ecrivain.add_blank_page(100, 100)
    flux = DecodedStreamObject()
    flux.set_data(b'q ' * (octets_decompresses // 2))
    page[NameObject('/Contents')] = ecrivain._add_object(flux)
    page.compress_content_streams(level=9)
    ecrivain.add_metadata({'/Title': 'Titre confidentiel'})
    tampon = io.BytesIO()
    ecrivain.write(tampon)
    return tampon.getvalue()


# ---------------------------------------------------------------- PDF : sous-processus, délai, bornes

def test_F22_pdf_sous_processus_compresse_comme_dans_le_processus(settings):
    settings.COMPRESSION_PDF_SOUS_PROCESSUS = True
    settings.COMPRESSION_PDF_DUREE_MAX_S = 30
    source = pdf(pages=3)
    sortie, rapport = compression.compresser(source, 'PDF', 'piece')
    assert rapport['decision'] == 'reencode' and len(sortie) < len(source) and sans_info(sortie) and texte_pdf(sortie) == texte_pdf(source)


def test_F22_pdf_delai_est_un_vrai_delai_maximal_le_sous_processus_est_tue(settings):
    settings.COMPRESSION_PDF_SOUS_PROCESSUS = True
    settings.COMPRESSION_PDF_DUREE_MAX_S = 0.01
    settings.COMPRESSION_PDF_DEMARRAGE_S = 0
    debut = time.monotonic()
    sortie, rapport = compression.compresser(pdf(), 'PDF', 'piece')
    assert time.monotonic() - debut < 10  # deux tentatives tuées (le lancement de Python pèse sous Windows), pas de travail non borné
    assert rapport['raison'] == 'delai' and rapport['decision'] == 'original' and not rapport['metadonnees_retirees']


def test_F22_pdf_flux_trop_gros_nettoye_sans_etre_decompresse_en_entier(settings):
    settings.COMPRESSION_PDF_FLUX_MAX_OCTETS = 100_000
    sortie, rapport = compression.compresser(pdf_bombe(3_000_000), 'PDF', 'piece')
    assert rapport['raison'] == 'flux_trop_gros' and rapport['differe'] and sans_info(sortie)


def test_F22_pdf_total_decompresse_plafonne(settings):
    settings.COMPRESSION_PDF_TOTAL_MAX_OCTETS = 1000
    sortie, rapport = compression.compresser(pdf(pages=2), 'PDF', 'piece')
    assert rapport['raison'] == 'flux_trop_gros' and sans_info(sortie)


def test_F22_pdf_trop_de_flux_par_page(settings):
    settings.COMPRESSION_PDF_FLUX_PAR_PAGE_MAX = 0
    sortie, rapport = compression.compresser(pdf(), 'PDF', 'piece')
    assert rapport['raison'] == 'flux_trop_gros' and sans_info(sortie)


def test_F22_pdf_nombre_de_pages_declare_trop_grand_n_est_pas_parcouru(settings):
    settings.COMPRESSION_PDF_PAGES_MAX = 1
    source = pdf(pages=3)
    sortie, rapport = compression.compresser(source, 'PDF', 'piece')
    assert rapport['raison'] == 'trop_de_pages' and sans_info(sortie) and texte_pdf(sortie) == texte_pdf(source)


def test_F22_pdf_metadonnees_retirees_meme_sans_gain_ou_compression_desactivee(settings):
    deja, _ = compression.compresser(pdf(), 'PDF', 'piece')
    assert sans_info(deja)
    settings.COMPRESSION_ACTIVE = False
    sortie, rapport = compression.compresser(pdf(), 'PDF', 'piece')
    assert rapport['metadonnees_retirees'] and sans_info(sortie) and rapport['raison'] == 'desactive'


def test_F22_pdf_signe_intact_et_journalise(caplog):
    caplog.set_level('WARNING', logger='coptapp.compression')
    source = pdf_signe()
    sortie, rapport = compression.compresser(source, 'PDF', 'piece')
    assert sortie == source and rapport['raison'] == 'signe' and not rapport['metadonnees_retirees']
    assert any('signé' in r.getMessage() for r in caplog.records)


def test_F22_pdf_lourd_depose_nettoye_puis_compresse_par_la_commande(jeu, settings):
    settings.COMPRESSION_PDF_OCTETS_MAX = 1000
    source = pdf(pages=3)
    depose, rapport = compression.compresser(source, 'PDF', 'piece')
    assert rapport['raison'] == 'differe' and rapport['differe'] and sans_info(depose)
    poser_brut(jeu['membre'], 'fiche_id/lourd.pdf', depose, settings)
    assert 'à modifier' in lancer()
    lancer('--appliquer', '--sauvegarde-faite')
    final = (Path(settings.PRIVATE_MEDIA_ROOT) / 'fiche_id/lourd.pdf').read_bytes()
    assert len(final) < len(depose) and sans_info(final) and texte_pdf(final) == texte_pdf(source)


def test_F22_pdf_api_privee_de_pypdf_non_utilisee():
    chemin = Path(compression.__file__).with_name('pdf_worker.py')
    code = chemin.read_text(encoding='utf-8') + Path(compression.__file__).read_text(encoding='utf-8')
    assert '_root_object' not in code and '._info' not in code


# ---------------------------------------------------------------- images

def test_F22_png_plafond_de_pixels_propre_au_png(monkeypatch):
    from django.core.exceptions import ValidationError
    from PIL import Image
    monkeypatch.setattr(compression, 'PIXELS_MAX_PNG', 10_000)
    tampon = io.BytesIO()
    Image.new('RGB', (200, 100), 'white').save(tampon, 'PNG')
    with pytest.raises(ValidationError):
        compression.compresser(tampon.getvalue(), 'PNG', 'piece')
    tampon = io.BytesIO()
    Image.new('RGB', (200, 100), 'white').save(tampon, 'JPEG')
    compression.compresser(tampon.getvalue(), 'JPEG', 'piece')  # le JPEG garde le plafond général
    assert compression.PIXELS_MAX_PNG < compression.PIXELS_MAX


def test_F22_jpeg_progressif_segment_app_entre_les_passes_retire():
    from PIL import Image
    tampon = io.BytesIO()
    Image.effect_noise((64, 64), 40).convert('RGB').save(tampon, 'JPEG', progressive=True, quality=90)
    brut = tampon.getvalue()
    sos = [m.start() for m in re.finditer(rb'\xff\xda', brut)]
    assert len(sos) > 1, 'JPEG progressif attendu'
    espion = b'\xff\xe1' + (2 + 14).to_bytes(2, 'big') + b'Exif\x00\x00ESPIONNE'
    infecte = brut[:sos[1]] + espion + brut[sos[1]:]  # APP1 glissé ENTRE deux passes
    assert b'ESPIONNE' in infecte
    retire = compression._retirer_jpeg(infecte)
    assert retire is not None and b'ESPIONNE' not in retire[0] and retire[1]
    assert Image.open(io.BytesIO(retire[0])).size == (64, 64)


# ---------------------------------------------------------------- commande : sauvegarde et droits

def test_F22_commande_sauvegarde_copie_datee_avant_remplacement(jeu, settings, tmp_path, monkeypatch):
    from coptapp.services import compression_existants
    monkeypatch.setattr(compression_existants, 'dossier_sauvegarde', lambda horodatage=None: tmp_path / 'copies' / 'T')
    source = jpeg(2400, 1800, qualite=97)
    chemin = poser_brut(jeu['membre'], 'fiche_id/gros.jpg', source, settings)
    texte = lancer('--appliquer', '--sauvegarde-faite', '--sauvegarde')
    copie = tmp_path / 'copies' / 'T' / 'prive' / 'fiche_id' / 'gros.jpg'
    assert copie.read_bytes() == source and chemin.read_bytes() != source and 'Copies des fichiers remplacés' in texte


def test_F22_commande_sauvegarde_exige_appliquer():
    with pytest.raises(CommandError):
        call_command('compresser_fichiers_existants', '--sauvegarde')


@pytest.mark.skipif(sys.platform == 'win32', reason='droits POSIX')
def test_F22_commande_conserve_les_droits_du_fichier_remplace(jeu, settings):
    chemin = poser_brut(jeu['membre'], 'fiche_id/droits.jpg', jpeg(2400, 1800, qualite=97), settings)
    os.chmod(chemin, 0o644)
    lancer('--appliquer', '--sauvegarde-faite')
    assert stat.S_IMODE(chemin.stat().st_mode) == 0o644


# ---------------------------------------------------------------- API : plafond global des dépôts avec pièces

def test_F22_depots_avec_pieces_plafond_global_par_heure_meme_en_changeant_d_email(client, cle, monde, settings):
    from coptapp.models import AssociationMembre
    settings.API_DEPOTS_PIECES_PAR_HEURE = 2
    for i in range(2):
        assert deposer(client, cle, mail=f'm{i}@example.invalid', num_acte=f'G-{i}', sigle=f'G{i}').status_code == 201
    r = deposer(client, cle, mail='m9@example.invalid', num_acte='G-9', sigle='G9')
    assert r.status_code == 429 and int(r['Retry-After']) >= 1
    assert AssociationMembre.objects.count() == 2
