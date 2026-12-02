"""Lot 3, A3 : POST /api/v1/site/adhesion/ et adhesion/suivi/ (validation par champ, 409, 413, limites, piège, ordre des contrôles, XSS, fuites)."""
import json
import time

import pytest
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile

from compte.models import Compte, Nomination
from coptapp.models import Antenne, AssociationMembre, Notification, Province
from tests.utiles_api_lot3 import (BASE, aplatir, cache_propre, cle, corps, get, hachage_rapide, jeu, regler, stockage_temporaire,  # noqa: F401
                                   verrouiller)

URL = BASE + 'adhesion/'
URL_SUIVI = BASE + 'adhesion/suivi/'
PDF = b'%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n'
MAIL = 'Responsable@Example.invalid'


def pdf(nom='x.pdf', contenu=PDF):
    return SimpleUploadedFile(nom, contenu, content_type='application/pdf')


@pytest.fixture
def monde(db):
    p1 = Province.objects.create(nom='Province Un', sigle='P1', code='PU')
    p2 = Province.objects.create(nom='Province Deux', sigle='P2', code='PD')
    a1 = Antenne.objects.create(nom='Antenne 1', coordination=p1, code='PU-A1')
    a2 = Antenne.objects.create(nom='Antenne 2', coordination=p2, code='PD-A2')
    va = Compte.objects.create_user('va1', 'va1@example.invalid', 'mdp-test-123')
    Nomination.objects.create(compte=va, role='VA', antenne=a1)
    return {'p1': p1, 'p2': p2, 'a1': a1, 'a2': a2, 'va': va}


def formulaire(**autres):
    base = {'nom': 'Association Fictive des Taximen', 'sigle': 'AFT', 'type_acte': 'f92', 'num_acte': 'F92-2026-001', 'ville_siege': 'Ville Fictive',
            'adresse_siege': 'Avenue fictive 1', 'coordination': 'PU', 'antenne': 'PU-A1', 'nom_responsable': 'Responsable Fictif',
            'telephone': '+243 81 234 56 78', 'mail': MAIL, 'charte_acceptee': 'true', 'site_web': '', 'ouvert_le': str(time.time() - 30),
            'piece_statuts': pdf('a.pdf'), 'piece_agrement': pdf('b.pdf')}
    base.update(autres)
    base = {k: v for k, v in base.items() if v is not None}
    return base


def deposer(client, cle=None, **autres):
    entetes = {'HTTP_X_SITE_KEY': cle} if cle else {}
    return client.post(URL, formulaire(**autres), **entetes)


def suivre(client, cle, reference, mail_, json_=True):
    donnees = {'reference': reference, 'mail': mail_}
    if json_:
        return client.post(URL_SUIVI, json.dumps(donnees), content_type='application/json', HTTP_X_SITE_KEY=cle)
    return client.post(URL_SUIVI, donnees, HTTP_X_SITE_KEY=cle)


# ---------------------------------------------------------------- nominal

def test_S04_nominal_201_cree_une_association_saisie_rattachee_a_l_antenne(client, cle, monde, django_capture_on_commit_callbacks):
    avant = Notification.objects.count()
    with django_capture_on_commit_callbacks(execute=True):
        r = deposer(client, cle)
    assert r.status_code == 201 and r['Cache-Control'] == 'no-store' and 'Set-Cookie' not in r.headers
    c = corps(r)
    assert set(c) == {'statut', 'reference', 'detail'} and c['statut'] == 'recue' and c['reference'].startswith('ADH-')
    a = AssociationMembre.objects.get(reference_suivi=c['reference'])
    assert (a.etat, a.origine, a.antenne, a.province, a.num_justice) == ('saisi', 'site', monde['a1'], monde['p1'], 'F92-2026-001')
    assert a.mail_demandeur == MAIL.lower() and a.piece_statuts and a.piece_agrement and a.charte_acceptee_le
    assert Notification.objects.count() == avant + 1  # le validateur d'antenne est notifié (F-12b)
    assert [m.to for m in mail.outbox] == [[MAIL.lower()]]  # accusé au demandeur


def test_S04_reponse_sans_echo_des_donnees_saisies(client, cle, monde):
    brut = deposer(client, cle).content.decode()
    for saisi in ('Association Fictive', 'AFT', 'F92-2026-001', 'Avenue fictive', 'Responsable', '812345678', 'example.invalid', 'PU-A1'):
        assert saisi not in brut


def test_S04_champs_inconnus_ignores_jamais_ecrits(client, cle, monde):
    r = deposer(client, cle, etat='actif', slug='pirate', reference_suivi='ADH-PIRATE0001', statut_charte='active', is_staff='1', origine='interne',
                province=str(monde['p2'].pk), id='1')
    a = AssociationMembre.objects.get(reference_suivi=corps(r)['reference'])
    assert r.status_code == 201 and (a.etat, a.origine, a.slug, a.province) == ('saisi', 'site', 'aft', monde['p1'])
    assert a.reference_suivi != 'ADH-PIRATE0001'


def test_S04_piece_de_paiement_facultative_acceptee(client, cle, monde):
    assert deposer(client, cle, piece_paiement=pdf('c.pdf')).status_code == 201
    assert AssociationMembre.objects.get().piece_paiement


# ---------------------------------------------------------------- validation : 400 par champ

def test_S04_formulaire_vide_400_tous_les_champs_en_erreur(client, cle, monde):
    r = client.post(URL, {}, HTTP_X_SITE_KEY=cle)
    c = corps(r)
    assert r.status_code == 400
    for champ in ('nom', 'sigle', 'num_acte', 'ville_siege', 'adresse_siege', 'nom_responsable', 'type_acte', 'telephone', 'mail', 'charte_acceptee',
                  'coordination', 'antenne', 'piece_statuts', 'piece_agrement', 'ouvert_le'):
        assert champ in c and isinstance(c[champ], list) and all(isinstance(m, str) for m in c[champ]), champ
    assert not AssociationMembre.objects.exists()


@pytest.mark.parametrize('surcharge,champ', [
    ({'nom': ''}, 'nom'), ({'nom': 'x' * 256}, 'nom'), ({'sigle': 'x' * 51}, 'sigle'), ({'num_acte': ''}, 'num_acte'), ({'ville_siege': '  '}, 'ville_siege'),
    ({'adresse_siege': ''}, 'adresse_siege'), ({'nom_responsable': ''}, 'nom_responsable'), ({'type_acte': 'autre'}, 'type_acte'),
    ({'telephone': '0812345678'}, 'telephone'), ({'telephone': ''}, 'telephone'), ({'mail': 'pas-un-mail'}, 'mail'), ({'mail': ''}, 'mail'),
    ({'charte_acceptee': 'false'}, 'charte_acceptee'), ({'charte_acceptee': None}, 'charte_acceptee'), ({'charte_acceptee': 'peut-etre'}, 'charte_acceptee'),
    ({'coordination': 'ZZ'}, 'coordination'), ({'coordination': ''}, 'coordination'), ({'antenne': 'INCONNUE'}, 'antenne'),
    ({'antenne': 'PD-A2'}, 'antenne'),  # antenne d'une autre coordination
    ({'piece_statuts': None}, 'piece_statuts'), ({'piece_agrement': None}, 'piece_agrement'),
    ({'piece_statuts': SimpleUploadedFile('a.pdf', b'ceci est du texte', content_type='application/pdf')}, 'piece_statuts'),  # type réel
    ({'piece_inconnue': pdf('z.pdf')}, 'piece_inconnue'),
])
def test_S04_validation_400_par_champ(client, cle, monde, surcharge, champ):
    r = deposer(client, cle, **surcharge)
    assert r.status_code == 400 and champ in corps(r) and isinstance(corps(r)[champ], list), corps(r)
    assert not AssociationMembre.objects.exists()


def test_S04_coordination_et_antenne_jamais_par_cle_primaire(client, cle, monde):
    r = deposer(client, cle, coordination=str(monde['p1'].pk), antenne=str(monde['a1'].pk))
    assert r.status_code == 400 and {'coordination', 'antenne'} <= set(corps(r))


def test_S04_code_de_coordination_insensible_a_la_casse(client, cle, monde):
    assert deposer(client, cle, coordination='pu').status_code == 201


@pytest.mark.parametrize('valeur,attendu', [('on', 201), ('1', 201), ('TRUE', 201), ('0', 400), ('', 400)])
def test_S04_charte_acceptee_formats_de_case_a_cocher(client, cle, monde, valeur, attendu):
    assert deposer(client, cle, charte_acceptee=valeur).status_code == attendu


def test_S04_ouvert_le_absent_expire_futur_ou_trop_rapide(client, cle, monde):
    assert 'ouvert_le' in corps(deposer(client, cle, ouvert_le=None))
    assert 'ouvert_le' in corps(deposer(client, cle, ouvert_le='abc'))
    assert 'ouvert_le' in corps(deposer(client, cle, ouvert_le=str(time.time() - 90000)))
    assert 'ouvert_le' in corps(deposer(client, cle, ouvert_le=str(time.time() + 3600)))
    r = deposer(client, cle, ouvert_le=str(time.time() - 1))
    assert r.status_code == 400 and 'non_field_errors' in corps(r) and not AssociationMembre.objects.exists()


def test_S04_corps_json_ou_non_multipart_400(client, cle, monde):
    r = client.post(URL, json.dumps({'nom': 'x'}), content_type='application/json', HTTP_X_SITE_KEY=cle)
    assert r.status_code == 400 and 'non_field_errors' in corps(r)


def test_S04_corps_trop_gros_413_avant_toute_lecture(client, cle, monde, settings):
    settings.UPLOAD_PIECES_ASSOCIATION_TOTAL_MAX_MO = 0.01
    r = deposer(client, cle, piece_statuts=pdf('a.pdf', PDF + b'0' * 3_000_000))
    assert r.status_code == 413 and corps(r) == {'detail': 'Requête trop volumineuse.'}
    assert not AssociationMembre.objects.exists()


# ---------------------------------------------------------------- 409, limites, piège

def test_S04_409_numero_d_acte_deja_enregistre_structure_par_champ(client, cle, monde):
    assert deposer(client, cle).status_code == 201
    r = deposer(client, cle, mail='autre@example.invalid', nom='Autre')
    assert r.status_code == 409 and corps(r) == {'num_acte': ["Ce numéro d'acte est déjà enregistré."]}
    assert AssociationMembre.objects.count() == 1
    assert deposer(client, cle, mail='autre@example.invalid', num_acte='f92-2026-001 ').status_code == 409  # casse et espaces


def test_S04_429_au_quatrieme_depot_du_meme_email(client, cle, monde):
    for i in range(3):
        assert deposer(client, cle, num_acte=f'A-{i}', sigle=f'S{i}').status_code == 201
    r = deposer(client, cle, num_acte='A-9', sigle='S9')
    assert r.status_code == 429 and int(r['Retry-After']) >= 1 and corps(r) == {'detail': 'Trop de demandes envoyées : réessayez plus tard.'}
    assert AssociationMembre.objects.count() == 3
    assert deposer(client, cle, num_acte='B-1', mail='autre@example.invalid').status_code == 201  # un autre e-mail passe


def test_S04_429_par_numero_d_acte_meme_avec_des_emails_differents(client, cle, monde):
    for i in range(3):
        assert deposer(client, cle, mail=f'm{i}@example.invalid').status_code in (201, 409)  # 1 création puis 409 : tous comptés
    r = deposer(client, cle, mail='m9@example.invalid')
    assert r.status_code == 429


def test_S04_les_depots_invalides_ne_comptent_pas_dans_la_limite_par_expediteur(client, cle, monde):
    for _ in range(5):
        assert deposer(client, cle, nom='').status_code == 400
    assert deposer(client, cle).status_code == 201


def test_S04_limite_de_debit_de_la_cle_429_avant_methode_et_corps(client, cle, monde, settings):
    settings.SITE_API_LIMITE_POST = 1
    assert deposer(client, cle, nom='').status_code == 400
    assert deposer(client, cle).status_code == 429
    assert client.put(URL, HTTP_X_SITE_KEY=cle).status_code == 429  # le seau POST est épuisé : 429 avant 405


def test_S04_champ_piege_rempli_faux_succes_sans_rien_enregistrer(client, cle, monde):
    r = deposer(client, cle, site_web='http://spam.example', nom='')  # même invalide : pas de 400 qui renseignerait le robot
    c = corps(r)
    assert r.status_code == 201 and set(c) == {'statut', 'reference', 'detail'} and c['reference'].startswith('ADH-') and len(c['reference']) == 14
    assert not AssociationMembre.objects.exists() and not mail.outbox
    assert suivre(client, cle, c['reference'], MAIL).status_code == 404  # la fausse référence n'existe pas


# ---------------------------------------------------------------- XSS

def test_S04_xss_html_retire_des_champs_texte(client, cle, monde):
    r = deposer(client, cle, nom='<script>alert(1)</script>Alpha <b>Gras</b>', sigle='<img src=x onerror=alert(1)>AL', ville_siege='<i>Kin</i>',
                nom_responsable='Jean <script>x</script>')
    assert r.status_code == 201
    a = AssociationMembre.objects.get()
    for valeur in (a.nom, a.sigle, a.ville_siege, a.nom_responsable):
        assert '<' not in valeur and '>' not in valeur and 'script' not in valeur.lower().replace('scripts', '')
    assert a.nom == 'Alpha Gras' and a.ville_siege == 'Kin'


# ---------------------------------------------------------------- clé, méthode, verrou, mode exemple, ordre

def test_S04_cle_absente_ou_invalide_401_rien_enregistre(client, cle, monde):
    assert deposer(client).status_code == 401
    assert deposer(client, cle[:-3] + 'xyz').status_code == 401
    assert not AssociationMembre.objects.exists()


@pytest.mark.parametrize('url', [URL, URL_SUIVI])
def test_S04_methodes_autres_que_post_405(client, cle, url):
    for methode in ('get', 'put', 'delete'):
        r = getattr(client, methode)(url, HTTP_X_SITE_KEY=cle)
        assert r.status_code == 405 and r['Allow'] == 'POST'


@pytest.mark.parametrize('url', [URL, URL_SUIVI])
def test_S04_application_verrouillee_503_rien_enregistre(client, jeu, cle, monde, url):
    verrouiller(jeu)
    avant = AssociationMembre.objects.count()
    for entetes in ({}, {'HTTP_X_SITE_KEY': cle}):
        r = client.post(url, formulaire(), **entetes)
        assert r.status_code == 503 and corps(r)['statut'] == 'suspendu'
    assert AssociationMembre.objects.count() == avant


@pytest.mark.parametrize('url', [URL, URL_SUIVI])
def test_S04_mode_exemple_403_inactif_avant_le_corps(client, cle, monde, url):
    regler(donnees_reelles_actif=False)
    r = client.post(url, {}, HTTP_X_SITE_KEY=cle)  # corps invalide : le 403 passe avant le 400
    assert r.status_code == 403 and corps(r) == {'statut': 'inactif', 'detail': 'Données réelles désactivées.'}
    assert not AssociationMembre.objects.exists()


# ---------------------------------------------------------------- suivi

@pytest.fixture
def demande(client, cle, monde):
    return corps(deposer(client, cle))['reference']


def test_S05_suivi_nominal_champs_exacts(client, cle, demande):
    r = suivre(client, cle, demande, MAIL)
    assert r.status_code == 200 and r['Cache-Control'] == 'no-store' and 'Set-Cookie' not in r.headers
    c = corps(r)
    assert set(c) == {'reference', 'etat', 'niveau', 'motif', 'mise_a_jour', 'paiement_recu'}
    assert (c['reference'], c['etat'], c['niveau'], c['motif'], c['paiement_recu']) == (demande, 'recue', 'coordination', '', False)
    assert c['mise_a_jour'].startswith('20')
    assert suivre(client, cle, demande.lower() + ' ', MAIL.upper(), json_=False).status_code == 200  # casse et formulaire encodé


def test_S05_suivi_404_identique_reference_inconnue_et_mauvais_mail(client, cle, demande):
    inconnue = suivre(client, cle, 'ADH-INCONNUE00', MAIL)
    mauvais = suivre(client, cle, demande, 'autre@example.invalid')
    assert inconnue.status_code == mauvais.status_code == 404 and corps(inconnue) == corps(mauvais) == {'detail': 'Introuvable.'}
    assert inconnue.content == mauvais.content


def test_S05_suivi_ne_montre_que_l_etat_public(client, cle, demande):
    a = AssociationMembre.objects.get()
    AssociationMembre.objects.filter(pk=a.pk).update(etat='renvoye', motif_renvoi='Statuts illisibles')
    c = corps(suivre(client, cle, demande, MAIL))
    assert (c['etat'], c['niveau'], c['motif']) == ('renvoyee', 'demandeur', 'Statuts illisibles')
    AssociationMembre.objects.filter(pk=a.pk).update(etat='valide_province', motif_renvoi='')
    assert corps(suivre(client, cle, demande, MAIL))['etat'] == 'en_verification'
    AssociationMembre.objects.filter(pk=a.pk).update(etat='actif')
    c = corps(suivre(client, cle, demande, MAIL))
    assert c['etat'] == 'acceptee' and c['niveau'] == ''
    brut = aplatir(c)
    for interdit in ('va1', 'validateur', 'verif_', 'piece', 'slug', '"id"', MAIL.lower(), 'Association Fictive'):
        assert interdit not in brut


def test_S05_suivi_demande_interne_ou_supprimee_introuvable(client, cle, demande):
    AssociationMembre.objects.filter(reference_suivi=demande).update(etat='supprime')
    assert suivre(client, cle, demande, MAIL).status_code == 404
    AssociationMembre.objects.filter(reference_suivi=demande).update(etat='saisi', origine='interne')
    assert suivre(client, cle, demande, MAIL).status_code == 404


@pytest.mark.parametrize('donnees,champ', [({'mail': MAIL}, 'reference'), ({'reference': 'ADH-X'}, 'mail'), ({'reference': ['a'], 'mail': MAIL}, 'reference'),
                                           ({'reference': 'x' * 31, 'mail': MAIL}, 'reference'), ({'reference': 'A', 'mail': 'x' * 255}, 'mail'),
                                           ({'reference': {'a': 1}, 'mail': 5}, 'reference')])
def test_S05_suivi_400_par_champ(client, cle, monde, donnees, champ):
    r = client.post(URL_SUIVI, json.dumps(donnees), content_type='application/json', HTTP_X_SITE_KEY=cle)
    assert r.status_code == 400 and champ in corps(r) and isinstance(corps(r)[champ], list)


def test_S05_suivi_corps_illisible_ou_trop_gros(client, cle, monde):
    assert client.post(URL_SUIVI, '[1,2]', content_type='application/json', HTTP_X_SITE_KEY=cle).status_code == 400
    assert client.post(URL_SUIVI, '{pas du json', content_type='application/json', HTTP_X_SITE_KEY=cle).status_code == 400
    r = client.post(URL_SUIVI, json.dumps({'reference': 'a', 'mail': 'a' * 5000}), content_type='application/json', HTTP_X_SITE_KEY=cle)
    assert r.status_code == 413


def test_S05_suivi_429_par_couple_reference_email_compte_avant_la_recherche(client, cle, demande):
    for _ in range(10):
        assert suivre(client, cle, demande, 'essai@example.invalid').status_code == 404
    r = suivre(client, cle, demande, 'essai@example.invalid')  # même couple : verrouillé pour l'heure
    assert r.status_code == 429 and int(r['Retry-After']) >= 1
    assert suivre(client, cle, demande, MAIL).status_code == 200  # un tiers ne bloque PAS le propriétaire de la référence
    assert suivre(client, cle, 'ADH-AUTRE00000', 'essai@example.invalid').status_code == 404  # une autre référence n'est pas touchée


def test_S05_suivi_frein_aux_essais_d_emails_differents_sur_une_reference_existante(client, cle, demande, settings):
    settings.SITE_API_LIMITE_POST = 1000  # la limite de débit de la clé ne doit pas masquer celle de la référence
    from api.views_depots import LIMITE_ECHECS_PAR_REFERENCE
    for i in range(LIMITE_ECHECS_PAR_REFERENCE):
        assert suivre(client, cle, demande, f'essai{i}@example.invalid').status_code == 404
    r = suivre(client, cle, demande, 'encore-un-autre@example.invalid')
    assert r.status_code == 429 and int(r['Retry-After']) >= 1
    assert suivre(client, cle, demande, MAIL).status_code == 429  # le frein est avant la recherche : même le bon e-mail attend
    assert suivre(client, cle, 'ADH-AUTRE00000', MAIL).status_code == 404  # une autre référence n'est pas touchée


def test_S05_suivi_les_succes_ne_comptent_pas_dans_le_frein_par_reference(client, cle, demande):
    from api.views_depots import LIMITE_SUIVI_PAR_HEURE
    for _ in range(LIMITE_SUIVI_PAR_HEURE):
        assert suivre(client, cle, demande, MAIL).status_code == 200
    assert suivre(client, cle, demande, 'essai@example.invalid').status_code == 404  # aucun échec noté : le frein par référence est vierge


def test_S05_suivi_et_adhesion_sans_cle_401(client, demande):
    assert client.post(URL_SUIVI, json.dumps({'reference': demande, 'mail': MAIL}), content_type='application/json').status_code == 401
