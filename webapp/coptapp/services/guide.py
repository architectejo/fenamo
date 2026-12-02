"""Guide utilisateur selon le rôle (instructions.md ligne 24 ; docs/design/systeme-de-design.md § 8.10).

Sources : ``docs/guide/NN-identifiant.md`` (``settings.GUIDE_DIR``) ; captures et ``captures.json`` dans ``static/guide/img/``. Un fichier = une section ; l'en-tête
(front matter) dit quels rôles la voient ; ``00-votre-role.md`` (``place: en-tete``) alimente « Votre rôle ».

RÔLE DU GUIDE (``role_du_guide``) : rôle de la nomination active (``droits.role_de``) ou SU. Un compte SANS nomination (droits hérités ou
propre fiche) a le rôle '' : il reçoit seulement les sections ``roles: tous`` et aucun bloc ``:::: pour X`` (jamais d'un autre rôle par
défaut). Un rôle hérité n'est donc pas deviné : on ne montre pas à un compte ce que son rôle n'autorise pas.

FILTRAGE : les sections dont ``roles`` ne contient pas le rôle sont écartées ; les blocs ``:::: pour X`` des autres rôles sont retirés du
TEXTE avant la conversion (rien n'est converti puis masqué : le navigateur ne reçoit jamais le texte d'un autre rôle).

CONVERSION : markdown-it-py avec ``html=False`` (tout HTML écrit dans un .md est échappé) et mdit-py-plugins (conteneurs). Les liens ne
peuvent viser qu'une section visible (``#identifiant``), sinon ils sont rendus comme du texte ; les images ne peuvent venir que de
``img/*.webp``. Le HTML d'une section n'est marqué sûr (``mark_safe``) qu'après cette conversion, et toute valeur venant de
``captures.json`` est échappée.

CACHE : sources lues une fois, conversion mémorisée par rôle ; en DEBUG, une modification d'un fichier source invalide le cache.
"""
import json
import logging
import re
import threading
import unicodedata
from html import escape
from pathlib import Path

from django.conf import settings
from markdown_it.token import Token
from django.template import TemplateDoesNotExist
from django.template.loader import get_template
from django.templatetags.static import static
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _

from compte import roles

logger = logging.getLogger('coptapp.guide')
ROLES_CONNUS = frozenset(roles.ROLES)
FIGURES_CONNUES = ('circuit', 'etats', 'barre-basse', 'planche', 'piece-cochee')
ENCADRES = {
    'attention': ('alerte alerte--alerte', 'triangle-alert', 'alerte-titre', 'Attention'),
    'astuce': ('alerte alerte--info', 'info', 'alerte-titre', 'Astuce'),
    'interdit': ('guide-interdit', 'ban', 'guide-interdit-titre', 'Ce que vous ne pouvez pas faire avec votre rôle'),
}
RE_MARQUE = re.compile(r'^(:{3,})\s*(\S.*?)?\s*$')
RE_MARQUE_INDENTEE = re.compile(r'^[ \t]+:{3,}')  # marque décalée (liste, citation) : le filtre ne la voit pas, donc refusée
RE_FICHIER_CAPTURE = re.compile(r'[a-z0-9][a-z0-9_-]*\.webp')
RE_ENTETE = re.compile(r'^---\n(.*?)\n---\n(.*)$', re.S)
RE_NOM_FICHIER = re.compile(r'^(\d\d)-([a-z0-9-]+)\.md$')
RE_ANCRE = re.compile(r'#[a-z0-9-]+')
RE_IMAGE = re.compile(r'img/([a-z0-9-]+\.webp)')
CHAMPS_OBLIGATOIRES = ('titre', 'resume', 'roles', 'icone')


class GuideErreur(Exception):
    """Source du guide incorrecte (en-tête, rôle, capture ou figure inconnue, légendes, titre interdit) : jamais ignorée."""


# ---------------------------------------------------------------- lecture des sources

def dossier_guide():
    return Path(getattr(settings, 'GUIDE_DIR', None) or Path(settings.BASE_DIR) / 'docs' / 'guide')


def dossier_images():
    """Captures du guide (WebP et captures.json) : static/guide/img/, ou ``GUIDE_DIR/img`` quand GUIDE_DIR est redéfini (tests)."""
    if getattr(settings, 'GUIDE_DIR', None) and Path(settings.GUIDE_DIR) != Path(settings.BASE_DIR) / 'docs' / 'guide':
        return Path(settings.GUIDE_DIR) / 'img'
    return Path(settings.GUIDE_IMG_DIR)


def _fichiers():
    return sorted(p for p in dossier_guide().glob('[0-9][0-9]-*.md'))


def _signature():
    dossier = dossier_guide()
    fichiers = [*_fichiers(), dossier_images() / 'captures.json']
    return tuple((p.name, p.stat().st_mtime_ns) for p in fichiers if p.exists())


def _lire(fichier):
    texte = fichier.read_text(encoding='utf-8').replace('\r\n', '\n')
    m = RE_ENTETE.match(texte)
    if not m:
        raise GuideErreur(f"{fichier.name} : en-tête (---) manquant")
    entete = {}
    for ligne in m.group(1).split('\n'):
        if ligne.strip():
            cle, _sep, valeur = ligne.partition(':')
            entete[cle.strip()] = valeur.strip()
    manque = [c for c in CHAMPS_OBLIGATOIRES if not entete.get(c)]
    if manque:
        raise GuideErreur(f"{fichier.name} : champs manquants {manque}")
    if entete['roles'] == 'tous':
        codes = ROLES_CONNUS
    else:
        codes = frozenset(entete['roles'].split())
        inconnus = codes - ROLES_CONNUS
        if inconnus or not codes:
            raise GuideErreur(f"{fichier.name} : rôles inconnus {sorted(inconnus)}")
    nom = RE_NOM_FICHIER.match(fichier.name)
    if not nom:
        raise GuideErreur(f"{fichier.name} : nom attendu NN-identifiant.md")
    return {'id': nom.group(2), 'titre': entete['titre'], 'resume': entete['resume'], 'roles': codes, 'tous': entete['roles'] == 'tous', 'icone': entete['icone'],
            'mots_cles': entete.get('mots_cles', ''), 'en_tete': entete.get('place') == 'en-tete', 'corps': m.group(2)}


def _captures(dossier):
    chemin = dossier_images() / 'captures.json'
    try:
        return json.loads(chemin.read_text(encoding='utf-8'))['captures']
    except (OSError, ValueError, KeyError) as exc:
        raise GuideErreur(f"captures.json illisible : {exc}") from exc


# ---------------------------------------------------------------- filtre par rôle (avant la conversion)

def filtrer_blocs_par_role(corps, role, nom='?'):
    """Retire du texte les blocs ``:::: pour X Y`` dont `role` n'est pas dans la liste (les autres sont dépliés, sans leurs lignes de
    marque). Les autres conteneurs (``::: attention``…) sont gardés tels quels. Marques de 3 deux-points ou plus, fermées par le même
    nombre ; une marque non fermée, un rôle inconnu ou un conteneur inconnu sont des erreurs."""
    pile = []  # (nombre de deux-points, bloc 'pour' ?, visible ?)
    sortie = []
    for ligne in corps.split('\n'):
        if RE_MARQUE_INDENTEE.match(ligne):  # échec fermé : un bloc d'un autre rôle ne doit jamais passer inaperçu
            raise GuideErreur(f"{nom} : marque ':::' indentée interdite ({ligne.strip()!r}) : écrivez-la au début de la ligne")
        m = RE_MARQUE.match(ligne)
        if m:
            n, info = len(m.group(1)), m.group(2)
            if info is None:  # fermeture
                if not pile or pile[-1][0] != n:
                    raise GuideErreur(f"{nom} : fermeture ':::' inattendue ({ligne!r})")
                _n, pour, visible = pile.pop()
                if not pour and all(p[2] for p in pile) and visible:
                    sortie.append(ligne)
                continue
            mot, _sep, reste = info.partition(' ')
            if mot == 'pour':
                codes = reste.split()
                if not codes or set(codes) - ROLES_CONNUS:
                    raise GuideErreur(f"{nom} : bloc « pour » avec rôle inconnu ({ligne!r})")
                pile.append((n, True, role in codes))
                continue
            if mot not in ENCADRES and mot not in ('capture', 'figure'):
                raise GuideErreur(f"{nom} : bloc inconnu ({ligne!r})")
            pile.append((n, False, True))
        if all(p[2] for p in pile):
            sortie.append(ligne)
    if pile:
        raise GuideErreur(f"{nom} : bloc non fermé")
    return '\n'.join(sortie)


# ---------------------------------------------------------------- conversion Markdown

def _slug(texte):
    ascii_ = unicodedata.normalize('NFKD', texte).encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9]+', '-', ascii_.lower()).strip('-') or 'partie'


def _icone(nom, classe='ic'):
    return (f'<svg class="{escape(classe)}" aria-hidden="true" focusable="false"><use href="{escape(static("img/icons.svg"))}'
            f'#i-{escape(nom)}"></use></svg>')


def _rendu_encadre(nom):
    classe, icone, classe_titre, titre = ENCADRES[nom]

    def rendu(self, tokens, idx, options, env):
        if tokens[idx].nesting == 1:
            return (f'<div class="{classe}" role="note">{_icone(icone)}<div><strong class="{classe_titre}">{escape(_(titre))}'
                    '</strong>\n')
        return '</div></div>\n'
    return rendu


def _lien_valide(href, env):
    return bool(href) and RE_ANCRE.fullmatch(href) is not None and href[1:] in env['ids_visibles']


def _traiter_en_ligne(enfants, env):
    lien_masque = False
    for t in enfants:
        if t.type == 'link_open':
            if not _lien_valide(t.attrGet('href'), env):
                t.hidden, lien_masque = True, True
        elif t.type == 'link_close' and lien_masque:
            t.hidden, lien_masque = True, False
        elif t.type == 'image':
            m = RE_IMAGE.fullmatch(t.attrGet('src') or '')
            if m:
                t.attrSet('src', static(f'guide/img/{m.group(1)}'))
                t.attrSet('loading', 'lazy')
            else:  # image extérieure ou chemin inattendu : seul le texte alternatif reste
                t.type, t.children = 'text', None


def _legendes_et_nom(tokens, debut, fin):
    lignes = []
    for t in tokens[debut + 1:fin]:
        if t.type == 'inline':
            lignes += [x.strip() for x in t.content.split('\n') if x.strip()]
    return lignes


def _regle_guide(state):
    """Règle de cœur ajoutée après ``inline`` : titres, étapes, liens, images, captures et figures."""
    env, tokens, sortie, i = state.env, state.tokens, [], 0
    while i < len(tokens):
        t = tokens[i]
        if t.type == 'heading_open':
            niveau = int(t.tag[1:])
            if niveau not in (3, 4):
                raise GuideErreur(f"{env['fichier']} : titre de niveau {niveau} interdit dans le corps (### et #### seulement)")
            base = f"{env['section']}-{_slug(tokens[i + 1].content)}"
            compte = env['ancres'].get(base, 0)
            env['ancres'][base] = compte + 1
            t.attrSet('id', base if not compte else f'{base}-{compte + 1}')
        elif t.type == 'ordered_list_open':
            t.attrSet('class', 'guide-etapes')
        elif t.type in ('container_capture_open', 'container_figure_open'):
            genre = 'capture' if t.type == 'container_capture_open' else 'figure'
            j = i + 1
            while tokens[j].type != f'container_{genre}_close':
                j += 1
            argument = t.info.strip().partition(' ')[2].strip()
            nouveau = Token(f'guide_{genre}', '', 0)
            nouveau.block = True
            nouveau.meta = {'argument': argument, 'lignes': _legendes_et_nom(tokens, i, j)}
            sortie.append(nouveau)
            i = j + 1
            continue
        elif t.type == 'inline' and t.children:
            _traiter_en_ligne(t.children, env)
        sortie.append(t)
        i += 1
    state.tokens[:] = sortie


def _en_ligne(texte, env):
    """HTML d'une légende : même politique que le corps (liens limités aux sections visibles, images limitées à img/*.webp), jamais de
    HTML brut. Le convertisseur est appelé AVEC `env` : sans lui, les règles propres au guide ne s'appliquent pas."""
    md = env['md']
    jetons = md.parseInline(texte, env)
    for jeton in jetons:
        if jeton.children:
            _traiter_en_ligne(jeton.children, env)
    return ''.join(md.renderer.render([jeton], md.options, env) for jeton in jetons)


def _rendre_capture(self, tokens, idx, options, env):
    meta = tokens[idx].meta
    cap = env['captures'].get(meta['argument'])
    if cap is None:
        raise GuideErreur(f"{env['fichier']} : capture inconnue « {meta['argument']} »")
    pastilles, legendes = cap['pastilles'], meta['lignes']
    if len(legendes) != len(pastilles):
        raise GuideErreur(f"{env['fichier']} : capture « {meta['argument']} » : {len(legendes)} légende(s) pour "
                          f"{len(pastilles)} pastille(s)")
    fichier = str(cap.get('fichier', ''))
    if not RE_FICHIER_CAPTURE.fullmatch(fichier):
        raise GuideErreur(f"{env['fichier']} : capture « {meta['argument']} » : nom de fichier invalide (nom simple *.webp attendu)")
    w, h = int(cap['largeur']), int(cap['hauteur'])
    rayon = max(14, round(w / 58))
    src = static(f"guide/img/{fichier}")
    detail, svg = [], []
    for p, legende in zip(pastilles, legendes):
        cx, cy = round(float(p['x']) * w / 100), round(float(p['y']) * h / 100)
        detail.append({'n': int(p['n']), 'x': float(p['x']), 'y': float(p['y']), 'cx': cx, 'cy': cy, 'rayon': rayon,
                       'legende': legende})
        svg.append(f'<g class="guide-pastille"><circle cx="{cx}" cy="{cy}" r="{rayon}"/>'
                   f'<text x="{cx}" y="{cy}" font-size="{round(rayon * 1.25)}">{int(p["n"])}</text></g>')
    env['images'].append({'id': meta['argument'], 'src': src, 'alt': cap['alt'], 'largeur': w, 'hauteur': h, 'pastilles': detail})
    format_ = 'telephone' if w <= 400 else 'ordinateur'
    items = ''.join(f'<li>{_en_ligne(legende, env)}</li>' for legende in legendes)
    return (f'<figure class="guide-capture guide-capture--{format_}"><div class="guide-capture-cadre">'
            f'<img src="{escape(src)}" width="{w}" height="{h}" loading="lazy" decoding="async" alt="{escape(cap["alt"])}">'
            f'<svg class="guide-capture-pastilles" viewBox="0 0 {w} {h}" aria-hidden="true" focusable="false">{"".join(svg)}</svg>'
            f'</div><figcaption><ol class="guide-legende">{items}</ol>'
            f'<a class="guide-capture-agrandir" href="{escape(src)}" target="_blank" rel="noopener">'
            f'{escape(_("Voir l’image en grand"))}</a></figcaption></figure>\n')


def _rendre_figure(self, tokens, idx, options, env):
    meta = tokens[idx].meta
    nom = meta['argument']
    if nom not in FIGURES_CONNUES:
        raise GuideErreur(f"{env['fichier']} : figure inconnue « {nom} »")
    try:
        interieur = get_template(f'guide/figures/_{nom}.html').render({})
    except TemplateDoesNotExist as exc:
        logger.error("guide : gabarit de figure absent (%s)", nom)
        raise GuideErreur(f"{env['fichier']} : gabarit de la figure « {nom} » absent (guide/figures/_{nom}.html)") from exc
    legende = _en_ligne(' '.join(meta['lignes']), env)
    return (f'<figure class="guide-figure" data-figure="{escape(nom)}">{interieur}<figcaption>{legende}</figcaption></figure>\n')


def creer_convertisseur():
    """Convertisseur markdown-it-py : ``html=False``, pas de linkify, conteneurs, règle propre au guide."""
    from markdown_it import MarkdownIt
    from mdit_py_plugins.container import container_plugin
    md = MarkdownIt('commonmark', {'html': False, 'linkify': False, 'typographer': False})
    for nom in ENCADRES:
        md.use(container_plugin, nom, render=_rendu_encadre(nom))
    for nom in ('capture', 'figure'):
        md.use(container_plugin, nom, render=lambda *a: '')
    md.core.ruler.push('guide', _regle_guide)
    md.add_render_rule('guide_capture', _rendre_capture)
    md.add_render_rule('guide_figure', _rendre_figure)
    return md


def convertir(md, corps, env):
    """Convertit `corps` (déjà filtré par rôle) ; renvoie du HTML marqué sûr seulement APRÈS une conversion ``html=False``."""
    if md.options.get('html'):
        raise GuideErreur("html=True interdit : le Markdown du guide ne rend jamais de HTML brut")
    env['md'] = md
    return mark_safe(md.render(corps, env))


# ---------------------------------------------------------------- guide d'un rôle (avec cache)

_verrou = threading.Lock()
_etat = {'signature': None, 'sources': None, 'captures': None, 'par_role': {}, 'md': None}


def vider_cache():
    with _verrou:
        _etat.update(signature=None, sources=None, captures=None, par_role={}, md=None)


def _sources():
    """(sources, captures, convertisseur) lus une fois ; en DEBUG, relus si un fichier a changé."""
    with _verrou:
        signature = _signature() if settings.DEBUG else None
        if _etat['sources'] is None or (settings.DEBUG and signature != _etat['signature']):
            dossier = dossier_guide()
            sources = [_lire(f) for f in _fichiers()]
            if not sources:
                raise GuideErreur(f"aucune section dans {dossier}")
            _etat.update(signature=signature, sources=sources, captures=_captures(dossier), par_role={}, md=creer_convertisseur())
        return _etat['sources'], _etat['captures'], _etat['md']


def _construire(role):
    sources, captures, md = _sources()
    visibles = [s for s in sources if not s['en_tete'] and (s['tous'] or role in s['roles'])]
    ids = {s['id'] for s in visibles}
    resultat = {'votre_role': None, 'sections': [], 'sommaire': []}
    for s in [x for x in sources if x['en_tete'] and (x['tous'] or role in x['roles'])] + visibles:
        env = {'fichier': f"{s['id']}.md", 'section': s['id'], 'ancres': {}, 'ids_visibles': ids, 'captures': captures, 'images': []}
        corps = filtrer_blocs_par_role(s['corps'], role, env['fichier'])
        html = convertir(md, corps, env)
        fiche = {'id': s['id'], 'titre': s['titre'], 'resume': s['resume'], 'icone': s['icone'], 'mots_cles': s['mots_cles'],
                 'html': html, 'images': env['images']}
        if s['en_tete']:
            resultat['votre_role'] = fiche
        else:
            resultat['sections'].append(fiche)
            resultat['sommaire'].append({'id': s['id'], 'titre': s['titre'], 'resume': s['resume'], 'icone': s['icone']})
    return resultat


def role_du_guide(user):
    """Code du rôle servant à filtrer le guide : rôle de la nomination active, SU, ou '' (compte sans nomination)."""
    from compte.services.droits import profil_de
    profil = profil_de(user)
    return profil.role if profil.mode in ('su', 'nomination') else ''


def guide_pour(user):
    """Contexte du guide pour `user` : ``role_code``, ``role_libelle``, ``perimetre``, ``sections``, ``sommaire`` (+ ``votre_role``,
    le bloc d'en-tête du rôle ou None). Conversion mémorisée par rôle."""
    from compte.services.perimetre import role_et_perimetre
    role = role_du_guide(user)
    _sources()
    with _verrou:
        guide = _etat['par_role'].get(role)
    if guide is None:
        guide = _construire(role)
        with _verrou:
            _etat['par_role'][role] = guide
    libelle, lieu = role_et_perimetre(user)
    return {'role_code': role, 'role_libelle': str(libelle), 'perimetre': str(lieu), 'sections': guide['sections'],
            'sommaire': guide['sommaire'], 'votre_role': guide['votre_role']}
