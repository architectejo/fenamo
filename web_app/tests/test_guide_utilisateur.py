"""Guide utilisateur selon le rôle (instructions.md l. 24, design § 8.10) : filtrage serveur, html=False, captures, cache, vue.

Les 8 rôles, le super-utilisateur et un compte sans nomination ; jeu d'essai du test F-02 (``monde``).
"""
import html as html_lib
import json
import os
import re
from pathlib import Path

import pytest
from django.contrib.staticfiles import finders
from django.urls import reverse

from compte import roles
from coptapp.services import guide
from tests.test_F21_matrice_roles import monde  # noqa: F401
from tests.test_plan_url import hachage_rapide, jeu  # noqa: F401

DOSSIER = Path(__file__).resolve().parents[1] / 'docs' / 'guide'
PROFILS = ('su', 'pr', 'vn', 'vp', 'va', 'at', 'vi', 'ed')
ROLE_DU_PROFIL = {p: p.upper() for p in PROFILS}


@pytest.fixture(autouse=True)
def cache_vide():
    guide.vider_cache()
    yield
    guide.vider_cache()


def _texte(fragment):
    return html_lib.unescape(re.sub(r'<[^>]+>', '', str(fragment)))


def _sources_brutes():
    """(nom, rôles ou None pour « tous », corps) de chaque fichier, lus indépendamment du service."""
    sortie = []
    for f in sorted(DOSSIER.glob('[0-9][0-9]-*.md')):
        m = re.match(r'^---\n(.*?)\n---\n(.*)$', f.read_text(encoding='utf-8').replace('\r\n', '\n'), re.S)
        r = re.search(r'^roles:\s*(.*)$', m.group(1), re.M).group(1).split()
        sortie.append((f.name, None if r == ['tous'] else set(r), m.group(2), 'place: en-tete' in m.group(1)))
    return sortie


def _blocs_pour(corps):
    return [(set(m.group(2).split()), m.group(3)) for m in re.finditer(r'^(:{4,}) pour ([A-Z ]+)\n(.*?)\n\1$', corps, re.S | re.M)]


def _lignes(corps):
    return [re.sub(r'[*`]', '', l).strip() for l in corps.split('\n') if l.strip() and not l.startswith(':::')]


def _page(client, compte):
    client.force_login(compte)
    r = client.get(reverse('guide-utilisateur'))
    assert r.status_code == 200
    return r


# ---------------------------------------------------------------- sections par rôle

@pytest.mark.parametrize('profil', PROFILS)
def test_guide_chaque_role_ne_recoit_que_ses_sections(client, monde, profil):
    role = ROLE_DU_PROFIL[profil]
    attendues = [re.sub(r'^\d\d-|\.md$', '', nom) for nom, rl, _c, entete in _sources_brutes() if not entete and (rl is None or role in rl)]
    r = _page(client, monde['comptes'][profil])
    assert [s['id'] for s in r.context['sections']] == attendues
    assert [s['id'] for s in r.context['sommaire']] == attendues
    assert r.context['role_code'] == role
    assert r.context['role_libelle'] == str(roles.LIBELLES[role])
    assert 'perimetre' in r.context
    for s in r.context['sections']:
        assert f'id="{s["id"]}"' in r.content.decode()


@pytest.mark.parametrize('profil', PROFILS)
def test_guide_aucune_fuite_d_un_bloc_d_un_autre_role(client, monde, profil):
    """Aucune ligne d'un bloc « pour » réservé à d'autres rôles ne se trouve dans le HTML envoyé (hors texte commun)."""
    role = ROLE_DU_PROFIL[profil]
    r = _page(client, monde['comptes'][profil])
    envoye = ' '.join(_texte(s['html']) for s in r.context['sections']) + ' ' + _texte(r.context['votre_role']['html'])
    envoye += ' ' + _texte(r.content.decode())
    autorisees, interdites = set(), set()
    for _nom, rl, corps, _e in _sources_brutes():
        for codes, bloc in _blocs_pour(corps):
            (autorisees if role in codes else interdites).update(_lignes(bloc))
        communes = re.sub(r'^(:{4,}) pour [A-Z ]+\n.*?\n\1$', '', corps, flags=re.S | re.M)
        autorisees.update(_lignes(communes))
    testees = [l for l in interdites - autorisees if len(l) > 25 and not l.startswith(('- ', '1.', '2.', '3.'))]
    assert testees
    for ligne in testees:
        assert ligne not in envoye, f'{profil} reçoit : {ligne}'
    autres = [r_ for r_ in PROFILS if r_ != profil]
    presentation = {'SU': 'Vous êtes super-utilisateur', 'PR': 'Vous êtes président', 'VN': 'Vous êtes validateur national',
                    'VP': 'Vous êtes validateur provincial', 'VA': "Vous êtes validateur d'antenne",
                    'AT': 'Vous êtes agent de terrain', 'VI': 'Vous êtes visiteur', 'ED': 'Vous êtes éditeur'}
    bloc_role = _texte(r.context['votre_role']['html'])
    assert presentation[role] in bloc_role
    for autre in autres:
        assert presentation[ROLE_DU_PROFIL[autre]] not in bloc_role
        assert presentation[ROLE_DU_PROFIL[autre]] not in r.content.decode()


def test_guide_su_voit_toutes_les_sections_et_ed_seulement_les_siennes(client, monde):
    tout = [s['id'] for s in _page(client, monde['comptes']['su']).context['sections']]
    assert len(tout) == len(list(DOSSIER.glob('[0-9][0-9]-*.md'))) - 1
    ed = [s['id'] for s in _page(client, monde['comptes']['ed']).context['sections']]
    assert 'saisir-un-membre' not in ed and 'communiques' in ed and 'contenu-du-site' in ed


def test_guide_compte_sans_nomination_ne_recoit_que_le_commun(client, monde):
    r = _page(client, monde['comptes']['nu'])
    assert r.context['role_code'] == ''
    attendues = [re.sub(r'^\d\d-|\.md$', '', n) for n, rl, _c, e in _sources_brutes() if not e and rl is None]
    assert [s['id'] for s in r.context['sections']] == attendues
    page = r.content.decode()
    assert 'Vous êtes' not in page
    assert r.context['votre_role']['html'] == ''


# ---------------------------------------------------------------- accès

def test_guide_anonyme_redirige_vers_la_connexion(client, db):
    r = client.get(reverse('guide-utilisateur'))
    assert r.status_code == 302 and '/connexion/' in r['Location']


def test_guide_editeur_autorise_get_seulement(client, monde):
    client.force_login(monde['comptes']['ed'])
    assert client.get(reverse('guide-utilisateur')).status_code == 200
    for methode in ('post', 'put', 'delete'):
        assert getattr(client, methode)(reverse('guide-utilisateur')).status_code == 405


def test_guide_cache_prive_court_et_aucune_ecriture(client, monde):
    from compte.models import JournalAction
    client.force_login(monde['comptes']['at'])  # la connexion elle-même est journalisée : on compte après
    avant = JournalAction.objects.count()
    r = client.get(reverse('guide-utilisateur'))
    cc = r['Cache-Control']
    assert 'private' in cc and 'max-age=60' in cc
    assert JournalAction.objects.count() == avant


def test_guide_le_role_ne_vient_jamais_de_la_requete(client, monde):
    client.force_login(monde['comptes']['vi'])
    r = client.get(reverse('guide-utilisateur') + '?role=SU&q=carte')
    assert r.context['role_code'] == 'VI'


# ---------------------------------------------------------------- html=False, liens, images

def _env(ids=('mon-id',)):
    return {'fichier': 't.md', 'section': 'essai', 'ancres': {}, 'ids_visibles': set(ids), 'captures': {}, 'images': []}


def test_guide_html_brut_du_markdown_est_echappe():
    md = guide.creer_convertisseur()
    assert md.options['html'] is False
    sortie = str(guide.convertir(md, '<script>alert(1)</script>\n\n<img src=x onerror=alert(1)>\n\nTexte <b>gras</b>', _env()))
    assert '<script' not in sortie and '<img' not in sortie and '<b>' not in sortie
    assert '&lt;script&gt;' in sortie


def test_guide_liens_limites_aux_sections_visibles_et_images_aux_webp_locaux():
    md = guide.creer_convertisseur()
    sortie = str(guide.convertir(md, '[ok](#mon-id) [absent](#autre-id) [js](javascript:alert(1)) [web](https://exemple.invalide/)\n\n'
                                      '![ext](https://exemple.invalide/x.png) ![loc](img/menu-360-at.webp)', _env()))
    assert '<a href="#mon-id">ok</a>' in sortie
    assert 'absent' in sortie and 'autre-id' not in sortie
    assert 'href="javascript' not in sortie and 'exemple.invalide' not in sortie  # le texte « javascript: » reste du texte échappé
    assert 'src="/static/guide/img/menu-360-at.webp"' in sortie
    assert sortie.count('<a ') == 1


def test_guide_la_sortie_n_est_marquee_sure_qu_apres_conversion():
    from django.utils.safestring import SafeString
    md = guide.creer_convertisseur()
    assert isinstance(guide.convertir(md, 'Texte', _env()), SafeString)
    md.options['html'] = True
    with pytest.raises(guide.GuideErreur):
        guide.convertir(md, '<script>x</script>', _env())


# ---------------------------------------------------------------- captures : pastilles et légendes, images servies

@pytest.mark.parametrize('role', roles.ROLES)
def test_guide_pastilles_et_legendes_concordent_pour_chaque_image(role):
    manifeste = json.loads((DOSSIER / 'img' / 'captures.json').read_text(encoding='utf-8'))['captures']
    sections = guide._construire(role)['sections']
    images = [i for s in sections for i in s['images']]
    assert images
    for i in images:
        cap = manifeste[i['id']]
        assert len(i['pastilles']) == len(cap['pastilles']) >= 1
        assert all(p['legende'] for p in i['pastilles'])
        assert i['alt'] == cap['alt'] and (i['largeur'], i['hauteur']) == (cap['largeur'], cap['hauteur'])
        sortie = next(str(s['html']) for s in sections if i['src'] in str(s['html']))
        assert sortie.count(f'src="{i["src"]}"') >= 1
        for cle in ('src', 'alt', 'largeur', 'hauteur', 'pastilles'):
            assert cle in i


def _statiques_du_guide():
    """Fichiers vus par les finders sous le préfixe guide/img (ce que collectstatic copie et que WhiteNoise sert).
    ``finders.find`` n'est pas utilisé : sous Windows, Django compare le préfixe avec ``os.sep`` et ne trouve rien."""
    trouves = set()
    for finder in finders.get_finders():
        for chemin, stockage in finder.list([]):
            if getattr(stockage, 'prefix', None) == 'guide/img':
                trouves.add(chemin)
    return trouves


def test_guide_chaque_capture_du_manifeste_est_servie_par_staticfiles(settings):
    manifeste = json.loads((DOSSIER / 'img' / 'captures.json').read_text(encoding='utf-8'))['captures']
    assert ('guide/img', settings.GUIDE_DIR / 'img') in settings.STATICFILES_DIRS
    servis = _statiques_du_guide()
    for cap in manifeste.values():
        assert cap['fichier'] in servis, cap['fichier']
    for s in guide._construire('SU')['sections']:
        for i in s['images']:
            assert i['src'].rsplit('/', 1)[1] in servis
            assert i['src'].endswith('/static/guide/img/' + i['src'].rsplit('/', 1)[1])


def test_guide_identifiants_stables_des_titres():
    sections = guide._construire('AT')['sections']
    h = {s['id']: re.findall(r'<h3 id="([^"]+)"', str(s['html'])) for s in sections}
    assert 'saisir-un-membre-enregistrer-le-membre' in h['saisir-un-membre']
    assert all(len(set(v)) == len(v) for v in h.values())
    assert guide._construire('AT')['sommaire'][0]['id'] == 'se-connecter'


def test_guide_etapes_numerotees_en_liste_marquee():
    html = str(next(s for s in guide._construire('AT')['sections'] if s['id'] == 'saisir-un-membre')['html'])
    assert '<ol class="guide-etapes">' in html


# ---------------------------------------------------------------- sources invalides et dossier configurable

ENTETE = '---\ntitre: Essai\nresume: Un essai.\nroles: {roles}\nicone: info\n---\n'
CAPTURES = {'captures': {'c1': {'fichier': 'c1.webp', 'largeur': 360, 'hauteur': 700, 'role': 'AT', 'section': 'essai',
                                'alt': 'Alt <b>"x"</b>', 'pastilles': [{'n': 1, 'x': 10, 'y': 20}]}}}


@pytest.fixture
def dossier_essai(tmp_path, settings):
    (tmp_path / 'img').mkdir()
    (tmp_path / 'img' / 'captures.json').write_text(json.dumps(CAPTURES), encoding='utf-8')
    settings.GUIDE_DIR = tmp_path

    def ecrire(nom, corps, roles_='tous'):
        (tmp_path / nom).write_text(ENTETE.format(roles=roles_) + corps, encoding='utf-8')
        guide.vider_cache()
    return ecrire


def test_guide_chemin_configurable_et_bloc_d_un_autre_role_absent_du_html(dossier_essai):
    dossier_essai('01-un.md', 'Commun.\n\n:::: pour VA\nSecret du validateur.\n::::\n\n:::: pour AT VI\nPour agent.\n::::\n')
    va = guide._construire('VA')['sections'][0]['html']
    at = guide._construire('AT')['sections'][0]['html']
    assert 'Secret du validateur' in va and 'Pour agent' not in va
    assert 'Secret du validateur' not in at and 'Pour agent' in at and 'pour' not in str(at)


def test_guide_blocs_imbriques_filtres_avant_conversion(dossier_essai):
    dossier_essai('01-un.md', ':::::: pour VA\n::::: pour VA VP\nA.\n:::::\nB secret.\n::::::\n\n:::: attention\nGarde.\n::::\n')
    ed = str(guide._construire('ED')['sections'][0]['html'])
    assert 'secret' not in ed and 'A.' not in ed and 'Garde.' in ed
    assert 'B secret.' in str(guide._construire('VA')['sections'][0]['html'])


def test_guide_capture_echappe_le_json_et_construit_les_pastilles(dossier_essai):
    dossier_essai('01-un.md', ':::: capture c1\nLégende **un**\n::::\n')
    section = guide._construire('AT')['sections'][0]
    html = str(section['html'])
    assert 'alt="Alt &lt;b&gt;&quot;x&quot;&lt;/b&gt;"' in html
    assert '<b>' not in html and '<li>Légende <strong>un</strong></li>' in html
    assert '<circle cx="36" cy="140" r="14"/>' in html
    assert section['images'][0]['pastilles'][0]['legende'] == 'Légende **un**'


@pytest.mark.parametrize('corps', [
    ':::: capture c1\nUne.\nDeux.\n::::\n',          # 2 légendes pour 1 pastille
    ':::: capture inconnue\nUne.\n::::\n',
    ':::: figure inexistante\nTexte\n::::\n',
    '## Titre de niveau 2\n',
    '# Titre de niveau 1\n',
    ':::: pour XX\nTexte\n::::\n',
    ':::: pour AT\nNon fermé\n',
    ':::: inconnu\nTexte\n::::\n',
])
def test_guide_source_invalide_est_une_erreur_jamais_un_trou(dossier_essai, corps):
    dossier_essai('01-un.md', corps)
    with pytest.raises(guide.GuideErreur):
        guide._construire('AT')


def test_guide_entete_incomplet_ou_role_inconnu(dossier_essai, tmp_path):
    dossier_essai('01-un.md', 'Texte', roles_='AT ZZ')
    with pytest.raises(guide.GuideErreur):
        guide._construire('AT')
    (tmp_path / '01-un.md').write_text('Pas d\'en-tête', encoding='utf-8')
    guide.vider_cache()
    with pytest.raises(guide.GuideErreur):
        guide._construire('AT')


def test_guide_lien_vers_une_section_invisible_devient_du_texte(dossier_essai):
    dossier_essai('01-un.md', 'Voir [deux](#deux) et [trois](#trois).\n', roles_='tous')
    dossier_essai('02-deux.md', 'Deux.\n', roles_='AT')
    dossier_essai('03-trois.md', 'Trois.\n', roles_='SU')
    at = str(guide._construire('AT')['sections'][0]['html'])
    assert '<a href="#deux">deux</a>' in at and 'href="#trois"' not in at and 'trois' in at


def test_guide_les_figures_connues_sont_acceptees(dossier_essai):
    for nom in guide.FIGURES_CONNUES:
        dossier_essai('01-un.md', f':::: figure {nom}\nLégende <i>x</i>\n::::\n')
        html = str(guide._construire('AT')['sections'][0]['html'])
        assert f'data-figure="{nom}"' in html and '<i>' not in html


# ---------------------------------------------------------------- cache et performances

def test_guide_conversion_mise_en_cache_par_role(client, monde, monkeypatch):
    appels = []
    reel = guide.convertir
    monkeypatch.setattr(guide, 'convertir', lambda *a, **k: appels.append(1) or reel(*a, **k))
    _page(client, monde['comptes']['at'])
    premiere = len(appels)
    assert premiere > 0
    _page(client, monde['comptes']['at'])
    _page(client, monde['comptes']['at'])
    assert len(appels) == premiere
    _page(client, monde['comptes']['vi'])
    assert len(appels) > premiere  # un autre rôle est converti une fois
    apres_vi = len(appels)
    _page(client, monde['comptes']['vi'])
    assert len(appels) == apres_vi


def test_guide_sources_non_relues_hors_debug(dossier_essai, settings):
    settings.DEBUG = False
    dossier_essai('01-un.md', 'Premier.\n')
    assert 'Premier' in str(guide._construire('AT')['sections'][0]['html'])
    ancien = guide._sources()[0]
    (Path(settings.GUIDE_DIR) / '01-un.md').write_text(ENTETE.format(roles='tous') + 'Changé.\n', encoding='utf-8')
    assert guide._sources()[0] is ancien


def test_guide_en_debug_une_modification_invalide_le_cache(dossier_essai, settings):
    settings.DEBUG = True
    dossier_essai('01-un.md', 'Premier.\n')
    assert guide._sources()[0] is guide._sources()[0]
    chemin = Path(settings.GUIDE_DIR) / '01-un.md'
    chemin.write_text(ENTETE.format(roles='tous') + 'Changé.\n', encoding='utf-8')
    os.utime(chemin, ns=(1, chemin.stat().st_mtime_ns + 10_000_000))
    assert 'Changé' in guide._sources()[0][0]['corps']


def test_guide_dependances_du_convertisseur_verifiees_au_demarrage():
    from compte.checks import dependances_du_guide
    assert dependances_du_guide(None) == []
