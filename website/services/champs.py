"""Contrôles communs des formulaires du site (adhésion, paiement) : numéro de téléphone de la RDC, adresse e-mail."""
from __future__ import annotations

import re
from datetime import date

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.utils.translation import gettext as _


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


def libelle_antenne(nom, phrase: bool = False) -> str:
    """« Antenne de Lemba » ; un nom qui commence déjà par « antenne » (insensible à la casse) n'est pas préfixé une seconde fois.
    `phrase=True` : forme au milieu d'une phrase (« l'antenne de Lemba », « l'Antenne de démonstration 1 »)."""
    nom = " ".join(nom.split()) if isinstance(nom, str) else ""
    if not nom:
        return ""
    deja = nom.lower().startswith("antenne")
    if phrase:
        if deja:
            # Abaisse la majuscule seulement pour « Antenne de/du/des/d'… » (nom générique) ;
            # « Antenne Nord », « ANTENNE Sud » restent tels quels (risque de nom propre).
            mots = nom.split(" ", 2)
            if mots[0] == "Antenne" and len(mots) > 1 and (mots[1] in ("de", "du", "des") or mots[1].startswith("d'")):
                nom = "antenne" + nom[len("Antenne"):]
            return _("l'%(nom)s") % {"nom": nom}
        return _("l'antenne de %(nom)s") % {"nom": nom}
    return nom if deja else _("Antenne de %(nom)s") % {"nom": nom}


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


def jour_long(jour, annee: bool = False) -> str:
    """« jeudi 3 décembre » (avec `annee` : « jeudi 3 décembre 2026 »). Les noms viennent des fichiers .po : sans traduction,
    le français (Django ne connaît pas les noms de jours du lingala, du tshiluba ni du kikongo)."""
    if not isinstance(jour, date):
        return ""
    jours = (_("lundi"), _("mardi"), _("mercredi"), _("jeudi"), _("vendredi"), _("samedi"), _("dimanche"))
    mois = (_("janvier"), _("février"), _("mars"), _("avril"), _("mai"), _("juin"), _("juillet"), _("août"),
            _("septembre"), _("octobre"), _("novembre"), _("décembre"))
    texte = f"{jours[jour.weekday()]} {'1er' if jour.day == 1 else jour.day} {mois[jour.month - 1]}"
    return f"{texte} {jour.year}" if annee else texte
