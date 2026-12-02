"""F-69 / S-17 : lettre d'information, collecte seulement. API ``newsletter/`` et ``newsletter/desinscription/``, service, écran des abonnés
(SU, ED, PR), export CSV journalisé sans donnée personnelle. Données fictives."""
import csv
import io
import json
import logging
import time

import pytest
from django.urls import reverse

from compte.models import Compte, JournalAction, Nomination
from tests.utiles_api_lot3 import BASE, cache_propre, cle, hachage_rapide, jeu, regler, stockage_temporaire, verrouiller  # noqa: F401
from virtrine.models import AbonneNewsletter
from virtrine.services import newsletter as svc

URL = BASE + 'newsletter/'
URL_DESINSCRIPTION = URL + 'desinscription/'
MAIL = 'Abonne.Test@Example.Invalid'


def valide(**surcharge):
    donnees = {'mail': MAIL, 'consentement': 'true', 'langue': 'ln', 'source': 'article', 'ouvert_le': time.time() - 30, 'site_web': ''}
    donnees.update(surcharge)
    return {k: v for k, v in donnees.items() if v is not None}


def envoyer(client, cle_, donnees=None, url=URL, **extra):
    return client.post(url, json.dumps(valide() if donnees is None else donnees), content_type='application/json',
                       **({'HTTP_X_SITE_KEY': cle_} if cle_ else {}), **extra)


def corps(r):
    return json.loads(r.content)


# ---------------------------------------------------------------- inscription

def test_F69_inscription_nominale_minuscules_consentement_sans_ip(client, cle):
    r = envoyer(client, cle)
    assert r.status_code == 201 and corps(r) == {'statut': 'recu', 'detail': 'Inscription enregistrée.'}
    assert r['Cache-Control'] == 'no-store' and 'Set-Cookie' not in r.headers
    a = AbonneNewsletter.objects.get()
    assert (a.mail, a.langue, a.source, a.actif) == (MAIL.lower(), 'ln', 'article', True)
    assert a.consentement_le and a.consentement_version and len(a.jeton_desinscription) == 43
    assert not {'ip', 'adresse_ip', 'ip_address', 'user_agent'} & {f.name for f in AbonneNewsletter._meta.get_fields()}


def test_F69_formulaire_encode_et_langue_inconnue_devient_francais(client, cle):
    r = client.post(URL, valide(langue='zz', source='communique', consentement='on'), HTTP_X_SITE_KEY=cle)
    assert r.status_code == 201
    a = AbonneNewsletter.objects.get()
    assert (a.langue, a.source) == ('fr', 'communique')


def test_F69_reponse_identique_nouveau_deja_inscrit_et_reactive(client, cle):
    r1 = envoyer(client, cle)
    r2 = envoyer(client, cle, valide(mail=MAIL.upper()))
    assert AbonneNewsletter.objects.count() == 1
    a = AbonneNewsletter.objects.get()
    ancien = a.jeton_desinscription
    assert svc.desinscrire(ancien)
    r3 = envoyer(client, cle)
    assert r1.status_code == r2.status_code == r3.status_code == 201
    assert r1.content == r2.content == r3.content
    for r in (r1, r2, r3):
        assert 'abonne' not in r.content.decode().lower() and MAIL.lower() not in r.content.decode().lower()
    a.refresh_from_db()
    assert a.actif and a.desinscrit_le is None and a.jeton_desinscription != ancien  # nouveau jeton
    assert AbonneNewsletter.objects.count() == 1


def test_F69_deja_inscrit_ne_change_rien(client, cle):
    envoyer(client, cle)
    a = AbonneNewsletter.objects.get()
    avant = (a.jeton_desinscription, a.consentement_le, a.langue)
    envoyer(client, cle, valide(langue='sw'))
    a.refresh_from_db()
    assert (a.jeton_desinscription, a.consentement_le, a.langue) == avant


def test_F69_champ_piege_faux_201_rien_enregistre(client, cle):
    r = envoyer(client, cle, valide(site_web='http://spam.example.invalid'))
    assert r.status_code == 201 and corps(r) == {'statut': 'recu', 'detail': 'Inscription enregistrée.'}
    assert not AbonneNewsletter.objects.exists()


def test_F69_erreurs_de_champ_400_toutes_a_la_fois(client, cle):
    r = envoyer(client, cle, {'mail': 'pas-un-mail', 'consentement': 'false', 'source': 'autre', 'ouvert_le': 'x'})
    assert r.status_code == 400
    assert set(corps(r)) == {'mail', 'consentement', 'source', 'ouvert_le'} and all(isinstance(v, list) for v in corps(r).values())
    r = envoyer(client, cle, valide(ouvert_le=time.time()))
    assert r.status_code == 400 and 'non_field_errors' in corps(r)  # envoi trop rapide
    r = envoyer(client, cle, valide(mail=None))
    assert 'mail' in corps(r)
    r = envoyer(client, cle, valide(mail=['a@b.cd']))
    assert 'mail' in corps(r)
    r = client.post(URL, 'pas du json', content_type='application/json', HTTP_X_SITE_KEY=cle)
    assert r.status_code == 400 and 'non_field_errors' in corps(r)
    assert not AbonneNewsletter.objects.exists()


def test_F69_limite_3_essais_par_heure_pour_un_meme_mail(client, cle, settings):
    settings.SITE_API_LIMITE_POST = 10_000
    for _ in range(3):
        assert envoyer(client, cle).status_code == 201
    r = envoyer(client, cle)
    assert r.status_code == 429 and 'Retry-After' in r.headers
    assert envoyer(client, cle, valide(mail='autre@example.invalid')).status_code == 201


def test_F69_ordre_des_controles_cle_methode_donnees_reelles_taille(client, cle, jeu):
    assert envoyer(client, None).status_code == 401
    assert client.get(URL, HTTP_X_SITE_KEY=cle).status_code == 405 and client.get(URL, HTTP_X_SITE_KEY=cle)['Allow'] == 'POST'
    assert client.get(URL_DESINSCRIPTION, HTTP_X_SITE_KEY=cle).status_code == 405
    gros = client.post(URL, json.dumps({'mail': 'a' * 5000}), content_type='application/json', HTTP_X_SITE_KEY=cle)
    assert gros.status_code == 413
    regler(donnees_reelles_actif=False)
    for url in (URL, URL_DESINSCRIPTION):
        r = envoyer(client, cle, {'jeton': 'x'} if url == URL_DESINSCRIPTION else None, url=url)
        assert r.status_code == 403 and corps(r)['statut'] == 'inactif'
    assert not AbonneNewsletter.objects.exists()


def test_F69_verrou_application_503(client, cle, jeu):
    verrouiller(jeu)
    assert envoyer(client, cle).status_code == 503
    assert not AbonneNewsletter.objects.exists()


def test_F69_aucun_mail_ni_jeton_dans_les_journaux(client, cle, caplog):
    caplog.set_level(logging.DEBUG)
    envoyer(client, cle)
    envoyer(client, cle, valide(mail='mauvais@@'))
    envoyer(client, cle, valide(site_web='x'))
    jeton = AbonneNewsletter.objects.get().jeton_desinscription
    envoyer(client, cle, {'jeton': jeton}, url=URL_DESINSCRIPTION)
    texte = caplog.text.lower()
    assert 'abonne.test' not in texte and 'example.invalid' not in texte and jeton.lower() not in texte
    for ligne in JournalAction.objects.all():
        brut = f'{ligne.objet_libelle} {ligne.avant} {ligne.apres} {ligne.motif}'.lower()
        assert 'example.invalid' not in brut and jeton.lower() not in brut and 'abonne.test' not in brut
    assert JournalAction.objects.filter(action='creation').count() == 1 and JournalAction.objects.filter(action='modification').count() == 1


# ---------------------------------------------------------------- désinscription

def test_F69_desinscription_idempotente_meme_reponse_pour_tous_les_jetons(client, cle):
    envoyer(client, cle)
    jeton = AbonneNewsletter.objects.get().jeton_desinscription
    r1 = envoyer(client, cle, {'jeton': jeton}, url=URL_DESINSCRIPTION)
    r2 = envoyer(client, cle, {'jeton': jeton}, url=URL_DESINSCRIPTION)  # déjà utilisé
    r3 = envoyer(client, cle, {'jeton': 'A' * 43}, url=URL_DESINSCRIPTION)  # inconnu
    assert r1.status_code == r2.status_code == r3.status_code == 200
    assert r1.content == r2.content == r3.content and corps(r1)['statut'] == 'desinscrit'
    a = AbonneNewsletter.objects.get()
    assert not a.actif and a.desinscrit_le
    assert JournalAction.objects.filter(action='modification').count() == 1  # une seule ligne : le second appel n'a rien changé


@pytest.mark.parametrize('jeton', [None, '', 'court', 'A' * 42, 'A' * 44, 'é' * 43, ['A' * 43], 12])
def test_F69_desinscription_jeton_mal_forme_400(client, cle, jeton):
    r = envoyer(client, cle, {'jeton': jeton}, url=URL_DESINSCRIPTION)
    assert r.status_code == 400 and 'jeton' in corps(r)


# ---------------------------------------------------------------- écran F-69

def _compte(nom, role=None, **champs):
    c = Compte.objects.create_user(nom, f'{nom}@example.invalid', 'mdp-test-123', **champs)
    if role:
        Nomination.objects.create(compte=c, role=role)
    return c


@pytest.fixture
def abonnes(db):
    actifs = [AbonneNewsletter.objects.create(mail=f'actif{i}@example.invalid', source='article', consentement_le='2026-12-01T10:00:00Z',
                                              consentement_version='2026-12') for i in range(3)]
    sorti = AbonneNewsletter.objects.create(mail='parti@example.invalid', source='communique', actif=False, consentement_le='2026-12-01T10:00:00Z',
                                            consentement_version='2026-12', desinscrit_le='2026-12-02T10:00:00Z')
    return {'actifs': actifs, 'sorti': sorti}


def _qui(nom):
    return {'su': lambda: Compte.objects.create_superuser('su', 'su@example.invalid', 'mdp-test-123'), 'ed': lambda: _compte('ed', 'ED'),
            'editeur_herite': lambda: _compte('edh', editor=True), 'pr': lambda: _compte('pr', 'PR'), 'vn': lambda: _compte('vn', 'VN'),
            'vi': lambda: _compte('vi', 'VI'), 'nu': lambda: _compte('nu')}[nom]()


@pytest.mark.parametrize('qui,statut', [('su', 200), ('ed', 200), ('editeur_herite', 200), ('pr', 200), ('vn', 403), ('vi', 403), ('nu', 403)])
def test_F69_ecran_droits_par_role(client, abonnes, qui, statut):
    client.force_login(_qui(qui))
    assert client.get(reverse('abonnes')).status_code == statut
    assert client.post(reverse('abonnes-export')).status_code == (200 if statut == 200 else 403)


def test_F69_ecran_anonyme_redirige_vers_la_connexion(client, abonnes):
    r = client.get(reverse('abonnes'))
    assert r.status_code == 302 and '/connexion/' in r['Location']


def test_F69_ecran_liste_compteurs_page_et_fragment_htmx(client, abonnes):
    client.force_login(_qui('pr'))
    page = client.get(reverse('abonnes'))
    html = page.content.decode()
    assert '<html' in html and 'actif0@example.invalid' in html and 'parti@example.invalid' not in html  # actifs par défaut
    assert page.context['nombres'] == {'actifs': 3, 'desinscrits': 1, 'tous': 4}
    frag = client.get(reverse('abonnes'), {'etat': 'desinscrits'}, HTTP_HX_REQUEST='true', HTTP_HX_TARGET='liste-zone')
    assert '<html' not in frag.content.decode() and 'parti@example.invalid' in frag.content.decode()
    assert 'actif0@' not in frag.content.decode()
    frag = client.get(reverse('abonnes'), {'q': 'ACTIF1', 'etat': 'tous'}, HTTP_HX_REQUEST='true')
    assert 'actif1@' in frag.content.decode() and 'actif2@' not in frag.content.decode()
    for a in abonnes['actifs']:
        assert a.jeton_desinscription not in html  # jamais le jeton à l'écran


def test_F69_menu_visible_pour_pr_et_ed_pas_pour_vn(client, abonnes):
    for qui, vu in (('pr', True), ('ed', True), ('vn', False)):
        client.force_login(_qui(qui))
        assert (reverse('abonnes') in client.get(reverse('list-message')).content.decode()) is vu
        client.logout()


def test_F69_export_csv_actifs_seulement_journalise_sans_donnee_personnelle(client, abonnes, settings):
    settings.SITE_PUBLIC_URL = 'https://site.example.invalid'
    su = _qui('su')
    client.force_login(su)
    assert client.get(reverse('abonnes-export')).status_code == 405  # POST seulement
    r = client.post(reverse('abonnes-export'))
    assert r.status_code == 200 and r['Content-Type'].startswith('text/csv') and 'attachment' in r['Content-Disposition']
    assert 'no-store' in r['Cache-Control']
    lignes = list(csv.reader(io.StringIO(r.content.decode('utf-8-sig')), delimiter=';'))
    assert lignes[0] == ['mail', 'langue', 'inscrit_le', 'lien_desinscription'] and len(lignes) == 4
    assert 'parti@example.invalid' not in r.content.decode()
    for ligne, a in zip(lignes[1:], sorted(abonnes['actifs'], key=lambda x: x.pk)):
        assert ligne[0] == a.mail and ligne[3] == f'https://site.example.invalid/lettre/desinscription/{a.jeton_desinscription}/'
    export = JournalAction.objects.get(action='export')
    assert export.auteur == su and export.apres.get('lignes') == 3
    assert 'example.invalid' not in f'{export.objet_libelle} {export.avant} {export.apres} {export.motif}'


def test_F69_export_sans_csrf_refuse(abonnes):
    from django.test import Client
    c = Client(enforce_csrf_checks=True)
    c.force_login(_qui('su'))
    assert c.post(reverse('abonnes-export')).status_code == 403
    assert not JournalAction.objects.filter(action='export').exists()


def test_F69_export_neutralise_les_formules_de_tableur(client, db):
    AbonneNewsletter.objects.create(mail='=cmd@example.invalid', source='article', consentement_le='2026-12-01T10:00:00Z', consentement_version='x')
    client.force_login(_qui('su'))
    r = client.post(reverse('abonnes-export'))
    assert "'=cmd@example.invalid" in r.content.decode()
