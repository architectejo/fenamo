"""F-17b : jours fériés nationaux ANNUELS (date de départ, sans limite), levée pour une seule année, refus de doublon et du 29 février,
reprogrammation de la prochaine occurrence, migration 0079 (9 fériés préchargés deviennent annuels). Données fictives uniquement.

« Aujourd'hui » est figé au 2026-12-02 (mercredi) pour que les tests ne dépendent pas de l'horloge.
"""
from datetime import date, datetime, timezone

import pytest
from django.core.exceptions import PermissionDenied

from compte.models import Compte, JournalAction, Nomination
from coptapp.models import Antenne, ConfigPreinscriptionAntenne, ExceptionFerie, JourFerme, Preinscription, Province
from coptapp.services import accueil_ecrans as ecrans
from coptapp.services import calendrier_antenne as cal

AUJOURDHUI = date(2026, 12, 2)


@pytest.fixture(autouse=True)
def jour_fige(monkeypatch):
    monkeypatch.setattr(cal, 'jour_local', lambda instant=None: AUJOURDHUI)


def compte(nom, role, **perimetre):
    c = Compte.objects.create_user(nom, f'{nom}@example.invalid', 'mdp-test-123')
    Nomination.objects.create(compte=c, role=role, **perimetre)
    return c


@pytest.fixture
def monde(db):
    coordination = Province.objects.create(nom='Coordination fictive', code='KZ')
    antenne = Antenne.objects.create(nom='Antenne Un', code='AN1', coordination=coordination)
    config = ConfigPreinscriptionAntenne.objects.create(antenne=antenne, actif=True, capacite_jour=5, adresse_bureau='1 avenue fictive')
    return {'antenne': antenne, 'config': config, 'vn': compte('vn', 'VN'), 'va': compte('va', 'VA', antenne=antenne)}


def rdv(antenne, jour, ordre=1):
    return Preinscription.objects.create(antenne=antenne, nom='Fictif', prenom='Test', genre='homme', date_naissance=date(1990, 1, 1),
                                         telephone='+243812345678', qualite='motard', rendez_vous=jour, ordre=ordre, etat='programmee',
                                         empreinte_doublon='x' * 64, consentement_le=datetime(2026, 12, 1, tzinfo=timezone.utc))


def annuel(libelle='Fête fictive', jour=date(2026, 12, 14)):
    return JourFerme.objects.create(date=jour, antenne=None, libelle=libelle, annuel=True)


# ---------------------------------------------------------------- données préchargées (migration 0079)

def test_F17b_neuf_feries_precharges_deviennent_annuels_sans_limite(db):
    lignes = JourFerme.objects.filter(antenne__isnull=True, cree_par__isnull=True)
    assert lignes.count() == 9 and all(ligne.annuel and ligne.date.year == 2026 for ligne in lignes)
    for annee in (2027, 2040, 2100):  # plus d'arrêt en 2032
        fermes = cal.jours_fermes(None, date(annee, 1, 1), date(annee, 12, 31))
        assert {date(annee, 1, 1), date(annee, 6, 30), date(annee, 8, 1), date(annee, 12, 25)} <= fermes
        assert date(annee, 4, 6) not in fermes and date(annee, 8, 2) not in fermes and len(fermes) == 9


def test_F17b_annuel_ne_ferme_pas_avant_son_annee_de_depart(monde):
    annuel(jour=date(2028, 3, 3), libelle='Dès 2028')
    assert date(2027, 3, 3) not in cal.jours_fermes(monde['antenne'].pk, date(2027, 1, 1), date(2027, 12, 31))
    assert date(2029, 3, 3) in cal.jours_fermes(monde['antenne'].pk, date(2029, 1, 1), date(2029, 12, 31))


# ---------------------------------------------------------------- ajout

def test_F17b_ajout_annuel_ferme_chaque_annee_et_journalise(monde):
    ferie, rapports = cal.ajouter_ferie(monde['vn'], date(2026, 12, 14), 'Fête fictive', annuel=True)
    assert ferie.annuel and ferie.antenne_id is None and rapports == []
    assert cal.est_ouvrable(monde['config'], date(2026, 12, 15)) and not cal.est_ouvrable(monde['config'], date(2029, 12, 14).replace(day=14)) \
        or date(2029, 12, 14).weekday() == 4  # le 14/12/2029 est un vendredi : fermé
    for annee in (2026, 2027, 2035):
        assert date(annee, 12, 14) in cal.jours_fermes(monde['antenne'].pk, date(annee, 12, 1), date(annee, 12, 31))
    ligne = JournalAction.objects.get(action='creation', objet_libelle='Fête fictive')
    assert ligne.apres['annuel'] is True and ligne.auteur_id == monde['vn'].pk


def test_F17b_doublons_ponctuel_annuel_refuses(monde):
    cal.ajouter_ferie(monde['vn'], date(2026, 12, 20), 'Annuel', annuel=True)
    with pytest.raises(cal.DonneesAccueilInvalides):  # annuel déjà présent le 20/12
        cal.ajouter_ferie(monde['vn'], date(2027, 12, 20), 'Doublon annuel', annuel=True)
    with pytest.raises(cal.DonneesAccueilInvalides):  # annuel déjà présent le 25/12 (préchargé)
        cal.ajouter_ferie(monde['vn'], date(2026, 12, 25), 'Noël bis', annuel=True)
    with pytest.raises(cal.DonneesAccueilInvalides):  # ponctuel un jour déjà couvert par un annuel (25/12/2027, samedi)
        cal.ajouter_ferie(monde['vn'], date(2027, 12, 25), 'Noël ponctuel')


def test_F17b_annuel_recouvrant_un_ponctuel_futur_refuse(monde):
    JourFerme.objects.create(date=date(2027, 12, 8), antenne=None, libelle='Ponctuel 2027')
    with pytest.raises(cal.DonneesAccueilInvalides):
        cal.ajouter_ferie(monde['vn'], date(2026, 12, 8), 'Annuel', annuel=True)


def test_F17b_29_fevrier_annuel_refuse_mais_ponctuel_accepte(monde):
    with pytest.raises(cal.DonneesAccueilInvalides) as erreur:
        cal.ajouter_ferie(monde['vn'], date(2028, 2, 29), 'Bissextile', annuel=True)
    assert 'date' in erreur.value.erreurs
    ferie, _r = cal.ajouter_ferie(monde['vn'], date(2028, 2, 29), 'Bissextile')
    assert not ferie.annuel


def test_F17b_annuel_un_dimanche_accepte_et_ponctuel_refuse(monde):
    dimanche = date(2026, 12, 6)
    cal.ajouter_ferie(monde['vn'], dimanche, 'Fête dimanche', annuel=True)
    with pytest.raises(cal.DonneesAccueilInvalides):
        cal.ajouter_ferie(monde['vn'], date(2026, 12, 13), 'Ponctuel dimanche')


def test_F17b_ajout_annuel_dans_le_passe_ou_sans_droit_refuse(monde):
    with pytest.raises(cal.DonneesAccueilInvalides):
        cal.ajouter_ferie(monde['vn'], date(2026, 11, 1), 'Passé', annuel=True)
    with pytest.raises(PermissionDenied):
        cal.ajouter_ferie(monde['va'], date(2026, 12, 14), 'Sans droit', annuel=True)
    assert not JourFerme.objects.filter(libelle__in=['Passé', 'Sans droit']).exists()


# ---------------------------------------------------------------- reprogrammation de la prochaine occurrence

def test_F17b_ajout_annuel_reprogramme_les_rendez_vous_de_la_prochaine_occurrence(monde):
    lundi = date(2026, 12, 14)
    pre = rdv(monde['antenne'], lundi)
    _ferie, rapports = cal.ajouter_ferie(monde['vn'], lundi, 'Fête fictive', annuel=True)
    assert sum(r['deplaces'] for r in rapports) == 1
    pre.refresh_from_db()
    assert pre.rendez_vous == date(2026, 12, 15) and pre.rendez_vous_initial == lundi


# ---------------------------------------------------------------- lever pour une année

def test_F17b_lever_pour_une_annee_ne_touche_pas_les_autres(monde):
    ferie = annuel(jour=date(2026, 12, 14))
    exception = cal.lever_ferie_annee(monde['vn'], ferie, 2027)
    assert exception.annee == 2027
    assert date(2027, 12, 14) not in cal.jours_fermes(monde['antenne'].pk, date(2027, 12, 1), date(2027, 12, 31))
    for annee in (2026, 2028, 2029):
        assert date(annee, 12, 14) in cal.jours_fermes(monde['antenne'].pk, date(annee, 12, 1), date(annee, 12, 31))
    assert JourFerme.objects.filter(pk=ferie.pk).exists()
    assert cal.ferie_national_du(date(2027, 12, 14)) is None and cal.ferie_national_du(date(2028, 12, 14)) == ferie
    ligne = JournalAction.objects.get(action='modification', objet_libelle='Fête fictive')
    assert ligne.avant == {'annee': 2027, 'ferie': True} and ligne.apres == {'annee': 2027, 'ferie': False}


def test_F17b_lever_refus(monde):
    ferie = annuel(jour=date(2026, 12, 14))
    with pytest.raises(PermissionDenied):
        cal.lever_ferie_annee(monde['va'], ferie, 2027)
    cal.lever_ferie_annee(monde['vn'], ferie, 2027)
    for annee in (2027, 2025, 'abc', None):  # déjà levée, avant le départ, invalide
        with pytest.raises(cal.DonneesAccueilInvalides):
            cal.lever_ferie_annee(monde['vn'], ferie, annee)
    ponctuel = JourFerme.objects.create(date=date(2027, 5, 5), antenne=None, libelle='Ponctuel')
    with pytest.raises(cal.DonneesAccueilInvalides):
        cal.lever_ferie_annee(monde['vn'], ponctuel, 2027)
    passe = annuel(libelle='Passé', jour=date(2026, 3, 3))
    with pytest.raises(cal.DonneesAccueilInvalides):  # 03/03/2026 est passé
        cal.lever_ferie_annee(monde['vn'], passe, 2026)
    assert ExceptionFerie.objects.count() == 1


def test_F17b_retablir_une_annee_reprogramme_les_rendez_vous(monde):
    ferie = annuel(jour=date(2026, 12, 14))
    cal.lever_ferie_annee(monde['vn'], ferie, 2026)
    assert cal.est_ouvrable(monde['config'], date(2026, 12, 14))
    pre = rdv(monde['antenne'], date(2026, 12, 14))
    rapports = cal.retablir_ferie_annee(monde['vn'], ferie, 2026)
    pre.refresh_from_db()
    assert sum(r['deplaces'] for r in rapports) == 1 and pre.rendez_vous == date(2026, 12, 15)
    assert not ExceptionFerie.objects.exists()
    with pytest.raises(cal.DonneesAccueilInvalides):  # plus levée
        cal.retablir_ferie_annee(monde['vn'], ferie, 2026)


def test_F17b_retirer_un_annuel_le_retire_pour_toutes_les_annees(monde):
    ferie = annuel()
    cal.lever_ferie_annee(monde['vn'], ferie, 2027)
    cal.retirer_ferie(monde['vn'], ferie)
    assert not JourFerme.objects.filter(pk=ferie.pk).exists() and not ExceptionFerie.objects.exists()
    assert date(2028, 12, 14) not in cal.jours_fermes(monde['antenne'].pk, date(2028, 12, 1), date(2028, 12, 31))


# ---------------------------------------------------------------- écrans

def test_F17b_ecrans_prochaine_occurrence_et_ferie_du_jour(monde):
    ferie = annuel(jour=date(2026, 12, 14))
    cal.lever_ferie_annee(monde['vn'], ferie, 2026)
    prochain = ecrans.prochain_ferie_national(AUJOURDHUI)
    assert prochain.date == date(2026, 12, 25) and prochain.libelle == 'Noël'  # le 14/12/2026 est levé
    ligne = next(f for f in ecrans.feries_annuels(AUJOURDHUI) if f.pk == ferie.pk)
    assert ligne.prochaine_date == date(2027, 12, 14) and ligne.annees_levees == [2026]
    assert ecrans.ferie_du_jour(monde['antenne'], date(2027, 12, 14)) == ferie
    assert ecrans.ferie_du_jour(monde['antenne'], date(2026, 12, 14)) is None
    assert ecrans.ferie_du_jour(monde['antenne'], date(2030, 6, 30)).libelle == "Fête de l'indépendance"
    assert [f.annuel for f in ecrans.feries_annuels(AUJOURDHUI)][0] is True


def test_F17b_vue_liste_ajout_lever_et_retablir(client, monde):
    from django.urls import reverse
    client.force_login(monde['vn'])
    reponse = client.get(reverse('jours-feries'))
    assert reponse.status_code == 200 and reponse.context['periode'] == 'annuels' and reponse.context['nb_annuels'] == 9
    premier = reponse.context['page_obj'][0]
    assert premier.prochaine_date == date(2026, 12, 25) and hasattr(premier, 'annees_levees')
    assert client.get(reverse('jours-feries'), {'periode': 'avenir'}).context['periode'] == 'avenir'
    # ajout : la case « annuel » absente donne un ponctuel, cochée un annuel
    assert client.post(reverse('jour-ferie-ajouter'), {'date': '2026-12-16', 'libelle': 'Ponctuel'}).status_code == 302
    assert client.post(reverse('jour-ferie-ajouter'), {'date': '2026-12-17', 'libelle': 'Annuel', 'annuel': 'on'}).status_code == 302
    assert JourFerme.objects.get(libelle='Ponctuel').annuel is False and JourFerme.objects.get(libelle='Annuel').annuel is True
    ferie = JourFerme.objects.get(libelle='Annuel')
    assert client.post(reverse('jour-ferie-lever', args=[ferie.pk]), {'annee': '2027'}).status_code == 302
    assert ExceptionFerie.objects.filter(jour=ferie, annee=2027).exists()
    assert client.post(reverse('jour-ferie-lever', args=[ferie.pk]), {'annee': '2027'}, HTTP_HX_REQUEST='true').status_code in (422, 200)
    assert client.post(reverse('jour-ferie-retablir', args=[ferie.pk]), {'annee': '2027'}).status_code == 302
    assert not ExceptionFerie.objects.exists()
    assert client.get(reverse('jour-ferie-retablir', args=[ferie.pk])).status_code == 405
    ponctuel = JourFerme.objects.get(libelle='Ponctuel')
    assert client.post(reverse('jour-ferie-lever', args=[ponctuel.pk]), {'annee': '2027'}).status_code == 404


def test_F17b_vue_lever_refusee_sans_le_role(client, monde):
    from django.urls import reverse
    ferie = annuel()
    client.force_login(monde['va'])
    assert client.post(reverse('jour-ferie-lever', args=[ferie.pk]), {'annee': '2027'}).status_code == 403
    assert client.post(reverse('jour-ferie-retablir', args=[ferie.pk]), {'annee': '2027'}).status_code == 403
    assert not ExceptionFerie.objects.exists()


@pytest.mark.parametrize('annee', [10**30, 99999, 1, '9' * 40, 'abc'])
def test_F17b_levee_annee_enorme_ou_hors_bornes_refusee_proprement(monde, annee):
    ferie = annuel(jour=date(2026, 12, 14), libelle='Borne')
    with pytest.raises(cal.DonneesAccueilInvalides) as e:
        cal.lever_ferie_annee(monde['vn'], ferie, annee)
    assert 'annee' in e.value.args[0]
