"""F-20 (2026-11-29), étape 2/3 : donne leur identifiant ``<code>/<7 chiffres>`` à TOUS les membres existants (supprimés logiquement
compris) dont la coordination a un code officiel, par lots, dans l'ordre (date de création, clé primaire) ; fixe le compteur de chaque
coordination. Les membres sans coordination codifiée restent sans identifiant (commande ``attribuer_identifiants_membres``).
L'ancien ``identifiant_mbr`` n'est pas touché. Rejouable (ne touche que les membres encore sans identifiant) ; le retour arrière ne
défait rien : les colonnes disparaissent avec l'étape 1."""
from django.db import migrations
from django.db.models import F

LOT = 500
CHIFFRES = 7


def remplir(apps, schema_editor):
    Membre = apps.get_model('coptapp', 'Membre')
    Province = apps.get_model('coptapp', 'Province')
    Antenne = apps.get_model('coptapp', 'Antenne')
    codes = {p.pk: ((p.code or '').strip(), p.compteur_membres) for p in Province.objects.all() if (p.code or '').strip()}
    compteurs = {pk: c for pk, (_code, c) in codes.items()}
    coordination_antenne = dict(Antenne.objects.exclude(coordination=None).values_list('pk', 'coordination_id'))
    utilises = set(Membre.objects.exclude(identifiant=None).values_list('identifiant', flat=True))

    def vider(lot):
        if lot:
            Membre.objects.bulk_update(lot, ['identifiant'])
            lot.clear()

    lot = []
    ordre = Membre.objects.filter(identifiant__isnull=True).order_by(F('updated').asc(nulls_first=True), 'pk')
    for pk, antenne_id, province_id in list(ordre.values_list('pk', 'antenne_id', 'province_id')):
        coordination_id = coordination_antenne.get(antenne_id) or province_id
        if coordination_id not in codes:
            continue
        while True:
            compteurs[coordination_id] += 1
            candidat = f'{codes[coordination_id][0]}/{compteurs[coordination_id]:0{CHIFFRES}d}'
            if candidat not in utilises:
                break
        utilises.add(candidat)
        lot.append(Membre(pk=pk, identifiant=candidat))
        if len(lot) >= LOT:
            vider(lot)
    vider(lot)
    for pk, valeur in compteurs.items():
        Province.objects.filter(pk=pk).update(compteur_membres=valeur)


def rien(apps, schema_editor):
    """Retour arrière : rien à défaire, l'étape 1 supprime les colonnes."""


class Migration(migrations.Migration):

    dependencies = [('coptapp', '0073_f20_identifiant_schema')]

    operations = [migrations.RunPython(remplir, rien)]
