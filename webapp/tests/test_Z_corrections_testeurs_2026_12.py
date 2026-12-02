"""Corrections demandées par les deux testeurs navigateur (lots remarques 2026-11-29 et pré-enregistrement 2026-11-30). Données fictives.

Z1 à Z9 : antennes, déplacement, cartes, identifiant ; P1 à P6 : pré-enregistrement (application)."""
import datetime as dt
import json
from datetime import datetime, timedelta, timezone as fuseau_utc
from pathlib import Path

import pytest
from django.template import Context, Template
from django.urls import reverse

from compte import roles
from compte.models import Compte, JournalAction, Nomination
from coptapp.models import Antenne, AssociationMembre, ConfigPreinscriptionAntenne, Membre, Province
from coptapp.services import antennes as svc_antennes
from coptapp.services import calendrier_antenne as cal
from coptapp.services import deplacement as svc_dep
from coptapp.services import preinscriptions as svc_pre
from coptapp.services.doublons_membre import DoublonCreation, controler_doublon
from coptapp.services.identifiants import normaliser_identifiant
from tests.conftest import forcer_etat
from tests.test_plan_url import hachage_rapide  # noqa: F401

HTMX = {'HTTP_HX_REQUEST': 'true'}
RACINE = Path(__file__).resolve().parent.parent


def _compte(nom, role, **perimetre):
    compte = Compte.objects.create_user(nom, password='x')
    Nomination.objects.create(compte=compte, role=role, **perimetre)
    return compte


@pytest.fixture
def monde(db):
    c1 = Province.objects.create(nom='Coordination 1', code='KZ')
    c2 = Province.objects.create(nom='Coordination 2', code='KY')
    a1 = Antenne.objects.create(nom='Antenne 1', coordination=c1)
    a2 = Antenne.objects.create(nom='Antenne 2', coordination=c2)
    source = AssociationMembre.objects.create(nom='Source', sigle='SRC', province=c1, antenne=a1, etat='actif')
    dest = AssociationMembre.objects.create(nom='Destination', sigle='DST', province=c1, antenne=a1, etat='actif')
    membre = Membre.objects.create(nom='Membre Un', province=c1, antenne=a1, structure=source)
    return {'c1': c1, 'c2': c2, 'a1': a1, 'a2': a2, 'source': source, 'dest': dest, 'membre': membre,
            'SU': Compte.objects.create_superuser('su', 'su@example.invalid', 'x'),
            'PR': _compte('pr', roles.PR), 'VA': _compte('va', roles.VA, antenne=a1), 'AT': _compte('at', roles.AT, antenne=a1)}


# ---------------------------------------------------------------- Z1, Z8, Z9 : antennes

def test_Z1_phrase_ville_heritee_seulement_si_ville_origine(client, monde):
    client.force_login(monde['SU'])
    url = reverse('delete-antenne', args=[monde['a1'].pk])
    html = client.get(url).content.decode()
    assert 'Rattachez d' in html and 'ville héritée' not in html
    modele = Antenne._meta.get_field('ville_origine').related_model
    ville = modele.objects.create(nom='Ville X', province=monde['c1'])
    Antenne.objects.filter(pk=monde['a1'].pk).update(ville_origine=ville)
    assert 'ville héritée' in client.get(url).content.decode()


def test_Z8_type_d_antenne_avec_majuscule(client, monde):
    client.force_login(monde['SU'])
    html = client.get(reverse('province-antenne-ajouter', args=[monde['c1'].pk])).content.decode()
    assert '>Commune<' in html and '>Territoire<' in html and '>commune<' not in html


def test_Z9_suppression_mentionne_les_membres_supprimes(client, monde):
    forcer_etat(monde['membre'], 'supprime')
    Membre.objects.create(nom='Membre Deux', province=monde['c1'], antenne=monde['a1'], structure=monde['source'])
    details = svc_antennes.rattachements_non_nuls(monde['a1'])
    assert details['membres'] == 2 and svc_antennes.membres_supprimes(monde['a1']) == 1
    assert 'dont 1 supprimé' in svc_antennes.message_rattachements(details, 1)
    assert 'dont' not in svc_antennes.message_rattachements(details, 0)
    client.force_login(monde['SU'])
    assert 'dont 1 supprimé' in client.get(reverse('delete-antenne', args=[monde['a1'].pk])).content.decode()


# ---------------------------------------------------------------- Z2, Z3 : déplacement

@pytest.mark.parametrize('etat', ['saisi', 'valide_antenne', 'renvoye', 'supprime'])
def test_Z2_destination_non_active_refusee_422(client, monde, etat):
    AssociationMembre.objects.filter(pk=monde['dest'].pk).update(etat=etat)
    client.force_login(monde['PR'])
    reponse = client.post(reverse('membres-deplacer'), {'m': [monde['membre'].pk], 'association': monde['dest'].pk}, **HTMX)
    assert reponse.status_code == 422
    assert Membre.objects.get(pk=monde['membre'].pk).structure_id == monde['source'].pk
    monde['dest'].refresh_from_db()
    with pytest.raises(svc_dep.LotInvalide):
        svc_dep.deplacer_en_lot(monde['PR'], [monde['membre'].pk], monde['dest'])
    assert not JournalAction.objects.filter(action='rattachement').exists()


def test_Z3_meme_association_message_informatif_et_pluriels(client, monde):
    autre = Membre.objects.create(nom='Membre Deux', province=monde['c1'], antenne=monde['a1'], structure=monde['source'])
    client.force_login(monde['PR'])
    r = client.post(reverse('membres-deplacer'), {'m': [monde['membre'].pk], 'association': monde['source'].pk}, **HTMX)
    toast = json.loads(r['HX-Trigger'])['toast']
    assert r.status_code == 204 and toast['niveau'] == 'info' and 'Aucun changement' in toast['message'] and '0 membre' not in toast['message']
    r = client.post(reverse('membres-deplacer'), {'m': [monde['membre'].pk], 'association': monde['dest'].pk}, **HTMX)
    assert '1 membre déplacé vers' in json.loads(r['HX-Trigger'])['toast']['message']
    r = client.post(reverse('membres-deplacer'), {'m': [monde['membre'].pk, autre.pk], 'association': monde['dest'].pk}, **HTMX)
    toast = json.loads(r['HX-Trigger'])['toast']
    assert '1 membre déplacé' in toast['message'] and '1 membre était déjà' in toast['detail']
    a3 = Membre.objects.create(nom='Membre Trois', province=monde['c1'], antenne=monde['a1'], structure=monde['source'])
    a4 = Membre.objects.create(nom='Membre Quatre', province=monde['c1'], antenne=monde['a1'], structure=monde['source'])
    r = client.post(reverse('membres-deplacer'), {'m': [a3.pk, a4.pk], 'association': monde['dest'].pk}, **HTMX)
    assert '2 membres déplacés vers' in json.loads(r['HX-Trigger'])['toast']['message']


# ---------------------------------------------------------------- Z4 : aperçu des cartes

def test_Z4_apercu_400_donne_la_raison_precise_sans_fuite(client, monde):
    client.force_login(monde['SU'])
    url = reverse('cartes-apercu')
    r = client.get(url)
    assert r.status_code == 400 and 'au moins une carte' in r.content.decode()
    r = client.get(url, {'mode': 'repete', 'm': ['KZ/0000001', 'KZ/0000002']})
    assert r.status_code == 400 and 'un seul membre' in r.content.decode()
    r = client.get(url, {'m': [f'KZ/{i:07d}' for i in range(1, 11)]})  # plafond = 9 (grille 3 × 3 pleine) : 10 identifiants refusés
    assert r.status_code == 400 and '9 cartes au plus' in r.content.decode()
    r = client.get(url, {'m': ['KZ/0000001', 'kz/1']})
    assert r.status_code == 400 and 'une fois' in r.content.decode()
    r = client.get(url, {'m': ['ZZ/0000999']})  # inconnu ou hors périmètre : 404 au texte unique
    assert r.status_code == 404 and 'introuvables ou indisponibles' in r.content.decode()


def test_Z4_membre_non_actif_motif_dans_la_page(client, monde):
    m = monde['membre']
    m.refresh_from_db()
    assert m.identifiant
    forcer_etat(m, 'valide_antenne')
    client.force_login(monde['SU'])
    r = client.get(reverse('cartes-apercu'), {'m': [m.identifiant]})
    assert r.status_code == 400 and 'membre non actif' in r.content.decode()
    assert 'introuvables ou indisponibles' not in r.content.decode()


# ---------------------------------------------------------------- Z5 : photo cassée

def test_Z5_repli_photo_cassee_sans_attribut_inline():
    js = (RACINE / 'static/js/fenamo.js').read_text(encoding='utf-8')
    assert 'photoCarteCassee' in js and "addEventListener('error'" in js and 'carte-imp-photo--vide' in js
    assert 'onerror' not in (RACINE / 'templates/components/_carte_imprimable.html').read_text(encoding='utf-8')


# ---------------------------------------------------------------- Z6 : doublon à la création

def _membre_doublon(monde, antenne):
    return Membre.objects.create(nom='Kabila Mwamba', date_naissance=dt.date(1990, 1, 2), telephone='0812345678',
                                 province=antenne.coordination, antenne=antenne, structure=monde['source'])


def test_Z6_service_doublon_visible_montre_l_identifiant(monde):
    existant = _membre_doublon(monde, monde['a1'])
    existant.refresh_from_db()
    with pytest.raises(DoublonCreation) as e:
        controler_doublon(monde['VA'], 'Mwamba Kabila', dt.date(1990, 1, 2), '+243 81 234 56 78')
    assert e.value.visible and existant.identifiant in str(e.value) and e.value.peut_passer_outre
    assert controler_doublon(monde['VA'], 'Kabila Mwamba', dt.date(1990, 1, 2), '0812345678', creer_quand_meme=True) is None
    with pytest.raises(DoublonCreation):  # l'agent de terrain ne peut pas passer outre
        controler_doublon(monde['AT'], 'Kabila Mwamba', dt.date(1990, 1, 2), '0812345678', creer_quand_meme=True)
    assert controler_doublon(monde['VA'], 'Autre Personne', dt.date(1990, 1, 2), '0812345678') is None


def test_Z6_service_doublon_hors_perimetre_sans_identifiant(monde):
    existant = _membre_doublon(monde, monde['a2'])
    existant.refresh_from_db()
    with pytest.raises(DoublonCreation) as e:
        controler_doublon(monde['VA'], 'Kabila Mwamba', dt.date(1990, 1, 2), '0812345678')
    assert not e.value.visible and 'autre antenne' in str(e.value)
    assert str(existant.identifiant) not in str(e.value) and existant.nom not in str(e.value)


def test_Z6_deux_post_identiques_ne_creent_qu_un_membre(client, monde):
    client.force_login(monde['PR'])
    url = reverse('add-membre', args=[monde['source'].pk])
    assert 'creer_quand_meme' not in client.get(url, **HTMX).content.decode()
    donnees = {'nom': 'Ilunga Tshibola', 'date_naissance': '1991-03-04', 'telephone': '0899999999', 'genre': 'HOMME', 'titre': 'MR',
               'fonction': 'Membre simple', 'comite': 'ANTENNE', 'etat_civil': 'Celibataire', 'categorie': 'H', 'qualite': 'PROPRIETAIRE'}
    assert client.post(url, donnees).status_code == 302
    assert Membre.objects.filter(nom='Ilunga Tshibola').count() == 1
    r = client.post(url, donnees, **HTMX)
    page = r.content.decode()
    assert r.status_code == 422 and Membre.objects.filter(nom='Ilunga Tshibola').count() == 1
    assert 'existe déjà' in page and 'creer_quand_meme' in page  # le PR peut passer outre
    r = client.post(url, {**donnees, 'creer_quand_meme': 'on'})
    assert r.status_code == 302 and Membre.objects.filter(nom='Ilunga Tshibola').count() == 2


# ---------------------------------------------------------------- Z7 : identifiant tolérant

@pytest.mark.parametrize('saisie,attendu', [
    ('bu19', 'BU/0000019'), ('BU 19', 'BU/0000019'), ('bu-0000019', 'BU/0000019'), ('BU0000019', 'BU/0000019'),
    ('mbr67', 'MBR0000067'), ('MBR67', 'MBR0000067'), ('kn-e19', 'KN-E/0000019'), ('KN-O-19', 'KN-O/0000019'),
    ('KN-E/0000123', 'KN-E/0000123'), ('kn-o / 5', 'KN-O/0000005'), ('KOC 7', 'KOC/0000007'),
    ('001KN-E', None), ('0001KN-O', None), ('12', None), ('BU/12345678', None), ('', None), ('bu', None),
])
def test_Z7_normalisation_tolerante(saisie, attendu):
    assert normaliser_identifiant(saisie) == attendu


# ---------------------------------------------------------------- P1 à P6 : pré-enregistrement

VENDREDI = datetime(2026, 12, 4, 9, 0, tzinfo=fuseau_utc.utc)


@pytest.fixture
def accueil(monde, settings, tmp_path):
    settings.PRIVATE_MEDIA_ROOT = tmp_path / 'prive'
    ConfigPreinscriptionAntenne.objects.create(antenne=monde['a1'], actif=True, capacite_jour=5, adresse_bureau='1 avenue fictive', horaires='8h-15h')
    Antenne.objects.filter(pk=monde['a1'].pk).update(code='AN1')
    donnees = {'nom': 'Mukendi', 'postnom': 'Kalala', 'prenom': 'Jean', 'genre': 'homme', 'date_naissance': '1990-05-17',
               'telephone': '+243 81 234 56 78', 'qualite': 'motard', 'antenne': 'AN1', 'coordination': 'KZ', 'consentement': True}
    pre = svc_pre.recevoir_preinscription(donnees, {}, instant=VENDREDI).preinscription
    return {**monde, 'pre': pre}


def test_P1_motif_autre_exige_une_precision(client, accueil):
    client.force_login(accueil['VA'])
    url = reverse('rendez-vous-annuler', args=[accueil['pre'].pk])
    r = client.post(url, {'motif': 'autre', 'precision': '  '}, **HTMX)
    assert r.status_code == 422 and 'Précisez le motif' in r.content.decode()
    accueil['pre'].refresh_from_db()
    assert accueil['pre'].etat == 'programmee'
    r = client.post(url, {'motif': 'autre', 'precision': 'Demande par téléphone'}, **HTMX)
    assert r.status_code == 204
    accueil['pre'].refresh_from_db()
    assert accueil['pre'].etat == 'annulee'


def test_P2_plage_sans_personne_est_une_information(client, accueil):
    client.force_login(accueil['VA'])
    r = client.post(reverse('rendez-vous-annuler-plage', args=[accueil['a1'].pk]),
                    {'jour': '2020-01-06', 'de': '08:00', 'a': '09:00', 'motif': 'Dépôt massif'}, **HTMX)
    toast = json.loads(r['HX-Trigger'])['toast']
    assert r.status_code == 204 and toast['niveau'] == 'info' and 'Aucun pré-enregistrement actif dans cette plage' in toast['message']


def test_P3_aucun_jour_coche_message_sans_indices(accueil):
    with pytest.raises(cal.DonneesAccueilInvalides) as e:
        cal.configurer_accueil(accueil['VA'], accueil['a1'], {'jours_ouverts': []})
    texte = e.value.erreurs['jours_ouverts']
    assert texte == "Choisir au moins un jour, du lundi au samedi : le dimanche est toujours fermé." and '(0)' not in texte


def _prochain_dimanche():
    jour = cal.jour_local() + timedelta(days=8)
    while jour.weekday() != 6:
        jour += timedelta(days=1)
    return jour


def test_P4_fermeture_et_ferie_un_dimanche_refuses(accueil):
    dimanche = _prochain_dimanche()
    with pytest.raises(cal.DonneesAccueilInvalides) as e:
        cal.ajouter_fermeture(accueil['VA'], accueil['a1'], dimanche, 'Deuil')
    assert 'dimanche est toujours fermé' in e.value.erreurs['date']
    with pytest.raises(cal.DonneesAccueilInvalides) as e:
        cal.ajouter_ferie(accueil['PR'], dimanche, 'Fête')
    assert 'dimanche est toujours fermé' in e.value.erreurs['date']
    cal.ajouter_fermeture(accueil['VA'], accueil['a1'], dimanche + timedelta(days=1), 'Deuil')  # un lundi : accepté


def test_P5_absence_de_piece_annoncee_aux_lecteurs_d_ecran(client, accueil):
    client.force_login(accueil['VA'])
    pre = accueil['pre']
    html = client.get(reverse('rendez-vous-jour', args=[accueil['a1'].pk]), {'jour': pre.rendez_vous.isoformat()}).content.decode()
    assert 'recue--non">Photo<span class="lecteur"> · non reçue</span>' in html
    assert 'recue--non">Pièce<span class="lecteur"> · non reçue</span>' in html


def test_P6_prefixe_antenne_de_pas_double(client, accueil):
    modele = Template('{% load design %}{{ a|nom_antenne }}|{{ a|nom_antenne:"min" }}')
    assert modele.render(Context({'a': 'Antenne de démonstration 1'})) == 'Antenne de démonstration 1|antenne de démonstration 1'
    assert modele.render(Context({'a': 'antenne Nord'})).startswith('antenne Nord|')
    assert modele.render(Context({'a': 'Lemba'})) == 'Antenne de Lemba|antenne de Lemba'
    Antenne.objects.filter(pk=accueil['a1'].pk).update(nom='Antenne de démonstration 1')
    client.force_login(accueil['VA'])
    pre = accueil['pre']
    html = client.get(reverse('rendez-vous-jour', args=[accueil['a1'].pk]), {'jour': pre.rendez_vous.isoformat()}).content.decode()
    assert 'Antenne de Antenne' not in html and 'antenne de Antenne' not in html
    html = client.get(reverse('rendez-vous-confirmer', args=[pre.pk]), **HTMX).content.decode()
    assert 'Antenne de Antenne' not in html and 'antenne de Antenne' not in html
