"""F-27 : carte de membre imprimable (service coptapp.services.cartes, aperçu, logo et photo privés, journal)."""
import io
import re

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import Http404
from django.urls import reverse
from PIL import Image

from compte import roles
from compte.models import Compte, JournalAction, Nomination
from coptapp.models import Antenne, AssociationMembre, Membre, Province
from coptapp.services import cartes
from tests.conftest import forcer_etat
from tests.test_plan_url import hachage_rapide, jeu  # noqa: F401


def _jpeg():
    tampon = io.BytesIO()
    Image.new('RGB', (200, 200), (10, 80, 160)).save(tampon, 'JPEG')
    return tampon.getvalue()


@pytest.fixture(autouse=True)
def dossiers(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / 'media'
    settings.PRIVATE_MEDIA_ROOT = tmp_path / 'prive'
    settings.SITE_PUBLIC_URL = 'https://fenamordc.cd'


def _compte(nom, role, **perimetre):
    compte = Compte.objects.create_user(nom, password='x')
    Nomination.objects.create(compte=compte, role=role, **perimetre)
    return compte


@pytest.fixture
def monde(jeu):
    j = jeu
    forcer_etat(j['membre'], 'actif')
    autre_coord = Province.objects.create(nom='Autre coordination', sigle='AC')
    autre_ant = Antenne.objects.create(nom='Antenne B', coordination=autre_coord)
    j['hors'] = Membre.objects.create(nom='Hors Perimetre', province=autre_coord, antenne=autre_ant)
    forcer_etat(j['hors'], 'actif')
    j['comptes'] = {
        'PR': _compte('pr', roles.PR), 'VN': _compte('vn', roles.VN),
        'VP': _compte('vp', roles.VP, coordination=j['province']),
        'VA': _compte('va', roles.VA, antenne=j['antenne']),
        'AT': _compte('at', roles.AT, antenne=j['antenne']),
        'VI': _compte('vi', roles.VI), 'ED': _compte('ed', roles.ED),
    }
    return j


def _membres(j, n):
    sortie = []
    for i in range(n):
        m = Membre.objects.create(nom=f'Membre {i}', province=j['province'], antenne=j['antenne'], structure=j['association'])
        forcer_etat(m, 'actif')
        sortie.append(m)
    return sortie


def _apercu(client, ids):
    return client.get(reverse('cartes-apercu'), {'m': ids})


# ---------------------------------------------------------------- droits

@pytest.mark.parametrize('role,attendu', [('PR', 200), ('VN', 200), ('VP', 403), ('VA', 403), ('AT', 403), ('VI', 403), ('ED', 403)])
def test_F27_droits_par_role(client, monde, role, attendu):
    client.force_login(monde['comptes'][role])
    assert _apercu(client, [monde['membre'].identifiant_mbr]).status_code == attendu


@pytest.mark.parametrize('role', ['VP', 'VA', 'AT', 'VI', 'ED'])
def test_F27_refus_de_role_page_d_erreur_avec_entetes_prives(client, monde, role):
    """Le 403 est rendu par la vue (page de cartes), avec no-store, private et noindex, et ne dit rien des identifiants."""
    client.force_login(monde['comptes'][role])
    reponse = _apercu(client, [monde['membre'].identifiant_mbr])
    assert reponse.status_code == 403
    assert 'no-store' in reponse['Cache-Control'] and 'private' in reponse['Cache-Control']
    assert reponse['X-Robots-Tag'] == 'noindex, nofollow'
    contenu = reponse.content.decode()
    assert 'Accès refusé' in contenu and monde['membre'].identifiant_mbr not in contenu


def test_F27_su_autorise_anonyme_redirige_herites_refuses(client, monde):
    cible = [monde['membre'].identifiant_mbr]
    client.force_login(monde['compte'])
    assert _apercu(client, cible).status_code == 200
    client.logout()
    assert _apercu(client, cible).status_code == 302
    herite = Compte.objects.create_user('herite', password='x', privilege5=True)
    client.force_login(herite)
    assert _apercu(client, cible).status_code == 403


def test_F27_post_refuse(client, monde):
    client.force_login(monde['compte'])
    assert client.post(reverse('cartes-apercu'), {'m': [monde['membre'].identifiant_mbr]}).status_code == 405


# ---------------------------------------------------------------- périmètre, plafond, doublons

def test_F27_inconnu_et_mal_forme_meme_404(client, monde):
    client.force_login(monde['compte'])
    ok = monde['membre'].identifiant_mbr
    reponses = [_apercu(client, [ok, x]) for x in ('MBR9999999', 'n-importe-quoi', 'MBR0')]
    assert {r.status_code for r in reponses} == {404}
    assert len({re.sub(rb'[A-Za-z0-9]{32,64}', b'X', r.content) for r in reponses}) == 1  # jeton CSRF mis à part


def test_F27_perimetre_applique_par_membres_du_perimetre(monde, monkeypatch):
    j = monde
    monkeypatch.setattr(cartes, 'membres_du_perimetre', lambda user: Membre.objects.filter(pk=j['membre'].pk))
    with pytest.raises(Http404):
        cartes.preparer(j['comptes']['PR'], [j['hors'].identifiant_mbr])
    with pytest.raises(Http404):
        cartes.preparer(j['comptes']['PR'], [j['membre'].identifiant_mbr, j['hors'].identifiant_mbr])
    assert len(cartes.preparer(j['comptes']['PR'], [j['membre'].identifiant_mbr])) == 1


def test_F27_plafond_huit_et_neuf_refuse(client, monde):
    client.force_login(monde['compte'])
    ids = [m.identifiant_mbr for m in _membres(monde, 9)]
    assert _apercu(client, ids[:8]).status_code == 200
    assert _apercu(client, ids).status_code == 400


def test_F27_doublon_et_vide_refuses(client, monde):
    client.force_login(monde['compte'])
    mbr = monde['membre'].identifiant_mbr
    assert _apercu(client, [mbr, mbr]).status_code == 400
    assert client.get(reverse('cartes-apercu')).status_code == 400


# ---------------------------------------------------------------- éligibilité

def test_F27_membre_non_actif_refuse_avec_motif(client, monde):
    client.force_login(monde['compte'])
    membre = _membres(monde, 1)[0]
    forcer_etat(membre, 'valide_antenne')
    reponse = _apercu(client, [membre.identifiant_mbr])
    html = reponse.content.decode()
    assert reponse.status_code == 400 and 'introuvables ou indisponibles' in html
    assert membre.identifiant_mbr not in html  # le motif détaillé et l'identifiant ne sont plus exposés


def test_F27_conditions_a_venir_sont_des_points_d_extension():
    assert cartes.CONDITIONS == (cartes.condition_actif,)
    assert cartes.CONDITIONS_A_VENIR == (cartes.condition_identification_valide, cartes.condition_cotisation_payee)


def test_F27_liste_membres_annote_eligibilite(client, monde):
    client.force_login(monde['comptes']['PR'])
    membre = _membres(monde, 1)[0]
    forcer_etat(membre, 'saisi')
    reponse = client.get(reverse('liste-membre'))
    assert reponse.context['avec_cartes'] and reponse.context['cartes_plafond'] == 8
    par_id = {m.pk: m for m in reponse.context['page_obj']}
    assert par_id[membre.pk].carte_delivrable is False and par_id[membre.pk].carte_motif == cartes.MOTIF_NON_ACTIF
    assert par_id[monde['membre'].pk].carte_delivrable is True
    client.force_login(monde['comptes']['VA'])
    assert 'avec_cartes' not in client.get(reverse('liste-membre')).context


# ---------------------------------------------------------------- contenu de la carte, QR

def _carte_de(j, **champs):
    """Carte du membre du jeu après mise à jour de `champs` (membre) ; préparée par le PR."""
    Membre.objects.filter(pk=j['membre'].pk).update(**champs)
    return cartes.preparer(j['comptes']['PR'], [j['membre'].identifiant_mbr])[0]


def test_F27_forme_du_dict(monde):
    j = monde
    membre = j['membre']
    carte = _carte_de(j, qualite='MOTARD ET PROPRIETAIRE', genre='HOMME', fonction='Membre du comité')
    assert set(carte) == {'numero', 'code', 'numero_suite', 'nom', 'qualite', 'fonction', 'antenne', 'asbl', 'province', 'photo', 'qr_svg'}  # plus de logo d'association (2026-11-29)
    assert carte['nom'] == 'Membre Fictif' and carte['numero'] == membre.identifiant_mbr
    assert carte['qualite'] == 'Conducteur et propriétaire' and carte['fonction'] == 'Membre du comité'
    assert carte['asbl'] == 'AF'
    assert carte['antenne'] == 'Antenne A' and carte['province'] == 'Province fictive'
    assert carte['photo'] is None


@pytest.mark.parametrize('qualite, genre, attendu', [
    ('MOTARD', 'HOMME', 'Conducteur'), ('MOTARD', 'FEMME', 'Conductrice'),
    ('PROPRIETAIRE', 'HOMME', 'Propriétaire'), ('PROPRIETAIRE', 'FEMME', 'Propriétaire'),
    ('MOTARD ET PROPRIETAIRE', 'HOMME', 'Conducteur et propriétaire'), ('MOTARD ET PROPRIETAIRE', 'FEMME', 'Conductrice et propriétaire'),
    ('MOTARD', None, 'Conducteur'), ('', 'FEMME', ''),
])
def test_F27_qualite_accordee_au_genre(monde, qualite, genre, attendu):
    assert _carte_de(monde, qualite=qualite, genre=genre)['qualite'] == attendu


def test_F27_fonction_du_membre_ou_vide(monde):
    assert _carte_de(monde, fonction='Associe')['fonction'] == 'Associe'
    assert _carte_de(monde, fonction=None)['fonction'] == ''
    assert _carte_de(monde, fonction='  ')['fonction'] == ''


def _svg(adresse):
    import segno
    return segno.make(adresse, error='m', boost_error=False).svg_inline(border=2, omitsize=True, dark='#121a26')


def test_F27_qr_encode_exactement_l_adresse_du_jeton(monde, settings):
    settings.SITE_PUBLIC_URL = 'https://exemple.test/'
    membre = monde['membre']
    carte = cartes.preparer(monde['comptes']['PR'], [membre.identifiant_mbr])[0]
    assert cartes.adresse_verification(membre) == f'https://exemple.test/v/{membre.jeton_qr}/'
    assert str(carte['qr_svg']) == _svg(f'https://exemple.test/v/{membre.jeton_qr}/')
    for interdit in (membre.pk, membre.identifiant_mbr):  # jamais la clé interne ni l'identifiant
        assert str(carte['qr_svg']) != _svg(f'https://exemple.test/v/{interdit}/')
    assert membre.jeton_qr != membre.identifiant_mbr and membre.jeton_qr != str(membre.pk)


def test_F27_qr_echec_clair_sans_segno(monkeypatch):
    import builtins
    reel = builtins.__import__

    def faux(nom, *a, **k):
        if nom == 'segno':
            raise ImportError
        return reel(nom, *a, **k)
    monkeypatch.setattr(builtins, '__import__', faux)
    with pytest.raises(cartes.QrIndisponible):
        cartes.qr_svg('https://fenamordc.cd/v/x/')


def test_F27_asbl_est_le_sigle_meme_si_le_nom_est_court(monde):
    j = monde
    assert _carte_de(j)['asbl'] == 'AF'
    AssociationMembre.objects.filter(pk=j['association'].pk).update(
        nom='Association des motocyclistes de Kampemba et environs asbl', sigle='AMKE')
    carte = _carte_de(j)
    assert carte['asbl'] == 'AMKE'


@pytest.mark.parametrize('nom, attendu', [
    ('Motards unis', 'Motards unis'),                                         # tient : tel quel
    ('Association des motocyclistes de Kampemba', 'Association des…'),        # mot entier, 22 caractères au plus avec « … »
    ('Fédération des taximen motards', 'Fédération des…'),                    # « Fédération des taximen… » ferait 23
    ('Supercalifragilisticexpialidocious club', 'Supercalifragilistice…'),    # premier mot trop long : coupé
])
def test_F27_asbl_sans_sigle_nom_abrege_a_un_mot_entier(monde, nom, attendu):
    j = monde
    for sigle in ('', None):
        AssociationMembre.objects.filter(pk=j['association'].pk).update(nom=nom, sigle=sigle)
        carte = _carte_de(j)
        assert carte['asbl'] == attendu and len(carte['asbl']) <= 22


def test_F27_sans_association_asbl_vide(monde):
    carte = _carte_de(monde, structure=None)
    assert carte['asbl'] == '' and 'logo_association' not in carte


# ---------------------------------------------------------------- photo et logo privés

def test_F27_photo_et_logo_par_vues_controlees(client, monde):
    j = monde
    membre, association = j['membre'], j['association']
    membre.photo = SimpleUploadedFile('moi.jpg', _jpeg())
    membre.save()
    association.logo = SimpleUploadedFile('logo.jpg', _jpeg())
    association.save()
    carte = cartes.preparer(j['comptes']['PR'], [membre.identifiant_mbr])[0]
    assert carte['photo'] == reverse('fichier', args=['membre', membre.pk, 'photo']) + '?vignette=1'
    assert 'logo_association' not in carte  # décision du 2026-11-29 : plus de logo d'association sur la carte
    assert '/media/' not in carte['photo']
    client.force_login(j['comptes']['PR'])
    for url in (carte['photo'],):
        reponse = client.get(url)
        assert reponse.status_code == 200 and reponse['Content-Type'] == 'image/jpeg' and 'no-store' in reponse['Cache-Control']
    client.logout()
    assert client.get(carte['photo']).status_code == 302
    client.force_login(j['comptes']['ED'])  # hors périmètre
    assert client.get(carte['photo']).status_code == 404


def test_F27_logo_n_ouvre_pas_les_pieces(client, monde):
    j = monde
    j['association'].capture_justice = SimpleUploadedFile('f.jpg', _jpeg())
    j['association'].save()
    client.force_login(j['comptes']['VI'])
    url = reverse('fichier', args=['association', j['association'].pk, 'capture_justice'])
    assert client.get(url).status_code == 403


# ---------------------------------------------------------------- aperçu : en-têtes, journal, pas d'écriture

def test_F27_apercu_en_tetes_contexte_et_journal(client, monde):
    j = monde
    membres = _membres(j, 3)
    ids = [m.identifiant_mbr for m in membres]
    client.force_login(j['comptes']['VN'])
    avant = JournalAction.objects.count()
    reponse = _apercu(client, ids)
    assert reponse.status_code == 200
    assert 'no-store' in reponse['Cache-Control'] and 'private' in reponse['Cache-Control']
    assert reponse['X-Robots-Tag'].startswith('noindex')
    assert reponse.context['nombre'] == 3 and reponse.context['emplacements_libres'] == 5
    assert len(reponse.context['sans_photo']) == 3 and [c['numero'] for c in reponse.context['cartes']] == ids
    lignes = JournalAction.objects.filter(action='impression_cartes')
    assert JournalAction.objects.count() == avant + 1 and lignes.count() == 1
    ligne = lignes.get()
    assert ligne.auteur == j['comptes']['VN'] and ligne.role == 'VN'
    assert ligne.apres == {'mode': 'plusieurs', 'nombre': 3, 'identifiants': ids}
    texte = str(ligne.apres) + ligne.objet_libelle + ligne.motif
    for membre in membres:
        assert membre.nom not in texte and membre.jeton_qr not in texte


def test_F27_refus_ne_journalise_pas(client, monde):
    client.force_login(monde['comptes']['VA'])
    _apercu(client, [monde['membre'].identifiant_mbr])
    client.force_login(monde['compte'])
    _apercu(client, ['MBR9999999'])
    assert not JournalAction.objects.filter(action='impression_cartes').exists()


def test_F27_aucune_ecriture_sur_les_donnees_en_get(client, monde):
    client.force_login(monde['compte'])
    champs = ('pk', 'etat', 'jeton_qr', 'nom', 'mise_a_jour')
    avant = list(Membre.objects.order_by('pk').values(*champs))
    _apercu(client, [monde['membre'].identifiant_mbr])
    assert list(Membre.objects.order_by('pk').values(*champs)) == avant


# ---------------------------------------------------------------- mode « repete » (décision du 2026-11-29) : tests de base du service

def test_F27_mode_repete_huit_copies_et_journal(client, monde):
    j = monde
    ident = j['membre'].identifiant_mbr
    liste = cartes.preparer(j['comptes']['PR'], [ident], 'repete')
    assert len(liste) == 8 and all(c['numero'] == ident for c in liste)
    assert liste[0] is not liste[1]  # copies indépendantes
    client.force_login(j['comptes']['VN'])
    reponse = client.get(reverse('cartes-apercu'), {'mode': 'repete', 'm': [ident]})
    assert reponse.status_code == 200
    assert reponse.context['mode'] == 'repete' and reponse.context['nombre'] == 8 and reponse.context['emplacements_libres'] == 0
    ligne = JournalAction.objects.get(action='impression_cartes')
    assert ligne.apres == {'mode': 'repete', 'nombre': 8, 'identifiants': [ident]}


def test_F27_mode_repete_exige_un_seul_identifiant(monde):
    j = monde
    ids = [m.identifiant_mbr for m in _membres(j, 2)]
    for selection in (ids, [], [ids[0], ids[0]]):
        with pytest.raises(cartes.SelectionInvalide):
            cartes.preparer(j['comptes']['PR'], selection, 'repete')


def test_F27_mode_inconnu_400_et_droits_inchanges(client, monde):
    j = monde
    ident = j['membre'].identifiant_mbr
    client.force_login(j['comptes']['PR'])
    assert client.get(reverse('cartes-apercu'), {'mode': 'tout', 'm': [ident]}).status_code == 400
    assert client.get(reverse('cartes-apercu'), {'mode': 'repete', 'm': ['MBR9999999']}).status_code == 404
    client.force_login(j['comptes']['VP'])
    assert client.get(reverse('cartes-apercu'), {'mode': 'repete', 'm': [ident]}).status_code == 403
    assert not JournalAction.objects.filter(action='impression_cartes').exists()


def test_F27_mode_repete_carte_indisponible_400(client, monde):
    j = monde
    forcer_etat(j['membre'], 'saisi')
    with pytest.raises(cartes.SelectionInvalide):
        cartes.preparer(j['comptes']['PR'], [j['membre'].identifiant_mbr], 'repete')


@pytest.mark.parametrize('numero, attendu', [
    ('KN-E/0000123', ('KN-E', '0000123')),
    ('HK/0000231', ('HK', '0000231')),
    (' KT / 0000001 ', ('KT', '0000001')),
    ('MBR0004127', ('', 'MBR0004127')),     # ancien identifiant (avant F-20) : pas de plaque, numéro entier
    ('/0000123', ('', '/0000123')),         # code absent : pas de plaque
    ('KN-E/', ('', 'KN-E/')),
    ('', ('', '')),
    (None, ('', '')),
])
def test_F27_decouper_numero_pour_la_plaque(numero, attendu):
    """N° en plaque (guide § 8.8) : découpage à l'affichage tant que l'identifiant reste MBR (F-20 à venir)."""
    from coptapp.services.cartes import decouper_numero
    assert decouper_numero(numero) == attendu
