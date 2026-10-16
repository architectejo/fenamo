"""Écrans des demandes d'adhésion des associations membres (F-12b, F-13) : listes, effectifs, fiche, pièces, historique, circuit.

Lecture seule : les changements d'état passent par ``coptapp.services.associations`` (cocher, valider, renvoyer), qui journalise.

Une « demande » est une association qui vient du site (origine ``site``) OU qui est encore dans le circuit (saisie, validée par la coordination,
renvoyée). Les associations héritées, déjà actives et saisies dans l'application, n'en sont pas : elles n'ont jamais eu de circuit.
Périmètre : celui du rôle (``associations_du_compte``). Rôles qui voient l'écran : VA, VP, VN, PR et SU (le VA est notifié mais ne valide pas).
"""
import logging

from django.contrib.contenttypes.models import ContentType
from django.db.models import Count, Q
from django.db.models.functions import Coalesce
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from compte import roles
from compte.models import JournalAction
from compte.services.droits import associations_du_compte, profil_de
from compte.services.journal import identifiant_affichable
from coptapp.models import AssociationMembre, Paiement
from coptapp.services import associations as circuit

journal = logging.getLogger(__name__)
ROLES_DEMANDES = (roles.VA, roles.VP, roles.VN, roles.PR, roles.SU)
PAR_PAGE = 25
ATTENTE_LONGUE_JOURS = 5
# Libellés des pièces de l'art. 9 : courts (liste) et complets (fiche).
LIBELLES_COURTS = {'statuts': _('statuts'), 'agrement': _('agrément'), 'adresse': _('adresse'), 'paiement': _('paiement')}
LIBELLES_FICHE = {'statuts': _('Statuts notariés avec F92 ou arrêté'), 'agrement': _('Agrément du ministère des Transports'),
                  'adresse': _('Adresse du siège'), 'paiement': _("Frais d'enregistrement et d'adhésion")}


def peut_voir_demandes(user):
    """VA, VP, VN, PR et SU voient les demandes (un compte aux droits hérités ou sans nomination n'a pas ce circuit)."""
    profil = profil_de(user)
    return profil.mode == 'su' or (profil.mode == 'nomination' and profil.role in ROLES_DEMANDES)


def _role(user):
    return profil_de(user).role


def demandes_du_compte(user):
    """Demandes du périmètre de `user` (queryset), avec ``recue_le`` (date de la charte acceptée pour une demande du site, sinon dernière mise
    à jour). Vide si le compte ne voit pas les demandes."""
    if not peut_voir_demandes(user):
        return AssociationMembre.objects.none()
    base = Q(origine='site') | Q(etat__in=('saisi', 'valide_province', 'renvoye'))
    return (associations_du_compte(user).filter(base).exclude(etat='supprime').select_related('antenne', 'antenne__coordination', 'province')
            .annotate(recue_le=Coalesce('charte_acceptee_le', 'mise_a_jour')))


def etats_a_valider(user):
    """États que `user` doit traiter : VP et VA (en suivi) la coordination, VN le national, PR et SU les deux."""
    role = _role(user)
    if role == roles.VN:
        return ('valide_province',)
    if role in (roles.PR, roles.SU):
        return ('saisi', 'valide_province')
    return ('saisi',)


def niveau(user):
    """Phrase du niveau de `user` pour l'en-tête de page (« 1re validation (coordination) »)."""
    role = _role(user)
    return {roles.VP: _('1re validation (coordination)'), roles.VN: _('décision du comité national'),
            roles.PR: _('les deux validations'), roles.SU: _('les deux validations'),
            roles.VA: _('suivi (la coordination valide)')}.get(role, '')


def puces(user):
    """Puces de filtre : liste de ``{code, libelle, nombre}``. Code ``a_valider`` par défaut. Une seule requête de comptage."""
    role = _role(user)
    demandes = demandes_du_compte(user)
    nombres = demandes.aggregate(
        a_valider=Count('pk', filter=Q(etat__in=etats_a_valider(user))), renvoye=Count('pk', filter=Q(etat='renvoye')),
        valide_province=Count('pk', filter=Q(etat='valide_province')), saisi=Count('pk', filter=Q(etat='saisi')),
        actif=Count('pk', filter=Q(etat='actif')), tout=Count('pk'))
    liste = [{'code': 'a_valider', 'libelle': _('À suivre') if role == roles.VA else _('À valider')},
             {'code': 'renvoye', 'libelle': _('Renvoyées')}]
    if role in (roles.VP, roles.VA):
        liste.append({'code': 'valide_province', 'libelle': _('Chez le national')})
    elif role == roles.VN:
        liste.append({'code': 'saisi', 'libelle': _('Chez la coordination')})
    liste += [{'code': 'actif', 'libelle': _('Acceptées')}, {'code': 'tout', 'libelle': _('Toutes')}]
    for puce in liste:
        puce['nombre'] = nombres[puce['code']]
    return liste


def a_traiter(user):
    """Nombre de demandes à traiter au niveau de `user` (pastille du menu) ; 0 pour VA (qui ne valide pas) et pour qui ne voit pas l'écran."""
    if not peut_voir_demandes(user) or _role(user) == roles.VA:
        return 0
    return demandes_du_compte(user).filter(etat__in=etats_a_valider(user)).count()


def filtrer(user, code):
    """Demandes d'un onglet (``a_valider``, ``renvoye``, ``valide_province``, ``saisi``, ``actif``, ``tout``) : les plus anciennes en premier.
    Un code inconnu donne l'onglet par défaut."""
    demandes = demandes_du_compte(user)
    if code == 'tout':
        pass
    elif code in ('renvoye', 'valide_province', 'saisi', 'actif'):
        demandes = demandes.filter(etat=code)
    else:
        code = 'a_valider'
        demandes = demandes.filter(etat__in=etats_a_valider(user))
    return code, demandes.order_by('recue_le', 'pk')


# ---------------------------------------------------------------- pièces

def _extension_et_taille(fichier):
    """(extension en majuscules, taille en octets ou None) d'un fichier privé ; une absence sur le disque est journalisée, jamais avalée."""
    extension = fichier.name.rsplit('.', 1)[-1].upper() if '.' in fichier.name else ''
    try:
        return extension, fichier.storage.size(fichier.name)
    except OSError as erreur:
        journal.warning("Pièce illisible sur le disque (%s) : %s", fichier.name, erreur)
        return extension, None


def _fichier(association, code):
    """(champ du fichier, fichier) de la pièce `code` : nouveau champ, sinon ancien champ ; (None, None) sans fichier."""
    _case, champ, ancien = circuit.PIECES[code]
    for nom in (champ, ancien):
        if nom and getattr(association, nom):
            return nom, getattr(association, nom)
    return None, None


def pieces_mini(association):
    """Pour la liste : ``{cases, fournies, manquantes}`` ; ``cases`` = 4 booléens (statuts, agrément, adresse, paiement), ``manquantes`` =
    libellés courts, ``en_ligne`` vrai si les frais sont payés en ligne."""
    cases = {code: circuit.piece_fournie(association, code) for code in circuit.PIECES}
    en_ligne = cases['paiement'] and _fichier(association, 'paiement')[0] is None
    return {'cases': list(cases.values()), 'fournies': sum(cases.values()), 'en_ligne': en_ligne,
            'manquantes': [LIBELLES_COURTS[code] for code, ok in cases.items() if not ok]}


def paiement_reussi(association):
    """Dernier paiement des frais d'adhésion réussi (Paiement) ou None."""
    return Paiement.objects.filter(association=association, type='adhesion', statut='reussi').order_by('-confirme_le', '-id').first()


def pieces_du_dossier(association, peut_cocher):
    """Pièces de l'art. 9 pour la fiche : liste de ``{code, case, libelle, presente, cochee, modifiable, detail, extension, taille, url, ouvrir, paiement}`` et ``compte``
    (``cochees``, ``total``, ``complet``). Une pièce absente ne peut pas être cochée ; la case n'est modifiable que par qui valide à ce niveau."""
    paiement = paiement_reussi(association)
    lignes = []
    for code, (case, _champ, _ancien) in circuit.PIECES.items():
        presente = circuit.piece_fournie(association, code)
        champ, fichier = _fichier(association, code)
        detail = ''
        if code == 'adresse':
            detail = ', '.join(v for v in (association.adresse_siege, association.ville_siege) if v)
        elif code == 'statuts':
            detail = ' '.join(v for v in (association.get_type_acte_display(), association.num_justice) if v)
        extension, taille = _extension_et_taille(fichier) if fichier is not None else ('', None)
        lignes.append({
            'code': code, 'case': case, 'libelle': LIBELLES_FICHE[code], 'presente': presente, 'cochee': bool(getattr(association, case)),
            'modifiable': bool(peut_cocher and presente), 'detail': detail, 'extension': extension, 'taille': taille,
            'url': reverse('fichier', args=['association', association.pk, champ]) if champ else '', 'ouvrir': bool(champ),
            'paiement': paiement if code == 'paiement' and fichier is None else None,
        })
    cochees = sum(1 for ligne in lignes if ligne['cochee'])
    return lignes, {'cochees': cochees, 'total': len(lignes), 'complet': cochees == len(lignes)}


# ---------------------------------------------------------------- historique et circuit

def _nom(auteur):
    return (auteur.get_full_name() or identifiant_affichable(auteur)) if auteur else ''


def _decisions(association):
    return list(JournalAction.objects.filter(
        objet_type=ContentType.objects.get_for_model(AssociationMembre), objet_id=association.pk,
        action__in=(JournalAction.Action.VALIDATION, JournalAction.Action.RENVOI)).select_related('auteur').order_by('date', 'id'))


def historique(association):
    """Événements de la demande, le plus récent d'abord : ``{type, date, auteur, motif, montant, email}`` ; ``type`` : ``recue``, ``paiement``,
    ``validee``, ``acceptee``, ``renvoyee``. ``email`` : vrai si un e-mail de décision est parti au demandeur (demande du site avec adresse)."""
    evenements = []
    courriel = association.origine == 'site' and bool(association.mail_demandeur)
    if association.origine == 'site' and association.charte_acceptee_le:
        evenements.append({'type': 'recue', 'date': association.charte_acceptee_le, 'auteur': '', 'motif': '', 'montant': None, 'email': courriel})
    for paiement in Paiement.objects.filter(association=association, type='adhesion', statut='reussi'):
        evenements.append({'type': 'paiement', 'date': paiement.confirme_le or paiement.cree_le, 'auteur': '', 'motif': '',
                           'montant': paiement.montant, 'email': False})
    for ligne in _decisions(association):
        cible = (ligne.apres or {}).get('etat')
        if ligne.action == JournalAction.Action.RENVOI:
            genre = 'renvoyee'
        else:
            genre = 'acceptee' if cible == 'actif' else 'validee'
        evenements.append({'type': genre, 'date': ligne.date, 'auteur': _nom(ligne.auteur), 'motif': ligne.motif, 'montant': None, 'email': courriel})
    evenements.sort(key=lambda e: e['date'], reverse=True)
    return evenements


def derniere_decision(association, genre):
    """Dernier événement de l'historique de ce genre (``renvoyee``…) ou None."""
    return next((e for e in historique(association) if e['type'] == genre), None)


def renvoi_en_cours(association):
    """Renvoi à afficher en alerte rouge : ``{niveau, auteur, date, motif}`` si la demande a été renvoyée à l'antenne (état « renvoyée ») ou à la
    coordination par le national (état « saisie » avec motif) ; None sinon."""
    if association.etat == 'renvoye':
        niveau_renvoi = 'antenne'
    elif association.etat == 'saisi' and association.motif_renvoi:
        niveau_renvoi = 'coordination'
    else:
        return None
    dernier = derniere_decision(association, 'renvoyee')
    return {'niveau': niveau_renvoi, 'auteur': dernier['auteur'] if dernier else '', 'date': dernier['date'] if dernier else None,
            'motif': association.motif_renvoi}


def circuit_trois_etapes(association, evenements=None):
    """Étapes du circuit à trois niveaux (Reçue, Coordination, Comité national) pour ``components/_circuit.html`` : liste de
    ``{libelle, statut, quand}`` ; statut ``fait``, ``courant``, ``renvoi`` ou vide. ``evenements`` : résultat de ``historique`` (évite de le relire)."""
    evenements = historique(association) if evenements is None else evenements
    date_court = lambda d: timezone.localtime(d).strftime('%d/%m') if d else ''  # noqa: E731
    recue = next((e for e in evenements if e['type'] == 'recue'), None)
    validee = next((e for e in evenements if e['type'] == 'validee'), None)
    origine = _('site') if association.origine == 'site' else _('antenne')
    etape1 = {'libelle': _('Reçue'), 'statut': 'fait', 'quand': ' · '.join(v for v in (date_court(recue['date']) if recue else '', origine) if v)}
    coordination = (association.antenne.coordination.nom if association.antenne_id and association.antenne.coordination_id
                    else association.province.nom if association.province_id else '')
    etat = association.etat
    renvoi = renvoi_en_cours(association)
    if etat == 'actif':
        etape2 = {'libelle': _('Coordination'), 'statut': 'fait', 'quand': ' · '.join(v for v in (date_court(validee['date']) if validee else '', validee['auteur'] if validee else '') if v)}
        etape3 = {'libelle': _('Comité national'), 'statut': 'fait', 'quand': ''}
    elif etat == 'valide_province':
        etape2 = {'libelle': _('Coordination'), 'statut': 'fait', 'quand': ' · '.join(v for v in (date_court(validee['date']) if validee else '', validee['auteur'] if validee else '') if v)}
        etape3 = {'libelle': _('Comité national'), 'statut': 'courant', 'quand': _('en attente')}
    elif renvoi:
        etape2 = {'libelle': _('Coordination'), 'statut': 'renvoi', 'quand': _('renvoyée le %(date)s') % {'date': date_court(renvoi['date'])} if renvoi['date'] else _('renvoyée')}
        etape3 = {'libelle': _('Comité national'), 'statut': '', 'quand': _('à venir')}
    else:
        etape2 = {'libelle': _('Coordination'), 'statut': 'courant', 'quand': ', '.join(v for v in (coordination, _('en attente')) if v)}
        etape3 = {'libelle': _('Comité national'), 'statut': '', 'quand': _('à venir')}
    return [etape1, etape2, etape3]


def jours_d_attente(association):
    """Jours écoulés depuis la réception (``recue_le`` si annoté, sinon la charte ou la dernière mise à jour)."""
    recue = getattr(association, 'recue_le', None) or association.charte_acceptee_le or association.mise_a_jour
    return (timezone.localdate() - timezone.localtime(recue).date()).days if recue else 0
