"""Identifiant de membre (F-20, décision du 2026-11-29) : ``<code officiel de la coordination>/<7 chiffres>``, ex. ``KN-E/0000123``.

- compteur propre à chaque coordination (``Province.compteur_membres``), incrémenté SOUS VERROU (``select_for_update`` sur la ligne
  de la coordination) : jamais de doublon ;
- attribué UNE FOIS pour toutes : un membre qui a déjà un identifiant le garde, même s'il change de coordination ;
- un membre sans coordination codifiée (pas de coordination, ou coordination sans code officiel) n'en reçoit pas : il le reçoit dès
  son rattachement à une coordination codifiée (``Membre.save``) ou par la commande ``attribuer_identifiants_membres`` ;
- l'ancien identifiant ``MBR`` + 7 chiffres (``Membre.identifiant_mbr``) reste enregistré et accepté en recherche.
"""
import re

from django.db import models, transaction
from django.db.models import Q

CHIFFRES = 7
_RE_NOUVEAU = re.compile(r'^([A-Z0-9-]{1,5})/(\d{1,%d})$' % CHIFFRES)
_RE_MBR = re.compile(r'^MBR\d{%d}$' % CHIFFRES)
# Saisie tolérante : code officiel (1 à 3 lettres, avec « -E » ou « -O » pour Kinshasa) suivi, après « / », « - » ou rien (les espaces sont
# déjà retirés), de 1 à 7 chiffres. Le texte DOIT commencer par une lettre : un numéro d'engin (``001KN-E``, chiffres puis code) ne passe pas.
_RE_TOLERANT = re.compile(r'^(?P<code>[A-Z]{1,3}(?:-[A-Z])?)[/-]?(?P<numero>\d{1,%d})$' % CHIFFRES)
# Code (1 à 3 lettres), séparé par espace(s) et/ou tiret d'UNE lettre de sous-code elle-même suivie (après « / », « - » ou espaces) d'un chiffre.
_RE_SOUS_CODE = re.compile(r'^([A-Z]{1,3})[\s-]+([A-Z])(?=[\s/-]*\d)')


def normaliser_identifiant(saisie):
    """Forme canonique d'un identifiant saisi, ou None s'il n'a pas l'allure d'un identifiant.

    ``kn-e / 123`` donne ``KN-E/0000123`` ; ``mbr0000012`` et ``MBR67`` donnent ``MBR0000012`` et ``MBR0000067`` ; ``bu19``, ``BU 19``,
    ``bu-0000019`` et ``BU0000019`` donnent ``BU/0000019``. Un numéro d'engin (``001KN-E``) ou plus de 7 chiffres : None.
    Ne dit pas si le membre existe."""
    texte = str(saisie or '').upper()
    # « kn e 19 », « kn - e/19 » : espace ou tiret entre le code et la lettre de sous-code, à rétablir avant le retrait des espaces
    texte = _RE_SOUS_CODE.sub(r'\1-\2', texte.strip())
    texte = re.sub(r'\s+', '', texte)
    if _RE_MBR.match(texte):
        return texte
    trouve = _RE_NOUVEAU.match(texte)
    if trouve:
        return f'{trouve.group(1)}/{int(trouve.group(2)):0{CHIFFRES}d}'
    trouve = _RE_TOLERANT.match(texte)
    if trouve:
        numero = int(trouve.group('numero'))
        if trouve.group('code') == 'MBR':
            return f'MBR{numero:0{CHIFFRES}d}'
        return f"{trouve.group('code')}/{numero:0{CHIFFRES}d}"
    return None


def filtre_identifiant(saisie, prefixe=''):
    """Q qui retrouve un membre par un identifiant saisi (nouveau format ou ancien MBR). Texte partiel accepté (``icontains``) sur les
    deux colonnes ; un identifiant complet reconnu est aussi cherché sous sa forme normalisée. `prefixe` : chemin vers le membre
    (``'proprietaire__'`` pour les engins)."""
    saisie = (saisie or '').strip()
    if not saisie:
        return Q(pk__in=[])
    q = Q(**{f'{prefixe}identifiant__icontains': saisie}) | Q(**{f'{prefixe}identifiant_mbr__icontains': saisie})
    normalise = normaliser_identifiant(saisie)
    if normalise and normalise != saisie.upper():
        q |= Q(**{f'{prefixe}identifiant': normalise}) | Q(**{f'{prefixe}identifiant_mbr': normalise})
    return q


def coordination_du_membre(membre):
    """Coordination du membre : celle de son antenne si elle en a une, sinon sa coordination directe (``province``). None sinon."""
    if membre.antenne_id and membre.antenne.coordination_id:
        return membre.antenne.coordination
    return membre.province if membre.province_id else None


def code_de_coordination(coordination):
    """Code officiel (annexe C) de la coordination, ou None : l'ancien sigle ne sert PAS à construire un identifiant."""
    if coordination is None:
        return None
    return (coordination.code or '').strip() or None


def attribuer_identifiant(membre):
    """Attribue son identifiant à `membre` s'il n'en a pas et s'il a une coordination codifiée. Retourne l'identifiant (existant ou
    nouveau) ou None (aucune coordination codifiée). Atomique : la ligne de la coordination est verrouillée pendant le calcul."""
    from coptapp.models import Membre, Province
    if membre.identifiant:
        return membre.identifiant
    coordination = coordination_du_membre(membre)
    if code_de_coordination(coordination) is None:
        return None
    base = membre._state.db
    with transaction.atomic(using=base):
        verrouillee = Province.objects.using(base).select_for_update().get(pk=coordination.pk)
        code = code_de_coordination(verrouillee)
        if code is None:
            return None
        membres = models.QuerySet(model=Membre, using=base)
        # Ligne du membre verrouillée : lecture du dernier état validé même sous MySQL REPEATABLE READ (pas d'instantané périmé)
        deja = membres.select_for_update().filter(pk=membre.pk).values_list('identifiant', flat=True).first()
        if deja:  # attribué entre-temps par une autre requête
            membre.identifiant = deja
            return deja
        numero = verrouillee.compteur_membres
        while True:
            numero += 1
            identifiant = f'{code}/{numero:0{CHIFFRES}d}'
            if not membres.filter(identifiant=identifiant).exists():
                break
        # Filet de sécurité : l'écriture n'a lieu que si l'identifiant est encore vide ; sinon on garde celui d'une autre requête
        if membres.filter(pk=membre.pk, identifiant__isnull=True).update(identifiant=identifiant) != 1:
            membre.identifiant = membres.filter(pk=membre.pk).values_list('identifiant', flat=True).first()
            return membre.identifiant
        models.QuerySet(model=Province, using=base).filter(pk=verrouillee.pk).update(compteur_membres=numero)
    membre.identifiant = identifiant
    return identifiant
