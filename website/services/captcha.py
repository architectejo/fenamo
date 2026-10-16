"""Captcha local du site (S-03, après 20 vérifications par heure et par adresse IP) : aucun service extérieur, aucune
dépendance (le PNG est écrit ici avec `zlib`, sans Pillow).

- 6 caractères tirés d'un alphabet sans signes ambigus ;
- l'épreuve est une IMAGE MATRICIELLE (PNG en niveaux de gris, environ 3 à 5 Ko, incorporée en `data:` : aucune requête
  de plus) : le HTML ne contient ni texte, ni tracé, ni coordonnée. Les caractères sont dessinés avec des traits épais
  (disques posés le long des segments), sommets bruités, inclinés, cisaillés, serrés au point de se toucher, puis
  l'image entière est déformée (ondes horizontale et verticale), traversée de courbes et de fragments parasites de même
  épaisseur, et parsemée de grains. Aucune grille de glyphes n'est lisible dans la sortie ;
- la réponse n'est jamais envoyée au navigateur : le jeton signé ne porte que son empreinte (HMAC salé) et un
  identifiant ; il expire en 3 minutes et ne sert qu'une fois (`cache.add` sur l'identifiant, même si la réponse est fausse) ;
- par adresse IP : trop d'épreuves demandées, ou trop de réponses fausses, bloquent l'adresse un moment (voir `CAPTCHA_*`
  dans les réglages) ;
- accessibilité : l'image porte un texte alternatif générique (jamais la réponse) ; aucune question en texte clair
  (« combien font 2 + 3 ? ») n'est proposée, car un robot la résout aussitôt ; l'alternative est « Autre image » et le
  formulaire de contact de la fédération (voir le gabarit).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import math
import random
import secrets
import struct
import zlib

from django.conf import settings
from django.core import signing
from django.core.cache import cache
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _

from . import limites

logger = logging.getLogger(__name__)

ALPHABET = "ACDEFHJKMNPRTUVWXY2347"
LONGUEUR = 6
SEL = "fenamo.verification.captcha"
VALIDITE = 3 * 60
LARGEUR, HAUTEUR = 192, 64

# Squelette des caractères : suites de segments sur une grille de 4 x 6 (y vers le bas). Ces coordonnées ne sortent
# jamais du serveur : elles servent à dessiner, puis sont déformées avant d'être rastérisées.
GLYPHES = {
    "A": "M0,6 L2,0 L4,6 M1,4 L3,4",
    "C": "M4,1 L3,0 L1,0 L0,1 L0,5 L1,6 L3,6 L4,5",
    "D": "M0,0 L0,6 L2,6 L4,4 L4,2 L2,0 L0,0",
    "E": "M4,0 L0,0 L0,6 L4,6 M0,3 L3,3",
    "F": "M4,0 L0,0 L0,6 M0,3 L3,3",
    "H": "M0,0 L0,6 M4,0 L4,6 M0,3 L4,3",
    "J": "M4,0 L4,5 L3,6 L1,6 L0,5",
    "K": "M0,0 L0,6 M4,0 L0,3 L4,6",
    "M": "M0,6 L0,0 L2,3 L4,0 L4,6",
    "N": "M0,6 L0,0 L4,6 L4,0",
    "P": "M0,6 L0,0 L3,0 L4,1 L4,2 L3,3 L0,3",
    "R": "M0,6 L0,0 L3,0 L4,1 L4,2 L3,3 L0,3 M2,3 L4,6",
    "T": "M0,0 L4,0 M2,0 L2,6",
    "U": "M0,0 L0,5 L1,6 L3,6 L4,5 L4,0",
    "V": "M0,0 L2,6 L4,0",
    "W": "M0,0 L1,6 L2,3 L3,6 L4,0",
    "X": "M0,0 L4,6 M4,0 L0,6",
    "Y": "M0,0 L2,3 L4,0 M2,3 L2,6",
    "2": "M0,1 L1,0 L3,0 L4,1 L4,2 L0,6 L4,6",
    "3": "M0,1 L1,0 L3,0 L4,1 L4,2 L3,3 L1,3 M3,3 L4,4 L4,5 L3,6 L1,6 L0,5",
    "4": "M3,6 L3,0 L0,4 L4,4",
    "7": "M0,0 L4,0 L1,6",
}
assert set(GLYPHES) == set(ALPHABET)


class CaptchaBloque(Exception):
    """L'adresse a trop demandé ou trop raté : `attente` secondes avant un nouvel essai."""

    def __init__(self, attente: int):
        super().__init__(attente)
        self.attente = attente


# ---------- Épreuve ----------

def _empreinte(reponse: str, identifiant: str) -> str:
    cle = f"{settings.SECRET_KEY}|captcha".encode()
    return hmac.new(cle, f"{identifiant}|{reponse}".encode(), hashlib.sha256).hexdigest()


def _normaliser(texte) -> str:
    return "".join(c for c in str(texte or "").upper() if c.isalnum())[: LONGUEUR + 4]


def _segments(caractere: str, hasard: random.Random) -> list[list[tuple[float, float]]]:
    """Polylignes du caractère, sommets bruités."""
    traces = []
    for trace in GLYPHES[caractere].split(" M"):
        points = []
        for point in trace.lstrip("M").replace("L", " ").split():
            px, py = point.split(",")
            points.append((float(px) + hasard.uniform(-.35, .35), float(py) + hasard.uniform(-.35, .35)))
        traces.append(points)
    return traces


def _tampon(tampon: bytearray, cx: float, cy: float, rayon: float, valeur: int) -> None:
    """Pose un disque adouci, en gardant le pixel le plus sombre."""
    x0, x1 = max(0, int(cx - rayon - 1)), min(LARGEUR - 1, int(cx + rayon + 1))
    y0, y1 = max(0, int(cy - rayon - 1)), min(HAUTEUR - 1, int(cy + rayon + 1))
    plein = (rayon - .5) ** 2
    limite = (rayon + .5) ** 2
    encre = 255 - valeur
    for y in range(y0, y1 + 1):
        ligne = y * LARGEUR
        dy2 = (y - cy) ** 2
        for x in range(x0, x1 + 1):
            d2 = (x - cx) ** 2 + dy2
            if d2 >= limite:
                continue
            v = valeur if d2 <= plein else 255 - int(encre * (rayon + .5 - math.sqrt(d2)))
            if v < tampon[ligne + x]:
                tampon[ligne + x] = v


def _trait(tampon: bytearray, points, rayon: float, valeur: int) -> None:
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        pas = max(1, int(math.hypot(bx - ax, by - ay) / 1.1))
        for k in range(pas + 1):
            t = k / pas
            _tampon(tampon, ax + (bx - ax) * t, ay + (by - ay) * t, rayon, valeur)


def _courbe(hasard: random.Random):
    """Courbe de Bézier parasite qui traverse toute l'image."""
    y = [hasard.uniform(6, HAUTEUR - 6) for _ in range(4)]
    p = [(2, y[0]), (hasard.uniform(40, 70), y[1]), (hasard.uniform(110, 150), y[2]), (LARGEUR - 2, y[3])]
    points = []
    for k in range(61):
        t = k / 60
        u = 1 - t
        points.append((
            u ** 3 * p[0][0] + 3 * u * u * t * p[1][0] + 3 * u * t * t * p[2][0] + t ** 3 * p[3][0],
            u ** 3 * p[0][1] + 3 * u * u * t * p[1][1] + 3 * u * t * t * p[2][1] + t ** 3 * p[3][1],
        ))
    return points


def _deformer(tampon: bytearray, hasard: random.Random) -> bytearray:
    """Ondes sur les lignes puis sur les colonnes : les traits ne restent ni droits ni alignés."""
    a1, p1, f1 = hasard.uniform(1.5, 3.2), hasard.uniform(0, 6.28), hasard.uniform(.07, .12)
    sortie = bytearray(b"\xff" * (LARGEUR * HAUTEUR))
    for y in range(HAUTEUR):
        d = int(round(a1 * math.sin(f1 * y * 2 + p1)))
        ligne = tampon[y * LARGEUR:(y + 1) * LARGEUR]
        ligne = (b"\xff" * d + bytes(ligne))[:LARGEUR] if d >= 0 else bytes(ligne)[-d:] + b"\xff" * (-d)
        sortie[y * LARGEUR:(y + 1) * LARGEUR] = ligne
    a2, p2, f2 = hasard.uniform(2.0, 3.6), hasard.uniform(0, 6.28), hasard.uniform(.04, .08)
    final = bytearray(b"\xff" * (LARGEUR * HAUTEUR))
    for x in range(LARGEUR):
        d = int(round(a2 * math.sin(f2 * x * 2 + p2)))
        colonne = bytes(sortie[x::LARGEUR])
        colonne = (b"\xff" * d + colonne)[:HAUTEUR] if d >= 0 else colonne[-d:] + b"\xff" * (-d)
        final[x::LARGEUR] = colonne
    return final


def _grains(tampon: bytearray, hasard: random.Random) -> None:
    for _ in range(260):
        tampon[hasard.randrange(LARGEUR * HAUTEUR)] = hasard.randint(40, 140)
    for _ in range(140):  # trous clairs dans les traits
        i = hasard.randrange(LARGEUR * HAUTEUR)
        if tampon[i] < 128:
            tampon[i] = 255


def _png(tampon: bytearray) -> bytes:
    def bloc(nom: bytes, donnees: bytes) -> bytes:
        corps = nom + donnees
        return struct.pack(">I", len(donnees)) + corps + struct.pack(">I", zlib.crc32(corps) & 0xFFFFFFFF)

    brut = b"".join(b"\x00" + bytes(tampon[y * LARGEUR:(y + 1) * LARGEUR]) for y in range(HAUTEUR))
    return (b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", struct.pack(">IIBBBBB", LARGEUR, HAUTEUR, 8, 0, 0, 0, 0))
            + bloc(b"IDAT", zlib.compress(brut, 9)) + bloc(b"IEND", b""))


def _image(reponse: str, hasard: random.Random) -> bytes:
    tampon = bytearray(b"\xff" * (LARGEUR * HAUTEUR))
    for _ in range(3):  # courbes parasites derrière les caractères
        _trait(tampon, _courbe(hasard), hasard.uniform(.9, 1.4), hasard.randint(70, 120))
    pas = (LARGEUR - 40) / (LONGUEUR - 1)
    for i, caractere in enumerate(reponse):
        echelle_x, echelle_y = hasard.uniform(4.6, 5.8), hasard.uniform(5.2, 6.3)
        angle = math.radians(hasard.uniform(-20, 20))
        cisaille = hasard.uniform(-.35, .35)
        cx, cy = 18 + i * pas + hasard.uniform(-3, 3), HAUTEUR / 2 + hasard.uniform(-5, 5)
        rayon, valeur = hasard.uniform(1.8, 2.4), hasard.randint(10, 60)
        for trace in _segments(caractere, hasard):
            points = []
            for gx, gy in trace:
                x, y = (gx - 2) * echelle_x, (gy - 3) * echelle_y
                x += cisaille * y
                points.append((cx + x * math.cos(angle) - y * math.sin(angle), cy + x * math.sin(angle) + y * math.cos(angle)))
            _trait(tampon, points, rayon, valeur)
    for _ in range(2):  # fragments de faux caractères, aussi épais que les vrais
        faux = _segments(hasard.choice(ALPHABET), hasard)
        trace = hasard.choice(faux)
        fx, fy = hasard.uniform(10, LARGEUR - 30), hasard.uniform(8, HAUTEUR - 30)
        ech = hasard.uniform(3.5, 5.0)
        _trait(tampon, [(fx + x * ech, fy + y * ech) for x, y in trace[: hasard.randint(2, 4)]], hasard.uniform(1.4, 2.0), hasard.randint(40, 90))
    _trait(tampon, _courbe(hasard), hasard.uniform(1.0, 1.3), hasard.randint(40, 80))  # par-dessus, presque aussi sombre
    tampon = _deformer(tampon, hasard)
    _grains(tampon, hasard)
    return _png(tampon)


def _balise(png: bytes) -> str:
    donnees = base64.b64encode(png).decode("ascii")
    alt = _("Image de %(n)s caractères à recopier") % {"n": LONGUEUR}
    return (f'<img class="captcha-image" src="data:image/png;base64,{donnees}" width="{LARGEUR}" height="{HAUTEUR}" '
            f'alt="{alt}" id="v-captcha-image">')


# ---------- Blocage par adresse IP ----------

def _cle_blocage(ip: str) -> str:
    return limites.empreinte(ip, "captcha_bloque")


def attente_blocage(ip: str) -> int | None:
    """Secondes avant la fin du blocage de l'adresse, ou None si elle n'est pas bloquée."""
    jusqu_a = cache.get(_cle_blocage(ip))
    if jusqu_a is None:
        return None
    reste = int(jusqu_a - limites.maintenant())
    return reste if reste > 0 else None


def _bloquer(ip: str, raison: str) -> int:
    duree = settings.CAPTCHA_BLOCAGE
    cache.set(_cle_blocage(ip), limites.maintenant() + duree, duree)
    logger.warning("Captcha : adresse bloquée %s s (%s)", duree, raison)  # jamais l'adresse elle-même
    return duree


def nouveau(ip: str = "") -> dict:
    """Nouvelle épreuve : {"jeton": jeton signé (à remettre au serveur), "image": balise <img> sûre à insérer telle quelle,
    "reponse": la réponse attendue}. `reponse` ne doit JAMAIS être transmise à un gabarit : elle n'existe que pour les tests.

    Lève `CaptchaBloque` si `ip` est bloquée ou vient de dépasser `CAPTCHA_MAX_DEMANDES` épreuves dans `CAPTCHA_FENETRE`."""
    attente = attente_blocage(ip)
    if attente is not None:
        raise CaptchaBloque(attente)
    demandes, _reste = limites.compter(ip, "captcha_demande", settings.CAPTCHA_FENETRE)
    if demandes > settings.CAPTCHA_MAX_DEMANDES:
        raise CaptchaBloque(_bloquer(ip, "trop d'épreuves demandées"))
    hasard = random.SystemRandom()
    reponse = "".join(hasard.choice(ALPHABET) for _ in range(LONGUEUR))
    identifiant = secrets.token_hex(8)
    jeton = signing.dumps({"i": identifiant, "h": _empreinte(reponse, identifiant)}, salt=SEL, compress=False)
    return {"jeton": jeton, "image": mark_safe(_balise(_image(reponse, hasard))), "reponse": reponse}  # balise fabriquée ici


def verifier(jeton: str, saisie: str, ip: str = "") -> bool:
    """Vrai si la saisie recopie l'image du jeton. Chaque jeton ne sert qu'une fois, juste ou faux.

    Une réponse fausse, un jeton rejoué, expiré ou falsifié compte comme un échec de `ip` ; après `CAPTCHA_MAX_ECHECS`
    échecs dans `CAPTCHA_FENETRE`, l'adresse est bloquée (`CaptchaBloque`), même avec une bonne réponse ensuite."""
    attente = attente_blocage(ip)
    if attente is not None:
        raise CaptchaBloque(attente)
    juste = False
    try:
        contenu = signing.loads(jeton or "", salt=SEL, max_age=VALIDITE)
        identifiant, attendue = str(contenu["i"]), str(contenu["h"])
    except (signing.BadSignature, KeyError, TypeError):
        identifiant = attendue = ""
    if identifiant:
        if not cache.add(f"captcha:utilise:{identifiant}", 1, VALIDITE):
            logger.info("Captcha : jeton déjà utilisé")
        else:
            juste = hmac.compare_digest(_empreinte(_normaliser(saisie), identifiant), attendue)
    if not juste:
        echecs, _reste = limites.compter(ip, "captcha_echec", settings.CAPTCHA_FENETRE)
        if echecs >= settings.CAPTCHA_MAX_ECHECS:
            raise CaptchaBloque(_bloquer(ip, "trop de réponses fausses"))
    return juste
