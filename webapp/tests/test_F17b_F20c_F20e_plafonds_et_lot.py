"""Corrections de l'audit du lot « pré-enregistrement » : plafond de dépôts par antenne (E1), annulation en lot d'une plage horaire, doublon
d'identité et téléphone partagé (M1), membre hors périmètre (M2), pièces en panne (M5), verrous et essais bornés (F1), absence, reprogrammation.

Les noms contiennent F17, F17b, F20c ou F20e pour que ``pytest -k`` les trouve. Dates : le 2026-12-04 est un vendredi (voir test_F20b_preinscriptions).
"""
from datetime import date, datetime, timedelta, timezone as fuseau_utc

import pytest
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import OperationalError, connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from compte.models import JournalAction
from coptapp.models import ConfigPreinscriptionAntenne, JourFerme, Membre, Preinscription
from coptapp.services import calendrier_antenne as cal
from coptapp.services import preinscriptions as svc
from tests.test_F20b_preinscriptions import LUNDI, VENDREDI, compte, deposer, donnees, kinshasa, monde, stockage  # noqa: F401
from tests.test_plan_url import hachage_rapide  # noqa: F401
from tests.utiles_compression import jpeg


# ---------------------------------------------------------------- E1 : plafond de dépôts reçus par antenne et par jour

def test_F20c_plafond_par_antenne_refuse_au_dela_de_la_capacite_du_jour(monde, settings):
    settings.PREINSCRIPTION_DEPOTS_JOUR_FACTEUR = 1  # facteur 1 : plafond = capacité du jour:
    deposer(0), deposer(1)  # capacité 2, facteur 1 par défaut
    with pytest.raises(svc.PlafondAntenneAtteint) as e:
        deposer(2)
    assert isinstance(e.value, svc.AgendaComplet)  # l'API répond 409 « complet »
    assert Preinscription.objects.count() == 2


def test_F20c_plafond_par_antenne_ne_libere_pas_de_place_a_l_annulation(monde, settings):
    settings.PREINSCRIPTION_DEPOTS_JOUR_FACTEUR = 1  # facteur 1 : plafond = capacité du jour:
    r = deposer(0)
    deposer(1)
    svc.annuler_preinscription(r.code, '+243 81 000 00 00', instant=VENDREDI)
    with pytest.raises(svc.PlafondAntenneAtteint):  # déposer, annuler, recommencer ne contourne pas le plafond
        deposer(2)


def test_F20c_plafond_par_antenne_est_propre_a_l_antenne_et_au_jour(monde, settings):
    settings.PREINSCRIPTION_DEPOTS_JOUR_FACTEUR = 1  # facteur 1 : plafond = capacité du jour:
    ConfigPreinscriptionAntenne.objects.create(antenne=monde['autre'], actif=True, capacite_jour=1, adresse_bureau='2 avenue fictive')
    deposer(0), deposer(1)
    assert deposer(2, antenne='AN2', coordination='KZ').antenne == monde['autre']  # une autre antenne n'est pas touchée
    with pytest.raises(svc.PlafondAntenneAtteint):
        deposer(3, antenne='AN2', coordination='KZ')
    assert deposer(4, instant=kinshasa(2026, 12, 7)).rendez_vous  # le lundi suivant, un nouveau jour de plafond


def test_F20c_plafond_par_antenne_passe_avant_le_plafond_global(monde, settings):
    settings.PREINSCRIPTION_DEPOTS_JOUR_FACTEUR = 1
    settings.PREINSCRIPTION_DEPOTS_PAR_HEURE = 1
    with pytest.raises(svc.PlafondAntenneAtteint):
        ConfigPreinscriptionAntenne.objects.filter(pk=monde['config'].pk).update(capacite_jour=1)
        deposer(0)
        deposer(1)  # l'antenne est servie (1 dépôt) : c'est son plafond qui parle, pas le global (1 par heure aussi)
    ConfigPreinscriptionAntenne.objects.filter(pk=monde['config'].pk).update(capacite_jour=50)
    with pytest.raises(svc.PlafondHoraireAtteint):
        deposer(3)


def test_F20c_facteur_du_plafond_reglable(monde, settings):
    settings.PREINSCRIPTION_DEPOTS_JOUR_FACTEUR = 2
    for i in range(4):
        deposer(i)
    with pytest.raises(svc.PlafondAntenneAtteint):
        deposer(4)


def test_F20c_facteur_par_defaut_5_laisse_deborder_vers_le_jour_suivant(monde):
    from django.conf import settings as reglages
    assert reglages.PREINSCRIPTION_DEPOTS_JOUR_FACTEUR == 5  # défaut : jusqu'à 5 x la capacité du jour (2) = 10 dépôts reçus par jour
    rendez_vous = [deposer(i).rendez_vous for i in range(10)]
    assert rendez_vous.count(LUNDI) == 2 and len(set(rendez_vous)) == 5  # au-delà de la capacité : report au jour ouvrable suivant
    with pytest.raises(svc.PlafondAntenneAtteint):
        deposer(10)


def test_F20c_plafond_global_par_defaut_releve_a_600():
    from django.conf import settings as reglages
    assert reglages.PREINSCRIPTION_DEPOTS_PAR_HEURE == 600


# ---------------------------------------------------------------- annulation en lot d'une plage horaire

def _plage(jour=date(2026, 12, 4), de=(9, 0), a=(10, 0)):
    return (datetime(jour.year, jour.month, jour.day, de[0] - 1, de[1], tzinfo=fuseau_utc.utc),
            datetime(jour.year, jour.month, jour.day, a[0] - 1, a[1], tzinfo=fuseau_utc.utc))


@pytest.fixture
def depots_du_matin(monde, settings):
    settings.PREINSCRIPTION_DEPOTS_JOUR_FACTEUR = 50
    return [deposer(i, instant=kinshasa(2026, 12, 4, h)) for i, h in enumerate((8, 9, 9, 10))]


def test_F20e_annuler_plage_annule_seulement_la_plage_et_journalise(monde, depots_du_matin):
    debut, fin = _plage()
    assert svc.annuler_plage(monde['va'], monde['antenne'], debut, fin, 'Dépôts en rafale') == 2
    etats = [Preinscription.objects.get(pk=r.preinscription.pk).etat for r in depots_du_matin]
    assert etats == ['programmee', 'annulee', 'annulee', 'programmee']
    assert JournalAction.objects.filter(motif='Dépôts en rafale').count() == 2
    assert JournalAction.objects.filter(motif__startswith='Annulation en lot').count() == 1
    assert Preinscription.objects.get(pk=depots_du_matin[1].preinscription.pk).motif == 'Dépôts en rafale'


def test_F20e_annuler_plage_ne_touche_jamais_une_confirmee(monde, depots_du_matin):
    Preinscription.objects.filter(pk=depots_du_matin[1].preinscription.pk).update(etat='confirmee')
    debut, fin = _plage()
    assert svc.annuler_plage(monde['va'], monde['antenne'], debut, fin, 'Rafale') == 1


def test_F20e_annuler_plage_droits_motif_et_plage(monde, depots_du_matin):
    debut, fin = _plage()
    for sans_droit in (monde['at'], monde['va2'], monde['vi']):
        with pytest.raises(PermissionDenied):
            svc.annuler_plage(sans_droit, monde['antenne'], debut, fin, 'Rafale')
    for avec_droit in (monde['vp'], monde['vn']):
        assert svc.annuler_plage(avec_droit, monde['antenne'], debut + timedelta(hours=5), debut + timedelta(hours=6), 'Rafale') == 0
    with pytest.raises(svc.MotifRequis):
        svc.annuler_plage(monde['va'], monde['antenne'], debut, fin, '  ')
    with pytest.raises(svc.PlageInvalide):
        svc.annuler_plage(monde['va'], monde['antenne'], fin, debut, 'Rafale')
    assert not Preinscription.objects.filter(etat='annulee').exists()


def test_F20e_annuler_plage_vue_post_modale_et_droits(client, monde, depots_du_matin, hachage_rapide):
    url = reverse('rendez-vous-annuler-plage', args=[monde['antenne'].pk])
    client.force_login(monde['at'])
    assert client.get(url).status_code == 403 and client.post(url, {}).status_code == 403
    client.force_login(monde['va2'])
    assert client.get(url).status_code == 404  # hors périmètre
    client.force_login(monde['va'])
    assert client.get(url).status_code == 200
    donnees_post = {'jour': '2026-12-04', 'de': '09:00', 'a': '10:00', 'motif': ''}
    r = client.post(url, donnees_post)  # motif absent : la modale reste ouverte, rien n'est annulé
    assert r.status_code == 422 and not Preinscription.objects.filter(etat='annulee').exists()
    r = client.post(url, {**donnees_post, 'motif': 'Dépôts en rafale'}, HTTP_HX_REQUEST='true')
    assert r.status_code == 204 and Preinscription.objects.filter(etat='annulee').count() == 2


def test_F20e_annuler_plage_exige_le_csrf_et_le_get_n_ecrit_rien(monde, depots_du_matin, hachage_rapide):
    from django.test import Client
    strict = Client(enforce_csrf_checks=True)
    strict.force_login(monde['va'])
    url = reverse('rendez-vous-annuler-plage', args=[monde['antenne'].pk])
    assert strict.post(url, {'jour': '2026-12-04', 'de': '09:00', 'a': '10:00', 'motif': 'x'}).status_code == 403
    strict.get(url)
    assert not Preinscription.objects.filter(etat='annulee').exists()


# ---------------------------------------------------------------- M1 : doublon d'identité seulement

def test_F20b_doublon_ne_depend_que_de_l_identite(monde, settings):
    settings.PREINSCRIPTION_DEPOTS_JOUR_FACTEUR = 10
    svc.recevoir_preinscription(donnees(), instant=VENDREDI)
    with pytest.raises(svc.DoublonPreinscription) as e:
        svc.recevoir_preinscription(donnees(nom='MUKENDI', prenom='jean', telephone='0812345678'), instant=VENDREDI)
    assert 'téléphone' not in str(e.value).lower()
    svc.recevoir_preinscription(donnees(prenom='Joseph'), instant=VENDREDI)  # même téléphone, autre identité : accepté


# ---------------------------------------------------------------- M2 : membre hors périmètre

def _depot_avec_membre_ailleurs(monde):
    membre = Membre.objects.create(nom='Kalala Mukendi Jean', date_naissance=date(1990, 5, 17), telephone='+243812345678',
                                   antenne=monde['autre'], province=monde['coordination'])
    r = svc.recevoir_preinscription(donnees(), instant=VENDREDI)
    assert r.doublon_membre
    return membre, r.preinscription


def test_F20d_membre_hors_perimetre_montre_seulement_une_autre_antenne(client, monde, hachage_rapide):
    membre, pre = _depot_avec_membre_ailleurs(monde)
    ident = membre.identifiant or membre.identifiant_mbr
    assert ident
    client.force_login(monde['va'])  # son périmètre : l'antenne Un ; le membre est à l'antenne Deux
    liste = client.get(reverse('rendez-vous-jour', args=[monde['antenne'].pk]) + f'?jour={pre.rendez_vous:%Y-%m-%d}').content.decode()
    assert 'autre antenne' in liste and ident not in liste and 'Antenne Deux' not in liste
    modale = client.get(reverse('rendez-vous-confirmer', args=[pre.pk])).content.decode()
    assert 'autre antenne' in modale and ident not in modale and 'Antenne Deux' not in modale
    refus = client.post(reverse('rendez-vous-confirmer', args=[pre.pk]), {'originaux_vus': 'on'}).content.decode()
    assert ident not in refus


def test_F20d_membre_dans_le_perimetre_garde_l_identifiant_et_le_lien(client, monde, hachage_rapide):
    membre, pre = _depot_avec_membre_ailleurs(monde)
    client.force_login(monde['vp'])  # la coordination voit les deux antennes
    liste = client.get(reverse('rendez-vous-jour', args=[monde['antenne'].pk]) + f'?jour={pre.rendez_vous:%Y-%m-%d}').content.decode()
    assert (membre.identifiant or membre.identifiant_mbr) in liste and reverse('membre-view', args=[membre.pk]) in liste


def test_F20d_telephone_partage_signale_a_l_agent(client, monde, hachage_rapide, settings):
    settings.PREINSCRIPTION_DEPOTS_JOUR_FACTEUR = 10
    svc.recevoir_preinscription(donnees(), instant=VENDREDI)
    r = svc.recevoir_preinscription(donnees(prenom='Joseph'), instant=VENDREDI)
    client.force_login(monde['va'])
    liste = client.get(reverse('rendez-vous-jour', args=[monde['antenne'].pk]) + f'?jour={r.rendez_vous:%Y-%m-%d}').content.decode()
    assert 'Téléphone partagé' in liste


# ---------------------------------------------------------------- M5 : pièces en panne

def test_F20b_panne_de_vignette_journalisee_le_depot_reste_valable(monde, monkeypatch, caplog):
    from coptapp.services import compression

    def panne(*a, **k):
        raise RuntimeError('disque plein')
    monkeypatch.setattr(compression, 'vignette', panne)
    photo = SimpleUploadedFile('p.jpg', jpeg(), content_type='image/jpeg')
    with caplog.at_level('ERROR'):
        r = svc.recevoir_preinscription(donnees(), {'photo': photo}, instant=VENDREDI)
    assert r.code and Preinscription.objects.get(pk=r.preinscription.pk).photo  # la photo reste, sans vignette
    assert 'Vignette de pré-enregistrement non enregistrée' in caplog.text and 'Mukendi' not in caplog.text


def test_F20b_panne_de_stockage_ne_perd_pas_le_depot(monde, monkeypatch, caplog):
    from django.db.models.fields.files import FieldFile

    def panne(*a, **k):
        raise RuntimeError('stockage indisponible')
    monkeypatch.setattr(FieldFile, 'save', panne)
    photo = SimpleUploadedFile('p.jpg', jpeg(), content_type='image/jpeg')
    with caplog.at_level('ERROR'):
        r = svc.recevoir_preinscription(donnees(), {'photo': photo}, instant=VENDREDI)
    assert Preinscription.objects.filter(pk=r.preinscription.pk).exists() and not Preinscription.objects.get(pk=r.preinscription.pk).photo
    assert 'Pièce de pré-enregistrement non enregistrée' in caplog.text


def test_F20b_les_images_ne_sont_compressees_qu_apres_les_controles(monde, monkeypatch, settings):
    settings.PREINSCRIPTION_DEPOTS_JOUR_FACTEUR = 1  # capacité 2 : le 3e dépôt de la journée atteint le plafond de l'antenne
    from coptapp.services import compression
    appels = []
    reel = compression.compresser
    monkeypatch.setattr(compression, 'compresser', lambda *a, **k: appels.append(1) or reel(*a, **k))
    deposer(0), deposer(1)
    with pytest.raises(svc.DoublonPreinscription):
        svc.recevoir_preinscription(donnees(nom='NomA', telephone='+243810000000'),
                                    {'photo': SimpleUploadedFile('q.jpg', jpeg(), content_type='image/jpeg')}, instant=VENDREDI)
    with pytest.raises(svc.PlafondAntenneAtteint):
        svc.recevoir_preinscription(donnees(nom='Autre', telephone='+243 82 000 00 09'),
                                    {'photo': SimpleUploadedFile('p.jpg', jpeg(), content_type='image/jpeg')}, instant=VENDREDI)
    assert appels == []


# ---------------------------------------------------------------- F1 : verrous et essais bornés

def test_F17_creation_concurrente_de_la_configuration_relit_la_ligne_gagnante(monde, monkeypatch):
    gagnante = ConfigPreinscriptionAntenne.objects.create(antenne=monde['autre'])
    gestionnaire = ConfigPreinscriptionAntenne.objects
    reel = gestionnaire.filter
    appels = []

    class Vide:
        def first(self):
            return None

    def filtre(*a, **k):
        appels.append(1)
        return Vide() if len(appels) == 1 else reel(*a, **k)
    monkeypatch.setattr(gestionnaire, 'filter', filtre)
    assert cal.config_de(monde['autre'], creer=True).pk == gagnante.pk
    assert ConfigPreinscriptionAntenne.objects.filter(antenne=monde['autre']).count() == 1


def test_F20c_base_verrouillee_nouvel_essai_borne_puis_service_occupe(monde, monkeypatch):
    reel = Preinscription.objects.create
    echecs = {'n': 0}

    def verrouille(*a, **k):
        echecs['n'] += 1
        if echecs['n'] <= 2:
            raise OperationalError('database is locked')
        return reel(*a, **k)
    monkeypatch.setattr(svc.time, 'sleep', lambda s: None)
    monkeypatch.setattr(Preinscription.objects, 'create', verrouille)
    assert deposer(0).code and echecs['n'] == 3  # deux verrous, puis le dépôt passe

    def toujours(*a, **k):
        raise OperationalError('database is locked')
    monkeypatch.setattr(Preinscription.objects, 'create', toujours)
    with pytest.raises(svc.ServiceOccupe):
        deposer(1)


# ---------------------------------------------------------------- relecteur

def test_F20e_absent_seulement_le_jour_du_rendez_vous_ou_apres(monde, settings):
    settings.PREINSCRIPTION_DEPOTS_JOUR_FACTEUR = 10
    pre = deposer(0).preinscription  # rendez-vous le lundi 7
    with pytest.raises(svc.NonModifiable):
        svc.marquer_absente(monde['va'], pre, instant=VENDREDI)
    assert svc.marquer_absente(monde['va'], pre, instant=kinshasa(2026, 12, 7, 15)).etat == 'absente'


def test_F17_accueil_actif_exige_une_adresse_meme_pour_un_autre_reglage(monde):
    ConfigPreinscriptionAntenne.objects.filter(pk=monde['config'].pk).update(adresse_bureau='')
    with pytest.raises(cal.DonneesAccueilInvalides) as e:
        cal.configurer_accueil(monde['va'], monde['antenne'], {'capacite_jour': 10})
    assert 'adresse_bureau' in e.value.erreurs
    cal.configurer_accueil(monde['va'], monde['antenne'], {'actif': False, 'capacite_jour': 10})  # fermé : pas d'adresse exigée


def test_F20c_reprogrammation_lit_les_jours_fermes_une_seule_fois(monde, settings):
    settings.PREINSCRIPTION_DEPOTS_JOUR_FACTEUR = 50
    ConfigPreinscriptionAntenne.objects.filter(pk=monde['config'].pk).update(capacite_jour=3)
    for i in range(3):
        deposer(i)
    with CaptureQueriesContext(connection) as requetes:
        cal.ajouter_fermeture(monde['va'], monde['antenne'], LUNDI, 'Formation')
    lectures = [q for q in requetes if 'coptapp_jourferme' in q['sql'] and q['sql'].lstrip().upper().startswith('SELECT')]
    assert len(lectures) <= 4  # contrôle de doublon + une lecture pour toute la reprogrammation
    assert not Preinscription.objects.filter(rendez_vous=LUNDI, etat='programmee').exists()


def test_F17b_jours_feries_precharges_sans_6_avril_ni_2_aout(db):  # 9 dates fixes (0078) ; d'autres migrations peuvent en ajouter (ex. 31 décembre)
    dates = cal.jours_fermes(None, date(2027, 1, 1), date(2027, 12, 31))  # 9 fériés annuels (0079) : valables toute année
    assert date(2027, 8, 1) in dates and date(2027, 4, 6) not in dates and date(2027, 8, 2) not in dates and len(dates) >= 9


def test_F17b_pieces_a_apporter_en_codes_et_libelles_dans_le_meme_ordre():
    assert svc.codes_pieces_a_apporter('motard') == ['piece_identite', 'jeton_residence', 'photo', 'permis']
    assert svc.codes_pieces_a_apporter('proprietaire') == ['piece_identite', 'jeton_residence', 'photo']
    assert [svc.LIBELLES_PIECES[c] for c in svc.codes_pieces_a_apporter('les_deux')] == svc.pieces_a_apporter('les_deux')
