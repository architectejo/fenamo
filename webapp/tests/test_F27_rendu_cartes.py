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
    ('_carte_imprimable.html', '_planche_cartes.html', '_reperes_coupe.html', '_case_membre.html', '_selection_membres.html')
] + [RACINE / 'coptapp/templates/coptapp/cartes/apercu.html', RACINE / 'coptapp/templates/coptapp/cartes/apercu_erreur.html']


def _liste(client, **extra):
    return client.get(reverse('liste-membre'), **extra).content.decode()


def _apercu(client, membres):
    return client.get(reverse('cartes-apercu'), {'m': [m.identifiant for m in membres]})


# ---------------------------------------------------------------- liste des membres

def test_F27_rendu_case_visible_seulement_pour_vn_pr_su(client, monde):
    """Sélection commune (2026-11-29) : la colonne de choix sert aux cartes (VN, PR, SU) ET au déplacement en lot (validateurs) ;
    les boutons d'impression ne sont que pour VN, PR, SU."""
    for cle in ('VN', 'PR'):
        client.force_login(monde['comptes'][cle])
        html = _liste(client)
        assert 'data-role="choix"' in html and 'class="col-choix"' in html and 'name="m"' in html, cle
        assert 'data-action="cartes"' in html and 'data-action="deplacer"' in html, cle
    client.force_login(monde['compte'])
    assert 'data-role="choix"' in _liste(client)
    for cle in ('VP', 'VA'):  # validateurs : la colonne ne s'affiche que s'ils ont une association membre de destination
        client.force_login(monde['comptes'][cle])
        html = _liste(client)
        assert 'data-role="choix"' not in html or 'data-action="deplacer"' in html, cle
        assert 'data-action="cartes"' not in html and 'data-action="repete"' not in html, cle
    for cle in ('AT', 'VI'):
        client.force_login(monde['comptes'][cle])
        html = _liste(client)
        assert 'data-role="choix"' not in html and 'col-choix' not in html and 'form-selection' not in html, cle


def test_F27_rendu_case_desactivee_avec_motif_si_non_eligible(client, monde):
    client.force_login(monde['comptes']['PR'])
    membre = _membres(monde, 1)[0]
    forcer_etat(membre, 'saisi')
    html = _liste(client)
    # 2026-11-29 : la case reste cochable (déplacement) ; data-sans-carte porte le motif, la cellule d'état dit « Sans carte »
    assert f'data-pk="{membre.pk}"' in html and 'data-sans-carte="Carte indisponible : membre non actif"' in html
    assert 'class="sans-carte"' in html and 'Sans carte' in html and 'Carte indisponible : Carte indisponible' not in html
    assert not re.search(r'<input type="checkbox"[^>]*disabled', html)
    # le membre éligible : valeur = identifiant de carte, data-pk = clé, formulaire commun
    assert f'value="{monde["membre"].identifiant}"' in html and 'form="form-selection"' in html


def test_F27_rendu_barre_de_selection_hors_de_la_zone_rafraichie(client, monde):
    client.force_login(monde['comptes']['PR'])
    html = _liste(client)
    assert html.index('id="form-selection"') > html.index('id="liste-zone"')
    assert 'x-data="selectionMembres"' in html and 'method="get"' in html and 'class="selection-membres"' in html
    assert reverse('cartes-apercu') in html and 'Imprimer les cartes' in html and 'Imprimer 9 exemplaires' in html
    assert reverse('membres-deplacer-choisir') in html and 'data-plafond="100"' in html
    fragment = _liste(client, HTTP_HX_REQUEST='true')
    assert 'id="form-selection"' not in fragment and 'data-role="choix"' in fragment


def test_F27_rendu_bouton_tout_deselectionner_dans_la_barre(client, monde):
    client.force_login(monde['comptes']['PR'])
    html = _liste(client)
    assert 'id="selection-tout-vider"' in html and 'Vider la sélection' in html and '@click="vider()"' in html
    assert 'id="selection-annonce"' in html and 'aria-live="polite"' in html and 'data-t-vide="Sélection vidée"' in html
    assert html.index('id="selection-tout-vider"') > html.index('id="form-selection"')
    assert 'onclick=' not in html[html.index('id="form-selection"'):html.index('id="selection-annonce"')]


def test_F27_js_tout_deselectionner_vide_stockage_et_annonce():
    js = (RACINE / 'static/js/fenamo.js').read_text(encoding='utf-8')
    corps = js[js.index('vider: function'):]
    corps = corps[:corps.index('refuser: function')]
    assert 'this.choisis = []' in corps and 'purgerSelection()' in corps
    assert 'selection-annonce' in corps and 'this.t.vide' in corps and '.focus()' in corps


def test_F27_composant_alpine_et_aucune_dependance_nouvelle():
    js = (RACINE / 'static/js/fenamo.js').read_text(encoding='utf-8')
    assert "Alpine.data('selectionMembres'" in js and 'sessionStorage' in js and 'htmx:afterSettle' in js
    assert not re.search(r'https?://', js)


def test_F27_js_sessionstorage_sans_nom_et_purge_a_la_deconnexion():
    js = (RACINE / 'static/js/fenamo.js').read_text(encoding='utf-8')
    # seuls la clé, l'identifiant de carte et le drapeau « sans carte » sont stockés, jamais le nom ni l'association
    assert 'JSON.stringify(stocke)' in js and 'JSON.stringify(this.choisis)' not in js
    assert 'return { pk: x.pk, ident: x.ident, sc: x.sc }' in js
    assert js.count('sessionStorage.removeItem') == 2  # une seule fonction de purge (deux clés)
    assert "'fenamo.cartes'" in js and js.count("'fenamo.cartes.t'") == 1
    corps = js[js.index("/\/deconnexion"):]
    assert 'purgerSelection()' in corps[:corps.index('});')]
    assert 'toutDeselectionner' not in js


# ---------------------------------------------------------------- aperçu A4

def test_F27_rendu_planche_de_neuf_cartes_avec_qr(client, monde):
    client.force_login(monde['comptes']['VN'])
    membres = _membres(monde, 9)
    reponse = _apercu(client, membres)
    html = reponse.content.decode()
    assert reponse.status_code == 200
    assert len(re.findall(r'<article class="carte-imp"', html)) == 9
    assert html.count('class="planche-libre">') == 0 and 'data-neuvieme' not in html  # grille pleine, recto et verso
    assert html.count('<div class="carte-imp-qr"><svg') == 9
    assert html.count('class="planche-reperes"') == 2
    assert 'data-imprimer' in html and 'Imprimer' in html
    for m in membres:
        assert m.identifiant in html  # le numéro MBR est affiché (clé « numero »)
    assert re.search(r'<section class="apercu-verso" data-verso-bloc>', html)  # planche du verso présente, imprimée par défaut
    assert html.count('class="carte-imp carte-imp--verso"') == 9
    assert re.search(r'<section class="apercu-verso" data-verso-bloc>', html)


def test_F27_rendu_emplacements_libres_et_alerte_sans_photo(client, monde):
    client.force_login(monde['comptes']['VN'])
    membres = _membres(monde, 3)
    html = _apercu(client, membres).content.decode()
    assert len(re.findall(r'<article class="carte-imp"', html)) == 3
    assert html.count('class="planche-libre">') == 12  # 6 par planche, recto et verso
    assert 'data-neuvieme' not in html
    assert 'alerte--alerte' in html and '3 cartes sans photo' in html
    assert membres[0].nom in html and 'Photo' in html and 'carte-imp-photo--vide' in html


def test_F27_rendu_sans_association_ni_logo(client, monde):
    client.force_login(monde['comptes']['VN'])
    membre = monde['membre']
    type(membre).objects.filter(pk=membre.pk).update(structure=None)
    html = _apercu(client, [membre]).content.decode()
    assert '<dt>Asbl</dt>' not in html and 'carte-imp-logo-asso' not in html and membre.identifiant in html  # ligne « Asbl » omise


def test_F27_rendu_deux_colonnes_quatre_rangees_et_impression_dans_app_css():
    """Planche A4 portrait 3 × 3 (décision du 2026-11-29) ; le nom du test est historique."""
    css = (RACINE / 'static/css/app.css').read_text(encoding='utf-8')
    assert 'grid-template-columns: repeat(var(--planche-colonnes), var(--carte-largeur));' in css
    assert 'grid-template-rows: repeat(var(--planche-rangees), var(--carte-hauteur));' in css
    jetons = (RACINE / 'static/css/tokens.css').read_text(encoding='utf-8')
    assert '--carte-largeur: 53.98mm' in jetons and '--carte-hauteur: 85.6mm' in jetons and '--planche-colonnes: 3' in jetons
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
    assert {'carte-imp-numero', 'carte-imp-ident-code', 'carte-imp-ident-suite', 'carte-imp-denomination', 'carte-imp-nom', 'carte-imp-vide'} <= classes
    for classe in classes:
        assert f'.{classe}' in css, f'.{classe} absente de app.css'
    for obsolete in ('.carte-imp-asso', '.carte-imp-validite', '.carte-imp-infos p', '.carte-imp-marque', '.carte-imp-pied', '.carte-imp-logo-asso', '.choix-carte', '.selection-cartes'):
        assert obsolete not in css, obsolete


# ---------------------------------------------------------------- page d'erreur de l'aperçu

def test_F27_rendu_page_erreur_404_et_400_utilisable_sans_fuite(client, monde):
    client.force_login(monde['compte'])
    ok = monde['membre'].identifiant
    membres = _membres(monde, 10)
    cas = {
        404: [[ok, 'MBR9999999'], [ok, 'n-importe-quoi']],
        400: [[], [ok, ok], [m.identifiant for m in membres]],
    }
    for code, essais in cas.items():
        for ids in essais:
            r = client.get(reverse('cartes-apercu'), {'m': ids})
            html = r.content.decode()
            assert r.status_code == code and 'Page not found' not in html
            if code == 404:  # texte unique : inconnu et hors périmètre ne se distinguent pas
                assert 'Une ou plusieurs cartes sélectionnées sont introuvables ou indisponibles.' in html and 'Cartes introuvables' in html and 'Impression impossible' not in html
            else:  # 400 : raison précise (Z4)
                assert 'introuvables ou indisponibles' not in html and 'Impression impossible' in html and 'Cartes introuvables' not in html
            assert 'Revenir à la liste des membres' in html and reverse('liste-membre') in html and 'data-cartes-purger' in html
            assert 'no-store' in r['Cache-Control']
            assert not re.search(r'MBR\d', html) and 'n-importe-quoi' not in html


def test_F27_rendu_selection_purgee_et_limitee_dans_le_temps():
    js = (RACINE / 'static/js/fenamo.js').read_text(encoding='utf-8')
    assert 'data-cartes-purger' in js and '30 * 60 * 1000' in js and "fenamo.cartes.t" in js


def _verso(html):
    bloc = html[html.index('data-verso-bloc'):]
    return bloc[:bloc.index('</section>')]


def test_F27_verso_filigrane_sigle_denomination_devise_sans_qr(client, monde):
    client.force_login(monde['comptes']['VN'])
    membres = _membres(monde, 9)
    html = _apercu(client, membres).content.decode()
    verso = _verso(html)
    articles = re.findall(r'<article class="carte-imp carte-imp--verso".*?</article>', verso, re.S)
    assert len(articles) == 9
    for article in articles:
        assert 'aria-label="Verso de la carte de ' in article
        # verso : filigrane <img> (pas de fond CSS, non imprimé), sigle « FENAMO RDC » sans tiret, dénomination, devise
        assert re.search(r'<img class="carte-imp-verso-filigrane" src="[^"]*logo-impression\.webp" width="469" height="469" alt="">', article)
        assert '<p class="carte-imp-verso-sigle">FENAMO RDC</p>' in article
        assert 'Fédération Nationale des Associations des Motocyclistes Taximen de la RDC' in article
        assert '<p class="carte-imp-verso-devise">Unité, Discipline et Progrès</p>' in article
        assert 'Membre ' not in re.sub(r'aria-label="[^"]*"', '', article)  # aucune donnée personnelle hors étiquette d'accessibilité
    for ancien in ('carte-imp-verifier', 'carte-imp-adresse', 'carte-imp-perdue', 'carte-imp-pied', 'fenamordc.cd', 'Vérifier', '<svg', 'carte-imp-qr'):
        assert all(ancien not in article for article in articles)
    assert 'id="verso-cartes"' in html and 'Imprimer aussi le verso' in html


def test_F27_verso_emplacements_libres_restent_blancs(client, monde):
    client.force_login(monde['comptes']['VN'])
    html = _apercu(client, _membres(monde, 3)).content.decode()
    verso = _verso(html)
    assert verso.count('carte-imp--verso"') == 3
    assert verso.count('class="planche-libre">') == 6


def test_F27_css_verso_et_jeton():
    css = (RACINE / 'static/css/app.css').read_text(encoding='utf-8')
    for mort in ('.carte-imp-verifier', '.carte-imp-adresse', '.carte-imp-perdue', '.carte-imp--verso .carte-imp-pied'):
        assert mort not in css
    assert '.carte-imp-verso-filigrane' in css and 'var(--carte-logo-verso)' in css and 'var(--ti-sigle)' in css
    assert 'opacity: .12' in css  # jamais sous 0,08 : lisible en laser monochrome
    assert '--carte-logo-verso: 46mm' in (RACINE / 'static/css/tokens.css').read_text(encoding='utf-8')
    assert (RACINE / 'static/img/logo-impression.webp').exists()


def test_F27_nom_en_majuscules_sur_une_seule_ligne_taille_adaptee():
    """Le nom du recto est en majuscules, sur une ligne : la taille suit le nombre de caractères (--nb-nom), plus de coupe en deux lignes."""
    from django.template.loader import render_to_string
    html = render_to_string('components/_carte_imprimable.html', {'carte': {'nom': 'Élie Mwamba Kasongo', 'numero': 'BU/0000001', 'qualite': '', 'fonction': '', 'antenne': '', 'asbl': '', 'province': ''}})
    assert 'ÉLIE MWAMBA KASONGO' in html and '--nb-nom: 19' in html and 'carte-imp-deux' not in html


def test_F27_sigle_au_recto_et_au_verso_photo_et_qr_alignes_en_haut():
    from django.template.loader import render_to_string
    carte = {'nom': 'Aimé Lokonda', 'numero': 'BU/0000002', 'qualite': '', 'fonction': '', 'antenne': '', 'asbl': '', 'province': ''}
    recto = render_to_string('components/_carte_imprimable.html', {'carte': carte})
    verso = render_to_string('components/_carte_imprimable.html', {'carte': carte, 'verso': True})
    assert 'carte-imp-sigle">FENAMO RDC<' in recto and 'carte-imp-verso-sigle">FENAMO RDC<' in verso
    css = open('static/css/app.css', encoding='utf-8').read()
    assert '.carte-imp-visuels { display: flex; align-items: flex-start;' in css


def test_F27_nom_long_passe_sur_deux_lignes_sans_coupe():
    from django.template.loader import render_to_string
    base = {'numero': 'BU/0000001', 'qualite': '', 'fonction': '', 'antenne': '', 'asbl': '', 'province': ''}
    court = render_to_string('components/_carte_imprimable.html', {'carte': dict(base, nom='A' * 26)})
    long = render_to_string('components/_carte_imprimable.html', {'carte': dict(base, nom='Kapinga Mwamba wa Ntumba Kalala Mbuyi')})
    assert 'carte-imp-nom--long' not in court and 'carte-imp-nom--long' in long
    assert 'KAPINGA MWAMBA WA NTUMBA KALALA MBUYI' in long
    css = open('static/css/app.css', encoding='utf-8').read()
    assert 'clamp(6pt,' in css and 'dd.carte-imp-nom--long { white-space: normal;' in css
