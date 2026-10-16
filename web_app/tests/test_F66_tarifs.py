"""F-66 : montants des frais (PR et SU seulement), date d'effet, historique, journal. Données fictives uniquement."""
from datetime import date, timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from compte.models import Compte, JournalAction, Nomination
from coptapp.models import Antenne, Province, TarifFrais
from coptapp.services.tarifs import fixer_tarif, tarif_en_vigueur


@pytest.fixture
def comptes(db, settings):
    settings.PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
    p = Province.objects.create(nom='Province Un', sigle='P1', code='PU')
    a = Antenne.objects.create(nom='Antenne 1', coordination=p)
    cree = {'su': Compte.objects.create_superuser('su1', 'su1@example.invalid', 'mdp-test-123')}
    for role, perimetre in (('PR', {}), ('VN', {}), ('VP', {'coordination': p}), ('VA', {'antenne': a}), ('AT', {'antenne': a}),
                            ('VI', {}), ('ED', {})):
        c = Compte.objects.create_user(role.lower() + '1', f'{role}@example.invalid', 'mdp-test-123')
        Nomination.objects.create(compte=c, role=role, **perimetre)
        cree[role.lower()] = c
    cree['sans_role'] = Compte.objects.create_user('simple', 'simple@example.invalid', 'mdp-test-123')
    return cree


AUJOURDHUI = lambda: timezone.localdate()


@pytest.mark.parametrize('profil', ['su', 'pr'])
def test_F66_pr_et_su_fixent_un_tarif_journalise(comptes, profil):
    t = fixer_tarif(comptes[profil], 'adhesion', 50000, AUJOURDHUI())
    assert (t.type, t.montant_cdf, t.auteur_id) == ('adhesion', 50000, comptes[profil].pk)
    ligne = JournalAction.objects.get(action='creation', objet_id=t.pk)
    assert ligne.auteur_id == comptes[profil].pk and ligne.apres['montant_cdf'] == 50000 and ligne.avant is None


@pytest.mark.parametrize('profil', ['vn', 'vp', 'va', 'at', 'vi', 'ed', 'sans_role'])
def test_F66_les_autres_roles_sont_refuses(comptes, profil):
    with pytest.raises(PermissionDenied):
        fixer_tarif(comptes[profil], 'adhesion', 50000, AUJOURDHUI())
    assert not TarifFrais.objects.exists() and not JournalAction.objects.filter(action='creation').exists()


def test_F66_anonyme_refuse(db):
    from django.contrib.auth.models import AnonymousUser
    with pytest.raises(PermissionDenied):
        fixer_tarif(AnonymousUser(), 'adhesion', 1, AUJOURDHUI())


def test_F66_tarif_en_vigueur_selon_la_date_d_effet(comptes):
    for jour, montant in ((date(2024, 1, 1), 10000), (date(2025, 6, 1), 15000), (date(2030, 1, 1), 20000)):
        TarifFrais.objects.create(type='carte', montant_cdf=montant, date_effet=jour)
    TarifFrais.objects.create(type='cotisation', montant_cdf=999, date_effet=date(2024, 1, 1))
    assert tarif_en_vigueur('carte', date(2023, 12, 31)) is None
    assert tarif_en_vigueur('carte', date(2024, 1, 1)).montant_cdf == 10000
    assert tarif_en_vigueur('carte', date(2025, 5, 31)).montant_cdf == 10000
    assert tarif_en_vigueur('carte', date(2025, 6, 1)).montant_cdf == 15000
    assert tarif_en_vigueur('carte', date(2029, 12, 31)).montant_cdf == 15000
    assert tarif_en_vigueur('carte', date(2030, 1, 1)).montant_cdf == 20000
    assert tarif_en_vigueur('cotisation', date(2026, 1, 1)).montant_cdf == 999
    assert tarif_en_vigueur('numerotation', date(2026, 1, 1)) is None
    assert tarif_en_vigueur('carte').montant_cdf == 15000  # aujourd'hui (2026) : le palier de 2030 n'est pas atteint


def test_F66_un_nouveau_montant_garde_l_historique_et_journalise_l_ancien(comptes):
    ancien = fixer_tarif(comptes['pr'], 'enregistrement', 30000, AUJOURDHUI())
    futur = AUJOURDHUI() + timedelta(days=30)
    nouveau = fixer_tarif(comptes['pr'], 'enregistrement', 45000, futur)
    assert TarifFrais.objects.filter(type='enregistrement').count() == 2
    assert tarif_en_vigueur('enregistrement').pk == ancien.pk and tarif_en_vigueur('enregistrement', futur).pk == nouveau.pk
    ligne = JournalAction.objects.get(action='creation', objet_id=nouveau.pk)
    assert ligne.avant['montant_cdf'] == 30000 and ligne.apres['montant_cdf'] == 45000


@pytest.mark.parametrize('montant', [0, -5, 2.5, '1000', None, True, 2_000_000_001])
def test_F66_montant_invalide(comptes, montant):
    with pytest.raises(ValidationError):
        fixer_tarif(comptes['pr'], 'carte', montant, AUJOURDHUI())
    assert not TarifFrais.objects.exists()


def test_F66_type_date_passee_et_doublon_refuses(comptes):
    with pytest.raises(ValidationError):
        fixer_tarif(comptes['pr'], 'inconnu', 100, AUJOURDHUI())
    with pytest.raises(ValidationError):
        fixer_tarif(comptes['pr'], 'carte', 100, AUJOURDHUI() - timedelta(days=1))
    with pytest.raises(ValidationError):
        fixer_tarif(comptes['pr'], 'carte', 100, '2030-01-01')
    fixer_tarif(comptes['pr'], 'carte', 100, AUJOURDHUI())
    with pytest.raises(ValidationError):
        fixer_tarif(comptes['su'], 'carte', 200, AUJOURDHUI())  # même type, même date
    assert TarifFrais.objects.count() == 1 and JournalAction.objects.filter(action='creation').count() == 1


def test_F66_decision_du_comite_national_facultative_et_journalisee(comptes):
    sans = fixer_tarif(comptes['pr'], 'carte', 100, AUJOURDHUI())
    assert sans.decision_reference == '' and sans.decision_date is None
    avec = fixer_tarif(comptes['pr'], 'adhesion', 200, AUJOURDHUI(), decision_reference='  PV-CN-2026-04 ', decision_date=date(2026, 3, 1))
    avec.refresh_from_db()
    assert avec.decision_reference == 'PV-CN-2026-04' and avec.decision_date == date(2026, 3, 1)
    ligne = JournalAction.objects.get(action='creation', objet_id=avec.pk)
    assert ligne.apres['decision_reference'] == 'PV-CN-2026-04'
    with pytest.raises(ValidationError):
        fixer_tarif(comptes['pr'], 'cotisation', 100, AUJOURDHUI(), decision_reference='x' * 101)
    with pytest.raises(ValidationError):
        fixer_tarif(comptes['pr'], 'cotisation', 100, AUJOURDHUI(), decision_date='2026-03-01')
