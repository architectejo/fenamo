"""F-24 (décision du 2026-11-29) : tests de base du déplacement en lot (coptapp.services.deplacement). Recette complète : testeur."""
import pytest
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.urls import reverse

from compte import roles
from compte.models import Compte, JournalAction, Nomination
from coptapp.models import Antenne, AssociationMembre, Membre, Province
from coptapp.services import deplacement as service
from tests.conftest import forcer_etat


def _compte(nom, role, **perimetre):
    compte = Compte.objects.create_user(nom, password='x')
    Nomination.objects.create(compte=compte, role=role, **perimetre)
    return compte


@pytest.fixture
def monde(db):
    c1, c2 = Province.objects.create(nom='Coordination 1', code='C1'), Province.objects.create(nom='Coordination 2', code='C2')
    a1, a2 = Antenne.objects.create(nom='Antenne 1', coordination=c1), Antenne.objects.create(nom='Antenne 2', coordination=c2)
    source = AssociationMembre.objects.create(nom='Source', province=c1, antenne=a1, etat='actif')
    a1b = Antenne.objects.create(nom='Antenne 1 bis', coordination=c1)
    dest = AssociationMembre.objects.create(nom='Destination', province=c1, antenne=a1b, etat='actif')  # autre antenne que les membres
    ailleurs = AssociationMembre.objects.create(nom='Ailleurs', province=c2, antenne=a2, etat='actif')
    membres = [Membre.objects.create(nom=f'Membre {i}', province=c1, antenne=a1, structure=source, code_parking=f'P-{i}')
               for i in range(3)]
    for m in membres:
        forcer_etat(m, 'actif')
    return {'c1': c1, 'a1': a1, 'source': source, 'dest': dest, 'ailleurs': ailleurs, 'membres': membres,
            'PR': _compte('pr', roles.PR), 'VP': _compte('vp', roles.VP, coordination=c1),
            'AT': _compte('at', roles.AT, antenne=a1)}


def test_F24_lot_deplace_garde_etat_et_identifiant_et_journalise_avec_lot(monde):
    membres = monde['membres']
    avant = {m.pk: (m.etat, m.identifiant_mbr) for m in membres}
    membres[2].structure = monde['dest']
    membres[2].save(update_fields=['structure'])
    resultat = service.deplacer_en_lot(monde['PR'], [m.pk for m in membres], monde['dest'])
    assert resultat == {'deplaces': 2, 'ignores': 1}
    for m in Membre.objects.filter(pk__in=avant):
        assert m.structure == monde['dest'] and (m.etat, m.identifiant_mbr) == avant[m.pk]
    lignes = JournalAction.objects.filter(action='rattachement', objet_id__in=list(avant))
    assert lignes.count() == 2 and len({l.apres['lot'] for l in lignes}) == 1


def test_F24_tout_ou_rien_hors_perimetre_et_destination(monde):
    hors = Membre.objects.create(nom='Hors', province=monde['ailleurs'].province, antenne=monde['ailleurs'].antenne, structure=monde['ailleurs'])
    ids = [m.pk for m in monde['membres']] + [hors.pk]
    with pytest.raises(Http404):
        service.deplacer_en_lot(monde['VP'], ids, monde['dest'])
    with pytest.raises(PermissionDenied):
        service.deplacer_en_lot(monde['VP'], ids[:-1], monde['ailleurs'])
    assert not Membre.objects.filter(structure=monde['dest']).exists()
    assert not JournalAction.objects.filter(action='rattachement').exists()


def test_F24_plafond_et_lot_vide(monde, settings):
    settings.DEPLACEMENT_LOT_PLAFOND = 2
    with pytest.raises(service.LotInvalide):
        service.deplacer_en_lot(monde['PR'], [m.pk for m in monde['membres']], monde['dest'])
    with pytest.raises(service.LotInvalide):
        service.deplacer_en_lot(monde['PR'], [], monde['dest'])
    assert not Membre.objects.filter(structure=monde['dest']).exists()


def test_F24_vue_post_seulement_et_htmx(client, monde):
    url = reverse('membres-deplacer')
    client.force_login(monde['PR'])
    assert client.get(url).status_code == 405
    reponse = client.post(url, {'m': [m.pk for m in monde['membres']], 'association': monde['dest'].pk}, HTTP_HX_REQUEST='true')
    assert reponse.status_code == 204 and 'membresMaj' in reponse['HX-Trigger']
    assert Membre.objects.filter(structure=monde['dest']).count() == 3
    client.force_login(monde['AT'])
    assert client.post(url, {'m': [monde['membres'][0].pk], 'association': monde['source'].pk}).status_code in (403, 404)


def test_F24_lot_ne_change_que_l_association_antenne_province_parking_inchanges(monde):
    """Décision de l'utilisateur du 2026-11-29 : seule l'association membre change."""
    membres = monde['membres']
    avant = {m.pk: (m.antenne_id, m.province_id, m.ville_id, m.code_parking, m.etat, m.identifiant_mbr) for m in membres}
    service.deplacer_en_lot(monde['PR'], list(avant), monde['dest'])
    assert monde['dest'].antenne_id != monde['a1'].pk
    for m in Membre.objects.filter(pk__in=avant):
        assert m.structure_id == monde['dest'].pk
        assert (m.antenne_id, m.province_id, m.ville_id, m.code_parking, m.etat, m.identifiant_mbr) == avant[m.pk]
    ligne = JournalAction.objects.filter(action='rattachement', objet_id=membres[0].pk).get()
    assert ligne.avant['structure'] == monde['source'].pk and ligne.apres['structure'] == monde['dest'].pk and ligne.apres['lot']
