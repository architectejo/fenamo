"""Jeu de données FICTIVES de démonstration et de test : associations membres, membres, engins, communiqués, une demande d'adhésion,
comptes de chaque rôle, tarifs (F-66).

AUCUNE donnée réelle : les valeurs sont tirées au hasard (graine fixe, donc reproductibles) dans de petites listes de prénoms et de noms
courants ; téléphones sur le préfixe « 00 » (aucun opérateur ne l'utilise), e-mails en ``.invalid`` (réservé par la RFC 2606), plaques,
châssis, moteurs et pièces préfixés ``DM`` / ``DEMO``. Les images (photos, logos) sont générées ici, jamais copiées.

MARQUAGE (c'est lui qui permet la purge, et rien d'autre) :
  comptes ``demo.*`` ; membres dont l'idf commence par ``DEMO`` ; associations dont le numéro de justice commence par ``DEMO`` ;
  engins dont le numéro de châssis commence par ``DEMO`` ; communiqués et notifications dont le titre commence par ``[DEMO]`` ;
  antennes (seulement si aucune n'existe) dont le code commence par ``DEMO`` ; tarifs dont la référence de décision commence par ``[DEMO]``.

Les 27 coordinations et les antennes EXISTANTES sont utilisées telles quelles : elles ne sont jamais modifiées ni supprimées.
Les mots de passe temporaires sont tirés avec ``secrets`` et RETOURNÉS dans le bilan (affichage unique) : jamais écrits en fichier.
"""
import io
import logging
import random
from dataclasses import dataclass, field
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from PIL import Image, ImageDraw, ImageFont

from compte import roles
from compte.models import JournalAction, Nomination
from compte.services.comptes import creer_compte
from compte.services.nominations import creer_nomination
from coptapp.models import (Antenne, AssociationMembre, Communique, Famille, HistoriqueEtatMembre, Membre, Moto, Notification, Paiement, Province, Reaction, TarifFrais)
from coptapp.services.engins import enregistrer_engin
from coptapp.services.tarifs import fixer_tarif, tarif_en_vigueur

logger = logging.getLogger(__name__)

PREFIXE = 'DEMO'
PREFIXE_TITRE = '[DEMO]'
PREFIXE_COMPTE = 'demo.'
IDF_MOBILE = 'DEMO-MOB'
GRAINE_DEFAUT = 2026
BORNE_MAX = 5000

PRENOMS_H = ['Jean-Pierre', 'Patrick', 'Joseph', 'Didier', 'Emmanuel', 'Christian', 'Papy', 'Fiston', 'Trésor', 'Blaise', 'Serge',
             'Dieudonné', 'Héritier', 'Gloire', 'Jonathan', 'Alain', 'Freddy', 'Bienvenu', 'Rodrigue', 'Césaire', 'Prince', 'Merveille',
             'Désiré', 'Olivier', 'Junior', 'Ghislain', 'Narcisse', 'Théodore', 'Aimé', 'Landry']
PRENOMS_F = ['Mireille', 'Espérance', 'Jolie', 'Chantal', 'Nadège', 'Grâce', 'Rachel', 'Solange', 'Francine', 'Béatrice']
NOMS = ['Kabongo', 'Mukendi', 'Ilunga', 'Tshibangu', 'Kasongo', 'Mbuyi', 'Ngoy', 'Kalala', 'Mutombo', 'Banza', 'Lumbala', 'Kapend',
        'Nsimba', 'Makiese', 'Mbemba', 'Bolamba', 'Lokonda', 'Wetshi', 'Mapendo', 'Safari', 'Bahati', 'Kambale', 'Muhindo', 'Kitenge',
        'Ngalula', 'Mwanza', 'Tshimanga', 'Kazadi', 'Lukusa', 'Mbala', 'Nzuzi', 'Kimbembe', 'Bwanga', 'Lubanza', 'Ekofo', 'Mputu',
        'Masudi', 'Amani', 'Katembo', 'Sivi']
LIEUX = ['Kinshasa', 'Lubumbashi', 'Goma', 'Kisangani', 'Mbuji-Mayi', 'Kananga', 'Bukavu', 'Matadi', 'Kolwezi', 'Mbandaka']
GROUPES = ['Motocyclistes', 'Taximen', 'Motards', 'Conducteurs de moto']
QUALIFICATIFS = ['Unis', 'Solidaires', 'du Progrès', 'de la Paix', 'Fraternels', 'Debout']
MARQUES = [('TVS', 'Rouge'), ('Bajaj', 'Noire'), ('Haojue', 'Bleue'), ('Yamaha', 'Noire'), ('Honda', 'Rouge'), ('Lifan', 'Verte')]
TARIFS_DEMO = [('enregistrement', 50000), ('adhesion', 25000), ('carte', 5000), ('numerotation', 10000), ('cotisation', 12000)]
QUALITES_PROPRIETAIRE = ('PROPRIETAIRE', 'MOTARD ET PROPRIETAIRE')  # valeurs du formulaire de membre
QUALITES = ['fondateur', 'cofondateur', 'effectif', 'sympathisant', 'honneur']
# Cycles : tous les états sont présents dès qu'il y a assez de lignes ; l'ordre est mélangé par la graine.
ETATS_ASSOCIATION = ['actif', 'actif', 'actif', 'valide_province', 'saisi', 'renvoye']
ETATS_MEMBRE = ['actif', 'actif', 'actif', 'actif', 'saisi', 'valide_antenne', 'valide_province', 'renvoye', 'a_renouveler', 'supprime']
POIDS_ENGIN = [('actif', 50), ('saisi', 10), ('valide_antenne', 8), ('valide_province', 8), ('renvoye', 6), ('a_renouveler', 12), ('supprime', 6)]
COULEURS = [(200, 80, 60), (60, 120, 190), (70, 150, 90), (210, 160, 50), (130, 90, 170), (90, 90, 90)]


class ErreurDemo(Exception):
    """Préalable manquant (coordinations non chargées…) : message affichable tel quel."""


@dataclass
class Bilan:
    graine: int = GRAINE_DEFAUT
    crees: dict = field(default_factory=dict)
    ignores: list = field(default_factory=list)  # (objet, raison) : rien n'est corrigé au hasard, tout est dit
    secrets: list = field(default_factory=list)  # (identifiant, libellé du rôle, mot de passe temporaire) : AFFICHAGE UNIQUE

    def compter(self, nom, n=1):
        self.crees[nom] = self.crees.get(nom, 0) + n


# ------------------------------------------------------------------ marquage et purge

def _comptes_demo():
    return get_user_model().objects.filter(username__startswith=PREFIXE_COMPTE)


def demo_presente():
    """Vrai si au moins un objet marqué existe (la commande est alors sans effet, sauf --reinitialiser)."""
    return (_comptes_demo().exists() or Membre.objects.filter(idf__startswith=PREFIXE).exists()
            or AssociationMembre.objects.filter(num_justice__startswith=PREFIXE).exists()
            or Moto.objects.filter(num_chassie__startswith=PREFIXE).exists())


@transaction.atomic
def purger_demo():
    """Supprime UNIQUEMENT les objets marqués (voir l'en-tête), dans l'ordre qui respecte les clés RESTRICT. Les fichiers (photos, logos)
    partent avec leurs lignes (signal post_delete). Retourne les effectifs supprimés."""
    comptes = _comptes_demo()
    resultat = {}

    def supprimer(nom, queryset):
        resultat[nom] = queryset.count()
        queryset.delete()

    supprimer('communiqués', Communique.objects.filter(Q(titre__startswith=PREFIXE_TITRE) | Q(user__in=comptes)))
    supprimer('notifications', Notification.objects.filter(Q(titre__startswith=PREFIXE_TITRE) | Q(membre__idf__startswith=PREFIXE)
                                                           | Q(user__in=comptes)))
    supprimer('engins', Moto.objects.filter(num_chassie__startswith=PREFIXE))
    # Traces du parcours de test qui RETIENNENT (RESTRICT) une association, un membre ou un compte de démo : on ne retire que celles qui
    # se rattachent à un objet marqué.
    associations = AssociationMembre.objects.filter(num_justice__startswith=PREFIXE)
    membres = Membre.objects.filter(idf__startswith=PREFIXE)
    supprimer('paiements', Paiement.objects.filter(association__in=associations))
    supprimer('nominations', Nomination.objects.filter(Q(compte__in=comptes) | Q(association__in=associations) | Q(membre__in=membres)))
    supprimer('familles', Famille.objects.filter(Q(membre__in=membres) | Q(user__in=comptes)))
    supprimer('réactions', Reaction.objects.filter(Q(membre__in=membres) | Q(user__in=comptes)))
    supprimer('lignes du journal', JournalAction.objects.filter(auteur__in=comptes))
    supprimer("historique des états", HistoriqueEtatMembre.objects.filter(membre__in=membres))  # (aussi supprimé en cascade avec les membres)
    supprimer('comptes', comptes)
    supprimer('membres', Membre.objects.filter(idf__startswith=PREFIXE))
    supprimer('associations membres', AssociationMembre.objects.filter(num_justice__startswith=PREFIXE))
    supprimer('antennes de démo', Antenne.objects.filter(code__startswith=PREFIXE))
    supprimer('tarifs', TarifFrais.objects.filter(decision_reference__startswith=PREFIXE_TITRE))
    return resultat


# ------------------------------------------------------------------ images générées (légères, jamais copiées)

def _police(taille):
    try:
        return ImageFont.load_default(size=taille)
    except TypeError:  # Pillow ancien : police fixe
        return ImageFont.load_default()


def image_fictive(rng, texte, cote=120, rond=False):
    """Image de substitution : fond uni et initiales. JPEG (photo) ou PNG avec disque (logo) ; quelques Ko."""
    fond = rng.choice(COULEURS)
    image = Image.new('RGB', (cote, cote), (240, 240, 240) if rond else fond)
    dessin = ImageDraw.Draw(image)
    if rond:
        dessin.ellipse((6, 6, cote - 6, cote - 6), fill=fond)
    police = _police(cote // 3)
    boite = dessin.textbbox((0, 0), texte, font=police)
    dessin.text(((cote - (boite[2] - boite[0])) / 2 - boite[0], (cote - (boite[3] - boite[1])) / 2 - boite[1]), texte,
                fill=(255, 255, 255), font=police)
    tampon = io.BytesIO()
    if rond:
        image.save(tampon, 'PNG', optimize=True)
    else:
        image.save(tampon, 'JPEG', quality=55, optimize=True)
    return ContentFile(tampon.getvalue(), name='demo.png' if rond else 'demo.jpg')


# ------------------------------------------------------------------ génération

def _identite(rng):
    """(nom complet, genre) : prénom, nom et post-nom tirés au hasard (trois éléments : les collisions avec une personne réelle sont négligeables)."""
    feminin = rng.random() < 0.2
    prenom = rng.choice(PRENOMS_F if feminin else PRENOMS_H)
    return f'{prenom} {rng.choice(NOMS)} {rng.choice(NOMS)}'[:50], 'FEMME' if feminin else 'HOMME'  # valeurs des choix du formulaire de membre (D11)


def _telephone(n):
    return f'+243 00 000 {n:04d}'  # préfixe opérateur « 00 » : inexistant


class _Generateur:
    def __init__(self, graine, bilan):
        self.rng = random.Random(graine)
        self.bilan = bilan
        self.compteur = 0  # numérote téléphones, adresses électroniques et idf de façon continue

    # -- géographie
    def antennes(self):
        existantes = list(Antenne.objects.filter(coordination__isnull=False, coordination__code__isnull=False)
                          .exclude(code__startswith=PREFIXE).select_related('coordination').order_by('pk'))
        if existantes:
            return existantes
        coordinations = list(Province.objects.filter(code__isnull=False).order_by('ordre', 'pk')[:3])
        if not coordinations:
            raise ErreurDemo("Les coordinations provinciales ne sont pas chargées : lancez d'abord « python manage.py migrate ».")
        self.bilan.ignores.append(('antennes', "aucune antenne existante : 3 antennes de démo marquées DEMO créées"))
        creees = [Antenne.objects.create(coordination=c, nom=f'Antenne de démonstration {i + 1}', type='commune', code=f'{PREFIXE}-{c.code}-1')
                  for i, c in enumerate(coordinations)]
        self.bilan.compter('antennes de démo', len(creees))
        return creees

    # -- membres
    def membre(self, antenne, etat='saisi', idf=None, association=None, avec_photo=None, auteur=None):
        self.compteur += 1
        n = self.compteur
        rng = self.rng
        nom, genre = _identite(rng)
        if avec_photo is None:
            avec_photo = rng.random() < 0.7
        champs = {}
        if avec_photo:
            champs['photo'] = image_fictive(rng, ''.join(p[0] for p in nom.split()[:2]).upper())
        precedent = ''
        if etat == 'supprime':
            precedent = rng.choice(['saisi', 'valide_antenne', 'actif'])
        membre = Membre.objects.create(
            idf=idf or f'{PREFIXE}-{n:04d}', nom=nom, genre=genre, etat=etat, etat_precedent=precedent,
            motif_renvoi="Pièce illisible : à reprendre (donnée fictive)." if etat == 'renvoye' else '',
            date_naissance=date(1970 + rng.randrange(34), 1 + rng.randrange(12), 1 + rng.randrange(28)),
            lieux_naissance=rng.choice(LIEUX), etat_civil=rng.choice(['Celibataire', 'Marié(e)']),
            titre='MME' if genre == 'FEMME' else 'MR', fonction='Membre simple', comite='ANTENNE',
            telephone=_telephone(n), mail=f'membre{n:04d}@demo.invalid', adresse=f'Avenue de la Démonstration n°{1 + n % 90}',
            numero_carte_d_electeur=f'DEMO-EL-{n:05d}', permis=f'DEMO-P-{n:05d}', categorie='F' if genre == 'FEMME' else 'H',
            qualite=rng.choice(['PROPRIETAIRE', 'MOTARD ET PROPRIETAIRE']),
            code_parking=f'DEMO-PK-{1 + n % 9}', province=antenne.coordination, antenne=antenne, structure=association,
            user=auteur, **champs)
        return membre


def _nommer(compte_cree, role, membre=None, **perimetre):
    return creer_nomination(None, compte_cree, role, membre=membre, **perimetre)


def charger(graine=GRAINE_DEFAUT, associations=12, membres=60, engins=40, activer_paiement=False, etaler=True):
    """Crée le jeu de démonstration et retourne le ``Bilan`` (dont les mots de passe, à afficher une seule fois).

    Tout ou rien : une erreur annule la base (les fichiers déjà écrits sont à purger par ``purger_demo``). Ne vérifie pas DEBUG (c'est
    le rôle de la commande) ni l'idempotence (``demo_presente``)."""
    for nom, valeur in (('associations', associations), ('membres', membres), ('engins', engins)):
        if not 0 <= valeur <= BORNE_MAX:
            raise ErreurDemo(f'--{nom} doit être compris entre 0 et {BORNE_MAX}.')
    bilan = Bilan(graine=graine)
    with transaction.atomic():
        gen = _Generateur(graine, bilan)
        antennes = gen.antennes()
        a1 = antennes[0]
        comptes = _comptes_des_roles(gen, antennes, bilan)
        agent = comptes['AT']
        associations_creees = _associations(gen, antennes, associations, bilan)
        liste_membres = _membres(gen, antennes, associations_creees, membres, agent, bilan)
        _engins(gen, liste_membres, engins, agent, bilan)
        if etaler:
            _etaler_dans_le_temps(graine, bilan)
        _communiques(comptes['PR'], a1, bilan)
        _demande_en_cours(gen, a1, bilan)
        _tarifs(comptes['PR'], bilan)
        if activer_paiement:
            from virtrine.models import Config
            config = Config.instance()
            if not config.paiement_en_ligne_actif:
                config.paiement_en_ligne_actif = True
                config.save(update_fields=['paiement_en_ligne_actif'])
                bilan.compter('paiement en ligne activé (réglage du site, non purgé)')
    return bilan


def _comptes_des_roles(gen, antennes, bilan):
    a1 = antennes[0]
    comptes = {}
    libelles = roles.LIBELLES
    for code in ('PR', 'VN', 'VP', 'VA', 'AT'):
        membre = gen.membre(a1, etat='actif', idf=f'{PREFIXE}-{code}', avec_photo=True)
        compte, mdp = creer_compte(f'{PREFIXE_COMPTE}{code.lower()}', email=f'demo.{code.lower()}@demo.invalid', membre=membre)
        perimetre = {'VP': {'coordination': a1.coordination}, 'VA': {'antenne': a1}, 'AT': {'antenne': a1}}.get(code, {})
        _nommer(compte, getattr(roles, code), membre, **perimetre)
        comptes[code] = compte
        bilan.secrets.append((compte.username, str(libelles[code]), mdp))
        bilan.compter('membres porteurs de rôle')
    for code in ('VI', 'ED'):
        compte, mdp = creer_compte(f'{PREFIXE_COMPTE}{code.lower()}', email=f'demo.{code.lower()}@demo.invalid')
        _nommer(compte, getattr(roles, code))
        comptes[code] = compte
        bilan.secrets.append((compte.username, str(libelles[code]), mdp))
    bilan.compter('comptes de démonstration', len(comptes))
    return comptes


def _associations(gen, antennes, n, bilan):
    rng = gen.rng
    etats = ETATS_ASSOCIATION[:]
    decalage = rng.randrange(len(etats))
    creees = []
    for i in range(1, n + 1):
        antenne = antennes[(i - 1) % len(antennes)]
        etat = etats[(i - 1 + decalage) % len(etats)]
        sigle = f'AD{i:02d}'
        responsable, _g = _identite(rng)
        association = AssociationMembre.objects.create(
            nom=f'Association démo {i:02d} des {rng.choice(GROUPES)} {rng.choice(QUALIFICATIFS)}', sigle=sigle,
            type_de_structure='PROVINCIALE', num_justice=f'{PREFIXE}-F92-{i:03d}', type_acte='f92',
            nom_responsable=responsable, phone=_telephone(9000 + i), email=f'association{i:02d}@demo.invalid',
            adresse=f'Avenue de la Démonstration n°{i}', ville_siege=antenne.coordination.nom, adresse_siege=f'Rue de l\'Exemple n°{i}',
            antenne=antenne, province=antenne.coordination, qualite=rng.choice(QUALITES), statut_charte='active', etat=etat,
            motif_renvoi="Statuts illisibles : à reprendre (donnée fictive)." if etat == 'renvoye' else '',
            verif_statuts=etat in ('valide_province', 'actif'), verif_agrement=etat in ('valide_province', 'actif'),
            verif_adresse=etat in ('valide_province', 'actif'), verif_paiement=etat in ('valide_province', 'actif'),
            logo=image_fictive(rng, sigle[:2], cote=128, rond=True) if i % 2 else None)
        creees.append(association)
    bilan.compter('associations membres', len(creees))
    return creees


def _membres(gen, antennes, associations, n, agent, bilan):
    rng = gen.rng
    liste = []
    etats = ETATS_MEMBRE[:]
    rng.shuffle(etats)
    for i in range(n):
        etat = etats[i % len(etats)]
        association = rng.choice(associations) if associations and rng.random() < 0.8 else None  # ~20 % hors association
        antenne = association.antenne if association else rng.choice(antennes)
        membre = gen.membre(antenne, etat=etat, association=association, auteur=agent)
        liste.append(membre)
    for membre in liste:  # quelques demandes de suppression en cours sur des membres actifs
        if membre.etat == 'actif' and rng.random() < 0.08:
            Membre.objects.filter(pk=membre.pk).update(suppression_demandee=True, motif_suppression="Fiche en double (donnée fictive).")
            bilan.compter('demandes de suppression en cours')
    mobile = next((m for m in liste if m.etat == 'actif'), None)
    if mobile is not None:  # un membre pour l'espace /mob/ : mot de passe HACHÉ, valeur en clair retournée une seule fois
        from compte.services.comptes import mot_de_passe_temporaire
        mdp = mot_de_passe_temporaire()
        Membre.objects.filter(pk=mobile.pk).update(idf=IDF_MOBILE, password=make_password(mdp))
        bilan.secrets.append((IDF_MOBILE, 'Membre (espace /mob/)', mdp))
    bilan.compter('membres', len(liste))
    return liste


def _engins(gen, membres, n, agent, bilan):
    rng = gen.rng
    proprietaires = [m for m in membres if m.etat != 'supprime' and m.province_id]
    if n and not proprietaires:
        bilan.ignores.append(('engins', "aucun membre pouvant posséder un engin : aucun engin créé"))
        return
    etats, poids = zip(*POIDS_ENGIN)
    aujourdhui = timezone.localdate()
    for k in range(1, n + 1):
        etat = rng.choices(etats, poids)[0]
        marque, couleur = MARQUES[rng.randrange(len(MARQUES))]
        donnees = {'num_plaque': f'DM{k:04d}ZZ', 'num_moteur': f'{PREFIXE}-MO-{k:05d}', 'num_chassie': f'{PREFIXE}-CH-{k:05d}',
                   'marque': marque, 'couleur': couleur, 'etat': etat, 'is_delete': etat == 'supprime',
                   'type_engin': 'tricycle' if rng.random() < 0.25 else 'moto'}
        proprietaire = rng.choice(proprietaires)
        engin = enregistrer_engin(proprietaire, agent, donnees)
        if proprietaire.qualite not in QUALITES_PROPRIETAIRE:  # qui possède un engin est propriétaire (ou motard et propriétaire), jamais « motard » seul
            proprietaire.qualite = rng.choice(QUALITES_PROPRIETAIRE)
            Membre.objects.filter(pk=proprietaire.pk).update(qualite=proprietaire.qualite)
        if etat == 'a_renouveler':  # identification annuelle échue
            Moto.objects.filter(pk=engin.pk).update(abonnement=aujourdhui - timedelta(days=rng.randrange(10, 200)))
    bilan.compter('engins', n)


def _communiques(pr, antenne, bilan):
    textes = [('Réunion du comité national', "Le comité national se réunit le mois prochain (communiqué fictif de démonstration).", {}),
              ('Campagne d\'identification', "La campagne annuelle d'identification des engins est ouverte (communiqué fictif).",
               {'province': antenne.coordination}),
              ('Rappel aux membres de l\'antenne', "Pensez à vérifier vos coordonnées sur votre fiche (communiqué fictif).",
               {'province': antenne.coordination, 'antenne': antenne}),
              ('Ancien communiqué', "Communiqué plus ancien, déjà lu par la plupart (donnée fictive).", {})]
    maintenant = timezone.now()
    for i, (titre, message, cible) in enumerate(textes):
        Communique.objects.create(user=pr, titre=f'{PREFIXE_TITRE} {titre}', message=message, publie_le=maintenant - timedelta(days=i * 20), **cible)
    bilan.compter('communiqués', len(textes))


def _demande_en_cours(gen, antenne, bilan):
    """Deux demandes d'adhésion « venues du site », AVEC leurs pièces (PNG fictifs) : l'une à l'état saisi (la coordination la traite), l'autre
    validée par la coordination avec les quatre pièces cochées (le national peut l'accepter). Valeurs des listes du formulaire (D11)."""
    for numero, etat in ((1, 'saisi'), (2, 'valide_province')):
        cochees = etat == 'valide_province'
        AssociationMembre.objects.create(
            nom=f"Association démo {numero} en demande d'adhésion", sigle=f'ADDEM{numero}', type_de_structure='PROVINCIALE',
            num_justice=f'{PREFIXE}-F92-DEM{numero:02d}', type_acte='f92', nom_responsable=_identite(gen.rng)[0], phone=_telephone(9500 + numero),
            email=f'demande{numero}@demo.invalid', mail_demandeur=f'demandeur{numero}@demo.invalid', adresse='Avenue de la Démonstration n°0',
            ville_siege=antenne.coordination.nom, adresse_siege="Rue de l'Exemple n°0", antenne=antenne, province=antenne.coordination,
            origine='site', etat=etat, charte_acceptee_le=timezone.now(),
            piece_statuts=image_fictive(gen.rng, 'ST', cote=160, rond=True), piece_agrement=image_fictive(gen.rng, 'AG', cote=160, rond=True),
            piece_paiement=image_fictive(gen.rng, 'PA', cote=160, rond=True),
            verif_statuts=cochees, verif_agrement=cochees, verif_adresse=cochees, verif_paiement=cochees)
    bilan.compter("demandes d'adhésion en cours", 2)


def _tarifs(pr, bilan):
    """Un montant par type de frais (F-66), SEULEMENT s'il n'y en a pas déjà un en vigueur : un tarif réel n'est jamais touché."""
    aujourdhui = timezone.localdate()
    for type_frais, montant in TARIFS_DEMO:
        if tarif_en_vigueur(type_frais, aujourdhui) is not None:
            bilan.ignores.append((f'tarif {type_frais}', 'un montant est déjà en vigueur : conservé'))
            continue
        try:
            fixer_tarif(pr, type_frais, montant, aujourdhui, decision_reference=f'{PREFIXE_TITRE} montant fictif')
        except (PermissionDenied, ValidationError) as erreur:
            bilan.ignores.append((f'tarif {type_frais}', f'refusé par le service : {erreur}'))
            continue
        bilan.compter('tarifs')


# ------------------------------------------------------------------ étalement dans le temps (graphique du circuit)

JOURS_ETALEMENT = 180  # ~6 mois
PARCOURS = {  # états traversés, dans l'ordre, pour atteindre l'état final
    'saisi': ['saisi'],
    'valide_antenne': ['saisi', 'valide_antenne'],
    'valide_province': ['saisi', 'valide_antenne', 'valide_province'],
    'actif': ['saisi', 'valide_antenne', 'valide_province', 'actif'],
    'a_renouveler': ['saisi', 'valide_antenne', 'valide_province', 'actif', 'a_renouveler'],
}


def _parcours(rng, etat, precedent):
    """Suite d'états du membre jusqu'à son état final : le circuit complet, un renvoi (parfois après un retour à « saisi »), une suppression
    (après le parcours de l'état d'avant la suppression)."""
    if etat == 'renvoye':
        return ['saisi', 'valide_antenne', 'saisi', 'renvoye'] if rng.random() < 0.4 else ['saisi', 'renvoye']
    if etat == 'supprime':
        return PARCOURS.get(precedent, PARCOURS['saisi']) + ['supprime']
    return PARCOURS[etat]


def _etaler_dans_le_temps(graine, bilan):
    """Donne aux membres de démo une histoire sur ~6 mois : date de création étalée, puis chaque étape à une date croissante (3 à 25 jours
    entre deux étapes, jamais dans le futur). Remplace l'historique d'états (un seul intervalle ouvert par membre, état final = ``Membre.etat``).
    Hasard distinct (graine + 1) : les autres données restent identiques à graine égale."""
    rng = random.Random(graine + 1)
    maintenant = timezone.now()
    membres = list(Membre.objects.filter(idf__startswith=PREFIXE).order_by('pk').values('pk', 'etat', 'etat_precedent'))
    HistoriqueEtatMembre.objects.filter(membre_id__in=[m['pk'] for m in membres]).delete()
    lignes = []
    for membre in membres:
        parcours = _parcours(rng, membre['etat'], membre['etat_precedent'])
        age = rng.randint(10, JOURS_ETALEMENT)  # jours depuis la création
        creation = maintenant - timedelta(days=age, hours=rng.randint(0, 20))
        ecarts = [rng.randint(3, 25) for _ in parcours[1:]]
        if sum(ecarts) > age - 1:  # tout doit tenir entre la création et aujourd'hui
            facteur = max(age - 1, 0) / sum(ecarts)
            ecarts = [e * facteur for e in ecarts]
        dates = [creation]
        for e in ecarts:
            dates.append(dates[-1] + timedelta(days=e))
        for i, etat in enumerate(parcours):
            lignes.append(HistoriqueEtatMembre(membre_id=membre['pk'], etat=etat, depuis=dates[i],
                                               jusqu_a=dates[i + 1] if i + 1 < len(parcours) else None))
        # Aucun champ d'état écrit : le hook de l'historique n'est pas déclenché.
        Membre.objects.filter(pk=membre['pk']).update(updated=creation, mise_a_jour=timezone.localtime(dates[-1]).date())
    HistoriqueEtatMembre.objects.bulk_create(lignes)
    bilan.compter("historiques d'états étalés sur 6 mois", len(membres))
