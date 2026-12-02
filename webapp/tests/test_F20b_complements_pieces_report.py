"""Compléments du lot pré-enregistrement (F-20b à F-20d). Données fictives.

1. Pièces reçues en ligne servies aux agents (``/fichiers/preinscription/<id>/<champ>/``), mêmes contrôles que les pièces des membres.
2. ``confirmer_preinscription(..., fichiers=...)`` : pièces prises au bureau attachées dans la transaction de création du membre.
3. ``Preinscription.rendez_vous_initial``, état affichable « reprogrammee » et champ ``date_initiale`` (service, API, liste des rendez-vous).
"""
import json
from datetime import date, datetime, timezone as fuseau_utc
from unittest import mock

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from compte.models import Compte, JournalAction, Nomination
from coptapp.models import Antenne, ConfigPreinscriptionAntenne, Membre, Preinscription, Province
from coptapp.services import calendrier_antenne as cal
from coptapp.services import preinscriptions as svc
from tests.test_plan_url import hachage_rapide  # noqa: F401
from tests.utiles_api_lot3 import BASE, cache_propre, cle, corps, jeu, stockage_temporaire  # noqa: F401
from tests.utiles_compression import jpeg

VENDREDI = datetime(2026, 12, 4, 9, 0, tzinfo=fuseau_utc.utc)


@pytest.fixture(autouse=True)
def stockage(settings, tmp_path):
    settings.PRIVATE_MEDIA_ROOT = tmp_path / 'prive'
    settings.MEDIA_ROOT = tmp_path / 'media'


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
    return {
        'coordination': coordination, 'antenne': antenne, 'autre': autre, 'config': config,
        'va': compte('va', 'VA', antenne=antenne), 'at': compte('at', 'AT', antenne=antenne), 'va2': compte('va2', 'VA', antenne=autre),
        'vp': compte('vp', 'VP', coordination=coordination), 'vn': compte('vn', 'VN'), 'vi': compte('vi', 'VI', antenne=antenne),
        'ed': compte('ed', 'ED'), 'nu': compte('nu'),
    }


def donnees(**modifs):
    base = {'nom': 'Mukendi', 'postnom': 'Kalala', 'prenom': 'Jean', 'genre': 'homme', 'date_naissance': '1990-05-17',
            'telephone': '+243 81 234 56 78', 'qualite': 'motard', 'antenne': 'AN1', 'coordination': 'KZ', 'consentement': True}
    base.update(modifs)
    return base


def image(nom='x.jpg', graine=1):
    return SimpleUploadedFile(nom, jpeg(800, 600, graine=graine), content_type='image/jpeg')


def deposer_avec_pieces(instant=VENDREDI, **modifs):
    return svc.recevoir_preinscription(donnees(**modifs), {'photo': image('p.jpg'), 'piece_identite': image('i.jpg', 2)}, instant=instant).preinscription


# ================================================================ 1. pièces servies aux agents

def url(pre, champ, vignette=False):
    return reverse('fichier', args=['preinscription', pre.pk, champ]) + ('?vignette=1' if vignette else '')


@pytest.mark.parametrize('role', ['at', 'va', 'vp', 'vn'])
@pytest.mark.parametrize('champ', ['photo', 'piece_identite'])
def test_F20b_pieces_preinscription_servies_a_l_accueil_avec_en_tetes_sures(client, monde, role, champ):
    pre = deposer_avec_pieces()
    client.force_login(monde[role])
    r = client.get(url(pre, champ))
    assert r.status_code == 200
    assert r['Content-Type'] in ('image/jpeg', 'image/png')
    assert r['X-Content-Type-Options'] == 'nosniff'
    assert r['Cache-Control'] == 'private, no-store'
    assert r['Content-Disposition'].startswith('inline; filename="') and 'p.jpg' not in r['Content-Disposition'] and 'i.jpg' not in r['Content-Disposition']
    assert '/media/' not in url(pre, champ)


@pytest.mark.parametrize('role', ['vi', 'ed', 'nu'])
def test_F20b_pieces_preinscription_403_sans_role_d_accueil(client, monde, role):
    pre = deposer_avec_pieces()
    client.force_login(monde[role])
    for champ in ('photo', 'piece_identite'):
        assert client.get(url(pre, champ)).status_code == 403


def test_F20b_pieces_preinscription_404_hors_perimetre(client, monde):
    pre = deposer_avec_pieces()
    client.force_login(monde['va2'])
    assert client.get(url(pre, 'photo')).status_code == 404
    assert client.get(url(pre, 'piece_identite')).status_code == 404


def test_F20b_pieces_preinscription_connexion_obligatoire(client, monde):
    pre = deposer_avec_pieces()
    r = client.get(url(pre, 'photo'))
    assert r.status_code == 302 and 'connexion' in r['Location']


def test_F20b_pieces_preinscription_champ_inconnu_ou_absent_404(client, monde):
    pre = svc.recevoir_preinscription(donnees(), instant=VENDREDI).preinscription  # sans pièce
    client.force_login(monde['va'])
    assert client.get(url(pre, 'photo')).status_code == 404
    assert client.get(url(pre, 'piece_identite')).status_code == 404
    assert client.get(url(pre, 'telephone')).status_code == 404
    assert client.get(reverse('fichier', args=['preinscription', 999999, 'photo'])).status_code == 404


def test_F20b_pieces_preinscription_vignette_de_la_photo(client, monde):
    pre = deposer_avec_pieces()
    client.force_login(monde['at'])
    r = client.get(url(pre, 'photo', vignette=True))
    assert r.status_code == 200
    assert len(b''.join(r.streaming_content)) < len(b''.join(client.get(url(pre, 'photo')).streaming_content))


def test_F20b_pieces_preinscription_consultation_de_la_piece_journalisee_pas_la_photo(client, monde):
    pre = deposer_avec_pieces()
    client.force_login(monde['va'])
    client.get(url(pre, 'photo'))
    assert not JournalAction.objects.filter(action='consultation_piece').exists()
    client.get(url(pre, 'piece_identite'))
    ligne = JournalAction.objects.get(action='consultation_piece')
    assert ligne.auteur_id == monde['va'].pk and ligne.objet_id == pre.pk and ligne.antenne_id == monde['antenne'].pk
    assert ligne.objet_libelle == 'piece_identite'  # jamais de donnée personnelle


def test_F20b_pieces_preinscription_fichier_hors_dossier_public(monde, settings):
    pre = deposer_avec_pieces()
    assert str(settings.PRIVATE_MEDIA_ROOT) in pre.photo.path and str(settings.MEDIA_ROOT) not in pre.photo.path


def test_F20b_pieces_preinscription_par_nom_meme_controle(client, monde):
    pre = deposer_avec_pieces()
    chemin = reverse('fichier-nom', args=[pre.piece_identite.name])
    client.force_login(monde['vi'])
    assert client.get(chemin).status_code == 403
    client.force_login(monde['va2'])
    assert client.get(chemin).status_code == 404
    client.force_login(monde['va'])
    assert client.get(chemin).status_code == 200


def test_F20b_pieces_preinscription_pas_de_fuite_vers_les_pieces_des_membres(client, monde):
    """Le même numéro d'objet de type « membre » ne donne rien d'une pré-inscription."""
    pre = deposer_avec_pieces()
    client.force_login(monde['va'])
    assert client.get(reverse('fichier', args=['membre', pre.pk, 'photo'])).status_code == 404


def test_F20b_modale_confirmer_montre_vignette_et_agrandir(client, monde):
    pre = deposer_avec_pieces()
    client.force_login(monde['at'])
    html = client.get(reverse('rendez-vous-confirmer', args=[pre.pk])).content.decode()
    assert url(pre, 'photo') in html and url(pre, 'photo', vignette=True) in html
    assert url(pre, 'piece_identite') in html and 'Agrandir' in html


def test_F20b_modale_confirmer_sans_pieces_pas_de_lien_agrandir(client, monde):
    pre = svc.recevoir_preinscription(donnees(), instant=VENDREDI).preinscription
    client.force_login(monde['at'])
    html = client.get(reverse('rendez-vous-confirmer', args=[pre.pk])).content.decode()
    assert 'Agrandir' not in html and '/fichiers/preinscription/' not in html


def test_F20b_liste_des_rendez_vous_lie_les_pieces_recues(client, monde):
    pre = deposer_avec_pieces()
    client.force_login(monde['va'])
    html = client.get(reverse('rendez-vous-jour', args=[monde['antenne'].pk]) + f'?jour={pre.rendez_vous:%Y-%m-%d}').content.decode()
    assert url(pre, 'photo') in html and url(pre, 'piece_identite') in html


# ================================================================ 2. confirmation avec pièces du bureau

def test_F20b_confirmer_pieces_du_bureau_remplacent_celles_recues_en_une_seule_ecriture(monde):
    pre = deposer_avec_pieces()
    en_ligne = (pre.photo.name, pre.piece_identite.name)
    original = Membre.save
    with mock.patch.object(Membre, 'save', autospec=True, side_effect=original) as appel:
        membre = svc.confirmer_preinscription(monde['at'], pre, fichiers={'photo': image('b.jpg', 3), 'piece_identite': image('c.jpg', 4)})
    assert appel.call_count == 1  # plus de second Membre.save après coup
    membre.refresh_from_db()
    assert membre.photo and membre.fiche_id
    assert membre.photo.name not in en_ligne and membre.fiche_id.name not in en_ligne
    assert membre.photo.read() != open(pre.photo.path, 'rb').read()  # c'est bien la photo du bureau
    assert str(membre.photo.storage.location) in membre.photo.path


def test_F20b_confirmer_une_seule_piece_du_bureau_l_autre_reprise_de_la_demande(monde):
    pre = deposer_avec_pieces()
    membre = svc.confirmer_preinscription(monde['va'], pre, fichiers={'piece_identite': image('c.jpg', 4)})
    membre.refresh_from_db()
    assert membre.photo and membre.fiche_id  # photo reprise de la demande, pièce du bureau


def test_F20b_confirmer_sans_fichiers_garde_le_comportement_precedent(monde):
    pre = deposer_avec_pieces()
    membre = svc.confirmer_preinscription(monde['at'], pre)
    membre.refresh_from_db()
    assert membre.photo and membre.fiche_id and membre.identifiant == 'KZ/0000001'


def test_F20b_confirmer_fichiers_vides_ou_inconnus_ignores(monde):
    pre = svc.recevoir_preinscription(donnees(), instant=VENDREDI).preinscription
    membre = svc.confirmer_preinscription(monde['at'], pre, fichiers={'photo': None, 'permis': image()})
    membre.refresh_from_db()
    assert not membre.photo and not membre.fiche_id


def test_F20b_confirmer_pieces_du_bureau_sur_demande_sans_piece_en_ligne(monde):
    pre = svc.recevoir_preinscription(donnees(), instant=VENDREDI).preinscription
    membre = svc.confirmer_preinscription(monde['at'], pre, fichiers={'photo': image('b.jpg', 3)})
    membre.refresh_from_db()
    assert membre.photo and not membre.fiche_id


def test_F20b_confirmer_echec_de_creation_ne_laisse_ni_membre_ni_changement_d_etat(monde):
    pre = deposer_avec_pieces()
    with mock.patch.object(Membre, 'save', autospec=True, side_effect=RuntimeError('panne')):
        with pytest.raises(RuntimeError):
            svc.confirmer_preinscription(monde['at'], pre, fichiers={'photo': image('b.jpg', 3)})
    pre.refresh_from_db()
    assert pre.etat == 'programmee' and pre.membre_id is None and not Membre.objects.exists()


def test_F20b_confirmer_doublon_refuse_avant_toute_piece(monde):
    pre = deposer_avec_pieces()
    Membre.objects.create(nom='Mukendi Kalala Jean', date_naissance=date(1990, 5, 17), telephone='+243812345678', antenne=monde['antenne'],
                          province=monde['coordination'], user=monde['va'], etat='actif')
    avant = Membre.objects.count()
    with pytest.raises(svc.DoublonMembre):
        svc.confirmer_preinscription(monde['at'], pre, fichiers={'photo': image()})
    assert Membre.objects.count() == avant
    pre.refresh_from_db()
    assert pre.etat == 'programmee'


def test_F20b_confirmer_hors_perimetre_refuse_meme_avec_fichiers(monde):
    from django.core.exceptions import PermissionDenied
    pre = deposer_avec_pieces()
    with pytest.raises(PermissionDenied):
        svc.confirmer_preinscription(monde['va2'], pre, fichiers={'photo': image()})


def test_F20b_vue_confirmer_passe_les_pieces_du_bureau_au_service(client, monde):
    from coptapp.views import preinscriptions as vues
    assert not hasattr(vues, '_joindre_pieces')  # le code qui attachait après coup a disparu
    pre = deposer_avec_pieces()
    client.force_login(monde['at'])
    envoi = {'nom': 'Mukendi', 'postnom': 'Kalala', 'prenom': 'Jean', 'date_naissance': '1990-05-17', 'sexe': 'HOMME', 'telephone': '81 234 56 78',
             'qualite_motard': 'on', 'originaux_vus': 'on', 'photo': image('bureau.jpg', 7)}
    original = Membre.save
    with mock.patch.object(Membre, 'save', autospec=True, side_effect=original) as appel:
        r = client.post(reverse('rendez-vous-confirmer', args=[pre.pk]), envoi, HTTP_HX_REQUEST='true')
    assert r.status_code in (200, 204), r.content[:300]
    assert appel.call_count == 1
    pre.refresh_from_db()
    assert pre.etat == 'confirmee'
    assert pre.membre.photo and pre.membre.fiche_id


# ================================================================ 3. date d'origine, reprogrammation

def deposer(i=0, **modifs):
    return svc.recevoir_preinscription(donnees(nom=f'Nom{chr(65 + i)}', telephone=f'+24381000{i:04d}', **modifs), instant=VENDREDI).preinscription


def test_F20b_rendez_vous_initial_vide_tant_que_la_date_n_a_pas_change(monde):
    pre = deposer()
    assert pre.rendez_vous_initial is None
    assert svc.etat_affiche(pre) == 'programmee' and svc.suivi_public(pre)['date_initiale'] is None


def test_F20b_report_au_bureau_pose_la_date_d_origine_une_seule_fois(monde):
    pre = deposer()
    origine = pre.rendez_vous
    pre = svc.reporter_au_bureau(monde['va'], pre, instant=VENDREDI)
    premier_report = pre.rendez_vous
    assert pre.rendez_vous_initial == origine and premier_report > origine and pre.nb_reports == 0  # ne consomme pas les reports du demandeur
    pre = svc.reporter_au_bureau(monde['va'], pre, instant=VENDREDI)
    assert pre.rendez_vous_initial == origine and pre.rendez_vous > premier_report  # l'origine ne bouge plus


def test_F20b_report_demande_par_le_demandeur_pose_la_date_d_origine_et_reste_programmee(monde):
    pre = deposer()
    origine = pre.rendez_vous
    suivi = svc.reporter_preinscription(pre.code_suivi, pre.telephone, instant=VENDREDI)
    assert suivi['etat'] == 'programmee' and suivi['date_initiale'] == origine and suivi['reports_restants'] == 1
    pre.refresh_from_db()
    assert pre.rendez_vous_initial == origine


def test_F20b_reprogrammation_par_fermeture_pose_la_date_d_origine_et_etat_reprogrammee(monde):
    pre = deposer()
    origine = pre.rendez_vous
    _ferme, rapport = cal.ajouter_fermeture(monde['va'], monde['antenne'], origine, 'Formation')
    assert rapport['deplaces'] == 1
    pre.refresh_from_db()
    assert pre.rendez_vous > origine and pre.rendez_vous_initial == origine and pre.nb_reports == 0 and pre.etat == 'programmee'
    suivi = svc.suivre_preinscription(pre.code_suivi, pre.telephone)
    assert suivi['etat'] == 'reprogrammee' and suivi['date_initiale'] == origine and suivi['rendez_vous'] == pre.rendez_vous
    assert suivi['reports_restants'] == 2  # une reprogrammation de l'antenne ne coûte rien au demandeur


def test_F20b_reprogrammation_apres_un_report_demande_garde_la_premiere_origine(monde):
    pre = deposer()
    origine = pre.rendez_vous
    svc.reporter_preinscription(pre.code_suivi, pre.telephone, instant=VENDREDI)
    pre.refresh_from_db()
    cal.ajouter_fermeture(monde['va'], monde['antenne'], pre.rendez_vous, 'Formation')
    pre.refresh_from_db()
    assert pre.rendez_vous_initial == origine


def test_F20b_etat_reprogrammee_n_est_pas_un_etat_stocke_et_les_autres_etats_sont_inchanges(monde):
    pre = deposer()
    cal.ajouter_fermeture(monde['va'], monde['antenne'], pre.rendez_vous, 'Formation')
    pre.refresh_from_db()
    assert pre.etat == 'programmee'  # base inchangée : ni filtre ni purge ne voient un nouvel état
    svc.annuler_preinscription(pre.code_suivi, pre.telephone)
    pre.refresh_from_db()
    assert svc.etat_affiche(pre) == 'annulee'


def test_F20b_suivi_public_ne_donne_rien_de_personnel_avec_la_date_initiale(monde):
    pre = deposer()
    cal.ajouter_fermeture(monde['va'], monde['antenne'], pre.rendez_vous, 'Formation')
    suivi = svc.suivre_preinscription(pre.code_suivi, pre.telephone)
    assert set(suivi) == {'code', 'etat', 'rendez_vous', 'ordre', 'date_initiale', 'antenne', 'reports_restants', 'mise_a_jour'}


def test_F20b_liste_des_rendez_vous_affiche_venu_du(client, monde):
    pre = deposer()
    origine = pre.rendez_vous
    cal.ajouter_fermeture(monde['va'], monde['antenne'], origine, 'Formation')
    pre.refresh_from_db()
    client.force_login(monde['va'])
    html = client.get(reverse('rendez-vous-jour', args=[monde['antenne'].pk]) + f'?jour={pre.rendez_vous:%Y-%m-%d}').content.decode()
    assert f'venu du {origine:%d/%m}' in html
    autre = client.get(reverse('rendez-vous-jour', args=[monde['antenne'].pk]) + f'?jour={origine:%Y-%m-%d}').content.decode()
    assert 'venu du' not in autre


# ---------------------------------------------------------------- API

def _telephone(pre):
    return pre.telephone


def _suivi(client, cle, pre):
    return client.post(BASE + 'preinscription/suivi/', json.dumps({'code': pre.code_suivi, 'telephone': pre.telephone}),
                       content_type='application/json', HTTP_X_SITE_KEY=cle)


def test_F20b_api_suivi_reprogrammee_et_date_initiale(client, cle, monde):
    pre = svc.recevoir_preinscription(donnees()).preinscription  # instant réel : la fermeture ne peut pas être dans le passé
    origine = pre.rendez_vous
    r = _suivi(client, cle, pre)
    assert r.status_code == 200 and corps(r)['etat'] == 'programmee' and corps(r)['date_initiale'] is None
    cal.ajouter_fermeture(monde['va'], monde['antenne'], origine, 'Formation')
    r = _suivi(client, cle, pre)
    c = corps(r)
    assert r.status_code == 200 and c['etat'] == 'reprogrammee' and c['date_initiale'] == origine.isoformat()
    assert c['rendez_vous'] > origine.isoformat()
    brut = r.content.decode()
    for interdit in ('Mukendi', 'Kalala', '812345678', 'example.invalid'):
        assert interdit not in brut


def test_F20b_api_report_demande_renvoie_date_initiale_sans_changer_l_etat(client, cle, monde):
    pre = svc.recevoir_preinscription(donnees()).preinscription
    origine = pre.rendez_vous
    r = client.post(BASE + 'preinscription/reporter/', json.dumps({'code': pre.code_suivi, 'telephone': pre.telephone}),
                    content_type='application/json', HTTP_X_SITE_KEY=cle)
    c = corps(r)
    assert r.status_code == 200 and c['etat'] == 'programmee' and c['date_initiale'] == origine.isoformat() and c['reports_restants'] == 1


def test_F20b_fixtures_du_site_a_jour(monde):
    from pathlib import Path
    dossier = Path(__file__).resolve().parents[2] / 'website' / 'tests' / 'fixtures'
    for nom, etat in (('suivi', 'programmee'), ('annulee', 'annulee'), ('reprogrammee', 'reprogrammee')):
        corps_fixture = json.loads((dossier / f'api_site_preinscription_{nom}.json').read_text(encoding='utf-8'))['body']
        assert 'date_initiale' in corps_fixture and corps_fixture['etat'] == etat
    reprog = json.loads((dossier / 'api_site_preinscription_reprogrammee.json').read_text(encoding='utf-8'))['body']
    assert reprog['date_initiale'] and reprog['date_initiale'] < reprog['rendez_vous']
