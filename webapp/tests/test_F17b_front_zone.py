"""F-17b : zone des jours fériés (front). Les onglets et la pagination ne doivent pas hériter d'un hx-include parasite ni d'un hx-sync
vers un formulaire absent (#filtres-liste n'existe pas sur cette page : erreur htmx, requête jamais envoyée)."""
import re
from pathlib import Path

import pytest
from django.urls import reverse

from compte.models import Compte, Nomination

RACINE = Path(__file__).resolve().parent.parent


@pytest.fixture
def monde(db):
    vn = Compte.objects.create_user('vn-front', 'vn-front@example.invalid', 'mdp-test-123')
    Nomination.objects.create(compte=vn, role='VN')
    return {'vn': vn}


def test_F17b_front_zone_sans_hx_sync_vers_filtres_liste_et_sans_inclusion_heritee(client, monde):
    client.force_login(monde['vn'])
    for periode in ('annuels', 'avenir', 'passes'):
        html = client.get(reverse('jours-feries'), {'periode': periode}).content.decode()
        assert 'filtres-liste' not in html
        assert 'hx-sync' not in html
        # le conteneur porte l'inclusion mais ne la transmet pas aux liens internes (sinon periode=passes&periode=avenir)
        zone = re.search(r'<div id="feries-zone"[^>]*>', html).group(0)
        assert 'hx-include="#feries-periode, #feries-page"' in zone and 'hx-disinherit="hx-include"' in zone


def test_F17b_front_onglets_et_pagination_exposent_la_periode_dans_l_adresse(client, monde):
    client.force_login(monde['vn'])
    html = client.get(reverse('jours-feries'), {'periode': 'passes'}, HTTP_HX_REQUEST='true').content.decode()
    assert 'periode=passes' in html and 'periode=avenir' in html
    assert 'id="feries-zone"' not in html  # fragment : seulement le contenu de la zone


def test_pagination_ne_pose_hx_sync_que_si_l_appelant_le_demande():
    gabarit = (RACINE / 'templates/components/_pagination.html').read_text(encoding='utf-8')
    assert 'hx-sync="#filtres-liste' not in gabarit and '{% if sync %}' in gabarit
    for chemin in ('coptapp/templates/coptapp/membres/partials/_liste.html',
                   'coptapp/templates/coptapp/communiques/partials/_liste.html',
                   'virtrine/templates/virtrine/partials/_messages_liste.html'):
        assert 'sync="#filtres-liste:replace"' in (RACINE / chemin).read_text(encoding='utf-8')
    # toute page qui passe sync doit réellement contenir ce formulaire
    for page in ('app/membre-list.html', 'app/list-message.html', 'app/contact.html'):
        assert 'id="filtres-liste"' in (RACINE / 'coptapp/templates' / page).read_text(encoding='utf-8')


def test_F17b_front_modale_ajout_coche_chaque_annee_et_lever_modale(client, monde):
    client.force_login(monde['vn'])
    html = client.get(reverse('jour-ferie-ajouter')).content.decode()
    assert re.search(r'<input type="checkbox" name="annuel"[^>]* checked', html) and 'Chaque année' in html
    # un férié annuel s'affiche « Chaque année » avec l'action « Lever pour l'année N » (modale chargée par HTMX)
    from coptapp.models import JourFerme
    from datetime import date, timedelta
    JourFerme.objects.create(date=date.today() + timedelta(days=10), libelle='Férié fictif annuel', annuel=True)
    zone = client.get(reverse('jours-feries'), {'periode': 'annuels'}).content.decode()
    assert 'Férié fictif annuel' in zone and 'Chaque année' in zone and 'Lever pour' in zone
    ferie = JourFerme.objects.get(libelle='Férié fictif annuel')
    modale = client.get(reverse('jour-ferie-lever', args=[ferie.pk]), HTTP_HX_REQUEST='true').content.decode()
    assert 'name="annee"' in modale and 'Lever pour cette année' in modale
