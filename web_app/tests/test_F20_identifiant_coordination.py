"""F-20 (décision du 2026-11-29) : identifiant de membre ``<code officiel de la coordination>/<7 chiffres>`` (ex. ``KN-E/0000123``).

Recette du lot T15 : format, compteur par coordination, unicité, stabilité (changement de coordination, déplacement F-24), identifiant
différé puis attribué, commande de rattrapage, migration 0074, code de coordination figé, ancien MBR conservé, mobapp ; puis F-50
(recherche) et F-27 (carte). Données fictives uniquement.
"""
import importlib
import re
import sys
from datetime import datetime, timezone
from io import StringIO

import pytest
from django.apps import apps as apps_django
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.urls import reverse

from compte import roles
from compte.models import Compte, Nomination
from coptapp.models import Antenne, AssociationMembre, Membre, Province
from coptapp.services import cartes, deplacement
from coptapp.services.identifiants import attribuer_identifiant, normaliser_identifiant
from coptapp.services.membres import membres_filtres
from tests.conftest import forcer_etat
from tests.test_plan_url import hachage_rapide  # noqa: F401  (fixture : hachage rapide des mots de passe)

FORMAT = re.compile(r'^[A-Z0-9-]{1,5}/\d{7}$')
MDP = 'Secret-fictif-91x'


def _compte(nom, role, **perimetre):
    compte = Compte.objects.create_user(nom, password='x')
    Nomination.objects.create(compte=compte, role=role, **perimetre)
    return compte


@pytest.fixture
def monde(db):
    # Les 27 coordinations de l'annexe C sont semées par les migrations : on reprend celles-ci, compteurs remis à zéro
    ke, _ = Province.objects.get_or_create(code='KN-E', defaults={'nom': 'Kinshasa Est', 'sigle': 'KE'})
    ko, _ = Province.objects.get_or_create(code='KN-O', defaults={'nom': 'Kinshasa Ouest', 'sigle': 'KO'})
    Province.objects.filter(pk__in=[ke.pk, ko.pk]).update(compteur_membres=0)
    ke.refresh_from_db()
    ko.refresh_from_db()
    sans_code = Province.objects.create(nom='Sans code', sigle='SC')
    return {'ke': ke, 'ko': ko, 'sans_code': sans_code,
            'antenne_ke': Antenne.objects.create(nom='Antenne KE', coordination=ke),
            'antenne_ko': Antenne.objects.create(nom='Antenne KO', coordination=ko)}


def _membre(nom, province=None, antenne=None, **champs):
    return Membre.objects.create(nom=nom, province=province, antenne=antenne, **champs)


def _recharger(membre):
    return Membre.objects.get(pk=membre.pk)


# ---------------------------------------------------------------- format, compteur, unicité

def test_F20_format_code_et_sept_chiffres(monde):
    m = _membre('Premier', monde['ke'])
    assert m.identifiant == 'KN-E/0000001' and FORMAT.match(m.identifiant)
    assert _recharger(m).identifiant == 'KN-E/0000001'


def test_F20_compteur_propre_a_chaque_coordination(monde):
    a, b = _membre('A', monde['ke']), _membre('B', monde['ke'])
    c = _membre('C', monde['ko'])
    assert (a.identifiant, b.identifiant, c.identifiant) == ('KN-E/0000001', 'KN-E/0000002', 'KN-O/0000001')
    monde['ke'].refresh_from_db()
    monde['ko'].refresh_from_db()
    assert (monde['ke'].compteur_membres, monde['ko'].compteur_membres) == (2, 1)


def test_F20_coordination_de_l_antenne_prime_sur_la_province(monde):
    m = _membre('Par antenne', monde['ke'], monde['antenne_ko'])
    assert m.identifiant == 'KN-O/0000001'


def test_F20_pas_de_doublon_sur_attributions_successives(monde):
    membres = [_membre(f'M{i}', monde['ke']) for i in range(6)]
    identifiants = [m.identifiant for m in membres]
    assert identifiants == [f'KN-E/{i:07d}' for i in range(1, 7)]
    assert len(set(identifiants)) == 6
    monde['ke'].refresh_from_db()
    assert monde['ke'].compteur_membres == 6


def test_F20_attribuer_deux_fois_ne_change_rien(monde):
    m = _membre('Stable', monde['ke'])
    assert attribuer_identifiant(m) == 'KN-E/0000001' and attribuer_identifiant(_recharger(m)) == 'KN-E/0000001'
    monde['ke'].refresh_from_db()
    assert monde['ke'].compteur_membres == 1


def test_F20_unicite_en_base_dernier_garde_fou(monde):
    _membre('Un', monde['ke'])
    autre = _membre('Deux', monde['ko'])
    with pytest.raises(IntegrityError), transaction.atomic():
        Membre.objects.filter(pk=autre.pk).update(identifiant='KN-E/0000001')


def test_F20_plusieurs_membres_sans_identifiant_permis_en_base(monde):
    _membre('Sans 1', monde['sans_code'])
    _membre('Sans 2', monde['sans_code'])
    assert Membre.objects.filter(identifiant__isnull=True).count() == 2


def test_F20_numero_deja_pris_est_saute(monde):
    """Compteur en retard sur un numéro déjà pris : le suivant libre est émis, sans doublon ni erreur."""
    _membre('Premier', monde['ke'])
    Province.objects.filter(pk=monde['ke'].pk).update(compteur_membres=0)
    suivant = _membre('Suivant', monde['ke'])
    assert suivant.identifiant == 'KN-E/0000002'
    monde['ke'].refresh_from_db()
    assert monde['ke'].compteur_membres == 2


@pytest.mark.parametrize('saisie,attendu', [
    ('KN-E/0000123', 'KN-E/0000123'), ('kn-e / 123', 'KN-E/0000123'), ('  kt/1 ', 'KT/0000001'),
    ('mbr0000012', 'MBR0000012'), ('KN-E/12345678', None), ('MBR123', 'MBR0000123'), ('n-importe-quoi', None), ('', None), (None, None),
    ('kn e 19', 'KN-E/0000019'), ('KN E/19', 'KN-E/0000019'), ('kn - o 0000019', 'KN-O/0000019'), ('kn-e 19', 'KN-E/0000019'),
    ('bu 19', 'BU/0000019'), ('001KN-E', None), ('kn e', None),
])
def test_F20_normalisation_de_la_saisie(saisie, attendu):
    assert normaliser_identifiant(saisie) == attendu


# ---------------------------------------------------------------- stabilité

def test_F20_identifiant_inchange_au_changement_de_coordination(monde):
    m = _membre('Mobile', monde['ke'], monde['antenne_ke'])
    avant = m.identifiant
    m.province, m.antenne = monde['ko'], monde['antenne_ko']
    m.save(update_fields=['province', 'antenne'])
    m = _recharger(m)
    assert m.identifiant == avant == 'KN-E/0000001' and m.province == monde['ko']
    monde['ko'].refresh_from_db()
    assert monde['ko'].compteur_membres == 0  # la coordination d'arrivée n'a rien émis
    m.save()  # enregistrement complet : toujours rien
    assert _recharger(m).identifiant == avant


def test_F20_identifiant_inchange_par_rattachement_geographique(monde):
    from coptapp.services.geographie import rattacher_antenne
    pr = Compte.objects.create_superuser('su-rattache', 'su@example.invalid', 'x')
    m = _membre('Rattache', monde['ke'], monde['antenne_ke'])
    rattacher_antenne(pr, m, monde['antenne_ko'])
    m = _recharger(m)
    assert m.province == monde['ko'] and m.identifiant == 'KN-E/0000001'


def test_F20_identifiant_inchange_apres_deplacement_F24(monde):
    pr = _compte('pr', roles.PR)
    source = AssociationMembre.objects.create(nom='Source', province=monde['ke'], antenne=monde['antenne_ke'], etat='actif')
    dest = AssociationMembre.objects.create(nom='Destination', province=monde['ke'], antenne=monde['antenne_ke'], etat='actif')
    membres = [_membre(f'D{i}', monde['ke'], monde['antenne_ke'], structure=source) for i in range(2)]
    avant = {m.pk: m.identifiant for m in membres}
    assert deplacement.deplacer_en_lot(pr, list(avant), dest) == {'deplaces': 2, 'ignores': 0}
    for m in Membre.objects.filter(pk__in=avant):
        assert m.structure == dest and m.identifiant == avant[m.pk]


def test_F20_ancien_mbr_conserve_et_nouveaux_membres_sans_mbr(monde):
    ancien = _membre('Ancien', monde['ke'])
    Membre.objects.filter(pk=ancien.pk).update(identifiant=None, identifiant_mbr='MBR0000009')
    ancien = _recharger(ancien)
    assert attribuer_identifiant(ancien) == 'KN-E/0000002'
    ancien = _recharger(ancien)
    assert ancien.identifiant_mbr == 'MBR0000009' and ancien.identifiant and ancien.identifiant != ancien.identifiant_mbr
    nouveau = _membre('Nouveau', monde['ko'])
    assert nouveau.identifiant_mbr is None and _recharger(nouveau).identifiant_mbr is None


# ---------------------------------------------------------------- identifiant différé

def test_F20_coordination_sans_code_pas_d_identifiant_puis_attribue_au_rattachement(monde):
    m = _membre('Differe', monde['sans_code'])
    assert m.identifiant is None and attribuer_identifiant(m) is None
    m.province = monde['ke']
    m.save(update_fields=['province'])
    assert _recharger(m).identifiant == 'KN-E/0000001'


def test_F20_sans_coordination_pas_d_identifiant_puis_attribue_par_l_antenne(monde):
    m = _membre('Orphelin')
    assert m.identifiant is None
    m.antenne = monde['antenne_ko']
    m.save(update_fields=['antenne'])
    assert _recharger(m).identifiant == 'KN-O/0000001'


def test_F20_ancien_sigle_ne_sert_jamais_a_fabriquer_un_identifiant(monde):
    """Coordination avec sigle mais sans code officiel : jamais d'identifiant deviné."""
    assert monde['sans_code'].sigle == 'SC' and not monde['sans_code'].code
    m = _membre('Sigle seul', monde['sans_code'])
    assert m.identifiant is None


# ---------------------------------------------------------------- commande de rattrapage

def _commande(*options):
    sortie = StringIO()
    call_command('attribuer_identifiants_membres', *options, stdout=sortie)
    return sortie.getvalue()


def test_F20_commande_dry_run_idempotence_et_sortie_sans_donnee_personnelle(monde):
    a, b = _membre('Nom Secret Alpha', monde['sans_code']), _membre('Nom Secret Beta', monde['sans_code'])
    sans = _membre('Reste sans', None)
    Province.objects.filter(pk=monde['sans_code'].pk).update(code='NSC')  # codifiée après coup (sans passer par save)
    texte = _commande('--dry-run')
    assert Membre.objects.filter(identifiant__isnull=False).count() == 0  # rien d'écrit
    assert f'pk {a.pk}' in texte and f'pk {b.pk}' in texte and f'pk {sans.pk}' not in texte
    assert '2 identifiant(s) à attribuer' in texte and '1 membre(s) sans coordination codifiée' in texte
    assert Province.objects.get(pk=monde['sans_code'].pk).compteur_membres == 0
    texte = _commande()
    assert (_recharger(a).identifiant, _recharger(b).identifiant) == ('NSC/0000001', 'NSC/0000002')  # ordre : pk à date égale
    assert _recharger(sans).identifiant is None
    assert '2 identifiant(s) attribués' in texte
    for interdit in ('Secret', 'Alpha', 'Beta', 'NSC/'):
        assert interdit not in texte  # que des pk et des totaux
    assert set(re.findall(r'pk (\d+)', texte)) == {str(a.pk), str(b.pk)}
    # idempotence
    texte = _commande()
    assert '0 identifiant(s) attribués' in texte and 'pk ' not in texte
    assert (_recharger(a).identifiant, _recharger(b).identifiant) == ('NSC/0000001', 'NSC/0000002')
    assert Province.objects.get(pk=monde['sans_code'].pk).compteur_membres == 2


def test_F20_commande_ne_touche_pas_les_membres_deja_identifies(monde):
    m = _membre('Deja', monde['ke'])
    _commande()
    assert _recharger(m).identifiant == 'KN-E/0000001'
    monde['ke'].refresh_from_db()
    assert monde['ke'].compteur_membres == 1


# ---------------------------------------------------------------- migration des membres existants (0074)

def _migration_0074():
    return importlib.import_module('coptapp.migrations.0074_f20_identifiant_donnees')


def test_F20_migration_donnees_ordre_compteurs_et_rejouable(monde):
    ke, ko, sc = monde['ke'], monde['ko'], monde['sans_code']
    m1 = _membre('M1', ke)
    m2 = _membre('M2', ke)
    m3 = _membre('M3 supprime', ke)
    forcer_etat(m3, 'supprime', 'actif')
    m4 = _membre('M4 deja pris', ke)
    m5 = _membre('M5', ke)
    par_antenne = _membre('Par antenne', ke, monde['antenne_ko'])
    sans_code = _membre('Sans code', sc)
    sans_coord = _membre('Sans coordination')
    # Retour à l'état d'avant la reprise : aucun identifiant, compteurs à zéro, un numéro déjà pris (m4)
    Membre.objects.update(identifiant=None)
    Province.objects.update(compteur_membres=0)
    Membre.objects.filter(pk=m4.pk).update(identifiant='KN-E/0000004')
    # Ordre : date de création (NULL en premier) puis pk. m3 NULL, m2 < m1 < m5, `par antenne` en dernier
    Membre.objects.filter(pk=m3.pk).update(updated=None)
    Membre.objects.filter(pk=m2.pk).update(updated=datetime(2020, 1, 1, tzinfo=timezone.utc))
    for pk in (m1.pk, m5.pk, par_antenne.pk, m4.pk):
        Membre.objects.filter(pk=pk).update(updated=datetime(2021, 1, 1, tzinfo=timezone.utc))
    Membre.objects.filter(pk=m5.pk).update(updated=datetime(2022, 1, 1, tzinfo=timezone.utc))

    _migration_0074().remplir(apps_django, None)

    ident = {m.nom: m.identifiant for m in Membre.objects.all()}
    assert ident['M3 supprime'] == 'KN-E/0000001'  # supprimé logiquement : compté aussi, NULL en premier
    assert ident['M2'] == 'KN-E/0000002'
    assert ident['M1'] == 'KN-E/0000003'
    assert ident['M4 deja pris'] == 'KN-E/0000004'  # inchangé
    assert ident['M5'] == 'KN-E/0000005'
    assert ident['Par antenne'] == 'KN-O/0000001'  # coordination de l'antenne, pas celle de la province
    assert ident['Sans code'] is None and ident['Sans coordination'] is None  # jamais devinés
    assert Province.objects.get(pk=ke.pk).compteur_membres == 5
    assert Province.objects.get(pk=ko.pk).compteur_membres == 1
    assert Province.objects.get(pk=sc.pk).compteur_membres == 0
    valeurs = [v for v in ident.values() if v]
    assert len(valeurs) == len(set(valeurs)) == 6 and all(FORMAT.match(v) for v in valeurs)
    # rejouable : rien ne bouge
    _migration_0074().remplir(apps_django, None)
    assert {m.nom: m.identifiant for m in Membre.objects.all()} == ident
    assert Province.objects.get(pk=ke.pk).compteur_membres == 5
    # l'ancien MBR n'est jamais touché
    assert _recharger(m1).identifiant_mbr == m1.identifiant_mbr


def test_F20_migration_donnees_retour_arriere_sans_effet():
    """Le retour arrière de 0074 ne défait rien (les colonnes disparaissent avec 0073) : fonction sans effet de bord."""
    assert _migration_0074().rien(apps_django, None) is None


def test_F20_migrations_0073_a_0076_reversibles_et_sans_ecart(tmp_path):
    """Sous-processus, base SQLite temporaire : migrate, retour à 0072, nouvelle montée, makemigrations --check."""
    from tests.test_F25_migrations_reval import _manage
    base = tmp_path / 'f20-migration.sqlite3'
    _manage(base, 'migrate', '--noinput')
    _manage(base, 'migrate', 'coptapp', '0072', '--noinput')
    _manage(base, 'migrate', '--noinput')
    verification = _manage(base, 'makemigrations', '--check', '--dry-run')
    assert 'No changes detected' in verification.stdout


# ---------------------------------------------------------------- code de coordination figé

def test_F20_code_fige_des_qu_un_identifiant_est_emis(monde):
    ke = monde['ke']
    ke.refresh_from_db()
    assert not ke.code_fige()
    ke.code = 'ZX1'
    ke.save()  # aucun identifiant émis : modifiable
    ke.code = 'KN-E'
    ke.save()
    _membre('Premier', ke)
    assert ke.code_fige()
    ke.code = 'ZZ1'
    with pytest.raises(ValidationError):
        ke.save()
    with pytest.raises(ValidationError):
        ke.full_clean()
    assert Province.objects.get(pk=ke.pk).code == 'KN-E'


def test_F20_code_non_fige_pour_une_autre_coordination(monde):
    _membre('Premier', monde['ke'])
    ko = monde['ko']
    ko.code = 'ZW1'
    ko.save()
    assert Province.objects.get(pk=ko.pk).code == 'ZW1'


# ---------------------------------------------------------------- mobapp

def _donnees_inscription(province, **extra):
    d = {'province': province.id, 'nom': 'Inscrit Fictif', 'genre': 'HOMME', 'qualite': 'PROPRIETAIRE',
         'date_naissance': '1990-05-05', 'lieux_naissance': 'Kinshasa', 'password1': MDP, 'password2': MDP}
    d.update(extra)
    return d


def test_F20_mob_connexion_par_idf_et_par_nouvel_identifiant(client, monde):
    from django.contrib.auth.hashers import make_password
    m = _membre('Mobile', monde['ke'], idf='MBR0000042', password=make_password(MDP))
    assert m.identifiant == 'KN-E/0000001'
    for saisie in ('MBR0000042', 'KN-E/0000001', 'kn-e / 1', ' kn-e/0000001 '):
        client.logout()
        r = client.post(reverse('home-mob'), {'idf': saisie, 'pass': MDP})
        assert r.status_code == 302 and r['Location'] == reverse('session', kwargs={'id': m.id}), saisie
    r = client.post(reverse('home-mob'), {'idf': 'KN-E/0000001', 'pass': 'faux'})
    assert r.status_code == 200 and 'Identifiant ou mot de passe incorrect' in r.content.decode()


def test_F20_mob_identifiant_inconnu_ou_mal_forme_refuse(client, monde):
    from django.contrib.auth.hashers import make_password
    _membre('Mobile', monde['ke'], idf='MBR0000042', password=make_password(MDP))
    for saisie in ('KN-E/0000002', 'KN-O/0000001', 'KN-E/12345678', 'n-importe-quoi'):
        r = client.post(reverse('home-mob'), {'idf': saisie, 'pass': MDP})
        assert r.status_code == 200 and 'Identifiant ou mot de passe incorrect' in r.content.decode(), saisie


def test_F20_mob_limite_d_essais_commune_a_toutes_les_ecritures_d_un_identifiant(client, monde, settings):
    """M1 : KN-E/123, kn-e/0000123 et KN-E / 123 sont le même identifiant : leurs échecs se cumulent."""
    from django.contrib.auth.hashers import make_password
    _membre('Mobile', monde['ke'], password=make_password(MDP))
    limite = settings.AXES_FAILURE_LIMIT
    ecritures = ['KN-E/1', 'kn-e/0000001', 'KN-E / 1', 'kn-e/01'] * limite
    for saisie in ecritures[:limite]:
        r = client.post(reverse('home-mob'), {'idf': saisie, 'pass': 'faux'})
        assert r.status_code == 200, saisie
    for saisie in ('KN-E/0000001', 'kn-e / 1'):
        r = client.post(reverse('home-mob'), {'idf': saisie, 'pass': MDP})  # même le bon mot de passe est refusé
        assert r.status_code == 429, saisie


def test_F20_mob_identifiant_inconnu_meme_message_et_meme_duree(client, monde, settings):
    """Un identifiant inconnu est limité exactement comme un identifiant connu : même message, même blocage."""
    from django.contrib.auth.hashers import make_password
    _membre('Mobile', monde['ke'], password=make_password(MDP))
    from axes.models import AccessFailureLog
    corps = {}
    for nom, saisie in (('connu', 'KN-E/0000001'), ('inconnu', 'KN-E/0000999')):
        AccessFailureLog.objects.all().delete()
        for _ in range(settings.AXES_FAILURE_LIMIT):
            r = client.post(reverse('home-mob'), {'idf': saisie, 'pass': 'faux'})
            assert r.status_code == 200 and 'Identifiant ou mot de passe incorrect' in r.content.decode()
        r = client.post(reverse('home-mob'), {'idf': saisie, 'pass': 'faux'})
        corps[nom] = (r.status_code, 'Trop d' in r.content.decode())
    assert corps['connu'] == corps['inconnu'] == (429, True)


def test_F20_mob_recherche_par_identifiant_sinon_par_idf(client, monde):
    """F1 : un nouvel identifiant ne trouve pas un membre dont ``idf`` aurait la même valeur ; une saisie MBR cherche ``idf``."""
    from django.contrib.auth.hashers import make_password
    piege = _membre('Piege', monde['ko'], idf='KN-E/0000001', password=make_password('autre-mdp-fictif-1'))
    vrai = _membre('Vrai', monde['ke'], password=make_password(MDP))
    assert vrai.identifiant == 'KN-E/0000001' and piege.identifiant == 'KN-O/0000001'
    r = client.post(reverse('home-mob'), {'idf': 'KN-E/0000001', 'pass': MDP})
    assert r.status_code == 302 and r['Location'] == reverse('session', kwargs={'id': vrai.id})
    client.logout()
    r = client.post(reverse('home-mob'), {'idf': 'KN-E/0000001', 'pass': 'autre-mdp-fictif-1'})
    assert r.status_code == 200


def test_F20_mob_membre_supprime_ne_se_connecte_pas_par_le_nouvel_identifiant(client, monde):
    from django.contrib.auth.hashers import make_password
    m = _membre('Supprime', monde['ke'], idf='MBR0000043', password=make_password(MDP))
    forcer_etat(m, 'supprime', 'actif')
    r = client.post(reverse('home-mob'), {'idf': 'KN-E/0000001', 'pass': MDP})
    assert r.status_code == 200 and 'Identifiant ou mot de passe incorrect' in r.content.decode()


def test_F20_mob_inscription_recoit_un_identifiant_et_garde_idf_mbr(client, monde):
    r = client.post(reverse('register'), _donnees_inscription(monde['ke']))
    membre = Membre.objects.get(nom='Inscrit Fictif')
    assert r.status_code == 302
    assert membre.identifiant == 'KN-E/0000001'
    # idf mobile inchangé VOLONTAIREMENT (décision du 2026-11-29, docs/decisions.md) : l'application mobile déjà distribuée l'attend
    assert membre.idf == 'MBR' + str(membre.id).zfill(7)
    assert membre.identifiant_mbr is None  # plus de MBR pour les nouveaux membres
    # le nouvel inscrit peut se connecter avec le nouvel identifiant
    client.logout()
    assert client.post(reverse('home-mob'), {'idf': 'kn-e/1', 'pass': MDP}).status_code == 302


def test_F20_mob_inscription_coordination_sans_code_identifiant_differe(client, monde):
    from coptapp.models import Ville
    Ville.objects.create(nom='Ville fictive', province=monde['sans_code'])  # le formulaire ne propose que les coordinations « réelles »
    r = client.post(reverse('register'), _donnees_inscription(monde['sans_code']))
    membre = Membre.objects.get(nom='Inscrit Fictif')
    assert r.status_code == 302 and membre.identifiant is None and membre.idf == 'MBR' + str(membre.id).zfill(7)


# ---------------------------------------------------------------- F-50 : recherche

@pytest.fixture
def recherche(monde):
    cible = _membre('Zorro Recherche', monde['ke'], monde['antenne_ke'])
    Membre.objects.filter(pk=cible.pk).update(identifiant='KN-E/0000123', identifiant_mbr='MBR0000777')
    hors = _membre('Yvan Hors Perimetre', monde['ko'], monde['antenne_ko'])
    Membre.objects.filter(pk=hors.pk).update(identifiant='KN-O/0000456', identifiant_mbr='MBR0000888')
    return {**monde, 'cible': _recharger(cible), 'hors': _recharger(hors),
            'su': Compte.objects.create_superuser('su-f50', 'su50@example.invalid', 'x'),
            'vp_ke': _compte('vp-ke', roles.VP, coordination=monde['ke'])}


def _chercher(client, champ):
    return client.post(reverse('recherche'), {'champ': champ, 'search': 'search'}).content.decode()


@pytest.mark.parametrize('saisie', ['KN-E/0000123', 'kn-e/0000123', 'kn-e / 123', ' KN-E/123 ', 'mbr0000777', 'MBR 0000777', '0000123'])
def test_F50_recherche_par_nouvel_identifiant_ancien_mbr_et_saisie_normalisee(client, recherche, saisie):
    client.force_login(recherche['su'])
    assert 'Zorro Recherche' in _chercher(client, saisie)
    liste = membres_filtres(recherche['su'], {'q': saisie})
    assert [m.nom for m in liste] == ['Zorro Recherche']


def test_F50_recherche_distingue_les_membres(client, recherche):
    client.force_login(recherche['su'])
    corps = _chercher(client, 'kn-o / 456')
    assert 'Yvan Hors Perimetre' in corps and 'Zorro Recherche' not in corps


@pytest.mark.parametrize('saisie', ['KN-O/0000456', 'kn-o / 456', 'MBR0000888', '0000456'])
def test_F50_hors_perimetre_resultat_vide(client, recherche, saisie):
    client.force_login(recherche['vp_ke'])
    corps = _chercher(client, saisie)
    assert 'Yvan Hors Perimetre' not in corps and 'Aucun résultat' in corps
    assert list(membres_filtres(recherche['vp_ke'], {'q': saisie})) == []
    # et dans son périmètre, le même compte trouve
    assert 'Zorro Recherche' in _chercher(client, 'kn-e / 123')


def test_F50_recherche_inconnue_ou_hors_norme_vide(client, recherche):
    client.force_login(recherche['su'])
    for saisie in ('KN-E/0009999', 'KN-E/12345678', 'MBR0009999'):
        assert 'Aucun résultat' in _chercher(client, saisie), saisie


def test_F50_recherche_ne_modifie_rien_en_get(client, recherche):
    client.force_login(recherche['su'])
    avant = list(Membre.objects.order_by('pk').values_list('pk', 'identifiant', 'identifiant_mbr'))
    client.get(reverse('recherche'), {'champ': 'KN-E/0000123', 'search': 'search'})
    assert list(Membre.objects.order_by('pk').values_list('pk', 'identifiant', 'identifiant_mbr')) == avant


def test_F50_liste_des_engins_cherche_par_identifiant_du_proprietaire(recherche):
    from datetime import date
    from coptapp.models import Moto
    from coptapp.services.engins import lister_engins
    Moto.objects.create(proprietaire=recherche['cible'], abonnement=date(2030, 1, 1), numero='001KN-E')
    for saisie in ('kn-e / 123', 'KN-E/0000123', 'mbr0000777'):
        page = lister_engins(recherche['su'], {'q': saisie}).page_obj
        assert [e.numero for e in page.object_list] == ['001KN-E'], saisie
    assert list(lister_engins(recherche['vp_ke'], {'q': 'kn-o / 456'}).page_obj.object_list) == []


# ---------------------------------------------------------------- F-27 : carte

@pytest.fixture
def carte_monde(monde, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / 'media'
    settings.PRIVATE_MEDIA_ROOT = tmp_path / 'prive'
    settings.SITE_PUBLIC_URL = 'https://fenamordc.cd'
    membre = _membre('Carte Fictive', monde['ke'], monde['antenne_ke'])
    forcer_etat(membre, 'actif')
    return {**monde, 'membre': _recharger(membre), 'pr': _compte('pr-carte', roles.PR)}


def test_F27_carte_affiche_le_nouvel_identifiant_en_plaque(client, carte_monde):
    membre = carte_monde['membre']
    assert membre.identifiant == 'KN-E/0000001'
    prepare = cartes.preparer(carte_monde['pr'], [membre.identifiant])
    assert (prepare[0]['numero'], prepare[0]['code'], prepare[0]['numero_suite']) == ('KN-E/0000001', 'KN-E', '0000001')
    client.force_login(carte_monde['pr'])
    html = client.get(reverse('cartes-apercu'), {'m': [membre.identifiant]}).content.decode()
    assert '<span class="carte-imp-ident-code">KN-E</span><span class="carte-imp-ident-suite">/0000001</span>' in html
    assert 'MBR' not in html


def test_F27_carte_accepte_la_saisie_normalisee(carte_monde):
    prepare = cartes.preparer(carte_monde['pr'], ['kn-e / 1'])
    assert prepare[0]['numero'] == 'KN-E/0000001'


def test_F27_carte_journal_porte_le_nouvel_identifiant(carte_monde):
    from compte.models import JournalAction
    prepare = cartes.preparer(carte_monde['pr'], ['KN-E/0000001'])
    cartes.journaliser_impression(carte_monde['pr'], prepare)
    ligne = JournalAction.objects.filter(action=JournalAction.Action.IMPRESSION_CARTES).latest('pk')
    assert ligne.apres['identifiants'] == ['KN-E/0000001']


def test_F27_refus_identifiant_non_attribue(client, carte_monde):
    """Membre actif d'une coordination sans code : pas de carte, motif « identifiant non attribué » (avant le motif « non actif »)."""
    sans = _membre('Sans Identifiant', carte_monde['sans_code'])
    forcer_etat(sans, 'actif')
    sans = _recharger(sans)
    assert sans.identifiant is None
    assert cartes.motif_indisponibilite(sans) == cartes.MOTIF_SANS_IDENTIFIANT == 'Carte indisponible : identifiant non attribué'
    inactif = _recharger(_membre('Sans Identifiant Saisi', carte_monde['sans_code']))
    assert cartes.motif_indisponibilite(inactif) == cartes.MOTIF_SANS_IDENTIFIANT
    liste = cartes.annoter_eligibilite([sans, _recharger(carte_monde['membre'])])
    assert (liste[0].carte_delivrable, liste[0].carte_motif) == (False, cartes.MOTIF_SANS_IDENTIFIANT)
    assert liste[1].carte_delivrable is True
    # aucune carte ne sort pour un membre sans identifiant, quelle que soit la valeur transmise
    client.force_login(carte_monde['pr'])
    for valeur in ('', 'None', 'null', str(sans.pk)):
        assert client.get(reverse('cartes-apercu'), {'m': [valeur]}).status_code in (400, 404), valeur
        assert client.get(reverse('cartes-apercu'), {'m': [valeur], 'mode': 'repete'}).status_code in (400, 404), valeur


def test_F27_refus_identifiant_non_attribue_devient_delivrable_apres_rattachement(carte_monde):
    sans = _membre('Rattache Plus Tard', carte_monde['sans_code'])
    forcer_etat(sans, 'actif')
    sans.province = carte_monde['ke']
    sans.save(update_fields=['province'])
    sans = _recharger(sans)
    assert sans.identifiant == 'KN-E/0000002' and cartes.motif_indisponibilite(sans) == ''
    assert len(cartes.preparer(carte_monde['pr'], [sans.identifiant], 'repete')) == cartes.PLAFOND


# ---------------------------------------------------------------- revue de sécurité : concurrence (F5) et journaux (F4)

def test_F20_attribution_instance_perimee_garde_l_identifiant_deja_attribue(monde):
    """F5 : une instance qui croit n'avoir aucun identifiant (autre requête passée entre-temps) ne consomme pas de numéro."""
    m = _membre('Concurrent', monde['ke'])
    perimee = _recharger(m)
    perimee.identifiant = None
    assert attribuer_identifiant(perimee) == 'KN-E/0000001' and perimee.identifiant == 'KN-E/0000001'
    monde['ke'].refresh_from_db()
    assert monde['ke'].compteur_membres == 1 and _recharger(m).identifiant == 'KN-E/0000001'


def test_F20_attribution_ecriture_conditionnelle_ne_remplace_jamais_un_identifiant(monde, monkeypatch):
    """F5 : même si la lecture sous verrou ne voit rien (instantané périmé), l'écriture filtrée ``identifiant IS NULL`` ne l'écrase pas."""
    from django.db import models
    m = _membre('Course', monde['ke'])
    perimee = _recharger(m)
    perimee.identifiant = None
    lire = models.QuerySet.values_list

    def aveugle(self, *champs, **kw):
        qs = lire(self, *champs, **kw)
        return qs if champs != ('identifiant',) or not self.query.select_for_update else qs.none()
    monkeypatch.setattr(models.QuerySet, 'values_list', aveugle)
    assert attribuer_identifiant(perimee) == 'KN-E/0000001'
    monde['ke'].refresh_from_db()
    assert monde['ke'].compteur_membres == 1 and _recharger(m).identifiant == 'KN-E/0000001'


@pytest.mark.parametrize('avant,apres', [
    ('Not Found: /api/v1/site/verifier/membre/KN-E/0000123/', 'Not Found: /api/v1/site/verifier/membre/***'),
    ('Not Found: /api/v1/site/verifier/membre/MBR0000012/', 'Not Found: /api/v1/site/verifier/membre/***'),
    ('Too Many Requests: /api/v1/site/verifier/engin/abc123/', 'Too Many Requests: /api/v1/site/verifier/engin/***'),
    ('Not Found: /v/jeton-secret-fictif/', 'Not Found: /v/***/'),
    ('Not Found: /membres/12/', 'Not Found: /membres/12/'),
])
def test_F20_journal_masque_identifiants_et_jetons(avant, apres):
    import logging
    from fenamo.journal import MasquerVerificationPublique
    record = logging.LogRecord('django.request', logging.WARNING, __file__, 1, 'Not Found: %s', ('X',), None)
    record.msg, record.args = avant, ()
    assert MasquerVerificationPublique().filter(record) is True
    assert record.getMessage() == apres


def test_F20_journal_configuration_active_sur_le_gestionnaire_console():
    from django.conf import settings
    assert 'masquer_verification' in settings.LOGGING['handlers']['console']['filters']
    assert settings.LOGGING['filters']['masquer_verification']['()'] == 'fenamo.journal.MasquerVerificationPublique'
