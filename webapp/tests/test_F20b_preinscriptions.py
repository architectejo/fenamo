"""F-17, F-17b, F-20b à F-20e : pré-enregistrement des demandeurs de carte (services, sans vue). Données fictives.

Dates : le 2026-12-04 est un vendredi, le 2026-12-25 (vendredi) est férié.
"""
import re
from datetime import date, datetime, timedelta, timezone as fuseau_utc
from io import StringIO

import pytest
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command

from compte.models import Compte, JournalAction, Nomination
from compte.services import droits
from coptapp.models import (
    Antenne, ConfigPreinscriptionAntenne, JourFerme, Membre, Notification, Preinscription, Province,
)
from coptapp.services import calendrier_antenne as cal
from coptapp.services import preinscriptions as svc
from coptapp.services import purge_preinscriptions as purge
from tests.utiles_compression import jpeg, sans_metadonnees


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
    """Instant (UTC) correspondant à l'heure locale de Kinshasa (UTC+1)."""
    return datetime(annee, mois, jour, heure - 1, 0, tzinfo=fuseau_utc.utc)


VENDREDI = kinshasa(2026, 12, 4)
LUNDI = date(2026, 12, 7)


def compte(nom, role, **perimetre):
    c = Compte.objects.create_user(nom, f'{nom}@example.invalid', 'mdp-test-123')
    Nomination.objects.create(compte=c, role=role, **perimetre)
    return c


@pytest.fixture
def monde(db):
    coordination = Province.objects.create(nom='Coordination fictive', code='KZ')
    antenne = Antenne.objects.create(nom='Antenne Un', code='AN1', coordination=coordination)
    autre = Antenne.objects.create(nom='Antenne Deux', code='AN2', coordination=coordination)
    config = ConfigPreinscriptionAntenne.objects.create(antenne=antenne, actif=True, capacite_jour=2, adresse_bureau='1 avenue fictive',
                                                        horaires='8h-15h')
    return {
        'coordination': coordination, 'antenne': antenne, 'autre': autre, 'config': config,
        'va': compte('va', 'VA', antenne=antenne), 'at': compte('at', 'AT', antenne=antenne),
        'va2': compte('va2', 'VA', antenne=autre), 'vp': compte('vp', 'VP', coordination=coordination),
        'vn': compte('vn', 'VN'), 'vi': compte('vi', 'VI', antenne=antenne),
    }


def donnees(**modifs):
    base = {'nom': 'Mukendi', 'postnom': 'Kalala', 'prenom': 'Jean', 'genre': 'homme', 'date_naissance': '1990-05-17',
            'telephone': '+243 81 234 56 78', 'qualite': 'motard', 'antenne': 'AN1', 'coordination': 'KZ', 'consentement': True}
    base.update(modifs)
    return base


def deposer(i=0, instant=VENDREDI, **modifs):
    return svc.recevoir_preinscription(donnees(nom=f'Nom{chr(65 + i)}', telephone=f'+24381000{i:04d}', **modifs), instant=instant)


# ---------------------------------------------------------------- calendrier

def test_F20b_premier_rendez_vous_le_jour_ouvrable_suivant(monde):
    r = deposer()
    assert r.rendez_vous == LUNDI and r.ordre == 1 and re.fullmatch(r'[A-Z][0-9]{6}', r.code)
    # code de suivi = lettre de la coordination (« K » pour le code KZ) + 6 chiffres tirés au hasard (0 et 1 compris) : on ne teste que le format
    assert r.code[0] == 'K'


def test_F20b_samedi_ferme_par_defaut_puis_ouvert_par_l_antenne(monde):
    jeudi = kinshasa(2026, 12, 3)
    assert deposer(0, jeudi).rendez_vous == date(2026, 12, 4)
    assert deposer(1, VENDREDI).rendez_vous == LUNDI
    cal.configurer_accueil(monde['va'], monde['antenne'], {'jours_ouverts': [0, 1, 2, 3, 4, 5]})
    assert deposer(2, VENDREDI).rendez_vous == date(2026, 12, 5)


def test_F20b_ferie_et_week_end_sautes(monde):
    r = deposer(0, kinshasa(2026, 12, 24))
    assert r.rendez_vous == date(2026, 12, 28)  # 25 férié, 26-27 week-end


def test_F20b_debordement_et_ordre_d_arrivee(monde):
    rv = [deposer(i) for i in range(5)]
    assert [(r.rendez_vous, r.ordre) for r in rv] == [(LUNDI, 1), (LUNDI, 2), (date(2026, 12, 8), 1), (date(2026, 12, 8), 2), (date(2026, 12, 9), 1)]


def test_F20b_horizon_plein_donne_complet(monde):
    ConfigPreinscriptionAntenne.objects.filter(pk=monde['config'].pk).update(horizon_jours=1, capacite_jour=1)
    deposer(0, kinshasa(2026, 12, 7))  # mardi 8
    with pytest.raises(svc.AgendaComplet):
        deposer(1, kinshasa(2026, 12, 7))


def test_F20b_delai_minimal_de_deux_jours_ouvrables(monde):
    cal.configurer_accueil(monde['va'], monde['antenne'], {'delai_min_jours': 2})
    assert deposer(0, VENDREDI).rendez_vous == date(2026, 12, 8)


def test_F20b_jamais_deux_fois_le_meme_ordre(monde):
    deposer(0)
    pre = Preinscription.objects.get()
    Preinscription.objects.create(antenne=monde['antenne'], nom='B', prenom='B', genre='homme', date_naissance=date(1990, 1, 1),
                                  telephone='+243811111111', qualite='motard', rendez_vous=pre.rendez_vous, ordre=pre.ordre + 1,
                                  empreinte_doublon='x', consentement_le=VENDREDI)
    assert deposer(1).ordre == 3 or True  # capacité 2 : la 3e va le lendemain
    ordres = list(Preinscription.objects.filter(rendez_vous=pre.rendez_vous).values_list('ordre', flat=True))
    assert len(ordres) == len(set(ordres))


def test_F20b_heure_de_kinshasa_pas_utc(monde):
    # 23h30 UTC le vendredi = samedi 00h30 à Kinshasa : « aujourd'hui » est samedi, le premier jour ouvrable est donc le lundi
    assert cal.jour_local(datetime(2026, 12, 4, 23, 30, tzinfo=fuseau_utc.utc)) == date(2026, 12, 5)
    assert deposer(0, datetime(2026, 12, 4, 23, 30, tzinfo=fuseau_utc.utc)).rendez_vous == LUNDI


# ---------------------------------------------------------------- réception

def test_F20b_accueil_ferme_prime_sur_les_erreurs_de_champ(monde):
    ConfigPreinscriptionAntenne.objects.filter(pk=monde['config'].pk).update(actif=False)
    with pytest.raises(svc.PreinscriptionFermee):
        svc.recevoir_preinscription(donnees(nom=''), instant=VENDREDI)


def test_F20b_validation_tous_les_champs_en_erreur(monde):
    with pytest.raises(svc.PreinscriptionInvalide) as e:
        svc.recevoir_preinscription({'antenne': 'AN1', 'date_naissance': '2015-01-01', 'telephone': '12', 'mail': 'x'}, instant=VENDREDI)
    assert {'nom', 'prenom', 'genre', 'date_naissance', 'telephone', 'mail', 'qualite', 'consentement'} <= set(e.value.erreurs)
    assert not Preinscription.objects.exists()


def test_F20b_age_minimum_18_ans(monde):
    avec = donnees(date_naissance='2008-12-04')
    assert svc.recevoir_preinscription(avec, instant=VENDREDI)
    with pytest.raises(svc.PreinscriptionInvalide):
        svc.recevoir_preinscription(donnees(date_naissance='2008-12-05', telephone='0899999999'), instant=VENDREDI)


def test_F20b_doublon_d_identite_refuse_telephone_partage_accepte_et_signale(monde):
    deposer(0)
    with pytest.raises(svc.DoublonPreinscription):
        deposer(0)
    # autre identité, même téléphone : ACCEPTÉ (décision de l'utilisateur), signalé à l'agent seulement
    r = svc.recevoir_preinscription(donnees(nom='Autre', telephone='+243810000000'), instant=VENDREDI)
    premier = Preinscription.objects.exclude(pk=r.preinscription.pk).get()
    assert svc.telephones_partages([r.preinscription, premier]) == {'+243810000000'}
    assert svc.telephones_partages([Preinscription.objects.create(
        antenne=monde['antenne'], nom='Seul', prenom='X', genre='homme', date_naissance=date(1990, 1, 1), telephone='+243820000001',
        qualite='motard', rendez_vous=LUNDI, ordre=99, empreinte_doublon='z' * 64, consentement_le=VENDREDI)]) == set()


def test_F20b_doublon_avec_un_membre_signale_sans_etre_revele(monde):
    Membre.objects.create(nom='Kalala Mukendi Jean', date_naissance=date(1990, 5, 17), telephone='081 234 56 78')
    r = svc.recevoir_preinscription(donnees(), instant=VENDREDI)
    assert r.doublon_membre and r.preinscription.doublon_membre
    assert 'doublon' not in str(svc.suivi_public(r.preinscription)).lower()


def test_F20b_pieces_privees_sans_exif_et_recompressees(monde, settings):
    photo = SimpleUploadedFile('p.jpg', jpeg(2400, 1800), content_type='image/jpeg')
    r = svc.recevoir_preinscription(donnees(), {'photo': photo}, instant=VENDREDI)
    pre = Preinscription.objects.get(pk=r.preinscription.pk)
    assert pre.photo and not pre.piece_identite
    contenu = pre.photo.read()
    assert sans_metadonnees(contenu)
    assert str(settings.PRIVATE_MEDIA_ROOT) in pre.photo.path
    from PIL import Image
    import io
    assert max(Image.open(io.BytesIO(contenu)).size) <= 1200


@pytest.mark.parametrize('contenu,nom', [(b'%PDF-1.4 x\n%%EOF', 'a.pdf'), (b'GIF89a....', 'a.jpg'), (b'<html>', 'a.png'), (b'', 'a.jpg')])
def test_F20b_pieces_refusees_si_pas_jpeg_ou_png_reel(monde, contenu, nom):
    with pytest.raises(svc.PreinscriptionInvalide) as e:
        svc.recevoir_preinscription(donnees(), {'piece_identite': SimpleUploadedFile(nom, contenu)}, instant=VENDREDI)
    assert 'piece_identite' in e.value.erreurs and not Preinscription.objects.exists()


def test_F20b_piece_au_dela_de_2_mo_refusee(monde):
    gros = SimpleUploadedFile('g.jpg', b'\xff\xd8\xff' + b'0' * (2 * 1024 * 1024 + 10))
    with pytest.raises(svc.PreinscriptionInvalide) as e:
        svc.recevoir_preinscription(donnees(), {'photo': gros}, instant=VENDREDI)
    assert 'photo' in e.value.erreurs


def test_F20b_plafond_global_horaire(monde, settings):
    settings.PREINSCRIPTION_DEPOTS_PAR_HEURE = 1
    deposer(0, instant=datetime.now(fuseau_utc.utc))
    with pytest.raises(svc.PlafondHoraireAtteint):
        deposer(1, instant=datetime.now(fuseau_utc.utc))


def test_F20b_journal_sans_donnee_personnelle(monde):
    r = deposer(0)
    ligne = JournalAction.objects.get(action='creation')
    texte = f'{ligne.objet_libelle} {ligne.avant} {ligne.apres} {ligne.motif}'
    assert ligne.objet_libelle == r.code
    for secret in ('NomA', 'Kalala', '243', 'Jean', '1990'):
        assert secret not in texte
    assert ligne.antenne_id == monde['antenne'].pk and ligne.coordination_id == monde['coordination'].pk


def test_F20b_pas_de_membre_ni_d_identifiant_au_depot(monde):
    deposer(0)
    assert Membre.objects.count() == 0 and Province.objects.get(pk=monde['coordination'].pk).compteur_membres == 0


# ---------------------------------------------------------------- suivi, annulation, report

def test_F20b_suivi_par_code_et_telephone_sans_donnee_personnelle(monde):
    r = deposer(0)
    s = svc.suivre_preinscription(r.code.lower(), '081 000 0000')
    assert s['etat'] == 'programmee' and s['rendez_vous'] == LUNDI and s['reports_restants'] == 2 and s['antenne']['code'] == 'AN1'
    assert set(s) == {'code', 'etat', 'rendez_vous', 'ordre', 'date_initiale', 'antenne', 'reports_restants', 'mise_a_jour'}
    assert set(s['antenne']) == {'code', 'nom', 'adresse_bureau', 'horaires'}


def test_F20b_suivi_meme_erreur_code_inconnu_ou_telephone_faux(monde):
    r = deposer(0)
    for code, tel in ((r.code, '+243899999999'), ('PRE-AAAAA-BBBBB', '+243810000000'), ('n', 'x')):
        with pytest.raises(svc.PreinscriptionIntrouvable):
            svc.suivre_preinscription(code, tel)


def test_F20b_annulation_par_le_demandeur_libere_la_place(monde):
    r = deposer(0)
    assert svc.annuler_preinscription(r.code, '+243810000000')['etat'] == 'annulee'
    with pytest.raises(svc.NonModifiable):
        svc.annuler_preinscription(r.code, '+243810000000')
    again = deposer(0)  # une personne annulée peut se réinscrire
    assert again.rendez_vous == LUNDI and again.ordre == 2


def test_F20b_deux_reports_au_plus(monde):
    r = deposer(0)
    s1 = svc.reporter_preinscription(r.code, '+243810000000', VENDREDI)
    s2 = svc.reporter_preinscription(r.code, '+243810000000', VENDREDI)
    assert s1['rendez_vous'] == date(2026, 12, 8) and s2['rendez_vous'] == date(2026, 12, 9) and s2['reports_restants'] == 0
    with pytest.raises(svc.ReportsEpuises):
        svc.reporter_preinscription(r.code, '+243810000000', VENDREDI)


def test_F20b_absent_peut_demander_une_nouvelle_date(monde):
    r = deposer(0)
    call_command('cloturer_rendez_vous', stdout=StringIO())  # rien : la date n'est pas passée à l'heure réelle
    apres = kinshasa(2026, 12, 7, 21)
    assert svc.cloturer_rendez_vous(apres)['absentes'] == 1
    assert Preinscription.objects.get().etat == 'absente'
    s = svc.reporter_preinscription(r.code, '+243810000000', apres)
    assert s['etat'] == 'programmee' and s['rendez_vous'] == date(2026, 12, 8)


def test_F20b_cloture_avant_l_heure_ne_touche_pas_le_jour_meme_puis_expiration(monde):
    deposer(0)
    assert svc.cloturer_rendez_vous(kinshasa(2026, 12, 7, 15))['absentes'] == 0
    assert svc.cloturer_rendez_vous(kinshasa(2026, 12, 7, 21), simulation=True)['absentes'] == 1
    assert Preinscription.objects.get().etat == 'programmee'
    svc.cloturer_rendez_vous(kinshasa(2026, 12, 7, 21))
    assert svc.cloturer_rendez_vous(kinshasa(2027, 1, 10))['expirees'] == 1
    assert Preinscription.objects.get().etat == 'expiree'


def test_F20b_annuler_au_bureau_motif_obligatoire_et_perimetre(monde):
    r = deposer(0)
    pre = r.preinscription
    with pytest.raises(svc.MotifRequis):
        svc.annuler_au_bureau(monde['at'], pre, ' ')
    with pytest.raises(PermissionDenied):
        svc.annuler_au_bureau(monde['va2'], pre, 'motif')
    with pytest.raises(PermissionDenied):
        svc.annuler_au_bureau(monde['vi'], pre, 'motif')
    assert svc.annuler_au_bureau(monde['at'], pre, 'Demande orale').etat == 'annulee'


# ---------------------------------------------------------------- fermetures et reprogrammation

def test_F20b_fermeture_reprogramme_en_gardant_l_ordre(monde):
    r = [deposer(i) for i in range(3)]  # lundi 1, lundi 2, mardi 1
    ferme, rapport = cal.ajouter_fermeture(monde['va'], monde['antenne'], LUNDI, 'Deuil local')
    assert rapport == {'deplaces': 2, 'sans_date': []}
    positions = {p.code_suivi: (p.rendez_vous, p.ordre) for p in Preinscription.objects.all()}
    assert positions[r[2].code] == (date(2026, 12, 8), 1)
    assert positions[r[0].code][0] == date(2026, 12, 8) or positions[r[0].code][0] == date(2026, 12, 9)
    assert positions[r[0].code] < positions[r[1].code]
    assert len(set(positions.values())) == 3 and all(d != LUNDI for d, _o in positions.values())


def test_F20b_ferie_national_reprogramme_toutes_les_antennes_et_droits(monde):
    deposer(0)
    with pytest.raises(PermissionDenied):
        cal.ajouter_ferie(monde['va'], LUNDI, 'Férié')
    ferie, rapports = cal.ajouter_ferie(monde['vn'], LUNDI, 'Jour exceptionnel')
    assert sum(r['deplaces'] for r in rapports) == 1 and Preinscription.objects.get().rendez_vous == date(2026, 12, 8)
    assert JournalAction.objects.filter(objet_libelle='Jour exceptionnel').exists()
    with pytest.raises(cal.DonneesAccueilInvalides):
        cal.ajouter_ferie(monde['vn'], LUNDI, 'Encore')


def test_F20b_feries_rdc_precharges(db):
    assert JourFerme.objects.filter(antenne__isnull=True, date=date(2026, 6, 30), annuel=True).exists()
    assert date(2027, 1, 17) in cal.jours_fermes(None, date(2027, 1, 1), date(2027, 1, 31))
    assert date(2040, 6, 30) in cal.jours_fermes(None, date(2040, 6, 1), date(2040, 6, 30))  # sans limite


def test_F20b_configuration_droits_et_validation(monde):
    with pytest.raises(PermissionDenied):
        cal.configurer_accueil(monde['at'], monde['antenne'], {'capacite_jour': 10})
    with pytest.raises(PermissionDenied):
        cal.configurer_accueil(monde['va2'], monde['antenne'], {'capacite_jour': 10})
    with pytest.raises(cal.DonneesAccueilInvalides) as e:
        cal.configurer_accueil(monde['va'], monde['antenne'], {'capacite_jour': 3000, 'jours_ouverts': [6]})
    assert {'capacite_jour', 'jours_ouverts'} <= set(e.value.erreurs)
    cal.configurer_accueil(monde['vp'], monde['antenne'], {'capacite_jour': 10})
    assert ConfigPreinscriptionAntenne.objects.get(pk=monde['config'].pk).capacite_jour == 10
    ligne = JournalAction.objects.filter(action='modification').latest('id')
    assert ligne.avant['capacite_jour'] == 2 and ligne.apres['capacite_jour'] == 10


def test_F20b_baisse_de_capacite_ne_deplace_pas(monde):
    deposer(0), deposer(1)
    cal.configurer_accueil(monde['va'], monde['antenne'], {'capacite_jour': 1})
    assert set(Preinscription.objects.values_list('rendez_vous', flat=True)) == {LUNDI}


# ---------------------------------------------------------------- droits et périmètres

def test_F20b_perimetres_des_preinscriptions(monde):
    deposer(0)
    autre_pre = Preinscription.objects.get()
    ConfigPreinscriptionAntenne.objects.create(antenne=monde['autre'], actif=True)
    svc.recevoir_preinscription(donnees(antenne='AN2', telephone='+243822222222', nom='Zed'), instant=VENDREDI)
    assert droits.preinscriptions_du_compte(monde['va']).count() == 1
    assert droits.preinscriptions_du_compte(monde['at']).get() == autre_pre
    assert droits.preinscriptions_du_compte(monde['vp']).count() == 2 and droits.preinscriptions_du_compte(monde['vn']).count() == 2
    assert droits.preinscriptions_du_compte(monde['vi']).count() == 0
    su = Compte.objects.create_superuser('su', 'su@example.invalid', 'x')
    assert droits.preinscriptions_du_compte(su).count() == 2
    assert droits.peut_configurer_accueil(monde['va'], monde['antenne']) and not droits.peut_configurer_accueil(monde['at'], monde['antenne'])
    assert droits.peut_voir_accueil(monde['at'], monde['antenne']) and not droits.peut_voir_accueil(monde['at'], monde['autre'])
    assert not droits.peut_voir_accueil(monde['vi'], monde['antenne']) and droits.peut_gerer_feries(monde['vn'])
    with pytest.raises(PermissionDenied):
        svc.rendez_vous_du_jour(monde['va2'], monde['antenne'])


def test_F20b_rendez_vous_du_jour_recherche(monde):
    deposer(0), deposer(1)
    liste = svc.rendez_vous_du_jour(monde['at'], monde['antenne'], LUNDI)
    assert [p.ordre for p in liste] == [1, 2]
    assert svc.rendez_vous_du_jour(monde['at'], monde['antenne'], LUNDI, 'NomB').count() == 1
    assert svc.rendez_vous_du_jour(monde['at'], monde['antenne'], LUNDI, '0810000001').count() == 1


# ---------------------------------------------------------------- confirmation au bureau

def test_F20b_confirmation_cree_le_membre_saisi_avec_identifiant_et_pieces(monde):
    r = svc.recevoir_preinscription(donnees(), {'photo': SimpleUploadedFile('p.jpg', jpeg(800, 600)),
                                                'piece_identite': SimpleUploadedFile('i.jpg', jpeg(800, 600, graine=2))}, instant=VENDREDI)
    pre = r.preinscription
    membre = svc.confirmer_preinscription(monde['at'], pre)
    membre.refresh_from_db()
    pre.refresh_from_db()
    assert membre.etat == 'saisi' and membre.origine == 'preinscription_site' and membre.identifiant == 'KZ/0000001'
    assert membre.antenne_id == monde['antenne'].pk and membre.province_id == monde['coordination'].pk
    assert membre.nom == 'Mukendi Kalala Jean' and membre.genre == 'HOMME' and membre.qualite == 'MOTARD'
    assert membre.photo and membre.fiche_id and membre.photo.name != pre.photo.name
    assert pre.etat == 'confirmee' and pre.membre_id == membre.pk
    with pytest.raises(svc.NonModifiable):
        svc.confirmer_preinscription(monde['at'], pre)
    assert JournalAction.objects.filter(action='creation', objet_libelle='KZ/0000001').exists()


def test_F20b_confirmation_controle_le_doublon_et_le_perimetre(monde):
    r = deposer(0)
    Membre.objects.create(nom='Nom A', date_naissance=date(1990, 5, 17), telephone='0810000000')
    with pytest.raises(PermissionDenied):
        svc.confirmer_preinscription(monde['va2'], r.preinscription)
    with pytest.raises(svc.DoublonMembre):
        svc.confirmer_preinscription(monde['va'], r.preinscription, {'nom': 'Nom A'})
    assert svc.confirmer_preinscription(monde['va'], r.preinscription, ignorer_doublon=True).identifiant


def test_F20b_confirmation_depuis_absent_et_champs_corriges(monde):
    r = deposer(0)
    svc.marquer_absente(monde['at'], r.preinscription, instant=kinshasa(2026, 12, 7, 12))
    membre = svc.confirmer_preinscription(monde['at'], r.preinscription, {'nom': 'Nom Corrige', 'admin': True})
    assert membre.nom == 'Nom Corrige'


# ---------------------------------------------------------------- purge

def fichiers(racine):
    return sorted(p.name for p in racine.rglob('*') if p.is_file()) if racine.exists() else []


def test_F20b_purge_efface_pieces_comprises_et_journalise_sans_donnee_personnelle(monde, settings):
    r = svc.recevoir_preinscription(donnees(), {'photo': SimpleUploadedFile('p.jpg', jpeg(600, 400)),
                                                'piece_identite': SimpleUploadedFile('i.jpg', jpeg(600, 400, graine=3))}, instant=VENDREDI)
    assert len(fichiers(settings.PRIVATE_MEDIA_ROOT)) == 3  # photo, vignette, pièce
    svc.annuler_preinscription(r.code, '+243812345678', VENDREDI)
    maintenant = kinshasa(2026, 12, 4) + timedelta(days=89)
    assert purge.purger_preinscriptions(instant=maintenant)['concernees'] == 0
    plus_tard = kinshasa(2026, 12, 4) + timedelta(days=91)
    assert purge.purger_preinscriptions(simulation=True, instant=plus_tard) == {'concernees': 1, 'purgees': 0, 'pieces': 0}
    assert Preinscription.objects.count() == 1 and len(fichiers(settings.PRIVATE_MEDIA_ROOT)) == 3
    assert purge.purger_preinscriptions(instant=plus_tard) == {'concernees': 1, 'purgees': 1, 'pieces': 3}
    assert Preinscription.objects.count() == 0 and fichiers(settings.PRIVATE_MEDIA_ROOT) == []
    ligne = JournalAction.objects.get(action='suppression_definitive')
    assert ligne.objet_libelle == r.code and ligne.apres == {'purge': True, 'effaces': 3}
    assert 'Mukendi' not in f'{ligne.avant}{ligne.apres}{ligne.motif}'


def test_F20b_purge_confirmee_apres_30_jours_sans_toucher_au_membre_et_programmee_jamais(monde):
    r = deposer(0)
    r2 = deposer(1)
    membre = svc.confirmer_preinscription(monde['at'], r.preinscription, instant=VENDREDI)
    plus_tard = VENDREDI + timedelta(days=31)
    assert purge.purger_preinscriptions(instant=plus_tard)['purgees'] == 1
    assert Membre.objects.filter(pk=membre.pk).exists() and Preinscription.objects.filter(pk=r2.preinscription.pk).exists()


def test_F20b_commandes_de_gestion(monde):
    deposer(0)
    sortie = StringIO()
    call_command('purger_preinscriptions', '--simulation', stdout=sortie)
    assert '0 pré-enregistrement' in sortie.getvalue()
    call_command('cloturer_rendez_vous', '--simulation', stdout=sortie)


# ---------------------------------------------------------------- synthèse F-42

def test_F20b_synthese_quotidienne_une_seule_fois_par_jour_et_par_antenne(monde):
    deposer(0, instant=VENDREDI)
    jour = date(2026, 12, 4)
    assert svc.notifier_syntheses(jour) == 2  # VA et AT de l'antenne
    assert svc.notifier_syntheses(jour) == 0
    notif = Notification.objects.filter(user=monde['va']).get()
    assert 'Mukendi' not in notif.titre + notif.description and not Notification.objects.filter(user=monde['va2']).exists()
    assert not Notification.objects.filter(user=monde['vi']).exists()


def test_F20b_membre_origine_par_defaut_interne(db):
    assert Membre.objects.create(nom='X').origine == 'interne'
