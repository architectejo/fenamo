"""Captcha local du site (S-03, après 20 vérifications par heure et par adresse IP) : aucun service extérieur.

- 6 caractères tirés d'un alphabet sans signes ambigus (ni 0 ni O, ni 1 ni I ni L, ni 5 ni S, ni 8 ni B, ni 6 ni G, ni Z) ;
- l'image est un SVG fabriqué ici, en TRACÉS (jamais en `<text>`) : la réponse n'apparaît donc pas dans le HTML ;
  chaque caractère est incliné, déplacé, et traversé de courbes parasites ;
- la réponse n'est jamais envoyée au navigateur : le jeton signé ne porte que son empreinte (HMAC salé) et un
  identifiant ; il expire en 15 minutes et ne sert qu'une fois (`cache.add` sur l'identifiant).
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import random

from django.conf import settings
from django.core import signing
from django.core.cache import cache
from django.utils.safestring import mark_safe

logger = logging.getLogger(__name__)

ALPHABET = "ACDEFHJKMNPRTUVWXY2347"
LONGUEUR = 6
SEL = "fenamo.verification.captcha"
VALIDITE = 15 * 60

# Polices à traits : chaque lettre est une suite de segments sur une grille de 4 x 6 (y vers le bas)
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


def _empreinte(reponse: str, identifiant: str) -> str:
    cle = f"{settings.SECRET_KEY}|captcha".encode()
    return hmac.new(cle, f"{identifiant}|{reponse}".encode(), hashlib.sha256).hexdigest()


def _normaliser(texte) -> str:
    return "".join(c for c in str(texte or "").upper() if c.isalnum())[: LONGUEUR + 4]


def _svg(reponse: str, hasard: random.Random) -> str:
    largeur, hauteur = 192, 64
    morceaux = [f'<svg class="captcha-image" viewBox="0 0 {largeur} {hauteur}" role="img" aria-labelledby="v-captcha-titre">']
    for _ in range(3):  # courbes parasites derrière les caractères
        y = [hasard.randint(6, hauteur - 6) for _ in range(4)]
        morceaux.append(
            f'<path d="M2,{y[0]} C{hasard.randint(40, 70)},{y[1]} {hasard.randint(90, 130)},{y[2]} {largeur - 2},{y[3]}" '
            f'fill="none" stroke="currentColor" stroke-width="{hasard.choice((1, 1.2, 1.5))}" opacity=".5"/>'
        )
    pas = (largeur - 20) / LONGUEUR
    for i, caractere in enumerate(reponse):
        echelle = hasard.uniform(4.6, 5.8)
        tourne = hasard.uniform(-16, 16)
        x = 10 + i * pas + hasard.uniform(-2, 2)
        y = hasard.uniform(8, 18)
        segments = []
        for trace in GLYPHES[caractere].split(" M"):
            trace = trace if trace.startswith("M") else "M" + trace
            points = []
            for point in trace[1:].replace("L", " ").split():
                px, py = point.split(",")
                points.append(f"{float(px) + hasard.uniform(-.25, .25):.2f},{float(py) + hasard.uniform(-.25, .25):.2f}")
            segments.append("M" + " L".join(points))
        morceaux.append(
            f'<path transform="translate({x:.1f} {y:.1f}) rotate({tourne:.1f} 10 15) scale({echelle:.2f})" d="{" ".join(segments)}" '
            f'fill="none" stroke="currentColor" stroke-width="{hasard.uniform(.42, .55):.2f}" stroke-linecap="round" stroke-linejoin="round"/>'
        )
    morceaux.append("</svg>")
    return "".join(morceaux)


def nouveau() -> dict:
    """Nouvelle épreuve : {"jeton": jeton signé (à remettre au serveur), "image": SVG sûr à insérer tel quel,
    "reponse": la réponse attendue}. `reponse` ne doit JAMAIS être transmise à un gabarit : elle n'existe que pour les tests."""
    hasard = random.SystemRandom()
    reponse = "".join(hasard.choice(ALPHABET) for _ in range(LONGUEUR))
    identifiant = secrets.token_hex(8)
    jeton = signing.dumps({"i": identifiant, "h": _empreinte(reponse, identifiant)}, salt=SEL, compress=False)
    return {"jeton": jeton, "image": mark_safe(_svg(reponse, hasard)), "reponse": reponse}  # SVG fabriqué ici, sans donnée du visiteur


def verifier(jeton: str, saisie: str) -> bool:
    """Vrai si la saisie recopie l'image du jeton. Chaque jeton ne sert qu'une fois, juste ou faux."""
    try:
        contenu = signing.loads(jeton or "", salt=SEL, max_age=VALIDITE)
        identifiant, attendue = str(contenu["i"]), str(contenu["h"])
    except (signing.BadSignature, KeyError, TypeError):
        return False
    if not cache.add(f"captcha:utilise:{identifiant}", 1, VALIDITE):
        logger.info("Captcha : jeton déjà utilisé")
        return False
    return hmac.compare_digest(_empreinte(_normaliser(saisie), identifiant), attendue)
