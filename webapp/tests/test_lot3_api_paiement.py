"""Lot 3, A4 : POST /api/v1/site/paiement/, GET paiement/<ref>/, rappel POST /api/v1/paiement/flexpaie/rappel/ et `frais` de config/ (F-65, F-66).
Montant calculé par le serveur, interrupteur F-65, rappel signé et revérifié, idempotence, ordre des contrôles. Données fictives."""
import json
from datetime import timedelta

import pytest
from django.utils import timezone

from compte.models import JournalAction
from coptapp.models import Antenne, AssociationMembre, Paiement, Province, TarifFrais
from coptapp.services.paiement import flexpaie, simulation
from tests.utiles_api_lot3 import (BASE, aplatir, cache_propre, cle, corps, get, hachage_rapide, jeu, regler, stockage_temporaire,  # noqa: F401
                                   verrouiller)
from virtrine.models import Config

URL = BASE + 'paiement/'
RAPPEL = '/api/v1/paiement/flexpaie/rappel/'
MAIL = 'responsable@example.invalid'
TEL = '+243 81 234 56 78'


@pytest.fixture
def monde(db, settings):
    settings.DEBUG = True
    settings.PAIEMENT_FOURNISSEUR = 'simulation'
    p = Province.objects.create(nom='Province Un', sigle='P1', code='PU')
    a = Antenne.objects.create(nom='Antenne 1', coordination=p, code='PU-A1')
    asso = AssociationMembre.objects.create(nom='Association Fictive', sigle='AFI', province=p, antenne=a, origine='site', mail_demandeur=MAIL,
                                            adresse_siege='Avenue 1', num_justice='F92-1')
    hier = timezone.localdate() - timedelta(days=1)
    TarifFrais.objects.create(type='enregistrement', montant_cdf=20000, date_effet=hier - timedelta(days=5))
    TarifFrais.objects.create(type='adhesion', montant_cdf=30000, date_effet=hier)
    regler(paiement_en_ligne_actif=True)
    return {'asso': asso, 'ref': asso.reference_suivi}


def payer(client, cle_, monde, **autres):
    donnees = {'reference_adhesion': monde['ref'], 'mail': MAIL, 'telephone': TEL}
    donnees.update(autres)
    donnees = {k: v for k, v in donnees.items() if v is not None}
    entetes = {'HTTP_X_SITE_KEY': cle_} if cle_ else {}
    return client.post(URL, json.dumps(donnees), content_type='application/json', **entetes)


# ---------------------------------------------------------------- initiation

def test_S06_nominal_202_montant_calcule_par_le_serveur(client, cle, monde):
    r = payer(client, cle, monde, montant=1, devise='USD', statut='reussi')  # champs inconnus ignorés : jamais de montant lu dans la requête
    assert r.status_code == 202 and r['Cache-Control'] == 'no-store' and 'Set-Cookie' not in r.headers
    c = corps(r)
    assert set(c) == {'statut', 'reference', 'montant', 'devise', 'detail'} and (c['statut'], c['montant'], c['devise']) == ('en_attente', 50000, 'CDF')
    p = Paiement.objects.get(reference=c['reference'])
    assert (p.montant, p.statut, p.association) == (50000, 'en_attente', monde['asso']) and c['reference'].startswith('PAY-')


def test_S06_reponse_et_base_sans_telephone_complet(client, cle, monde):
    r = payer(client, cle, monde)
    p = Paiement.objects.get()
    for texte in (r.content.decode(), aplatir(list(JournalAction.objects.filter(action='paiement').values('avant', 'apres', 'motif')))):
        assert '812345678' not in texte and '81 234' not in texte and MAIL not in texte
    assert p.telephone_masque == '+24381*****78' and '812345678' not in aplatir(p.__dict__)


def test_S06_mode_formulaire_encode_accepte(client, cle, monde):
    r = client.post(URL, {'reference_adhesion': monde['ref'], 'mail': MAIL, 'telephone': TEL}, HTTP_X_SITE_KEY=cle)
    assert r.status_code == 202


# ---------------------------------------------------------------- F-65 : interrupteur, avant le corps

def test_S06_403_paiement_inactif_quand_f65_eteint_rien_cree(client, cle, monde):
    regler(paiement_en_ligne_actif=False)
    r = payer(client, cle, monde)
    assert r.status_code == 403 and corps(r) == {'statut': 'paiement_inactif', 'detail': 'Le paiement en ligne est désactivé.'}
    assert not Paiement.objects.exists()


def test_S06_403_paiement_inactif_avant_la_validation_du_corps(client, cle, monde):
    regler(paiement_en_ligne_actif=False)
    r = client.post(URL, 'pas du json', content_type='application/json', HTTP_X_SITE_KEY=cle)
    assert r.status_code == 403 and corps(r)['statut'] == 'paiement_inactif'


def test_S06_403_inactif_des_donnees_reelles_passe_avant_paiement_inactif(client, cle, monde):
    regler(donnees_reelles_actif=False, paiement_en_ligne_actif=False)
    r = payer(client, cle, monde)
    assert r.status_code == 403 and corps(r)['statut'] == 'inactif'


# ---------------------------------------------------------------- erreurs : 400, 404, 409, 422, 429, 502, 503

@pytest.mark.parametrize('surcharge,champ', [({'reference_adhesion': None}, 'reference_adhesion'), ({'reference_adhesion': ''}, 'reference_adhesion'),
                                             ({'reference_adhesion': ['x']}, 'reference_adhesion'), ({'mail': None}, 'mail'), ({'mail': 5}, 'mail'),
                                             ({'telephone': None}, 'telephone'), ({'telephone': {'a': 1}}, 'telephone'),
                                             ({'telephone': 'x' * 41}, 'telephone')])
def test_S06_400_par_champ(client, cle, monde, surcharge, champ):
    r = payer(client, cle, monde, **surcharge)
    assert r.status_code == 400 and champ in corps(r) and isinstance(corps(r)[champ], list) and not Paiement.objects.exists()


def test_S06_400_corps_illisible_et_413(client, cle, monde):
    assert client.post(URL, '[1]', content_type='application/json', HTTP_X_SITE_KEY=cle).status_code == 400
    r = client.post(URL, json.dumps({'reference_adhesion': 'x', 'mail': 'a' * 5000, 'telephone': TEL}), content_type='application/json', HTTP_X_SITE_KEY=cle)
    assert r.status_code == 413


def test_S06_404_identique_reference_inconnue_et_mauvais_mail(client, cle, monde):
    inconnue = payer(client, cle, monde, reference_adhesion='ADH-INCONNUE00')
    mauvais = payer(client, cle, monde, mail='autre@example.invalid')
    assert inconnue.status_code == mauvais.status_code == 404 and inconnue.content == mauvais.content
    assert corps(inconnue) == {'detail': 'Introuvable.'} and not Paiement.objects.exists()


def test_S06_404_demande_interne_non_payable_depuis_le_site(client, cle, monde):
    AssociationMembre.objects.filter(pk=monde['asso'].pk).update(origine='interne')
    assert payer(client, cle, monde).status_code == 404


def test_S06_409_paiement_en_cours_puis_deja_paye(client, cle, monde):
    assert payer(client, cle, monde).status_code == 202
    r = payer(client, cle, monde)
    assert r.status_code == 409 and corps(r)['statut'] == 'en_cours' and Paiement.objects.count() == 1
    Paiement.objects.update(statut='reussi')
    r = payer(client, cle, monde)
    assert r.status_code == 409 and corps(r)['statut'] == 'deja_paye' and Paiement.objects.count() == 1


@pytest.mark.parametrize('telephone', ['0812345678', '+243012345678', '+24381234', 'abc'])
def test_S06_422_telephone_invalide(client, cle, monde, telephone):
    r = payer(client, cle, monde, telephone=telephone)
    assert r.status_code == 422 and list(corps(r)) == ['telephone'] and isinstance(corps(r)['telephone'], list) and not Paiement.objects.exists()


def test_S06_429_par_couple_reference_email_compte_avant_la_recherche(client, cle, monde):
    for _ in range(5):
        assert payer(client, cle, monde, mail='essai@example.invalid').status_code == 404
    r = payer(client, cle, monde, mail='essai@example.invalid')  # même couple : verrouillé pour l'heure
    assert r.status_code == 429 and int(r['Retry-After']) >= 1
    assert not Paiement.objects.exists()
    assert payer(client, cle, monde).status_code == 202  # un tiers ne bloque PAS le propriétaire de la référence


def test_S06_frein_aux_essais_d_emails_differents_sur_une_reference_existante(client, cle, monde, settings):
    settings.SITE_API_LIMITE_POST = 1000  # la limite de débit de la clé ne doit pas masquer celle de la référence
    from api.views_depots import LIMITE_ECHECS_PAR_REFERENCE
    for i in range(LIMITE_ECHECS_PAR_REFERENCE):
        assert payer(client, cle, monde, mail=f'essai{i}@example.invalid').status_code == 404
    assert payer(client, cle, monde, mail='encore-un-autre@example.invalid').status_code == 429
    assert payer(client, cle, monde).status_code == 429  # avant la recherche : même le bon e-mail attend
    assert not Paiement.objects.exists()


def test_S06_503_aucun_tarif_fixe(client, cle, monde):
    TarifFrais.objects.filter(type='adhesion').delete()
    r = payer(client, cle, monde)
    assert r.status_code == 503 and corps(r)['statut'] == 'indisponible' and not Paiement.objects.exists()


def test_S06_502_fournisseur_mal_configure_ou_injoignable(client, cle, monde, settings, monkeypatch):
    settings.PAIEMENT_FOURNISSEUR = 'flexpaie'  # non configuré
    r = payer(client, cle, monde)
    assert r.status_code == 502 and corps(r)['statut'] == 'fournisseur_indisponible'
    settings.FLEXPAIE_URL, settings.FLEXPAIE_MARCHAND, settings.FLEXPAIE_JETON = 'https://flexpaie.example.invalid/api', 'M', 'j'

    def panne(self, methode, chemin, donnees=None):
        from coptapp.services.paiement.erreurs import FournisseurIndisponible
        raise FournisseurIndisponible('hors ligne')
    monkeypatch.setattr(flexpaie.FournisseurFlexPaie, '_appeler', panne)
    r = payer(client, cle, monde)
    assert r.status_code == 502 and Paiement.objects.get().statut == 'echoue'


# ---------------------------------------------------------------- ordre des contrôles

def test_S06_cle_absente_ou_invalide_401(client, cle, monde):
    assert payer(client, None, monde).status_code == 401
    assert payer(client, cle[:-3] + 'xyz', monde).status_code == 401
    assert client.get(URL + 'PAY-ABCDEFGH23456789/').status_code == 401
    assert not Paiement.objects.exists()


def test_S06_methodes(client, cle, monde):
    for methode in ('get', 'put', 'delete'):
        r = getattr(client, methode)(URL, HTTP_X_SITE_KEY=cle)
        assert r.status_code == 405 and r['Allow'] == 'POST'
    for methode in ('post', 'put', 'delete'):
        r = getattr(client, methode)(URL + 'PAY-ABCDEFGH23456789/', HTTP_X_SITE_KEY=cle)
        assert r.status_code == 405 and r['Allow'] == 'GET'


def test_S06_limite_de_debit_de_la_cle_429_avant_paiement_inactif(client, cle, monde, settings):
    settings.SITE_API_LIMITE_POST = 1
    regler(paiement_en_ligne_actif=False)
    assert payer(client, cle, monde).status_code == 403
    assert payer(client, cle, monde).status_code == 429


def test_S06_application_verrouillee_503_rien_cree(client, jeu, cle, monde):
    verrouiller(jeu)
    for entetes in ({}, {'HTTP_X_SITE_KEY': cle}):
        r = client.post(URL, json.dumps({}), content_type='application/json', **entetes)
        assert r.status_code == 503 and corps(r)['statut'] == 'suspendu'
    assert client.get(URL + 'PAY-ABCDEFGH23456789/', HTTP_X_SITE_KEY=cle).status_code == 503
    assert client.post(RAPPEL, b'{}', content_type='application/json').status_code == 503
    assert not Paiement.objects.exists()


# ---------------------------------------------------------------- GET paiement/<ref>/

def test_S06_statut_nominal_sans_fuite(client, cle, monde):
    ref = corps(payer(client, cle, monde))['reference']
    r = get(client, f'paiement/{ref}/', cle)
    c = corps(r)
    assert r.status_code == 200 and r['Cache-Control'] == 'no-store'
    assert c == {'reference': ref, 'montant': 50000, 'devise': 'CDF', 'statut': 'en_attente', 'confirme_le': None}
    for interdit in ('telephone', 'fournisseur', 'SIM-', '81*****', 'association', MAIL, 'issue'):
        assert interdit not in aplatir(c)


def test_S06_statut_404_inconnue_ou_mal_formee_et_jamais_par_cle_primaire(client, cle, monde):
    payer(client, cle, monde)
    pk = Paiement.objects.get().pk
    for ref in ('PAY-ABCDEFGH23456789', str(pk), 'x' * 40):
        r = get(client, f'paiement/{ref}/', cle)
        assert r.status_code == 404 and corps(r) == {'detail': 'Introuvable.'}


def test_S06_statut_revérifie_chez_le_fournisseur_et_reste_disponible_f65_eteint(client, cle, monde):
    ref = corps(payer(client, cle, monde))['reference']
    Paiement.objects.update(issue_simulee='reussi')
    regler(paiement_en_ligne_actif=False)  # un paiement déjà lancé reste consultable
    c = corps(get(client, f'paiement/{ref}/', cle))
    assert c['statut'] == 'reussi' and c['confirme_le'].startswith('20')
    assert corps(get(client, f'paiement/{ref}/', cle)) == c  # idempotent
    monde['asso'].refresh_from_db()
    assert monde['asso'].verif_paiement is True
    assert JournalAction.objects.filter(action='paiement', objet_id=Paiement.objects.get().pk).count() == 2  # en_attente, reussi : une fois chacun


def test_S06_statut_mode_exemple_403_inactif(client, cle, monde):
    regler(donnees_reelles_actif=False)
    r = get(client, 'paiement/PAY-ABCDEFGH23456789/', cle)
    assert r.status_code == 403 and corps(r)['statut'] == 'inactif'


# ---------------------------------------------------------------- rappel du fournisseur

@pytest.fixture
def flex(monde, settings, monkeypatch):
    settings.DEBUG = False
    settings.PAIEMENT_FOURNISSEUR = 'flexpaie'
    settings.FLEXPAIE_URL = 'https://flexpaie.example.invalid/api'
    settings.FLEXPAIE_MARCHAND = 'MARCHAND'
    settings.FLEXPAIE_JETON = 'jeton-test'
    settings.FLEXPAIE_SECRET_RAPPEL = 'secret-test'
    etat = {'status': '2', 'amount': '50000', 'currency': 'CDF'}

    def faux(self, methode, chemin, donnees=None):
        if methode == 'POST':
            etat['reference'] = donnees['reference']  # le fournisseur renvoie la référence interne reçue
            return {'code': '0', 'message': 'ok', 'orderNumber': 'ORD123'}
        return {'code': '0', 'transaction': dict(etat)}

    monkeypatch.setattr(flexpaie.FournisseurFlexPaie, '_appeler', faux)
    return etat


def rappeler(client, corps_=None, signature='valide', **extra):
    brut = json.dumps(corps_ if corps_ is not None else {'orderNumber': 'ORD123'}).encode()
    if signature == 'valide':
        signature = flexpaie.signer(brut, 'secret-test')
    entetes = {'HTTP_X_FLEXPAIE_SIGNATURE': signature} if signature else {}
    return client.post(RAPPEL, brut, content_type='application/json', **entetes, **extra)


def _lance(client, cle, monde):
    r = payer(client, cle, monde)
    assert r.status_code == 202
    return Paiement.objects.get()


def test_S06_rappel_signe_confirme_apres_reverification_et_sans_cle_du_site(client, cle, monde, flex):
    p = _lance(client, cle, monde)
    flex['status'] = '0'
    r = rappeler(client)  # aucun en-tête X-Site-Key
    assert r.status_code == 200 and corps(r) == {'statut': 'ok'} and 'Set-Cookie' not in r.headers and r['Cache-Control'] == 'no-store'
    p.refresh_from_db()
    monde['asso'].refresh_from_db()
    assert p.statut == 'reussi' and p.confirme_le and monde['asso'].verif_paiement is True


def test_S06_rappel_rejoue_un_seul_effet(client, cle, monde, flex):
    p = _lance(client, cle, monde)
    flex['status'] = '0'
    assert rappeler(client).status_code == 200 and rappeler(client).status_code == 200 and rappeler(client).status_code == 200
    lignes = JournalAction.objects.filter(action='paiement', objet_id=p.pk)
    assert lignes.count() == 2  # initiation puis réussite, jamais de seconde réussite
    assert JournalAction.objects.filter(action='modification', objet_libelle__icontains='AFI').count() <= 1


@pytest.mark.parametrize('signature', ['', 'faux', 'a' * 64])
def test_S06_rappel_forge_403_sans_aucun_effet(client, cle, monde, flex, signature):
    p = _lance(client, cle, monde)
    flex['status'] = '0'  # même si le fournisseur dit « payé » : sans signature valable, rien n'est lu
    r = rappeler(client, signature=signature)
    assert r.status_code == 403 and corps(r) == {'detail': 'Signature invalide.'}
    p.refresh_from_db()
    assert p.statut == 'en_attente'


def test_S06_rappel_signe_avec_un_autre_corps_403(client, cle, monde, flex):
    p = _lance(client, cle, monde)
    signature = flexpaie.signer(json.dumps({'orderNumber': 'ORD123'}).encode(), 'secret-test')
    r = rappeler(client, {'orderNumber': 'ORD123', 'x': 1}, signature=signature)  # corps modifié après signature
    assert r.status_code == 403
    p.refresh_from_db()
    assert p.statut == 'en_attente'


def test_S06_rappel_sans_secret_configure_refuse_tout(client, cle, monde, flex, settings):
    _lance(client, cle, monde)
    settings.FLEXPAIE_SECRET_RAPPEL = ''
    assert rappeler(client, signature=flexpaie.signer(b'x', '')).status_code == 403


def test_S06_rappel_signe_mais_etat_non_confirme_par_le_fournisseur_est_ignore(client, cle, monde, flex):
    p = _lance(client, cle, monde)
    r = rappeler(client, {'orderNumber': 'ORD123', 'status': 'reussi', 'statut': 'reussi'})  # le corps annonce « réussi » ; le fournisseur dit « en attente »
    assert r.status_code == 200
    p.refresh_from_db()
    assert p.statut == 'en_attente'


def test_S06_rappel_montant_different_paiement_refuse(client, cle, monde, flex):
    p = _lance(client, cle, monde)
    flex.update(status='0', amount='100')
    assert rappeler(client).status_code == 200
    p.refresh_from_db()
    monde['asso'].refresh_from_db()
    assert p.statut == 'echoue' and monde['asso'].verif_paiement is False


def test_S06_rappel_paiement_inconnu_404_corps_illisible_403(client, cle, monde, flex):
    assert rappeler(client, {'orderNumber': 'INCONNU'}).status_code == 404
    brut = b'pas du json'
    r = client.post(RAPPEL, brut, content_type='application/json', HTTP_X_FLEXPAIE_SIGNATURE=flexpaie.signer(brut, 'secret-test'))
    assert r.status_code == 403
    assert rappeler(client, {'rien': 1}).status_code == 403


def test_S06_rappel_methode_taille_et_fournisseur_injoignable(client, cle, monde, flex, monkeypatch):
    for methode in ('get', 'put', 'delete'):
        r = getattr(client, methode)(RAPPEL)
        assert r.status_code == 405 and r['Allow'] == 'POST'
    assert client.post(RAPPEL, b'x' * 20_000, content_type='application/json').status_code == 413
    _lance(client, cle, monde)

    def panne(self, methode, chemin, donnees=None):
        from coptapp.services.paiement.erreurs import FournisseurIndisponible
        raise FournisseurIndisponible('hors ligne')
    monkeypatch.setattr(flexpaie.FournisseurFlexPaie, '_appeler', panne)
    assert rappeler(client).status_code == 502  # FlexPaie rejouera
    assert Paiement.objects.get().statut == 'en_attente'


def test_S06_rappel_traite_meme_en_mode_exemple_et_f65_eteint(client, cle, monde, flex):
    p = _lance(client, cle, monde)
    flex['status'] = '0'
    regler(donnees_reelles_actif=False, paiement_en_ligne_actif=False)  # l'argent a été pris : il faut l'enregistrer
    assert rappeler(client).status_code == 200
    p.refresh_from_db()
    assert p.statut == 'reussi'


def test_S06_rappel_forge_avec_la_signature_de_simulation_refuse_en_production(client, cle, monde, flex):
    p = _lance(client, cle, monde)
    brut = json.dumps({'reference': p.reference}).encode()
    r = client.post(RAPPEL, brut, content_type='application/json', HTTP_X_SIMULATION_SIGNATURE=simulation.signer(brut))
    assert r.status_code == 403
    p.refresh_from_db()
    assert p.statut == 'en_attente'


def test_S06_rappel_n_est_pas_sous_site_et_la_navigateur_ne_confirme_rien(client, cle, monde, flex):
    p = _lance(client, cle, monde)
    flex['status'] = '0'
    assert RAPPEL.startswith('/api/v1/paiement/') and '/site/' not in RAPPEL
    for chemin in (BASE + 'paiement/flexpaie/rappel/', BASE + 'paiement/confirmer/'):
        assert client.post(chemin, json.dumps({'reference': p.reference}), content_type='application/json', HTTP_X_SITE_KEY=cle).status_code in (404, 405)
    p.refresh_from_db()
    assert p.statut == 'en_attente'


# ---------------------------------------------------------------- config/ : frais (compatible v1)

def test_S06_config_frais_en_vigueur_et_null_sans_tarif(client, cle, monde):
    c = corps(get(client, 'config/', cle))
    hier = (timezone.localdate() - timedelta(days=1)).isoformat()
    assert c['frais'] == {'enregistrement': 20000, 'adhesion': 30000, 'devise': 'CDF', 'date_effet': hier} and c['paiement_en_ligne'] is True
    TarifFrais.objects.filter(type='enregistrement').delete()
    assert corps(get(client, 'config/', cle))['frais'] is None
    TarifFrais.objects.create(type='enregistrement', montant_cdf=25000, date_effet=timezone.localdate() + timedelta(days=3))  # futur : pas encore en vigueur
    assert corps(get(client, 'config/', cle))['frais'] is None


def test_S06_config_minimale_en_mode_exemple_sans_frais(client, cle, monde):
    regler(donnees_reelles_actif=False)
    assert 'frais' not in corps(get(client, 'config/', cle))
