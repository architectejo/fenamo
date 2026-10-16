"""Lot 3, validation finale du testeur : scénario de bout en bout (adhésion -> suivi -> paiement simulé -> validation VP -> acceptation VN ->
annuaire) par l'API réelle, et migrations 0068 et 0069 sur une base peuplée (aller-retour). Données fictives uniquement."""
import json
import os
import subprocess
import sys
import textwrap
import time
from datetime import timedelta
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from compte.models import Compte, Nomination
from coptapp.models import Antenne, AssociationMembre, Paiement, Province, TarifFrais
from coptapp.services import associations as circuit
from coptapp.services import paiement
from coptapp.services.paiement import simulation
from tests.utiles_api_lot3 import BASE, cache_propre, cle, corps, get, regler, stockage_temporaire  # noqa: F401

PDF = b'%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n'
MAIL = 'bout.en.bout@example.invalid'
TEL = '+243 81 234 56 78'
PROJET = Path(__file__).resolve().parent.parent


def _compte(nom, role, **perimetre):
    c = Compte.objects.create_user(nom, f'{nom}@example.invalid', 'mdp-test-123')
    Nomination.objects.create(compte=c, role=role, **perimetre)
    return c


def _suivre(client, cle_, reference):
    r = client.post(BASE + 'adhesion/suivi/', json.dumps({'reference': reference, 'mail': MAIL}), content_type='application/json', HTTP_X_SITE_KEY=cle_)
    assert r.status_code == 200
    return corps(r)


def test_S04_S05_S06_F12b_F13_scenario_de_bout_en_bout(client, cle, db, settings, django_capture_on_commit_callbacks):
    settings.DEBUG = True
    settings.PAIEMENT_FOURNISSEUR = 'simulation'
    settings.PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
    p = Province.objects.create(nom='Province Un', sigle='P1', code='PU')
    Antenne.objects.create(nom='Antenne 1', coordination=p, code='PU-A1')
    vp, vn = _compte('vp1', 'VP', coordination=p), _compte('vn1', 'VN')
    hier = timezone.localdate() - timedelta(days=1)
    TarifFrais.objects.create(type='enregistrement', montant_cdf=20000, date_effet=hier)
    TarifFrais.objects.create(type='adhesion', montant_cdf=30000, date_effet=hier)
    regler(paiement_en_ligne_actif=True)

    # 1. adhésion déposée par le site (S-04) : état « saisi », absente de l'annuaire
    formulaire = {'nom': 'Association Bout En Bout', 'sigle': 'ABB', 'type_acte': 'f92', 'num_acte': 'F92-2026-777', 'ville_siege': 'Ville Fictive',
                  'adresse_siege': 'Avenue fictive 1', 'coordination': 'PU', 'antenne': 'PU-A1', 'nom_responsable': 'Responsable Fictif',
                  'telephone': TEL, 'mail': MAIL, 'charte_acceptee': 'true', 'site_web': '', 'ouvert_le': str(time.time() - 30),
                  'piece_statuts': SimpleUploadedFile('a.pdf', PDF, content_type='application/pdf'),
                  'piece_agrement': SimpleUploadedFile('b.pdf', PDF, content_type='application/pdf')}
    with django_capture_on_commit_callbacks(execute=True):
        r = client.post(BASE + 'adhesion/', formulaire, HTTP_X_SITE_KEY=cle)
    assert r.status_code == 201
    reference = corps(r)['reference']
    asso = AssociationMembre.objects.get(reference_suivi=reference)
    assert asso.etat == 'saisi'
    assert asso.slug not in [e['slug'] for e in corps(get(client, 'associations/', cle))['resultats']]

    # 2. suivi public (S-05) : le paiement n'est pas encore reçu
    assert _suivre(client, cle, reference)['paiement_recu'] is False

    # 3. paiement simulé (S-06) : initié par l'API, confirmé par le rappel signé
    r = client.post(BASE + 'paiement/', json.dumps({'reference_adhesion': reference, 'mail': MAIL, 'telephone': TEL}), content_type='application/json',
                    HTTP_X_SITE_KEY=cle)
    assert r.status_code == 202 and corps(r)['montant'] == 50000
    pay = Paiement.objects.get(reference=corps(r)['reference'])
    Paiement.objects.filter(pk=pay.pk).update(issue_simulee='reussi')
    brut = json.dumps({'reference': pay.reference}).encode()
    paiement.traiter_rappel(brut, {simulation.ENTETE_SIGNATURE: simulation.signer(brut)})
    asso.refresh_from_db()
    assert asso.verif_paiement is True
    assert _suivre(client, cle, reference)['paiement_recu'] is True

    # 4. le VN ne passe pas avant la coordination ; le VP valide (V1)
    with pytest.raises(Exception):
        circuit.valider(vn, asso)
    asso.refresh_from_db()
    assert asso.etat == 'saisi'
    circuit.cocher_pieces(vp, asso, {'statuts': True, 'agrement': True, 'adresse': True})
    asso.refresh_from_db()
    assert circuit.valider(vp, asso) == ['valide_province']
    asso.refresh_from_db()
    assert asso.etat == 'valide_province'
    assert asso.slug not in [e['slug'] for e in corps(get(client, 'associations/', cle))['resultats']]  # pas encore acceptée

    # 5. le VN accepte (V2, finale) : l'association est dans l'annuaire public, sans donnée interdite
    assert circuit.valider(vn, asso) == ['actif']
    asso.refresh_from_db()
    assert asso.etat == 'actif'
    ligne = [e for e in corps(get(client, 'associations/', cle))['resultats'] if e['slug'] == asso.slug]
    assert len(ligne) == 1 and ligne[0]['sigle'] == 'ABB' and ligne[0]['etat'] == 'active'
    brut = json.dumps(ligne[0])
    assert MAIL not in brut and '812345678' not in brut and 'Responsable' not in brut and reference not in brut
    fiche = get(client, f'associations/{asso.slug}/', cle)
    assert fiche.status_code == 200 and reference not in fiche.content.decode() and MAIL not in fiche.content.decode()
    assert _suivre(client, cle, reference)['paiement_recu'] is True  # le suivi reste lisible après l'acceptation


# ---------------------------------------------------------------- migrations 0068 et 0069 sur base peuplée

def _env(base):
    env = os.environ.copy()
    env.update({'DATABASE_URL': f'sqlite:///{base.resolve().as_posix()}', 'DJANGO_SETTINGS_MODULE': 'fenamo.settings.dev', 'DEBUG': 'True',
                'MEDIA_ROOT': str(base.parent / 'media_migration')})
    return env


def _manage(base, *args):
    r = subprocess.run([sys.executable, 'manage.py', *args], cwd=PROJET, env=_env(base), capture_output=True, text=True, timeout=900)
    assert r.returncode == 0, f'manage.py {" ".join(args)}\n{r.stdout[-1500:]}\n{r.stderr[-2500:]}'


def _script(base, code, tmp_path):
    chemin = tmp_path / 'script_migration.py'
    chemin.write_text("import os, sys, json\nsys.path.insert(0, %r)\nimport django\ndjango.setup()\n" % str(PROJET) + textwrap.dedent(code), encoding='utf-8')
    r = subprocess.run([sys.executable, str(chemin)], cwd=PROJET, env=_env(base), capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stderr[-3000:]
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_F66_F65_migrations_0068_0069_aller_retour_sur_base_peuplee(tmp_path):
    base = tmp_path / 'migration.sqlite3'
    _manage(base, 'migrate', 'coptapp', '0067', '--noinput')
    _script(base, """
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor
        apps = MigrationExecutor(connection).loader.project_state([('coptapp', '0067_lot3_unicite')]).apps
        apps.get_model('coptapp', 'TarifFrais').objects.create(type='adhesion', montant_cdf=30000, date_effet='2026-01-01')
        apps.get_model('coptapp', 'AssociationMembre').objects.create(nom='Ancienne Association', sigle='ANC', etat='actif', slug='anc')
        print(json.dumps(1))
    """, tmp_path)
    _manage(base, 'migrate', 'coptapp', '0069', '--noinput')
    apres = _script(base, """
        from coptapp.models import AssociationMembre, Paiement, TarifFrais
        t = TarifFrais.objects.get()
        a = AssociationMembre.objects.get()
        print(json.dumps([t.montant_cdf, t.decision_reference, t.decision_date, a.nom, a.etat, a.type_acte, Paiement.objects.count()]))
    """, tmp_path)
    assert apres == [30000, '', None, 'Ancienne Association', 'actif', '', 0]
    _manage(base, 'migrate', 'coptapp', '0067', '--noinput')  # retour : colonnes et table des paiements disparaissent, les données restent
    retour = _script(base, """
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor
        apps = MigrationExecutor(connection).loader.project_state([('coptapp', '0067_lot3_unicite')]).apps
        print(json.dumps([apps.get_model('coptapp', 'TarifFrais').objects.get().montant_cdf, apps.get_model('coptapp', 'AssociationMembre').objects.get().nom,
                          'coptapp_paiement' in connection.introspection.table_names()]))
    """, tmp_path)
    assert retour == [30000, 'Ancienne Association', False]
    _manage(base, 'migrate', '--noinput')  # nouvel aller, jusqu'au bout
    _manage(base, 'makemigrations', '--check', '--dry-run')  # aucune migration oubliée
