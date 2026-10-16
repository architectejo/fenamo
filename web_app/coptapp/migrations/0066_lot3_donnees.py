"""Lot 3, étape 2/3 : remplit les colonnes neuves des lignes EXISTANTES, par lots.

- associations membres existantes : état « actif » (elles fonctionnaient déjà), slug unique tiré du sigle ou du nom ;
- membres : identifiant MBR ``MBR`` + 7 chiffres tiré de la clé primaire, jeton QR aléatoire PROPRE à chaque ligne ;
- engins : jeton QR aléatoire propre à chaque ligne, état « supprime » si ``is_delete``.
Réversible (le retour ne défait rien : les colonnes disparaissent avec l'étape 1) ; rejouable (ne touche que les lignes encore vides).
"""
import secrets

from django.db import migrations
from django.utils.text import slugify

LOT = 500


def jeton():
    return secrets.token_urlsafe(16)  # copie volontaire : une migration ne dépend pas du code applicatif, qui évolue


def jetons_distincts(modele, pris):
    """Pose un jeton unique sur chaque ligne sans jeton, par lots de LOT lignes (``bulk_update``). `pris` : jetons déjà attribués."""
    while True:
        lot = list(modele.objects.filter(jeton_qr__isnull=True).order_by('pk')[:LOT])
        if not lot:
            return
        for ligne in lot:
            valeur = jeton()
            while valeur in pris:
                valeur = jeton()
            pris.add(valeur)
            ligne.jeton_qr = valeur
        modele.objects.bulk_update(lot, ['jeton_qr'])


def remplir(apps, schema_editor):
    Association = apps.get_model('coptapp', 'AssociationMembre')
    Membre = apps.get_model('coptapp', 'Membre')
    Moto = apps.get_model('coptapp', 'Moto')

    Association.objects.all().update(etat='actif')
    pris = set(Association.objects.exclude(slug=None).values_list('slug', flat=True))
    while True:
        lot = list(Association.objects.filter(slug__isnull=True).order_by('pk')[:LOT])
        if not lot:
            break
        for a in lot:
            base = slugify(a.sigle or a.nom or '')[:70].strip('-') or 'association'
            candidat, n = base, 1
            while candidat in pris:
                n += 1
                candidat = f'{base}-{n}'
            pris.add(candidat)
            a.slug = candidat
        Association.objects.bulk_update(lot, ['slug'])

    while True:
        lot = list(Membre.objects.filter(identifiant_mbr__isnull=True).order_by('pk')[:LOT])
        if not lot:
            break
        for m in lot:
            m.identifiant_mbr = f'MBR{m.pk:07d}'
        Membre.objects.bulk_update(lot, ['identifiant_mbr'])

    jetons = set(Membre.objects.exclude(jeton_qr=None).values_list('jeton_qr', flat=True))
    jetons |= set(Moto.objects.exclude(jeton_qr=None).values_list('jeton_qr', flat=True))
    jetons_distincts(Membre, jetons)
    jetons_distincts(Moto, jetons)
    Moto.objects.filter(is_delete=True).update(etat='supprime')


def rien(apps, schema_editor):
    """Retour arrière : rien à défaire, l'étape 1 supprime les colonnes."""


class Migration(migrations.Migration):

    dependencies = [('coptapp', '0065_lot3_schema_additif')]

    operations = [migrations.RunPython(remplir, rien)]
