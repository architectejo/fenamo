"""F-11 (décision du 2026-11-29) : antennes gérées depuis la fiche de la coordination provinciale (ajout, modification, suppression
définitive). Recette du lot T6 : droits, périmètre, rattachements bloquants, journal, purge du cache du site, HTMX et page complète."""
from datetime import date

import pytest
from django.core.exceptions import PermissionDenied
from django.test import Client
from django.urls import reverse

from compte import roles
from compte.models import Compte, JournalAction, Nomination
from coptapp.models import Antenne, AssociationMembre, Communique, Membre, Moto, Province, Ville
from coptapp.services import antennes as service
from tests.test_plan_url import hachage_rapide  # noqa: F401


def _compte(nom, role, **perimetre):
    compte = Compte.objects.create_user(nom, password='x')
    Nomination.objects.create(compte=compte, role=role, **perimetre)
    return compte


@pytest.fixture
def monde(db):
    c = Province.objects.create(nom='Coordination fictive', code='KZ')
    autre = Province.objects.create(nom='Autre coordination', code='XA')
    zz = Antenne.objects.create(nom='Zz', coordination=c)
    return {
        'c': c, 'autre': autre, 'zz': zz,
        'VN': _compte('vn', roles.VN), 'PR': _compte('pr', roles.PR),
        'SU': Compte.objects.create_superuser('su', 'su@example.invalid', 'x'),
        'VP': _compte('vp', roles.VP, coordination=c), 'VA': _compte('va', roles.VA, antenne=zz),
        'AT': _compte('at', roles.AT, antenne=zz), 'VI': _compte('vi', roles.VI), 'ED': _compte('ed', roles.ED),
    }


def _antenne(monde, nom='Lemba', **extra):
    return Antenne.objects.create(nom=nom, coordination=monde['c'], type='commune', **extra)


def _url_ajout(monde):
    return reverse('province-antenne-ajouter', args=[monde['c'].pk])


HTMX = {'HTTP_HX_REQUEST': 'true'}


# ---------------------------------------------------------------- ajout

@pytest.mark.parametrize('role', ['VN', 'PR', 'SU'])
def test_F11_ajout_nominal_htmx_204_et_page_complete(client, monde, role):
    client.force_login(monde[role])
    reponse = client.post(_url_ajout(monde), {'nom': ' Lemba ', 'type': 'commune', 'zone': 'Sud', 'code': ' kz-le 01 '}, **HTMX)
    assert reponse.status_code == 204 and 'antennesMaj' in reponse['HX-Trigger']
    a = Antenne.objects.get(nom='Lemba')
    assert a.coordination == monde['c'] and a.code == 'KZ-LE01' and a.zone == 'Sud' and a.type == 'commune'
    ligne = JournalAction.objects.get(action='creation', objet_id=a.pk)
    assert ligne.auteur == monde[role] and ligne.apres['nom'] == 'Lemba' and ligne.apres['coordination'] == monde['c'].pk
    reponse = client.post(_url_ajout(monde), {'nom': 'Ngaba', 'type': 'territoire'})  # hors HTMX : retour à la fiche
    assert reponse.status_code == 302 and reponse['Location'] == reverse('province-view', args=[monde['c'].pk])


def test_F11_ajout_code_doublon_refuse_sans_casse(client, monde):
    _antenne(monde, 'Lemba', code='KZ-1')
    client.force_login(monde['VN'])
    reponse = client.post(_url_ajout(monde), {'nom': 'Autre', 'type': 'commune', 'code': 'kz-1'}, **HTMX)
    assert reponse.status_code == 422 and 'déjà utilisé' in reponse.content.decode()
    assert not Antenne.objects.filter(nom='Autre').exists()
    Antenne.objects.create(nom='Ailleurs', coordination=monde['autre'], code='AA-1')  # unicité globale du code
    assert client.post(_url_ajout(monde), {'nom': 'Neuf', 'type': 'commune', 'code': 'aa-1'}, **HTMX).status_code == 422


def test_F11_ajout_nom_doublon_dans_la_coordination_refuse(client, monde):
    _antenne(monde, 'Lemba')
    client.force_login(monde['VN'])
    assert client.post(_url_ajout(monde), {'nom': 'LEMBA', 'type': 'commune'}, **HTMX).status_code == 422
    ok = client.post(reverse('province-antenne-ajouter', args=[monde['autre'].pk]), {'nom': 'Lemba', 'type': 'commune'}, **HTMX)
    assert ok.status_code == 204  # même nom dans une autre coordination : accepté


@pytest.mark.parametrize('donnees', [
    {'nom': '', 'type': 'commune'}, {'nom': 'X', 'type': ''}, {'nom': 'X', 'type': 'quartier'},
    {'nom': 'N' * 51, 'type': 'commune'}, {'nom': 'X', 'type': 'commune', 'zone': 'Z' * 51},
    {'nom': 'X', 'type': 'commune', 'code': 'C' * 31},
])
def test_F11_ajout_donnees_invalides_422_modale_reste_ouverte(client, monde, donnees):
    client.force_login(monde['VN'])
    n = Antenne.objects.count()
    reponse = client.post(_url_ajout(monde), donnees, **HTMX)
    assert reponse.status_code == 422 and Antenne.objects.count() == n
    assert 'HX-Trigger' not in reponse and '<form' in reponse.content.decode()
    assert client.post(_url_ajout(monde), donnees).status_code == 422 and Antenne.objects.count() == n  # hors HTMX


def test_F11_ajout_code_de_20_caracteres_accepte_et_21_refuse(client, monde):
    client.force_login(monde['VN'])
    assert client.post(_url_ajout(monde), {'nom': 'A', 'type': 'commune', 'code': 'X' * 20}, **HTMX).status_code == 204
    assert client.post(_url_ajout(monde), {'nom': 'B', 'type': 'commune', 'code': 'Y' * 21}, **HTMX).status_code == 422


# ---------------------------------------------------------------- modification

def test_F11_modification_journalisee_avant_apres(client, monde):
    a = _antenne(monde, 'Lemba', code='KZ-1', zone='Nord')
    client.force_login(monde['PR'])
    reponse = client.post(reverse('edit-antenne', args=[a.pk]),
                          {'nom': 'Lemba-Sud', 'type': 'territoire', 'zone': 'Nord', 'code': 'kz-1'}, **HTMX)
    assert reponse.status_code == 204 and 'antennesMaj' in reponse['HX-Trigger']
    a.refresh_from_db()
    assert (a.nom, a.type, a.zone, a.code) == ('Lemba-Sud', 'territoire', 'Nord', 'KZ-1')
    ligne = JournalAction.objects.get(action='modification', objet_id=a.pk)
    assert ligne.avant == {'nom': 'Lemba', 'type': 'commune'} and ligne.apres == {'nom': 'Lemba-Sud', 'type': 'territoire'}
    assert ligne.auteur == monde['PR']


def test_F11_modification_sans_changement_ne_journalise_pas(client, monde):
    a = _antenne(monde, 'Lemba')
    client.force_login(monde['VN'])
    assert client.post(reverse('edit-antenne', args=[a.pk]), {'nom': 'Lemba', 'type': 'commune'}, **HTMX).status_code == 204
    assert not JournalAction.objects.filter(action='modification').exists()


def test_F11_modification_ne_change_pas_la_coordination(client, monde):
    a = _antenne(monde, 'Lemba')
    client.force_login(monde['VN'])
    client.post(reverse('edit-antenne', args=[a.pk]),
                {'nom': 'Lemba', 'type': 'commune', 'coordination': monde['autre'].pk, 'province': monde['autre'].pk}, **HTMX)
    a.refresh_from_db()
    assert a.coordination == monde['c']
    assert 'coordination' not in client.get(reverse('edit-antenne', args=[a.pk])).context['form'].fields


def test_F11_modification_doublons_refuses_422(client, monde):
    _antenne(monde, 'Lemba', code='K1')
    b = _antenne(monde, 'Ngaba', code='K2')
    client.force_login(monde['VN'])
    assert client.post(reverse('edit-antenne', args=[b.pk]), {'nom': 'lemba', 'type': 'commune', 'code': 'K2'}, **HTMX).status_code == 422
    assert client.post(reverse('edit-antenne', args=[b.pk]), {'nom': 'Ngaba', 'type': 'commune', 'code': 'k1'}, **HTMX).status_code == 422
    b.refresh_from_db()
    assert (b.nom, b.code) == ('Ngaba', 'K2')


def test_F11_modification_modale_prerempli_et_page_complete(client, monde):
    a = _antenne(monde, 'Lemba', code='K1', zone='Nord')
    client.force_login(monde['VN'])
    page = client.get(reverse('edit-antenne', args=[a.pk]))
    html = page.content.decode()
    assert page.status_code == 200 and 'Lemba' in html and 'K1' in html and 'Nord' in html
    assert client.post(reverse('edit-antenne', args=[a.pk]), {'nom': 'Neuf', 'type': 'commune'}).status_code == 302  # hors HTMX


# ---------------------------------------------------------------- suppression libre

def test_F11_suppression_libre_definitive_journalisee_et_hx_redirect(client, monde):
    a = _antenne(monde, 'Lemba', code='K1', zone='Nord')
    pk = a.pk
    client.force_login(monde['VN'])
    reponse = client.post(reverse('delete-antenne', args=[pk]), **HTMX)
    assert reponse.status_code == 200 and reponse['HX-Redirect'] == reverse('province-view', args=[monde['c'].pk])
    assert not Antenne.objects.filter(pk=pk).exists()
    ligne = JournalAction.objects.get(action='suppression_definitive', objet_id=pk)
    assert ligne.avant['nom'] == 'Lemba' and ligne.avant['code'] == 'K1' and ligne.avant['coordination'] == monde['c'].pk
    assert ligne.coordination == monde['c'] and ligne.auteur == monde['VN']


def test_F11_suppression_hors_htmx_redirige_vers_la_fiche(client, monde):
    a = _antenne(monde, 'Lemba')
    client.force_login(monde['SU'])
    reponse = client.post(reverse('delete-antenne', args=[a.pk]))
    assert reponse.status_code == 302 and reponse['Location'] == reverse('province-view', args=[monde['c'].pk])
    assert not Antenne.objects.filter(pk=a.pk).exists()


# ---------------------------------------------------------------- suppression refusée

def _rattacher(cle, monde, a):
    c = monde['c']
    if cle == 'membre':
        Membre.objects.create(nom='Actif fictif', antenne=a, province=c)
    elif cle == 'membre_supprime':
        Membre.objects.create(nom='Supprime fictif', antenne=a, province=c, etat='supprime', etat_precedent='saisi')
    elif cle == 'engin':
        proprio = Membre.objects.create(nom='Proprio fictif', province=c)
        Moto.objects.create(proprietaire=proprio, antenne=a, province=c, numero='001KZ', abonnement=date(2026, 1, 1))
    elif cle == 'compte':
        _compte('agent', roles.AT, antenne=a)
    elif cle == 'nomination_terminee':
        _compte('ancien', roles.AT, antenne=a)
        Nomination.objects.filter(antenne=a).update(active=False)
    elif cle == 'association':
        AssociationMembre.objects.create(nom='Association fictive', antenne=a, province=c)
    elif cle == 'communique':
        Communique.objects.create(titre='Avis', message='Message fictif', antenne=a, province=c)
    elif cle == 'ville_origine':
        a.ville_origine = Ville.objects.create(nom='Ville heritee', province=c)
        a.save()


@pytest.mark.parametrize('cle,attendu', [
    ('membre', 'membres'), ('membre_supprime', 'membres'), ('engin', 'engins'), ('compte', 'comptes'),
    ('nomination_terminee', 'nominations'), ('association', 'associations'), ('communique', 'communiques'),
    ('ville_origine', 'ville_origine'),
])
def test_F11_suppression_refusee_si_rattachee(client, monde, cle, attendu):
    a = _antenne(monde, 'Lemba')
    _rattacher(cle, monde, a)
    with pytest.raises(service.AntenneRattachee) as e:
        service.supprimer_antenne(monde['VN'], a)
    assert attendu in e.value.details
    client.force_login(monde['VN'])
    reponse = client.post(reverse('delete-antenne', args=[a.pk]), **HTMX)
    assert reponse.status_code == 422 and 'Suppression impossible' in reponse.content.decode() and 'HX-Redirect' not in reponse
    assert client.post(reverse('delete-antenne', args=[a.pk])).status_code == 302  # page complète : message et retour
    assert Antenne.objects.filter(pk=a.pk).exists()
    assert not JournalAction.objects.filter(action='suppression_definitive').exists()


def test_F11_suppression_refus_liste_toutes_les_causes(monde):
    a = _antenne(monde, 'Lemba')
    for cle in ('membre', 'engin', 'association', 'communique'):
        _rattacher(cle, monde, a)
    with pytest.raises(service.AntenneRattachee) as e:
        service.supprimer_antenne(monde['VN'], a)
    assert set(e.value.details) == {'membres', 'engins', 'associations', 'communiques'}
    assert 'Suppression impossible' in str(e.value)


def test_F11_suppression_modale_get_affiche_les_rattachements_sans_effet(client, monde):
    a = _antenne(monde, 'Lemba')
    _rattacher('membre', monde, a)
    client.force_login(monde['VN'])
    reponse = client.get(reverse('delete-antenne', args=[a.pk]))
    assert reponse.status_code == 200 and 'Suppression impossible' in reponse.content.decode()
    assert Antenne.objects.filter(pk=a.pk).exists()


# ---------------------------------------------------------------- rôles et périmètre

@pytest.mark.parametrize('role', ['VP', 'VA', 'AT', 'VI', 'ED'])
def test_F11_roles_non_ecrivains_refuses(client, monde, role):
    a = _antenne(monde, 'Lemba')
    n = Antenne.objects.count()
    client.force_login(monde[role])
    assert client.get(_url_ajout(monde)).status_code == 403
    assert client.post(_url_ajout(monde), {'nom': 'X', 'type': 'commune'}, **HTMX).status_code == 403
    assert client.get(reverse('edit-antenne', args=[a.pk])).status_code == 403
    assert client.post(reverse('edit-antenne', args=[a.pk]), {'nom': 'Pirate', 'type': 'commune'}, **HTMX).status_code == 403
    assert client.get(reverse('delete-antenne', args=[a.pk])).status_code == 403
    assert client.post(reverse('delete-antenne', args=[a.pk]), **HTMX).status_code == 403
    a.refresh_from_db()
    assert Antenne.objects.count() == n and a.nom == 'Lemba'
    assert not JournalAction.objects.filter(action__in=['creation', 'modification', 'suppression_definitive']).exists()


def test_F11_anonyme_redirige_vers_la_connexion(client, monde):
    a = _antenne(monde, 'Lemba')
    for url in (_url_ajout(monde), reverse('edit-antenne', args=[a.pk]), reverse('delete-antenne', args=[a.pk])):
        reponse = client.get(url)
        assert reponse.status_code == 302 and '/connexion' in reponse['Location']
        assert client.post(url, {'nom': 'X', 'type': 'commune'}).status_code == 302
    assert Antenne.objects.filter(pk=a.pk, nom='Lemba').exists()


def test_F11_herites_sans_privilege5_refuses(client, monde):
    petit = Compte.objects.create_user('petit', password='x', privilege1=True, privilege2=True, privilege3=True)
    client.force_login(petit)
    assert client.get(_url_ajout(monde)).status_code == 403


def test_F11_perimetre_identifiants_inconnus_404(client, monde):
    client.force_login(monde['VN'])
    assert client.get(reverse('province-antenne-ajouter', args=[999999])).status_code == 404
    assert client.post(reverse('province-antenne-ajouter', args=[999999]), {'nom': 'X', 'type': 'commune'}).status_code == 404
    assert client.get(reverse('edit-antenne', args=[999999])).status_code == 404
    assert client.post(reverse('delete-antenne', args=[999999])).status_code == 404


def test_F11_perimetre_vue_hors_perimetre_404(client, monde, monkeypatch):
    a = _antenne(monde, 'Lemba')
    from coptapp.views import antennes as vues
    monkeypatch.setattr(vues, 'provinces_du_perimetre', lambda user: Province.objects.none())
    monkeypatch.setattr(vues, 'antennes_du_perimetre', lambda user: Antenne.objects.none())
    client.force_login(monde['VN'])
    assert client.post(_url_ajout(monde), {'nom': 'X', 'type': 'commune'}, **HTMX).status_code == 404
    assert client.post(reverse('edit-antenne', args=[a.pk]), {'nom': 'X', 'type': 'commune'}, **HTMX).status_code == 404
    assert client.post(reverse('delete-antenne', args=[a.pk]), **HTMX).status_code == 404
    assert Antenne.objects.filter(pk=a.pk, nom='Lemba').exists()


def test_F11_perimetre_service_refuse_hors_perimetre(monde, monkeypatch):
    a = _antenne(monde, 'Lemba')
    monkeypatch.setattr(service, 'provinces_du_perimetre', lambda user: Province.objects.none())
    monkeypatch.setattr(service, 'antennes_du_perimetre', lambda user: Antenne.objects.none())
    with pytest.raises(PermissionDenied):
        service.creer_antenne(monde['VN'], monde['c'], {'nom': 'X', 'type': 'commune'})
    with pytest.raises(PermissionDenied):
        service.modifier_antenne(monde['VN'], a, {'nom': 'X', 'type': 'commune'})
    with pytest.raises(PermissionDenied):
        service.supprimer_antenne(monde['VN'], a)


# ---------------------------------------------------------------- GET sans effet, CSRF, méthodes

def test_F11_get_sans_effet(client, monde):
    a = _antenne(monde, 'Lemba')
    client.force_login(monde['VN'])
    avant = (Antenne.objects.count(), JournalAction.objects.count())
    for url in (_url_ajout(monde), reverse('edit-antenne', args=[a.pk]), reverse('delete-antenne', args=[a.pk]),
                reverse('province-view', args=[monde['c'].pk]),
                _url_ajout(monde) + '?nom=Pirate&type=commune', reverse('delete-antenne', args=[a.pk]) + '?confirmer=1'):
        assert client.get(url).status_code == 200
        assert client.get(url, **HTMX).status_code == 200
    assert (Antenne.objects.count(), JournalAction.objects.count()) == avant
    a.refresh_from_db()
    assert a.nom == 'Lemba'


def test_F11_csrf_exige_sur_les_post(monde):
    a = _antenne(monde, 'Lemba')
    client = Client(enforce_csrf_checks=True)
    client.force_login(monde['VN'])
    n = Antenne.objects.count()
    assert client.post(_url_ajout(monde), {'nom': 'X', 'type': 'commune'}).status_code == 403
    assert client.post(reverse('edit-antenne', args=[a.pk]), {'nom': 'X', 'type': 'commune'}).status_code == 403
    assert client.post(reverse('delete-antenne', args=[a.pk])).status_code == 403
    assert Antenne.objects.count() == n and Antenne.objects.filter(pk=a.pk, nom='Lemba').exists()


@pytest.mark.parametrize('methode', ['put', 'delete', 'patch'])
def test_F11_methodes_non_prevues_405(client, monde, methode):
    a = _antenne(monde, 'Lemba')
    client.force_login(monde['VN'])
    assert getattr(client, methode)(reverse('delete-antenne', args=[a.pk])).status_code == 405
    assert Antenne.objects.filter(pk=a.pk).exists()


# ---------------------------------------------------------------- purge du cache du site

@pytest.fixture
def purges(monkeypatch):
    appels = []
    monkeypatch.setattr('virtrine.services.purge.envoyer_purge', lambda: appels.append(1))
    return appels


def test_F11_purge_du_cache_apres_chaque_ecriture(client, monde, purges, django_capture_on_commit_callbacks):
    client.force_login(monde['VN'])
    with django_capture_on_commit_callbacks(execute=True):
        client.post(_url_ajout(monde), {'nom': 'Lemba', 'type': 'commune'}, **HTMX)
    assert len(purges) == 1
    a = Antenne.objects.get(nom='Lemba')
    with django_capture_on_commit_callbacks(execute=True):
        client.post(reverse('edit-antenne', args=[a.pk]), {'nom': 'Lemba-2', 'type': 'commune'}, **HTMX)
    assert len(purges) == 2
    with django_capture_on_commit_callbacks(execute=True):
        client.post(reverse('delete-antenne', args=[a.pk]), **HTMX)
    assert len(purges) == 3


def test_F11_pas_de_purge_si_refus_invalide_ou_get(client, monde, purges, django_capture_on_commit_callbacks):
    a = _antenne(monde, 'Lemba')
    _rattacher('membre', monde, a)
    client.force_login(monde['VN'])
    with django_capture_on_commit_callbacks(execute=True):
        client.post(reverse('delete-antenne', args=[a.pk]), **HTMX)                                       # refus
        client.post(_url_ajout(monde), {'nom': '', 'type': 'commune'}, **HTMX)                            # invalide
        client.post(reverse('edit-antenne', args=[a.pk]), {'nom': 'Lemba', 'type': 'commune'}, **HTMX)   # sans changement
        client.get(_url_ajout(monde))
    assert purges == []
    client.force_login(monde['VP'])
    with django_capture_on_commit_callbacks(execute=True):
        client.post(_url_ajout(monde), {'nom': 'X', 'type': 'commune'}, **HTMX)  # refus de rôle
    assert purges == []


# ---------------------------------------------------------------- fiche de la coordination

def test_F11_fiche_liste_les_antennes_et_non_les_villes(client, monde):
    Ville.objects.create(nom='Ville heritee seule', province=monde['c'])
    _antenne(monde, 'Lemba', code='KZ-LE')
    _antenne(monde, 'Ngaba')
    Antenne.objects.create(nom='Antenne ailleurs', coordination=monde['autre'])
    client.force_login(monde['VN'])
    reponse = client.get(reverse('province-view', args=[monde['c'].pk]))
    html = reponse.content.decode()
    assert reponse.status_code == 200 and '<html' in html
    assert 'Lemba' in html and 'Ngaba' in html and 'KZ-LE' in html
    assert 'Ville heritee seule' not in html and 'Antenne ailleurs' not in html
    assert _url_ajout(monde) in html


def test_F11_fiche_fragment_htmx_sans_page_et_comptes(client, monde):
    a = _antenne(monde, 'Lemba')
    Membre.objects.create(nom='M1', antenne=a, province=monde['c'])
    Membre.objects.create(nom='M2', antenne=a, province=monde['c'], etat='supprime', etat_precedent='saisi')
    client.force_login(monde['VN'])
    reponse = client.get(reverse('province-view', args=[monde['c'].pk]), **HTMX)
    html = reponse.content.decode()
    assert reponse.status_code == 200 and '<html' not in html and 'Lemba' in html
    assert [x.nb_membres for x in reponse.context['antennes'] if x.pk == a.pk] == [1]  # le membre supprimé n'est pas compté


@pytest.mark.xfail(strict=True, reason="ANOMALIE : le fragment HTMX de la liste est rendu sans fn_droits (le processeur de contexte ne tourne pas pour un fragment) : "
                   "après un ajout, une modification, le rafraîchissement sur antennesMaj retire les boutons Modifier et Supprimer. À corriger par frontend-htmx ou backend-django (passer le droit dans le contexte de province_view).")
def test_F11_fiche_fragment_htmx_garde_les_boutons_pour_vn(client, monde):
    a = _antenne(monde, 'Lemba')
    client.force_login(monde['VN'])
    html = client.get(reverse('province-view', args=[monde['c'].pk]), **HTMX).content.decode()
    assert reverse('edit-antenne', args=[a.pk]) in html and reverse('delete-antenne', args=[a.pk]) in html


@pytest.mark.parametrize('role,boutons', [('VN', True), ('PR', True), ('SU', True), ('VP', False), ('VI', False), ('ED', False)])
def test_F11_fiche_boutons_selon_le_role(client, monde, role, boutons):
    a = _antenne(monde, 'Lemba')
    client.force_login(monde[role])
    reponse = client.get(reverse('province-view', args=[monde['c'].pk]))
    if reponse.status_code == 403:  # rôle sans accès à la fiche : pas de bouton non plus
        assert not boutons
        return
    html = reponse.content.decode()
    assert (reverse('edit-antenne', args=[a.pk]) in html) is boutons
    assert (reverse('delete-antenne', args=[a.pk]) in html) is boutons


def test_F11_fiche_hors_perimetre_404(client, monde):
    client.force_login(monde['VP'])
    assert client.get(reverse('province-view', args=[monde['autre'].pk])).status_code == 404
    assert client.get(reverse('province-view', args=[monde['c'].pk])).status_code == 200


def test_F11_fiche_sans_antenne_message_vide(client, monde):
    client.force_login(monde['VN'])
    assert 'Aucune antenne' in client.get(reverse('province-view', args=[monde['autre'].pk])).content.decode()
