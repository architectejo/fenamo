"""F-27 : rendu des gabarits de cartes (liste avec cases de choix, barre de sélection, aperçu A4, carte)."""
import re
from pathlib import Path

from django.urls import reverse

from tests.conftest import forcer_etat
from tests.test_F27_cartes import _membres, dossiers, monde  # noqa: F401  (fixtures)
from tests.test_plan_url import hachage_rapide, jeu  # noqa: F401

RACINE = Path(__file__).resolve().parent.parent
GABARITS = [
    RACINE / 'templates/components' / n for n in
    ('_carte_imprimable.html', '_planche_cartes.html', '_reperes_coupe.html', '_choix_carte.html', '_selection_cartes.html')
] + [RACINE / 'coptapp/templates/coptapp/cartes/apercu.html', RACINE / 'coptapp/templates/coptapp/cartes/apercu_erreur.html']


def _liste(client, **extra):
    return client.get(reverse('liste-membre'), **extra).content.decode()


def _apercu(client, membres):
    return client.get(reverse('cartes-apercu'), {'m': [m.identifiant_mbr for m in membres]})


# ---------------------------------------------------------------- liste des membres

def test_F27_rendu_case_visible_seulement_pour_vn_pr_su(client, monde):
    for cle in ('VN', 'PR'):
        client.force_login(monde['comptes'][cle])
        html = _liste(client)
        assert 'data-role="choix"' in html and 'class="col-choix"' in html and 'name="m"' in html, cle
    client.force_login(monde['compte'])
    assert 'data-role="choix"' in _liste(client)
    for cle in ('VP', 'VA', 'AT', 'VI'):
        client.force_login(monde['comptes'][cle])
        html = _liste(client)
        assert 'data-role="choix"' not in html and 'col-choix' not in html and 'form-cartes' not in html, cle


def test_F27_rendu_case_desactivee_avec_motif_si_non_eligible(client, monde):
    client.force_login(monde['comptes']['PR'])
    membre = _membres(monde, 1)[0]
    forcer_etat(membre, 'saisi')
    html = _liste(client)
    assert 'disabled data-indisponible' in html
    assert html.count('Carte indisponible : membre non actif') >= 1 and 'Carte indisponible : Carte indisponible' not in html
    # le membre éligible garde sa case active, avec sa valeur MBR et son nom
    assert f'value="{monde["membre"].identifiant_mbr}"' in html and 'form="form-cartes"' in html


def test_F27_rendu_barre_de_selection_hors_de_la_zone_rafraichie(client, monde):
    client.force_login(monde['comptes']['PR'])
    html = _liste(client)
    assert html.index('id="form-cartes"') > html.index('id="liste-zone"')
    assert 'x-data="selectionCartes"' in html and 'method="get"' in html
    assert reverse('cartes-apercu') in html and 'Imprimer les cartes' in html
    fragment = _liste(client, HTTP_HX_REQUEST='true')
    assert 'id="form-cartes"' not in fragment and 'data-role="choix"' in fragment


def test_F27_rendu_bouton_tout_deselectionner_dans_la_barre(client, monde):
    client.force_login(monde['comptes']['PR'])
    html = _liste(client)
    assert 'id="selection-tout-vider"' in html and 'Tout désélectionner' in html
    assert 'x-show="n > 0"' in html and '@click="toutDeselectionner()"' in html
    assert 'id="selection-annonce"' in html and 'aria-live="polite"' in html and 'data-t-vide="Sélection vidée"' in html
    assert html.index('id="selection-tout-vider"') > html.index('id="form-cartes"')
    assert 'onclick=' not in html[html.index('id="form-cartes"'):html.index('id="selection-annonce"')]


def test_F27_js_tout_deselectionner_vide_stockage_et_annonce():
    js = (RACINE / 'static/js/fenamo.js').read_text(encoding='utf-8')
    corps = js[js.index('toutDeselectionner: function'):]
    corps = corps[:corps.index('ouvrir: function')]
    assert 'this.choisis = []' in corps and 'purgerCartes()' in corps
    assert 'selection-annonce' in corps and 'tVide' in corps and '.focus()' in corps


def test_F27_composant_alpine_et_aucune_dependance_nouvelle():
    js = (RACINE / 'static/js/fenamo.js').read_text(encoding='utf-8')
    assert "Alpine.data('selectionCartes'" in js and 'sessionStorage' in js and 'htmx:afterSettle' in js
    assert not re.search(r'https?://', js)


def test_F27_js_sessionstorage_sans_nom_et_purge_a_la_deconnexion():
    js = (RACINE / 'static/js/fenamo.js').read_text(encoding='utf-8')
    assert 'JSON.stringify(ids)' in js and 'JSON.stringify(this.choisis)' not in js
    assert js.count('sessionStorage.removeItem') == 2  # une seule fonction de purge (deux clés)
    assert "'fenamo.cartes'" in js and js.count("'fenamo.cartes.t'") == 1
    corps = js[js.index("/\/deconnexion"):]
    assert 'purgerCartes()' in corps[:corps.index('});')]
    assert 'vider: function' not in js


# ---------------------------------------------------------------- aperçu A4

def test_F27_rendu_planche_de_huit_cartes_avec_qr(client, monde):
    client.force_login(monde['comptes']['VN'])
    membres = _membres(monde, 8)
    reponse = _apercu(client, membres)
    html = reponse.content.decode()
    assert reponse.status_code == 200
    assert len(re.findall(r'<article class="carte-imp"', html)) == 8
    assert html.count('class="planche-libre"') == 0
    assert html.count('<div class="carte-imp-qr"><svg') == 8
    assert html.count('class="planche-reperes"') == 2
    assert 'data-imprimer' in html and 'Imprimer' in html
    for m in membres:
        assert m.identifiant_mbr in html  # le numéro MBR est affiché (clé « numero »)
    assert re.search(r'<section class="apercu-verso" data-verso-bloc hidden>', html)  # planche du verso présente, masquée par défaut
    assert html.count('class="carte-imp carte-imp--verso"') == 8
    assert re.search(r'<section class="apercu-verso" data-verso-bloc hidden>', html)


def test_F27_rendu_emplacements_libres_et_alerte_sans_photo(client, monde):
    client.force_login(monde['comptes']['VN'])
    membres = _membres(monde, 3)
    html = _apercu(client, membres).content.decode()
    assert len(re.findall(r'<article class="carte-imp"', html)) == 3
    assert html.count('class="planche-libre"') == 10  # 5 par planche, recto et verso
    assert 'alerte--alerte' in html and '3 cartes sans photo' in html
    assert membres[0].nom in html and 'Photo' in html and 'carte-imp-photo--vide' in html


def test_F27_rendu_sans_association_ni_logo(client, monde):
    client.force_login(monde['comptes']['VN'])
    membre = monde['membre']
    type(membre).objects.filter(pk=membre.pk).update(structure=None)
    html = _apercu(client, [membre]).content.decode()
    assert '<dt>Asbl</dt>' not in html and 'carte-imp-logo-asso' not in html and membre.identifiant_mbr in html  # ligne « Asbl » omise


def test_F27_rendu_deux_colonnes_quatre_rangees_et_impression_dans_app_css():
    css = (RACINE / 'static/css/app.css').read_text(encoding='utf-8')
    assert 'grid-template-columns: repeat(2, var(--carte-largeur)); grid-template-rows: repeat(4, var(--carte-hauteur))' in css
    assert '@page planche { size: A4 portrait; margin: 0; }' in css and '@media print' in css
    assert '.apercu-zoom' not in css


def test_F27_rendu_aucun_safe_ni_cdn_dans_les_gabarits_de_cartes():
    for fichier in GABARITS + [RACINE / 'coptapp/templates/coptapp/membres/partials/_liste.html']:
        texte = fichier.read_text(encoding='utf-8')
        assert '|safe' not in texte and 'autoescape off' not in texte, fichier.name
        assert not re.search(r'https?://', texte), fichier.name
        assert 'carte.ident ' not in texte and 'carte.ident}' not in texte, fichier.name


def test_F27_rendu_app_css_porte_toutes_les_classes_de_la_carte():
    """Verrou : chaque classe carte-imp* / planche* du gabarit a sa règle dans app.css ; les règles de l'ancienne carte sont retirées."""
    css = (RACINE / 'static/css/app.css').read_text(encoding='utf-8')
    gabarit = (RACINE / 'templates/components/_carte_imprimable.html').read_text(encoding='utf-8')
    classes = set(re.findall(r'carte-imp[\w-]*', re.sub(r'\{% comment %\}.*?\{% endcomment %\}', '', gabarit, flags=re.S)))
    assert {'carte-imp-numero', 'carte-imp-infos--personne', 'carte-imp-infos--lieu', 'carte-imp-nom', 'carte-imp-deux', 'carte-imp-vide'} <= classes
    for classe in classes - {'carte-imp-devise'}:  # « devise » : simple repère, sans règle propre dans la maquette
        assert f'.{classe}' in css, f'.{classe} absente de app.css'
    for obsolete in ('.carte-imp-asso', '.carte-imp-validite', '.carte-imp-infos p'):
        assert obsolete not in css, obsolete


# ---------------------------------------------------------------- page d'erreur de l'aperçu

def test_F27_rendu_page_erreur_404_et_400_utilisable_sans_fuite(client, monde):
    client.force_login(monde['compte'])
    ok = monde['membre'].identifiant_mbr
    membres = _membres(monde, 9)
    cas = {
        404: [[ok, 'MBR9999999'], [ok, 'n-importe-quoi']],
        400: [[], [ok, ok], [m.identifiant_mbr for m in membres]],
    }
    for code, essais in cas.items():
        for ids in essais:
            r = client.get(reverse('cartes-apercu'), {'m': ids})
            html = r.content.decode()
            assert r.status_code == code and 'Page not found' not in html
            assert 'Une ou plusieurs cartes sélectionnées sont introuvables ou indisponibles.' in html
            assert 'Revenir à la liste des membres' in html and reverse('liste-membre') in html and 'data-cartes-purger' in html
            assert 'no-store' in r['Cache-Control']
            assert not re.search(r'MBR\d', html) and 'n-importe-quoi' not in html


def test_F27_rendu_selection_purgee_et_limitee_dans_le_temps():
    js = (RACINE / 'static/js/fenamo.js').read_text(encoding='utf-8')
    assert 'data-cartes-purger' in js and '30 * 60 * 1000' in js and "fenamo.cartes.t" in js


def _verso(html):
    bloc = html[html.index('data-verso-bloc'):]
    return bloc[:bloc.index('</section>')]


def test_F27_verso_logo_seul_sans_texte_ni_qr(client, monde):
    client.force_login(monde['comptes']['VN'])
    membres = _membres(monde, 8)
    html = _apercu(client, membres).content.decode()
    verso = _verso(html)
    articles = re.findall(r'<article class="carte-imp carte-imp--verso".*?</article>', verso, re.S)
    assert len(articles) == 8
    for article in articles:
        assert 'aria-label="Verso de la carte de ' in article
        assert re.fullmatch(r'<article[^>]*><img class="carte-imp-verso-logo" src="[^"]*logo-impression\.webp" width="469" height="469" alt=""></article>', article)
    for ancien in ('carte-imp-verifier', 'carte-imp-adresse', 'carte-imp-perdue', 'carte-imp-pied', 'fenamordc.cd', 'Vérifier', '<svg', 'carte-imp-qr'):
        assert all(ancien not in article for article in articles)
    assert 'id="verso-cartes"' in html and 'Imprimer aussi le verso' in html


def test_F27_verso_emplacements_libres_restent_blancs(client, monde):
    client.force_login(monde['comptes']['VN'])
    html = _apercu(client, _membres(monde, 3)).content.decode()
    verso = _verso(html)
    assert verso.count('carte-imp--verso"') == 3
    assert verso.count('class="planche-libre"') == 5


def test_F27_css_verso_et_jeton():
    css = (RACINE / 'static/css/app.css').read_text(encoding='utf-8')
    for mort in ('.carte-imp-verifier', '.carte-imp-adresse', '.carte-imp-perdue', '.carte-imp--verso .carte-imp-pied'):
        assert mort not in css
    assert '.carte-imp-verso-logo' in css and 'var(--carte-logo-verso)' in css
    assert '--carte-logo-verso: 36mm' in (RACINE / 'static/css/tokens.css').read_text(encoding='utf-8')
    assert (RACINE / 'static/img/logo-impression.webp').exists()
