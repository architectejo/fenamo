"""F-24 (décision du 2026-11-29) : déplacement en lot de membres vers une autre association membre. Seule l'association change ;
antenne, coordination, parking, état et identifiant sont conservés. Recette du lot T9 : droits, périmètre, plafond, tout ou rien, journal."""
import json

import pytest
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.test import Client
from django.urls import reverse

from compte import roles
from compte.models import Compte, JournalAction, Nomination
from coptapp.models import Antenne, AssociationMembre, Membre, Province
from coptapp.services import deplacement as service
from tests.conftest import forcer_etat
from tests.test_plan_url import hachage_rapide  # noqa: F401

HTMX = {'HTTP_HX_REQUEST': 'true'}


def _compte(nom, role, **perimetre):
    compte = Compte.objects.create_user(nom, password='x')
    Nomination.objects.create(compte=compte, role=role, **perimetre)
    return compte


@pytest.fixture
def monde(db):
    c1 = Province.objects.create(nom='Coordination 1', code='C1')
    c2 = Province.objects.create(nom='Coordination 2', code='C2')
    a1 = Antenne.objects.create(nom='Antenne 1', coordination=c1)
    a1b = Antenne.objects.create(nom='Antenne 1 bis', coordination=c1)
    a2 = Antenne.objects.create(nom='Antenne 2', coordination=c2)
    source = AssociationMembre.objects.create(nom='Source', sigle='SRC', province=c1, antenne=a1, etat='actif')
    dest = AssociationMembre.objects.create(nom='Destination', sigle='DST', province=c1, antenne=a1b, etat='actif')
    ailleurs = AssociationMembre.objects.create(nom='Ailleurs', province=c2, antenne=a2, etat='actif')
    membres = []
    for i, etat in enumerate(['actif', 'saisi', 'valide_antenne']):
        m = Membre.objects.create(nom=f'Membre {i}', province=c1, antenne=a1, structure=source, code_parking=f'P-{i}')
        forcer_etat(m, etat)
        membres.append(m)
    hors = Membre.objects.create(nom='Hors perimetre', province=c2, antenne=a2, structure=ailleurs)
    return {
        'c1': c1, 'c2': c2, 'a1': a1, 'a1b': a1b, 'a2': a2, 'source': source, 'dest': dest, 'ailleurs': ailleurs,
        'membres': membres, 'hors': hors,
        'PR': _compte('pr', roles.PR), 'VN': _compte('vn', roles.VN), 'SU': Compte.objects.create_superuser('su', 'su@example.invalid', 'x'),
        'VP': _compte('vp', roles.VP, coordination=c1), 'VA': _compte('va', roles.VA, antenne=a1),
        'AT': _compte('at', roles.AT, antenne=a1), 'VI': _compte('vi', roles.VI), 'ED': _compte('ed', roles.ED),
    }


def _ids(monde, n=None):
    return [m.pk for m in monde['membres'][:n]]


def _post(client, monde, ids=None, association=None, **extra):
    donnees = {'m': ids if ids is not None else _ids(monde), 'association': (association or monde['dest']).pk}
    return client.post(reverse('membres-deplacer'), donnees, **extra)


def _inchange(monde):
    """Vrai si aucun membre n'a quitté l'association source et si le journal est vide."""
    return (not Membre.objects.filter(structure=monde['dest']).exists()
            and not JournalAction.objects.filter(action='rattachement').exists())


# ---------------------------------------------------------------- nominal

@pytest.mark.parametrize('role', ['PR', 'VN', 'SU', 'VP'])
def test_F24_tous_les_membres_sont_deplaces(client, monde, role):
    client.force_login(monde[role])
    reponse = _post(client, monde, **HTMX)
    assert reponse.status_code == 204 and 'membresMaj' in reponse['HX-Trigger']
    assert set(Membre.objects.filter(structure=monde['dest']).values_list('pk', flat=True)) == set(_ids(monde))
    assert not Membre.objects.filter(structure=monde['source']).exists()


def test_F24_va_deplace_dans_son_antenne_seulement(client, monde):
    voisine = AssociationMembre.objects.create(nom='Voisine', province=monde['c1'], antenne=monde['a1'], etat='actif')
    client.force_login(monde['VA'])
    assert _post(client, monde, association=monde['dest'], **HTMX).status_code in (403, 404)  # destination d'une autre antenne
    assert _inchange(monde)
    assert _post(client, monde, association=voisine, **HTMX).status_code == 204
    assert Membre.objects.filter(structure=voisine).count() == 3


def test_F24_etat_identifiant_antenne_province_parking_conserves(client, monde):
    avant = {m.pk: (m.etat, m.identifiant, m.antenne_id, m.province_id, m.code_parking, m.ville_id) for m in monde['membres']}
    client.force_login(monde['PR'])
    assert _post(client, monde, **HTMX).status_code == 204
    for m in Membre.objects.filter(pk__in=avant):
        assert (m.etat, m.identifiant, m.antenne_id, m.province_id, m.code_parking, m.ville_id) == avant[m.pk]
        assert m.structure == monde['dest'] and m.antenne == monde['a1']  # l'antenne de la destination (a1b) n'est PAS reprise


def test_F24_un_membre_non_actif_peut_etre_deplace(monde):
    resultat = service.deplacer_en_lot(monde['PR'], [monde['membres'][1].pk], monde['dest'])
    assert resultat == {'deplaces': 1, 'ignores': 0}
    m = Membre.objects.get(pk=monde['membres'][1].pk)
    assert m.etat == 'saisi' and m.structure == monde['dest']


def test_F24_une_ligne_de_journal_par_membre_avec_le_meme_lot(monde):
    service.deplacer_en_lot(monde['PR'], _ids(monde), monde['dest'])
    lignes = JournalAction.objects.filter(action='rattachement', objet_id__in=_ids(monde))
    assert lignes.count() == 3 and {l.objet_id for l in lignes} == set(_ids(monde))
    lots = {l.apres['lot'] for l in lignes}
    assert len(lots) == 1 and next(iter(lots))
    for l in lignes:
        assert l.avant['structure'] == monde['source'].pk and l.apres['structure'] == monde['dest'].pk
        assert l.apres['structure_libelle'] and l.auteur == monde['PR']
    service.deplacer_en_lot(monde['PR'], _ids(monde, 1), monde['source'])  # un second lot a un autre identifiant
    assert JournalAction.objects.filter(action='rattachement').exclude(apres__lot=next(iter(lots))).count() == 1


def test_F24_deja_dans_la_destination_ignore_sans_journal(client, monde):
    deja = monde['membres'][2]
    deja.structure = monde['dest']
    deja.save(update_fields=['structure'])
    client.force_login(monde['PR'])
    reponse = _post(client, monde, **HTMX)
    assert reponse.status_code == 204 and 'déjà dans' in json.loads(reponse['HX-Trigger'])['toast']['detail']
    assert JournalAction.objects.filter(action='rattachement').count() == 2
    assert not JournalAction.objects.filter(action='rattachement', objet_id=deja.pk).exists()


def test_F24_tous_deja_dans_la_destination_zero_deplace(monde):
    for m in monde['membres']:
        m.structure = monde['dest']
        m.save(update_fields=['structure'])
    assert service.deplacer_en_lot(monde['PR'], _ids(monde), monde['dest']) == {'deplaces': 0, 'ignores': 3}
    assert not JournalAction.objects.filter(action='rattachement').exists()


def test_F24_page_complete_hors_htmx_message_et_redirection(client, monde):
    client.force_login(monde['PR'])
    reponse = _post(client, monde)
    assert reponse.status_code == 302 and Membre.objects.filter(structure=monde['dest']).count() == 3


def test_F24_identifiants_en_double_comptes_une_fois(monde):
    pk = monde['membres'][0].pk
    assert service.deplacer_en_lot(monde['PR'], [pk, pk, str(pk)], monde['dest']) == {'deplaces': 1, 'ignores': 0}
    assert JournalAction.objects.filter(action='rattachement').count() == 1


# ---------------------------------------------------------------- périmètre et droits

def test_F24_membre_hors_perimetre_refuse_tout_le_lot(client, monde):
    client.force_login(monde['VP'])
    reponse = _post(client, monde, _ids(monde) + [monde['hors'].pk], **HTMX)
    assert reponse.status_code == 404
    assert _inchange(monde)
    with pytest.raises(Http404):
        service.deplacer_en_lot(monde['VP'], _ids(monde) + [monde['hors'].pk], monde['dest'])
    assert _inchange(monde)


def test_F24_membre_inconnu_ou_supprime_refuse_tout_le_lot(client, monde):
    client.force_login(monde['PR'])
    assert _post(client, monde, _ids(monde) + [999999], **HTMX).status_code == 404
    supprime = monde['membres'][0]
    forcer_etat(supprime, 'supprime')
    assert _post(client, monde, **HTMX).status_code == 404
    assert _inchange(monde)


def test_F24_destination_hors_perimetre_refusee(client, monde):
    client.force_login(monde['VP'])
    reponse = _post(client, monde, association=monde['ailleurs'], **HTMX)
    assert reponse.status_code in (403, 404)
    assert _inchange(monde)
    with pytest.raises(PermissionDenied):
        service.deplacer_en_lot(monde['VP'], _ids(monde), monde['ailleurs'])
    assert _inchange(monde)


def test_F24_destination_inconnue_ou_illisible_422(client, monde):
    client.force_login(monde['PR'])
    for valeur in ('999999', 'abc', '-1'):
        reponse = client.post(reverse('membres-deplacer'), {'m': _ids(monde), 'association': valeur}, **HTMX)
        assert reponse.status_code == 422, valeur
        assert 'introuvable' in reponse.content.decode(), valeur
    reponse = client.post(reverse('membres-deplacer'), {'m': _ids(monde), 'association': ''}, **HTMX)
    assert reponse.status_code == 422 and 'à choisir' in reponse.content.decode()
    reponse = client.post(reverse('membres-deplacer'), {'m': _ids(monde)}, **HTMX)  # champ absent
    assert reponse.status_code == 422 and 'à choisir' in reponse.content.decode()
    reponse = client.post(reverse('membres-deplacer'), {'m': _ids(monde), 'association': '999999'})  # page complète : pas de 404 brut
    assert reponse.status_code == 302
    assert _inchange(monde)


def test_F24_destination_supprimee_400_422(client, monde):
    AssociationMembre.objects.filter(pk=monde['dest'].pk).update(etat='supprime')
    monde['dest'].refresh_from_db()
    with pytest.raises(service.LotInvalide):
        service.deplacer_en_lot(monde['PR'], _ids(monde), monde['dest'])
    assert _inchange(monde)


@pytest.mark.parametrize('role', ['AT', 'VI', 'ED'])
def test_F24_roles_at_vi_ed_refuses(client, monde, role):
    client.force_login(monde[role])
    ids = _ids(monde)
    reponse = _post(client, monde, **HTMX)
    assert reponse.status_code in (403, 404)
    assert client.get(reverse('membres-deplacer-choisir'), {'m': ids}).status_code in (403, 404)
    assert _inchange(monde)
    with pytest.raises((PermissionDenied, Http404)):
        service.deplacer_en_lot(monde[role], ids, monde['dest'])
    assert _inchange(monde)


def test_F24_anonyme_redirige(client, monde):
    assert _post(client, monde).status_code == 302
    assert client.get(reverse('membres-deplacer-choisir'), {'m': _ids(monde)}).status_code == 302
    assert _inchange(monde)


def test_F24_herite_sans_droit_de_modifier_refuse(client, monde):
    lecteur = Compte.objects.create_user('lecteur', password='x', privilege1=True)
    client.force_login(lecteur)
    assert _post(client, monde, **HTMX).status_code in (403, 404)
    assert _inchange(monde)


# ---------------------------------------------------------------- plafond

def test_F24_plafond_par_defaut_100():
    assert service.plafond() == 100


def test_F24_plus_de_100_membres_refuse_sans_rien_changer(client, monde):
    ids = _ids(monde) + list(range(10_000, 10_098))  # 101 identifiants distincts
    assert len(ids) == 101
    with pytest.raises(service.LotInvalide):
        service.deplacer_en_lot(monde['PR'], ids, monde['dest'])
    client.force_login(monde['PR'])
    reponse = _post(client, monde, ids, **HTMX)
    assert reponse.status_code == 422 and "Aucun membre n'a été déplacé" in reponse.content.decode()
    assert _inchange(monde)
    assert _post(client, monde, ids).status_code == 302  # hors HTMX : message d'erreur puis retour
    assert _inchange(monde)


def test_F24_plafond_reglable_valeur_limite(client, monde, settings):
    settings.DEPLACEMENT_LOT_PLAFOND = 3
    assert service.deplacer_en_lot(monde['PR'], _ids(monde), monde['dest'])['deplaces'] == 3  # exactement au plafond : accepté
    settings.DEPLACEMENT_LOT_PLAFOND = 2
    with pytest.raises(service.LotInvalide):
        service.deplacer_en_lot(monde['PR'], _ids(monde), monde['source'])
    assert Membre.objects.filter(structure=monde['dest']).count() == 3


@pytest.mark.parametrize('ids', [[], ['abc'], [''], ['1', 'x']])
def test_F24_lot_vide_ou_illisible_refuse(client, monde, ids):
    with pytest.raises(service.LotInvalide):
        service.deplacer_en_lot(monde['PR'], ids, monde['dest'])
    client.force_login(monde['PR'])
    assert _post(client, monde, ids, **HTMX).status_code == 422
    assert _inchange(monde)


# ---------------------------------------------------------------- atomicité

def test_F24_atomicite_une_erreur_en_cours_annule_tout(monde, monkeypatch):
    vrai = service.rattacher_association_seule
    appels = []

    def piege(auteur, membre, association, lot):
        appels.append(membre.pk)
        if len(appels) == 2:
            raise RuntimeError('panne simulée')
        return vrai(auteur, membre, association, lot)

    monkeypatch.setattr(service, 'rattacher_association_seule', piege)
    with pytest.raises(RuntimeError):
        service.deplacer_en_lot(monde['PR'], _ids(monde), monde['dest'])
    assert len(appels) == 2
    assert _inchange(monde)
    assert Membre.objects.filter(structure=monde['source']).count() == 3


def test_F24_membre_supprime_pendant_le_lot_refuse_tout(monde, monkeypatch):
    cible = monde['membres'][2]
    vrai = service.membre_pour

    def membre_pour_puis_suppression(auteur, pk, droit):
        trouve = vrai(auteur, pk, droit)
        if pk == _ids(monde)[-1]:
            Membre.objects.filter(pk=cible.pk).update(etat='supprime', etat_precedent='saisi')
        return trouve

    monkeypatch.setattr(service, 'membre_pour', membre_pour_puis_suppression)
    with pytest.raises(service.LotInvalide):
        service.deplacer_en_lot(monde['PR'], _ids(monde), monde['dest'])
    assert _inchange(monde)


# ---------------------------------------------------------------- GET sans effet (modale)

def test_F24_get_modale_sans_effet_et_affiche_membres_et_associations(client, monde):
    client.force_login(monde['PR'])
    avant = (JournalAction.objects.count(), Membre.objects.filter(structure=monde['source']).count())
    reponse = client.get(reverse('membres-deplacer-choisir'), {'m': _ids(monde)}, **HTMX)
    html = reponse.content.decode()
    assert reponse.status_code == 200 and 'Destination' in html and 'Membre 0' in html and '<html' not in html
    assert reponse.context['plafond'] == 100
    liste = client.get(reverse('membres-deplacer-choisir'), {'m': _ids(monde), 'liste': 1, 'q': 'dest'}, **HTMX)
    assert liste.status_code == 200 and 'Destination' in liste.content.decode() and 'Ailleurs' not in liste.content.decode()
    assert (JournalAction.objects.count(), Membre.objects.filter(structure=monde['source']).count()) == avant


def test_F24_get_sur_la_route_d_ecriture_405(client, monde):
    client.force_login(monde['PR'])
    assert client.get(reverse('membres-deplacer')).status_code == 405
    assert client.get(reverse('membres-deplacer'), {'m': _ids(monde), 'association': monde['dest'].pk}).status_code == 405
    assert _inchange(monde)


def test_F24_modale_selection_invalide_400_ou_hors_perimetre_404(client, monde, settings):
    client.force_login(monde['VP'])
    url = reverse('membres-deplacer-choisir')
    assert client.get(url).status_code == 400
    assert client.get(url, {'m': ['abc']}).status_code == 400
    assert client.get(url, {'m': _ids(monde) + [monde['hors'].pk]}).status_code == 404
    settings.DEPLACEMENT_LOT_PLAFOND = 2
    assert client.get(url, {'m': _ids(monde)}).status_code == 400


def test_F24_modale_ne_propose_que_les_associations_du_perimetre(client, monde):
    client.force_login(monde['VP'])
    html = client.get(reverse('membres-deplacer-choisir'), {'m': _ids(monde, 1)}).content.decode()
    assert 'Destination' in html and 'Ailleurs' not in html


# ---------------------------------------------------------------- CSRF

def test_F24_csrf_exige_sur_le_post(monde):
    client = Client(enforce_csrf_checks=True)
    client.force_login(monde['PR'])
    reponse = client.post(reverse('membres-deplacer'), {'m': _ids(monde), 'association': monde['dest'].pk})
    assert reponse.status_code == 403
    assert _inchange(monde)


# ---------------------------------------------------------------- réponses HTMX d'erreur

def test_F24_refus_htmx_422_modale_reste_ouverte_avec_les_membres(client, monde, settings):
    settings.DEPLACEMENT_LOT_PLAFOND = 2
    client.force_login(monde['PR'])
    reponse = _post(client, monde, **HTMX)
    html = reponse.content.decode()
    assert reponse.status_code == 422 and "Aucun membre n'a été déplacé" in html and 'HX-Trigger' not in reponse
    assert _inchange(monde)
