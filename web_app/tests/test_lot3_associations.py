"""Lot 3 (site public), B1 : circuit d'une association membre (F-12, F-13, F-18), pièces de l'art. 9, slug, état des associations existantes,
repli des notifications, mobapp et statistiques publiques. Données fictives uniquement."""
import io

import pytest
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from PIL import Image

from compte.models import Compte, JournalAction, Nomination
from coptapp.models import Antenne, AssociationMembre, Notification, Province
from coptapp.services import associations as svc
from coptapp.services.statistiques_publiques import statistiques_publiques

PDF = b'%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n'


@pytest.fixture(autouse=True)
def stockage_temporaire(settings, tmp_path):
    settings.PRIVATE_MEDIA_ROOT = tmp_path / 'prive'
    settings.MEDIA_ROOT = tmp_path / 'media'
    settings.PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']


def pdf(nom='x.pdf', contenu=PDF):
    return SimpleUploadedFile(nom, contenu, content_type='application/pdf')


def png(nom='x.png'):
    tampon = io.BytesIO()
    Image.new('RGB', (20, 20), 'red').save(tampon, 'PNG')
    return SimpleUploadedFile(nom, tampon.getvalue(), content_type='image/png')


def compte(nom, role=None, **perimetre):
    c = Compte.objects.create_user(nom, f'{nom}@example.invalid', 'mdp-test-123')
    if role:
        Nomination.objects.create(compte=c, role=role, **perimetre)
    return c


@pytest.fixture
def monde(db):
    p1 = Province.objects.create(nom='Province Un', sigle='P1', code='PU')
    p2 = Province.objects.create(nom='Province Deux', sigle='P2', code='PD')
    a1 = Antenne.objects.create(nom='Antenne 1', coordination=p1)
    a2 = Antenne.objects.create(nom='Antenne 2', coordination=p2)
    asso = AssociationMembre.objects.create(nom='Association Fictive', sigle='AFI', province=p1, antenne=a1,
                                            adresse_siege='Avenue fictive 1', num_justice='F92-1')
    return {
        'p1': p1, 'p2': p2, 'a1': a1, 'a2': a2, 'asso': asso,
        'va': compte('va1', 'VA', antenne=a1), 'va2': compte('va2', 'VA', antenne=a2),
        'vp': compte('vp1', 'VP', coordination=p1), 'vp2': compte('vp2', 'VP', coordination=p2),
        'vn': compte('vn1', 'VN'), 'pr': compte('pr1', 'PR'), 'vi': compte('vi1', 'VI'),
        'su': Compte.objects.create_superuser('su1', 'su1@example.invalid', 'mdp-test-123'),
    }


def avec_pieces(m, cocher=True):
    """Association complète : trois fichiers, adresse, et (par défaut) les quatre cases cochées par un VP."""
    svc.enregistrer_pieces(m['va'], m['asso'], {'piece_statuts': pdf(), 'piece_agrement': png(), 'piece_paiement': pdf()})
    m['asso'].refresh_from_db()
    if cocher:
        svc.cocher_pieces(m['vp'], m['asso'], {c: True for c in svc.PIECES})
        m['asso'].refresh_from_db()
    return m['asso']


def journal(asso, action):
    return JournalAction.objects.filter(objet_type=ContentType.objects.get_for_model(AssociationMembre), objet_id=asso.pk, action=action)


# ---------------------------------------------------------------- modèle : slug, défauts, référence

def test_F13_defauts_d_une_nouvelle_association(monde):
    a = monde['asso']
    assert a.etat == 'saisi' and a.statut_charte == 'active' and a.origine == 'interne' and a.qualite == ''
    assert a.slug == 'afi' and a.reference_suivi is None and a.charte_acceptee_le is None


def test_F13_slug_unique_et_stable(monde):
    b = AssociationMembre.objects.create(nom='Autre', sigle='AFI')
    c = AssociationMembre.objects.create(nom='Sans sigle')
    assert b.slug == 'afi-2' and c.slug == 'sans-sigle'
    b.sigle = 'AUTRE'
    b.save()
    assert b.slug == 'afi-2'  # stable : jamais recalculé
    with pytest.raises(IntegrityError), transaction.atomic():
        AssociationMembre.objects.filter(pk=c.pk).update(slug='afi')


def test_F13_reference_de_suivi_aleatoire_pour_une_demande_du_site(monde):
    refs = {AssociationMembre.objects.create(nom=f'Site {i}', origine='site').reference_suivi for i in range(30)}
    assert len(refs) == 30 and all(r.startswith('ADH-') and len(r) == 14 for r in refs)
    assert not any(c in r[4:] for r in refs for c in '01OI')


def test_F13_actives_exige_etat_actif_et_statut_charte_active(monde):
    a = monde['asso']
    assert not AssociationMembre.objects.actives().exists()
    AssociationMembre.objects.filter(pk=a.pk).update(etat='actif')
    assert AssociationMembre.objects.actives().count() == 1
    for statut in ('suspendue', 'demissionnaire', 'exclue', 'dissoute'):
        AssociationMembre.objects.filter(pk=a.pk).update(statut_charte=statut)
        assert not AssociationMembre.objects.actives().exists()


# ---------------------------------------------------------------- droits

@pytest.mark.parametrize('profil, attendu', [
    ('va', {'peut_enregistrer': True, 'peut_valider': False, 'peut_qualifier': False, 'peut_supprimer': False}),
    ('vp', {'peut_enregistrer': True, 'peut_valider': True, 'peut_qualifier': False, 'peut_supprimer': False}),
    ('vn', {'peut_enregistrer': True, 'peut_valider': False, 'peut_qualifier': True, 'peut_supprimer': False}),
    ('pr', {'peut_enregistrer': True, 'peut_valider': True, 'peut_qualifier': True, 'peut_supprimer': True}),
    ('su', {'peut_enregistrer': True, 'peut_valider': True, 'peut_qualifier': True, 'peut_supprimer': True}),
    ('vi', {'peut_enregistrer': False, 'peut_valider': False, 'peut_qualifier': False, 'peut_supprimer': False}),
    ('va2', {'peut_enregistrer': False, 'peut_valider': False, 'peut_qualifier': False, 'peut_supprimer': False}),  # autre antenne
    ('vp2', {'peut_enregistrer': False, 'peut_valider': False, 'peut_qualifier': False, 'peut_supprimer': False}),  # autre coordination
])
def test_F13_droits_selon_role_et_perimetre_a_l_etat_saisi(monde, profil, attendu):
    d = svc.droits_association(monde[profil], monde['asso'])
    assert {k: d[k] for k in attendu} == attendu


def test_F13_le_validateur_d_antenne_ne_valide_jamais_meme_une_demande_du_site(monde):
    a = monde['asso']
    AssociationMembre.objects.filter(pk=a.pk).update(origine='site')
    a.refresh_from_db()
    avec_pieces(monde)
    with pytest.raises(PermissionDenied):
        svc.valider(monde['va'], a)
    with pytest.raises(PermissionDenied):
        svc.renvoyer(monde['va'], a, 'motif')
    a.refresh_from_db()
    assert a.etat == 'saisi'


def test_F13_le_vn_ne_valide_pas_l_etape_de_la_coordination(monde):
    avec_pieces(monde)
    with pytest.raises(PermissionDenied):
        svc.valider(monde['vn'], monde['asso'])


# ---------------------------------------------------------------- pièces et cases

def test_F13_une_piece_manquante_bloque_la_validation(monde):
    a = monde['asso']
    with pytest.raises(svc.PiecesManquantes) as erreur:
        svc.valider(monde['vp'], a)
    assert set(erreur.value.manquantes) == {'statuts', 'agrement', 'adresse', 'paiement'}
    a.refresh_from_db()
    assert a.etat == 'saisi' and not journal(a, 'validation').exists()


def test_F13_une_piece_presente_mais_non_cochee_bloque(monde):
    a = avec_pieces(monde, cocher=False)
    with pytest.raises(svc.PiecesManquantes):
        svc.valider(monde['vp'], a)
    svc.cocher_pieces(monde['vp'], a, {'statuts': True, 'agrement': True, 'adresse': True})
    a.refresh_from_db()
    assert svc.pieces_manquantes(a) == ['paiement']


def test_F13_on_ne_coche_pas_une_piece_absente(monde):
    with pytest.raises(ValidationError):
        svc.cocher_pieces(monde['vp'], monde['asso'], {'agrement': True})
    with pytest.raises(ValueError):
        svc.cocher_pieces(monde['vp'], monde['asso'], {'inconnue': True})


def test_F13_seul_le_validateur_de_l_etape_coche(monde):
    avec_pieces(monde, cocher=False)
    for profil in ('va', 'vn', 'vi', 'va2'):
        with pytest.raises(PermissionDenied):
            svc.cocher_pieces(monde[profil], monde['asso'], {'statuts': True})


def test_F13_remplacer_une_piece_decoche_sa_verification(monde):
    a = avec_pieces(monde)
    assert svc.pieces_manquantes(a) == []
    svc.enregistrer_pieces(monde['va'], a, {'piece_statuts': pdf('nouveau.pdf')})
    a.refresh_from_db()
    assert not a.verif_statuts and a.verif_agrement and svc.pieces_manquantes(a) == ['statuts']


def test_F13_les_anciens_champs_comptent_comme_pieces(monde):
    a = monde['asso']
    AssociationMembre.objects.filter(pk=a.pk).update(capture_justice='F92/ancien.png', preuve_de_paiement='frais/ancien.png')
    a.refresh_from_db()
    manquantes = svc.pieces_manquantes(a)
    assert set(manquantes) == {'statuts', 'agrement', 'adresse', 'paiement'}  # présentes mais non cochées
    AssociationMembre.objects.filter(pk=a.pk).update(verif_statuts=True, verif_paiement=True)
    a.refresh_from_db()
    assert set(svc.pieces_manquantes(a)) == {'agrement', 'adresse'}


def test_F13_type_reel_et_taille_des_pieces(monde, settings):
    a = monde['asso']
    with pytest.raises(ValidationError):  # un HTML renommé en PDF
        svc.enregistrer_pieces(monde['va'], a, {'piece_statuts': pdf('faux.pdf', b'<html><script>alert(1)</script></html>')})
    with pytest.raises(ValidationError):  # un PDF avec script
        svc.enregistrer_pieces(monde['va'], a, {'piece_statuts': pdf('actif.pdf', b'%PDF-1.4\n/JavaScript (x)\n%%EOF\n')})
    gros_ok = pdf('gros.pdf', PDF[:-6] + b'0' * (4 * 1024 * 1024) + b'\n%%EOF\n')
    svc.enregistrer_pieces(monde['va'], a, {'piece_statuts': gros_ok})  # 4 Mo : accepté (plafond 5 Mo, pas 3)
    trop = pdf('trop.pdf', PDF[:-6] + b'0' * (5 * 1024 * 1024 + 10) + b'\n%%EOF\n')
    with pytest.raises(ValidationError):
        svc.enregistrer_pieces(monde['va'], a, {'piece_agrement': trop})
    a.refresh_from_db()
    assert not a.piece_agrement and a.piece_statuts


def test_F13_total_des_pieces_limite_a_12_mo(monde):
    a = monde['asso']
    lourd = lambda nom: pdf(nom, PDF[:-6] + b'0' * (int(4.5 * 1024 * 1024)) + b'\n%%EOF\n')
    svc.enregistrer_pieces(monde['va'], a, {'piece_statuts': lourd('a.pdf'), 'piece_agrement': lourd('b.pdf')})  # 9 Mo
    with pytest.raises(ValidationError):
        svc.enregistrer_pieces(monde['va'], a, {'piece_paiement': lourd('c.pdf')})  # 13,5 Mo
    a.refresh_from_db()
    assert not a.piece_paiement
    svc.enregistrer_pieces(monde['va'], a, {'piece_paiement': pdf('petit.pdf')})  # 9 Mo + petit : accepté


def test_F13_remplacement_ne_compte_pas_l_ancien_fichier_dans_le_total(monde):
    a = monde['asso']
    lourd = lambda nom: pdf(nom, PDF[:-6] + b'0' * (int(4.5 * 1024 * 1024)) + b'\n%%EOF\n')
    svc.enregistrer_pieces(monde['va'], a, {'piece_statuts': lourd('a.pdf'), 'piece_agrement': lourd('b.pdf')})
    svc.enregistrer_pieces(monde['va'], a, {'piece_statuts': lourd('c.pdf')})  # remplace : 9 Mo restent


def test_F13_les_pieces_ne_sortent_pas_de_la_liste_noire_du_journal(monde):
    a = avec_pieces(monde)
    for ligne in JournalAction.objects.filter(objet_id=a.pk):
        texte = str((ligne.avant, ligne.apres))
        assert '.pdf' not in texte and '.png' not in texte and 'association/' not in texte


# ---------------------------------------------------------------- transitions

def test_F13_circuit_vp_puis_vn_avec_journal_a_chaque_etape(monde):
    a = avec_pieces(monde)
    assert svc.valider(monde['vp'], a) == ['valide_province']
    a.refresh_from_db()
    assert a.etat == 'valide_province'
    with pytest.raises(PermissionDenied):
        svc.valider(monde['vp'], a)  # l'étape finale n'est pas la sienne
    assert svc.valider(monde['vn'], a) == ['actif']
    a.refresh_from_db()
    assert a.etat == 'actif'
    lignes = list(journal(a, 'validation').order_by('id'))
    assert [(l.avant['etat'], l.apres['etat']) for l in lignes] == [('saisi', 'valide_province'), ('valide_province', 'actif')]
    assert lignes[0].role == 'VP' and lignes[1].role == 'VN' and lignes[0].auteur_id == monde['vp'].pk


@pytest.mark.parametrize('profil', ['pr', 'su'])
def test_F13_pr_et_su_enchainent_les_deux_etapes(monde, profil):
    a = avec_pieces(monde)
    assert svc.valider(monde[profil], a) == ['valide_province', 'actif']
    a.refresh_from_db()
    assert a.etat == 'actif' and journal(a, 'validation').count() == 2
    assert svc.valider(monde[profil], a) == []  # idempotent


def test_F13_valider_hors_perimetre_refuse(monde):
    avec_pieces(monde)
    with pytest.raises(PermissionDenied):
        svc.valider(monde['vp2'], monde['asso'])


def test_F13_renvoi_recule_d_un_cran_avec_motif_et_notifie(monde):
    a = avec_pieces(monde)
    assert svc.renvoyer(monde['vp'], a, '  ') == 'motif_requis'
    assert svc.renvoyer(monde['vp'], a, 'x' * 501) == 'motif_trop_long'
    assert svc.renvoyer(monde['vp'], a, 'Statuts illisibles') == 'renvoye'
    a.refresh_from_db()
    assert a.etat == 'renvoye' and a.motif_renvoi == 'Statuts illisibles'
    ligne = journal(a, 'renvoi').get()
    assert ligne.motif == 'Statuts illisibles' and ligne.avant == {'etat': 'saisi'} and ligne.apres == {'etat': 'renvoye'}
    assert Notification.objects.filter(user=monde['va'], description='Statuts illisibles').exists()
    with pytest.raises(svc.EtatIncoherent):
        svc.renvoyer(monde['vp'], a, 'encore')
    assert svc.valider(monde['vp'], a) == []  # renvoyée : rien à valider tant qu'elle n'est pas corrigée


def test_F13_renvoi_du_vn_retourne_a_la_coordination_puis_soumission(monde):
    a = avec_pieces(monde)
    svc.valider(monde['vp'], a)
    a.refresh_from_db()
    assert svc.renvoyer(monde['vn'], a, 'Agrément à refaire') == 'renvoye'
    a.refresh_from_db()
    assert a.etat == 'saisi'
    assert Notification.objects.filter(user=monde['vp'], description='Agrément à refaire').exists()
    assert not Notification.objects.filter(user=monde['va']).exists()
    # saisi -> renvoye par le VP, puis correction par le VA et remise dans le circuit
    svc.renvoyer(monde['vp'], a, 'Adresse incomplète')
    a.refresh_from_db()
    with pytest.raises(PermissionDenied):
        svc.soumettre(monde['vi'], a)
    svc.soumettre(monde['va'], a)
    a.refresh_from_db()
    assert a.etat == 'saisi' and a.motif_renvoi == ''
    with pytest.raises(svc.EtatIncoherent):
        svc.soumettre(monde['va'], a)


def test_F13_valider_efface_le_motif_de_renvoi(monde):
    a = avec_pieces(monde)
    svc.renvoyer(monde['vp'], a, 'Motif')
    svc.soumettre(monde['va'], a)
    a.refresh_from_db()
    assert a.etat == 'saisi'
    AssociationMembre.objects.filter(pk=a.pk).update(motif_renvoi='ancien')
    svc.valider(monde['vp'], a)
    a.refresh_from_db()
    assert a.motif_renvoi == ''


def test_F13_suppression_logique_reservee_a_pr_et_su_avec_motif(monde):
    a = monde['asso']
    for profil in ('va', 'vp', 'vn', 'vi'):
        with pytest.raises(PermissionDenied):
            svc.supprimer(monde[profil], a, 'doublon')
    with pytest.raises(ValueError):
        svc.supprimer(monde['pr'], a, '  ')
    svc.supprimer(monde['pr'], a, 'Doublon')
    a.refresh_from_db()
    assert a.etat == 'supprime' and a.etat_precedent == 'saisi' and AssociationMembre.objects.filter(pk=a.pk).exists()
    ligne = journal(a, 'suppression').get()
    assert ligne.motif == 'Doublon' and ligne.avant == {'etat': 'saisi'} and ligne.apres == {'etat': 'supprime'}
    with pytest.raises(svc.EtatIncoherent):
        svc.supprimer(monde['pr'], a, 'encore')
    assert svc.valider(monde['su'], a) == []


def test_F13_qualite_art_8_cinq_valeurs_et_droits(monde):
    a = monde['asso']
    for q in ('fondateur', 'cofondateur', 'effectif', 'sympathisant', 'honneur'):
        svc.definir_qualite(monde['vn'], a, q)
        a.refresh_from_db()
        assert a.qualite == q
    with pytest.raises(ValueError):
        svc.definir_qualite(monde['vn'], a, 'membre_de_droit')
    for profil in ('va', 'vp', 'vi'):
        with pytest.raises(PermissionDenied):
            svc.definir_qualite(monde[profil], a, 'effectif')
    assert journal(a, 'modification').filter(apres__qualite='honneur').exists()


def test_F13_comptes_a_notifier_et_repli_sur_le_vp(monde):
    a = monde['asso']
    assert svc.comptes_a_notifier(a, 'antenne') == [monde['va'].pk]
    Nomination.objects.filter(compte=monde['va']).update(active=False)
    assert svc.comptes_a_notifier(a, 'antenne') == [monde['vp'].pk]  # repli : aucun VA actif
    assert svc.comptes_a_notifier(a, 'national') == [monde['vn'].pk]
    sans_antenne = AssociationMembre.objects.create(nom='Sans antenne', province=monde['p1'])
    assert svc.comptes_a_notifier(sans_antenne, 'antenne') == [monde['vp'].pk]


# ---------------------------------------------------------------- données existantes, mobapp, statistiques

def test_F13_statistiques_et_mobapp_ne_comptent_que_les_associations_actives(monde):
    a = monde['asso']
    ligne = lambda: next(c for c in statistiques_publiques()['coordinations'] if c['code'] == 'PU')['associations']
    assert ligne() == 0
    AssociationMembre.objects.filter(pk=a.pk).update(etat='actif')
    assert ligne() == 1
    AssociationMembre.objects.filter(pk=a.pk).update(statut_charte='suspendue')
    assert ligne() == 0


def test_F13_mobapp_ne_propose_que_les_associations_actives(monde):
    from coptapp.models import Membre
    from mobapp.views import _choix_du_membre
    m = Membre.objects.create(nom='Mob', province=monde['p1'])
    assert not _choix_du_membre(m)[0].exists()
    AssociationMembre.objects.filter(pk=monde['asso'].pk).update(etat='actif')
    assert list(_choix_du_membre(m)[0]) == [monde['asso']]
    AssociationMembre.objects.filter(pk=monde['asso'].pk).update(etat='supprime')
    assert not _choix_du_membre(m)[0].exists()
