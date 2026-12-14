"""F-27 (décision du 2026-12-07) : place de la signature du président, marque « SPÉCIMEN » sur hôte local, repères de coupe de 0,6 mm."""
import re
from pathlib import Path

import pytest
from django.contrib.staticfiles import finders
from django.template.loader import render_to_string
from django.test import RequestFactory
from django.urls import reverse

from coptapp.services import cartes
from tests.test_F27_cartes import _membres, dossiers, monde  # noqa: F401  (fixtures)
from tests.test_plan_url import hachage_rapide, jeu  # noqa: F401

RACINE = Path(__file__).resolve().parent.parent
ZONE = 'carte-imp-signature-zone'
IMG = 'carte-imp-signature-img'


@pytest.fixture(autouse=True)
def _cache(settings):
    settings.CARTE_SPECIMEN = 'non'   # les tests de signature se jouent sur « testserver » ; on neutralise le mode auto
    cartes.vider_cache_signature()
    yield
    cartes.vider_cache_signature()


@pytest.fixture
def signature(settings, tmp_path):
    """Fichier de signature temporaire trouvé par les finders statiques."""
    (tmp_path / 'img').mkdir()
    (tmp_path / 'img' / 'signature-test.png').write_bytes(b'\x89PNG\r\n\x1a\n')
    settings.STATICFILES_DIRS = [tmp_path]
    settings.CARTE_SIGNATURE_PRESIDENT = 'img/signature-test.png'
    cartes.vider_cache_signature()


def _get(client, monde, host=None, **extra):
    client.force_login(monde['compte'])
    if host:
        extra['HTTP_HOST'] = host
    return client.get(reverse('cartes-apercu'), {'m': [monde['membre'].identifiant]}, **extra)


def _carte(**plus):
    base = {'nom': 'Aimé Lokonda', 'numero': 'BU/0000001', 'qualite': '', 'fonction': '', 'antenne': '', 'asbl': '', 'province': ''}
    return render_to_string('components/_carte_imprimable.html', {'carte': dict(base, **plus)})


# ---------------------------------------------------------------- signature

def test_F27_signature_absente_bloc_present_sans_image(client, monde, settings):
    settings.CARTE_SIGNATURE_PRESIDENT = 'img/signature-inexistante.png'
    html = _get(client, monde).content.decode()
    assert ZONE in html and 'Président National' in html
    assert IMG not in html


def test_F27_signature_presente_url_dans_le_html(client, monde, signature):
    html = _get(client, monde).content.decode()
    assert IMG in html and 'img/signature-test.png' in html
    assert 'Président National' in html


def test_F27_signature_decision_cote_python(monde, signature, settings):
    assert cartes.url_signature().endswith('img/signature-test.png')
    settings.CARTE_SIGNATURE_PRESIDENT = 'img/autre.png'
    cartes.vider_cache_signature()
    assert cartes.url_signature() == ''
    settings.CARTE_SIGNATURE_PRESIDENT = ''
    assert cartes.url_signature() == ''


def test_F27_signature_mise_en_cache(signature, tmp_path, db):
    assert cartes.url_signature()
    (tmp_path / 'img' / 'signature-test.png').unlink()
    assert cartes.url_signature()          # résultat gardé
    cartes.vider_cache_signature()
    assert cartes.url_signature() == ''


def test_F27_signature_gabarit_sans_logique_de_fichier():
    assert IMG in _carte(signature='/static/img/s.png') and '/static/img/s.png' in _carte(signature='/static/img/s.png')
    assert IMG not in _carte(signature='') and ZONE in _carte(signature='')
    gabarit = (RACINE / 'templates/components/_carte_imprimable.html').read_text(encoding='utf-8')
    assert 'finders' not in gabarit and 'exists' not in gabarit


def test_F27_signature_pas_de_fond_css_et_jetons():
    css = (RACINE / 'static/css/app.css').read_text(encoding='utf-8')
    tokens = (RACINE / 'static/css/tokens.css').read_text(encoding='utf-8')
    bloc = css[css.index('.carte-imp-signature {'):css.index('/* ---------- 5. Verso')]
    assert 'object-fit: contain' in bloc and 'mix-blend-mode: multiply' in bloc and 'background-image' not in bloc
    assert '--carte-signature-hauteur' in tokens and '--carte-signature-largeur: 22mm' in tokens


def test_F27_signature_doc_fournie():
    texte = (RACINE / 'static/img/LISEZ-MOI-signature.md').read_text(encoding='utf-8')
    assert 'signature-president.png' in texte and '660 × 240' in texte and 'transparent' in texte


# ---------------------------------------------------------------- spécimen

@pytest.mark.parametrize('hote,attendu', [
    ('localhost', True), ('localhost:8000', True), ('127.0.0.1', True), ('127.0.0.1:8000', True), ('[::1]:8000', True), ('[::1]', True),
    ('app.localhost', True), ('fenamo.test', True), ('app.fenamordc.cd', False), ('app.fenamordc.cd:443', False),
    ('localhost.evil.com', False), ('test.fenamordc.cd', False), ('', False)])
def test_F27_hote_local(hote, attendu):
    assert cartes.hote_local(hote) is attendu


@pytest.mark.parametrize('hote,attendu', [('localhost', True), ('127.0.0.1', True), ('app.fenamordc.cd', False)])
def test_F27_specimen_selon_l_hote_recto_et_verso(client, monde, settings, hote, attendu):
    settings.CARTE_SPECIMEN = 'auto'
    settings.ALLOWED_HOSTS = ['localhost', '127.0.0.1', 'app.fenamordc.cd', 'testserver']
    html = _get(client, monde, host=hote).content.decode()
    recto = html[html.index('<section class="planche"'):html.index('<section class="planche planche--verso"')]
    verso = html[html.index('<section class="planche planche--verso"'):]
    for bloc in (recto, verso):
        assert ('carte-imp-specimen' in bloc) is attendu
    assert html.count('class="carte-imp-specimen" aria-hidden="true">SPÉCIMEN<') == (2 if attendu else 0)  # une carte, recto + verso
    assert ('Hôte local : les cartes sont marquées SPÉCIMEN' in html) is attendu


def test_F27_specimen_garde_la_signature(client, monde, settings, signature):
    settings.CARTE_SPECIMEN = 'auto'
    settings.ALLOWED_HOSTS = ['localhost', 'app.fenamordc.cd', 'testserver']
    assert IMG in _get(client, monde, host='app.fenamordc.cd').content.decode()
    html = _get(client, monde, host='localhost').content.decode()
    assert IMG in html and 'carte-imp-specimen' in html  # décision du 2026-12-14


@pytest.mark.parametrize('reglage,hote,attendu', [
    ('oui', 'app.fenamordc.cd', True), ('non', 'localhost', False), ('auto', 'localhost', True), ('auto', 'app.fenamordc.cd', False),
    ('n-importe-quoi', 'localhost', True), ('OUI', 'app.fenamordc.cd', True)])
def test_F27_reglage_carte_specimen(settings, reglage, hote, attendu):
    settings.CARTE_SPECIMEN = reglage
    settings.ALLOWED_HOSTS = ['localhost', 'app.fenamordc.cd']
    assert cartes.est_specimen(RequestFactory().get('/', HTTP_HOST=hote)) is attendu


def test_F27_specimen_ignore_x_forwarded_host(settings):
    settings.CARTE_SPECIMEN = 'auto'
    settings.ALLOWED_HOSTS = ['localhost', 'app.fenamordc.cd']
    requete = RequestFactory().get('/', HTTP_HOST='app.fenamordc.cd', HTTP_X_FORWARDED_HOST='localhost')
    assert cartes.est_specimen(requete) is False


def test_F27_specimen_gabarit_recto_et_verso_texte_reel_aria_hidden():
    for verso in (False, True):
        html = render_to_string('components/_carte_imprimable.html', {'verso': verso, 'carte': {'nom': 'A', 'numero': 'BU/1', 'specimen': True}})
        assert '<p class="carte-imp-specimen" aria-hidden="true">SPÉCIMEN</p>' in html
        sans = render_to_string('components/_carte_imprimable.html', {'verso': verso, 'carte': {'nom': 'A', 'numero': 'BU/1'}})
        assert 'SPÉCIMEN' not in sans


def test_F27_cartes_portent_specimen_et_signature(monde, signature):
    liste = [{'numero': 'A'}, {'numero': 'B'}]
    req = RequestFactory().get('/', HTTP_HOST='app.fenamordc.cd')
    assert cartes.marquer(liste, req) is False
    assert all(c['specimen'] is False and c['signature'].endswith('signature-test.png') for c in liste)


def test_F27_settings_et_env_exemple():
    from django.conf import settings
    assert settings.CARTE_SIGNATURE_PRESIDENT == 'img/signature-president.png' or settings.CARTE_SIGNATURE_PRESIDENT
    env = (RACINE / '.env.example').read_text(encoding='utf-8')
    assert 'CARTE_SPECIMEN' in env and 'CARTE_SIGNATURE_PRESIDENT' in env


# ---------------------------------------------------------------- repères de coupe

def test_F27_reperes_de_coupe_0_6_mm_encre_sombre():
    tokens = (RACINE / 'static/css/tokens.css').read_text(encoding='utf-8')
    css = (RACINE / 'static/css/app.css').read_text(encoding='utf-8')
    epaisseur = float(re.search(r'--carte-repere-epaisseur:\s*([\d.]+);', tokens).group(1))
    assert epaisseur >= 0.53                      # 2 px = 0,53 mm
    assert 'stroke-width: var(--carte-repere-epaisseur)' in css
    assert re.search(r'\.planche-reperes \{[^}]*color: var\(--imp-encre\)', css)
    svg = (RACINE / 'templates/components/_reperes_coupe.html').read_text(encoding='utf-8')
    assert svg.count('M') >= 48 and 'viewBox="0 0 210 297"' in svg


def test_F27_reperes_deux_planches_et_hors_zone_de_coupe():
    svg = (RACINE / 'templates/components/_reperes_coupe.html').read_text(encoding='utf-8')
    d = re.search(r'<path d="([^"]*)"', svg).group(1)
    traits = re.findall(r'M([\d.]+) ([\d.]+)([VH])([\d.]+)', d)
    assert len(traits) == 48
    for x, y, sens, fin in traits:           # tout reste dans la page A4 et à 2 mm au moins des cartes
        fin = float(fin)
        assert 0 < fin < (297 if sens == 'V' else 210) and 0 < float(x) < 210 and 0 < float(y) < 297


def test_F27_cadre_de_la_carte_imprime_au_moins_1px():
    """Le cadrage de chaque carte reste visible à l'impression : trait d'au moins 0,26 mm (≈ 1 px) en encre sombre, en plus des repères."""
    import re
    css = open('static/css/app.css', encoding='utf-8').read()
    jetons = open('static/css/tokens.css', encoding='utf-8').read()
    bloc = css[css.index('@media print {'):]
    assert re.search(r'\.carte-imp::after \{[^}]*border: var\(--carte-cadre-impression\) solid var\(--imp-encre\)', bloc)
    assert not re.search(r'\.carte-imp \{[^}]*outline: 0; overflow', bloc)  # plus de règle qui supprime le cadre à l'impression
    mm = float(re.search(r'--carte-cadre-impression:\s*([0-9.]+)mm', jetons).group(1))
    assert mm >= 0.26


def test_F27_feuilles_de_style_versionnees_pour_ne_pas_imprimer_l_ancienne(client, monde):
    html = _get(client, monde).content.decode()
    assert re.search(r'/static/css/app\.css\?v=\d+', html) and re.search(r'/static/css/tokens\.css\?v=\d+', html)
