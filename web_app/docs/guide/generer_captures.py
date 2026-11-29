"""Captures d'écran du guide utilisateur : régénère web_app/static/guide/img/*.webp et captures.json.

Usage (depuis web_app/) :
    python docs/guide/generer_captures.py                 # toutes les captures
    python docs/guide/generer_captures.py --ids liste-membres-va fiche-valider-va
    python docs/guide/generer_captures.py --garder        # garde le dossier de travail (copie de la base) pour inspection

Ce que fait le script, dans l'ordre :
1. Copie web_app/db.sqlite3 (API de sauvegarde SQLite, ouverture en lecture seule) dans un dossier temporaire HORS du dépôt.
   db.sqlite3 n'est jamais ouvert en écriture. Les dossiers media/ et media_prive/ ne sont PAS copiés : la copie part de dossiers vides.
2. Prépare la COPIE avec `manage.py shell` : mots de passe aléatoires pour les comptes demo.* (gardés en mémoire, jamais écrits ni
   affichés), noms fictifs, compte demo.su, retrait de tout ce qui n'est pas marqué DEMO, journal vidé, sessions et blocages effacés.
   Tout champ fichier rempli (photos des membres et des engins, logos d'association, images du site, pièces) reçoit un fichier
   fictif dessiné par le programme : aucune photo issue de la base de l'utilisateur ne peut apparaître dans une capture.
   Les jetons des QR sont renouvelés et SITE_PUBLIC_URL vaut une adresse en .invalid (QR inexploitables).
3. Lance `manage.py runserver` sur la copie (DATABASE_URL, MEDIA_ROOT, PRIVATE_MEDIA_ROOT en variables d'environnement, port 8091).
4. Lance UN Chrome sans tête (profil temporaire) et le pilote par le protocole DevTools (client WebSocket en bibliothèque standard :
   aucune dépendance à installer). Pour chaque capture : connexion avec le compte du rôle, thème clair, mouvement réduit, taille de
   fenêtre réelle (360 px compris), actions (ouvrir une modale…), masquage des identifiants de connexion, mesure des zones numérotées,
   capture PNG, conversion en WebP de 80 Ko au plus.
5. Écrit img/captures.json : fichier, dimensions, rôle, texte alternatif et position des pastilles (en % de l'image). Les légendes
   des pastilles sont écrites dans les fichiers .md (bloc `::: capture identifiant`), dans le même ordre.
6. Arrête SON Chrome et SON serveur par leur PID (jamais d'arrêt global de chrome.exe), puis efface le dossier de travail.

Prérequis : Chrome ou Chromium installé (variable CHROME pour un chemin particulier), Pillow (déjà requis par l'application), une base
db.sqlite3 qui contient le jeu de démonstration (`manage.py charger_donnees_demo`, voir docs/donnees-demo.md).
À relancer quand un écran change ; vérifier ensuite les légendes des .md (le script s'arrête si une zone numérotée n'existe plus).
"""
import argparse
import base64
import io
import json
import os
import shutil
import socket
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import date
from pathlib import Path

WEB_APP = Path(__file__).resolve().parents[2]
SORTIE = WEB_APP / 'static' / 'guide' / 'img'  # servi tel quel sous /static/guide/img/
PORT_APP = 8091
PORT_CHROME = 9333
POIDS_MAX = 80_000
SITE_FICTIF = 'https://site-demo.fenamordc.invalid'  # adresse des QR sur la copie : domaine .invalid, jamais résolu (RFC 2606)
LARGEUR_MENU = 264  # --menu : sur ordinateur, les captures de contenu commencent après le menu latéral

# ---------------------------------------------------------------- préparation de la copie (exécuté par manage.py shell)
PREPARATION = r'''
import json, secrets
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from compte.models import JournalAction
from coptapp.models import Membre, AssociationMembre, Moto, Communique, Notification
U = get_user_model()
NOMS = {'demo.su': ('Aimé', 'Tshibangu'), 'demo.pr': ('Jean-Pierre', 'Kabongo'), 'demo.vn': ('Didier', 'Mwamba'),
        'demo.vp': ('Rose', 'Kalala'), 'demo.va': ('Patrick', 'Ilunga'), 'demo.at': ('Grâce', 'Mbuyi'),
        'demo.vi': ('Sylvie', 'Nsimba'), 'demo.ed': ('Christelle', 'Lukusa')}
su, _ = U.objects.get_or_create(username='demo.su')
su.is_superuser = su.is_staff = su.is_active = True
su.save()
mdp = {}
for u in U.objects.filter(username__startswith='demo.'):
    p = secrets.token_urlsafe(18)
    u.set_password(p)
    fiche = Membre.objects.filter(pk=u.membreId).first() if u.membreId else None
    if fiche and fiche.nom:
        prenom, _, reste = fiche.nom.partition(' ')
        u.first_name, u.last_name = prenom, reste
    else:
        u.first_name, u.last_name = NOMS.get(u.username, ('Compte', 'Démo'))
    u.doit_changer_mot_de_passe = False
    u.mot_de_passe_temporaire_le = None
    u.save()
    mdp[u.username] = p
for modele, filtre in ((Moto, {'num_chassie__startswith': 'DEMO'}), (Membre, {'idf__startswith': 'DEMO'}),
                       (AssociationMembre, {'num_justice__startswith': 'DEMO'}), (Communique, {'titre__startswith': '[DEMO]'})):
    for objet in modele.objects.exclude(**filtre):
        try:
            objet.delete()
        except Exception as erreur:  # objet protégé par une clé étrangère : masqué plutôt qu'effacé (copie seulement)
            print('NON SUPPRIME', modele.__name__, objet.pk, erreur)
            if hasattr(objet, 'etat'):
                type(objet).objects.filter(pk=objet.pk).update(etat='supprime')
Notification.objects.exclude(user__username__startswith='demo.').delete()
JournalAction.objects.all().delete()
Session.objects.all().delete()
try:
    from axes.models import AccessAttempt, AccessFailureLog, AccessLog
    AccessAttempt.objects.all().delete(); AccessFailureLog.objects.all().delete(); AccessLog.objects.all().delete()
except Exception as erreur:
    print('AXES', erreur)
# Neutralisation des fichiers : media/ et media_prive/ de la base de l'utilisateur ne sont PAS copiés. Chaque champ fichier rempli
# reçoit un fichier fictif écrit par ce programme (photos de personnes : portrait DESSINÉ ; photos d'engins : silhouette dessinée ;
# logos et autres images : initiales sur fond uni ; autres pièces : PDF vierge d'une page). Aucune photo issue d'une base réelle ne peut donc apparaître dans une capture.
import random
from django.apps import apps
from django.core.files.base import ContentFile
from django.db import models as dj_models
from coptapp.services.donnees_demo import image_fictive
import io as _io
from PIL import Image, ImageDraw
rng = random.Random(2026)
PEAUX = [(92, 58, 38), (110, 70, 45), (128, 84, 54), (74, 46, 30), (141, 97, 64), (100, 64, 44)]
HABITS = [(30, 74, 140), (176, 52, 44), (40, 110, 80), (70, 70, 78), (214, 160, 30), (120, 60, 110), (22, 96, 122)]
FONDS = [(222, 232, 240), (234, 236, 238), (226, 236, 230), (240, 234, 222)]

def _jpeg(image, nom):
    tampon = _io.BytesIO()
    image.save(tampon, 'JPEG', quality=70, optimize=True)
    return ContentFile(tampon.getvalue(), name=nom)

def portrait_dessine(rng, feminin):
    """Photo d'identité DESSINÉE (illustration à aplats) : personne fictive, ne ressemble à aucune photo réelle."""
    k = 3  # dessin en 3x puis réduction : bords lisses
    L, H = 240 * k, 300 * k
    img = Image.new('RGB', (L, H), rng.choice(FONDS))
    d = ImageDraw.Draw(img)
    peau, habit = rng.choice(PEAUX), rng.choice(HABITS)
    ombre = tuple(max(0, c - 12) for c in peau)
    cx = L // 2 + rng.randint(-6, 6) * k
    # épaules et col
    d.rounded_rectangle((cx - 116 * k, 214 * k, cx + 116 * k, H + 60 * k), radius=70 * k, fill=habit)
    d.rectangle((cx - 24 * k, 150 * k, cx + 24 * k, 222 * k), fill=ombre)
    d.polygon([(cx - 32 * k, 212 * k), (cx, 248 * k), (cx + 32 * k, 212 * k)], fill=ombre)
    # tête
    tl, th = rng.randint(98, 106) * k, rng.randint(122, 130) * k
    haut = 50 * k
    d.ellipse((cx - tl // 2 - 6 * k, haut + th // 2 - 10 * k, cx - tl // 2 + 8 * k, haut + th // 2 + 14 * k), fill=peau)  # oreilles
    d.ellipse((cx + tl // 2 - 8 * k, haut + th // 2 - 10 * k, cx + tl // 2 + 6 * k, haut + th // 2 + 14 * k), fill=peau)
    d.ellipse((cx - tl // 2, haut, cx + tl // 2, haut + th), fill=peau)
    if feminin:  # foulard noué
        foulard = rng.choice(HABITS)
        d.pieslice((cx - tl // 2 - 10 * k, haut - 30 * k, cx + tl // 2 + 10 * k, haut + 76 * k), 180, 360, fill=foulard)
        d.ellipse((cx + 14 * k, haut - 44 * k, cx + 54 * k, haut - 4 * k), fill=foulard)
    else:  # cheveux courts
        d.pieslice((cx - tl // 2 - 2 * k, haut - 6 * k, cx + tl // 2 + 2 * k, haut + 58 * k), 180, 360, fill=(26, 20, 18))
    # traits du visage, discrets
    oy = haut + th * 46 // 100
    for sx in (-1, 1):
        d.ellipse((cx + sx * 21 * k - 5 * k, oy - 4 * k, cx + sx * 21 * k + 5 * k, oy + 4 * k), fill=(30, 22, 20))
    d.arc((cx - 15 * k, oy + 28 * k, cx + 15 * k, oy + 46 * k), 20, 160, fill=(70, 36, 30), width=3 * k)
    return _jpeg(img.resize((240, 300), Image.LANCZOS), 'portrait.jpg')

def engin_dessine(rng, tricycle):
    """Photo d'engin DESSINÉE : silhouette de moto ou de tricycle, vue de profil."""
    k = 3
    L, H = 320 * k, 240 * k
    img = Image.new('RGB', (L, H), rng.choice(FONDS))
    d = ImageDraw.Draw(img)
    carrosserie, noir = rng.choice(HABITS), (34, 34, 38)
    d.rectangle((0, 196 * k, L, H), fill=(196, 190, 180))  # sol
    roues = [(78, 170), (250, 170)] if not tricycle else [(70, 170), (226, 170), (262, 176)]
    if tricycle:
        d.rectangle((150 * k, 92 * k, 300 * k, 156 * k), fill=carrosserie)  # benne
        d.rectangle((150 * k, 92 * k, 300 * k, 100 * k), fill=noir)
    for x, y in roues:
        d.ellipse(((x - 34) * k, (y - 34) * k, (x + 34) * k, (y + 34) * k), fill=noir)
        d.ellipse(((x - 14) * k, (y - 14) * k, (x + 14) * k, (y + 14) * k), fill=(150, 150, 156))
    d.line(((78 * k, 170 * k), (112 * k, 92 * k)), fill=noir, width=8 * k)  # fourche
    d.line(((100 * k, 84 * k), (128 * k, 80 * k)), fill=noir, width=7 * k)  # guidon
    if not tricycle:
        d.polygon([(112 * k, 100 * k), (176 * k, 96 * k), (196 * k, 140 * k), (130 * k, 150 * k)], fill=carrosserie)  # réservoir
        d.rounded_rectangle((170 * k, 98 * k, 262 * k, 116 * k), radius=8 * k, fill=noir)  # selle
        d.line(((196 * k, 140 * k), (250 * k, 170 * k)), fill=noir, width=8 * k)
    else:
        d.polygon([(110 * k, 100 * k), (150 * k, 96 * k), (150 * k, 150 * k), (120 * k, 150 * k)], fill=carrosserie)
        d.rounded_rectangle((116 * k, 86 * k, 150 * k, 98 * k), radius=5 * k, fill=noir)
    d.rectangle((150 * k, 150 * k, 190 * k, 166 * k), fill=(90, 90, 96))  # moteur
    return _jpeg(img.resize((320, 240), Image.LANCZOS), 'engin.jpg')

PDF_FICTIF = (b'%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj '
              b'3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n')
neutralises = 0
for modele in apps.get_models():
    champs = [f for f in modele._meta.fields if isinstance(f, dj_models.FileField)]
    for champ in champs:
        for pk, valeur in modele.objects.exclude(**{champ.name: ''}).exclude(**{champ.name + '__isnull': True}).values_list('pk', champ.name):
            objet = modele.objects.filter(pk=pk).first()
            texte = ''.join(p[0] for p in str(getattr(objet, 'nom', '') or 'FN').split()[:2]).upper() or 'FN'
            if champ.name == 'photo' and modele.__name__ in ('Membre', 'MembreComite'):
                contenu = portrait_dessine(rng, str(getattr(objet, 'genre', '') or '').upper().startswith('F'))
                nom = f'fictif/{modele.__name__.lower()}-photo-{pk}.jpg'
            elif champ.name == 'photo' and modele.__name__ == 'Moto':
                contenu = engin_dessine(rng, getattr(objet, 'type_engin', '') == 'tricycle')
                nom = f'fictif/moto-photo-{pk}.jpg'
            elif isinstance(champ, dj_models.ImageField):
                logo = champ.name in ('logo', 'image_background') or modele.__name__ in ('Partenaire', 'Config')
                contenu = image_fictive(rng, texte, cote=240, rond=logo)
                nom = f'fictif/{modele.__name__.lower()}-{champ.name}-{pk}.' + ('png' if logo else 'jpg')
            else:
                contenu = ContentFile(PDF_FICTIF)
                nom = f'fictif/{modele.__name__.lower()}-{champ.name}-{pk}.pdf'
            nom = champ.storage.save(nom, contenu)
            modele.objects.filter(pk=pk).update(**{champ.name: nom})  # update() : sans signal ni compression
            neutralises += 1
print('FICHIERS FICTIFS', neutralises)
# Jetons des QR renouvelés sur la copie : ceux des captures n'existent dans aucune base (adresse SITE_PUBLIC_URL en .invalid).
from coptapp.models import generer_jeton
for modele in (Membre, Moto):
    for pk in modele.objects.values_list('pk', flat=True):
        modele.objects.filter(pk=pk).update(jeton_qr=generer_jeton())
at = U.objects.get(username='demo.at')
va = U.objects.get(username='demo.va')
from compte.services.droits import membres_du_perimetre
vus_at, vus_va = membres_du_perimetre(at), membres_du_perimetre(va)
def premier(qs):
    return qs.order_by('pk').values_list('pk', flat=True).first()
ids = {
    'membre_saisi_at': (premier(vus_at.filter(user=at, etat='saisi', qualite__icontains='MOTARD')) or premier(vus_at.filter(user=at, etat='saisi'))
                        or premier(vus_at.filter(etat='saisi', qualite__icontains='MOTARD')) or premier(vus_at.filter(etat='saisi'))),
    'membre_renvoye_at': premier(vus_at.filter(user=at, etat='renvoye')) or premier(vus_at.filter(etat='renvoye')),
    'membre_saisi_va': premier(vus_va.filter(etat='saisi').exclude(user=va)),
    'membre_actif': premier(vus_va.filter(etat='actif').exclude(photo='')),
    'actifs_identifiants': list(Membre.objects.filter(etat='actif').exclude(photo='').order_by('pk').values_list('identifiant', flat=True)[:3]),
    'association': premier(AssociationMembre.objects.filter(etat='actif')),
    'demande_saisie': premier(AssociationMembre.objects.filter(origine='site', etat='saisi')),
    'demande_coordination': premier(AssociationMembre.objects.filter(origine='site', etat='valide_province')),
    'communique': premier(Communique.objects.all()),
}
print('JSON:' + json.dumps({'mdp': mdp, 'ids': ids}))
'''

# ---------------------------------------------------------------- les captures
# role : compte utilisé (None : déconnecté). largeur : 1280 (ordinateur) ou 360 (téléphone). chemin : peut citer {ids}.
# zone : sélecteur rogné (défaut : contenu sans le menu sur ordinateur, fenêtre entière sur téléphone ; 'fenetre' = tout).
# actions : liste d'étapes (('clic', sélecteur, texte), ('cocher', sélecteur, n), ('attendre', ms), ('defiler', sélecteur, texte)).
# pastilles : zones numérotées dans l'ordre des légendes du .md : (sélecteur, texte contenu ou None).
CAPTURES = [
    # Se connecter
    dict(id='connexion-360', role=None, largeur=360, hauteur=740, chemin='/connexion/', section='se-connecter',
         alt="Page de connexion sur téléphone : champs Identifiant et Mot de passe, bouton Se connecter.",
         pastilles=[('#id_username', None), ('#id_password', None), ('button[type=submit]', None)]),
    dict(id='securite-360', role='AT', largeur=360, hauteur=1080, chemin='/mon-compte/securite/', section='se-connecter',
         alt="Page Changer mon mot de passe : ancien mot de passe, nouveau mot de passe deux fois, bouton.",
         pastilles=[('#id_old_password', None), ('#id_new_password1', None), ('form button[type=submit]', None)]),
    # Se repérer : le menu du téléphone, rôle par rôle (il change avec les droits)
    *[dict(id=f'menu-360-{r.lower()}', role=r, largeur=360, hauteur=740, chemin='/', section='se-reperer',
           actions=[('clic', '[data-menu-ouvrir]', None), ('attendre', 500)],
           alt=f"Menu ouvert sur téléphone ({lib}) : pages accessibles, rôle et périmètre en bas.",
           pastilles=[('.menu-defile', None), ('.menu-perimetre', None), ('.menu-fermer', None)])
      for r, lib in (('AT', 'agent de terrain'), ('VA', "validateur d'antenne"), ('VP', 'validateur provincial'),
                     ('VN', 'validateur national'), ('PR', 'président'), ('VI', 'visiteur'), ('ED', 'éditeur'), ('SU', 'super-utilisateur'))],
    # La barre du bas de l'éditeur : sans « Membres » (voit_membres faux), la figure commune barre-basse ne lui convient pas
    dict(id='barre-basse-360-ed', role='ED', largeur=360, hauteur=740, chemin='/', zone='nav.bas', section='se-reperer',
         alt="Barre du bas de l'éditeur sur téléphone : Accueil, Notifications, Menu.",
         pastilles=[('nav.bas a', 'Accueil'), ('nav.bas a', 'Notifications'), ('[data-menu-ouvrir]', None)]),
    # Tableau de bord
    dict(id='tableau-bord-1280', role='VP', largeur=1280, hauteur=900, chemin='/', section='tableau-de-bord',
         alt="Tableau de bord d'un validateur provincial : chiffres clés, membres par étape du circuit, dossiers en attente.",
         pastilles=[('.a-traiter', None), ('.affichage', None), ('.panneau-tete .bouton', 'Graphique'), ('#titre-attente', None)]),
    dict(id='tableau-bord-at-360', role='AT', largeur=360, hauteur=740, chemin='/', section='tableau-de-bord',
         alt="Tableau de bord de l'agent de terrain sur téléphone, avec la barre du bas.",
         pastilles=[('.page-titre', None), ('.bas', None)]),
    dict(id='graphique-1280', role='VP', largeur=1280, hauteur=860, chemin='/', zone='.feuille', section='tableau-de-bord',
         actions=[('clic', '.panneau-tete .bouton', 'Graphique'), ('attendre', 2500)],
         alt="Fenêtre Graphique : évolution des membres par étape, choix de la période, légende sous le graphique.",
         pastilles=[('.courbes-periode', None), ('.courbes-toile', None), ('.courbes-legende', None), ('.courbes-tableau summary, details summary', None)]),
    # Trouver un membre
    dict(id='liste-membres-va', role='VA', largeur=1280, hauteur=860, chemin='/membres/', section='consulter-les-membres',
         alt="Liste des membres vue par un validateur d'antenne : recherche, filtres, puces d'état, tableau avec bouton Valider.",
         pastilles=[('#contenu .recherche', None), ('#contenu .bouton', 'Filtres'), ('#contenu .puce', None), ('.lien-ligne', None)]),
    dict(id='liste-membres-at-360', role='AT', largeur=360, hauteur=740, chemin='/membres/', section='consulter-les-membres',
         alt="Liste des membres sur téléphone : chaque membre devient une carte avec son état.",
         pastilles=[('#contenu .bouton', 'Ajouter un membre'), ('#contenu .recherche', None), ('.lien-ligne', None), ('#contenu .etat', None)]),
    dict(id='liste-membres-vi', role='VI', largeur=1280, hauteur=860, chemin='/membres/', section='consulter-les-membres',
         alt="Liste des membres vue par un visiteur : lecture seule, sans bouton d'action.",
         pastilles=[('#contenu .recherche', None), ('#contenu .puce', None), ('.lien-ligne', None)]),
    dict(id='fiche-vi', role='VI', largeur=1280, hauteur=860, chemin='/membres/{membre_actif}/', section='consulter-les-membres',
         alt="Fiche d'un membre vue par un visiteur : identité, état, engins, sans bouton de modification.",
         pastilles=[('#contenu .etat', None), ('#contenu .panneau-tete h2', None)]),
    # Saisir un membre
    dict(id='choix-association-360', role='AT', largeur=360, hauteur=740, chemin='/membres/',
         actions=[('clic', '#contenu .bouton', 'Ajouter un membre'), ('attendre', 1200)], section='saisir-un-membre',
         alt="Fenêtre Ajouter un membre : liste des associations membres à choisir.",
         pastilles=[('.feuille-tete h2', None), ('.choix-membre .bouton', None)]),
    dict(id='formulaire-membre-360', role='AT', largeur=360, hauteur=740, chemin='/membres/',
         actions=[('clic', '#contenu .bouton', 'Ajouter un membre'), ('attendre', 1200), ('clic', '.choix-membre .bouton', None), ('attendre', 1500)],
         section='saisir-un-membre', alt="Formulaire d'enregistrement d'un membre ouvert sur téléphone.",
         pastilles=[('.feuille-corps input, .feuille-corps select', None), ('.feuille-pied button[type=submit], .feuille button[type=submit]', None)]),
    dict(id='fiche-renvoyee-at-360', role='AT', largeur=360, hauteur=740, chemin='/membres/{membre_renvoye_at}/', section='saisir-un-membre',
         alt="Fiche d'un membre renvoyé : le motif du renvoi s'affiche en rouge en haut, avec le bouton Modifier.",
         pastilles=[('#contenu .alerte--danger', None), ('#contenu .bouton', 'Modifier')]),
    # Engins et famille
    dict(id='engins-liste', role='VA', largeur=1280, hauteur=820, chemin='/engins/', section='engins-et-famille',
         alt="Liste des engins : recherche par numéro, plaque, châssis ou propriétaire ; bouton Ajouter un engin.",
         pastilles=[('#contenu .recherche', None), ('#contenu .bouton', 'Ajouter un engin')]),
    dict(id='fiche-engins-at', role='AT', largeur=1280, hauteur=820, chemin='/membres/{membre_saisi_at}/', section='engins-et-famille',
         actions=[('clic', '#onglet-engins', None), ('attendre', 500)],
         alt="Fiche d'un membre, onglet Engins : bloc Engins du membre avec le bouton Ajouter un engin.",
         pastilles=[('#onglet-engins', None), ('#panneau-engins .bouton', 'Ajouter un engin')]),
    dict(id='fiche-famille-at', role='AT', largeur=1280, hauteur=820, chemin='/membres/{membre_saisi_at}/', section='engins-et-famille',
         actions=[('clic', '#onglet-famille', None), ('attendre', 500)],
         alt="Fiche d'un membre, onglet Famille : bouton Ajouter un membre de la famille.",
         pastilles=[('#onglet-famille', None), ('#panneau-famille .bouton', 'Ajouter un membre de la famille')]),
    # Valider
    dict(id='fiche-valider-va', role='VA', largeur=1280, hauteur=820, chemin='/membres/{membre_saisi_va}/', section='valider-un-membre',
         alt="Fiche d'un membre saisi vue par le validateur d'antenne : boutons Valider le membre et Renvoyer, état Saisi.",
         pastilles=[('#contenu .etat', None), ('#contenu .bouton--valider', None), ('#contenu .bouton', 'Renvoyer'), ('#contenu .bouton', 'Modifier')]),
    dict(id='renvoi-360', role='VA', largeur=360, hauteur=740, chemin='/membres/{membre_saisi_va}/', section='valider-un-membre',
         actions=[('clic', '#contenu .bouton', 'Renvoyer'), ('attendre', 900)],
         alt="Fenêtre Renvoyer le dossier : motif obligatoire, bouton qui nomme le niveau qui reçoit le dossier.",
         pastilles=[('textarea', None), ('.modale:not([hidden]) button[type=submit]', None)]),
    dict(id='valider-tous', role='VP', largeur=1280, hauteur=860, chemin='/membres/', zone='.feuille', section='valider-un-membre',
         actions=[('clic', '#contenu .bouton', 'Valider tout le monde'), ('attendre', 1500)],
         alt="Fenêtre Valider tout le monde : nombre de membres validés à votre étape et filtres appliqués.",
         pastilles=[('.feuille-corps', None), ('.feuille button[type=submit]', None)]),
    # Supprimer
    dict(id='demande-suppression-360', role='VA', largeur=360, hauteur=740, chemin='/membres/{membre_saisi_va}/', section='supprimer-un-membre',
         actions=[('clic', '#contenu .bouton', 'Demander la suppression'), ('attendre', 900)],
         alt="Fenêtre Demande de suppression du membre : motif à écrire, bouton Envoyer la demande.",
         pastilles=[('textarea', None), ('.modale:not([hidden]) button[type=submit]', None)]),
    # Espace mobile
    dict(id='mot-de-passe-mobile-360', role='AT', largeur=360, hauteur=740, chemin='/membres/{membre_saisi_at}/', section='espace-mobile',
         actions=[('clic', '#contenu .bouton', 'mot de passe mobile'), ('attendre', 900)],
         alt="Fenêtre Définir un mot de passe mobile : explication et bouton Générer le mot de passe.",
         pastilles=[('.modale:not([hidden]) .feuille-corps', None), ('.modale:not([hidden]) button[type=submit]', None)]),
    # Associations membres
    dict(id='associations-pr', role='PR', largeur=1280, hauteur=820, chemin='/associations/', section='associations-membres',
         alt="Liste des associations membres, avec le bouton Ajouter une association.",
         pastilles=[('#contenu .bouton', 'Ajouter une association'), ('#contenu table a, #contenu .lien-ligne', None)]),
    dict(id='associations-vp', role='VP', largeur=1280, hauteur=820, chemin='/associations/', section='associations-membres',
         alt="Liste des associations membres de la coordination provinciale, vue par le validateur provincial.",
         pastilles=[('#contenu table a, #contenu .lien-ligne', None)]),
    # Demandes d'adhésion
    dict(id='demandes-va', role='VA', largeur=1280, hauteur=820, chemin='/associations/demandes/', section='demandes-adhesion',
         alt="Liste des demandes d'adhésion suivies par le validateur d'antenne.",
         pastilles=[('#contenu .puce', None), ('#contenu .lien-ligne, #contenu table a', None)]),
    dict(id='demande-vp', role='VP', largeur=1280, hauteur=900, chemin='/associations/demandes/{demande_saisie}/', section='demandes-adhesion',
         alt="Fiche d'une demande d'adhésion : pièces de l'article 9 à ouvrir et cocher, bouton Valider pour la coordination.",
         pastilles=[('#contenu .bouton--valider', None), ('#contenu .bouton', 'Renvoyer'), ('#contenu .bouton', 'Ouvrir'), ('#contenu .case, #contenu input[type=checkbox]', None)]),
    dict(id='demande-vn', role='VN', largeur=1280, hauteur=900, chemin='/associations/demandes/{demande_coordination}/', section='demandes-adhesion',
         alt="Demande validée par la coordination, vue par le validateur national : bouton Accepter l'association.",
         pastilles=[('#contenu .bouton--valider', None), ('#contenu .bouton', 'Renvoyer')]),
    # Cartes
    dict(id='cartes-selection', role='PR', largeur=1280, hauteur=860, chemin='/membres/?etat=actif', section='imprimer-les-cartes',
         actions=[('cocher', '.choix-carte input:not(:disabled)', 3), ('attendre', 700)], zone='fenetre',
         alt="Liste des membres actifs avec trois cases cochées et la barre « 3 cartes sur 8 » en bas.",
         pastilles=[('.choix-carte', None), ('.selection-cartes', None), ('.selection-cartes .bouton--principal', None)]),
    dict(id='cartes-apercu', role='PR', largeur=1280, hauteur=900, chemin='/membres/cartes/apercu/?{actifs_identifiants}', section='imprimer-les-cartes',
         alt="Aperçu des cartes : page A4 avec trois cartes, case Imprimer aussi le verso, bouton Imprimer.",
         pastilles=[('#contenu .alerte--info', None), ('#contenu input[type=checkbox]', None), ('#contenu .bouton--principal', None)]),
    # Utilisateurs
    dict(id='utilisateurs-pr', role='PR', largeur=1280, hauteur=860, chemin='/utilisateurs/', section='nommer-des-utilisateurs',
         alt="Écran Utilisateurs du président : Nommer un membre, Ajouter un compte externe, onglets Comptes et Mandats à traiter.",
         pastilles=[('#contenu .bouton', 'Nommer un membre'), ('#contenu .bouton', 'compte externe'), ('#contenu .onglets, #contenu [role=tablist]', None), ('#contenu .actions-ligne', None)]),
    dict(id='nommer-va-360', role='VA', largeur=360, hauteur=740, chemin='/utilisateurs/', section='nommer-des-utilisateurs',
         actions=[('clic', '#contenu .bouton', 'Nommer un membre'), ('attendre', 1500)],
         alt="Fenêtre Nommer un membre, étape 1 : rechercher un membre actif et le choisir.",
         pastilles=[('.etapes', None), ('.modale:not([hidden]) input[type=search]', None), ('.modale:not([hidden]) button', 'Continuer')]),
    # Communiqués
    dict(id='communiques-at', role='AT', largeur=1280, hauteur=820, chemin='/communiques/', section='communiques',
         alt="Liste des communiqués : les non lus portent une bande jaune ; recherche et filtres en haut.",
         pastilles=[('#contenu .recherche', None), ('.communique-ligne, #contenu article, #contenu li a', None)]),
    dict(id='publier-ed-360', role='ED', largeur=360, hauteur=740, chemin='/communiques/',
         actions=[('clic', '#contenu .bouton', 'Publier un communiqué'), ('attendre', 1200)], section='communiques',
         alt="Fenêtre Publier un communiqué : choix des destinataires, titre et message.",
         pastilles=[('.modale:not([hidden]) fieldset, .modale:not([hidden]) .choix', None), ('.modale:not([hidden]) input[name=titre]', None), ('.modale:not([hidden]) button[type=submit]', None)]),
    # Notifications
    dict(id='notifications-va-360', role='VA', largeur=360, hauteur=740, chemin='/notifications/', section='notifications',
         alt="Liste des notifications sur téléphone.",
         pastilles=[('.page-titre', None), ('.bas a[href*=notif]', None)]),
    # Contenu du site
    dict(id='contenu-site-ed', role='ED', largeur=1280, hauteur=820, chemin='/contenu-site/', section='contenu-du-site',
         alt="Écran Contenu du site : liste des articles, boutons Nouvel article et Messages reçus.",
         pastilles=[('#contenu .bouton--principal', None), ('#contenu .bouton', 'Messages reçus'), ('#titre-liste-articles', None)]),
    dict(id='messages-ed', role='ED', largeur=1280, hauteur=820, chemin='/contenu-site/messages/', section='contenu-du-site',
         alt="Messages reçus du site : puces À traiter, Traités, Tous.",
         pastilles=[('#contenu .puce', None), ('#contenu .recherche', None)]),
    dict(id='donnees-reelles-su', role='SU', largeur=1280, hauteur=860, chemin='/contenu-site/', section='contenu-du-site',
         actions=[('defiler', '#donnees-reelles-zone', None)],
         alt="Panneau Données du site public : état actuel et bouton pour basculer.",
         pastilles=[('#donnees-reelles-zone .verrou-etat, #donnees-reelles-zone h2', None), ('#donnees-reelles-zone .bouton', None)]),
    # Tarifs et paiement
    dict(id='tarifs-pr', role='PR', largeur=1280, hauteur=860, chemin='/administration/tarifs/', section='tarifs-et-paiement',
         alt="Tarifs des frais : montants en vigueur en francs congolais, prochain montant, bouton Fixer un nouveau montant.",
         pastilles=[('#contenu .page-actions .bouton', None), ('#contenu table', None)]),
    dict(id='paiement-su', role='SU', largeur=1280, hauteur=860, chemin='/contenu-site/paiement-en-ligne/', section='tarifs-et-paiement',
         alt="Écran Paiement en ligne : état, effets, bouton Activer le paiement en ligne.",
         pastilles=[('#contenu .verrou-etat, #contenu .verrou-tete', None), ('#contenu .bouton', 'paiement')]),
    # Administration
    dict(id='journal-su', role='SU', largeur=1280, hauteur=860, chemin='/journal/', section='administration',
         alt="Journal d'activités : filtres, puis une ligne par action avec l'auteur et l'heure.",
         pastilles=[('#contenu h2', 'Filtres'), ('#contenu .journal, #contenu ol, #contenu ul', None)]),
    dict(id='verrou-su', role='SU', largeur=1280, hauteur=860, chemin='/application/verrou/', section='administration',
         alt="Écran Verrouillage de l'application : état Déverrouillée et bouton Verrouiller l'application.",
         pastilles=[('#contenu .verrou-etat', None), ('#contenu .bouton', "Verrouiller")]),
]

# ---------------------------------------------------------------- client DevTools minimal (WebSocket, bibliothèque standard)
class WebSocket:
    def __init__(self, url):
        reste = url.split('://', 1)[1]
        hote, _, chemin = reste.partition('/')
        nom, _, port = hote.partition(':')
        self.s = socket.create_connection((nom, int(port)), timeout=60)
        cle = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f'GET /{chemin} HTTP/1.1\r\nHost: {hote}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                        f'Origin: http://{hote}\r\n'  # seule origine admise par --remote-allow-origins (pas de joker *)
                        f'Sec-WebSocket-Key: {cle}\r\nSec-WebSocket-Version: 13\r\n\r\n').encode())
        reponse = b''
        while b'\r\n\r\n' not in reponse:
            reponse += self.s.recv(1)
        if b' 101 ' not in reponse.split(b'\r\n', 1)[0]:
            raise RuntimeError(reponse.decode(errors='replace'))

    def _lire(self, n):
        donnees = b''
        while len(donnees) < n:
            bloc = self.s.recv(n - len(donnees))
            if not bloc:
                raise ConnectionError('WebSocket fermé')
            donnees += bloc
        return donnees

    def envoyer(self, texte, opcode=1):
        charge = texte.encode() if isinstance(texte, str) else texte
        masque = os.urandom(4)
        n = len(charge)
        tete = bytes([0x80 | opcode])
        if n < 126:
            tete += bytes([0x80 | n])
        elif n < 65536:
            tete += bytes([0x80 | 126]) + struct.pack('>H', n)
        else:
            tete += bytes([0x80 | 127]) + struct.pack('>Q', n)
        self.s.sendall(tete + masque + bytes(b ^ masque[i % 4] for i, b in enumerate(charge)))

    def recevoir(self):
        morceaux = []
        while True:
            b1, b2 = self._lire(2)
            opcode, n = b1 & 0x0F, b2 & 0x7F
            if n == 126:
                n = struct.unpack('>H', self._lire(2))[0]
            elif n == 127:
                n = struct.unpack('>Q', self._lire(8))[0]
            charge = self._lire(n)
            if opcode == 9:
                self.envoyer(charge, opcode=10)
                continue
            if opcode == 8:
                raise ConnectionError('WebSocket fermé par Chrome')
            morceaux.append(charge)
            if b1 & 0x80:
                return b''.join(morceaux).decode()


class Chrome:
    def __init__(self, ws_url):
        self.ws, self.n = WebSocket(ws_url), 0

    def __call__(self, methode, **params):
        self.n += 1
        ident = self.n
        self.ws.envoyer(json.dumps({'id': ident, 'method': methode, 'params': params}))
        while True:
            message = json.loads(self.ws.recevoir())
            if message.get('id') == ident:
                if 'error' in message:
                    raise RuntimeError(f'{methode} : {message["error"]}')
                return message.get('result', {})

    def js(self, expression):
        r = self('Runtime.evaluate', expression=expression, returnByValue=True, awaitPromise=True)
        if 'exceptionDetails' in r:
            raise RuntimeError(f'JS : {r["exceptionDetails"].get("exception", {}).get("description", r["exceptionDetails"])}')
        return r.get('result', {}).get('value')


OUTILS_JS = r'''
window.__trouve = function (sel, texte) {
  var els = Array.prototype.slice.call(document.querySelectorAll(sel)).filter(function (e) {
    var r = e.getBoundingClientRect(); var st = getComputedStyle(e);
    return r.width > 3 && r.height > 3 && st.visibility !== 'hidden' && (!texte || e.textContent.toLowerCase().indexOf(texte.toLowerCase()) !== -1);
  });
  return els[0] || null;
};
window.__masquer = function () {
  var motif = /(demo\.[a-z]+|[A-Za-z0-9._*\-]+@fenamordc\.hub)/g;
  var w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), liste = [];
  while (w.nextNode()) { if (motif.test(w.currentNode.nodeValue)) { liste.push(w.currentNode); } motif.lastIndex = 0; }
  liste.forEach(function (n) { n.nodeValue = n.nodeValue.replace(motif, '••••••••'); });
  document.querySelectorAll('input').forEach(function (i) { if (motif.test(i.value)) { i.value = '••••••••'; } motif.lastIndex = 0; });
  return liste.length;
};
true;
'''

STYLE_CAPTURE = ('*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important}'
                 '.chargement,.bulles{display:none!important}')


def attendre_page(c, delai=0.4):
    for _ in range(100):
        if c.js("document.readyState === 'complete' && !document.querySelector('.htmx-request') && !document.body.classList.contains('htmx-request')"):
            break
        time.sleep(0.1)
    c.js('document.fonts ? document.fonts.ready.then(function(){return true}) : true')
    time.sleep(delai)


def aller(c, url):
    c('Page.navigate', url=url)
    time.sleep(0.3)
    attendre_page(c)
    c.js(OUTILS_JS)
    c.js(f"(function(){{var s=document.createElement('style');s.textContent={json.dumps(STYLE_CAPTURE)};document.head.appendChild(s);return true}})()")


def connecter(c, base, compte, mdp):
    c('Network.clearBrowserCookies')
    aller(c, f'{base}/connexion/')
    if compte is None:
        return
    c.js(f"""(function(){{document.getElementById('id_username').value={json.dumps(compte)};
        document.getElementById('id_password').value={json.dumps(mdp)};
        var f=document.getElementById('id_username').form; f.requestSubmit(f.querySelector('button[type=submit]')); return true}})()""")
    time.sleep(1.2)
    attendre_page(c)
    if '/connexion/' in c.js('location.pathname'):
        raise RuntimeError(f'Connexion refusée pour {compte}')


def webp(png, largeur_finale=None):
    from PIL import Image
    image = Image.open(io.BytesIO(png)).convert('RGB')
    echelle = 1.0
    while True:
        img = image if echelle == 1.0 else image.resize((round(image.width * echelle), round(image.height * echelle)), Image.LANCZOS)
        for qualite in (82, 76, 70, 64, 58, 52, 46):
            tampon = io.BytesIO()
            img.save(tampon, 'WEBP', quality=qualite, method=6)
            if tampon.tell() <= POIDS_MAX:
                return tampon.getvalue(), img.width, img.height, qualite
        echelle *= 0.9


def capturer(c, base, cap, ids):
    mobile = cap['largeur'] < 576
    c('Emulation.setDeviceMetricsOverride', width=cap['largeur'], height=cap['hauteur'], deviceScaleFactor=1, mobile=mobile)
    chemin = cap['chemin']
    for cle, valeur in ids.items():
        if isinstance(valeur, list):
            valeur = '&'.join(f'm={v}' for v in valeur)
        chemin = chemin.replace('{' + cle + '}', str(valeur))
    if '{' in chemin:
        raise RuntimeError(f'{cap["id"]} : identifiant manquant dans {chemin}')
    aller(c, base + chemin)
    for etape in cap.get('actions', []):
        if etape[0] == 'clic':
            ok = c.js(f"(function(){{var e=__trouve({json.dumps(etape[1])},{json.dumps(etape[2])}); if(!e) return false; e.click(); return true}})()")
            if not ok:
                raise RuntimeError(f'{cap["id"]} : rien à cliquer pour {etape[1:]}')
            time.sleep(0.3)
            attendre_page(c, 0.2)
        elif etape[0] == 'cocher':
            c.js(f"(function(){{var l=document.querySelectorAll({json.dumps(etape[1])}); for(var i=0;i<Math.min({etape[2]},l.length);i++){{l[i].click()}} return l.length}})()")
        elif etape[0] == 'attendre':
            time.sleep(etape[1] / 1000)
        elif etape[0] == 'defiler':
            ok = c.js(f"(function(){{var e=__trouve({json.dumps(etape[1])},{json.dumps(etape[2])}); if(!e) return false; document.documentElement.style.scrollBehavior='auto'; window.scrollTo({{top: Math.max(0, e.getBoundingClientRect().top + scrollY - 80), behavior: 'instant'}}); return true}})()")
            if not ok:
                raise RuntimeError(f'{cap["id"]} : rien à faire défiler pour {etape[1:]}')
            time.sleep(0.4)
    c.js(OUTILS_JS)
    c.js('__masquer()')
    time.sleep(0.2)
    # Zone rognée
    zone = cap.get('zone') or ('fenetre' if mobile else '.corps')
    if zone == 'fenetre':
        x, y, l, h = 0, 0, cap['largeur'], cap['hauteur']
    else:
        r = c.js(f"(function(){{var e=__trouve({json.dumps(zone)},null); if(!e) return null; var r=e.getBoundingClientRect(); return [r.left,r.top,r.width,r.height]}})()")
        if not r:
            raise RuntimeError(f'{cap["id"]} : zone {zone} introuvable')
        marge = 12 if zone != '.corps' else 0
        x, y = max(0, r[0] - marge), max(0, r[1] - marge)
        l = min(cap['largeur'] - x, r[2] + 2 * marge)
        h = min(cap['hauteur'] - y, r[3] + 2 * marge)
    # Pastilles : coin haut gauche de chaque zone, en % de l'image rognée
    pastilles = []
    for n, (sel, texte) in enumerate(cap.get('pastilles', []), start=1):
        r = c.js(f"(function(){{var e=__trouve({json.dumps(sel)},{json.dumps(texte)}); if(!e) return null; var r=e.getBoundingClientRect(); return [r.left,r.top,r.width,r.height]}})()")
        if not r:
            raise RuntimeError(f'{cap["id"]} : zone numérotée {n} introuvable ({sel}, {texte})')
        if r[1] - y > h - 10 or r[1] + r[3] - y < 0 or r[0] - x > l - 10:
            raise RuntimeError(f'{cap["id"]} : zone numérotée {n} hors de l’image (agrandir la hauteur ou faire défiler)')
        px = min(max(r[0] - x + 4, 14), l - 14)
        py = min(max(r[1] - y + 4, 14), h - 14)
        if not (0 <= px <= l and 0 <= py <= h):
            raise RuntimeError(f'{cap["id"]} : zone numérotée {n} hors de l\'image')
        pastilles.append({'n': n, 'x': round(100 * px / l, 2), 'y': round(100 * py / h, 2)})
    dx, dy = c.js('[scrollX, scrollY]')
    png = base64.b64decode(c('Page.captureScreenshot', format='png',
                              clip={'x': x + dx, 'y': y + dy, 'width': l, 'height': h, 'scale': 1})['data'])
    donnees, w, hh, qualite = webp(png)
    (SORTIE / f'{cap["id"]}.webp').write_bytes(donnees)
    print(f'  {cap["id"]}.webp  {w} x {hh}  {len(donnees) // 1024} Ko  (qualité {qualite})')
    return {'fichier': f'{cap["id"]}.webp', 'largeur': w, 'hauteur': hh, 'role': cap['role'] or '', 'section': cap['section'],
            'alt': cap['alt'], 'pastilles': pastilles}


def chemin_chrome():
    for p in (os.environ.get('CHROME'), r'C:\Program Files\Google\Chrome\Application\chrome.exe',
              r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe', '/usr/bin/google-chrome', '/usr/bin/chromium'):
        if p and Path(p).exists():
            return p
    sys.exit('Chrome introuvable : définir la variable CHROME.')


def arreter(proc):
    """Arrête CE processus (et ses enfants) par son PID ; jamais les autres Chrome de la machine."""
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(8)
    except subprocess.TimeoutExpired:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'], capture_output=True)
        else:
            proc.kill()


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--ids', nargs='*', help='identifiants des captures à refaire (défaut : toutes)')
    parser.add_argument('--garder', action='store_true', help='ne pas effacer le dossier de travail')
    args = parser.parse_args()
    choisies = [c for c in CAPTURES if not args.ids or c['id'] in args.ids]
    if not choisies:
        sys.exit('Aucune capture ne correspond.')
    SORTIE.mkdir(exist_ok=True)

    travail = Path(tempfile.mkdtemp(prefix='fenamo-captures-'))
    assert WEB_APP not in travail.parents, 'le dossier de travail doit être hors du dépôt'
    serveur = chrome = None
    try:
        # 1. Copie de la base (lecture seule) et des fichiers
        source = sqlite3.connect(f'file:{(WEB_APP / "db.sqlite3").as_posix()}?mode=ro', uri=True)
        copie = sqlite3.connect(travail / 'copie.sqlite3')
        source.backup(copie)
        source.close(); copie.close()
        for dossier in ('media', 'media_prive'):  # vides : les fichiers de l'utilisateur ne sont jamais copiés (voir PREPARATION)
            (travail / dossier).mkdir()
        env = dict(os.environ, DATABASE_URL=f'sqlite:///{(travail / "copie.sqlite3").as_posix()}', DEBUG='True',
                   MEDIA_ROOT=(travail / 'media').as_posix(), PRIVATE_MEDIA_ROOT=(travail / 'media_prive').as_posix(),
                   SITE_PUBLIC_URL=SITE_FICTIF, PYTHONIOENCODING='utf-8')
        print('Base de travail :', travail / 'copie.sqlite3')

        # 2. Préparation de la copie
        r = subprocess.run([sys.executable, 'manage.py', 'shell', '-c', PREPARATION], cwd=WEB_APP, env=env,
                           capture_output=True, text=True, encoding='utf-8')
        ligne = [l for l in r.stdout.splitlines() if l.startswith('JSON:')]
        if r.returncode or not ligne:
            sys.exit(f'Préparation impossible :\n{r.stdout}\n{r.stderr}')
        for l in r.stdout.splitlines():
            if l.startswith(('NON SUPPRIME', 'AXES')):
                print(' ', l)
        prep = json.loads(ligne[0][5:])
        mdp, ids = prep['mdp'], prep['ids']
        print('Objets de démonstration :', {k: v for k, v in ids.items()})

        # 3. Serveur sur la copie
        serveur = subprocess.Popen([sys.executable, 'manage.py', 'runserver', f'127.0.0.1:{PORT_APP}', '--noreload'], cwd=WEB_APP, env=env,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = f'http://127.0.0.1:{PORT_APP}'
        for _ in range(60):
            try:
                urllib.request.urlopen(base + '/connexion/', timeout=2)
                break
            except Exception:
                if serveur.poll() is not None:  # serveur arrêté (dépendance manquante, réglage…) : inutile d'attendre
                    break
                time.sleep(0.5)
        else:
            sys.exit(f'Le serveur Django ne répond pas sur {base} (lancer manage.py check avec les mêmes variables).')
        if serveur.poll() is not None:
            sys.exit(f'Le serveur Django s’est arrêté au démarrage (code {serveur.returncode}) : lancer manage.py check.')
        print('Serveur Django, PID', serveur.pid)

        # 4. Chrome
        chrome = subprocess.Popen([chemin_chrome(), '--headless=new', f'--remote-debugging-port={PORT_CHROME}', f'--remote-allow-origins=http://127.0.0.1:{PORT_CHROME}',
                                   f'--user-data-dir={travail / "profil"}', '--no-first-run', '--no-default-browser-check',
                                   '--disable-gpu', '--hide-scrollbars', '--lang=fr-FR', 'about:blank'],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print('Chrome, PID', chrome.pid)
        cible = None
        for _ in range(60):
            try:
                cibles = json.load(urllib.request.urlopen(f'http://127.0.0.1:{PORT_CHROME}/json/list', timeout=2))
                cible = next(t for t in cibles if t['type'] == 'page')
                break
            except Exception:
                time.sleep(0.5)
        c = Chrome(cible['webSocketDebuggerUrl'])
        c('Page.enable'); c('Network.enable'); c('Runtime.enable')
        c('Emulation.setEmulatedMedia', features=[{'name': 'prefers-color-scheme', 'value': 'light'},
                                                  {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
        c('Page.addScriptToEvaluateOnNewDocument', source="try{localStorage.setItem('fn-theme','clair')}catch(e){}")

        manifeste_chemin = SORTIE / 'captures.json'
        manifeste = json.loads(manifeste_chemin.read_text(encoding='utf-8')) if manifeste_chemin.exists() else {'captures': {}}
        role_courant = 'aucun'
        erreurs = []
        for cap in sorted(choisies, key=lambda k: k['role'] or ''):
            if cap['role'] != role_courant:
                compte = f'demo.{cap["role"].lower()}' if cap['role'] else None
                c('Emulation.setDeviceMetricsOverride', width=1280, height=900, deviceScaleFactor=1, mobile=False)
                connecter(c, base, compte, mdp.get(compte))
                role_courant = cap['role']
                print('Rôle', cap['role'] or '(déconnecté)')
            try:
                manifeste['captures'][cap['id']] = capturer(c, base, cap, ids)
            except RuntimeError as erreur:
                erreurs.append(str(erreur))
                print('  ÉCHEC', erreur)
                if args.garder:  # page telle qu'elle était, pour trouver le bon sélecteur
                    (travail / f'echec-{cap["id"]}.html').write_text(c.js('document.documentElement.outerHTML') or '', encoding='utf-8')
        connues = {k['id'] for k in CAPTURES}
        for ancien in [k for k in manifeste['captures'] if k not in connues]:  # capture retirée de la liste : image et entrée effacées
            del manifeste['captures'][ancien]
            (SORTIE / f'{ancien}.webp').unlink(missing_ok=True)
        manifeste['genere_le'] = date.today().isoformat()
        manifeste['captures'] = dict(sorted(manifeste['captures'].items()))
        manifeste_chemin.write_text(json.dumps(manifeste, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        print(len(choisies) - len(erreurs), 'captures sur', len(choisies), ';', manifeste_chemin)
        if erreurs:
            print('À corriger (écran changé ou zone renommée) :', *erreurs, sep='\n  ')
            sys.exit(1)
    finally:
        arreter(chrome)
        arreter(serveur)
        if args.garder:
            print('Dossier de travail gardé :', travail)
        else:
            shutil.rmtree(travail, ignore_errors=True)


if __name__ == '__main__':
    main()
