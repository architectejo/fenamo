"""F-27 (décision du 2026-11-29) : carte en portrait, planche A4 portrait 3 x 3 pleine (9 cartes), modes ``plusieurs`` et ``repete``,
sans logo d'association, logo FENAMO-RDC centré, dénomination complète, verso (logo et devise). Recette du lot T3."""
import re

import pytest
from django.urls import reverse

from compte.models import JournalAction
from coptapp.models import Membre
from coptapp.services import cartes
from tests.conftest import forcer_etat
from tests.test_F27_cartes import _membres, dossiers, monde  # noqa: F401  (fixtures)
from tests.test_plan_url import hachage_rapide, jeu  # noqa: F401

DENOMINATION = "Fédération Nationale des Associations des Motocyclistes Taximen de la RDC"
DEVISE = "Unité, Discipline et Progrès"


def _get(client, ids, mode=None, **extra):
    donnees = {'m': ids}
    if mode is not None:
        donnees['mode'] = mode
    return client.get(reverse('cartes-apercu'), donnees, **extra)


def _recto(html):
    """Premier bloc <section class="planche"> (recto) seulement."""
    debut = html.index('<section class="planche"')
    return html[debut:html.index('</section>', debut)]


def _verso(html):
    debut = html.index('<section class="planche planche--verso"')
    return html[debut:html.index('</section>', debut)]


def _nb_recto(bloc):
    return len(re.findall(r'<article class="carte-imp"', bloc))


# ---------------------------------------------------------------- contenu de la carte

def test_F27_portrait_carte_sans_logo_d_association(client, monde):
    """Plus de logo d'association : ni clé ``logo_association``, ni image d'association ; le sigle est en texte (Asbl)."""
    client.force_login(monde['compte'])
    ident = monde['membre'].identifiant
    prepare = cartes.preparer(monde['compte'], [ident])
    assert 'logo_association' not in prepare[0] and prepare[0]['asbl'] == 'AF'
    html = _get(client, [ident]).content.decode()
    carte = _recto(html)
    assert 'logo_association' not in html and "'association', " not in html
    assert not re.search(r'/fichiers?/association/', html)
    assert not re.search(r'<img[^>]*logo[^>]*association', html, re.I)
    assert '<dt>Asbl</dt><dd>AF</dd>' in carte
    assert _nb_recto(carte) == 1


def test_F27_portrait_denomination_complete_et_logo_fenamo_centre_en_tete(client, monde):
    client.force_login(monde['compte'])
    html = _get(client, [monde['membre'].identifiant]).content.decode()
    carte = _recto(html)
    assert DENOMINATION in carte
    # logo FENAMO dans l'en-tête, AVANT la dénomination
    tete = re.search(r'<header class="carte-imp-tete">(.*?)</header>', carte, re.S).group(1)
    assert 'class="carte-imp-logo"' in tete and 'Logo de la FENAMO-RDC' in tete
    assert tete.index('carte-imp-logo') < tete.index(DENOMINATION)
    # il n'y a qu'un seul logo de carte (celui de la FENAMO-RDC) au recto
    assert len(re.findall(r'<img class="carte-imp-logo"', carte)) == 1


def test_F27_portrait_champs_demandes_presents(client, monde):
    client.force_login(monde['compte'])
    carte = _recto(_get(client, [monde['membre'].identifiant]).content.decode())
    for libelle in ('Nom', 'Qualité', 'Fonction', 'Antenne', 'Asbl', 'Province'):
        assert f'<dt>{libelle}</dt>' in carte, libelle
    assert 'carte-imp-photo' in carte and 'carte-imp-qr' in carte and '<svg' in carte and 'N°' in carte
    assert 'Antenne A' in carte and 'Province fictive' in carte


def test_F27_portrait_format_id1_en_css(monde):
    """Carte ID-1 en portrait : 53,98 mm de large sur 85,6 mm de haut (feuille de style ou jeton)."""
    from pathlib import Path
    racine = Path(__file__).resolve().parent.parent / 'static/css'
    css = (racine / 'app.css').read_text(encoding='utf-8') + (racine / 'tokens.css').read_text(encoding='utf-8')
    assert '53.98mm' in css.replace('53,98', '53.98') or '53.98' in css
    assert '85.6mm' in css or '85.6' in css


# ---------------------------------------------------------------- planche 3 x 3

def test_F27_portrait_planche_3x3_pleine_page_complete(client, monde):
    client.force_login(monde['compte'])
    membres = _membres(monde, 3)
    reponse = _get(client, [m.identifiant for m in membres])
    html = reponse.content.decode()
    assert reponse.status_code == 200 and '<html' in html and 'A4 portrait' in html
    recto = _recto(html)
    assert _nb_recto(recto) == 3
    assert recto.count('Emplacement libre') == 6  # 9 emplacements - 3 cartes
    assert 'data-neuvieme' not in recto  # plus de 9e case réservée : la grille est pleine
    assert reponse.context['emplacements_libres'] == 6 and reponse.context['plafond'] == 9
    # 9 enfants : des cartes ou des cases libres
    assert recto.count('<article class="carte-imp"') + recto.count('class="planche-libre"') == 9


def test_F27_portrait_planche_pleine_9_cartes(client, monde):
    client.force_login(monde['compte'])
    membres = _membres(monde, 9)
    reponse = _get(client, [m.identifiant for m in membres])
    recto = _recto(reponse.content.decode())
    assert reponse.status_code == 200 and _nb_recto(recto) == 9
    assert 'Emplacement libre' not in recto and 'data-neuvieme' not in recto


def test_F27_portrait_plafond_10_cartes_refuse(client, monde):
    client.force_login(monde['compte'])
    membres = _membres(monde, 10)
    assert _get(client, [m.identifiant for m in membres]).status_code == 400


def test_F27_portrait_reponse_htmx_meme_planche(client, monde):
    """L'aperçu est une page d'impression : une requête HTMX (fragment) reçoit la même planche, sans erreur."""
    client.force_login(monde['compte'])
    ident = monde['membre'].identifiant
    complet = _get(client, [ident])
    fragment = _get(client, [ident], HTTP_HX_REQUEST='true')
    assert fragment.status_code == 200 and complet.status_code == 200
    assert _nb_recto(_recto(fragment.content.decode())) == 1
    assert DENOMINATION in fragment.content.decode()


# ---------------------------------------------------------------- verso

def test_F27_portrait_verso_logo_et_devise(client, monde):
    client.force_login(monde['compte'])
    html = _get(client, [monde['membre'].identifiant], mode='repete').content.decode()
    verso = _verso(html)
    assert len(re.findall(r'<article class="carte-imp carte-imp--verso"', verso)) == 9
    assert verso.count(DEVISE) == 9
    assert verso.count('FENAMO RDC') == 9 and verso.count(DENOMINATION) == 9
    assert 'FENAMO-RDC' not in re.sub(r'aria-label="[^"]*"', '', verso)  # le sigle est écrit sans tiret
    assert 'carte-imp-verso-filigrane' in verso and 'carte-imp-verso-sigle' in verso and 'carte-imp-verso-devise' in verso
    assert 'carte-imp-qr' not in verso and '<svg' not in verso.split('<article', 2)[1]  # ni QR ni liseré au verso
    assert 'data-neuvieme' not in verso
    assert 'planche--verso' in html
    assert 'data-verso-bascule checked' in html and 'hidden' not in html[html.index('data-verso-bloc'):html.index('data-verso-bloc') + 40]


def test_F27_portrait_verso_unite_discipline_progres_aussi_en_mode_plusieurs(client, monde):
    client.force_login(monde['compte'])
    membres = _membres(monde, 2)
    html = _get(client, [m.identifiant for m in membres]).content.decode()
    verso = _verso(html)
    assert verso.count(DEVISE) == 2 and verso.count('Emplacement libre') == 7


# ---------------------------------------------------------------- mode repete

def test_F27_repete_neuf_exemplaires_d_un_seul_membre(client, monde):
    client.force_login(monde['compte'])
    ident = monde['membre'].identifiant
    reponse = _get(client, [ident], mode='repete')
    recto = _recto(reponse.content.decode())
    assert reponse.status_code == 200 and reponse.context['mode'] == 'repete' and reponse.context['nombre'] == 9
    assert _nb_recto(recto) == 9 and 'Emplacement libre' not in recto and 'data-neuvieme' not in recto
    assert recto.count('Membre Fictif') >= 9
    assert reponse.context['emplacements_libres'] == 0
    assert 'exemplaires' in reponse.content.decode()


def test_F27_repete_service_neuf_copies_independantes(monde):
    liste = cartes.preparer(monde['comptes']['PR'], [monde['membre'].identifiant], 'repete')
    assert len(liste) == 9 and all(c['numero'] == monde['membre'].identifiant for c in liste)
    assert len({id(c) for c in liste}) == 9  # dicts indépendants


@pytest.mark.parametrize('nombre', [0, 2])
def test_F27_repete_exige_exactement_un_membre(client, monde, nombre):
    client.force_login(monde['compte'])
    ids = [m.identifiant for m in _membres(monde, nombre)]
    assert _get(client, ids, mode='repete').status_code == 400
    assert not JournalAction.objects.filter(action='impression_cartes').exists()


def test_F27_repete_hors_perimetre_service_http404(monde, monkeypatch):
    from django.http import Http404
    j = monde
    monkeypatch.setattr(cartes, 'membres_du_perimetre', lambda user: Membre.objects.filter(pk=j['membre'].pk))
    with pytest.raises(Http404):
        cartes.preparer(j['comptes']['PR'], [j['hors'].identifiant], 'repete')
    with pytest.raises(Http404):
        cartes.preparer(j['comptes']['PR'], ['MBR9999999'], 'repete')


def test_F27_repete_hors_perimetre_vue_404_identique_a_inconnu(client, monde, monkeypatch):
    j = monde
    monkeypatch.setattr(cartes, 'membres_du_perimetre', lambda user: Membre.objects.filter(pk=j['membre'].pk))
    client.force_login(j['comptes']['PR'])
    hors = _get(client, [j['hors'].identifiant], mode='repete')
    inconnu = _get(client, ['MBR9999999'], mode='repete')
    assert hors.status_code == inconnu.status_code == 404
    nettoyer = lambda r: re.sub(rb'[A-Za-z0-9]{32,64}', b'X', r.content)  # noqa: E731
    assert nettoyer(hors) == nettoyer(inconnu) and j['hors'].identifiant.encode() not in hors.content


def test_F27_repete_membre_non_actif_400(client, monde):
    client.force_login(monde['compte'])
    membre = _membres(monde, 1)[0]
    forcer_etat(membre, 'saisi')
    assert _get(client, [membre.identifiant], mode='repete').status_code == 400
    assert not JournalAction.objects.filter(action='impression_cartes').exists()


def test_F27_repete_exige_les_memes_roles(client, monde):
    ident = monde['membre'].identifiant
    for cle, attendu in (('PR', 200), ('VN', 200), ('VP', 403), ('VA', 403), ('AT', 403), ('VI', 403), ('ED', 403)):
        client.force_login(monde['comptes'][cle])
        assert _get(client, [ident], mode='repete').status_code == attendu, cle


@pytest.mark.parametrize('mode', ['inconnu', 'REPETE', 'plusieur', ' repete'])
def test_F27_mode_inconnu_400(client, monde, mode):
    client.force_login(monde['compte'])
    assert _get(client, [monde['membre'].identifiant], mode=mode).status_code == 400
    assert not JournalAction.objects.filter(action='impression_cartes').exists()


def test_F27_mode_vide_vaut_plusieurs(client, monde):
    client.force_login(monde['compte'])
    reponse = _get(client, [monde['membre'].identifiant], mode='')
    assert reponse.status_code == 200 and reponse.context['mode'] == 'plusieurs' and reponse.context['nombre'] == 1


# ---------------------------------------------------------------- mode plusieurs

def test_F27_plusieurs_refuse_les_doublons(client, monde):
    client.force_login(monde['compte'])
    ident = monde['membre'].identifiant
    assert _get(client, [ident, ident], mode='plusieurs').status_code == 400
    assert _get(client, [ident, ident]).status_code == 400
    with pytest.raises(cartes.SelectionInvalide):
        cartes.preparer(monde['comptes']['PR'], [ident, ident], 'plusieurs')


def test_F27_plusieurs_une_carte_par_membre_dans_l_ordre(client, monde):
    client.force_login(monde['compte'])
    membres = _membres(monde, 3)
    ids = [membres[2].identifiant, membres[0].identifiant, membres[1].identifiant]
    liste = cartes.preparer(monde['compte'], ids)
    assert [c['numero'] for c in liste] == ids and [c['nom'] for c in liste] == ['Membre 2', 'Membre 0', 'Membre 1']


# ---------------------------------------------------------------- journal

def test_F27_journal_une_ligne_mode_et_nombre_repete(client, monde):
    client.force_login(monde['compte'])
    ident = monde['membre'].identifiant
    assert _get(client, [ident], mode='repete').status_code == 200
    lignes = JournalAction.objects.filter(action='impression_cartes')
    assert lignes.count() == 1
    ligne = lignes.get()
    assert ligne.apres['mode'] == 'repete' and ligne.apres['nombre'] == 9
    assert ligne.apres['identifiants'] == [ident]  # sans répétition
    assert ligne.auteur == monde['compte']


def test_F27_journal_une_ligne_mode_et_nombre_plusieurs(client, monde):
    client.force_login(monde['compte'])
    membres = _membres(monde, 3)
    assert _get(client, [m.identifiant for m in membres]).status_code == 200
    ligne = JournalAction.objects.get(action='impression_cartes')
    assert ligne.apres['mode'] == 'plusieurs' and ligne.apres['nombre'] == 3 and len(ligne.apres['identifiants']) == 3
    assert not any(cle in ligne.apres for cle in ('nom', 'noms', 'telephone', 'photo'))  # aucune autre donnée personnelle


def test_F27_journal_rien_en_cas_de_refus(client, monde):
    client.force_login(monde['comptes']['VP'])
    _get(client, [monde['membre'].identifiant], mode='repete')
    client.force_login(monde['compte'])
    _get(client, ['MBR9999999'], mode='repete')
    _get(client, [monde['membre'].identifiant], mode='bidon')
    assert not JournalAction.objects.filter(action='impression_cartes').exists()
