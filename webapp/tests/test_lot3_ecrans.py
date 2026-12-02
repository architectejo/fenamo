"""Lot 3, écrans de l'application web : demandes d'adhésion (F-12b, F-13), tarifs des frais (F-66), paiement en ligne (F-65).
Rendu, droits par rôle (VA notifié mais ne valide pas ; PR et SU enchaînent), POST + CSRF, périmètre, pièces privées. Données fictives."""
from datetime import timedelta

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from compte.models import JournalAction
from coptapp.models import TarifFrais
from coptapp.services import associations as svc
from tests.test_lot3_associations import monde, pdf, png, stockage_temporaire  # noqa: F401
from virtrine.models import Config


@pytest.fixture
def web(monde):
    """Client par rôle : web('vp') connecte le validateur provincial."""
    def _client(nom):
        c = Client()
        c.force_login(monde[nom])
        return c
    return _client


def complete(m, cocher=True):
    from tests.test_lot3_associations import avec_pieces
    return avec_pieces(m, cocher=cocher)


# ---------------------------------------------------------------- liste et fiche : rendu et droits

@pytest.mark.parametrize('nom, attendu', [('va', 200), ('vp', 200), ('vn', 200), ('pr', 200), ('su', 200), ('vi', 403), ('va2', 404)])
def test_F13_demande_fiche_droits_par_role(web, monde, nom, attendu):
    r = web(nom).get(reverse('demande-adhesion', args=[monde['asso'].pk]))
    assert r.status_code == attendu


def test_F13_liste_rendu_et_menu(web, monde):
    complete(monde)
    r = web('vp').get(reverse('demandes-adhesion'))
    contenu = r.content.decode()
    assert r.status_code == 200 and 'Association Fictive' in contenu and 'pieces-mini' in contenu and 'À valider' in contenu
    assert 'structure' not in contenu.lower()  # vocabulaire : « association membre »
    assert reverse('demandes-adhesion') in contenu  # entrée du menu
    assert 'Chez le national' in contenu


def test_F13_liste_refusee_aux_autres_roles(web, monde):
    assert web('vi').get(reverse('demandes-adhesion')).status_code == 403
    anonyme = Client().get(reverse('demandes-adhesion'))
    assert anonyme.status_code == 302 and '/connexion/' in anonyme['Location']


def test_F13_liste_perimetre_et_onglets(web, monde):
    assert 'Association Fictive' in web('vp').get(reverse('demandes-adhesion')).content.decode()
    assert 'Association Fictive' not in web('vp2').get(reverse('demandes-adhesion')).content.decode()
    assert 'Association Fictive' not in web('vp').get(reverse('demandes-adhesion'), {'etat': 'actif'}).content.decode()
    fragment = web('vp').get(reverse('demandes-adhesion'), HTTP_HX_REQUEST='true')
    assert b'<html' not in fragment.content and b'Association Fictive' in fragment.content


def test_F13_fiche_va_voit_mais_n_a_pas_de_bouton_de_validation(web, monde):
    complete(monde)
    contenu = web('va').get(reverse('demande-adhesion', args=[monde['asso'].pk])).content.decode()
    assert 'Valider pour la coordination' not in contenu and 'Renvoyer' not in contenu and 'Vous suivez cette demande' in contenu
    assert 'disabled' in contenu  # cases verrouillées pour le VA


def test_F13_fiche_vp_bouton_bloque_tant_qu_une_piece_manque(web, monde):
    complete(monde, cocher=False)
    contenu = web('vp').get(reverse('demande-adhesion', args=[monde['asso'].pk])).content.decode()
    assert 'aria-disabled="true"' in contenu and 'Cochez les 4 pour valider' in contenu and 'Valider pour la coordination' in contenu
    assert '/fichiers/association/%d/piece_statuts/' % monde['asso'].pk in contenu


# ---------------------------------------------------------------- pièces, validation, renvoi

def test_F13_cocher_piece_par_post_htmx(web, monde):
    complete(monde, cocher=False)
    url = reverse('demande-adhesion-piece', args=[monde['asso'].pk])
    r = web('vp').post(url, {'piece': 'statuts', 'cochee': '1'}, HTTP_HX_REQUEST='true')
    monde['asso'].refresh_from_db()
    assert r.status_code == 200 and monde['asso'].verif_statuts and b'hx-swap-oob' in r.content and '1 pièce cochée sur 4' in r.content.decode()
    web('vp').post(url, {'piece': 'statuts'}, HTTP_HX_REQUEST='true')  # case décochée : pas de champ « cochee »
    monde['asso'].refresh_from_db()
    assert not monde['asso'].verif_statuts


def test_F13_cocher_piece_droits_et_donnees(web, monde):
    complete(monde, cocher=False)
    url = reverse('demande-adhesion-piece', args=[monde['asso'].pk])
    assert web('va').post(url, {'piece': 'statuts', 'cochee': '1'}).status_code == 403
    assert web('vp').post(url, {'piece': 'inconnue'}).status_code == 400
    assert web('vp2').post(url, {'piece': 'statuts', 'cochee': '1'}).status_code == 404
    assert web('vp').get(url).status_code == 405
    monde['asso'].refresh_from_db()
    assert not monde['asso'].verif_statuts


def test_F13_csrf_exige_sur_les_posts(monde):
    complete(monde)
    c = Client(enforce_csrf_checks=True)
    c.force_login(monde['vp'])
    for nom in ('demande-adhesion-piece', 'demande-adhesion-valider', 'demande-adhesion-renvoyer'):
        assert c.post(reverse(nom, args=[monde['asso'].pk]), {'piece': 'statuts'}).status_code == 403


def test_F13_valider_bloque_sans_les_quatre_cases(web, monde):
    complete(monde, cocher=False)
    r = web('vp').post(reverse('demande-adhesion-valider', args=[monde['asso'].pk]), HTTP_HX_REQUEST='true')
    monde['asso'].refresh_from_db()
    assert r.status_code == 422 and monde['asso'].etat == 'saisi' and 'toast' in r['HX-Trigger']


def test_F13_circuit_vp_puis_vn_et_va_ne_valide_pas(web, monde):
    complete(monde)
    url = reverse('demande-adhesion-valider', args=[monde['asso'].pk])
    assert web('va').post(url).status_code == 403
    assert web('vn').post(url).status_code == 403  # pas son étape (saisi)
    r = web('vp').post(url, HTTP_HX_REQUEST='true')
    monde['asso'].refresh_from_db()
    assert r.status_code == 204 and monde['asso'].etat == 'valide_province' and 'Demande valid' in r['HX-Trigger']
    assert web('vp').post(url).status_code == 403  # déjà passé à la décision nationale
    page = web('vn').get(reverse('demande-adhesion', args=[monde['asso'].pk])).content.decode()
    assert "Accepter l&#x27;association" in page
    assert web('vn').post(url, HTTP_HX_REQUEST='true').status_code == 204
    monde['asso'].refresh_from_db()
    assert monde['asso'].etat == 'actif'


@pytest.mark.parametrize('nom', ['pr', 'su'])
def test_F13_pr_et_su_enchainent_les_deux_validations(web, monde, nom):
    complete(monde)
    r = web(nom).post(reverse('demande-adhesion-valider', args=[monde['asso'].pk]), HTTP_HX_REQUEST='true')
    monde['asso'].refresh_from_db()
    assert r.status_code == 204 and monde['asso'].etat == 'actif'
    assert JournalAction.objects.filter(objet_id=monde['asso'].pk, action='validation').count() == 2


def test_F13_renvoi_motif_obligatoire_puis_renvoi(web, monde):
    complete(monde)
    url = reverse('demande-adhesion-renvoyer', args=[monde['asso'].pk])
    modale = web('vp').get(url)
    assert modale.status_code == 200 and b'name="motif"' in modale.content and b'Agr' in modale.content
    vide = web('vp').post(url, {'motif': '  '}, HTTP_HX_REQUEST='true')
    assert vide.status_code == 422 and "Écrivez le motif" in vide.content.decode()
    monde['asso'].refresh_from_db()
    assert monde['asso'].etat == 'saisi'
    ok = web('vp').post(url, {'motif': 'Agrément expiré.'}, HTTP_HX_REQUEST='true')
    monde['asso'].refresh_from_db()
    assert ok.status_code == 204 and monde['asso'].etat == 'renvoye' and monde['asso'].motif_renvoi == 'Agrément expiré.'
    page = web('va').get(reverse('demande-adhesion', args=[monde['asso'].pk])).content.decode()
    assert 'Agrément expiré.' in page and 'alerte--danger' in page


def test_F13_modale_de_renvoi_dit_que_la_demande_revient_a_l_association(web, monde):
    complete(monde)
    url = reverse('demande-adhesion-renvoyer', args=[monde['asso'].pk])
    contenu = web('vp').get(url).content.decode().replace('&#x27;', "'")
    assert "La demande revient à l'association." in contenu and 'Antenne 1' not in contenu
    monde['asso'].etat = 'valide_province'
    monde['asso'].save()
    contenu = web('vn').get(url).content.decode().replace('&#x27;', "'")  # au niveau national, le renvoi reste interne : la coordination
    assert "La demande revient à l'association." not in contenu and 'La demande revient à ' in contenu


def test_F13_renvoi_refuse_au_va_et_hors_perimetre(web, monde):
    url = reverse('demande-adhesion-renvoyer', args=[monde['asso'].pk])
    assert web('va').get(url).status_code == 403
    assert web('vp2').get(url).status_code == 404
    assert web('vi').post(url, {'motif': 'x'}).status_code == 403


def test_F13_piece_privee_servie_par_la_vue_controlee(web, monde):
    complete(monde)
    url = reverse('fichier', args=['association', monde['asso'].pk, 'piece_statuts'])
    assert web('vp').get(url).status_code == 200
    assert web('vp2').get(url).status_code == 404
    assert Client().get(url).status_code == 302


# ---------------------------------------------------------------- tarifs

@pytest.mark.parametrize('nom, attendu', [('pr', 200), ('su', 200), ('vn', 403), ('vp', 403), ('va', 403), ('vi', 403)])
def test_F66_tarifs_droits_par_role(web, nom, attendu):
    assert web(nom).get(reverse('tarifs')).status_code == attendu
    assert web(nom).get(reverse('tarif-fixer')).status_code == attendu
    assert web(nom).post(reverse('tarif-fixer'), {}).status_code in ({200: (204, 302, 422)}.get(attendu, (attendu,)))


def test_F66_tarifs_rendu_et_fixation(web, monde):
    aujourdhui = timezone.localdate()
    TarifFrais.objects.create(type='cotisation', montant_cdf=12000, date_effet=aujourdhui - timedelta(days=30), auteur=monde['su'])
    page = web('pr').get(reverse('tarifs')).content.decode()
    assert 'Non fixé' in page and 'Cotisation annuelle' in page and 'Historique des montants' in page and 'hx-get' in page
    url = reverse('tarif-fixer')
    modale = web('pr').get(url, {'type': 'cotisation'}).content.decode()
    assert 'value="cotisation" selected' in modale and 'Décision du comité national' in modale
    futur = (aujourdhui + timedelta(days=40)).isoformat()
    r = web('pr').post(url, {'type': 'cotisation', 'montant_cdf': '15 000', 'date_effet': futur, 'decision': 'CN/2026/031'}, HTTP_HX_REQUEST='true')
    assert r.status_code == 204 and 'tarifsModifies' in r['HX-Trigger']
    assert TarifFrais.objects.filter(type='cotisation').count() == 2  # une NOUVELLE ligne, l'ancienne est intacte
    nouveau = TarifFrais.objects.get(type='cotisation', montant_cdf=15000)
    assert nouveau.decision_reference == 'CN/2026/031' and nouveau.auteur == monde['pr']
    assert TarifFrais.objects.get(type='cotisation', montant_cdf=12000).date_effet < aujourdhui
    assert 'CN/2026/031' in web('pr').get(reverse('tarifs')).content.decode()


def test_F66_tarif_erreurs_gardent_la_modale(web):
    url = reverse('tarif-fixer')
    passe = (timezone.localdate() - timedelta(days=1)).isoformat()
    r = web('su').post(url, {'type': 'carte', 'montant_cdf': '5000', 'date_effet': passe}, HTTP_HX_REQUEST='true')
    assert r.status_code == 422 and 'un montant passé ne se change pas' in r.content.decode() and 'value="5000"' in r.content.decode()
    r = web('su').post(url, {'type': 'carte', 'montant_cdf': 'abc', 'date_effet': timezone.localdate().isoformat()}, HTTP_HX_REQUEST='true')
    assert r.status_code == 422 and not TarifFrais.objects.exists()


# ---------------------------------------------------------------- paiement en ligne

@pytest.mark.parametrize('nom, attendu', [('su', 200), ('pr', 403), ('vn', 403), ('vp', 403), ('va', 403)])
def test_F65_paiement_en_ligne_super_utilisateur_seul(web, nom, attendu):
    assert web(nom).get(reverse('paiement-en-ligne')).status_code == attendu
    assert web(nom).get(reverse('paiement-en-ligne-changer')).status_code == attendu


def test_F65_paiement_activation_impossible_sans_montant(web, settings):
    settings.DEBUG = True
    page = web('su').get(reverse('paiement-en-ligne')).content.decode()
    assert 'Activation impossible pour le moment' in page and 'aria-disabled="true"' in page
    r = web('su').post(reverse('paiement-en-ligne-changer'), {}, HTTP_HX_REQUEST='true')
    assert r.status_code == 422 and not Config.instance().paiement_en_ligne_actif


def test_F65_paiement_activation_puis_desactivation_avec_motif(web, monde, settings):
    settings.DEBUG = True
    settings.PAIEMENT_FOURNISSEUR = 'simulation'
    jour = timezone.localdate()
    for type_ in ('enregistrement', 'adhesion'):
        TarifFrais.objects.create(type=type_, montant_cdf=25000, date_effet=jour, auteur=monde['su'])
    page = web('su').get(reverse('paiement-en-ligne')).content.decode()
    assert 'Activation impossible' not in page and 'Activer le paiement en ligne' in page
    modale = web('su').get(reverse('paiement-en-ligne-changer')).content.decode()
    assert '50' in modale and 'alerte--danger' in modale
    r = web('su').post(reverse('paiement-en-ligne-changer'), {'motif': 'Tarifs adoptés'}, HTTP_HX_REQUEST='true')
    assert r.status_code == 204 and 'paiementEnLigneModifie' in r['HX-Trigger'] and Config.instance().paiement_en_ligne_actif
    page = web('su').get(reverse('paiement-en-ligne')).content.decode()
    assert 'Tarifs adoptés' in page and 'Désactiver le paiement en ligne' in page
    assert JournalAction.objects.filter(motif='Tarifs adoptés').exists()
    web('su').post(reverse('paiement-en-ligne-changer'), {}, HTTP_HX_REQUEST='true')
    assert not Config.instance().paiement_en_ligne_actif


def test_F65_motif_trop_long_refuse(web, monde, settings):
    settings.DEBUG = True
    jour = timezone.localdate()
    for type_ in ('enregistrement', 'adhesion'):
        TarifFrais.objects.create(type=type_, montant_cdf=1000, date_effet=jour, auteur=monde['su'])
    r = web('su').post(reverse('paiement-en-ligne-changer'), {'motif': 'x' * 600}, HTTP_HX_REQUEST='true')
    assert r.status_code == 422 and not Config.instance().paiement_en_ligne_actif


# ---------------------------------------------------------------- menu par rôle

@pytest.mark.parametrize('nom, demandes, tarifs, paiement', [
    ('va', True, False, False), ('vp', True, False, False), ('vn', True, False, False), ('pr', True, True, False),
    ('su', True, True, True), ('vi', False, False, False)])
def test_F12b_menu_par_role(web, nom, demandes, tarifs, paiement):
    page = web(nom).get(reverse('tableau-bord')).content.decode()
    assert (reverse('demandes-adhesion') in page) is demandes
    assert (reverse('tarifs') in page) is tarifs
    assert (reverse('paiement-en-ligne') in page) is paiement
