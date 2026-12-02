"""Boutons « Ajouter un membre » (liste des membres) et « Ajouter un engin » (liste des engins) : présence selon les droits,
modales de choix (GET seulement), enchaînement vers add-membre et add-moto."""
import pytest
from django.urls import reverse

from compte.models import Compte
from coptapp.models import AssociationMembre, Membre
from tests.test_plan_url import hachage_rapide, jeu  # noqa: F401


@pytest.fixture
def comptes(jeu):
    c = {
        'su': jeu['compte'],
        'at': Compte.objects.create_user('agent', password='x', privilege1=True),   # agent : crée des membres
        'vi': Compte.objects.create_user('visiteur', password='x', privilege4=True),  # lecture seule
        'nu': Compte.objects.create_user('nu', password='x'),
    }
    jeu['association'].users.add(c['at'])
    return c


def _page(client, compte, nom):
    client.force_login(compte)
    r = client.get(reverse(nom))
    assert r.status_code == 200
    return r.content.decode()


def test_F28_su_voit_le_bouton_ajouter_un_membre_vers_le_formulaire_fenamo(client, comptes):
    html = _page(client, comptes['su'], 'liste-membre')
    assert 'Ajouter un membre' in html and f'hx-get="{reverse("add-fenamo-membre")}"' in html


def test_F28_agent_d_une_association_voit_le_bouton_vers_son_association(client, comptes, jeu):
    html = _page(client, comptes['at'], 'liste-membre')
    assert f'hx-get="{reverse("add-membre", kwargs={"id": jeu["association"].id})}"' in html or reverse('add-membre-choix') in html


def test_F28_visiteur_lecture_seule_n_a_aucun_bouton_d_ajout(client, comptes):
    for nom in ('liste-membre', 'engin-liste'):
        html = _page(client, comptes['vi'], nom)
        assert 'Ajouter un membre' not in html and 'Ajouter un engin' not in html, nom


def test_F28_su_voit_le_bouton_ajouter_un_engin(client, comptes):
    html = _page(client, comptes['su'], 'engin-liste')
    assert 'Ajouter un engin' in html and f'hx-get="{reverse("add-engin-choix")}"' in html


def test_F28_choix_membre_liste_les_membres_et_enchaine_vers_add_moto(client, comptes, jeu):
    client.force_login(comptes['su'])
    r = client.get(reverse('add-engin-choix'), HTTP_HX_REQUEST='true')
    html = r.content.decode()
    assert r.status_code == 200 and 'Membre Fictif' in html and reverse('add-moto', kwargs={'id': jeu['membre'].id}) in html


def test_F28_recherche_du_choix_membre_ne_rend_que_les_resultats(client, comptes, jeu):
    client.force_login(comptes['su'])
    r = client.get(reverse('add-engin-choix'), {'q': 'fictif'}, HTTP_HX_REQUEST='true', HTTP_HX_TARGET='choix-engin-resultats')
    html = r.content.decode()
    assert 'Membre Fictif' in html and 'feuille-tete' not in html
    r = client.get(reverse('add-engin-choix'), {'q': 'zzzz'}, HTTP_HX_REQUEST='true', HTTP_HX_TARGET='choix-engin-resultats')
    assert 'Aucun membre trouvé' in r.content.decode()


def test_F28_sans_membre_message_ajoutez_d_abord_un_membre(client, comptes, jeu):
    Membre.objects.update(etat='supprime')
    client.force_login(comptes['su'])
    r = client.get(reverse('add-engin-choix'), HTTP_HX_REQUEST='true')
    assert 'Ajoutez d' in r.content.decode() and 'abord un membre' in r.content.decode()


def test_F28_choix_membre_refuse_sans_droit_et_hors_perimetre(client, comptes, jeu):
    for cle in ('vi', 'nu'):
        client.force_login(comptes[cle])
        assert client.get(reverse('add-engin-choix')).status_code == 403, cle
    autre = AssociationMembre.objects.create(nom='Autre', sigle='AB', num_justice='F-0009')
    Membre.objects.create(nom='Hors perimetre', structure=autre)
    client.force_login(comptes['at'])
    r = client.get(reverse('add-engin-choix'), {'q': 'Hors'}, HTTP_HX_REQUEST='true', HTTP_HX_TARGET='choix-engin-resultats')
    assert 'Hors perimetre' not in r.content.decode()


def test_F28_modales_de_choix_en_get_seulement(client, comptes):
    client.force_login(comptes['su'])
    assert client.post(reverse('add-engin-choix')).status_code == 405
    assert client.post(reverse('add-membre-choix')).status_code == 405


def test_F28_choix_association_pour_un_role_limite_a_plusieurs_associations(client, comptes, jeu, monkeypatch):
    from coptapp.services import ajouts
    autre = AssociationMembre.objects.create(nom='Seconde association', sigle='SA', num_justice='F-0010')
    monkeypatch.setattr(ajouts, 'voit_tout', lambda u: False)
    monkeypatch.setattr(ajouts, 'associations_du_compte', lambda u: AssociationMembre.objects.filter(pk__in=[jeu['association'].pk, autre.pk]))
    client.force_login(comptes['su'])
    assert reverse('add-membre-choix') in _page(client, comptes['su'], 'liste-membre')
    r = client.get(reverse('add-membre-choix'), HTTP_HX_REQUEST='true')
    html = r.content.decode()
    assert r.status_code == 200 and 'Seconde association' in html and reverse('add-membre', kwargs={'id': autre.id}) in html
