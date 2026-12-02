"""Pré-enregistrements (F-17, F-17b, F-20d) : matrice route x rôle des écrans de l'application (complète la matrice F-21 des profils hérités).

Profils : nu (aucune nomination), AT, VA, VP, VN, VI, ED, et VA d'une AUTRE antenne (hors périmètre : 404).
Règle : 403 sans rôle d'accueil (nu, VI, ED) ou sans droit d'écriture (AT sur les réglages) ; 404 hors périmètre ; un GET n'écrit rien.
La recette complète (cas métier, services) est celle du testeur ; ces tests verrouillent les droits et la forme des réponses.
"""
from datetime import date

import pytest
from django.urls import reverse
from django.utils import timezone

from compte.models import Compte, Nomination
from coptapp.models import Antenne, ConfigPreinscriptionAntenne, JourFerme, Preinscription, Province
from tests.test_plan_url import hachage_rapide  # noqa: F401

PROFILS_ROLES = ('nu', 'AT', 'VA', 'VP', 'VN', 'VI', 'ED', 'VA_autre')


@pytest.fixture(autouse=True)
def stockage(settings, tmp_path):
    settings.PRIVATE_MEDIA_ROOT = tmp_path / 'prive'
    settings.MEDIA_ROOT = tmp_path / 'media'


@pytest.fixture
def monde_accueil(db):
    coordination = Province.objects.create(nom='Coordination fictive', code='KZ')
    antenne = Antenne.objects.create(nom='Antenne Un', code='AN1', coordination=coordination)
    autre = Antenne.objects.create(nom='Antenne Deux', code='AN2', coordination=coordination)
    ConfigPreinscriptionAntenne.objects.create(antenne=antenne, actif=True, capacite_jour=5, adresse_bureau='1 avenue fictive', horaires='8h-15h')
    pre = Preinscription.objects.create(
        antenne=antenne, nom='Kabeya', postnom='Tshibanda', prenom='Josué', genre='homme', date_naissance=date(1990, 5, 17),
        telephone='+243812004551', qualite='motard', rendez_vous=date(2026, 1, 5), ordre=1, empreinte_doublon='x' * 64,  # passé : un absent ne se déclare qu'à partir du jour du rendez-vous
        consentement_le=timezone.now())
    ferme = JourFerme.objects.create(date=date(2030, 3, 4), antenne=antenne, libelle='Formation')
    ferie = JourFerme.objects.get_or_create(date=date(2030, 12, 25), antenne=None, defaults={'libelle': 'Noël'})[0]
    ferie_annuel = JourFerme.objects.get_or_create(date=date(2026, 5, 1), antenne=None, defaults={'libelle': 'Travail', 'annuel': True})[0]
    JourFerme.objects.filter(pk=ferie_annuel.pk).update(annuel=True)
    perimetres = {'nu': (None, {}), 'AT': ('AT', {'antenne': antenne}), 'VA': ('VA', {'antenne': antenne}),
                  'VP': ('VP', {'coordination': coordination}), 'VN': ('VN', {}), 'VI': ('VI', {'antenne': antenne}), 'ED': ('ED', {}),
                  'VA_autre': ('VA', {'antenne': autre})}
    comptes = {}
    for nom, (role, perimetre) in perimetres.items():
        comptes[nom] = Compte.objects.create_user(nom.lower(), f'{nom.lower()}@example.invalid', 'mdp-test-123')
        if role:
            Nomination.objects.create(compte=comptes[nom], role=role, **perimetre)
    return {'antenne': antenne, 'pre': pre, 'ferme': ferme, 'ferie': ferie, 'ferie_annuel': ferie_annuel, 'comptes': comptes}


def R(nu, at, va, vp, vn, vi, ed, va_autre):
    return dict(zip(PROFILS_ROLES, (nu, at, va, vp, vn, vi, ed, va_autre)))


def _ant(m):
    return {'id': m['antenne'].pk}


def _pre(m):
    return {'id': m['pre'].pk}


def _fermeture(m):
    return {'id': m['antenne'].pk, 'fid': m['ferme'].pk}


def _ferie(m):
    return {'id': m['ferie'].pk}


def _ferie_annuel(m):
    return {'id': m['ferie_annuel'].pk}


REGLAGE = {'actif': '1', 'capacite_jour': '30', 'jours': ['0', '1', '2'], 'delai_min_jours': '1', 'horizon_jours': '60',
           'adresse_bureau': '1 avenue fictive', 'horaires': '8h-15h'}
SANS = R(403, 403, 403, 403, 403, 403, 403, 403)

ROUTES = [
    # (route, méthode, arguments, données, attendus : nu, AT, VA, VP, VN, VI, ED, VA d'une autre antenne)
    ('antenne-accueil', 'get', _ant, None, R(403, 200, 200, 200, 200, 403, 403, 404)),
    ('antenne-accueil', 'post', _ant, {}, R(405, 405, 405, 405, 405, 405, 405, 405)),
    ('antenne-accueil-regler', 'get', _ant, None, R(403, 403, 200, 200, 200, 403, 403, 404)),
    ('antenne-accueil-regler', 'post', _ant, REGLAGE, R(403, 403, 302, 302, 302, 403, 403, 404)),
    ('antenne-accueil-fermer', 'get', _ant, None, R(403, 403, 200, 200, 200, 403, 403, 404)),
    ('antenne-accueil-fermer', 'post', _ant, {}, R(403, 403, 302, 302, 302, 403, 403, 404)),
    ('antenne-accueil-ouvrir', 'get', _ant, None, R(405, 405, 405, 405, 405, 405, 405, 405)),
    ('antenne-accueil-ouvrir', 'post', _ant, {}, R(403, 403, 302, 302, 302, 403, 403, 404)),
    ('antenne-fermeture-ajouter', 'get', _ant, None, R(403, 403, 200, 200, 200, 403, 403, 404)),
    ('antenne-fermeture-ajouter', 'post', _ant, {'date': '2030-02-11', 'libelle': 'Formation'}, R(403, 403, 302, 302, 302, 403, 403, 404)),
    ('antenne-fermeture-retirer', 'get', _fermeture, None, R(403, 403, 200, 200, 200, 403, 403, 404)),
    ('antenne-fermeture-retirer', 'post', _fermeture, {}, R(403, 403, 302, 302, 302, 403, 403, 404)),
    ('jours-feries', 'get', {}, None, R(403, 403, 403, 403, 200, 403, 403, 403)),
    ('jour-ferie-ajouter', 'get', {}, None, R(403, 403, 403, 403, 200, 403, 403, 403)),
    ('jour-ferie-ajouter', 'post', {}, {'date': '2030-02-11', 'libelle': 'Jour de test'}, R(403, 403, 403, 403, 302, 403, 403, 403)),
    ('jour-ferie-retirer', 'get', _ferie, None, R(403, 403, 403, 403, 200, 403, 403, 403)),
    ('jour-ferie-retirer', 'post', _ferie, {}, R(403, 403, 403, 403, 302, 403, 403, 403)),
    # lever / rétablir un férié annuel pour UNE année : VN, PR, SU seulement (ici VN) ; le rétablissement d'une année non levée est refusé en 302 avec message
    ('jour-ferie-lever', 'get', _ferie_annuel, None, R(403, 403, 403, 403, 200, 403, 403, 403)),
    ('jour-ferie-lever', 'post', _ferie_annuel, {'annee': '2027'}, R(403, 403, 403, 403, 302, 403, 403, 403)),
    ('jour-ferie-retablir', 'get', _ferie_annuel, None, R(405, 405, 405, 405, 405, 405, 405, 405)),
    ('jour-ferie-retablir', 'post', _ferie_annuel, {'annee': '2027'}, R(403, 403, 403, 403, 302, 403, 403, 403)),
    ('rendez-vous', 'get', {}, None, R(403, 302, 302, 200, 200, 403, 403, 302)),
    ('rendez-vous-jour', 'get', _ant, None, R(403, 200, 200, 200, 200, 403, 403, 404)),
    ('rendez-vous-imprimer', 'get', _ant, None, R(403, 200, 200, 200, 200, 403, 403, 404)),
    ('rendez-vous-confirmer', 'get', _pre, None, R(403, 200, 200, 200, 200, 403, 403, 404)),
    ('rendez-vous-confirmer', 'post', _pre, {}, R(403, 422, 422, 422, 422, 403, 403, 404)),
    ('rendez-vous-absent', 'get', _pre, None, R(403, 200, 200, 200, 200, 403, 403, 404)),
    ('rendez-vous-absent', 'post', _pre, {}, R(403, 302, 302, 302, 302, 403, 403, 404)),
    ('rendez-vous-reporter', 'get', _pre, None, R(403, 200, 200, 200, 200, 403, 403, 404)),
    ('rendez-vous-annuler-plage', 'get', _ant, None, R(403, 403, 200, 200, 200, 403, 403, 404)),
    ('rendez-vous-annuler-plage', 'post', _ant, {}, R(403, 403, 422, 422, 422, 403, 403, 404)),
    ('rendez-vous-annuler-plage', 'post', _ant, {'jour': '2026-01-05', 'de': '09:00', 'a': '10:00', 'motif': 'Test'}, R(403, 403, 302, 302, 302, 403, 403, 404)),
    ('rendez-vous-annuler', 'get', _pre, None, R(403, 200, 200, 200, 200, 403, 403, 404)),
    ('rendez-vous-annuler', 'post', _pre, {}, R(403, 422, 422, 422, 422, 403, 403, 404)),
    ('rendez-vous-annuler', 'post', _pre, {'motif': 'deja_membre'}, R(403, 302, 302, 302, 302, 403, 403, 404)),
]


def _id(route):
    return f'{route[0]}-{route[1]}-{"-".join(sorted(route[3])[:1]) if isinstance(route[3], dict) and route[3] else "vide"}'


@pytest.mark.parametrize('profil', PROFILS_ROLES)
@pytest.mark.parametrize('route', ROUTES, ids=_id)
def test_F20d_matrice_par_role_des_ecrans_de_pre_enregistrement(client, monde_accueil, route, profil):
    client.raise_request_exception = False
    nom, methode, args, donnees, attendus = route
    client.force_login(monde_accueil['comptes'][profil])
    url = reverse(nom, kwargs=args(monde_accueil) if callable(args) else args)
    reponse = getattr(client, methode)(url, donnees or {})
    assert reponse.status_code == attendus[profil], f'{profil} {methode.upper()} {nom} -> {reponse.status_code}'


@pytest.mark.parametrize('route', [r for r in ROUTES if r[1] == 'get' and r[4]['VN'] == 200], ids=_id)
def test_F20d_get_sans_effet_page_complete_et_fragment(client, monde_accueil, route):
    """Un GET n'écrit rien ; la requête HTMX ne renvoie pas la coque, la page complète la contient (ou le repli d'une modale)."""
    nom, _m, args, _d, _a = route
    client.force_login(monde_accueil['comptes']['VN'])
    url = reverse(nom, kwargs=args(monde_accueil) if callable(args) else args)
    modeles = (Preinscription, JourFerme, ConfigPreinscriptionAntenne)
    avant = {m.__name__: list(m.objects.order_by('pk').values()) for m in modeles}
    complete = client.get(url, follow=True)
    fragment = client.get(url, HTTP_HX_REQUEST='true', follow=True)
    assert complete.status_code == fragment.status_code == 200
    assert b'<html' in complete.content and 'HX-Request' in complete['Vary']
    if nom not in ('rendez-vous', 'antenne-accueil', 'rendez-vous-jour', 'rendez-vous-imprimer', 'jours-feries'):  # pages : la coque est rendue (ou boostée)
        assert b'class="coque"' not in fragment.content
    assert {m.__name__: list(m.objects.order_by('pk').values()) for m in modeles} == avant


def test_F20d_menu_rendez_vous_pour_at_et_va_jours_feries_pour_vn(client, monde_accueil):
    attendu = {'AT': (True, False), 'VA': (True, False), 'VP': (False, False), 'VN': (False, True), 'VI': (False, False), 'ED': (False, False)}
    for profil, (rendez_vous, feries) in attendu.items():
        client.force_login(monde_accueil['comptes'][profil])
        html = client.get(reverse('tableau-bord')).content.decode()
        assert (f'href="{reverse("rendez-vous")}"' in html) == rendez_vous, profil
        assert (f'href="{reverse("jours-feries")}"' in html) == feries, profil


def test_F20e_annuler_plage_csrf_obligatoire_et_get_sans_effet(monde_accueil):
    """POST avec contrôle CSRF actif : 403 sans jeton ; le GET de la modale n'écrit rien."""
    from django.test import Client
    strict = Client(enforce_csrf_checks=True)
    strict.force_login(monde_accueil['comptes']['VA'])
    url = reverse('rendez-vous-annuler-plage', args=[monde_accueil['antenne'].pk])
    avant = list(Preinscription.objects.order_by('pk').values())
    assert strict.get(url).status_code == 200
    assert strict.post(url, {'jour': '2026-01-05', 'de': '09:00', 'a': '10:00', 'motif': 'Test'}).status_code == 403
    assert list(Preinscription.objects.order_by('pk').values()) == avant
