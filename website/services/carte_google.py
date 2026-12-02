"""Carte Google Maps de la page Contact (S-19) : validation du code collé dans l'administration, puis rendu par le site.

Le HTML saisi n'est JAMAIS affiché tel quel. Un code contenant autre chose qu'un unique `<iframe>` (script, second
cadre, autre balise, attribut d'événement `on…=`) est REFUSÉ. Sinon on n'en retient que l'attribut `src` (ou l'adresse
seule, si l'administrateur ne colle que l'adresse) ; les attributs `width`, `height`, `style`… sont ignorés. Cette adresse n'est acceptée que si elle commence par
`https://www.google.com/maps/embed` (liste blanche d'hôte). La balise `<iframe>` affichée est fabriquée ici, avec des
attributs fixes.
"""
from __future__ import annotations

from html.parser import HTMLParser
from urllib.parse import quote, urlsplit, urlunsplit

from django.core.exceptions import ValidationError
from django.utils.html import format_html
from django.utils.translation import gettext as _

HOTE_AUTORISE = "www.google.com"
PREFIXE_CHEMIN = "/maps/embed"
LONGUEUR_MAX = 2000


class _ChercheIframe(HTMLParser):
    """Lit le code collé sans jamais l'exécuter ni le republier : retient seulement le `src` du premier iframe."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.src: str | None = None
        self.iframes = 0
        self.suspect = False

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "iframe" or any((nom or "").lower().startswith("on") for nom, _v in attrs):
            self.suspect = True
            return
        self.iframes += 1
        if self.iframes > 1:
            self.suspect = True
        elif self.src is None:
            self.src = dict(attrs).get("src")


def extraire_src(saisie: str) -> str:
    """Adresse contenue dans le code collé : l'attribut src du premier iframe, ou la saisie elle-même si elle ne contient aucune balise."""
    brut = (saisie or "").strip()
    if not brut:
        return ""
    if "<" not in brut:
        return brut
    analyseur = _ChercheIframe()
    try:
        analyseur.feed(brut)
        analyseur.close()
    except Exception as exc:  # HTMLParser tolère presque tout ; on refuse le reste proprement
        raise ValidationError(_("Le code collé est illisible. Copiez le code « Intégrer une carte » de Google Maps, ou son adresse seule.")) from exc
    if analyseur.suspect:
        raise ValidationError(_("Le code collé contient autre chose qu'une carte Google Maps (script, second cadre…) : collez seulement le code d'intégration."))
    if not analyseur.src:
        raise ValidationError(_("Aucune balise <iframe> avec un attribut src n'a été trouvée dans le code collé."))
    return analyseur.src.strip()


def valider_src(src: str) -> str:
    """Rend l'adresse nettoyée si elle est une adresse d'intégration Google Maps, sinon lève ValidationError."""
    if not src or len(src) > LONGUEUR_MAX or any(c <= " " or c == "\x7f" for c in src):
        raise ValidationError(_("L'adresse de la carte est vide, trop longue ou contient des espaces."))
    try:
        morceaux = urlsplit(src)
        port = morceaux.port
    except ValueError as exc:
        raise ValidationError(_("L'adresse de la carte n'est pas valide.")) from exc
    if (
        morceaux.scheme != "https"
        or (morceaux.hostname or "").lower() != HOTE_AUTORISE
        or morceaux.username is not None
        or morceaux.password is not None
        or port not in (None, 443)
        or not (morceaux.path == PREFIXE_CHEMIN or morceaux.path.startswith(PREFIXE_CHEMIN + "/"))
    ):
        raise ValidationError(
            _("Seule une carte Google Maps est acceptée : l'adresse doit commencer par https://www.google.com/maps/embed (Google Maps > Partager > Intégrer une carte).")
        )
    return urlunsplit(("https", HOTE_AUTORISE, morceaux.path, morceaux.query, ""))


def nettoyer(saisie: str) -> str:
    """Code collé -> adresse d'intégration autorisée (chaîne vide si rien n'est saisi). Lève ValidationError sinon."""
    src = extraire_src(saisie)
    return valider_src(src) if src else ""


def src_ou_vide(saisie: str) -> str:
    """Comme `nettoyer`, mais rend une chaîne vide au lieu de lever (affichage : une valeur déjà en base reste revalidée)."""
    try:
        return nettoyer(saisie)
    except ValidationError:
        return ""


def lien_google_maps(lieu: str) -> str:
    """Lien « Ouvrir dans Google Maps » vers une recherche du lieu (aucun script, ouvert seulement par un clic)."""
    return "https://www.google.com/maps/search/?api=1&query=" + quote(lieu)


def balise_iframe(src: str, titre: str):
    """Balise <iframe> fabriquée par le site : attributs fixes, aucune largeur ni hauteur en pixels venues de la saisie."""
    return format_html(
        '<iframe class="carte-iframe" src="{}" title="{}" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" '
        'sandbox="allow-scripts allow-same-origin"></iframe>',
        valider_src(src),
        titre,
    )
