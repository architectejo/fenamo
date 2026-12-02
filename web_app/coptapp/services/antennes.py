"""Antennes d'une coordination provinciale (F-11, décision du 2026-11-29) : ajout, modification et suppression depuis la fiche de la
coordination.

Règles :
- droits : écriture du référentiel (``peut_ecrire_referentiel`` : VN, PR, SU ; privilege5 hérité), coordination ou antenne dans le
  périmètre de l'auteur (``provinces_du_perimetre`` / ``antennes_du_perimetre``) ; ``PermissionDenied`` sinon ;
- données saisies : ``nom`` (obligatoire, 50 caractères), ``type`` (commune ou territoire, obligatoire), ``zone`` (facultative,
  50 caractères), ``code`` (facultatif, normalisé : sans espaces, en capitales, 20 caractères, unique sans tenir compte de la casse) ;
  le nom est unique dans la coordination (sans tenir compte de la casse) ;
- la coordination d'une antenne ne change pas après la création (Q16) : ``modifier_antenne`` ignore toute clé hors liste blanche ;
- suppression DÉFINITIVE (Q15), refusée par ``AntenneRattachee`` tant que quelque chose y est rattaché (``rattachements``) :
  membres (supprimés logiquement compris, Q14), engins, comptes nommés, nominations (terminées comprises), associations membres,
  communiqués ciblés, ville héritée d'origine ; il n'y a pas de modèle Parking (Q13) ;
- chaque action écrit une ligne au journal (création, modification avant / après, suppression définitive avec l'état d'avant) puis
  demande la purge du cache du site public après le commit.
"""
import re

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError, RestrictedError
from django.utils.translation import gettext as _, ngettext

from compte.models import JournalAction, Nomination
from compte.services.droits import antennes_du_perimetre, peut_ecrire_referentiel, provinces_du_perimetre
from compte.services.journal import instantane, journaliser
from coptapp.models import Antenne, AssociationMembre, Communique, Membre, Moto
from virtrine.services.purge import demander_purge

CHAMPS = ('nom', 'type', 'zone', 'code')  # liste blanche des champs saisis (jamais ``coordination`` en modification)
NOM_MAX = 50
ZONE_MAX = 50
CODE_MAX = 20

LIBELLES_RATTACHEMENTS = {  # (singulier, pluriel), traduits à l'affichage par ngettext dans message_rattachements
    'membres': ("%(n)s membre", "%(n)s membres"),
    'engins': ("%(n)s engin", "%(n)s engins"),
    'comptes': ("%(n)s compte nommé", "%(n)s comptes nommés"),
    'nominations': ("%(n)s nomination", "%(n)s nominations"),
    'associations': ("%(n)s association membre", "%(n)s associations membres"),
    'communiques': ("%(n)s communiqué", "%(n)s communiqués"),
    'autres': ("%(n)s autre objet", "%(n)s autres objets"),
}


class AntenneRattachee(Exception):
    """Suppression refusée : ``details`` = {clé de ``rattachements``: nombre} des seuls rattachements non nuls."""

    def __init__(self, details, membres_supprimes=0):
        self.details = details
        self.membres_supprimes = membres_supprimes
        super().__init__(message_rattachements(details, membres_supprimes))


def message_rattachements(details, membres_supprimes=0):
    """Phrase claire pour l'utilisateur : « Suppression impossible : 3 membres (dont 1 supprimé), 1 engin y sont rattachés. »
    `membres_supprimes` : part des membres supprimés logiquement (le tableau de la fiche ne les montre pas)."""
    if details.get('ville_origine') and len(details) == 1:
        return _("Suppression impossible : cette antenne est issue d'une ville héritée (ancienne application mobile).")
    parties = [ngettext(singulier, pluriel, details[cle]) % {'n': details[cle]}
               for cle, (singulier, pluriel) in LIBELLES_RATTACHEMENTS.items() if details.get(cle)]
    if membres_supprimes and details.get('membres'):
        mention = ngettext("dont %(n)s supprimé", "dont %(n)s supprimés", membres_supprimes) % {'n': membres_supprimes}
        parties = [f"{p} ({mention})" if p.startswith(str(details['membres']) + ' membre') else p for p in parties]
    texte = _("Suppression impossible : %(liste)s y sont rattachés.") % {'liste': ', '.join(parties)}
    if details.get('ville_origine'):
        texte += " " + _("Elle est aussi issue d'une ville héritée.")
    return texte


# ---------------------------------------------------------------- droits

def _exiger_ecriture(auteur):
    if not peut_ecrire_referentiel(auteur):
        raise PermissionDenied


def _exiger_coordination(auteur, coordination):
    _exiger_ecriture(auteur)
    if coordination is None or not provinces_du_perimetre(auteur).filter(pk=coordination.pk).exists():
        raise PermissionDenied


def _exiger_antenne(auteur, antenne):
    _exiger_ecriture(auteur)
    if not antennes_du_perimetre(auteur).filter(pk=antenne.pk).exists():
        raise PermissionDenied


# ---------------------------------------------------------------- validation des données

def normaliser_code(code):
    """Code sans aucun espace, en capitales ; None si vide (l'unicité ne porte que sur les codes réels)."""
    return re.sub(r'\s+', '', str(code or '')).upper() or None


def nettoyer_donnees(donnees, coordination, antenne=None):
    """Valeurs validées {nom, type, zone, code} ; ``ValidationError`` {champ: message} sinon. ``antenne`` : celle qu'on modifie
    (exclue des contrôles d'unicité)."""
    nom = ' '.join(str(donnees.get('nom') or '').split())
    type_ = str(donnees.get('type') or '').strip().lower()
    zone = ' '.join(str(donnees.get('zone') or '').split())
    code = normaliser_code(donnees.get('code'))
    erreurs = {}
    if not nom:
        erreurs['nom'] = _("Indiquez le nom de l'antenne.")
    elif len(nom) > NOM_MAX:
        erreurs['nom'] = ngettext("%(n)s caractère au plus.", "%(n)s caractères au plus.", NOM_MAX) % {'n': NOM_MAX}
    if type_ not in Antenne.Type.values:
        erreurs['type'] = _("Choisissez commune ou territoire.")
    if len(zone) > ZONE_MAX:
        erreurs['zone'] = ngettext("%(n)s caractère au plus.", "%(n)s caractères au plus.", ZONE_MAX) % {'n': ZONE_MAX}
    if code and len(code) > CODE_MAX:
        erreurs['code'] = ngettext("%(n)s caractère au plus.", "%(n)s caractères au plus.", CODE_MAX) % {'n': CODE_MAX}
    autres = Antenne.objects.exclude(pk=antenne.pk) if antenne is not None and antenne.pk else Antenne.objects.all()
    if code and 'code' not in erreurs and autres.filter(code__iexact=code).exists():
        erreurs['code'] = _("Ce code est déjà utilisé par une autre antenne.")
    if nom and 'nom' not in erreurs and autres.filter(coordination=coordination, nom__iexact=nom).exists():
        erreurs['nom'] = _("Cette coordination a déjà une antenne de ce nom.")
    if erreurs:
        raise ValidationError(erreurs)
    return {'nom': nom, 'type': type_, 'zone': zone or None, 'code': code}


def _enregistrer(antenne):
    """Enregistre ; une collision d'unicité concurrente sur le code devient une erreur de champ."""
    try:
        with transaction.atomic():
            antenne.save()
    except IntegrityError as erreur:
        raise ValidationError({'code': _("Ce code est déjà utilisé par une autre antenne.")}) from erreur


# ---------------------------------------------------------------- actions

@transaction.atomic
def creer_antenne(auteur, coordination, donnees):
    """Crée une antenne dans `coordination` ; journal CREATION (valeurs posées), purge du site. Retourne l'antenne."""
    _exiger_coordination(auteur, coordination)
    valeurs = nettoyer_donnees(donnees, coordination)
    antenne = Antenne(coordination=coordination, user=auteur if getattr(auteur, 'pk', None) else None, **valeurs)
    _enregistrer(antenne)
    journaliser(auteur, JournalAction.Action.CREATION, antenne, apres={**instantane(antenne, CHAMPS), 'coordination': coordination.pk},
                coordination=coordination)
    demander_purge()
    return antenne


@transaction.atomic
def modifier_antenne(auteur, antenne, donnees):
    """Modifie nom, type, zone et code (jamais la coordination) ; journal MODIFICATION avant / après des seuls champs changés.
    Rien de changé : rien n'est écrit ni journalisé. Retourne l'antenne."""
    _exiger_antenne(auteur, antenne)
    antenne = Antenne.objects.select_for_update().get(pk=antenne.pk)
    valeurs = nettoyer_donnees(donnees, antenne.coordination, antenne)
    avant = instantane(antenne, CHAMPS)
    changes = [champ for champ in CHAMPS if avant[champ] != valeurs[champ]]
    if not changes:
        return antenne
    for champ in changes:
        setattr(antenne, champ, valeurs[champ])
    _enregistrer(antenne)
    journaliser(auteur, JournalAction.Action.MODIFICATION, antenne,
                avant={c: avant[c] for c in changes}, apres={c: valeurs[c] for c in changes}, coordination=antenne.coordination)
    demander_purge()
    return antenne


def rattachements(antenne):
    """Nombre d'objets rattachés à `antenne`, par clé (toutes les clés, zéros compris) :
    membres (supprimés logiquement compris), engins (supprimés compris), comptes (comptes distincts ayant une nomination ACTIVE sur
    l'antenne), nominations (toutes, terminées comprises : elles gardent l'antenne), associations, communiques, ville_origine (0 ou 1)."""
    nominations = Nomination.objects.filter(antenne=antenne)
    return {
        'membres': Membre.objects.filter(antenne=antenne).count(),
        'engins': Moto.objects.filter(antenne=antenne).count(),
        'comptes': nominations.filter(active=True).values('compte').distinct().count(),
        'nominations': nominations.count(),
        'associations': AssociationMembre.objects.filter(antenne=antenne).count(),
        'communiques': Communique.objects.filter(antenne=antenne).count(),
        'ville_origine': 1 if antenne.ville_origine_id else 0,
    }


def membres_supprimes(antenne):
    """Membres supprimés logiquement encore rattachés à `antenne` (comptés dans ``rattachements['membres']``, Q14)."""
    return Membre.objects.filter(antenne=antenne, etat='supprime').count()


def rattachements_non_nuls(antenne):
    return {cle: n for cle, n in rattachements(antenne).items() if n}


@transaction.atomic
def supprimer_antenne(auteur, antenne):
    """Supprime DÉFINITIVEMENT `antenne` si rien n'y est rattaché (``AntenneRattachee`` sinon) ; journal SUPPRESSION_DEFINITIVE avec
    l'état d'avant, purge du site. L'antenne est verrouillée (``select_for_update``) pendant le contrôle et la suppression."""
    _exiger_antenne(auteur, antenne)
    antenne = Antenne.objects.select_for_update().select_related('coordination').get(pk=antenne.pk)
    details = rattachements_non_nuls(antenne)
    if details:
        raise AntenneRattachee(details, membres_supprimes(antenne))
    coordination = antenne.coordination
    # Membre.antenne et AssociationMembre.antenne sont en SET_NULL : un rattachement créé entre le premier contrôle et delete()
    # serait effacé en silence. On recompte donc juste avant la suppression, dans la même transaction.
    details = rattachements_non_nuls(antenne)
    if details:
        raise AntenneRattachee(details, membres_supprimes(antenne))
    # Le journal est écrit AVANT delete() : la ligne a besoin de l'objet encore présent (identifiant, libellé) ; si delete() échoue
    # ci-dessous, l'exception sort de la transaction et la ligne de journal est annulée avec elle.
    journaliser(auteur, JournalAction.Action.SUPPRESSION_DEFINITIVE, antenne,
                avant={**instantane(antenne, CHAMPS), 'coordination': antenne.coordination_id}, coordination=coordination)
    try:
        with transaction.atomic():
            antenne.delete()
    except (ProtectedError, RestrictedError) as erreur:  # rattachement non prévu par `rattachements` : refus, jamais de perte
        raise AntenneRattachee({'autres': len(getattr(erreur, 'protected_objects', None) or getattr(erreur, 'restricted_objects', None) or [1])}) from erreur
    demander_purge()
    return coordination
