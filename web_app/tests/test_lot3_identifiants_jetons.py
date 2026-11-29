"""Lot 3 (site public), B2 : identifiant MBR enregistré et unique, jetons QR distincts (membres et engins), migrations 0065 à 0067
(trois étapes, aller-retour sur une base déjà remplie). Données fictives uniquement."""
from datetime import date

import pytest
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor

from coptapp.models import AssociationMembre, Membre, Moto, generer_jeton

AVANT, SCHEMA, DONNEES, UNICITE = '0064_communiques_donnees', '0065_lot3_schema_additif', '0066_lot3_donnees', '0067_lot3_unicite'


def _migrer(cible):
    MigrationExecutor(connection).migrate([('coptapp', cible)])
    return MigrationExecutor(connection).loader.project_state([('coptapp', cible)]).apps


@pytest.fixture
def base_0064():
    apps = _migrer(AVANT)
    yield apps
    _migrer(MigrationExecutor(connection).loader.graph.leaf_nodes('coptapp')[0][1])


def _peupler(apps, membres=60, engins=40):
    M, T, A = (apps.get_model('coptapp', n) for n in ('Membre', 'Moto', 'AssociationMembre'))
    ids = [M.objects.create(nom=f'Membre {i}').pk for i in range(membres)]
    for i in range(engins):
        T.objects.create(numero=f'{i:03d}PU', abonnement=date(2026, 1, 1), is_delete=(i == 0), proprietaire_id=ids[i])
    A.objects.create(nom='Association Une', sigle='ASSO')
    A.objects.create(nom='Association Deux', sigle='ASSO')
    A.objects.create(nom='Sans sigle')
    A.objects.create(nom='', sigle='')
    return membres, engins


# ---------------------------------------------------------------- modèle

@pytest.mark.django_db
def test_F20_nouveau_membre_sans_mbr_et_unicite_de_l_ancien_identifiant():
    """Décision du 2026-11-29 : plus de MBR pour les nouveaux membres ; la colonne reste unique pour les anciens."""
    ms = [Membre.objects.create(nom=f'M{i}') for i in range(3)]
    assert all(m.identifiant_mbr is None for m in ms)
    Membre.objects.filter(pk=ms[0].pk).update(identifiant_mbr='MBR0000001')
    with pytest.raises(IntegrityError), transaction.atomic():
        Membre.objects.filter(pk=ms[1].pk).update(identifiant_mbr='MBR0000001')


@pytest.mark.django_db
def test_F20_identifiant_ne_change_pas_apres_modification_de_l_etat():
    from coptapp.models import Province
    m = Membre.objects.create(nom='Etat', province=Province.objects.create(nom='Coordination', code='CO'))
    ancien = m.identifiant
    assert ancien == 'CO/0000001'
    Membre.objects.filter(pk=m.pk).update(etat='actif')
    m.refresh_from_db()
    assert m.identifiant == ancien and m.etat == 'actif'


@pytest.mark.django_db
def test_F27_jetons_membres_et_engins_aleatoires_distincts_et_differents_de_la_cle():
    ms = [Membre.objects.create(nom=f'M{i}') for i in range(20)]
    motos = [Moto.objects.create(numero=f'{i:03d}PU', abonnement=date(2026, 1, 1)) for i in range(20)]
    jetons = [m.jeton_qr for m in ms] + [t.jeton_qr for t in motos]
    assert len(set(jetons)) == 40 and all(len(j) >= 22 and j.isascii() for j in jetons)
    assert not any(str(m.pk) in m.jeton_qr and len(m.jeton_qr) < 8 for m in ms)
    assert len(generer_jeton()) == 22 and generer_jeton() != generer_jeton()


@pytest.mark.django_db
def test_F30_engin_type_et_etat_minimaux():
    t = Moto.objects.create(numero='001PU', abonnement=date(2026, 1, 1))
    assert t.type_engin == 'moto' and t.etat == 'actif'
    tri = Moto.objects.create(numero='002PU', abonnement=date(2026, 1, 1), type_engin='tricycle')
    assert tri.type_engin == 'tricycle'
    t.is_delete = True
    t.save(update_fields=['is_delete'])
    t.refresh_from_db()
    assert t.etat == 'supprime'
    t.is_delete = False
    t.save()
    t.refresh_from_db()
    assert t.etat == 'actif'


@pytest.mark.django_db
def test_F32_etat_de_donne_supprime_a_un_engin_supprime():
    from coptapp.services.etats import etat_de
    t = Moto.objects.create(numero='001PU', abonnement=date(2099, 1, 1))
    assert etat_de(t) == 'actif'
    Moto.objects.filter(pk=t.pk).update(is_delete=True)  # écriture qui contourne save()
    t.refresh_from_db()
    assert etat_de(t) == 'supprime'


# ---------------------------------------------------------------- migrations

@pytest.mark.django_db(transaction=True)
def test_F20_migrations_lot3_donnees_existantes_jetons_distincts_et_aller_retour(base_0064):
    membres, engins = _peupler(base_0064)

    apres = _migrer(UNICITE)
    M, T, A = (apres.get_model('coptapp', n) for n in ('Membre', 'Moto', 'AssociationMembre'))
    assert M.objects.count() == membres and T.objects.count() == engins
    jetons = list(M.objects.values_list('jeton_qr', flat=True)) + list(T.objects.values_list('jeton_qr', flat=True))
    assert len(jetons) == membres + engins and len(set(jetons)) == len(jetons) and all(jetons)  # AUCUN jeton partagé
    assert all(m.identifiant_mbr == f'MBR{m.pk:07d}' for m in M.objects.all())
    assert set(A.objects.values_list('etat', flat=True)) == {'actif'}  # associations existantes : actives
    slugs = list(A.objects.order_by('pk').values_list('slug', flat=True))
    assert slugs == ['asso', 'asso-2', 'sans-sigle', 'association'] and len(set(slugs)) == 4
    assert T.objects.filter(etat='supprime').count() == 1 and T.objects.filter(etat='actif').count() == engins - 1
    ancien = set(jetons)

    arriere = _migrer(AVANT)  # retour : les colonnes disparaissent, les données d'origine restent
    assert arriere.get_model('coptapp', 'Membre').objects.count() == membres
    assert not hasattr(arriere.get_model('coptapp', 'Membre'), 'jeton_qr')

    _migrer(UNICITE)  # nouvel aller : tout est recalculé, toujours distinct
    M, T = (MigrationExecutor(connection).loader.project_state([('coptapp', UNICITE)]).apps.get_model('coptapp', n) for n in ('Membre', 'Moto'))
    nouveaux = list(M.objects.values_list('jeton_qr', flat=True)) + list(T.objects.values_list('jeton_qr', flat=True))
    assert len(set(nouveaux)) == membres + engins and not (set(nouveaux) & ancien)


@pytest.mark.django_db(transaction=True)
def test_F20_migration_par_etapes_et_unicite_posee_en_dernier(base_0064):
    _peupler(base_0064, membres=10, engins=5)
    etape1 = _migrer(SCHEMA)
    M = etape1.get_model('coptapp', 'Membre')
    assert M.objects.filter(jeton_qr__isnull=True).count() == 10 and M.objects.filter(identifiant_mbr__isnull=True).count() == 10
    etape2 = _migrer(DONNEES)
    assert etape2.get_model('coptapp', 'Membre').objects.filter(jeton_qr__isnull=True).count() == 0
    etat_final = _migrer(UNICITE)  # état historique de la base (0067) : le modèle courant a des colonnes plus récentes
    # la migration de données est rejouable : une seconde exécution ne change rien
    from importlib import import_module
    avant = set(etat_final.get_model('coptapp', 'Membre').objects.values_list('jeton_qr', flat=True))
    import_module('coptapp.migrations.0066_lot3_donnees').remplir(etat_final, None)
    assert set(etat_final.get_model('coptapp', 'Membre').objects.values_list('jeton_qr', flat=True)) == avant


@pytest.mark.django_db
def test_F12_association_du_modele_courant_est_saisie_par_defaut():
    assert AssociationMembre.objects.create(nom='Neuve', sigle='NEU').etat == 'saisi'
