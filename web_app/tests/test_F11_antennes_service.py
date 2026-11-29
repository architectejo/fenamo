"""F-11 (décision du 2026-11-29) : tests de base du service coptapp.services.antennes et de ses vues. Recette complète : testeur."""
import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from compte import roles
from compte.models import Compte, JournalAction, Nomination
from coptapp.models import Antenne, AssociationMembre, Membre, Province
from coptapp.services import antennes as service


def _compte(nom, role, **perimetre):
    compte = Compte.objects.create_user(nom, password='x')
    Nomination.objects.create(compte=compte, role=role, **perimetre)
    return compte


@pytest.fixture
def monde(db):
    coordination = Province.objects.create(nom='Coordination fictive', code='KZ')
    return {
        'coordination': coordination,
        'VN': _compte('vn', roles.VN), 'PR': _compte('pr', roles.PR),
        'VP': _compte('vp', roles.VP, coordination=coordination),
        'SU': Compte.objects.create_superuser('su', 'su@example.invalid', 'x'),
    }


def test_F11_creer_normalise_le_code_et_journalise(monde):
    antenne = service.creer_antenne(monde['VN'], monde['coordination'], {'nom': ' Lemba ', 'type': 'commune', 'code': ' kz-le 01 '})
    assert antenne.coordination == monde['coordination'] and antenne.nom == 'Lemba' and antenne.code == 'KZ-LE01'
    ligne = JournalAction.objects.get(action='creation', objet_id=antenne.pk)
    assert ligne.apres['code'] == 'KZ-LE01' and ligne.auteur == monde['VN']


def test_F11_code_unique_sans_casse_et_nom_unique_dans_la_coordination(monde):
    service.creer_antenne(monde['PR'], monde['coordination'], {'nom': 'Lemba', 'type': 'commune', 'code': 'AB1'})
    with pytest.raises(ValidationError) as e:
        service.creer_antenne(monde['PR'], monde['coordination'], {'nom': 'lemba', 'type': 'territoire', 'code': 'ab1'})
    assert set(e.value.message_dict) == {'nom', 'code'}
    with pytest.raises(ValidationError):
        service.creer_antenne(monde['PR'], monde['coordination'], {'nom': 'Autre', 'type': 'quartier'})


def test_F11_droits_vp_refuse(monde):
    with pytest.raises(PermissionDenied):
        service.creer_antenne(monde['VP'], monde['coordination'], {'nom': 'X', 'type': 'commune'})


def test_F11_modifier_ne_change_pas_la_coordination_et_journalise_avant_apres(monde):
    antenne = service.creer_antenne(monde['SU'], monde['coordination'], {'nom': 'Lemba', 'type': 'commune'})
    autre = Province.objects.create(nom='Autre')
    service.modifier_antenne(monde['VN'], antenne, {'nom': 'Lemba-Sud', 'type': 'commune', 'coordination': autre.pk})
    antenne.refresh_from_db()
    assert antenne.nom == 'Lemba-Sud' and antenne.coordination == monde['coordination']
    ligne = JournalAction.objects.get(action='modification', objet_id=antenne.pk)
    assert ligne.avant == {'nom': 'Lemba'} and ligne.apres == {'nom': 'Lemba-Sud'}


def test_F11_suppression_refusee_si_rattachee_puis_definitive(monde):
    antenne = service.creer_antenne(monde['VN'], monde['coordination'], {'nom': 'Lemba', 'type': 'commune'})
    membre = Membre.objects.create(nom='Membre fictif', antenne=antenne, etat='supprime', etat_precedent='saisi')
    with pytest.raises(service.AntenneRattachee) as e:
        service.supprimer_antenne(monde['VN'], antenne)
    assert e.value.details == {'membres': 1}
    assert not JournalAction.objects.filter(action='suppression_definitive').exists()
    membre.delete()
    AssociationMembre.objects.create(nom='Asso', antenne=antenne)
    with pytest.raises(service.AntenneRattachee):
        service.supprimer_antenne(monde['VN'], antenne)
    AssociationMembre.objects.filter(antenne=antenne).delete()
    pk = antenne.pk
    service.supprimer_antenne(monde['VN'], antenne)
    assert not Antenne.objects.filter(pk=pk).exists()
    ligne = JournalAction.objects.get(action='suppression_definitive', objet_id=pk)
    assert ligne.avant['nom'] == 'Lemba' and ligne.coordination == monde['coordination']


def test_F11_vues_post_csrf_et_get_sans_effet(client, monde):
    client.force_login(monde['VN'])
    url = reverse('province-antenne-ajouter', args=[monde['coordination'].pk])
    assert client.get(url).status_code == 200 and not Antenne.objects.exists()
    reponse = client.post(url, {'nom': 'Lemba', 'type': 'commune'}, HTTP_HX_REQUEST='true')
    assert reponse.status_code == 204 and 'antennesMaj' in reponse['HX-Trigger']
    antenne = Antenne.objects.get()
    assert client.get(reverse('delete-antenne', args=[antenne.pk])).status_code == 200 and Antenne.objects.exists()
    assert client.post(reverse('edit-antenne', args=[antenne.pk]), {'nom': '', 'type': 'commune'}, HTTP_HX_REQUEST='true').status_code == 422
    reponse = client.post(reverse('delete-antenne', args=[antenne.pk]), HTTP_HX_REQUEST='true')
    assert reponse['HX-Redirect'] == reverse('province-view', args=[monde['coordination'].pk]) and not Antenne.objects.exists()
    client.force_login(monde['VP'])
    assert client.get(url).status_code == 403
