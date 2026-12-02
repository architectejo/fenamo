"""Lot 3, B4 : paiement en ligne (F-65, F-66) : montant serveur, rappel forgé, idempotence, simulation interdite en production,
FlexPaie (adaptateur isolé), expiration, journal sans numéro complet. Données fictives uniquement."""
import json
from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from compte.checks import simulation_paiement_en_production
from compte.models import JournalAction
from coptapp.models import Antenne, AssociationMembre, Paiement, Province, TarifFrais
from coptapp.services import paiement as svc
from coptapp.services.paiement import flexpaie, simulation
from coptapp.services.paiement.fournisseurs import obtenir_fournisseur
from virtrine.models import Config

TEL = '+243 81 234 56 78'


@pytest.fixture
def monde(db, settings):
    settings.DEBUG = True
    settings.PAIEMENT_FOURNISSEUR = 'simulation'
    p = Province.objects.create(nom='Province Un', sigle='P1', code='PU')
    a = Antenne.objects.create(nom='Antenne 1', coordination=p)
    asso = AssociationMembre.objects.create(nom='Association Fictive', sigle='AFI', province=p, antenne=a, origine='site',
                                            mail_demandeur='x@example.invalid', adresse_siege='Avenue 1')
    hier = timezone.localdate() - timedelta(days=1)
    TarifFrais.objects.create(type='enregistrement', montant_cdf=20000, date_effet=hier)
    TarifFrais.objects.create(type='adhesion', montant_cdf=30000, date_effet=hier)
    cfg = Config.instance()
    cfg.paiement_en_ligne_actif = True
    cfg.save()
    return {'asso': asso}


def lancer(monde, tel=TEL):
    return svc.initier_paiement('adhesion', monde['asso'], tel)


def rappel(p):
    corps = json.dumps({'reference': p.reference}).encode()
    return corps, {simulation.ENTETE_SIGNATURE: simulation.signer(corps)}


def lignes(p):
    return JournalAction.objects.filter(action='paiement', objet_id=p.pk)


# ---------------------------------------------------------------- initiation, montant, F-65

def test_F65_montant_calcule_par_le_tarif_et_reference_aleatoire(monde):
    p = lancer(monde)
    assert p.montant == 50000 and p.devise == 'CDF' and p.statut == 'en_attente' and p.fournisseur == 'simulation'
    assert p.reference.startswith('PAY-') and len(p.reference) == 20 and p.reference_fournisseur.startswith('SIM-')
    assert p.telephone_masque == '+24381*****78'


def test_F65_montant_non_falsifiable(monde):
    with pytest.raises(TypeError):
        svc.initier_paiement('adhesion', monde['asso'], TEL, montant=1)  # aucun paramètre montant
    TarifFrais.objects.create(type='adhesion', montant_cdf=40000, date_effet=timezone.localdate())
    assert lancer(monde).montant == 60000  # suit le tarif en vigueur


def test_F65_interrupteur_f65_eteint_refuse(monde):
    Config.objects.update(paiement_en_ligne_actif=False)
    with pytest.raises(svc.PaiementDesactive):
        lancer(monde)
    assert Paiement.objects.count() == 0


def test_F65_tarif_absent_et_telephone_invalide(monde):
    with pytest.raises(svc.TelephoneInvalide):
        lancer(monde, '0812345678')
    TarifFrais.objects.filter(type='adhesion').delete()
    with pytest.raises(svc.TarifAbsent):
        lancer(monde)


def test_F65_conflits_en_cours_et_deja_paye(monde):
    p = lancer(monde)
    with pytest.raises(svc.PaiementEnCours):
        lancer(monde)
    Paiement.objects.filter(pk=p.pk).update(issue_simulee='reussi')
    svc.confirmer_paiement(p)
    with pytest.raises(svc.PaiementDejaEffectue):
        lancer(monde)


def test_F65_f65_service_reserve_aux_su(monde, django_user_model):
    from compte.services.droits import profil_de  # noqa: F401
    from virtrine.services import contenu
    simple = django_user_model.objects.create_user('simple', 's@example.invalid', 'mdp-test-123')
    with pytest.raises(Exception):
        contenu.definir_paiement_en_ligne(simple, False)
    su = django_user_model.objects.create_superuser('su', 'su@example.invalid', 'mdp-test-123')
    contenu.definir_paiement_en_ligne(su, False)
    assert svc.paiement_en_ligne_actif() is False
    assert JournalAction.objects.filter(apres__champs_modifies=['paiement_en_ligne_actif']).exists()


# ---------------------------------------------------------------- rappel : forgé, idempotence, revérification

def test_F65_rappel_forge_refuse_sans_effet(monde):
    p = lancer(monde)
    corps, _ = rappel(p)
    for entetes in ({}, {simulation.ENTETE_SIGNATURE: 'faux'}, {simulation.ENTETE_SIGNATURE: simulation.signer(b'autre')}):
        with pytest.raises(svc.RappelInvalide):
            svc.traiter_rappel(corps, entetes)
    p.refresh_from_db()
    assert p.statut == 'en_attente' and lignes(p).filter(apres__statut='reussi').count() == 0


def test_F65_rappel_signe_mais_non_confirme_par_le_fournisseur_est_ignore(monde):
    """Le rappel annonce un succès (signature valide) mais le fournisseur ne le confirme pas : aucun effet."""
    p = lancer(monde)
    assert svc.traiter_rappel(*rappel(p)).statut == 'en_attente'
    monde['asso'].refresh_from_db()
    assert monde['asso'].verif_paiement is False


def test_F65_rappel_reussi_idempotent_un_seul_effet(monde):
    p = lancer(monde)
    Paiement.objects.filter(pk=p.pk).update(issue_simulee='reussi')
    for _i in range(3):
        assert svc.traiter_rappel(*rappel(p)).statut == 'reussi'
    p.refresh_from_db()
    assert p.confirme_le is not None
    assert lignes(p).filter(apres__statut='reussi').count() == 1
    asso = monde['asso']
    asso.refresh_from_db()
    assert asso.verif_paiement is True
    assert JournalAction.objects.filter(motif__contains=p.reference, action='modification').count() == 1


def test_F65_rappel_inconnu(monde):
    with pytest.raises(svc.PaiementIntrouvable):
        svc.traiter_rappel(*rappel(Paiement(reference='PAY-INCONNU0000000000')))


def test_F65_echec_definitif_ne_revient_pas(monde):
    p = lancer(monde)
    Paiement.objects.filter(pk=p.pk).update(issue_simulee='echoue')
    assert svc.confirmer_paiement(p).statut == 'echoue'
    Paiement.objects.filter(pk=p.pk).update(issue_simulee='reussi')
    assert svc.confirmer_paiement(p.reference).statut == 'echoue'
    assert lignes(p).filter(apres__statut='echoue').count() == 1


def test_F65_journal_sans_numero_complet(monde):
    p = lancer(monde)
    Paiement.objects.filter(pk=p.pk).update(issue_simulee='reussi')
    svc.confirmer_paiement(p)
    brut = json.dumps(list(lignes(p).values('avant', 'apres', 'motif', 'objet_libelle')), default=str)
    assert '812345678' not in brut and '234 56' not in brut and '+24381*****78' in brut
    assert not Paiement.objects.filter(telephone_masque__contains='2345').exists()


def test_F65_consulter_paiement_ne_fuit_rien(monde):
    p = lancer(monde)
    Paiement.objects.filter(pk=p.pk).update(issue_simulee='reussi')
    vue = svc.consulter_paiement(p.reference)  # revérifie chez le fournisseur
    assert vue['statut'] == 'reussi' and set(vue) == {'reference', 'type', 'montant', 'devise', 'statut', 'confirme_le'}
    with pytest.raises(svc.PaiementIntrouvable):
        svc.consulter_paiement('PAY-INCONNU')


# ---------------------------------------------------------------- simulation interdite hors DEBUG

def test_F65_simulation_interdite_en_production(monde, settings):
    settings.DEBUG = False
    with pytest.raises(svc.FournisseurNonAutorise):
        obtenir_fournisseur('simulation')
    with pytest.raises(svc.FournisseurNonAutorise):
        lancer(monde)
    erreurs = simulation_paiement_en_production(None)
    assert [e.id for e in erreurs] == ['fenamo.E002'] and erreurs[0].level >= 40
    settings.PAIEMENT_FOURNISSEUR = ''  # défaut hors DEBUG : flexpaie, donc aucune erreur de déploiement
    assert simulation_paiement_en_production(None) == []


def test_F65_paiement_simulation_non_confirmable_en_production(monde, settings):
    p = lancer(monde)
    settings.DEBUG = False
    with pytest.raises(svc.FournisseurNonAutorise):
        svc.confirmer_paiement(p)


def test_F65_commande_simuler_rappel(monde, settings):
    p = lancer(monde)
    sortie = StringIO()
    call_command('simuler_rappel_paiement', p.reference, 'reussi', stdout=sortie)
    p.refresh_from_db()
    assert p.statut == 'reussi' and 'reussi' in sortie.getvalue()
    call_command('simuler_rappel_paiement', p.reference, 'reussi', stdout=StringIO())  # rejeu : aucun effet de plus
    assert lignes(p).filter(apres__statut='reussi').count() == 1
    settings.DEBUG = False
    with pytest.raises(CommandError):
        call_command('simuler_rappel_paiement', p.reference, 'reussi', stdout=StringIO())


# ---------------------------------------------------------------- expiration

def test_F65_relance_expire_apres_delai(monde, settings):
    settings.PAIEMENT_DELAI_EXPIRATION_MINUTES = 30
    p = lancer(monde)
    assert svc.relancer_paiements_en_attente() == {'verifies': 1, 'reussis': 0, 'echoues': 0, 'expires': 0, 'erreurs': 0}
    Paiement.objects.filter(pk=p.pk).update(cree_le=timezone.now() - timedelta(minutes=31))
    sortie = StringIO()
    call_command('relancer_paiements_en_attente', stdout=sortie)
    p.refresh_from_db()
    assert p.statut == 'expire' and '1 expiré' in sortie.getvalue()
    assert lignes(p).filter(apres__statut='expire').count() == 1
    assert svc.relancer_paiements_en_attente()['verifies'] == 0
    # nouvelle tentative possible après expiration
    assert lancer(monde).statut == 'en_attente'


def test_F65_relance_confirme_un_succes_et_un_paiement_expire_peut_reussir(monde):
    p = lancer(monde)
    Paiement.objects.filter(pk=p.pk).update(issue_simulee='reussi')
    assert svc.relancer_paiements_en_attente()['reussis'] == 1
    q = Paiement.objects.create(type='adhesion', montant=50000, association=monde['asso'], fournisseur='simulation', statut='expire',
                                issue_simulee='reussi')
    assert svc.confirmer_paiement(q).statut == 'reussi'


# ---------------------------------------------------------------- FlexPaie (adaptateur isolé)

@pytest.fixture
def flex(monde, settings, monkeypatch):
    settings.PAIEMENT_FOURNISSEUR = 'flexpaie'
    settings.FLEXPAIE_URL = 'https://flexpaie.example.invalid/api'
    settings.FLEXPAIE_MARCHAND = 'MARCHAND'
    settings.FLEXPAIE_JETON = 'jeton-test'
    settings.FLEXPAIE_SECRET_RAPPEL = 'secret-test'
    appels, reponses = [], {'status': '2', 'amount': '50000', 'currency': 'CDF'}

    def faux(self, methode, chemin, donnees=None):
        appels.append((methode, chemin, donnees))
        if methode == 'POST':
            reponses['reference'] = donnees['reference']  # le fournisseur renvoie la référence interne reçue
            return {'code': '0', 'message': 'ok', 'orderNumber': 'ORD123'}
        return {'code': '0', 'transaction': dict(reponses)}

    monkeypatch.setattr(flexpaie.FournisseurFlexPaie, '_appeler', faux)
    return appels, reponses


def corps_flex(p):
    corps = json.dumps({'orderNumber': 'ORD123'}).encode()
    return corps, {flexpaie.ENTETE_SIGNATURE: flexpaie.signer(corps, 'secret-test')}


def test_F65_flexpaie_initiation_envoie_le_montant_du_serveur(flex):
    appels, _ = flex
    p = svc.initier_paiement('adhesion', AssociationMembre.objects.get(), '+243812345678')
    methode, chemin, donnees = appels[0]
    assert (methode, chemin) == ('POST', 'paymentService')
    assert donnees['amount'] == '50000' and donnees['phone'] == '243812345678' and donnees['reference'] == p.reference
    assert p.reference_fournisseur == 'ORD123' and p.fournisseur == 'flexpaie' and '812345678' not in p.telephone_masque


def test_F65_flexpaie_rappel_signature_et_reverification(flex):
    _appels, reponses = flex
    p = svc.initier_paiement('adhesion', AssociationMembre.objects.get(), '+243812345678')
    corps, entetes = corps_flex(p)
    with pytest.raises(svc.RappelInvalide):
        svc.traiter_rappel(corps, {flexpaie.ENTETE_SIGNATURE: 'faux'})
    with pytest.raises(svc.RappelInvalide):
        svc.traiter_rappel(corps, {})
    assert svc.traiter_rappel(corps, entetes).statut == 'en_attente'  # le fournisseur dit « en attente » : rien n'est écrit
    reponses['status'] = '0'
    assert svc.traiter_rappel(corps, entetes).statut == 'reussi'
    assert svc.traiter_rappel(corps, entetes).statut == 'reussi'
    assert lignes(p).filter(apres__statut='reussi').count() == 1


def test_F65_flexpaie_montant_different_refuse(flex):
    _appels, reponses = flex
    p = svc.initier_paiement('adhesion', AssociationMembre.objects.get(), '+243812345678')
    reponses.update(status='0', amount='100')
    assert svc.confirmer_paiement(p).statut == 'echoue'
    assert AssociationMembre.objects.get().verif_paiement is False


@pytest.mark.parametrize('champ,valeur', [('amount', '49999'), ('amount', '50000.5'), ('currency', 'USD'), ('reference', 'PAY-AUTRE')])
def test_F65_flexpaie_reussi_avec_valeur_differente_refuse_et_journalise(flex, champ, valeur):
    _appels, reponses = flex
    p = svc.initier_paiement('adhesion', AssociationMembre.objects.get(), '+243812345678')
    reponses.update(status='0', **{champ: valeur})
    assert svc.confirmer_paiement(p).statut == 'echoue'
    assert AssociationMembre.objects.get().verif_paiement is False
    assert lignes(p).filter(apres__statut='echoue').count() == 1


@pytest.mark.parametrize('champ', ['amount', 'currency', 'reference'])
def test_F65_flexpaie_reussi_sans_montant_devise_ou_reference_reste_en_attente_et_journalise(flex, champ):
    _appels, reponses = flex
    p = svc.initier_paiement('adhesion', AssociationMembre.objects.get(), '+243812345678')
    reponses.update(status='0')
    del reponses[champ]
    assert svc.confirmer_paiement(p).statut == 'en_attente'
    assert AssociationMembre.objects.get().verif_paiement is False
    assert lignes(p).filter(motif__icontains='laissé en attente').count() == 1
    reponses[champ] = {'amount': '50000', 'currency': 'cdf', 'reference': p.reference}[champ]  # complet : accepté (devise insensible à la casse)
    assert svc.confirmer_paiement(p).statut == 'reussi'


def test_F65_flexpaie_secret_absent_refuse_tout_rappel(flex, settings):
    settings.FLEXPAIE_SECRET_RAPPEL = ''
    corps = b'{"orderNumber": "ORD123"}'
    with pytest.raises(svc.RappelInvalide):
        svc.traiter_rappel(corps, {flexpaie.ENTETE_SIGNATURE: flexpaie.signer(corps, '')})


def test_F65_flexpaie_indisponible_marque_echoue(flex, monkeypatch):
    def panne(self, *a, **k):
        raise svc.FournisseurIndisponible('hors ligne')
    monkeypatch.setattr(flexpaie.FournisseurFlexPaie, '_appeler', panne)
    with pytest.raises(svc.FournisseurIndisponible):
        svc.initier_paiement('adhesion', AssociationMembre.objects.get(), '+243812345678')
    assert Paiement.objects.get().statut == 'echoue'


def test_F65_flexpaie_non_configure(monde, settings):
    settings.PAIEMENT_FOURNISSEUR = 'flexpaie'
    settings.FLEXPAIE_URL = ''
    with pytest.raises(svc.FournisseurNonAutorise):
        lancer(monde)
    assert Paiement.objects.count() == 0
