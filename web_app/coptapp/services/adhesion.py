"""Demande d'adhésion d'une association membre venue du site (F-12b), suivi public et paiement des frais.

- ``recevoir_demande_adhesion`` : une transaction crée l'association à l'état « saisi » (origine ``site``, référence de suivi aléatoire
  ``ADH-...``, pièces en stockage privé), journalise (F-70) et notifie le validateur d'antenne (repli : validateurs provinciaux). L'accusé par
  e-mail part après validation de la transaction ; un échec d'envoi est journalisé et ne bloque jamais la demande.
- ``suivre_demande`` : (référence, e-mail) -> état public ``recue | en_verification | renvoyee | acceptee``. Même ``DemandeIntrouvable`` si la
  référence est inconnue OU si l'e-mail ne correspond pas. Jamais de nom de validateur, ni de note interne.
- ``initier_paiement_adhesion`` : paiement des frais d'enregistrement et d'adhésion lié à la référence (409 si déjà payé).
- ``annoncer_decision`` : e-mail au demandeur à chaque décision du circuit (appelé par ``associations``), avec l'état PUBLIC seulement.
"""
import hmac
import logging
import re
from dataclasses import dataclass

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.utils import timezone

from compte.models import JournalAction
from compte.services.journal import journaliser
from coptapp.models import Antenne, AssociationMembre, Province
from coptapp.services.paiement import initier_paiement, normaliser_telephone, paiement_adhesion_recu
from coptapp.services.paiement.erreurs import TelephoneInvalide
from coptapp.validators import CHAMPS_PIECES_ASSOCIATION, valider_piece

journal = logging.getLogger(__name__)
TYPES_ACTE = ('f92', 'arrete')
PIECES_OBLIGATOIRES = ('piece_statuts', 'piece_agrement')  # le paiement (piece_paiement) est facultatif
LIMITES = {'nom': 255, 'sigle': 50, 'num_acte': 50, 'ville_siege': 100, 'adresse_siege': 255, 'nom_responsable': 255}
OBLIGATOIRES = ('nom', 'sigle', 'num_acte', 'ville_siege', 'adresse_siege', 'nom_responsable')
LIBELLES_ETATS = {'recue': 'reçue', 'en_verification': 'en cours de vérification', 'renvoyee': 'renvoyée pour correction', 'acceptee': 'acceptée'}


_TELEPHONE_CONTACT = re.compile(r'^\+243\d{8,15}$')


def normaliser_telephone_contact(telephone):
    """Téléphone de contact de la demande d'adhésion (D10) : ``+243`` suivi de 8 à 15 chiffres (espaces, points, tirets et parenthèses
    tolérés) ; None si invalide. Règle volontairement plus large que celle du paiement mobile (``normaliser_telephone``, 9 chiffres, premier
    non nul) : un numéro que le site accepte (9 chiffres) est toujours accepté ici."""
    nettoye = re.sub(r'[\s.\-()]', '', str(telephone or ''))
    return nettoye if _TELEPHONE_CONTACT.match(nettoye) else None


class DemandeInvalide(Exception):
    """Données refusées : HTTP 422. ``erreurs`` = {champ: message}."""

    def __init__(self, erreurs):
        super().__init__('; '.join(f'{c}: {m}' for c, m in erreurs.items()))
        self.erreurs = erreurs


class ActeDejaEnregistre(Exception):
    """Une association porte déjà ce numéro d'acte (F92 ou arrêté) : HTTP 409."""


class DemandeIntrouvable(Exception):
    """Référence inconnue OU e-mail non concordant : HTTP 404 (réponse identique dans les deux cas)."""


@dataclass(frozen=True)
class DemandeRecue:
    reference_suivi: str
    association: AssociationMembre


# ---------------------------------------------------------------- courriels

def _envoyer(destinataire, sujet, corps):
    """Envoie un e-mail ; un échec (SMTP, adresse refusée) est journalisé et NE BLOQUE JAMAIS l'appelant."""
    try:
        send_mail(sujet, corps, None, [destinataire], fail_silently=False)
        return True
    except Exception as erreur:  # SMTP indisponible, adresse refusée… : la demande reste valable
        journal.warning("Envoi d'e-mail impossible (%s) : %s", type(erreur).__name__, erreur)
        return False


def _signature():
    return "\n\nFENAMO-RDC — Unité, Discipline et Progrès"


def _apres_validation(fonction, *args):
    transaction.on_commit(lambda: fonction(*args))


def _mail_accuse(association):
    _envoyer(association.mail_demandeur, "FENAMO-RDC : votre demande d'adhésion est reçue",
             f"Bonjour,\n\nNous avons bien reçu la demande d'adhésion de l'association « {association.nom} ».\n\n"
             f"Votre référence de suivi : {association.reference_suivi}\n\n"
             "Conservez-la : avec cette adresse e-mail, elle vous permet de suivre l'avancement de votre demande sur le site." + _signature())


def _mail_decision(association, etat, motif):
    lignes = [f"Bonjour,\n\nVotre demande d'adhésion (référence {association.reference_suivi}) pour l'association « {association.nom} » est "
              f"{LIBELLES_ETATS[etat]}."]
    if etat == 'renvoyee' and motif:
        lignes.append(f'Motif : {motif}')
    if etat == 'acceptee':
        lignes.append("Bienvenue à la FENAMO-RDC.")
    lignes.append("Vous pouvez suivre votre demande sur le site avec votre référence et votre adresse e-mail.")
    _envoyer(association.mail_demandeur, f"FENAMO-RDC : demande d'adhésion {LIBELLES_ETATS[etat]}", '\n\n'.join(lignes) + _signature())


# ---------------------------------------------------------------- état public

def etat_public(association):
    """(état, niveau, motif) de la demande tel que le demandeur le voit. ``niveau`` : où en est le dossier (demandeur = à corriger,
    coordination, national ; vide une fois acceptée). Le motif n'existe que pour une demande RENVOYÉE au demandeur ; les renvois internes
    entre la coordination et le niveau national restent invisibles."""
    etat = association.etat
    if etat == 'actif':
        return 'acceptee', '', ''
    if etat == 'renvoye':
        return 'renvoyee', 'demandeur', association.motif_renvoi or ''
    if etat == 'valide_province':
        return 'en_verification', 'national', ''
    verifiee = association.motif_renvoi or any(getattr(association, c) for c in ('verif_statuts', 'verif_agrement', 'verif_adresse', 'verif_paiement'))
    return ('en_verification' if verifiee else 'recue'), 'coordination', ''


def annoncer_decision(association):
    """Après chaque décision du circuit (F-13 : validation ou renvoi) : e-mail au demandeur SI la demande vient du site. Il indique l'état
    PUBLIC (et le motif d'un renvoi au demandeur seulement). Envoyé après validation de la transaction ; ne bloque jamais."""
    if association.origine != 'site' or not association.mail_demandeur:
        return
    etat, _niveau, motif = etat_public(association)
    _apres_validation(_mail_decision, association, etat, motif)


# ---------------------------------------------------------------- réception

def _texte(donnees, champ):
    valeur = donnees.get(champ)
    return re.sub(r'\s+', ' ', valeur).strip() if isinstance(valeur, str) else ''


def _identifiant(valeur):
    try:
        return int(valeur) if not isinstance(valeur, bool) else None
    except (TypeError, ValueError):
        return None


def _valider_donnees(donnees, fichiers):
    """Retourne (valeurs nettoyées, erreurs). Aucune écriture."""
    erreurs, v = {}, {}
    for champ in OBLIGATOIRES:
        v[champ] = _texte(donnees, champ)
        if not v[champ]:
            erreurs[champ] = 'Ce champ est obligatoire.'
        elif len(v[champ]) > LIMITES[champ]:
            erreurs[champ] = f'{LIMITES[champ]} caractères au plus.'
    v['type_acte'] = _texte(donnees, 'type_acte')
    if v['type_acte'] not in TYPES_ACTE:
        erreurs['type_acte'] = 'Choisir « f92 » ou « arrete ».'
    v['telephone'] = normaliser_telephone_contact(donnees.get('telephone'))
    if v['telephone'] is None:
        erreurs['telephone'] = 'Format attendu : +243 suivi de 8 à 15 chiffres.'
    v['mail'] = _texte(donnees, 'mail').lower()
    try:
        if not v['mail'] or len(v['mail']) > 100:
            raise ValidationError('mail')
        validate_email(v['mail'])
    except ValidationError:
        erreurs['mail'] = 'Adresse e-mail invalide.'
    if donnees.get('charte_acceptee') is not True:
        erreurs['charte_acceptee'] = "L'acceptation de la charte est obligatoire."
    coordination = Province.objects.filter(pk=_identifiant(donnees.get('coordination'))).first() if _identifiant(donnees.get('coordination')) else None
    antenne = Antenne.objects.filter(pk=_identifiant(donnees.get('antenne'))).first() if _identifiant(donnees.get('antenne')) else None
    if coordination is None:
        erreurs['coordination'] = 'Coordination inconnue.'
    if antenne is None:
        erreurs['antenne'] = 'Antenne inconnue.'
    elif coordination is not None and antenne.coordination_id != coordination.pk:
        erreurs['antenne'] = "Cette antenne n'appartient pas à la coordination choisie."
    v['coordination'], v['antenne'] = coordination, antenne
    inconnus = set(fichiers) - set(CHAMPS_PIECES_ASSOCIATION)
    for champ in sorted(inconnus):
        erreurs[champ] = 'Pièce inconnue.'
    total = 0
    for champ in CHAMPS_PIECES_ASSOCIATION:
        fichier = fichiers.get(champ)
        if not fichier:
            if champ in PIECES_OBLIGATOIRES:
                erreurs[champ] = 'Cette pièce est obligatoire.'
            continue
        try:
            valider_piece(fichier, champ)  # taille et TYPE RÉEL (PDF, JPEG, PNG) : refus avant toute écriture
        except ValidationError as erreur:
            erreurs[champ] = ' '.join(erreur.messages)
        total += getattr(fichier, 'size', 0) or 0
    plafond = int(float(getattr(settings, 'UPLOAD_PIECES_ASSOCIATION_TOTAL_MAX_MO', 12)) * 1024 * 1024)
    if total > plafond and not any(c in erreurs for c in CHAMPS_PIECES_ASSOCIATION):
        erreurs['pieces'] = f'Les pièces dépassent {plafond // (1024 * 1024)} Mo au total.'
    return v, erreurs


def valider_demande(donnees, fichiers=None):
    """Valide une demande SANS rien écrire (même contrôle que ``recevoir_demande_adhesion``) : DemandeInvalide avec tous les champs en erreur,
    ou les valeurs nettoyées (``nom``, ``mail``, ``num_acte``…). Permet à l'API d'appliquer ses limites entre la validation et l'écriture."""
    fichiers = {c: f for c, f in (fichiers or {}).items() if f}
    v, erreurs = _valider_donnees(donnees or {}, fichiers)
    if erreurs:
        raise DemandeInvalide(erreurs)
    return v


def recevoir_demande_adhesion(donnees, fichiers=None):
    """Enregistre une demande d'adhésion venue du site.

    `donnees` : nom, sigle, type_acte (f92|arrete), num_acte, ville_siege, adresse_siege, coordination (id), antenne (id, de cette coordination),
    nom_responsable, telephone (+243...), mail, charte_acceptee (True obligatoire). `fichiers` : piece_statuts et piece_agrement (obligatoires),
    piece_paiement (facultative), PDF/JPEG/PNG de 5 Mo au plus, 12 Mo au total.

    Lève DemandeInvalide (422, tous les champs en erreur d'un coup) ou ActeDejaEnregistre (409, numéro d'acte déjà pris, y compris en cas de
    demandes simultanées). Retourne ``DemandeRecue(reference_suivi, association)``."""
    fichiers = {c: f for c, f in (fichiers or {}).items() if f}
    v, erreurs = _valider_donnees(donnees or {}, fichiers)
    if erreurs:
        raise DemandeInvalide(erreurs)
    from coptapp.services.associations import _notifier
    try:
        with transaction.atomic():
            if AssociationMembre.objects.filter(num_justice__iexact=v['num_acte']).exists():
                raise ActeDejaEnregistre("Ce numéro d'acte est déjà enregistré.")
            association = AssociationMembre(
                nom=v['nom'], sigle=v['sigle'], type_acte=v['type_acte'], num_justice=v['num_acte'], ville_siege=v['ville_siege'],
                adresse_siege=v['adresse_siege'], province=v['coordination'], antenne=v['antenne'], nom_responsable=v['nom_responsable'],
                phone=v['telephone'], email=v['mail'], mail_demandeur=v['mail'], origine='site', etat='saisi', charte_acceptee_le=timezone.now())
            for champ, fichier in fichiers.items():
                setattr(association, champ, fichier)
            association.save()
            journaliser(None, JournalAction.Action.CREATION, association, avant=None,
                        apres={'etat': 'saisi', 'origine': 'site', 'type_acte': v['type_acte'], 'num_acte': v['num_acte'],
                               'reference_suivi': association.reference_suivi, 'pieces_recues': sorted(c.removeprefix('piece_') for c in fichiers)},
                        motif="Demande d'adhésion reçue du site", libelle=association.nom)
            _notifier(association, 'antenne', f"Demande d'adhésion reçue : {association.nom}",
                      "Demande venue du site, à transmettre à la coordination provinciale pour validation.")
            _apres_validation(_mail_accuse, association)
    except IntegrityError:
        # Course sur le numéro d'acte : la contrainte d'unicité de la base est le dernier garde-fou.
        if AssociationMembre.objects.filter(num_justice__iexact=v['num_acte']).exists():
            raise ActeDejaEnregistre("Ce numéro d'acte est déjà enregistré.")
        raise
    return DemandeRecue(reference_suivi=association.reference_suivi, association=association)


# ---------------------------------------------------------------- suivi

def _trouver_demande(reference, mail):
    """Association de la demande (référence, e-mail) ou DemandeIntrouvable : la même erreur si la référence est inconnue ou si l'e-mail
    ne concorde pas (comparaison à temps constant, sans tenir compte de la casse)."""
    reference = re.sub(r'\s+', '', str(reference or '')).upper()
    mail = str(mail or '').strip().casefold()
    association = AssociationMembre.objects.filter(origine='site', reference_suivi=reference).exclude(etat='supprime').first() if reference else None
    attendu = (association.mail_demandeur if association else '').casefold()
    concorde = hmac.compare_digest(attendu.encode(), mail.encode())
    if association is None or not mail or not concorde:
        raise DemandeIntrouvable('Demande introuvable.')
    return association


def suivre_demande(reference, mail):
    """Suivi public. Retourne {reference, etat (recue|en_verification|renvoyee|acceptee), niveau (demandeur|coordination|national|''),
    motif (seulement si renvoyee), mise_a_jour (datetime), paiement_recu (bool)}. DemandeIntrouvable (404) sinon."""
    association = _trouver_demande(reference, mail)
    etat, niveau, motif = etat_public(association)
    return {'reference': association.reference_suivi, 'etat': etat, 'niveau': niveau, 'motif': motif,
            'mise_a_jour': association.mise_a_jour, 'paiement_recu': paiement_adhesion_recu(association)}


def initier_paiement_adhesion(reference, mail, telephone, mode='mobile_money'):
    """Lance le paiement des frais (enregistrement + adhésion, montants des tarifs en vigueur) de la demande (référence, e-mail).

    DemandeIntrouvable (404) ; PaiementDejaEffectue / PaiementEnCours (409) ; PaiementDesactive, TarifAbsent, FournisseurNonAutorise (503) ;
    TelephoneInvalide (422) ; FournisseurIndisponible (502). Retourne le Paiement (``reference`` à utiliser avec ``consulter_paiement``)."""
    association = _trouver_demande(reference, mail)
    return initier_paiement('adhesion', association, telephone, mode)
