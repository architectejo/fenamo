"""Recette du lot pré-enregistrement (T6) : cas complémentaires de F-17, F-17b, F-20b à F-20e. Données fictives uniquement.

Complète (sans les dupliquer) test_F20b_preinscriptions.py, test_F20b_complements_pieces_report.py, test_F21_matrice_preinscriptions.py.
Dates : le 2026-12-04 est un vendredi, le 2026-12-25 (vendredi) est férié.
"""
import re
from datetime import date, datetime, timedelta, timezone as fuseau_utc
from io import StringIO
from pathlib import Path

import pytest
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import Client
from django.urls import reverse

from compte.models import Compte, JournalAction, Nomination
from coptapp.models import Antenne, ConfigPreinscriptionAntenne, JourFerme, Membre, Preinscription, Province
from coptapp.services import calendrier_antenne as cal
from coptapp.services import preinscriptions as svc
from coptapp.services import purge_preinscriptions as purge
from tests.test_plan_url import hachage_rapide  # noqa: F401
from tests.utiles_compression import jpeg

RACINE = Path(__file__).resolve().parents[1]
PERSONNEL = ('Mukendi', 'Kalala', '812345678', '81 234 56 78', '1990-05-17', 'example.invalid')


@pytest.fixture(autouse=True)
def stockage(settings, tmp_path):
    settings.PRIVATE_MEDIA_ROOT = tmp_path / 'prive'
    settings.MEDIA_ROOT = tmp_path / 'media'


@pytest.fixture(autouse=True)
def depots_sans_plafond_d_antenne(settings):
    """Ces tests déposent plusieurs demandes le MÊME jour pour tester le débordement : on relève le facteur du plafond de dépôts par antenne
    (le plafond lui-même est testé dans test_F17b_F20c_F20e_plafonds_et_lot.py)."""
    settings.PREINSCRIPTION_DEPOTS_JOUR_FACTEUR = 50


def kinshasa(annee, mois, jour, heure=10):
    return datetime(annee, mois, jour, heure - 1, 0, tzinfo=fuseau_utc.utc)


VENDREDI = kinshasa(2026, 12, 4)
LUNDI = date(2026, 12, 7)


def compte(nom, role=None, **perimetre):
    c = Compte.objects.create_user(nom, f'{nom}@example.invalid', 'mdp-test-123')
    if role:
        Nomination.objects.create(compte=c, role=role, **perimetre)
    return c


@pytest.fixture
def monde(db):
    coordination = Province.objects.create(nom='Coordination fictive', code='KZ')
    antenne = Antenne.objects.create(nom='Antenne Un', code='AN1', coordination=coordination)
    autre = Antenne.objects.create(nom='Antenne Deux', code='AN2', coordination=coordination)
    config = ConfigPreinscriptionAntenne.objects.create(antenne=antenne, actif=True, capacite_jour=5, adresse_bureau='1 avenue fictive',
                                                        horaires='8h-15h')
    config2 = ConfigPreinscriptionAntenne.objects.create(antenne=autre, actif=True, capacite_jour=5, adresse_bureau='2 avenue fictive')
    ailleurs = Province.objects.create(nom='Autre coordination', code='KN')
    return {
        'coordination': coordination, 'ailleurs': ailleurs, 'antenne': antenne, 'autre': autre, 'config': config, 'config2': config2,
        'va': compte('va', 'VA', antenne=antenne), 'at': compte('at', 'AT', antenne=antenne), 'va2': compte('va2', 'VA', antenne=autre),
        'vp': compte('vp', 'VP', coordination=coordination), 'vp2': compte('vp2', 'VP', coordination=ailleurs),
        'vn': compte('vn', 'VN'), 'pr': compte('pr', 'PR'), 'vi': compte('vi', 'VI', antenne=antenne), 'ed': compte('ed', 'ED'),
        'su': Compte.objects.create_superuser('su', 'su@example.invalid', 'mdp-test-123'),
    }


def donnees(**modifs):
    base = {'nom': 'Mukendi', 'postnom': 'Kalala', 'prenom': 'Jean', 'genre': 'homme', 'date_naissance': '1990-05-17',
            'telephone': '+243 81 234 56 78', 'qualite': 'motard', 'antenne': 'AN1', 'coordination': 'KZ', 'consentement': True}
    base.update(modifs)
    return base


def deposer(i=0, instant=VENDREDI, antenne='AN1', **modifs):
    return svc.recevoir_preinscription(donnees(nom=f'Nom{chr(65 + i % 26)}', prenom=f'Pre{chr(97 + i % 26)}', telephone=f'+24381{i:07d}', antenne=antenne, **modifs),
                                       instant=instant)


# ================================================================ F-17 : réglage de l'accueil

@pytest.mark.parametrize('role', ['va', 'vp', 'vn', 'pr', 'su'])
def test_F17_reglage_par_va_et_au_dessus(monde, role):
    cal.configurer_accueil(monde[role], monde['antenne'], {'capacite_jour': 12})
    assert ConfigPreinscriptionAntenne.objects.get(pk=monde['config'].pk).capacite_jour == 12


@pytest.mark.parametrize('role', ['at', 'vi', 'ed', 'va2', 'vp2'])
def test_F17_reglage_refuse_at_lecture_seule_et_hors_perimetre(monde, role):
    with pytest.raises(PermissionDenied):
        cal.configurer_accueil(monde[role], monde['antenne'], {'capacite_jour': 12})
    assert ConfigPreinscriptionAntenne.objects.get(pk=monde['config'].pk).capacite_jour == 5


def test_F17_at_lit_la_configuration_sans_pouvoir_la_modifier(monde):
    from compte.services import droits
    assert droits.peut_voir_accueil(monde['at'], monde['antenne']) and not droits.peut_configurer_accueil(monde['at'], monde['antenne'])
    assert not droits.peut_voir_accueil(monde['at'], monde['autre'])


@pytest.mark.parametrize('valeur,valide', [(1, True), (2, True), (2000, True), (0, False), (-1, False), (2001, False), ('abc', False), ('', False),
                                             (True, False), (None, False), ('3.5', False)])
def test_F17_capacite_valeurs_limites(monde, valeur, valide):
    if valide:
        assert cal.configurer_accueil(monde['va'], monde['antenne'], {'capacite_jour': valeur}).capacite_jour == int(valeur)
    else:
        with pytest.raises(cal.DonneesAccueilInvalides) as e:
            cal.configurer_accueil(monde['va'], monde['antenne'], {'capacite_jour': valeur})
        assert 'capacite_jour' in e.value.erreurs
        assert ConfigPreinscriptionAntenne.objects.get(pk=monde['config'].pk).capacite_jour == 5


@pytest.mark.parametrize('champ,bas,haut', [('delai_min_jours', 1, 30), ('horizon_jours', 1, 180)])
def test_F17_delai_et_horizon_valeurs_limites(monde, champ, bas, haut):
    for ok in (bas, haut):
        assert getattr(cal.configurer_accueil(monde['va'], monde['antenne'], {champ: ok}), champ) == ok
    for ko in (bas - 1, haut + 1):
        with pytest.raises(cal.DonneesAccueilInvalides):
            cal.configurer_accueil(monde['va'], monde['antenne'], {champ: ko})


def test_F17_capacite_1_une_seule_place_par_jour_puis_debordement(monde):
    cal.configurer_accueil(monde['va'], monde['antenne'], {'capacite_jour': 1})
    rv = [deposer(i).rendez_vous for i in range(3)]
    assert rv == [LUNDI, date(2026, 12, 8), date(2026, 12, 9)]


def test_F17_adresse_obligatoire_pour_ouvrir(monde):
    antenne = Antenne.objects.create(nom='Antenne Trois', code='AN3', coordination=monde['coordination'])
    va3 = compte('va3', 'VA', antenne=antenne)
    with pytest.raises(cal.DonneesAccueilInvalides) as e:  # aucune configuration encore
        cal.configurer_accueil(va3, antenne, {'actif': True})
    assert 'adresse_bureau' in e.value.erreurs
    with pytest.raises(cal.DonneesAccueilInvalides):
        cal.configurer_accueil(va3, antenne, {'actif': True, 'adresse_bureau': '   '})
    assert not ConfigPreinscriptionAntenne.objects.filter(antenne=antenne, actif=True).exists()
    assert cal.configurer_accueil(va3, antenne, {'actif': True, 'adresse_bureau': '3 avenue fictive'}).actif


def test_F17_adresse_obligatoire_vue_ouvrir_ne_change_rien(client, monde):
    ConfigPreinscriptionAntenne.objects.filter(pk=monde['config'].pk).update(actif=False, adresse_bureau='')
    client.force_login(monde['va'])
    client.post(reverse('antenne-accueil-ouvrir', args=[monde['antenne'].pk]), HTTP_HX_REQUEST='true')
    assert not ConfigPreinscriptionAntenne.objects.get(pk=monde['config'].pk).actif


def test_F17_fermeture_de_l_accueil_garde_les_rendez_vous_donnes_et_refuse_les_depots(monde):
    r = deposer(0)
    cal.configurer_accueil(monde['va'], monde['antenne'], {'actif': False})
    pre = Preinscription.objects.get(pk=r.preinscription.pk)
    assert pre.etat == 'programmee' and pre.rendez_vous == LUNDI
    with pytest.raises(svc.PreinscriptionFermee):
        deposer(1)
    assert cal.prochaine_date(monde['antenne']) is None
    assert cal.antennes_ouvertes(aujourdhui=date(2026, 12, 4)) and all(a['antenne'] != monde['antenne'] for a in cal.antennes_ouvertes())


def test_F17_baisse_de_capacite_ne_deplace_rien_mais_les_nouveaux_depots_la_respectent(monde):
    for i in range(4):
        deposer(i)
    avant = list(Preinscription.objects.order_by('pk').values_list('rendez_vous', 'ordre'))
    cal.configurer_accueil(monde['va'], monde['antenne'], {'capacite_jour': 2})
    assert list(Preinscription.objects.order_by('pk').values_list('rendez_vous', 'ordre')) == avant
    assert deposer(9).rendez_vous == date(2026, 12, 8)  # lundi (4 places prises) plein, mardi libre


def test_F17_fermeture_exceptionnelle_reprogramme_et_garde_l_ordre_d_arrivee(monde):
    cal.configurer_accueil(monde['va'], monde['antenne'], {'capacite_jour': 3})
    r = [deposer(i) for i in range(4)]  # lundi 1,2,3 ; mardi 1
    _f, rapport = cal.ajouter_fermeture(monde['va'], monde['antenne'], LUNDI, 'Deuil')
    assert rapport['deplaces'] == 3 and rapport['sans_date'] == []
    p = {x.code: Preinscription.objects.get(code_suivi=x.code) for x in r}
    ordre_arrivee = [(p[x.code].rendez_vous, p[x.code].ordre) for x in r[:3]]
    assert ordre_arrivee == sorted(ordre_arrivee)  # l'ordre relatif est gardé
    assert all(p[x.code].rendez_vous > LUNDI and p[x.code].rendez_vous_initial == LUNDI for x in r[:3])
    assert len({(q.rendez_vous, q.ordre) for q in p.values()}) == 4


def test_F17_fermeture_refusee_passe_doublon_libelle_et_droits(monde):
    with pytest.raises(cal.DonneesAccueilInvalides):
        cal.ajouter_fermeture(monde['va'], monde['antenne'], date(2020, 1, 6), 'Passé')
    cal.ajouter_fermeture(monde['va'], monde['antenne'], LUNDI, 'Une fois')
    with pytest.raises(cal.DonneesAccueilInvalides):
        cal.ajouter_fermeture(monde['va'], monde['antenne'], LUNDI, 'Deux fois')
    with pytest.raises(cal.DonneesAccueilInvalides):
        cal.ajouter_fermeture(monde['va'], monde['antenne'], date(2026, 12, 8), '   ')
    with pytest.raises(cal.DonneesAccueilInvalides):
        cal.ajouter_fermeture(monde['va'], monde['antenne'], 'pas une date', 'x')
    for role in ('at', 'vi', 'va2'):
        with pytest.raises(PermissionDenied):
            cal.ajouter_fermeture(monde[role], monde['antenne'], date(2026, 12, 9), 'x')


def test_F17_retirer_une_fermeture_journalise_et_ne_ramene_pas_les_rendez_vous(monde):
    deposer(0)
    ferme, _r = cal.ajouter_fermeture(monde['va'], monde['antenne'], LUNDI, 'Formation')
    with pytest.raises(PermissionDenied):
        cal.retirer_fermeture(monde['at'], ferme)
    cal.retirer_fermeture(monde['va'], ferme)
    assert not JourFerme.objects.filter(pk=ferme.pk).exists()
    assert Preinscription.objects.get().rendez_vous > LUNDI
    assert JournalAction.objects.filter(action='suppression_definitive', objet_libelle='Formation').exists()


def test_F17_journal_avant_apres_de_chaque_reglage_et_aucune_ligne_si_rien_ne_change(monde):
    cal.configurer_accueil(monde['va'], monde['antenne'], {'capacite_jour': 5})  # identique : aucun journal
    assert not JournalAction.objects.filter(action='modification').exists()
    cal.configurer_accueil(monde['va'], monde['antenne'], {'actif': False, 'horaires': '9h-12h'})
    ligne = JournalAction.objects.filter(action='modification').latest('id')
    assert ligne.avant['actif'] is True and ligne.apres['actif'] is False
    assert ligne.avant['horaires'] == '8h-15h' and ligne.apres['horaires'] == '9h-12h'
    assert ligne.auteur_id == monde['va'].pk


def test_F17_vue_reglage_post_ecrit_et_valeurs_invalides_gardent_la_modale(client, monde):
    client.force_login(monde['va'])
    url = reverse('antenne-accueil-regler', args=[monde['antenne'].pk])
    base = {'actif': '1', 'capacite_jour': '2001', 'jours': ['0', '1'], 'delai_min_jours': '1', 'horizon_jours': '60', 'adresse_bureau': 'x'}
    r = client.post(url, base, HTTP_HX_REQUEST='true')
    assert r.status_code == 422 and ConfigPreinscriptionAntenne.objects.get(pk=monde['config'].pk).capacite_jour == 5
    r = client.post(url, {**base, 'capacite_jour': '2000'}, HTTP_HX_REQUEST='true')
    assert r.status_code in (200, 204) and ConfigPreinscriptionAntenne.objects.get(pk=monde['config'].pk).capacite_jour == 2000


def test_F17_vue_reglage_at_ne_modifie_rien(client, monde):
    client.force_login(monde['at'])
    r = client.post(reverse('antenne-accueil-regler', args=[monde['antenne'].pk]),
                    {'actif': '1', 'capacite_jour': '9', 'jours': ['0'], 'delai_min_jours': '1', 'horizon_jours': '60', 'adresse_bureau': 'x'})
    assert r.status_code == 403 and ConfigPreinscriptionAntenne.objects.get(pk=monde['config'].pk).capacite_jour == 5


# ================================================================ F-17b : jours fériés nationaux

@pytest.mark.parametrize('role,permis', [('vn', True), ('pr', True), ('su', True), ('va', False), ('vp', False), ('at', False), ('vi', False),
                                         ('ed', False)])
def test_F17b_seuls_vn_pr_su_gerent_les_feries(monde, role, permis):
    if permis:
        ferie, _r = cal.ajouter_ferie(monde[role], date(2026, 12, 8), 'Férié de test')
        assert ferie.antenne_id is None
        cal.retirer_ferie(monde[role], ferie)
        assert not JourFerme.objects.filter(pk=ferie.pk).exists()
    else:
        with pytest.raises(PermissionDenied):
            cal.ajouter_ferie(monde[role], date(2026, 12, 8), 'Férié de test')
        ferie = JourFerme.objects.create(date=date(2026, 12, 8), antenne=None, libelle='x')
        with pytest.raises(PermissionDenied):
            cal.retirer_ferie(monde[role], ferie)
        assert JourFerme.objects.filter(pk=ferie.pk).exists()


def test_F17b_un_ferie_ferme_toutes_les_antennes_et_reprogramme_chacune(monde):
    a, b = deposer(0, antenne='AN1'), deposer(1, antenne='AN2')
    assert a.rendez_vous == b.rendez_vous == LUNDI
    ferie, rapports = cal.ajouter_ferie(monde['vn'], LUNDI, 'Journée exceptionnelle')
    assert sorted(r['deplaces'] for r in rapports) == [1, 1]
    for r in (a, b):
        pre = Preinscription.objects.get(pk=r.preinscription.pk)
        assert pre.rendez_vous == date(2026, 12, 8) and pre.rendez_vous_initial == LUNDI and pre.ordre == 1
    assert not cal.est_ouvrable(monde['config'], LUNDI) and not cal.est_ouvrable(monde['config2'], LUNDI)
    assert deposer(2, antenne='AN1').rendez_vous != LUNDI and deposer(3, antenne='AN2').rendez_vous != LUNDI


def test_F17b_ferie_dans_le_passe_ou_en_double_refuse_et_libelle_obligatoire(monde):
    with pytest.raises(cal.DonneesAccueilInvalides):
        cal.ajouter_ferie(monde['vn'], date(2020, 1, 1), 'Passé')
    with pytest.raises(cal.DonneesAccueilInvalides):
        cal.ajouter_ferie(monde['vn'], date(2026, 12, 8), '')
    with pytest.raises(cal.DonneesAccueilInvalides):  # 25/12 est déjà un férié précharge
        cal.ajouter_ferie(monde['vn'], date(2026, 12, 25), 'Noël bis')


def test_F17b_retirer_un_ferie_ne_touche_pas_a_une_fermeture_d_antenne(monde):
    fermeture = JourFerme.objects.create(date=date(2026, 12, 8), antenne=monde['antenne'], libelle='Locale')
    with pytest.raises(PermissionDenied):
        cal.retirer_ferie(monde['vn'], fermeture)


def test_F17b_les_feries_rdc_de_l_annee_sont_precharges_et_journalises(monde):
    cal.ajouter_ferie(monde['vn'], date(2026, 12, 9), 'Journal')
    ligne = JournalAction.objects.get(action='creation', objet_libelle='Journal')
    assert ligne.auteur_id == monde['vn'].pk


# ================================================================ F-20b : dépôt

def test_F20b_champs_obligatoires_facultatifs_et_nettoyage(monde):
    r = svc.recevoir_preinscription(donnees(postnom='', mail='  JEAN@Example.Invalid ', parking=' Rond-point  Ngaba '), instant=VENDREDI)
    pre = r.preinscription
    assert pre.postnom == '' and pre.mail == 'jean@example.invalid' and pre.parking_libre == 'Rond-point Ngaba'
    assert pre.etat == 'programmee' and pre.telephone == '+243812345678' and pre.consentement_le == VENDREDI


@pytest.mark.parametrize('champ', ['nom', 'prenom', 'genre', 'date_naissance', 'telephone', 'qualite', 'antenne'])
def test_F20b_champ_obligatoire_manquant(monde, champ):
    d = donnees()
    d.pop(champ)
    with pytest.raises((svc.PreinscriptionInvalide, svc.PreinscriptionFermee)) as e:
        svc.recevoir_preinscription(d, instant=VENDREDI)
    if isinstance(e.value, svc.PreinscriptionInvalide):
        assert champ in e.value.erreurs
    assert not Preinscription.objects.exists()


@pytest.mark.parametrize('naissance,age_ok', [('2008-12-04', True), ('2008-12-05', False), ('2026-12-04', False), ('2027-01-01', False),
                                               ('1899-12-31', False), ('1990-02-30', False), ('x', False)])
def test_F20b_age_18_ans_le_jour_du_depot(monde, naissance, age_ok):
    if age_ok:
        assert svc.recevoir_preinscription(donnees(date_naissance=naissance), instant=VENDREDI).code
    else:
        with pytest.raises(svc.PreinscriptionInvalide) as e:
            svc.recevoir_preinscription(donnees(date_naissance=naissance), instant=VENDREDI)
        assert 'date_naissance' in e.value.erreurs


@pytest.mark.parametrize('saisi,attendu', [
    ('+243 81 234 56 78', '+243812345678'), ('0812345678', '+243812345678'), ('243812345678', '+243812345678'), ('00243812345678', '+243812345678'),
    ('081.234.56-78', '+243812345678'), ('+243(81)2345678', '+243812345678'),
    ('812345678', '+243812345678'),
    ('+243 12', None), ('+33612345678', None), ('08123456789', None), ('+243012345678', None), ('abc', None), ('', None)])
def test_F20b_telephone_normalise_en_plus_243(saisi, attendu):
    assert svc.normaliser_telephone(saisi) == attendu


def test_F20b_telephone_invalide_refuse_au_depot(monde):
    with pytest.raises(svc.PreinscriptionInvalide) as e:
        svc.recevoir_preinscription(donnees(telephone='+33612345678'), instant=VENDREDI)
    assert 'telephone' in e.value.erreurs


@pytest.mark.parametrize('valeur', [False, None, 'true', 'oui', 1, 0, ''])
def test_F20b_consentement_doit_etre_le_booleen_vrai(monde, valeur):
    with pytest.raises(svc.PreinscriptionInvalide) as e:
        svc.recevoir_preinscription(donnees(consentement=valeur), instant=VENDREDI)
    assert 'consentement' in e.value.erreurs and not Preinscription.objects.exists()


def test_F20b_coordination_et_antenne_incoherentes_refusees(monde):
    with pytest.raises(svc.PreinscriptionInvalide) as e:
        svc.recevoir_preinscription(donnees(coordination='KN'), instant=VENDREDI)
    assert 'antenne' in e.value.erreurs
    with pytest.raises(svc.PreinscriptionInvalide) as e:
        svc.recevoir_preinscription(donnees(coordination='ZZ'), instant=VENDREDI)
    assert 'coordination' in e.value.erreurs


def test_F20b_doublon_actif_a_la_programmee_et_l_absente_pas_apres_annulation_ou_confirmation(monde):
    r = deposer(0)
    with pytest.raises(svc.DoublonPreinscription):
        deposer(0)
    svc.marquer_absente(monde['at'], r.preinscription, instant=kinshasa(2026, 12, 7, 12))
    with pytest.raises(svc.DoublonPreinscription):  # l'absent peut encore aboutir
        deposer(0)
    svc.annuler_au_bureau(monde['at'], r.preinscription, 'Demande orale')
    assert deposer(0).code != r.code


def test_F20b_doublon_avec_membre_accepte_signale_a_l_agent_sans_fuite_dans_le_suivi(monde):
    Membre.objects.create(nom='Kalala Mukendi Jean', date_naissance=date(1990, 5, 17), telephone='+243812345678', etat='actif')
    r = svc.recevoir_preinscription(donnees(), instant=VENDREDI)
    assert r.preinscription.doublon_membre and r.rendez_vous
    for sortie in (svc.suivi_public(r.preinscription), svc.suivre_preinscription(r.code, '+243812345678')):
        assert 'doublon' not in str(sortie).lower() and 'membre' not in str(sortie).lower()
    assert JournalAction.objects.get(action='creation').apres['doublon_membre'] is True


def test_F20b_aucune_ecriture_d_identifiant_ni_d_effet_sur_membres_et_compteurs(monde):
    avant = list(Province.objects.order_by('pk').values('pk', 'compteur_membres'))
    for i in range(3):
        deposer(i)
    assert list(Province.objects.order_by('pk').values('pk', 'compteur_membres')) == avant
    assert not Membre.objects.exists()


def test_F20b_aucun_acces_aux_preinscriptions_depuis_effectifs_f53_et_mobapp():
    """Entité distincte : ni les statistiques/effectifs (F-53) ni l'application mobile ne lisent Preinscription."""
    for chemin in (RACINE / 'mobapp').rglob('*.py'):
        if 'migrations' not in chemin.parts:
            assert 'Preinscription' not in chemin.read_text(encoding='utf-8'), chemin
    for chemin in (RACINE / 'coptapp' / 'services').glob('*.py'):
        if chemin.name.startswith(('stat', 'effectif', 'tableau', 'rapport', 'export')):
            assert 'Preinscription' not in chemin.read_text(encoding='utf-8'), chemin


def test_F20b_code_de_suivi_aleatoire_non_sequentiel_nouveau_format(monde):
    """Nouveau format : une lettre (celle du code de la coordination de l'antenne) et six chiffres tirés au hasard, jamais un compteur."""
    cal.configurer_accueil(monde['va'], monde['antenne'], {'capacite_jour': 100})
    codes = [deposer(i).code for i in range(40)]
    assert len(set(codes)) == 40
    assert codes != sorted(codes) and codes != sorted(codes, reverse=True)  # pas croissant avec l'ordre de création
    lettre = monde['antenne'].coordination.code[:1].upper()
    for code in codes:
        assert re.fullmatch(r'[A-Z][0-9]{6}', code) and code[0] == lettre
    pks = {str(p.pk).zfill(6) for p in Preinscription.objects.all()}
    assert not any(code[1:] in pks for code in codes)


def test_F20b_journal_du_cycle_de_vie_sans_donnee_personnelle(monde, settings):
    r = svc.recevoir_preinscription(donnees(), {'photo': SimpleUploadedFile('p.jpg', jpeg(600, 400))}, instant=VENDREDI)
    svc.reporter_preinscription(r.code, '+243812345678', VENDREDI)
    svc.marquer_absente(monde['at'], r.preinscription, instant=kinshasa(2026, 12, 8, 12))
    svc.annuler_au_bureau(monde['at'], Preinscription.objects.get(), 'Demande orale', instant=kinshasa(2026, 12, 9))
    purge.purger_preinscriptions(instant=kinshasa(2027, 6, 1))
    assert JournalAction.objects.count() >= 5
    for ligne in JournalAction.objects.all():
        texte = f'{ligne.objet_libelle} {ligne.avant} {ligne.apres} {ligne.motif}'
        assert not any(secret in texte for secret in PERSONNEL), texte


# ================================================================ F-20c : programmation du rendez-vous

def test_F20c_jamais_le_jour_meme_meme_un_jour_ouvrable_tres_tot(monde):
    lundi_matin = kinshasa(2026, 12, 7, 8)
    assert deposer(0, lundi_matin).rendez_vous == date(2026, 12, 8)
    assert deposer(1, kinshasa(2026, 12, 7, 23)).rendez_vous == date(2026, 12, 8)  # 23 h locale : toujours J+1 (mardi)


@pytest.mark.parametrize('jour,attendu', [(date(2026, 12, 5), LUNDI), (date(2026, 12, 6), LUNDI), (date(2026, 12, 3), date(2026, 12, 4))])
def test_F20c_depot_un_week_end_donne_le_lundi_et_la_semaine_le_lendemain(monde, jour, attendu):
    assert deposer(0, kinshasa(jour.year, jour.month, jour.day, 12)).rendez_vous == attendu


def test_F20c_ferie_entre_le_depot_et_le_rendez_vous_est_saute(monde):
    JourFerme.objects.create(date=LUNDI, antenne=None, libelle='Férié de test')
    assert deposer(0).rendez_vous == date(2026, 12, 8)


def test_F20c_fermeture_d_une_antenne_ne_ferme_pas_les_autres(monde):
    JourFerme.objects.create(date=LUNDI, antenne=monde['antenne'], libelle='Locale')
    assert deposer(0, antenne='AN1').rendez_vous == date(2026, 12, 8)
    assert deposer(1, antenne='AN2').rendez_vous == LUNDI


def test_F20c_samedi_ouvert_pour_une_seule_antenne(monde):
    cal.configurer_accueil(monde['va'], monde['antenne'], {'jours_ouverts': [0, 1, 2, 3, 4, 5]})
    assert deposer(0, antenne='AN1').rendez_vous == date(2026, 12, 5)
    assert deposer(1, antenne='AN2').rendez_vous == LUNDI


def test_F20c_dimanche_toujours_ferme(monde):
    with pytest.raises(cal.DonneesAccueilInvalides):
        cal.configurer_accueil(monde['va'], monde['antenne'], {'jours_ouverts': [6]})
    with pytest.raises(cal.DonneesAccueilInvalides):
        cal.configurer_accueil(monde['va'], monde['antenne'], {'jours_ouverts': []})


def test_F20c_horizon_de_60_jours_plein_refuse_complet_et_n_ecrit_rien(monde):
    """On remplit chaque jour ouvrable de l'horizon par défaut (60 jours), puis un dépôt de plus est refusé."""
    ConfigPreinscriptionAntenne.objects.filter(pk=monde['config'].pk).update(capacite_jour=1)
    config = ConfigPreinscriptionAntenne.objects.get(pk=monde['config'].pk)
    assert config.horizon_jours == 60
    jour, n = date(2026, 12, 5), 0
    fermes = cal.jours_fermes(monde['antenne'].pk, jour, jour + timedelta(days=61))
    while jour <= date(2026, 12, 4) + timedelta(days=60):
        if cal.est_ouvrable(config, jour, fermes):
            n += 1
            Preinscription.objects.create(antenne=monde['antenne'], nom=f'N{n}', prenom='P', genre='homme', date_naissance=date(1990, 1, 1),
                                          telephone=f'+24382{n:07d}', qualite='motard', rendez_vous=jour, ordre=1, empreinte_doublon=f'e{n}',
                                          consentement_le=VENDREDI)
        jour += timedelta(days=1)
    assert n > 30
    avant = Preinscription.objects.count()
    with pytest.raises(svc.AgendaComplet):
        deposer(99)
    assert Preinscription.objects.count() == avant
    assert cal.prochaine_date(monde['antenne'], aujourdhui=date(2026, 12, 4)) is None


def test_F20c_ordre_d_arrivee_croissant_par_jour_et_par_antenne(monde):
    cal.configurer_accueil(monde['va'], monde['antenne'], {'capacite_jour': 3})
    resultats = [(deposer(i).ordre) for i in range(3)] + [deposer(5, antenne='AN2').ordre]
    assert resultats == [1, 2, 3, 1]


def test_F20c_unicite_antenne_jour_ordre_garantie_par_la_base(monde):
    r = deposer(0)
    with pytest.raises(IntegrityError), transaction.atomic():
        Preinscription.objects.create(antenne=monde['antenne'], nom='B', prenom='B', genre='homme', date_naissance=date(1990, 1, 1),
                                      telephone='+243811111111', qualite='motard', rendez_vous=r.rendez_vous, ordre=r.ordre,
                                      empreinte_doublon='autre', consentement_le=VENDREDI)
    assert Preinscription.objects.count() == 1


def test_F20c_depots_successifs_ne_partagent_jamais_antenne_jour_ordre(monde):
    """Chaque dépôt calcule sa place sous le verrou de la configuration : aucun doublon de (antenne, jour, ordre)."""
    cal.configurer_accueil(monde['va'], monde['antenne'], {'capacite_jour': 2})
    for i in range(6):
        deposer(i)
    lots = list(Preinscription.objects.values_list('antenne_id', 'rendez_vous', 'ordre'))
    assert len(lots) == len(set(lots)) == 6


def test_F20c_programmation_prend_le_verrou_de_la_configuration():
    source = (RACINE / 'coptapp' / 'services' / 'preinscriptions.py').read_text(encoding='utf-8')
    assert 'select_for_update()' in source.split('def recevoir_preinscription')[1].split('def chercher_membre')[0]


def test_F20c_fuseau_kinshasa_jour_local_vers_minuit(monde):
    # 22 h 59 UTC = 23 h 59 à Kinshasa (même jour) ; 23 h 00 UTC = 00 h 00 le lendemain.
    assert cal.jour_local(datetime(2026, 12, 3, 22, 59, tzinfo=fuseau_utc.utc)) == date(2026, 12, 3)
    assert cal.jour_local(datetime(2026, 12, 3, 23, 0, tzinfo=fuseau_utc.utc)) == date(2026, 12, 4)
    assert deposer(0, datetime(2026, 12, 3, 23, 0, tzinfo=fuseau_utc.utc)).rendez_vous == LUNDI  # vendredi 00 h 00 locale


# ================================================================ reports du demandeur

def test_F20b_reports_demandeur_deux_au_plus_puis_reports_epuises_sans_changer_le_rendez_vous(monde):
    r = deposer(0)
    tel = r.preinscription.telephone
    svc.reporter_preinscription(r.code, tel, VENDREDI)
    svc.reporter_preinscription(r.code, tel, VENDREDI)
    figé = Preinscription.objects.get().rendez_vous
    with pytest.raises(svc.ReportsEpuises):
        svc.reporter_preinscription(r.code, tel, VENDREDI)
    pre = Preinscription.objects.get()
    assert pre.rendez_vous == figé and pre.nb_reports == 2 and pre.rendez_vous_initial == LUNDI


def test_F20b_report_bureau_ne_consomme_pas_nb_reports_meme_apres_deux_reports_du_demandeur(monde):
    r = deposer(0)
    tel = r.preinscription.telephone
    svc.reporter_preinscription(r.code, tel, VENDREDI)
    svc.reporter_preinscription(r.code, tel, VENDREDI)
    pre = svc.reporter_au_bureau(monde['at'], Preinscription.objects.get(), instant=VENDREDI)
    assert pre.nb_reports == 2 and pre.traitee_par_id == monde['at'].pk
    assert svc.suivi_public(pre)['reports_restants'] == 0


def test_F20b_report_decale_vers_un_jour_libre_et_se_met_a_la_fin_de_la_file(monde):
    cal.configurer_accueil(monde['va'], monde['antenne'], {'capacite_jour': 1})
    a, b = deposer(0), deposer(1)  # lundi 1 ; mardi 1
    s = svc.reporter_preinscription(a.code, a.preinscription.telephone, VENDREDI)
    assert s['rendez_vous'] == date(2026, 12, 9) and s['ordre'] == 1 and s['etat'] == 'programmee' and s['date_initiale'] == LUNDI
    assert Preinscription.objects.get(pk=b.preinscription.pk).rendez_vous == date(2026, 12, 8)


def test_F20b_report_impossible_si_annulee_confirmee_ou_expiree(monde):
    r = deposer(0)
    svc.annuler_preinscription(r.code, '+243810000000', VENDREDI)
    with pytest.raises(svc.NonModifiable):
        svc.reporter_preinscription(r.code, '+243810000000', VENDREDI)
    with pytest.raises(svc.NonModifiable):
        svc.reporter_au_bureau(monde['at'], Preinscription.objects.get(), instant=VENDREDI)


def test_F20b_etat_reprogrammee_disparait_apres_un_report_demande_par_le_demandeur(monde):
    r = deposer(0)
    cal.ajouter_fermeture(monde['va'], monde['antenne'], LUNDI, 'Formation')
    assert svc.suivre_preinscription(r.code, r.preinscription.telephone)['etat'] == 'reprogrammee'
    s = svc.reporter_preinscription(r.code, r.preinscription.telephone, VENDREDI)
    assert s['etat'] == 'programmee' and s['date_initiale'] == LUNDI and s['reports_restants'] == 1


# ================================================================ F-20d : confirmation et actions au bureau

@pytest.mark.parametrize('role', ['at', 'va', 'vp', 'vn', 'pr', 'su'])
def test_F20d_confirmation_permise_aux_agents_d_accueil_dans_leur_perimetre(monde, role):
    r = deposer(0)
    membre = svc.confirmer_preinscription(monde[role], r.preinscription)
    assert membre.etat == 'saisi' and membre.origine == 'preinscription_site' and membre.identifiant == 'KZ/0000001'
    assert membre.antenne_id == monde['antenne'].pk and membre.province_id == monde['coordination'].pk


@pytest.mark.parametrize('role', ['vi', 'ed', 'va2', 'vp2'])
def test_F20d_confirmation_refusee_sans_role_d_accueil_ou_hors_perimetre(monde, role):
    r = deposer(0)
    for action in (lambda: svc.confirmer_preinscription(monde[role], r.preinscription),
                   lambda: svc.marquer_absente(monde[role], r.preinscription),
                   lambda: svc.reporter_au_bureau(monde[role], r.preinscription),
                   lambda: svc.annuler_au_bureau(monde[role], r.preinscription, 'motif')):
        with pytest.raises(PermissionDenied):
            action()
    pre = Preinscription.objects.get()
    assert pre.etat == 'programmee' and not Membre.objects.exists()


def test_F20d_utilisateur_sans_nomination_refuse(monde):
    r = deposer(0)
    with pytest.raises(PermissionDenied):
        svc.confirmer_preinscription(compte('sans'), r.preinscription)


def test_F20d_identifiant_attribue_a_la_confirmation_seulement_dans_l_ordre_de_confirmation(monde):
    r = [deposer(i) for i in range(3)]
    assert Province.objects.get(pk=monde['coordination'].pk).compteur_membres == 0
    m2 = svc.confirmer_preinscription(monde['at'], r[1].preinscription)
    m0 = svc.confirmer_preinscription(monde['at'], r[0].preinscription)
    assert (m2.identifiant, m0.identifiant) == ('KZ/0000001', 'KZ/0000002')
    pre = Preinscription.objects.get(pk=r[1].preinscription.pk)
    assert pre.etat == 'confirmee' and pre.membre_id == m2.pk


def test_F20d_confirmation_reprend_les_pieces_et_les_champs_du_demandeur(monde):
    r = svc.recevoir_preinscription(donnees(mail='jean@example.invalid', parking='Ngaba'),
                                    {'photo': SimpleUploadedFile('p.jpg', jpeg(600, 400)),
                                     'piece_identite': SimpleUploadedFile('i.jpg', jpeg(600, 400, graine=2))}, instant=VENDREDI)
    m = svc.confirmer_preinscription(monde['va'], r.preinscription)
    m.refresh_from_db()
    assert m.photo and m.fiche_id and m.mail == 'jean@example.invalid' and m.telephone == '+243812345678'
    assert m.date_naissance == date(1990, 5, 17) and m.nom == 'Mukendi Kalala Jean'


def test_F20d_confirmation_doublon_f20_refuse_sans_creer_ni_consommer_de_numero(monde):
    r = deposer(0)
    Membre.objects.create(nom='NomA Kalala Prea', date_naissance=date(1990, 5, 17), telephone='+243810000000', etat='actif')
    compteur = Province.objects.get(pk=monde['coordination'].pk).compteur_membres
    with pytest.raises(svc.DoublonMembre):
        svc.confirmer_preinscription(monde['at'], r.preinscription)
    assert Province.objects.get(pk=monde['coordination'].pk).compteur_membres == compteur
    assert Preinscription.objects.get().etat == 'programmee'


def test_F20d_confirmer_deux_fois_ou_apres_annulation_refuse(monde):
    r = deposer(0)
    svc.confirmer_preinscription(monde['at'], r.preinscription)
    with pytest.raises(svc.NonModifiable):
        svc.confirmer_preinscription(monde['at'], r.preinscription)
    r2 = deposer(1)
    svc.annuler_au_bureau(monde['at'], r2.preinscription, 'Doublon')
    with pytest.raises(svc.NonModifiable):
        svc.confirmer_preinscription(monde['at'], Preinscription.objects.get(pk=r2.preinscription.pk))


def test_F20d_absent_puis_confirmation_ulterieure_possible(monde):
    r = deposer(0)
    svc.marquer_absente(monde['at'], r.preinscription, instant=kinshasa(2026, 12, 7, 12))
    with pytest.raises(svc.NonModifiable):  # déjà absent : seul un rendez-vous programmé peut l'être
        svc.marquer_absente(monde['at'], Preinscription.objects.get(), instant=kinshasa(2026, 12, 7, 13))
    assert svc.confirmer_preinscription(monde['at'], Preinscription.objects.get()).etat == 'saisi'


def test_F20d_annuler_au_bureau_motif_trace_et_place_liberee(monde):
    cal.configurer_accueil(monde['va'], monde['antenne'], {'capacite_jour': 1})
    r = deposer(0)
    svc.annuler_au_bureau(monde['at'], r.preinscription, 'Déjà membre')
    pre = Preinscription.objects.get()
    assert pre.etat == 'annulee' and pre.motif == 'Déjà membre' and pre.traitee_par_id == monde['at'].pk and pre.cloturee_le
    assert deposer(1).rendez_vous == LUNDI  # la place est libre
    ligne = JournalAction.objects.filter(action='modification', objet_libelle=r.code).latest('id')
    assert ligne.motif == 'Déjà membre' and ligne.apres == {'etat': 'annulee'}


def test_F20d_vue_actions_en_post_seulement_get_sans_effet(client, monde):
    r = deposer(0)
    pre = r.preinscription
    client.force_login(monde['at'])
    for nom in ('rendez-vous-absent', 'rendez-vous-reporter', 'rendez-vous-annuler', 'rendez-vous-confirmer'):
        assert client.get(reverse(nom, args=[pre.pk])).status_code == 200
        assert client.get(reverse(nom, args=[pre.pk]), {'motif': 'deja_membre', 'confirmer': '1'}).status_code == 200
    pre.refresh_from_db()
    assert (pre.etat, pre.rendez_vous, pre.nb_reports, pre.membre_id) == ('programmee', LUNDI, 0, None)
    assert not Membre.objects.exists() and not JournalAction.objects.filter(action='modification').exists()


@pytest.mark.parametrize('nom,donnees_post', [('rendez-vous-absent', {}), ('rendez-vous-reporter', {}), ('rendez-vous-annuler', {'motif': 'deja_membre'}),
                                              ('rendez-vous-confirmer', {})])
def test_F20d_csrf_obligatoire_sur_les_actions(monde, nom, donnees_post):
    r = deposer(0)
    c = Client(enforce_csrf_checks=True)
    c.force_login(monde['at'])
    assert c.post(reverse(nom, args=[r.preinscription.pk]), donnees_post).status_code == 403
    pre = Preinscription.objects.get()
    assert pre.etat == 'programmee' and pre.rendez_vous == LUNDI and not Membre.objects.exists()


def test_F20d_vue_absent_reporter_annuler_au_bureau_ne_consomme_pas_les_reports(client, monde):
    pre = deposer(0).preinscription
    client.force_login(monde['va'])
    assert client.post(reverse('rendez-vous-reporter', args=[pre.pk]), HTTP_HX_REQUEST='true').status_code in (200, 204)
    pre.refresh_from_db()
    assert pre.rendez_vous > LUNDI and pre.nb_reports == 0 and pre.rendez_vous_initial == LUNDI
    assert client.post(reverse('rendez-vous-absent', args=[pre.pk]), HTTP_HX_REQUEST='true').status_code == 422  # pas avant le jour du rendez-vous
    Preinscription.objects.filter(pk=pre.pk).update(rendez_vous=date(2026, 1, 5))  # rendez-vous passé
    assert client.post(reverse('rendez-vous-absent', args=[pre.pk]), HTTP_HX_REQUEST='true').status_code in (200, 204)
    pre.refresh_from_db()
    assert pre.etat == 'absente'
    r = client.post(reverse('rendez-vous-annuler', args=[pre.pk]), {'motif': 'deja_membre'}, HTTP_HX_REQUEST='true')
    assert r.status_code in (200, 204)
    pre.refresh_from_db()
    assert pre.etat == 'annulee' and pre.motif


def test_F20d_vue_annuler_sans_motif_reste_ouverte(client, monde):
    pre = deposer(0).preinscription
    client.force_login(monde['at'])
    assert client.post(reverse('rendez-vous-annuler', args=[pre.pk]), {'motif': ''}, HTTP_HX_REQUEST='true').status_code == 422
    assert client.post(reverse('rendez-vous-annuler', args=[pre.pk]), {'motif': 'inconnu'}, HTTP_HX_REQUEST='true').status_code == 422
    pre.refresh_from_db()
    assert pre.etat == 'programmee'


def test_F20d_vue_confirmer_cree_le_membre_page_complete_et_fragment(client, monde):
    pre = deposer(0).preinscription
    client.force_login(monde['at'])
    url = reverse('rendez-vous-confirmer', args=[pre.pk])
    complet, fragment = client.get(url), client.get(url, HTTP_HX_REQUEST='true')
    assert complet.status_code == fragment.status_code == 200
    assert b'class="coque"' not in fragment.content
    envoi = {'nom': 'NomA', 'postnom': 'Kalala', 'prenom': 'Prea', 'date_naissance': '1990-05-17', 'sexe': 'HOMME', 'telephone': '81 000 0000',
             'qualite_motard': 'on', 'originaux_vus': 'on'}
    r = client.post(url, envoi, HTTP_HX_REQUEST='true')
    assert r.status_code in (200, 204), r.content[:300]
    pre.refresh_from_db()
    assert pre.etat == 'confirmee' and pre.membre.etat == 'saisi' and pre.membre.origine == 'preinscription_site'


def test_F20d_pieces_servies_a_l_accueil_du_perimetre_seulement(client, monde):
    pre = svc.recevoir_preinscription(donnees(), {'piece_identite': SimpleUploadedFile('i.jpg', jpeg(600, 400))}, instant=VENDREDI).preinscription
    url = reverse('fichier', args=['preinscription', pre.pk, 'piece_identite'])
    attendus = {'at': 200, 'va': 200, 'vp': 200, 'vn': 200, 'pr': 200, 'su': 200, 'vi': 403, 'ed': 403, 'va2': 404, 'vp2': 404}
    for role, code in attendus.items():
        client.force_login(monde[role])
        statut = client.get(url).status_code
        assert statut == code or (role == 'vp2' and statut in (403, 404)), role
    client.logout()
    assert client.get(url).status_code == 302
    assert not Path(pre.piece_identite.path).is_relative_to(RACINE / 'media')


# ================================================================ F-20e : clôture, expiration, purge

def test_F20e_expiration_a_30_jours_exactement_pas_avant(monde):
    r = deposer(0)
    absence = kinshasa(2026, 12, 7, 21)
    svc.cloturer_rendez_vous(absence)
    assert Preinscription.objects.get().etat == 'absente'
    assert svc.cloturer_rendez_vous(absence + timedelta(days=29))['expirees'] == 0
    assert svc.cloturer_rendez_vous(absence + timedelta(days=31))['expirees'] == 1
    pre = Preinscription.objects.get()
    assert pre.etat == 'expiree' and pre.cloturee_le == absence  # la purge compte depuis l'absence
    with pytest.raises(svc.NonModifiable):
        svc.reporter_preinscription(r.code, pre.telephone, absence + timedelta(days=32))


def test_F20e_expiration_reglable_par_l_environnement(monde, settings):
    settings.PREINSCRIPTION_EXPIRATION_JOURS = 5
    deposer(0)
    absence = kinshasa(2026, 12, 7, 21)
    svc.cloturer_rendez_vous(absence)
    assert svc.cloturer_rendez_vous(absence + timedelta(days=6))['expirees'] == 1


def test_F20e_cloture_a_20_h_heure_de_kinshasa_pas_utc(monde):
    deposer(0)
    # 19 h 30 UTC = 20 h 30 à Kinshasa : le rendez-vous du jour est clos ; 18 h 30 UTC = 19 h 30 : pas encore.
    assert svc.cloturer_rendez_vous(datetime(2026, 12, 7, 18, 30, tzinfo=fuseau_utc.utc), simulation=True)['absentes'] == 0
    assert svc.cloturer_rendez_vous(datetime(2026, 12, 7, 19, 30, tzinfo=fuseau_utc.utc), simulation=True)['absentes'] == 1


def test_F20e_cloture_ne_touche_ni_les_confirmees_ni_les_annulees_ni_les_rendez_vous_futurs(monde):
    cal.configurer_accueil(monde['va'], monde['antenne'], {'capacite_jour': 1})
    a, b, c = deposer(0), deposer(1), deposer(2)  # lundi, mardi, mercredi
    svc.confirmer_preinscription(monde['at'], a.preinscription)
    svc.annuler_au_bureau(monde['at'], b.preinscription, 'x')
    assert svc.cloturer_rendez_vous(kinshasa(2026, 12, 8, 21))['absentes'] == 0
    etats = dict(Preinscription.objects.values_list('code_suivi', 'etat'))
    assert etats == {a.code: 'confirmee', b.code: 'annulee', c.code: 'programmee'}


def test_F20e_cloture_journalisee_sans_donnee_personnelle(monde):
    r = deposer(0)
    svc.cloturer_rendez_vous(kinshasa(2026, 12, 7, 21))
    ligne = JournalAction.objects.filter(action='modification').latest('id')
    assert ligne.objet_libelle == r.code and ligne.apres == {'etat': 'absente'} and 'Clôture' in ligne.motif
    assert not any(s in f'{ligne.avant}{ligne.apres}{ligne.motif}{ligne.objet_libelle}' for s in PERSONNEL)


def test_F20e_commande_cloturer_rendez_vous_simulation_n_ecrit_rien(monde):
    deposer(0)
    sortie = StringIO()
    Preinscription.objects.update(rendez_vous=date(2020, 1, 6))  # rendez-vous largement passé
    call_command('cloturer_rendez_vous', '--simulation', stdout=sortie)
    assert Preinscription.objects.get().etat == 'programmee' and not JournalAction.objects.filter(action='modification').exists()
    call_command('cloturer_rendez_vous', stdout=StringIO())
    assert Preinscription.objects.get().etat == 'absente'


@pytest.mark.parametrize('etat', ['absente', 'annulee', 'expiree'])
def test_F20e_purge_90_jours_apres_la_cloture_pour_les_etats_clos(monde, etat):
    r = svc.recevoir_preinscription(donnees(), {'photo': SimpleUploadedFile('p.jpg', jpeg(600, 400))}, instant=VENDREDI)
    cloture = kinshasa(2027, 1, 10)
    Preinscription.objects.filter(pk=r.preinscription.pk).update(etat=etat, cloturee_le=cloture)
    assert purge.purger_preinscriptions(instant=cloture + timedelta(days=89))['concernees'] == 0
    assert purge.purger_preinscriptions(instant=cloture + timedelta(days=91))['purgees'] == 1
    assert not Preinscription.objects.exists()


def test_F20e_purge_confirmee_30_jours_apres_la_creation_du_membre_et_les_pieces_du_membre_restent(monde, settings):
    r = svc.recevoir_preinscription(donnees(), {'photo': SimpleUploadedFile('p.jpg', jpeg(600, 400)),
                                                'piece_identite': SimpleUploadedFile('i.jpg', jpeg(600, 400, graine=2))}, instant=VENDREDI)
    membre = svc.confirmer_preinscription(monde['at'], r.preinscription, instant=VENDREDI)
    assert purge.purger_preinscriptions(instant=VENDREDI + timedelta(days=29))['concernees'] == 0
    res = purge.purger_preinscriptions(instant=VENDREDI + timedelta(days=31))
    assert res['purgees'] == 1 and res['pieces'] == 3
    membre.refresh_from_db()
    assert membre.photo and Path(membre.photo.path).exists() and membre.fiche_id and Path(membre.fiche_id.path).exists()
    assert not [p for p in Path(settings.PRIVATE_MEDIA_ROOT).rglob('*') if p.is_file() and 'preinscription' in str(p).lower()]


def test_F20e_purge_jamais_une_programmee_meme_tres_ancienne(monde):
    deposer(0)
    assert purge.purger_preinscriptions(instant=VENDREDI + timedelta(days=3650))['concernees'] == 0
    assert Preinscription.objects.count() == 1


def test_F20e_purge_efface_les_fichiers_du_disque_simulation_ne_touche_a_rien(monde, settings):
    r = svc.recevoir_preinscription(donnees(), {'photo': SimpleUploadedFile('p.jpg', jpeg(600, 400)),
                                                'piece_identite': SimpleUploadedFile('i.jpg', jpeg(600, 400, graine=2))}, instant=VENDREDI)
    chemins = [Path(r.preinscription.photo.path), Path(r.preinscription.piece_identite.path)]
    assert all(c.exists() for c in chemins)
    Preinscription.objects.filter(pk=r.preinscription.pk).update(etat='annulee', cloturee_le=kinshasa(2026, 12, 5))
    sortie = StringIO()
    # la commande utilise l'heure réelle : on met la clôture dans un passé lointain
    Preinscription.objects.filter(pk=r.preinscription.pk).update(cloturee_le=kinshasa(2020, 1, 6))
    call_command('purger_preinscriptions', '--simulation', stdout=sortie)
    assert '1 pré-enregistrement' in sortie.getvalue() and all(c.exists() for c in chemins) and Preinscription.objects.count() == 1
    call_command('purger_preinscriptions', stdout=StringIO())
    assert not Preinscription.objects.exists() and not any(c.exists() for c in chemins)


def test_F20e_purge_journal_sans_donnee_personnelle_et_reglages_invalides_refuses(monde, settings):
    r = deposer(0)
    Preinscription.objects.update(etat='annulee', cloturee_le=kinshasa(2020, 1, 6))
    purge.purger_preinscriptions()
    ligne = JournalAction.objects.get(action='suppression_definitive')
    assert ligne.objet_libelle == r.code and not any(s in f'{ligne.avant}{ligne.apres}{ligne.motif}' for s in PERSONNEL)
    settings.PREINSCRIPTION_CONSERVATION_CLOTURE_JOURS = 0
    with pytest.raises(ValueError):
        purge.purger_preinscriptions()
