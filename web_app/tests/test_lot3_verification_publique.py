"""Lot 3 (site public), B2 : vérification publique (S-03, § 10.2 du site) : liste blanche, états, comptage sans identité, photo WebP en base64,
purge. Données fictives uniquement (valeurs sentinelles pour prouver qu'aucun champ interdit ne sort)."""
import base64
import io
import json
from datetime import date, timedelta
from io import StringIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone
from PIL import Image

from coptapp.models import Antenne, AssociationMembre, Membre, Moto, Province, VerificationPublique
from coptapp.services import verification_publique as vp

SENTINELLES = {
    'adresse': 'ADRESSE-SENTINELLE-1', 'telephone': '+243990000042', 'mail': 'sentinelle@example.invalid',
    'date_naissance': date(1971, 2, 3), 'lieux_naissance': 'LIEU-SENTINELLE', 'nom_pere': 'PERE-SENTINELLE', 'nom_mere': 'MERE-SENTINELLE',
    'etat_civil': 'ETATCIVIL-SENTINELLE', 'numero_carte_d_electeur': 'ELEC-SENTINELLE', 'permis': 'PERMIS-SENTINELLE',
    'brevet': 'BREVET-SENTINELLE', 'numero_carte_de_membre': 'CARTE-SENTINELLE', 'village': 'VILLAGE-SENTINELLE',
    'password': 'MDP-SENTINELLE', 'autre_asb': 'AUTREASB-SENTINELLE', 'a_propos': 'APROPOS-SENTINELLE',
}
INTERDITS = ('SENTINELLE', 'sentinelle', '+243990000042')


@pytest.fixture(autouse=True)
def stockage_temporaire(settings, tmp_path):
    settings.PRIVATE_MEDIA_ROOT = tmp_path / 'prive'
    settings.MEDIA_ROOT = tmp_path / 'media'


@pytest.fixture
def monde(db):
    p = Province.objects.create(nom='Province Un', sigle='P1', code='PU')
    a = Antenne.objects.create(nom='Antenne Une', coordination=p)
    asso = AssociationMembre.objects.create(nom='Association Fictive', sigle='AFI', province=p, antenne=a)
    membre = Membre.objects.create(nom='Membre Fictif', province=p, antenne=a, structure=asso, qualite='motard', code_parking='PK-01',
                                   etat='actif', **SENTINELLES)
    membre.identifiant_mbr = f'MBR{membre.pk:07d}'  # membre « ancien » : porte aussi son MBR (F-20 : les nouveaux membres n'en ont plus)
    Membre.objects.filter(pk=membre.pk).update(identifiant_mbr=membre.identifiant_mbr)
    moto = Moto.objects.create(numero='001PU', abonnement=date(2099, 1, 1), proprietaire=membre, marque='Marque', couleur='Rouge',
                               num_plaque='AB123', num_moteur='MOTEUR-SENTINELLE', num_chassie='CHASSIS-SENTINELLE', motard_id=str(membre.pk),
                               province=p, antenne=a)
    return {'p': p, 'a': a, 'asso': asso, 'membre': membre, 'moto': moto}


def photo(taille=(600, 400)):
    # Bruit pseudo-aléatoire : une image difficile à compresser
    import os
    tampon = io.BytesIO()
    Image.frombytes('RGB', taille, os.urandom(taille[0] * taille[1] * 3)).save(tampon, 'PNG')
    return SimpleUploadedFile('p.png', tampon.getvalue(), content_type='image/png')


def aplatir(valeur):
    return json.dumps(valeur, default=str, ensure_ascii=False)


# ---------------------------------------------------------------- liste blanche

def test_S03_membre_par_identifiant_champs_exacts_de_la_liste_blanche(monde):
    r = vp.verifier('identifiant', monde['membre'].identifiant)
    assert r['resultat'] == 'trouve' and r['objet'] == 'membre'
    assert set(r) == {'resultat', 'objet', 'consulte_le', 'donnees'}
    assert set(r['donnees']) == set(vp.CHAMPS_MEMBRE)  # ni plus, ni moins
    d = r['donnees']
    assert (d['identifiant'], d['nom'], d['qualite'], d['association'], d['coordination'], d['antenne'], d['parking'], d['etat']) == (
        monde['membre'].identifiant, 'Membre Fictif', 'motard', 'AFI', 'Province Un', 'Antenne Une', 'PK-01', 'actif')
    assert d['validite_carte'] is None and d['photo'] is None


def test_S03_aucun_champ_interdit_dans_le_resultat_membre(monde):
    texte = aplatir(vp.verifier('identifiant', monde['membre'].identifiant))
    assert not any(s in texte for s in INTERDITS)
    for cle in ('telephone', 'mail', 'adresse', 'date_naissance', 'nom_pere', 'password', 'jeton', 'pk', 'id"'):
        assert cle not in texte.replace('identifiant', '')
    assert monde['membre'].jeton_qr not in texte


def test_S03_aucun_champ_interdit_dans_le_resultat_engin(monde):
    r = vp.verifier('numero', '001pu')
    assert r['resultat'] == 'trouve' and r['objet'] == 'engin'
    assert set(r['donnees']) == set(vp.CHAMPS_ENGIN)
    d = r['donnees']
    assert (d['numero'], d['type'], d['marque'], d['couleur'], d['plaque'], d['proprietaire'], d['motard'], d['etat']) == (
        '001PU', 'moto', 'Marque', 'Rouge', 'AB123', 'Membre Fictif', 'Membre Fictif', 'actif')
    texte = aplatir(r)
    assert not any(s in texte for s in INTERDITS) and 'SENTINELLE' not in texte  # moteur et châssis jamais exposés
    assert monde['moto'].jeton_qr not in texte


def test_S03_la_liste_blanche_filtre_toute_cle_ajoutee():
    assert vp._liste_blanche({'nom': 'x', 'telephone': '1', 'jeton_qr': 'z'}, vp.CHAMPS_MEMBRE) == {'nom': 'x'}


def test_S03_les_champs_autorises_ne_contiennent_aucun_champ_sensible():
    sensibles = ('adresse', 'telephone', 'mail', 'naissance', 'pere', 'mere', 'electeur', 'permis', 'piece', 'famille', 'paiement', 'jeton',
                 'moteur', 'chassie', 'password', 'fiche')
    for champ in vp.CHAMPS_MEMBRE + vp.CHAMPS_ENGIN + vp.CHAMPS_ENVELOPPE:
        assert not any(s in champ for s in sensibles), champ


# ---------------------------------------------------------------- jeton QR

def test_S03_jeton_membre_et_engin(monde):
    assert vp.verifier('jeton', monde['membre'].jeton_qr)['objet'] == 'membre'
    assert vp.verifier('jeton', monde['moto'].jeton_qr)['objet'] == 'engin'
    assert vp.verifier('jeton', monde['membre'].jeton_qr.swapcase())['resultat'] == 'inconnu'  # sensible à la casse
    assert vp.verifier('jeton', 'court')['resultat'] == 'inconnu'
    assert vp.verifier('jeton', str(monde['membre'].pk))['resultat'] == 'inconnu'  # la clé primaire n'ouvre rien
    assert vp.verifier('identifiant', monde['membre'].jeton_qr)['resultat'] == 'inconnu'  # un mode n'ouvre pas l'autre
    assert vp.verifier('numero', monde['membre'].identifiant)['resultat'] == 'inconnu'


# ---------------------------------------------------------------- états

@pytest.mark.parametrize('etat', ['saisi', 'valide_antenne', 'valide_province', 'renvoye'])
def test_S03_dossier_en_cours_identique_a_un_identifiant_inconnu(monde, etat):
    Membre.objects.filter(pk=monde['membre'].pk).update(etat=etat)
    reel = vp.verifier('identifiant', monde['membre'].identifiant)
    absent = vp.verifier('identifiant', 'MBR9999999')
    assert {k: v for k, v in reel.items() if k != 'consulte_le'} == {k: v for k, v in absent.items() if k != 'consulte_le'}
    assert reel['resultat'] == 'inconnu'


def test_S03_membre_supprime_non_valide_sans_detail(monde):
    Membre.objects.filter(pk=monde['membre'].pk).update(etat='supprime', etat_precedent='actif')
    r = vp.verifier('identifiant', monde['membre'].identifiant)
    assert r['resultat'] == 'non_valide' and 'donnees' not in r
    assert 'Membre Fictif' not in aplatir(r)


def test_S03_a_renouveler_est_affiche(monde):
    Membre.objects.filter(pk=monde['membre'].pk).update(etat='a_renouveler')
    r = vp.verifier('identifiant', monde['membre'].identifiant)
    assert r['resultat'] == 'trouve' and r['donnees']['etat'] == 'a_renouveler'


def test_S03_etats_de_l_engin(monde):
    t = monde['moto']
    Moto.objects.filter(pk=t.pk).update(abonnement=date(2000, 1, 1))
    assert vp.verifier('numero', '001PU')['donnees']['etat'] == 'a_renouveler'  # identification échue
    Moto.objects.filter(pk=t.pk).update(abonnement=date(2099, 1, 1), etat='saisi')
    assert vp.verifier('numero', '001PU')['resultat'] == 'inconnu'
    Moto.objects.filter(pk=t.pk).update(etat='actif', is_delete=True)
    assert vp.verifier('numero', '001PU')['resultat'] == 'non_valide'


def test_S03_numero_d_engin_ambigu_ou_mal_forme_est_inconnu(monde):
    Moto.objects.create(numero='001PU', abonnement=date(2099, 1, 1))
    assert vp.verifier('numero', '001PU')['resultat'] == 'inconnu'
    assert vp.verifier('numero', "001PU' OR 1=1 --")['resultat'] == 'inconnu'
    assert vp.verifier('identifiant', 'MBR0000001; DROP')['resultat'] == 'inconnu'


def test_S03_proprietaire_supprime_n_est_pas_nomme(monde):
    Membre.objects.filter(pk=monde['membre'].pk).update(etat='supprime', etat_precedent='actif')
    d = vp.verifier('numero', '001PU')['donnees']
    assert d['proprietaire'] is None and d['motard'] is None


def test_S03_mode_inconnu_leve_une_erreur(monde):
    with pytest.raises(ValueError):
        vp.verifier('nom', 'Membre Fictif')


# ---------------------------------------------------------------- comptage sans identité

def test_S03_chaque_verification_est_comptee_sans_identite(monde):
    vp.verifier('identifiant', monde['membre'].identifiant)
    vp.verifier('numero', '001PU')
    vp.verifier('jeton', 'x' * 20)
    lignes = list(VerificationPublique.objects.order_by('id').values('objet', 'mode', 'resultat'))
    assert lignes == [{'objet': 'membre', 'mode': 'identifiant', 'resultat': 'trouve'},
                      {'objet': 'engin', 'mode': 'numero', 'resultat': 'trouve'},
                      {'objet': 'inconnu', 'mode': 'jeton', 'resultat': 'inconnu'}]


def test_S03_le_modele_de_comptage_ne_porte_ni_ip_ni_lien_ni_valeur():
    noms = {f.name for f in VerificationPublique._meta.get_fields()}
    assert noms == {'id', 'horodatage', 'objet', 'mode', 'resultat'}
    assert not any(f.is_relation for f in VerificationPublique._meta.get_fields())


# ---------------------------------------------------------------- photo

def test_S03_photo_en_vignette_webp_base64_de_15_ko_au_plus(monde):
    m = monde['membre']
    m.photo = photo()
    m.save()
    m.refresh_from_db()
    d = vp.verifier('identifiant', m.identifiant)['donnees']
    assert d['photo'].startswith('data:image/webp;base64,')
    octets = base64.b64decode(d['photo'].split(',', 1)[1])
    assert len(octets) <= 15_000 and octets[:4] == b'RIFF' and octets[8:12] == b'WEBP'
    assert Image.open(io.BytesIO(octets)).width <= 128
    assert 'media' not in d['photo'] and 'http' not in d['photo']  # aucune adresse publique


def test_S03_photo_absente_ou_fichier_disparu_donne_none(monde):
    m = monde['membre']
    m.photo = photo((50, 50))
    m.save()
    m.refresh_from_db()
    import os
    for racine, _d, fichiers in os.walk(str(m.photo.storage.location)):
        for f in fichiers:
            os.remove(os.path.join(racine, f))
    assert vp.verifier('identifiant', m.identifiant)['donnees']['photo'] is None


# ---------------------------------------------------------------- purge

def test_S03_purger_verifications(monde):
    VerificationPublique.objects.create(objet='membre', mode='jeton', resultat='trouve', horodatage=timezone.now() - timedelta(days=400))
    VerificationPublique.objects.create(objet='engin', mode='numero', resultat='inconnu', horodatage=timezone.now() - timedelta(days=10))
    sortie = StringIO()
    call_command('purger_verifications', '--dry-run', stdout=sortie)
    assert VerificationPublique.objects.count() == 2 and '1 vérification' in sortie.getvalue()
    call_command('purger_verifications', stdout=sortie)
    assert VerificationPublique.objects.count() == 1
    call_command('purger_verifications', '--jours', '5', stdout=sortie)
    assert VerificationPublique.objects.count() == 0
    with pytest.raises(CommandError):
        call_command('purger_verifications', '--jours', '0')
