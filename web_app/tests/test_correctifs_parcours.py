"""Défauts SERVEUR du parcours de test sur la démo (docs/test-parcours-demo.md) : D2, D3, D4, D6, D7, D8, D9, D10, D11."""
import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from compte.models import JournalAction
from compte.services.droits import droits_menu
from compte.services.perimetre import notifications_du_perimetre
from coptapp.forms import EnginForm
from coptapp.models import AssociationMembre, Membre, Moto, Notification
from coptapp.services import communiques as S
from coptapp.services.adhesion import normaliser_telephone_contact
from tests.test_F02_droits_roles import acteurs_roles, monde  # noqa: F401
from tests.test_plan_url import hachage_rapide, jeu  # noqa: F401
from virtrine.forms import ConfigForm
from virtrine.models import Article, Config


def _png(nom='x.png'):
    tampon = io.BytesIO()
    Image.new('RGB', (20, 20), (200, 30, 30)).save(tampon, 'PNG')
    return SimpleUploadedFile(nom, tampon.getvalue(), content_type='image/png')


# ---------------------------------------------------------------- D2

def test_D2_formulaire_de_configuration_sans_interrupteur_su():
    champs = set(ConfigForm.base_fields)
    assert not champs & {'donnees_reelles_actif', 'paiement_en_ligne_actif', 'langues_actives'}
    assert ConfigForm._meta.fields is not None and ConfigForm._meta.exclude is None


def test_D2_un_editeur_ne_change_ni_donnees_reelles_ni_paiement(client, monde, acteurs_roles):
    client.force_login(acteurs_roles['ED'])
    r = client.post(reverse('config'), {'nom': 'FENAMO test', 'donnees_reelles_actif': 'on', 'paiement_en_ligne_actif': 'on',
                                        'langues_actives': 'fr,ln'})
    assert r.status_code == 200
    config = Config.instance()
    assert config.nom == 'FENAMO test'  # le reste du formulaire est bien enregistré
    assert config.donnees_reelles_actif is False and config.paiement_en_ligne_actif is False and config.langues_actives == 'fr'
    assert JournalAction.objects.filter(auteur=acteurs_roles['ED']).exists()  # écriture journalisée


def test_D2_les_autres_roles_restent_refuses(client, monde, acteurs_roles):
    for cle in ('PR', 'VN', 'VP', 'VA', 'AT', 'VI'):
        client.force_login(acteurs_roles[cle])
        assert client.post(reverse('config'), {'nom': 'Pirate'}).status_code == 403, cle
    assert Config.instance().nom != 'Pirate'


# ---------------------------------------------------------------- D3

DONNEES_MEMBRE = {'nom': 'Nouveau Membre', 'genre': 'HOMME', 'qualite': 'PROPRIETAIRE', 'titre': 'MR', 'fonction': 'Membre simple',
                  'comite': 'ANTENNE', 'etat_civil': 'Celibataire', 'categorie': 'H', 'date_naissance': '1992-05-06'}


def test_D3_membre_cree_par_un_agent_prend_l_antenne_de_l_association(client, monde, acteurs_roles):
    association = monde['association']
    AssociationMembre.objects.filter(pk=association.pk).update(antenne=monde['antenne_p'], province=monde['P'])
    client.force_login(acteurs_roles['AT'])
    r = client.post(reverse('add-membre', args=[association.pk]), DONNEES_MEMBRE)
    membre = Membre.objects.get(nom='Nouveau Membre')
    assert r.status_code == 302 and membre.antenne_id == monde['antenne_p'].pk
    assert client.get(reverse('membre-view', args=[membre.pk])).status_code == 200  # visible de son auteur
    client.force_login(acteurs_roles['VA'])
    assert client.get(reverse('membre-view', args=[membre.pk])).status_code == 200  # et du validateur d'antenne : le circuit peut démarrer


def test_D3_sans_antenne_d_association_c_est_celle_de_l_auteur(client, monde, acteurs_roles):
    association = monde['association']
    AssociationMembre.objects.filter(pk=association.pk).update(antenne=None, ville=None)
    client.force_login(acteurs_roles['AT'])
    client.post(reverse('add-membre', args=[association.pk]), DONNEES_MEMBRE)
    assert Membre.objects.get(nom='Nouveau Membre').antenne_id == monde['antenne_p'].pk


# ---------------------------------------------------------------- D4

def test_D4_creation_d_article_publie_journalise_et_purge(client, monde, acteurs_roles, monkeypatch):
    purges = []
    monkeypatch.setattr('virtrine.services.contenu.demander_purge', lambda: purges.append(1))
    client.force_login(acteurs_roles['ED'])
    r = client.post(reverse('site'), {'titre': 'Assemblée générale', 'description': '<p>Texte</p>', 'resume': 'Résumé court',
                                      'type': 'communique', 'statut': 'publie', 'image': _png()})
    assert r.status_code == 200
    article = Article.objects.get(titre='Assemblée générale')
    assert article.statut == 'publie' and article.date_publication is not None and article.type == 'communique'
    assert article.resume == 'Résumé court' and article.user == acteurs_roles['ED']
    assert purges  # le cache du site est purgé
    assert JournalAction.objects.filter(auteur=acteurs_roles['ED'], objet_id=article.pk).exists()


def test_D4_publier_et_retirer_par_la_route_dediee(client, monde, acteurs_roles, monkeypatch):
    purges = []
    monkeypatch.setattr('virtrine.services.contenu.demander_purge', lambda: purges.append(1))
    article = monde['article']
    url = reverse('publier-article', args=[article.pk])
    client.force_login(acteurs_roles['ED'])
    assert client.get(url).status_code == 405  # jamais en GET
    assert client.post(url).status_code == 302
    article.refresh_from_db()
    assert article.statut == 'publie' and article.date_publication is not None and len(purges) == 1
    client.post(url, {'action': 'depublier', 'motif': 'Erreur'})
    article.refresh_from_db()
    assert article.statut == 'brouillon' and len(purges) == 2
    assert JournalAction.objects.filter(objet_id=article.pk, motif='Erreur').exists()


def test_D4_super_utilisateur_publie_et_les_autres_roles_sont_refuses(client, monde, acteurs_roles):
    article = monde['article']
    url = reverse('publier-article', args=[article.pk])
    for cle in ('PR', 'VN', 'VP', 'VA', 'AT', 'VI'):
        client.force_login(acteurs_roles[cle])
        assert client.post(url).status_code == 403, cle
    article.refresh_from_db()
    assert article.statut == 'brouillon'
    client.force_login(monde['compte'])
    client.post(url)
    article.refresh_from_db()
    assert article.statut == 'publie'


def test_D4_article_sans_titre_non_publiable_et_type_inconnu_refuse(client, monde, acteurs_roles):
    article = Article.objects.create(user=monde['compte'], titre='')
    client.force_login(acteurs_roles['ED'])
    client.post(reverse('publier-article', args=[article.pk]))
    article.refresh_from_db()
    assert article.statut == 'brouillon'
    r = client.post(reverse('article', args=[monde['article'].pk]), {'titre': 'Titre', 'description': 'x', 'type': 'pirate'})
    assert r.status_code == 400


def test_D4_modification_n_ecrit_pas_le_statut_sans_demande(client, monde, acteurs_roles):
    article = monde['article']
    client.force_login(acteurs_roles['ED'])
    client.post(reverse('article', args=[article.pk]), {'titre': 'Nouveau titre', 'description': 'd', 'statut': 'publie'})
    article.refresh_from_db()
    assert article.titre == 'Nouveau titre' and article.statut == 'publie'
    client.post(reverse('article', args=[article.pk]), {'titre': 'Encore', 'description': 'd'})
    article.refresh_from_db()
    assert article.titre == 'Encore' and article.statut == 'publie'  # statut absent : inchangé


# ---------------------------------------------------------------- D6

def _donnees_association(monde, **plus):
    return {'province': monde['P'].pk, 'type_de_structure': 'PROVINCIALE', 'num_justice': 'F92-777', 'nom': 'Association Nouvelle',
            'nom_responsable': 'Resp', 'sigle': 'ANV', 'adresse': 'Rue 1', 'phone': '+243810000001', 'email': 'a@b.invalid',
            'capture_justice': _png('cj.png'), 'preuve_de_paiement': _png('pp.png'), **plus}


def test_D6_matrice_associations_creer_et_modifier(monde, acteurs_roles):
    for cle, creer, modifier in (('PR', True, True), ('VN', True, True), ('VP', False, True), ('VA', True, False),
                                 ('AT', False, False), ('VI', False, False), ('ED', False, False)):
        menu = droits_menu(acteurs_roles[cle])
        assert (menu['peut_creer_association'], menu['peut_modifier_association']) == (creer, modifier), cle
    su = droits_menu(monde['compte'])
    assert su['peut_creer_association'] and su['peut_modifier_association']


def test_D6_vp_modifie_une_association_de_sa_coordination_seulement(client, monde, acteurs_roles):
    association = monde['association']
    AssociationMembre.objects.filter(pk=association.pk).update(province=monde['P'], antenne=monde['antenne_p'])
    client.force_login(acteurs_roles['VP'])
    assert client.get(reverse('edit-structure', args=[association.pk])).status_code == 200
    autre = AssociationMembre.objects.create(nom='Autre coordination', sigle='AQ', province=monde['Q'], antenne=monde['antenne_q'],
                                             num_justice='Q-1', type_de_structure='ASBL', etat='actif')
    assert client.get(reverse('edit-structure', args=[autre.pk])).status_code == 404  # hors de son périmètre
    assert client.get(reverse('add-structure')).status_code == 403  # VP : « V1, modifier », pas de création


def test_D6_va_cree_dans_son_antenne_sans_modifier(client, monde, acteurs_roles):
    client.force_login(acteurs_roles['VA'])
    assert client.get(reverse('add-structure')).status_code == 200
    r = client.post(reverse('add-structure'), _donnees_association(monde))
    association = AssociationMembre.objects.get(num_justice='F92-777')
    assert r.status_code == 302 and r['Location'] == reverse('structure-admin', args=[association.pk])
    assert association.antenne_id == monde['antenne_p'].pk and association.etat == 'saisi'  # il ne valide pas
    assert client.get(reverse('edit-structure', args=[association.pk])).status_code == 403
    r = client.post(reverse('add-structure'), _donnees_association(monde, province=monde['Q'].pk, num_justice='F92-778'))
    assert r.status_code == 400 and not AssociationMembre.objects.filter(num_justice='F92-778').exists()  # pas hors de sa coordination


def test_D6_at_vi_ed_refuses(client, monde, acteurs_roles):
    for cle in ('AT', 'VI', 'ED'):
        client.force_login(acteurs_roles[cle])
        assert client.get(reverse('add-structure')).status_code == 403, cle
        assert client.get(reverse('edit-structure', args=[monde['association'].pk])).status_code == 403, cle


# ---------------------------------------------------------------- D7

def test_D7_type_engin_du_formulaire():
    base = {'plaque': '', 'marque': '', 'couleur': '', 'chassie': '', 'moteur': ''}
    f = EnginForm({**base, 'type_engin': 'tricycle'})
    assert f.is_valid() and f.cleaned_data['type_engin'] == 'tricycle'
    f = EnginForm(base)  # champ facultatif : absent, la vue retombe sur « moto »
    assert f.is_valid() and f.cleaned_data['type_engin'] == ''
    assert not EnginForm({**base, 'type_engin': 'camion'}).is_valid()


def test_D7_ajout_et_modification_d_un_tricycle(client, monde):
    client.force_login(monde['compte'])
    membre = monde['membre']
    donnees = {'plaque': 'TR1', 'marque': 'Bajaj', 'couleur': 'Rouge', 'chassie': 'CH-TRI-1', 'moteur': 'MO-TRI-1', 'type_engin': 'tricycle'}
    client.post(reverse('add-moto', args=[membre.pk]), donnees)
    engin = Moto.objects.get(num_chassie='CH-TRI-1')
    assert engin.type_engin == 'tricycle'
    client.post(reverse('add-moto', args=[membre.pk]), {**donnees, 'chassie': 'CH-MOTO-2', 'moteur': 'MO-2', 'type_engin': ''})
    assert Moto.objects.get(num_chassie='CH-MOTO-2').type_engin == 'moto'  # défaut
    sans_type = {k: v for k, v in donnees.items() if k != 'type_engin'}
    client.post(reverse('edit-moto', args=[engin.pk]), {**sans_type, 'marque': 'Autre'})
    engin.refresh_from_db()
    assert engin.marque == 'Autre' and engin.type_engin == 'tricycle'  # absent : inchangé
    client.post(reverse('edit-moto', args=[engin.pk]), {**donnees, 'type_engin': 'moto'})
    engin.refresh_from_db()
    assert engin.type_engin == 'moto'
    r = client.post(reverse('add-moto', args=[membre.pk]), {**donnees, 'chassie': 'CH-3', 'moteur': 'MO-3', 'type_engin': 'camion'})
    assert r.status_code == 400 and not Moto.objects.filter(num_chassie='CH-3').exists()


# ---------------------------------------------------------------- D8

def test_D8_le_president_voit_un_communique_une_seule_fois(monde, acteurs_roles):
    S.publier(acteurs_roles['ED'], 'Réunion générale', 'Ce jeudi.')
    assert Notification.objects.filter(titre__startswith='Communiqué : Réunion').count() >= 4  # une ligne par destinataire
    for compte in (acteurs_roles['PR'], monde['compte']):
        vues = notifications_du_perimetre(compte).filter(titre__startswith='Communiqué : Réunion')
        assert vues.count() == 1, compte.username
    # chaque destinataire garde SA copie (état « lu » individuel)
    chez_agent = notifications_du_perimetre(acteurs_roles['AT']).filter(titre__startswith='Communiqué : Réunion')
    assert chez_agent.count() == 1 and chez_agent.get().user == acteurs_roles['AT']


def test_D8_copie_du_president_preferee_et_dossiers_differents_conserves(monde, acteurs_roles):
    pr = acteurs_roles['PR']
    S.publier(acteurs_roles['ED'], 'Avis', 'Texte')
    assert notifications_du_perimetre(pr).get(titre__startswith='Communiqué : Avis').user == pr
    Notification.objects.create(user=monde['agent'], membre=monde['M'], titre="Ajout d'un membre", description='A')
    Notification.objects.create(user=monde['agent'], membre=monde['N'], titre="Ajout d'un membre", description='B')
    assert notifications_du_perimetre(pr).filter(titre="Ajout d'un membre").count() == 2


# ---------------------------------------------------------------- D9

def test_D9_liste_des_associations_charge_l_antenne(client, monde):
    AssociationMembre.objects.filter(pk=monde['association'].pk).update(antenne=monde['antenne_p'])
    client.force_login(monde['compte'])
    structures = client.get(reverse('str-list')).context['structures']
    assert structures and 'antenne' in structures[0]._state.fields_cache
    assert structures[0].antenne.nom == 'Antenne A'


# ---------------------------------------------------------------- D10

@pytest.mark.parametrize('brut, attendu', [
    ('+243 00 000 8001', '+243000008001'), ('+243812345678', '+243812345678'), ('+243 (81) 234-5678', '+243812345678'),
    ('+24381234567', '+24381234567'),  # 8 chiffres : accepté
    ('+243' + '1' * 15, '+243' + '1' * 15),
    ('+243' + '1' * 7, None), ('+243' + '1' * 16, None), ('0812345678', None), ('812345678', None), ('+33612345678', None),
    ('', None), (None, None), ('+243abc12345678', None),
])
def test_D10_telephone_de_contact_de_l_adhesion(brut, attendu):
    assert normaliser_telephone_contact(brut) == attendu


def test_D10_un_numero_accepte_par_le_site_n_est_pas_refuse_par_l_api():
    # Le site envoie « +243 » + 9 chiffres (aucun contrôle du premier chiffre) : toujours dans la plage de l'API.
    for neuf in ('000008001', '812345678', '999999999', '012345678'):
        assert normaliser_telephone_contact('+243' + neuf) is not None


# ---------------------------------------------------------------- D11

@pytest.fixture
def demo_chargee(settings, tmp_path, db):
    settings.DEBUG = True
    settings.MEDIA_ROOT = tmp_path / 'media'
    settings.PRIVATE_MEDIA_ROOT = tmp_path / 'media_prive'
    from django.core.management import call_command
    call_command('charger_donnees_demo', '--associations', '6', '--membres', '20', '--engins', '8', stdout=io.StringIO())


def test_D11_valeurs_de_demo_dans_les_enumerations(demo_chargee):
    from coptapp.forms import MembreForm
    membres = Membre.objects.filter(idf__startswith='DEMO')
    assert membres.exists()
    for champ, liste in (('genre', MembreForm.genre_liste), ('qualite', MembreForm.qualites_liste), ('titre', MembreForm.titre_liste),
                         ('fonction', MembreForm.fonction_liste), ('comite', MembreForm.comite_liste),
                         ('etat_civil', MembreForm.etat_civil_liste), ('categorie', MembreForm.categorie_liste)):
        valeurs = {v for v, _libelle in liste}
        assert set(membres.values_list(champ, flat=True)) <= valeurs, champ
    assert set(AssociationMembre.objects.filter(num_justice__startswith='DEMO').values_list('type_de_structure', flat=True)) == {'PROVINCIALE'}


def test_D11_demandes_d_adhesion_de_demo_avec_pieces(demo_chargee):
    demandes = AssociationMembre.objects.filter(num_justice__startswith='DEMO', origine='site')
    assert demandes.count() == 2
    for demande in demandes:
        assert demande.piece_statuts and demande.piece_agrement and demande.piece_paiement
    assert {d.etat for d in demandes} == {'saisi', 'valide_province'}
    prete = demandes.get(etat='valide_province')
    assert prete.verif_statuts and prete.verif_agrement and prete.verif_adresse and prete.verif_paiement


def test_D11_la_commande_cree_la_table_du_cache_limites(settings, tmp_path, db):
    from django.core.cache import caches
    from django.core.management import call_command
    from django.db import connection
    settings.DEBUG = True
    settings.MEDIA_ROOT = tmp_path / 'media'
    settings.PRIVATE_MEDIA_ROOT = tmp_path / 'media_prive'
    with connection.cursor() as c:
        c.execute('DROP TABLE cache_limites')
    call_command('charger_donnees_demo', '--associations', '2', '--membres', '3', '--engins', '1', stdout=io.StringIO())
    caches['limites'].set('essai', 1, 10)
    assert caches['limites'].get('essai') == 1
