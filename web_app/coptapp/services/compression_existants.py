"""Compression des fichiers DÉJÀ enregistrés (commande ``compresser_fichiers_existants``).

Parcourt les FileField / ImageField des applications ``coptapp`` et ``virtrine``, applique ``compression.compresser`` à chaque fichier
et, hors simulation, remplace le fichier en place (même nom, écriture dans un fichier temporaire puis ``os.replace``). Idempotent :
un fichier déjà compressé ne change plus au passage suivant. Ne touche jamais un fichier situé en dehors de MEDIA_ROOT et de
PRIVATE_MEDIA_ROOT, ni un lien symbolique. Le nom d'un fichier n'est jamais écrit dans le journal.
"""
import logging
import os
import shutil
import stat
import tempfile
from datetime import datetime
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core.exceptions import SuspiciousFileOperation, ValidationError
from django.db import models

from coptapp.services import compression

logger = logging.getLogger('coptapp.compression')

APPLICATIONS = ('coptapp', 'virtrine')
USAGES_CHAMPS = {'capture_justice': 'scan', 'preuve_de_paiement': 'scan', 'image_background': 'fond'}


def champs_fichiers():
    """[(modèle, champ)] de tous les champs fichier des applications concernées, dans un ordre stable."""
    resultat = []
    for modele in apps.get_models():
        if modele._meta.app_label not in APPLICATIONS or modele._meta.proxy:
            continue
        for champ in modele._meta.concrete_fields:
            if isinstance(champ, models.FileField):
                resultat.append((modele, champ))
    return sorted(resultat, key=lambda mc: (mc[0]._meta.label_lower, mc[1].name))


def usage_du_champ(modele, champ):
    if champ.name in USAGES_CHAMPS:
        return USAGES_CHAMPS[champ.name]
    if modele._meta.app_label == 'virtrine':
        if champ.name == 'fichier':
            return 'document_public'
        return 'comite' if champ.name == 'photo' else 'site'
    return 'defaut' if isinstance(champ, models.ImageField) else 'piece'


def _racines():
    return [Path(r).resolve() for r in (settings.MEDIA_ROOT, settings.PRIVATE_MEDIA_ROOT)]


def _chemin_sur(champ, nom):
    """Chemin réel du fichier `nom` s'il est un fichier ordinaire dans une racine autorisée ; None sinon."""
    try:
        brut = Path(champ.storage.path(nom))
    except (ValueError, NotImplementedError, OSError, SuspiciousFileOperation):
        return None
    if brut.is_symlink():
        return None
    chemin = brut.resolve()
    if not chemin.is_file() or not any(racine in chemin.parents for racine in _racines()):
        return None
    return chemin


def dossier_sauvegarde(horodatage=None):
    """Dossier daté des copies faites par ``--sauvegarde`` : HORS des racines média (rien n'y est servi par le serveur web)."""
    horodatage = horodatage or datetime.now().strftime('%Y%m%d-%H%M%S')
    return Path(settings.BASE_DIR).resolve().parent / 'sauvegardes_compression' / horodatage


def _sauvegarder(chemin, dossier):
    """Copie `chemin` (avec ses dates) sous `dossier`, dans une arborescence qui rappelle sa racine média ; renvoie la copie."""
    for racine in _racines():
        if racine in chemin.parents:
            destination = dossier / racine.name / chemin.relative_to(racine)
            break
    else:  # ne devrait pas arriver : _chemin_sur n'accepte que les racines média
        raise OSError('fichier hors des racines média')
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(chemin, destination)
    return destination


def _remplacer(chemin, octets):
    descripteur, temporaire = tempfile.mkstemp(dir=chemin.parent, prefix='.compression-')
    try:
        with os.fdopen(descripteur, 'wb') as f:
            f.write(octets)
        # mkstemp crée en 0600 : on reprend les droits de l'original, sinon le serveur web (autre utilisateur) renverrait 403.
        os.chmod(temporaire, stat.S_IMODE(chemin.stat().st_mode))
        os.replace(temporaire, chemin)
    except OSError:
        if os.path.exists(temporaire):
            os.unlink(temporaire)
        raise


def compresser_existants(appliquer=False, limite=None, modele=None, champ=None, sauvegarde=False):
    """Bilan {'champs': {étiquette: {...}}, 'total': {...}}. `appliquer=False` : rien n'est écrit (simulation).

    `modele` : « Membre » ou « coptapp.Membre » ; `champ` : nom du champ ; `limite` : nombre maximal de fichiers examinés ;
    `sauvegarde` : copie datée de chaque fichier AVANT son remplacement (``dossier_sauvegarde``, bilan['sauvegarde']).

    Passage hors requête : les PDF trop lourds ou trop longs pour le dépôt (``differe``) sont compressés ici, avec des bornes élargies.
    """
    dossier = dossier_sauvegarde() if (appliquer and sauvegarde) else None
    bilan = {'sauvegarde': None, 'champs': {}, 'total': {'examines': 0, 'modifies': 0, 'avant': 0, 'apres': 0, 'ignores': 0, 'erreurs': 0}}
    restant = limite
    for classe, champ_modele in champs_fichiers():
        etiquette = f'{classe._meta.label}.{champ_modele.name}'
        if modele and modele.lower() not in (classe._meta.label_lower, classe._meta.model_name):
            continue
        if champ and champ != champ_modele.name:
            continue
        ligne = bilan['champs'].setdefault(etiquette, {'examines': 0, 'modifies': 0, 'avant': 0, 'apres': 0, 'ignores': 0, 'erreurs': 0})
        usage = usage_du_champ(classe, champ_modele)
        noms = (classe._default_manager.exclude(**{champ_modele.attname: ''}).exclude(**{f'{champ_modele.attname}__isnull': True})
                .order_by('pk').values_list(champ_modele.attname, flat=True))
        vus = set()
        for nom in noms.iterator(chunk_size=200):
            if restant is not None and restant <= 0:
                bilan['sauvegarde'] = str(dossier) if dossier is not None and dossier.exists() else None
                return _totaliser(bilan)
            if nom in vus:
                continue
            vus.add(nom)
            chemin = _chemin_sur(champ_modele, nom)
            if chemin is None:
                ligne['ignores'] += 1
                continue
            if restant is not None:
                restant -= 1
            ligne['examines'] += 1
            octets = chemin.read_bytes()
            type_reel = compression.detecter_type(octets)
            if type_reel is None:
                ligne['ignores'] += 1
                continue
            try:
                resultat, rapport = compression.compresser(octets, type_reel, usage, differe=True)
            except ValidationError:
                ligne['erreurs'] += 1
                logger.warning('compression des fichiers existants : fichier invalide (type=%s, usage=%s)', type_reel, usage)
                continue
            ligne['avant'] += len(octets)
            if resultat == octets or rapport['type_sortie'] != type_reel:
                ligne['apres'] += len(octets)
                continue
            ligne['apres'] += len(resultat)
            ligne['modifies'] += 1
            if appliquer:
                if dossier is not None:
                    _sauvegarder(chemin, dossier)
                _remplacer(chemin, resultat)
    bilan['sauvegarde'] = str(dossier) if dossier is not None and dossier.exists() else None
    return _totaliser(bilan)


def _totaliser(bilan):
    for ligne in bilan['champs'].values():
        for cle, valeur in ligne.items():
            bilan['total'][cle] += valeur
    return bilan
