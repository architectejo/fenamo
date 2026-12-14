"""F-27 (décision du 2026-12-11) : le président dépose sa signature, imprimée sur la carte avec son nom ; signature par défaut sinon."""
import io
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from compte.models import JournalAction
from coptapp.models import SignaturePresident
from coptapp.services import cartes, signature as service
from tests.test_F27_cartes import _membres, dossiers, monde  # noqa: F401  (fixtures)
from tests.test_plan_url import hachage_rapide, jeu  # noqa: F401

RACINE = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _reglages(settings, tmp_path):
    settings.CARTE_SPECIMEN = 'non'
    settings.PRIVATE_MEDIA_ROOT = tmp_path / 'prive'
    cartes.vider_cache_signature()
    yield
    cartes.vider_cache_signature()


def _png(taille=(300, 120), fond=(255, 255, 255, 255), trait=(20, 60, 160, 255), format='PNG'):
    """Une « signature » : un trait sur un fond."""
    image = Image.new('RGBA', taille, fond)
    for x in range(20, taille[0] - 20):
        image.putpixel((x, taille[1] // 2), trait)
        image.putpixel((x, taille[1] // 2 + 1), trait)
    sortie = io.BytesIO()
    image.save(sortie, format=format)
    return sortie.getvalue()


def _envoi(octets, nom='signature.png', type='image/png'):
    return SimpleUploadedFile(nom, octets, content_type=type)


def _deposer(client, compte, octets=None, nom='', **plus):
    client.force_login(compte)
    donnees = {'fichier': _envoi(octets if octets is not None else _png()), 'nom': nom}
    return client.post(reverse('cartes-signature-deposer'), donnees, HTTP_HX_REQUEST='true', **plus)


# ---------------------------------------------------------------- droits

@pytest.mark.parametrize('role,attendu', [('PR', 200), ('VN', 403), ('VP', 403), ('VA', 403), ('AT', 403), ('VI', 403), ('ED', 403)])
def test_F27_signature_page_et_modale_reservees_au_president(client, monde, role, attendu):
    client.force_login(monde['comptes'][role])
    assert client.get(reverse('cartes-signature-page')).status_code == attendu
    assert client.get(reverse('cartes-signature-deposer')).status_code == attendu


@pytest.mark.parametrize('role', ['VN', 'VP', 'VA', 'AT', 'VI', 'ED'])
def test_F27_depot_refuse_aux_autres_roles(client, monde, role):
    assert _deposer(client, monde['comptes'][role]).status_code == 403
    assert not SignaturePresident.objects.exists()


def test_F27_depot_refuse_au_super_utilisateur(client, monde, django_user_model):
    su = django_user_model.objects.create_superuser('su-sig', 'su@example.org', 'x-Mot2passe-long')
    assert _deposer(client, su).status_code == 403
    assert not SignaturePresident.objects.exists()


def test_F27_depot_exige_la_connexion(client, db):
    assert client.post(reverse('cartes-signature-deposer'), {'fichier': _envoi(_png())}).status_code in (302, 403)
    assert not SignaturePresident.objects.exists()


def test_F27_depot_en_get_ne_modifie_rien(client, monde):
    client.force_login(monde['comptes']['PR'])
    client.get(reverse('cartes-signature-deposer'))
    assert not SignaturePresident.objects.exists()


# ---------------------------------------------------------------- dépôt et validation

def test_F27_depot_enregistre_signature_nom_et_journal(client, monde):
    reponse = _deposer(client, monde['comptes']['PR'], nom='  Jean   Mukendi ')
    assert reponse.status_code == 204
    ligne = SignaturePresident.objects.get()
    assert ligne.active and ligne.nom == 'Jean Mukendi' and ligne.deposee_par == monde['comptes']['PR']
    assert Path(ligne.fichier.path).is_file() and str(ligne.fichier.path).startswith(str(Path(__import__('django.conf').conf.settings.PRIVATE_MEDIA_ROOT)))
    assert JournalAction.objects.filter(action=JournalAction.Action.MODIFICATION, objet_libelle='Signature du président').exists()


def test_F27_nouveau_depot_remplace_et_garde_l_ancien(client, monde):
    _deposer(client, monde['comptes']['PR'], nom='Premier')
    _deposer(client, monde['comptes']['PR'], nom='Second')
    assert SignaturePresident.objects.count() == 2
    assert service.signature_active().nom == 'Second'
    assert SignaturePresident.objects.filter(active=True).count() == 1


def test_F27_nom_vide_prend_le_nom_du_compte(client, monde):
    pr = monde['comptes']['PR']
    pr.first_name, pr.last_name = 'Gaston', 'Mbuyi'
    pr.save()
    _deposer(client, pr)
    assert SignaturePresident.objects.get().nom == 'Gaston Mbuyi'


@pytest.mark.parametrize('octets,nom,type', [
    (b'', 'v.png', 'image/png'),
    (b'GIF89a' + b'\x00' * 40, 's.png', 'image/png'),
    (b'<?php echo 1;', 'shell.png', 'image/png'),
    (b'%PDF-1.4 fake', 's.png', 'image/png'),
    (None, 's.jpg', 'image/jpeg'),  # JPEG réel : format refusé
])
def test_F27_depot_refuse_fichier_invalide(client, monde, octets, nom, type):
    if octets is None:
        sortie = io.BytesIO()
        Image.new('RGB', (200, 100), 'white').save(sortie, format='JPEG')
        octets = sortie.getvalue()
    client.force_login(monde['comptes']['PR'])
    reponse = client.post(reverse('cartes-signature-deposer'), {'fichier': _envoi(octets, nom, type)}, HTTP_HX_REQUEST='true')
    assert reponse.status_code == 422
    assert not SignaturePresident.objects.exists()


def test_F27_depot_refuse_trop_lourd_trop_petit_et_vide(client, monde):
    client.force_login(monde['comptes']['PR'])
    lourd = _png() + b'\x00' * (service.POIDS_MAX + 1)
    petit = _png(taille=(20, 20))
    vide = _png(fond=(255, 255, 255, 255), trait=(255, 255, 255, 255))
    for octets in (lourd, petit, vide):
        reponse = client.post(reverse('cartes-signature-deposer'), {'fichier': _envoi(octets)}, HTTP_HX_REQUEST='true')
        assert reponse.status_code == 422
    assert not SignaturePresident.objects.exists()


def test_F27_depot_sans_fichier_refuse(client, monde):
    client.force_login(monde['comptes']['PR'])
    assert client.post(reverse('cartes-signature-deposer'), {'nom': 'X'}, HTTP_HX_REQUEST='true').status_code == 422


def test_F27_depot_refuse_nom_trop_long(client, monde):
    assert _deposer(client, monde['comptes']['PR'], nom='A' * 121).status_code == 422
    assert not SignaturePresident.objects.exists()


def test_F27_image_reecrite_fond_transparent_et_rognee(client, monde):
    """Un fond blanc plein devient transparent ; les marges vides sont rognées ; le fichier gardé est un PNG neuf, pas l'envoi."""
    octets = _png(taille=(400, 200))
    _deposer(client, monde['comptes']['PR'], octets)
    ligne = SignaturePresident.objects.get()
    stocke = Path(ligne.fichier.path).read_bytes()
    assert stocke != octets and stocke.startswith(b'\x89PNG')
    image = Image.open(io.BytesIO(stocke))
    assert image.mode == 'RGBA' and image.getchannel('A').getextrema()[0] == 0  # fond transparent
    assert image.height < 20 and image.width < 400   # rogné autour du trait


def test_F27_image_trop_large_reduite(client, monde):
    _deposer(client, monde['comptes']['PR'], _png(taille=(2400, 300)))
    assert Image.open(SignaturePresident.objects.get().fichier.path).width <= service.LARGEUR_MAX


def test_F27_webp_accepte(client, monde):
    assert _deposer(client, monde['comptes']['PR'], _png(format='WEBP'), ).status_code == 204


# ---------------------------------------------------------------- image servie

def test_F27_image_servie_aux_roles_qui_impriment_pas_aux_autres(client, monde):
    _deposer(client, monde['comptes']['PR'], nom='P')
    for role, attendu in [('PR', 200), ('VN', 200), ('VP', 403), ('VA', 403), ('AT', 403), ('VI', 403), ('ED', 403)]:
        client.force_login(monde['comptes'][role])
        reponse = client.get(reverse('cartes-signature'))
        assert reponse.status_code == attendu, role
    client.force_login(monde['comptes']['VN'])
    reponse = client.get(reverse('cartes-signature'))
    assert reponse['Content-Type'] == 'image/png' and reponse['X-Content-Type-Options'] == 'nosniff'
    assert reponse['Cache-Control'].startswith('private')


def test_F27_image_anonyme_refusee_et_jamais_sous_media(client, monde, settings):
    _deposer(client, monde['comptes']['PR'])
    client.logout()
    assert client.get(reverse('cartes-signature')).status_code in (302, 403)
    chemin = SignaturePresident.objects.get().fichier.name
    assert not str(Path(settings.PRIVATE_MEDIA_ROOT)).startswith(str(Path(settings.MEDIA_ROOT)))
    assert client.get(settings.MEDIA_URL + chemin).status_code in (302, 403, 404)


def test_F27_image_404_sans_depot(client, monde):
    client.force_login(monde['comptes']['VN'])
    assert client.get(reverse('cartes-signature')).status_code == 404


# ---------------------------------------------------------------- sur la carte

def _apercu(client, monde):
    client.force_login(monde['comptes']['VN'])
    return client.get(reverse('cartes-apercu'), {'m': [monde['membre'].identifiant]})


def test_F27_carte_sans_depot_utilise_la_signature_par_defaut(client, monde):
    html = _apercu(client, monde).content.decode()
    assert 'carte-imp-signature-img' in html and 'signature-president' in html
    assert 'Président National' in html


def test_F27_carte_avec_depot_montre_l_image_deposee_et_le_nom(client, monde):
    _deposer(client, monde['comptes']['PR'], nom='Gaston Mbuyi')
    html = _apercu(client, monde).content.decode()
    ligne = SignaturePresident.objects.get()
    assert f"{reverse('cartes-signature')}?v={ligne.pk}" in html
    assert 'carte-imp-signature-nom' in html and 'Gaston Mbuyi' in html
    assert 'signature-president' not in html


def test_F27_carte_nom_du_president_echappe(client, monde):
    _deposer(client, monde['comptes']['PR'], nom='<script>x</script>')
    html = _apercu(client, monde).content.decode()
    assert '<script>x</script>' not in html and '&lt;script&gt;' in html


def test_F27_specimen_montre_la_signature_et_le_nom(client, monde, settings):
    _deposer(client, monde['comptes']['PR'], nom='Gaston Mbuyi')
    settings.CARTE_SPECIMEN = 'oui'
    html = _apercu(client, monde).content.decode()
    assert 'carte-imp-signature-img' in html and 'Gaston Mbuyi' in html


def test_F27_nom_repli_sur_la_nomination_du_president(client, monde):
    """Sans dépôt, le nom imprimé est celui du compte qui porte la nomination PR en cours (jamais son identifiant de connexion)."""
    pr = monde['comptes']['PR']
    pr.first_name, pr.last_name = 'Gaston', 'Mbuyi'
    pr.save()
    assert service.nom_du_president() == 'Gaston Mbuyi'
    pr.first_name = pr.last_name = ''
    pr.save()
    assert service.nom_du_president() != pr.username


def test_F27_page_montre_la_signature_en_usage(client, monde):
    _deposer(client, monde['comptes']['PR'], nom='Gaston Mbuyi')
    html = client.get(reverse('cartes-signature-page')).content.decode()
    assert 'Gaston Mbuyi' in html and reverse('cartes-signature') in html


def test_F27_menu_lien_visible_pour_le_seul_president(client, monde):
    client.force_login(monde['comptes']['PR'])
    assert reverse('cartes-signature-page') in client.get(reverse('cartes-apercu'), {'m': [monde['membre'].identifiant]}).content.decode()
    client.force_login(monde['comptes']['VN'])
    assert reverse('cartes-signature-page') not in client.get(reverse('cartes-apercu'), {'m': [monde['membre'].identifiant]}).content.decode()


def test_F27_fichier_par_defaut_transparent_present():
    image = Image.open(RACINE / 'static' / 'img' / 'signature-president.png')
    assert image.mode == 'RGBA' and image.getchannel('A').getextrema()[0] == 0


def test_F27_specimen_sans_depot_montre_la_signature_par_defaut(client, monde, settings):
    settings.CARTE_SPECIMEN = 'oui'
    html = _apercu(client, monde).content.decode()
    assert 'carte-imp-specimen' in html and 'signature-president' in html
