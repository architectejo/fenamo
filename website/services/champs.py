"""Contrôles communs des formulaires du site (adhésion, paiement) : numéro de téléphone de la RDC, adresse e-mail."""
from __future__ import annotations

import re

from django.core.exceptions import ValidationError
from django.core.validators import validate_email


def telephone_rdc(brut) -> str | None:
    """9 chiffres du numéro mobile (sans l'indicatif), ou None. Accepte « 812 345 678 », « +243 812 345 678 », « 0812345678 »."""
    if not isinstance(brut, str) or len(brut) > 30:
        return None
    chiffres = re.sub(r"[ .\-()]", "", brut)
    if chiffres.startswith("+243"):
        chiffres = chiffres[4:]
    elif chiffres.startswith("00243"):
        chiffres = chiffres[5:]
    elif chiffres.startswith("243") and len(chiffres) == 12:
        chiffres = chiffres[3:]
    elif chiffres.startswith("0") and len(chiffres) == 10:
        chiffres = chiffres[1:]
    return chiffres if re.fullmatch(r"\d{9}", chiffres) else None


def telephone_affiche(neuf_chiffres: str) -> str:
    """812345678 -> « 812 345 678 »."""
    return " ".join((neuf_chiffres[:3], neuf_chiffres[3:6], neuf_chiffres[6:])) if len(neuf_chiffres) == 9 else neuf_chiffres


def mail_valide(brut, maxi: int = 100) -> bool:
    if not isinstance(brut, str) or not brut or len(brut) > maxi:
        return False
    try:
        validate_email(brut)
    except ValidationError:
        return False
    return True


def texte(brut, maxi: int | None = None) -> str:
    """Texte saisi : chaîne sans espace aux extrémités (jamais un objet ou une liste)."""
    valeur = brut.strip() if isinstance(brut, str) else ""
    return valeur[:maxi] if maxi else valeur
