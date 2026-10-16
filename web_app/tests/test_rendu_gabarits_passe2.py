"""Rendu des gabarits de la seconde passe (docs/test-parcours-demo.md : D9, D12, D14, D15, type d'engin, publication d'articles)."""
from django.urls import reverse

from coptapp.models import Moto
from tests.test_F02_droits_roles import acteurs_roles, monde  # noqa: F401
from tests.test_plan_url import hachage_rapide, jeu  # noqa: F401


def test_formulaire_engin_propose_le_type(client, monde):
    client.force_login(monde['compte'])
    r = client.get(reverse('add-moto', args=[monde['membre'].pk]), HTTP_HX_REQUEST='true')
    html = r.content.decode()
    assert 'name="type_engin"' in html and 'value="tricycle"' in html and 'Tricycle (trois roues)' in html and 'Moto (deux roues)' in html
    assert 'value="moto" selected' in html


def test_formulaire_engin_preselectionne_le_tricycle(client, monde):
    client.force_login(monde['compte'])
    engin = Moto.objects.filter(proprietaire=monde['membre']).first() or Moto.objects.create(proprietaire=monde['membre'], num_chassie='CH-R1', type_engin='tricycle')
    Moto.objects.filter(pk=engin.pk).update(type_engin='tricycle')
    r = client.get(reverse('edit-moto', args=[engin.pk]), HTTP_HX_REQUEST='true')
    assert 'value="tricycle" selected' in r.content.decode()


def test_ecran_contenu_du_site_publier_et_retirer(client, monde, acteurs_roles):
    client.force_login(acteurs_roles['ED'])
    article = monde['article']
    url = reverse('publier-article', args=[article.pk])
    html = client.get(reverse('site')).content.decode()
    assert f'action="{url}"' in html and 'name="action"' in html and 'value="publier"' in html
    article.statut = 'publie'
    article.save()
    html = client.get(reverse('site')).content.decode()
    assert 'value="depublier"' in html and 'Retirer' in html


def test_formulaire_article_a_tous_les_champs(client, monde, acteurs_roles):
    client.force_login(acteurs_roles['ED'])
    html = client.get(reverse('article', args=[monde['article'].pk]), HTTP_HX_REQUEST='true').content.decode()
    for nom in ('titre', 'description', 'resume', 'type', 'lien_video', 'image', 'statut'):
        assert f'name="{nom}"' in html, nom
    assert 'value="communique"' in html and 'value="publie"' in html


def test_liste_associations_affiche_l_antenne_et_la_fiche_ne_dit_pas_mon_association(client, monde):
    client.force_login(monde['compte'])
    html = client.get(reverse('str-list')).content.decode()
    assert reverse('structure-admin', args=[monde['association'].pk]) in html
    fiche = client.get(reverse('structure-admin', args=[monde['association'].pk])).content.decode()
    assert 'Mon association' not in fiche


def test_repli_page_complete_des_modales_hors_htmx(client, monde):
    client.force_login(monde['compte'])
    html = client.get(reverse('add-engin-choix')).content.decode()
    assert '<!DOCTYPE html>' in html and 'class="feuille' in html and 'css/app.css' in html
    fragment = client.get(reverse('add-engin-choix'), HTTP_HX_REQUEST='true').content.decode()
    assert '<!DOCTYPE html>' not in fragment and 'class="feuille' in fragment


def test_select_du_formulaire_membre_en_minuscules_lisibles(client, monde):
    client.force_login(monde['compte'])
    r = client.get(reverse('add-membre', args=[monde['association'].pk]), HTTP_HX_REQUEST='true')
    html = r.content.decode()
    assert '>Motard et proprietaire</option>' in html and 'value="MOTARD ET PROPRIETAIRE"' in html
    assert '>COMITE NATIONAL<' not in html
