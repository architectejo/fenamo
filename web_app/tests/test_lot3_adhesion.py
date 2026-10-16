"""Lot 3, B5 : demande d'adhésion venue du site (F-12b), suivi public, e-mails des décisions (F-13), paiement d'adhésion.
Données fictives uniquement ; e-mails capturés par la boîte de test de Django (``mail.outbox``)."""
import json
import smtplib
from datetime import timedelta

import pytest
from django.contrib.contenttypes.models import ContentType
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from compte.models import Compte, JournalAction, Nomination
from coptapp.models import Antenne, AssociationMembre, Notification, Paiement, Province, TarifFrais
from coptapp.services import adhesion as svc
from coptapp.services import associations as circuit
from coptapp.services import paiement
from coptapp.services.paiement import simulation
from virtrine.models import Config

PDF = b'%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n'
MAIL = 'Responsable@Example.invalid'


@pytest.fixture(autouse=True)
def stockage_temporaire(settings, tmp_path):
    settings.PRIVATE_MEDIA_ROOT = tmp_path / 'prive'
    settings.MEDIA_ROOT = tmp_path / 'media'
    settings.PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
    settings.EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
    settings.DEBUG = True
    settings.PAIEMENT_FOURNISSEUR = 'simulation'


def pdf(nom='x.pdf', contenu=PDF):
    return SimpleUploadedFile(nom, contenu, content_type='application/pdf')


def compte(nom, role, **perimetre):
    c = Compte.objects.create_user(nom, f'{nom}@example.invalid', 'mdp-test-123')
    Nomination.objects.create(compte=c, role=role, **perimetre)
    return c


@pytest.fixture
def monde(db):
    p1 = Province.objects.create(nom='Province Un', sigle='P1', code='PU')
    p2 = Province.objects.create(nom='Province Deux', sigle='P2', code='PD')
    a1 = Antenne.objects.create(nom='Antenne 1', coordination=p1)
    a2 = Antenne.objects.create(nom='Antenne 2', coordination=p2)
    return {'p1': p1, 'p2': p2, 'a1': a1, 'a2': a2, 'va': compte('va1', 'VA', antenne=a1), 'vp': compte('vp1', 'VP', coordination=p1),
            'vn': compte('vn1', 'VN'), 'vp2': compte('vp2', 'VP', coordination=p2)}


def donnees(m, **autres):
    base = {'nom': 'Association Fictive des Taximen', 'sigle': 'AFT', 'type_acte': 'f92', 'num_acte': 'F92-2026-001',
            'ville_siege': 'Ville Fictive', 'adresse_siege': 'Avenue fictive 1', 'coordination': m['p1'].pk, 'antenne': m['a1'].pk,
            'nom_responsable': 'Responsable Fictif', 'telephone': '+243 81 234 56 78', 'mail': MAIL, 'charte_acceptee': True}
    base.update(autres)
    return base


def pieces(**autres):
    base = {'piece_statuts': pdf('a.pdf'), 'piece_agrement': pdf('b.pdf')}
    base.update(autres)
    return base


@pytest.fixture
def deposer(monde, django_capture_on_commit_callbacks):
    def _deposer(**autres):
        with django_capture_on_commit_callbacks(execute=True):
            return svc.recevoir_demande_adhesion(donnees(monde, **autres), pieces())
    return _deposer


# ---------------------------------------------------------------- réception

def test_F12b_demande_creee_a_l_etat_saisi(deposer, monde):
    r = deposer()
    a = r.association
    assert r.reference_suivi.startswith('ADH-') and len(r.reference_suivi) == 14 and a.reference_suivi == r.reference_suivi
    assert (a.etat, a.origine, a.type_acte, a.num_justice) == ('saisi', 'site', 'f92', 'F92-2026-001')
    assert a.province == monde['p1'] and a.antenne == monde['a1'] and a.phone == '+243812345678' and a.mail_demandeur == MAIL.lower()
    assert a.charte_acceptee_le is not None and a.ville_siege == 'Ville Fictive' and a.mise_a_jour is not None
    assert a.piece_statuts and a.piece_agrement and not a.piece_paiement
    assert 'media_prive' in str(a.piece_statuts.path) or 'prive' in str(a.piece_statuts.path)


def test_F12b_references_distinctes_et_non_sequentielles(deposer):
    a = deposer(num_acte='F92-A')
    b = deposer(num_acte='F92-B')
    assert a.reference_suivi != b.reference_suivi


def test_F12b_journal_sans_donnees_personnelles(deposer):
    a = deposer().association
    ligne = JournalAction.objects.get(action='creation', objet_type=ContentType.objects.get_for_model(AssociationMembre), objet_id=a.pk)
    brut = json.dumps([ligne.avant, ligne.apres, ligne.motif, ligne.objet_libelle])
    assert ligne.auteur is None and ligne.apres['etat'] == 'saisi' and ligne.antenne == a.antenne
    assert 'example.invalid' not in brut and '812345678' not in brut and 'Responsable Fictif' not in brut


def test_F12b_notification_du_va_de_l_antenne(deposer, monde):
    deposer()
    assert Notification.objects.filter(user=monde['va']).count() == 1
    assert Notification.objects.filter(user=monde['vp']).count() == 0
    assert not Notification.objects.filter(user=monde['vp2']).exists()


def test_F12b_repli_sur_les_vp_sans_va(monde, deposer):
    Nomination.objects.filter(compte=monde['va']).update(active=False)
    deposer()
    assert Notification.objects.filter(user=monde['vp']).count() == 1 and Notification.objects.filter(user=monde['va']).count() == 0


def test_F12b_accuse_par_email_avec_la_reference(deposer):
    r = deposer()
    assert len(mail.outbox) == 1
    m = mail.outbox[0]
    assert m.to == [MAIL.lower()] and r.reference_suivi in m.body and 'Association Fictive' in m.body
    assert 'va1' not in m.body and 'vp1' not in m.body


def test_F12b_echec_smtp_jamais_bloquant(monde, settings, django_capture_on_commit_callbacks, caplog):
    settings.EMAIL_BACKEND = 'tests.test_lot3_adhesion.SmtpEnPanne'
    with caplog.at_level('WARNING'), django_capture_on_commit_callbacks(execute=True):
        r = svc.recevoir_demande_adhesion(donnees(monde), pieces())
    assert AssociationMembre.objects.filter(reference_suivi=r.reference_suivi).exists()
    assert "Envoi d'e-mail impossible" in caplog.text and 'SMTPException' in caplog.text


class SmtpEnPanne:
    """Backend de test : le serveur SMTP est injoignable."""

    def __init__(self, *a, **k):
        pass

    def send_messages(self, messages):
        raise smtplib.SMTPException('serveur injoignable')


def test_F12b_doublon_f92_409_insensible_a_la_casse(deposer, monde):
    deposer()
    with pytest.raises(svc.ActeDejaEnregistre):
        svc.recevoir_demande_adhesion(donnees(monde, num_acte=' f92-2026-001 '), pieces())
    AssociationMembre.objects.create(nom='Ancienne', sigle='ANC', num_justice='F92-ANCIENNE')
    with pytest.raises(svc.ActeDejaEnregistre):
        svc.recevoir_demande_adhesion(donnees(monde, num_acte='F92-ANCIENNE', type_acte='arrete'), pieces())
    assert AssociationMembre.objects.filter(origine='site').count() == 1


def test_F12b_course_sur_le_numero_d_acte_rattrapee(monde, monkeypatch):
    """Deux demandes simultanées : la contrainte d'unicité de la base devient un 409, jamais une erreur 500."""
    original = AssociationMembre.objects.filter

    class Aveugle:
        def exists(self):
            return False
    monkeypatch.setattr(svc.AssociationMembre.objects, 'filter', lambda *a, **k: Aveugle() if 'num_justice__iexact' in k else original(*a, **k))
    AssociationMembre.objects.create(nom='Premiere', sigle='PRE', num_justice='F92-2026-001')
    monkeypatch.undo()
    with pytest.raises(svc.ActeDejaEnregistre):
        svc.recevoir_demande_adhesion(donnees(monde), pieces())


@pytest.mark.parametrize('champ,valeur', [
    ('nom', ''), ('sigle', ' '), ('type_acte', 'jugement'), ('num_acte', ''), ('ville_siege', ''), ('adresse_siege', ''),
    ('nom_responsable', ''), ('telephone', '0812345678'), ('telephone', '+24381234'), ('mail', 'pas-un-mail'), ('mail', ''),
    ('charte_acceptee', False), ('charte_acceptee', 'true'), ('coordination', 99999), ('antenne', None), ('nom', 'x' * 300),
])
def test_F12b_champs_invalides_422(monde, champ, valeur):
    with pytest.raises(svc.DemandeInvalide) as e:
        svc.recevoir_demande_adhesion(donnees(monde, **{champ: valeur}), pieces())
    assert champ in e.value.erreurs
    assert not AssociationMembre.objects.exists()  # rien n'est écrit


def test_F12b_antenne_d_une_autre_coordination(monde):
    with pytest.raises(svc.DemandeInvalide) as e:
        svc.recevoir_demande_adhesion(donnees(monde, antenne=monde['a2'].pk), pieces())
    assert list(e.value.erreurs) == ['antenne']


def test_F12b_pieces_refusees(monde, settings):
    with pytest.raises(svc.DemandeInvalide) as e:
        svc.recevoir_demande_adhesion(donnees(monde), {'piece_statuts': pdf()})
    assert 'piece_agrement' in e.value.erreurs  # pièce obligatoire absente
    faux = SimpleUploadedFile('virus.pdf', b'MZ\x90\x00 pas un pdf', content_type='application/pdf')
    with pytest.raises(svc.DemandeInvalide) as e:
        svc.recevoir_demande_adhesion(donnees(monde), pieces(piece_statuts=faux))
    assert 'piece_statuts' in e.value.erreurs
    actif = SimpleUploadedFile('a.pdf', PDF.replace(b'/Type /Catalog', b'/Type /Catalog /OpenAction 2 0 R'), content_type='application/pdf')
    with pytest.raises(svc.DemandeInvalide) as e:
        svc.recevoir_demande_adhesion(donnees(monde), pieces(piece_agrement=actif))
    assert 'piece_agrement' in e.value.erreurs
    gros = SimpleUploadedFile('g.pdf', PDF + b'0' * (6 * 1024 * 1024), content_type='application/pdf')
    with pytest.raises(svc.DemandeInvalide) as e:
        svc.recevoir_demande_adhesion(donnees(monde), pieces(piece_paiement=gros))
    assert 'piece_paiement' in e.value.erreurs
    with pytest.raises(svc.DemandeInvalide) as e:
        svc.recevoir_demande_adhesion(donnees(monde), pieces(piece_inconnue=pdf()))
    assert 'piece_inconnue' in e.value.erreurs
    assert not AssociationMembre.objects.exists()


def test_F12b_total_des_pieces_plafonne(monde, settings):
    settings.UPLOAD_PIECES_ASSOCIATION_TOTAL_MAX_MO = 1
    moyen = PDF.replace(b'trailer', b'%' + b'0' * (400 * 1024) + b'\ntrailer')
    with pytest.raises(svc.DemandeInvalide) as e:
        svc.recevoir_demande_adhesion(donnees(monde), pieces(piece_statuts=pdf('a.pdf', moyen), piece_agrement=pdf('b.pdf', moyen),
                                                              piece_paiement=pdf('c.pdf', moyen)))
    assert 'pieces' in e.value.erreurs


def test_F12b_piece_de_paiement_facultative_acceptee(deposer, monde, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        r = svc.recevoir_demande_adhesion(donnees(monde, num_acte='F92-P'), pieces(piece_paiement=pdf('p.pdf')))
    assert r.association.piece_paiement


# ---------------------------------------------------------------- suivi

def test_F12b_suivi_recue_puis_decisions(deposer, monde, django_capture_on_commit_callbacks):
    r = deposer()
    s = svc.suivre_demande(r.reference_suivi.lower(), MAIL.upper())  # casse sans importance
    assert (s['etat'], s['niveau'], s['motif'], s['paiement_recu']) == ('recue', 'coordination', '', False)
    assert set(s) == {'reference', 'etat', 'niveau', 'motif', 'mise_a_jour', 'paiement_recu'} and s['mise_a_jour'] is not None
    a = r.association
    circuit.cocher_pieces(monde['vp'], a, {'statuts': True})
    assert svc.suivre_demande(r.reference_suivi, MAIL)['etat'] == 'en_verification'


def test_F12b_suivi_404_identique(deposer):
    r = deposer()
    erreurs = []
    for ref, m in [(r.reference_suivi, 'autre@example.invalid'), ('ADH-INCONNU000', MAIL), (r.reference_suivi, ''), ('', ''), (None, None),
                   (r.reference_suivi, None)]:
        with pytest.raises(svc.DemandeIntrouvable) as e:
            svc.suivre_demande(ref, m)
        erreurs.append((type(e.value), str(e.value)))
    assert len(set(erreurs)) == 1


def test_F12b_suivi_ignore_les_associations_internes_et_supprimees(deposer, monde):
    interne = AssociationMembre.objects.create(nom='Interne', sigle='INT', mail_demandeur=MAIL)
    interne.reference_suivi = 'ADH-INTERNE0001'
    AssociationMembre.objects.filter(pk=interne.pk).update(reference_suivi='ADH-INTERNE0001')
    with pytest.raises(svc.DemandeIntrouvable):
        svc.suivre_demande('ADH-INTERNE0001', MAIL)
    r = deposer()
    AssociationMembre.objects.filter(pk=r.association.pk).update(etat='supprime')
    with pytest.raises(svc.DemandeIntrouvable):
        svc.suivre_demande(r.reference_suivi, MAIL)


def pieces_completes(m, a):
    circuit.enregistrer_pieces(m['va'], a, {'piece_paiement': pdf('p.pdf')})
    a.refresh_from_db()
    circuit.cocher_pieces(m['vp'], a, {c: True for c in circuit.PIECES})
    a.refresh_from_db()


def test_F12b_decisions_emails_et_etats_publics(deposer, monde, django_capture_on_commit_callbacks):
    r = deposer()
    a = r.association
    pieces_completes(monde, a)
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        circuit.valider(monde['vp'], a)  # VP : coordination -> national
    s = svc.suivre_demande(r.reference_suivi, MAIL)
    assert (s['etat'], s['niveau']) == ('en_verification', 'national')
    assert len(mail.outbox) == 1 and 'vérification' in mail.outbox[0].subject and r.reference_suivi in mail.outbox[0].body
    # renvoi interne du niveau national à la coordination : état public inchangé, e-mail sans le motif interne
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        circuit.renvoyer(monde['vn'], a, 'Pièce à revoir par la coordination')
    assert len(mail.outbox) == 1 and 'Pièce à revoir' not in mail.outbox[0].body
    s = svc.suivre_demande(r.reference_suivi, MAIL)
    assert s['etat'] == 'en_verification' and s['motif'] == ''  # le motif interne n'est jamais exposé
    # renvoi par la coordination au demandeur : e-mail avec le motif
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        circuit.renvoyer(monde['vp'], a, 'Le récépissé est illisible')
    s = svc.suivre_demande(r.reference_suivi, MAIL)
    assert (s['etat'], s['niveau'], s['motif']) == ('renvoyee', 'demandeur', 'Le récépissé est illisible')
    assert len(mail.outbox) == 1 and 'Le récépissé est illisible' in mail.outbox[0].body
    # reprise puis acceptation (PR enchaîne les deux étapes)
    mail.outbox.clear()
    pr = Compte.objects.create_superuser('su1', 'su1@example.invalid', 'mdp-test-123')
    a.refresh_from_db()
    circuit.soumettre(monde['va'], a)
    with django_capture_on_commit_callbacks(execute=True):
        circuit.valider(pr, a)
    s = svc.suivre_demande(r.reference_suivi, MAIL)
    assert (s['etat'], s['niveau']) == ('acceptee', '')
    assert len(mail.outbox) == 1 and 'acceptée' in mail.outbox[0].subject


def test_F12b_aucune_fuite_dans_le_suivi_ni_les_emails(deposer, monde, django_capture_on_commit_callbacks):
    r = deposer()
    a = r.association
    pieces_completes(monde, a)
    with django_capture_on_commit_callbacks(execute=True):
        circuit.renvoyer(monde['vp'], a, 'Motif visible')
    s = svc.suivre_demande(r.reference_suivi, MAIL)
    corps = json.dumps(s, default=str) + ' '.join(m.subject + m.body for m in mail.outbox)
    for secret in ('vp1', 'va1', 'vn1', 'Province Un', '@example.invalid>', 'media_prive', 'piece_'):
        assert secret not in corps


def test_F12b_demande_interne_sans_email_aucun_courriel(monde, django_capture_on_commit_callbacks):
    a = AssociationMembre.objects.create(nom='Interne', sigle='INT', province=monde['p1'], antenne=monde['a1'], adresse_siege='x')
    circuit.enregistrer_pieces(monde['va'], a, {'piece_statuts': pdf(), 'piece_agrement': pdf(), 'piece_paiement': pdf()})
    a.refresh_from_db()
    circuit.cocher_pieces(monde['vp'], a, {c: True for c in circuit.PIECES})
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        circuit.valider(monde['vp'], a)
    assert mail.outbox == []


# ---------------------------------------------------------------- paiement d'adhésion

@pytest.fixture
def paiement_actif(db):
    hier = timezone.localdate() - timedelta(days=1)
    TarifFrais.objects.create(type='enregistrement', montant_cdf=20000, date_effet=hier)
    TarifFrais.objects.create(type='adhesion', montant_cdf=30000, date_effet=hier)
    Config.objects.update_or_create(pk=Config.instance().pk, defaults={'paiement_en_ligne_actif': True})


def test_F12b_paiement_adhesion_lie_a_la_reference(deposer, paiement_actif):
    r = deposer()
    p = svc.initier_paiement_adhesion(r.reference_suivi, MAIL, '+243812345678')
    assert p.association == r.association and p.montant == 50000 and p.type == 'adhesion' and p.statut == 'en_attente'
    with pytest.raises(paiement.PaiementEnCours):
        svc.initier_paiement_adhesion(r.reference_suivi, MAIL, '+243812345678')


def test_F12b_paiement_adhesion_404_si_mail_faux_et_409_si_deja_paye(deposer, paiement_actif):
    r = deposer()
    with pytest.raises(svc.DemandeIntrouvable):
        svc.initier_paiement_adhesion(r.reference_suivi, 'autre@example.invalid', '+243812345678')
    p = svc.initier_paiement_adhesion(r.reference_suivi, MAIL, '+243812345678')
    Paiement.objects.filter(pk=p.pk).update(issue_simulee='reussi')
    assert paiement.consulter_paiement(p.reference)['statut'] == 'reussi'
    with pytest.raises(paiement.PaiementDejaEffectue):
        svc.initier_paiement_adhesion(r.reference_suivi, MAIL, '+243812345678')
    assert svc.suivre_demande(r.reference_suivi, MAIL)['paiement_recu'] is True


def test_F12b_paiement_en_ligne_tient_lieu_de_preuve_de_paiement(monde, paiement_actif, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        r = svc.recevoir_demande_adhesion(donnees(monde), pieces())
    a = r.association
    assert 'paiement' in circuit.pieces_manquantes(a)
    p = svc.initier_paiement_adhesion(r.reference_suivi, MAIL, '+243812345678')
    corps = json.dumps({'reference': p.reference}).encode()
    Paiement.objects.filter(pk=p.pk).update(issue_simulee='reussi')
    paiement.traiter_rappel(corps, {simulation.ENTETE_SIGNATURE: simulation.signer(corps)})
    a.refresh_from_db()
    assert a.verif_paiement is True
    circuit.cocher_pieces(monde['vp'], a, {'statuts': True, 'agrement': True, 'adresse': True})
    a.refresh_from_db()
    assert circuit.pieces_manquantes(a) == []
    circuit.valider(monde['vp'], a)
    a.refresh_from_db()
    assert a.etat == 'valide_province'
