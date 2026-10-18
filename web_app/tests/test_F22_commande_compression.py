"""Commande compresser_fichiers_existants (F-22) et adhésion de bout en bout (API du site -> pièces compressées sans EXIF). Données fictives."""
import hashlib
import io
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError

from coptapp.models import AssociationMembre, Membre
from tests.test_lot3_api_adhesion import deposer, monde  # noqa: F401
from tests.test_plan_url import hachage_rapide, jeu  # noqa: F401
from tests.utiles_api_lot3 import cache_propre, cle, corps  # noqa: F401
from tests.utiles_compression import jpeg, ouvrir, pdf, sans_metadonnees, texte_pdf


@pytest.fixture(autouse=True)
def stockage_temporaire(settings, tmp_path):
    settings.PRIVATE_MEDIA_ROOT = tmp_path / 'prive'
    settings.MEDIA_ROOT = tmp_path / 'media'
    (tmp_path / 'prive').mkdir()
    (tmp_path / 'media').mkdir()


def empreinte(dossier):
    return {str(p.relative_to(dossier)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path(dossier).rglob('*')) if p.is_file()}


def poser_brut(membre, nom, contenu, settings):
    """Écrit `contenu` tel quel (sans passer par le traitement) et le référence comme fiche du membre."""
    chemin = Path(settings.PRIVATE_MEDIA_ROOT) / nom
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_bytes(contenu)
    Membre.objects.filter(pk=membre.pk).update(fiche_id=nom)
    return chemin


def lancer(*args):
    sortie = io.StringIO()
    call_command('compresser_fichiers_existants', *args, stdout=sortie)
    return sortie.getvalue()


def test_F22_commande_simulation_par_defaut_n_ecrit_rien(jeu, settings, tmp_path):
    source = jpeg(2400, 1800, qualite=97)
    chemin = poser_brut(jeu['membre'], 'fiche_id/brut.jpg', source, settings)
    avant = empreinte(tmp_path)
    texte = lancer()
    assert 'Simulation' in texte and '1 à modifier' in texte and 'Mo' in texte
    assert lancer('--dry-run') == texte
    assert empreinte(tmp_path) == avant and chemin.read_bytes() == source


def test_F22_commande_refuse_sans_sauvegarde_faite(jeu, settings, tmp_path):
    poser_brut(jeu['membre'], 'fiche_id/brut.jpg', jpeg(1500, 1000), settings)
    avant = empreinte(tmp_path)
    with pytest.raises(CommandError, match='sauvegarde'):
        lancer('--appliquer')
    with pytest.raises(CommandError):
        lancer('--appliquer', '--dry-run', '--sauvegarde-faite')
    assert empreinte(tmp_path) == avant


def test_F22_commande_applique_puis_second_passage_sans_modification(jeu, settings, tmp_path):
    source = jpeg(2400, 1800, qualite=97)
    chemin = poser_brut(jeu['membre'], 'fiche_id/brut.jpg', source, settings)
    texte = lancer('--appliquer', '--sauvegarde-faite')
    assert '1 modifié' in texte and 'Simulation' not in texte
    enregistre = chemin.read_bytes()
    assert len(enregistre) < len(source) and sans_metadonnees(enregistre) and max(ouvrir(enregistre).size) <= 2000
    assert Membre.objects.get(pk=jeu['membre'].pk).fiche_id.name == 'fiche_id/brut.jpg'  # même nom : la base n'a pas à changer
    apres = empreinte(tmp_path)
    texte = lancer('--appliquer', '--sauvegarde-faite')
    assert '0 modifié' in texte and empreinte(tmp_path) == apres
    assert '0 à modifier' in lancer()
    assert not [p for p in Path(tmp_path).rglob('.compression-*')]  # aucun fichier temporaire oublié


def test_F22_commande_pdf_existant_allege(jeu, settings):
    source = pdf(pages=2)
    chemin = poser_brut(jeu['membre'], 'fiche_id/brut.pdf', source, settings)
    lancer('--appliquer', '--sauvegarde-faite')
    enregistre = chemin.read_bytes()
    assert len(enregistre) < len(source) and texte_pdf(enregistre) == texte_pdf(source)


def test_F22_commande_limite_modele_et_champ(jeu, settings, tmp_path):
    poser_brut(jeu['membre'], 'fiche_id/brut.jpg', jpeg(1500, 1000), settings)
    assert '0 fichier(s) examiné(s)' in lancer('--modele', 'AssociationMembre')
    assert '1 fichier(s) examiné(s)' in lancer('--modele', 'coptapp.Membre', '--champ', 'fiche_id')
    assert '0 fichier(s) examiné(s)' in lancer('--modele', 'Membre', '--champ', 'photo')
    assert '0 fichier(s) examiné(s)' in lancer('--limite', '1', '--modele', 'AssociationMembre')
    with pytest.raises(CommandError):
        lancer('--limite', '0')
    Membre.objects.filter(pk=jeu['membre'].pk).update(fiche_id='fiche_id/brut.jpg')
    autre = Membre.objects.create(nom='Autre Fictif', date_naissance=jeu['membre'].date_naissance, province=jeu['province'],
                                  ville=jeu['ville'], antenne=jeu['antenne'], structure=jeu['association'])
    poser_brut(autre, 'fiche_id/brut2.jpg', jpeg(1500, 1000, graine=2), settings)
    assert '1 fichier(s) examiné(s)' in lancer('--limite', '1', '--modele', 'Membre', '--champ', 'fiche_id')


def test_F22_commande_ne_touche_pas_un_fichier_hors_des_racines(jeu, settings, tmp_path):
    dehors = tmp_path / 'hors' / 'secret.jpg'
    dehors.parent.mkdir()
    dehors.write_bytes(jpeg(2000, 1500, qualite=97))
    Membre.objects.filter(pk=jeu['membre'].pk).update(fiche_id='../../hors/secret.jpg')
    avant = dehors.read_bytes()
    texte = lancer('--appliquer', '--sauvegarde-faite')
    assert '0 fichier(s) examiné(s)' in texte and dehors.read_bytes() == avant


def test_F22_commande_fichier_invalide_ou_absent_compte_sans_toucher(jeu, settings, tmp_path):
    chemin = poser_brut(jeu['membre'], 'fiche_id/casse.jpg', jpeg(1500, 1000)[:2500], settings)
    avant = chemin.read_bytes()
    texte = lancer('--appliquer', '--sauvegarde-faite')
    assert '1 invalide(s)' in texte and chemin.read_bytes() == avant
    Membre.objects.filter(pk=jeu['membre'].pk).update(fiche_id='fiche_id/absent.jpg')
    assert '0 fichier(s) examiné(s)' in lancer('--appliquer', '--sauvegarde-faite')


def test_F22_commande_ignore_les_apk_et_inconnus(jeu, settings):
    contenu = b'PK\x03\x04' + bytes(range(256)) * 8
    chemin = poser_brut(jeu['membre'], 'fiche_id/app.apk', contenu, settings)
    lancer('--appliquer', '--sauvegarde-faite')
    assert chemin.read_bytes() == contenu


# ---------------------------------------------------------------- adhésion de bout en bout

def test_F22_adhesion_de_bout_en_bout_pieces_compressees_sans_exif(client, cle, monde):
    jpg = jpeg(2400, 1800, qualite=95)
    document = pdf(pages=2)
    assert b'MarqueFictive' in jpg
    reponse = deposer(client, cle,
                      piece_statuts=SimpleUploadedFile('statuts.jpg', jpg, 'image/jpeg'),
                      piece_agrement=SimpleUploadedFile('agrement.pdf', document, 'application/pdf'),
                      piece_paiement=SimpleUploadedFile('paiement.jpg', jpeg(1800, 1200, qualite=90, orientation=6), 'image/jpeg'))
    assert reponse.status_code == 201
    association = AssociationMembre.objects.get(reference_suivi=corps(reponse)['reference'])
    statuts = association.piece_statuts.open('rb').read()
    assert sans_metadonnees(statuts) and len(statuts) < len(jpg) and max(ouvrir(statuts).size) <= 2000
    agrement = association.piece_agrement.open('rb').read()
    assert len(agrement) < len(document) and texte_pdf(agrement) == texte_pdf(document) and b'AuteurXmp' not in agrement
    paiement = association.piece_paiement.open('rb').read()
    assert sans_metadonnees(paiement) and ouvrir(paiement).size == (1200, 1800)
