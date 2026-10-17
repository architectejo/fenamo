"""Commande charger_donnees_demo : refus hors DEBUG, jeu fictif complet, marquage, idempotence, réinitialisation ciblée, graine,
aucune donnée réelle. Les fichiers générés vont dans un dossier temporaire (jamais dans media/ du dépôt)."""
import io
import os
import re
import sqlite3

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from compte.models import Compte, JournalAction, Nomination
from coptapp.models import Antenne, AssociationMembre, Communique, Membre, Moto, Province, TarifFrais
from coptapp.services import donnees_demo as demo
from tests.test_plan_url import hachage_rapide  # noqa: F401

PETIT = ('--associations', '8', '--membres', '24', '--engins', '12')


@pytest.fixture(autouse=True)
def medias_temporaires(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / 'media'
    settings.PRIVATE_MEDIA_ROOT = tmp_path / 'media_prive'


def _lancer(*args):
    sortie = io.StringIO()
    call_command('charger_donnees_demo', *args, stdout=sortie)
    return sortie.getvalue()


@pytest.fixture
def debug(settings):
    settings.DEBUG = True


def _instantane():
    return (sorted(Membre.objects.filter(idf__startswith='DEMO').values_list('idf', 'nom', 'etat', 'telephone')),
            sorted(AssociationMembre.objects.filter(num_justice__startswith='DEMO').values_list('num_justice', 'nom', 'etat')),
            sorted(Moto.objects.filter(num_chassie__startswith='DEMO').values_list('num_chassie', 'numero', 'etat', 'type_engin')))


@pytest.mark.django_db
def test_F02_demo_refuse_hors_debug(settings):
    settings.DEBUG = False
    with pytest.raises(CommandError):
        _lancer()
    assert not Compte.objects.filter(username__startswith='demo.').exists() and not Membre.objects.exists()


def test_F02_demo_pas_d_option_pour_passer_outre_debug():
    from compte.management.commands.charger_donnees_demo import Command
    parser = Command().create_parser('manage.py', 'charger_donnees_demo')
    options = {a for action in parser._actions for a in action.option_strings}
    assert '--force-prod' not in options and not any('prod' in o or 'debug' in o for o in options)


@pytest.mark.django_db
def test_F02_demo_charge_associations_membres_engins_et_roles(debug):
    sortie = _lancer(*PETIT)
    assert AssociationMembre.objects.filter(num_justice__startswith='DEMO', origine='interne').count() == 8
    assert {'actif', 'saisi', 'valide_province', 'renvoye'} <= set(AssociationMembre.objects.values_list('etat', flat=True))
    assert AssociationMembre.objects.filter(origine='site', etat='saisi', num_justice__startswith='DEMO').count() == 1  # demande en cours
    assert AssociationMembre.objects.exclude(logo='').exists() and AssociationMembre.objects.filter(logo='').exists()
    assert set(AssociationMembre.objects.exclude(qualite='').values_list('qualite', flat=True))
    membres = Membre.objects.filter(idf__startswith='DEMO')
    assert membres.count() == 24 + 5
    assert {'actif', 'saisi', 'valide_antenne', 'valide_province', 'renvoye', 'supprime'} <= set(membres.values_list('etat', flat=True))
    assert membres.filter(structure__isnull=True).exists() and membres.filter(structure__isnull=False).exists()
    assert membres.exclude(photo='').exists() and membres.filter(jeton_qr='').count() == 0
    engins = Moto.objects.filter(num_chassie__startswith='DEMO')
    assert engins.count() == 12 and set(engins.values_list('type_engin', flat=True)) <= {'moto', 'tricycle'}
    assert all(e.jeton_qr and e.numero for e in engins)
    assert all(e.proprietaire.qualite in ('PROPRIETAIRE', 'MOTARD ET PROPRIETAIRE') for e in engins)  # propriétaire d'un engin : jamais « motard » seul
    assert Communique.objects.filter(titre__startswith='[DEMO]').count() == 4
    assert {n.role for n in Nomination.objects.filter(active=True, compte__username__startswith='demo.')} == {'PR', 'VN', 'VP', 'VA', 'AT', 'VI', 'ED'}
    assert TarifFrais.objects.filter(decision_reference__startswith='[DEMO]').count() == 5
    assert 'Mots de passe TEMPORAIRES' in sortie and 'Base utilisée' in sortie


@pytest.mark.django_db
def test_F02_demo_mots_de_passe_affiches_une_fois_et_haches(debug):
    sortie = _lancer(*PETIT)
    affiches = dict(re.findall(r'^(demo\.\w+|DEMO-MOB)\s+.*?\s(\S{12})$', sortie, flags=re.M))
    assert set(affiches) == {'demo.pr', 'demo.vn', 'demo.vp', 'demo.va', 'demo.at', 'demo.vi', 'demo.ed', 'DEMO-MOB'}
    for identifiant, mdp in affiches.items():
        if identifiant == 'DEMO-MOB':
            membre = Membre.objects.get(idf='DEMO-MOB')
            assert membre.password != mdp and membre.password.startswith(('md5$', 'pbkdf2_', 'argon2', 'bcrypt'))
            from django.contrib.auth.hashers import check_password
            assert check_password(mdp, membre.password)
        else:
            compte = Compte.objects.get(username=identifiant)
            assert compte.password != mdp and compte.check_password(mdp) and compte.doit_changer_mot_de_passe
    # rien n'est conservé en clair, ni dans le journal ni dans les données
    for mdp in affiches.values():
        assert not JournalAction.objects.filter(apres__icontains=mdp).exists()
    assert 'Mots de passe' not in _lancer(*PETIT)  # deuxième passage : rien n'est réaffiché


@pytest.mark.django_db
def test_F02_demo_tout_est_marque(debug):
    avant_coordinations = list(Province.objects.order_by('pk').values_list('pk', 'nom', 'code'))
    _lancer(*PETIT)
    assert not Membre.objects.exclude(idf__startswith='DEMO').exists()
    assert not AssociationMembre.objects.exclude(num_justice__startswith='DEMO').exists()
    assert not Moto.objects.exclude(num_chassie__startswith='DEMO').exists()
    assert not Compte.objects.exclude(username__startswith='demo.').exists()
    assert not Communique.objects.exclude(titre__startswith='[DEMO]').exists()
    assert list(Province.objects.order_by('pk').values_list('pk', 'nom', 'code')) == avant_coordinations and len(avant_coordinations) == 27


@pytest.mark.django_db
def test_F02_demo_utilise_les_antennes_existantes_sans_en_creer(debug):
    existante = Antenne.objects.create(coordination=Province.objects.filter(code__isnull=False).first(), nom='Antenne existante', type='commune')
    _lancer(*PETIT)
    assert not Antenne.objects.filter(code__startswith='DEMO').exists()
    assert set(Membre.objects.filter(idf__startswith='DEMO').values_list('antenne_id', flat=True)) == {existante.pk}
    _lancer('--reinitialiser', *PETIT)
    assert Antenne.objects.filter(pk=existante.pk).exists()


@pytest.mark.django_db
def test_F02_demo_idempotente(debug):
    _lancer(*PETIT)
    avant = _instantane(), Compte.objects.count(), JournalAction.objects.count(), Communique.objects.count(), TarifFrais.objects.count()
    _lancer(*PETIT)
    _lancer()
    assert (_instantane(), Compte.objects.count(), JournalAction.objects.count(), Communique.objects.count(), TarifFrais.objects.count()) == avant


@pytest.mark.django_db
def test_F02_demo_reinitialiser_ne_supprime_que_le_marque(debug):
    reel = Membre.objects.create(nom='Fiche non démo', idf='MBR0000001')
    association = AssociationMembre.objects.create(nom='Association non démo', sigle='AND', num_justice='F92-REEL')
    engin = Moto.objects.create(proprietaire=reel, abonnement='2030-01-01', num_chassie='REEL-1', numero='001XX')
    compte = Compte.objects.create_user('jean.reel', password='x')
    _lancer(*PETIT)
    avant = _instantane()
    sortie = _lancer('--reinitialiser', *PETIT)
    assert _instantane() == avant  # même graine : mêmes données
    assert 'Objets de démo supprimés' in sortie
    for objet in (reel, association, engin, compte):
        assert type(objet).objects.filter(pk=objet.pk).exists()
    assert Compte.objects.filter(username__startswith='demo.').count() == 7


@pytest.mark.django_db
def test_F02_demo_reinitialiser_supprime_aussi_les_fichiers(debug, tmp_path, django_capture_on_commit_callbacks):
    _lancer(*PETIT)
    dossier = tmp_path / 'media_prive'
    assert any(dossier.iterdir())
    with django_capture_on_commit_callbacks(execute=True):  # le nettoyage des fichiers se fait à la validation de la transaction
        _lancer('--reinitialiser', '--membres', '0', '--associations', '0', '--engins', '0')
    restants = [p for p in dossier.rglob('*') if p.is_file()]
    assert len(restants) <= 16  # 5 porteurs de rôle (photo + vignette) et les 2 demandes d'adhésion rechargées (3 pièces chacune) : rien d'ancien


@pytest.mark.django_db
def test_F02_demo_graine_reproductible_et_variable(debug):
    _lancer('--graine', '5', *PETIT)
    a = _instantane()
    _lancer('--reinitialiser', '--graine', '5', *PETIT)
    assert _instantane() == a
    _lancer('--reinitialiser', '--graine', '6', *PETIT)
    assert _instantane() != a


@pytest.mark.django_db
def test_F02_demo_effectifs_invalides_refuses(debug):
    with pytest.raises(CommandError):
        _lancer('--membres', '-1')
    with pytest.raises(CommandError):
        _lancer('--engins', '999999')
    assert not Membre.objects.exists()


@pytest.mark.django_db
def test_F02_demo_conserve_un_tarif_existant(debug):
    from datetime import date
    TarifFrais.objects.create(type='carte', montant_cdf=777, date_effet=date(2020, 1, 1))
    sortie = _lancer(*PETIT)
    assert TarifFrais.objects.filter(type='carte').count() == 1 and TarifFrais.objects.get(type='carte').montant_cdf == 777
    assert 'tarif carte' in sortie
    _lancer('--reinitialiser', *PETIT)
    assert TarifFrais.objects.filter(type='carte', montant_cdf=777).exists()


@pytest.mark.django_db
def test_F02_demo_paiement_active_seulement_sur_demande(debug):
    from virtrine.models import Config
    _lancer(*PETIT)
    assert not Config.instance().paiement_en_ligne_actif
    _lancer('--reinitialiser', '--activer-paiement', *PETIT)
    assert Config.instance().paiement_en_ligne_actif


# ------------------------------------------------------------------ aucune donnée réelle

@pytest.mark.django_db
def test_F02_demo_formes_fictives_reconnaissables(debug):
    _lancer(*PETIT)
    for m in Membre.objects.filter(idf__startswith='DEMO'):
        assert m.mail.endswith('@demo.invalid') and m.telephone.startswith('+243 00 000 ')
        assert m.numero_carte_d_electeur.startswith('DEMO-') and m.permis.startswith('DEMO-')
    for a in AssociationMembre.objects.all():
        assert a.email.endswith('.invalid') and a.phone.startswith('+243 00 000 ') and a.nom.lower().startswith('association démo')
    for e in Moto.objects.all():
        assert e.num_plaque.startswith('DM') and e.num_moteur.startswith('DEMO-')
    for c in Compte.objects.all():
        assert c.email.endswith('@demo.invalid')


def _valeurs_ancien_projet(chemin):
    """Toutes les valeurs texte de l'ancienne base (lecture seule), normalisées : minuscules, sans espaces ; chiffres seuls pour les téléphones."""
    connexion = sqlite3.connect(f'file:{chemin}?mode=ro', uri=True)
    try:
        valeurs = set()
        for (table,) in connexion.execute("select name from sqlite_master where type='table'").fetchall():
            for ligne in connexion.execute(f'select * from "{table}"'):
                for v in ligne:
                    if isinstance(v, str) and len(v.strip()) >= 5:
                        valeurs.add(re.sub(r'\s+', '', v.lower()))
                        chiffres = re.sub(r'\D', '', v)
                        if len(chiffres) >= 9:
                            valeurs.add(chiffres)
        return valeurs
    finally:
        connexion.close()


@pytest.mark.django_db
def test_F02_demo_aucune_valeur_de_l_ancien_projet(debug):
    """Si ``FENAMO_ANCIEN_DB`` désigne une COPIE extraite de l'ancienne base (hors dépôt), aucune valeur générée ne doit y figurer."""
    chemin = os.environ.get('FENAMO_ANCIEN_DB')
    if not chemin or not os.path.exists(chemin):
        pytest.skip("FENAMO_ANCIEN_DB non défini : extraire fenamo.zip hors du dépôt et pointer vers db.sqlite3")
    reel = _valeurs_ancien_projet(chemin)
    for graine in ('1', '2026', '99'):
        _lancer('--reinitialiser', '--graine', graine, '--associations', '30', '--membres', '300', '--engins', '200')
        generees = set()
        for m in Membre.objects.all():
            generees.update({m.nom, m.telephone, m.mail, m.adresse, m.numero_carte_d_electeur, m.permis})
        for a in AssociationMembre.objects.all():
            generees.update({a.nom, a.phone, a.email, a.num_justice, a.nom_responsable})
        for e in Moto.objects.all():
            generees.update({e.num_plaque, e.num_moteur, e.num_chassie, e.numero})
        normalisees = set()
        for v in generees:
            if v:
                normalisees.add(re.sub(r'\s+', '', v.lower()))
                chiffres = re.sub(r'\D', '', v)
                if len(chiffres) >= 9:
                    normalisees.add(chiffres)
        communes = normalisees & reel
        assert not communes, f"{len(communes)} valeur(s) fictive(s) coïncident avec l'ancien projet (graine {graine})"


def test_F02_demo_les_listes_de_noms_sont_fictives_et_sans_doublon():
    for liste in (demo.PRENOMS_H, demo.PRENOMS_F, demo.NOMS):
        assert len(liste) == len(set(liste))


@pytest.mark.django_db
def test_F02_demo_reinitialiser_avec_nomination_et_paiement_sur_association_de_demo(debug):
    from coptapp.models import Paiement
    _lancer(*PETIT)
    association = AssociationMembre.objects.filter(num_justice__startswith='DEMO', origine='interne').first()
    compte_reel = Compte.objects.create_user('jean.reel', password='x')
    reelle = AssociationMembre.objects.create(nom='Association non démo', sigle='AND', num_justice='F92-REEL')
    Nomination.objects.create(compte=compte_reel, role='VI')  # nomination non marquée : doit rester
    Nomination.objects.create(compte=Compte.objects.get(username='demo.vi'), role='VI', association=association, active=False)
    Paiement.objects.create(type='adhesion', montant=25000, association=association)
    paiement_reel = Paiement.objects.create(type='adhesion', montant=25000, association=reelle)
    _lancer('--reinitialiser', *PETIT)  # ne lève plus RestrictedError
    assert not Paiement.objects.filter(association__num_justice__startswith='DEMO').exists()
    assert Paiement.objects.filter(pk=paiement_reel.pk).exists() and Nomination.objects.filter(compte=compte_reel).exists()
    assert AssociationMembre.objects.filter(num_justice__startswith='DEMO', origine='interne').count() == 8
    avant = _instantane(), Compte.objects.count()
    _lancer('--reinitialiser', *PETIT)  # idempotence : même résultat à chaque passage
    assert (_instantane(), Compte.objects.count()) == avant
