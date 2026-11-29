"""Lot 3, A2 : GET /api/v1/site/verifier/membre/<x>/ et verifier/engin/<x>/ (liste blanche exacte, 404 identique, jamais de cache, comptage, alerte)."""
import logging

import pytest

from coptapp.models import Membre, Moto, Notification, VerificationPublique
from coptapp.services import verification_publique as vp
from tests.test_lot3_verification_publique import INTERDITS, SENTINELLES, monde  # noqa: F401
from tests.utiles_api_lot3 import (BASE, aplatir, cache_propre, cle, corps, get, hachage_rapide, jeu, regler, stockage_temporaire,  # noqa: F401
                                   verrouiller)

ENVELOPPE = {'resultat', 'objet', 'consulte_le', 'donnees'}


def _sans_date(c):
    return {k: v for k, v in c.items() if k != 'consulte_le'}


# ---------------------------------------------------------------- nominal

def test_S03_membre_par_identifiant_champs_exacts(client, cle, monde):
    r = get(client, f"verifier/membre/{monde['membre'].identifiant_mbr}/", cle)
    assert r.status_code == 200 and r['Cache-Control'] == 'no-store' and 'Set-Cookie' not in r.headers
    c = corps(r)
    assert set(c) == ENVELOPPE and (c['resultat'], c['objet']) == ('trouve', 'membre')
    assert set(c['donnees']) == set(vp.CHAMPS_MEMBRE)
    assert (c['donnees']['nom'], c['donnees']['association'], c['donnees']['coordination'], c['donnees']['parking']) == (
        'Membre Fictif', 'AFI', 'Province Un', 'PK-01')


def test_S03_membre_par_jeton_et_identifiant_en_minuscules(client, cle, monde):
    assert corps(get(client, f"verifier/membre/{monde['membre'].jeton_qr}/", cle))['donnees']['nom'] == 'Membre Fictif'
    assert get(client, f"verifier/membre/{monde['membre'].identifiant_mbr.lower()}/", cle).status_code == 200


def test_S03_engin_par_numero_et_par_jeton(client, cle, monde):
    for x in ('001PU', '001pu', monde['moto'].jeton_qr):
        r = get(client, f'verifier/engin/{x}/', cle)
        assert r.status_code == 200, x
        c = corps(r)
        assert set(c) == ENVELOPPE and c['objet'] == 'engin' and set(c['donnees']) == set(vp.CHAMPS_ENGIN)
        assert c['donnees']['numero'] == '001PU' and c['donnees']['plaque'] == 'AB123'


# ---------------------------------------------------------------- champs interdits, champ par champ

@pytest.mark.parametrize('champ,valeur', sorted((k, str(v)) for k, v in SENTINELLES.items()))
def test_S03_champ_interdit_absent_membre_et_engin(client, cle, monde, champ, valeur):
    for chemin in (f"verifier/membre/{monde['membre'].identifiant_mbr}/", f"verifier/membre/{monde['membre'].jeton_qr}/", 'verifier/engin/001PU/'):
        brut = aplatir(corps(get(client, chemin, cle)))
        assert valeur not in brut and champ not in corps(get(client, chemin, cle))['donnees'], (chemin, champ)


@pytest.mark.parametrize('cle_interdite', ['telephone', 'phone', 'mail', 'email', 'adresse', 'date_naissance', 'lieux_naissance', 'nom_pere', 'nom_mere',
                                           'etat_civil', 'numero_carte_d_electeur', 'permis', 'brevet', 'password', 'jeton_qr', 'jeton', 'pk', 'id',
                                           'user', 'famille', 'paiement', 'piece', 'num_moteur', 'num_chassie', 'historique'])
def test_S03_cle_interdite_jamais_presente(client, cle, monde, cle_interdite):
    for chemin in (f"verifier/membre/{monde['membre'].identifiant_mbr}/", 'verifier/engin/001PU/'):
        assert cle_interdite not in corps(get(client, chemin, cle))['donnees']


def test_S03_sentinelles_et_jetons_absents_du_corps_brut(client, cle, monde):
    for chemin in (f"verifier/membre/{monde['membre'].identifiant_mbr}/", 'verifier/engin/001PU/'):
        r = get(client, chemin, cle)
        brut = r.content.decode()
        assert not any(s in brut for s in INTERDITS) and 'SENTINELLE' not in brut
        assert monde['membre'].jeton_qr not in brut and monde['moto'].jeton_qr not in brut


# ---------------------------------------------------------------- 404 identique, non valide

def test_S03_404_identique_inconnu_dossier_en_cours_cle_primaire_et_mauvais_objet(client, cle, monde):
    inconnu = corps(get(client, 'verifier/membre/MBR9999999/', cle))
    assert inconnu == {'detail': 'Introuvable.'}
    Membre.objects.filter(pk=monde['membre'].pk).update(etat='saisi')
    for chemin in (f"verifier/membre/{monde['membre'].identifiant_mbr}/", f"verifier/membre/{monde['membre'].jeton_qr}/",
                   f"verifier/membre/{monde['membre'].pk}/", 'verifier/membre/abcdefghijklmnopqrstuv/',
                   f"verifier/membre/{monde['moto'].jeton_qr}/",  # le jeton d'un ENGIN ne s'ouvre pas comme membre
                   f"verifier/engin/{monde['membre'].jeton_qr}/", 'verifier/engin/999XX/', 'verifier/engin/0/'):
        r = get(client, chemin, cle)
        assert r.status_code == 404 and corps(r) == inconnu and r['Cache-Control'] == 'no-store', chemin


def test_S03_engin_en_cours_404_identique(client, cle, monde):
    Moto.objects.filter(pk=monde['moto'].pk).update(etat='saisi')
    assert corps(get(client, 'verifier/engin/001PU/', cle)) == corps(get(client, 'verifier/engin/777PU/', cle)) == {'detail': 'Introuvable.'}


def test_S03_non_valide_sans_aucun_autre_champ(client, cle, monde):
    Membre.objects.filter(pk=monde['membre'].pk).update(etat='supprime', etat_precedent='actif')
    Moto.objects.filter(pk=monde['moto'].pk).update(is_delete=True)
    for chemin in (f"verifier/membre/{monde['membre'].identifiant_mbr}/", 'verifier/engin/001PU/'):
        r = get(client, chemin, cle)
        c = corps(r)
        assert r.status_code == 200 and set(c) == {'resultat', 'objet', 'consulte_le'} and c['resultat'] == 'non_valide'
        assert 'Membre Fictif' not in aplatir(c)


def test_S03_a_renouveler_affiche(client, cle, monde):
    Membre.objects.filter(pk=monde['membre'].pk).update(etat='a_renouveler')
    assert corps(get(client, f"verifier/membre/{monde['membre'].identifiant_mbr}/", cle))['donnees']['etat'] == 'a_renouveler'


def test_S03_route_restreinte_caracteres_et_longueur(client, cle, monde):
    for x in ('a.b', 'a%20b', 'x' * 65, "MBR1'--"):
        assert get(client, f'verifier/membre/{x}/', cle).status_code == 404
    assert not VerificationPublique.objects.exists()  # rejeté par la route : jamais jusqu'au service


def test_S03_xss_dans_identifiant_jamais_reflete(client, cle, monde):
    r = get(client, 'verifier/membre/%3Cscript%3E/', cle)
    assert r.status_code == 404 and '<script>' not in r.content.decode()


# ---------------------------------------------------------------- comptage et alerte

def test_S03_chaque_appel_compte_sans_ip_ni_valeur(client, cle, monde):
    get(client, f"verifier/membre/{monde['membre'].identifiant_mbr}/", cle)
    get(client, 'verifier/engin/001PU/', cle)
    get(client, 'verifier/membre/MBR9999999/', cle)
    assert list(VerificationPublique.objects.order_by('id').values('objet', 'mode', 'resultat')) == [
        {'objet': 'membre', 'mode': 'identifiant', 'resultat': 'trouve'}, {'objet': 'engin', 'mode': 'numero', 'resultat': 'trouve'},
        {'objet': 'inconnu', 'mode': 'identifiant', 'resultat': 'inconnu'}]


def test_S03_alerte_au_seuil_horaire_une_seule_fois_par_heure(client, cle, monde, settings, caplog):
    settings.VERIFICATION_ALERTE_INCONNU_PAR_HEURE = 3
    avant = Notification.objects.count()
    with caplog.at_level(logging.WARNING, logger='api.verification'):
        for i in range(2):
            get(client, f'verifier/membre/MBR000000{i}/', cle)
        assert Notification.objects.count() == avant and not [r for r in caplog.records if r.name == 'api.verification']
        for i in range(2, 6):
            get(client, f'verifier/membre/MBR000000{i}/', cle)
    assert Notification.objects.count() == avant + 1 and len([r for r in caplog.records if r.name == 'api.verification']) == 1
    alerte = Notification.objects.latest('pk')
    assert alerte.user_id is None and 'MBR000' not in alerte.description and '3' in alerte.description


def test_S03_alerte_desactivee_a_zero_et_les_trouves_ne_comptent_pas(client, cle, monde, settings):
    settings.VERIFICATION_ALERTE_INCONNU_PAR_HEURE = 0
    avant = Notification.objects.count()
    for i in range(5):
        get(client, f'verifier/membre/MBR000000{i}/', cle)
    assert Notification.objects.count() == avant
    settings.VERIFICATION_ALERTE_INCONNU_PAR_HEURE = 2
    for _ in range(4):
        get(client, f"verifier/membre/{monde['membre'].identifiant_mbr}/", cle)
    VerificationPublique.objects.filter(resultat='inconnu').delete()
    assert Notification.objects.count() == avant


# ---------------------------------------------------------------- ordre des contrôles

@pytest.mark.parametrize('chemin', ['verifier/membre/MBR0000001/', 'verifier/engin/001PU/'])
def test_S03_cle_absente_ou_invalide_401_rien_compte(client, cle, monde, chemin):
    assert get(client, chemin).status_code == 401
    assert get(client, chemin, cle[:-3] + 'xyz').status_code == 401
    assert not VerificationPublique.objects.exists()


@pytest.mark.parametrize('chemin', ['verifier/membre/MBR0000001/', 'verifier/engin/001PU/'])
def test_S03_methodes_autres_que_get_405(client, cle, chemin):
    for methode in ('post', 'put', 'delete'):
        r = getattr(client, methode)(BASE + chemin, HTTP_X_SITE_KEY=cle)
        assert r.status_code == 405 and r['Allow'] == 'GET'


def test_S03_limite_de_debit_429_avant_tout(client, cle, monde, settings):
    settings.SITE_API_LIMITE_GET = 1
    assert get(client, 'verifier/engin/001PU/', cle).status_code == 200
    r = get(client, 'verifier/engin/001PU/', cle)
    assert r.status_code == 429 and int(r['Retry-After']) >= 1 and VerificationPublique.objects.count() == 1


@pytest.mark.parametrize('chemin', ['verifier/membre/MBR0000001/', 'verifier/engin/001PU/'])
def test_S03_application_verrouillee_503_rien_compte(client, jeu, cle, chemin):
    verrouiller(jeu)
    for entetes in ({}, {'HTTP_X_SITE_KEY': cle}):
        r = client.get(BASE + chemin, **entetes)
        assert r.status_code == 503 and corps(r)['statut'] == 'suspendu'
    assert not VerificationPublique.objects.exists()


@pytest.mark.parametrize('chemin', ['verifier/membre/MBR0000001/', 'verifier/engin/001PU/'])
def test_S03_mode_exemple_403_inactif_rien_compte(client, cle, monde, chemin):
    regler(donnees_reelles_actif=False)
    r = get(client, chemin, cle)
    assert r.status_code == 403 and corps(r) == {'statut': 'inactif', 'detail': 'Données réelles désactivées.'}
    assert not VerificationPublique.objects.exists()


# ---------------------------------------------------------------- F-20 : verifier/membre/<code>/<numero>/

NOUVEAU = 'verifier/membre/KN-E/0000123/'


def _donner_identifiant(monde):
    Membre.objects.filter(pk=monde['membre'].pk).update(identifiant='KN-E/0000123')


def test_F20_membre_par_nouvel_identifiant_nominal(client, cle, monde):
    _donner_identifiant(monde)
    for chemin in (NOUVEAU, 'verifier/membre/kn-e/0000123/'):
        r = get(client, chemin, cle)
        assert r.status_code == 200 and r['Cache-Control'] == 'no-store' and 'Set-Cookie' not in r.headers
        c = corps(r)
        assert set(c) == ENVELOPPE and (c['resultat'], c['objet']) == ('trouve', 'membre')
        assert set(c['donnees']) == set(vp.CHAMPS_MEMBRE) and c['donnees']['identifiant'] == 'KN-E/0000123'
        assert c['donnees']['nom'] == 'Membre Fictif'


def test_F20_ancien_mbr_et_jeton_toujours_acceptes(client, cle, monde):
    _donner_identifiant(monde)
    assert get(client, f"verifier/membre/{monde['membre'].identifiant_mbr}/", cle).status_code == 200
    assert get(client, f"verifier/membre/{monde['membre'].jeton_qr}/", cle).status_code == 200


def test_F20_identifiant_non_attribue_ou_inconnu_404_identique(client, cle, monde):
    inconnu = corps(get(client, 'verifier/membre/KN-E/0000999/', cle))
    assert inconnu == {'detail': 'Introuvable.'}
    assert get(client, NOUVEAU, cle).status_code == 404  # pas encore attribué
    _donner_identifiant(monde)
    Membre.objects.filter(pk=monde['membre'].pk).update(etat='saisi')
    r = get(client, NOUVEAU, cle)
    assert r.status_code == 404 and corps(r) == inconnu and r['Cache-Control'] == 'no-store'


def test_F20_non_valide_sans_autre_champ(client, cle, monde):
    _donner_identifiant(monde)
    Membre.objects.filter(pk=monde['membre'].pk).update(etat='supprime', etat_precedent='actif')
    c = corps(get(client, NOUVEAU, cle))
    assert set(c) == {'resultat', 'objet', 'consulte_le'} and c['resultat'] == 'non_valide'


@pytest.mark.parametrize('champ,valeur', sorted((k, str(v)) for k, v in SENTINELLES.items()))
def test_F20_champ_interdit_absent(client, cle, monde, champ, valeur):
    _donner_identifiant(monde)
    r = get(client, NOUVEAU, cle)
    assert valeur not in aplatir(corps(r)) and champ not in corps(r)['donnees']
    assert monde['membre'].jeton_qr not in r.content.decode()


@pytest.mark.parametrize('chemin', ['verifier/membre/KN-E/123/', 'verifier/membre/KN-E/00001234/', 'verifier/membre/KNEXYZ/0000123/',
                                    'verifier/membre/KN-E/000012a/', 'verifier/membre/KN%2FE/0000123/'])
def test_F20_forme_invalide_404_de_route_rien_compte(client, cle, monde, chemin):
    assert get(client, chemin, cle).status_code == 404
    assert not VerificationPublique.objects.exists()


def test_F20_comptage_mode_identifiant_sans_valeur(client, cle, monde):
    _donner_identifiant(monde)
    get(client, NOUVEAU, cle)
    assert list(VerificationPublique.objects.values('objet', 'mode', 'resultat')) == [
        {'objet': 'membre', 'mode': 'identifiant', 'resultat': 'trouve'}]


def test_F20_cle_absente_ou_invalide_401(client, cle, monde):
    assert get(client, NOUVEAU).status_code == 401 and get(client, NOUVEAU, cle[:-3] + 'xyz').status_code == 401
    assert not VerificationPublique.objects.exists()


def test_F20_methodes_autres_que_get_405(client, cle):
    for methode in ('post', 'put', 'delete'):
        r = getattr(client, methode)(BASE + NOUVEAU, HTTP_X_SITE_KEY=cle)
        assert r.status_code == 405 and r['Allow'] == 'GET'


def test_F20_application_verrouillee_503(client, jeu, cle):
    verrouiller(jeu)
    for entetes in ({}, {'HTTP_X_SITE_KEY': cle}):
        r = client.get(BASE + NOUVEAU, **entetes)
        assert r.status_code == 503 and corps(r)['statut'] == 'suspendu'
    assert not VerificationPublique.objects.exists()


def test_F20_mode_exemple_403_inactif(client, cle, monde):
    regler(donnees_reelles_actif=False)
    assert get(client, NOUVEAU, cle).status_code == 403
    assert not VerificationPublique.objects.exists()
