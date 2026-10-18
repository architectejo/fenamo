"""Génère docs/design/maquettes/guide-utilisateur.html à partir de web_app/docs/guide/*.md (prototype du rendu serveur).

Usage, depuis web_app/ : python docs/design/maquettes/generer_maquette_guide.py
Relancer après chaque modification d'un fichier du guide ou de static/guide/img/captures.json. Ne pas intégrer : le rendu réel est
fait par le service coptapp/services/guide.py (systeme-de-design.md, § 8.10), avec un convertisseur Markdown sûr.

Sous-ensemble Markdown du guide (voir docs/guide/LISEZMOI.md) : ###, ####, paragraphes, listes - et 1., **gras**, [texte](#ancre),
conteneurs ::: (attention, astuce, interdit, figure, pour). Tout le texte est échappé avant la mise en forme : aucun HTML ne passe.
Dans la maquette, les blocs « pour » deviennent <div data-pour="…"> et les sections portent data-roles : maquettes-guide.js retire ce
que le rôle simulé ne voit pas (le serveur, lui, ne les émet jamais).
"""
import html
import re
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[3]  # web_app/
SOURCES = RACINE / 'docs' / 'guide'
SORTIE = RACINE / 'docs' / 'design' / 'maquettes' / 'guide-utilisateur.html'
SPRITE = '../../../static/img/icons.svg'
TOUS = 'SU PR VN VP VA AT VI ED'.split()
import json
MANIFESTE = json.loads((SOURCES.parents[1] / 'static' / 'guide' / 'img' / 'captures.json').read_text(encoding='utf-8'))['captures']
IMG = '../../../static/guide/img/'  # depuis docs/design/maquettes ; dans l'application : {% static 'guide/img/…' %}


def ic(nom, classe='ic'):
    return f'<svg class="{classe}" aria-hidden="true" focusable="false"><use href="{SPRITE}#i-{nom}"></use></svg>'


def lire(fichier):
    texte = fichier.read_text(encoding='utf-8')
    m = re.match(r'^---\n(.*?)\n---\n(.*)$', texte, re.S)
    assert m, fichier
    entete = {}
    for ligne in m.group(1).splitlines():
        cle, _, valeur = ligne.partition(':')
        entete[cle.strip()] = valeur.strip()
    roles = TOUS if entete['roles'] == 'tous' else entete['roles'].split()
    assert all(r in TOUS for r in roles), (fichier, roles)
    entete['roles'] = roles
    entete['id'] = re.sub(r'^\d+-', '', fichier.stem)
    return entete, m.group(2)


def typo(t):
    """Espaces insécables du français (texte déjà échappé)."""
    t = re.sub(r' ([:;?!»])', ' \\1', t)
    t = re.sub(r'« ', '« ', t)
    return t


def en_ligne(texte):
    t = html.escape(texte, quote=False)
    t = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', t)
    t = re.sub(r'\[([^\]]+)\]\((#[a-z0-9-]+)\)', r'<a href="\2">\1</a>', t)
    assert '](' not in t, texte  # lien externe ou mal formé : refusé
    return typo(t)


FIGURES = {
    'circuit': (
        '<ol class="circuit" aria-label="Circuit de validation">'
        '<li class="fait">Saisi<span class="quand">par l\'agent</span></li>'
        '<li class="fait">Validé antenne<span class="quand">validateur d\'antenne</span></li>'
        '<li class="courant" aria-current="step">Validé province<span class="quand">validateur provincial</span></li>'
        '<li>Actif<span class="quand">validateur national</span></li></ol>'),
    'etats': (
        '<div class="rangee">'
        '<span class="etat etat--saisi"><span class="etat-pastilles" aria-hidden="true"><i></i><i></i><i></i></span>Saisi</span>'
        '<span class="etat etat--valide_antenne"><span class="etat-pastilles" aria-hidden="true"><i class="plein"></i><i></i><i></i></span>Validé antenne</span>'
        '<span class="etat etat--valide_province"><span class="etat-pastilles" aria-hidden="true"><i class="plein"></i><i class="plein"></i><i></i></span>Validé province</span>'
        '<span class="etat etat--actif"><span class="etat-pastilles" aria-hidden="true"><i class="plein"></i><i class="plein"></i><i class="plein"></i></span>Actif</span>'
        f'<span class="etat etat--renvoye">{ic("undo-2")}Renvoyé</span>'
        '</div>'),
    'barre-basse': (
        '<div class="guide-ecran" role="img" aria-label="Barre du bas : Accueil, Membres, Notifications, Menu ; Menu est repéré">'
        '<div class="guide-ecran-page" aria-hidden="true"><i></i><i></i><i></i><i></i></div>'
        '<div class="guide-ecran-bas" aria-hidden="true">'
        f'<span>{ic("house")}Accueil</span><span>{ic("users")}Membres</span><span>{ic("bell")}Notifications</span>'
        f'<span class="est-montre">{ic("menu")}Menu</span></div></div>'),
    'planche': (
        '<div class="guide-planche" role="img" aria-label="Page A4 : 8 cartes, 2 colonnes et 4 rangées">'
        + '<span></span>' * 8 + '</div>'),
    'piece-cochee': (
        '<ul class="guide-pieces">'
        f'<li class="est-cochee"><span class="guide-case">{ic("check")}</span><span>Statuts et récépissé F92</span><span class="meta">cochée</span></li>'
        '<li class="est-manquante"><span class="guide-case"></span><span>Agrément du ministère des Transports</span><span class="meta">non fournie</span></li>'
        '</ul>'),
}

ENCADRES = {
    'attention': ('alerte alerte--alerte', 'triangle-alert', 'alerte-titre', 'Attention'),
    'astuce': ('alerte alerte--info', 'info', 'alerte-titre', 'Astuce'),
    'interdit': ('guide-interdit', 'ban', 'guide-interdit-titre', 'Ce que vous ne pouvez pas faire avec votre rôle'),
}


def blocs(lignes):
    sortie, i = [], 0
    while i < len(lignes):
        ligne = lignes[i]
        m = re.match(r'^(:{3,})\s*(\w+)\s*(.*)$', ligne)
        if m:
            marque, nom, arg = m.groups()
            j = i + 1
            while lignes[j].strip() != marque:
                j += 1
            interieur = lignes[i + 1:j]
            if nom == 'pour':
                roles = arg.split()
                assert all(r in TOUS for r in roles), arg
                sortie.append(f'<div data-pour="{" ".join(roles)}">{blocs(interieur)}</div>')
            elif nom == 'capture':
                cap = MANIFESTE[arg]
                legendes = [en_ligne(l.strip()) for l in interieur if l.strip()]
                assert len(legendes) == len(cap['pastilles']), (arg, len(legendes), len(cap['pastilles']))
                w, h = cap['largeur'], cap['hauteur']
                r = max(14, round(w / 58))
                pastilles = ''.join(
                    f'<g class="guide-pastille"><circle cx="{p["x"] * w / 100:.0f}" cy="{p["y"] * h / 100:.0f}" r="{r}"/>'
                    f'<text x="{p["x"] * w / 100:.0f}" y="{p["y"] * h / 100:.0f}" font-size="{round(r * 1.25)}">{p["n"]}</text></g>'
                    for p in cap['pastilles'])
                format_ = 'telephone' if w <= 400 else 'ordinateur'
                sortie.append(
                    f'<figure class="guide-capture guide-capture--{format_}"><div class="guide-capture-cadre">'
                    f'<img src="{IMG}{cap["fichier"]}" width="{w}" height="{h}" loading="lazy" decoding="async" alt="{html.escape(cap["alt"])}">'
                    f'<svg class="guide-capture-pastilles" viewBox="0 0 {w} {h}" aria-hidden="true" focusable="false">{pastilles}</svg></div>'
                    f'<figcaption><ol class="guide-legende">' + ''.join(f'<li>{l}</li>' for l in legendes) + '</ol>'
                    f'<a class="guide-capture-agrandir" href="{IMG}{cap["fichier"]}" target="_blank" rel="noopener">Voir l’image en grand</a></figcaption></figure>')
            elif nom == 'figure':
                assert arg in FIGURES, arg
                legende = en_ligne(' '.join(l.strip() for l in interieur if l.strip()))
                sortie.append(f'<figure class="guide-figure">{FIGURES[arg]}<figcaption>{legende}</figcaption></figure>')
            else:
                classe, icone, classe_titre, titre = ENCADRES[nom]
                sortie.append(f'<div class="{classe}" role="note">{ic(icone)}<div><strong class="{classe_titre}">{titre}</strong>'
                              f'{blocs(interieur)}</div></div>')
            i = j + 1
            continue
        if not ligne.strip():
            i += 1
            continue
        if ligne.startswith('#### '):
            sortie.append(f'<h4>{en_ligne(ligne[5:])}</h4>'); i += 1; continue
        if ligne.startswith('### '):
            sortie.append(f'<h3>{en_ligne(ligne[4:])}</h3>'); i += 1; continue
        assert not ligne.startswith('#'), ligne
        if re.match(r'^(- |\d+\. )', ligne):
            ordonnee = not ligne.startswith('- ')
            items, courant = [], None
            while i < len(lignes) and (re.match(r'^(- |\d+\. )', lignes[i]) or (lignes[i].startswith('  ') and courant is not None)):
                l = lignes[i]
                if re.match(r'^(- |\d+\. )', l):
                    courant = [re.sub(r'^(- |\d+\. )', '', l)]
                    items.append(courant)
                else:
                    courant.append(l.strip())
                i += 1
            balise = 'ol class="guide-etapes"' if ordonnee else 'ul'
            fin = 'ol' if ordonnee else 'ul'
            sortie.append(f'<{balise}>' + ''.join(f'<li>{en_ligne(" ".join(it))}</li>' for it in items) + f'</{fin}>')
            continue
        para = []
        while i < len(lignes) and lignes[i].strip() and not re.match(r'^(:{3,}|#|- |\d+\. )', lignes[i]):
            para.append(lignes[i].strip()); i += 1
        sortie.append(f'<p>{en_ligne(" ".join(para))}</p>')
    return ''.join(sortie)


fichiers = sorted(p for p in SOURCES.glob('[0-9][0-9]-*.md'))
entete_role, sections = None, []
for f in fichiers:
    e, corps = lire(f)
    if e.get('place') == 'en-tete':
        entete_role = (e, corps)
    else:
        sections.append((e, corps))

# ---------------------------------------------------------------- menu (miroir de templates/partials/_menu.html + groupe « Aide »)
SAUF_ED = 'SU PR VN VP VA AT VI'
MENU = [
    (None, [('Tableau de bord', 'layout-dashboard', 'tous', False)]),
    ('Dossiers', [('Membres', 'users', SAUF_ED, False), ('Engins', 'motorbike', SAUF_ED, False),
                  ('Associations membres', 'building-2', SAUF_ED, False), ("Demandes d'adhésion", 'inbox', 'SU PR VN VP VA', False)]),
    ('Organisation', [('Utilisateurs', 'user-check', 'SU PR VN VP VA', False)]),
    (None, [("Journal d'activités", 'history', 'SU', False)]),
    ('Communication', [('Communiqués', 'megaphone', 'tous', False), ('Notifications', 'bell', 'tous', False)]),
    ('Site public', [('Contenu du site', 'globe', 'ED SU', False), ('Messages reçus', 'mail', 'ED SU', False),
                     ('Paiement en ligne', 'wallet', 'SU', False)]),
    ('Administration', [('Tarifs des frais', 'list-filter', 'PR SU', False), ('Verrouillage', 'lock-open', 'SU', False)]),
    ('Mon compte', [('Sécurité du compte', 'shield-check', 'tous', False)]),
    ('Aide', [('Guide utilisateur', 'circle-help', 'tous', True)]),
]


def roles_attr(r):
    return ' '.join(TOUS) if r == 'tous' else r


menu = []
for groupe, liens in MENU:
    union = sorted({x for _, _, r, _ in liens for x in roles_attr(r).split()}, key=TOUS.index)
    if groupe:
        menu.append(f'<p class="menu-groupe" data-roles="{" ".join(union)}">{groupe}</p>')
    for libelle, icone, r, courant in liens:
        cur = ' aria-current="page"' if courant else ''
        href = 'guide-utilisateur.html' if courant else '#'
        menu.append(f'<a class="menu-lien" href="{href}" data-roles="{roles_attr(r)}"{cur}>{ic(icone)}<span>{libelle}</span></a>')
menu = ''.join(menu)

# ---------------------------------------------------------------- en-tête, sommaire, sections
taches = ''.join(
    f'<li data-roles="{" ".join(e["roles"])}"><a href="#{e["id"]}">{ic(e["icone"])}<span>{en_ligne(e["titre"])}</span></a></li>'
    for e, _ in sections)
sommaire = ''.join(
    f'<li data-roles="{" ".join(e["roles"])}"><a href="#{e["id"]}">{ic(e["icone"])}<span>{en_ligne(e["titre"])}</span></a></li>'
    for e, _ in sections)
corps_sections = ''.join(
    f'<section class="guide-section" id="{e["id"]}" aria-labelledby="t-{e["id"]}" data-roles="{" ".join(e["roles"])}" '
    f'data-mots="{html.escape(e.get("mots_cles", ""))}"><h2 id="t-{e["id"]}" tabindex="-1">{ic(e["icone"])}<span>{en_ligne(e["titre"])}</span></h2>'
    f'<p class="guide-chapeau">{en_ligne(e["resume"])}</p>{blocs(c.splitlines())}<p class="guide-haut"><a href="#guide-haut">Retour en haut du guide</a></p></section>'
    for e, c in sections)
role_html = blocs(entete_role[1].splitlines())

gabarit = (Path(__file__).parent / 'guide-utilisateur.gabarit.html').read_text(encoding='utf-8')
page = (gabarit.replace('{{MENU}}', menu).replace('{{TACHES}}', taches).replace('{{SOMMAIRE}}', sommaire)
        .replace('{{SECTIONS}}', corps_sections).replace('{{ROLE}}', role_html))
SORTIE.write_text(page, encoding='utf-8')
print(SORTIE, len(page), 'octets,', len(sections), 'sections')
