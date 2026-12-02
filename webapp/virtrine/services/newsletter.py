"""Lettre d'information : COLLECTE seulement (F-69 côté application, S-17 côté site). Aucun envoi n'est fait par l'application.

Règles :
- une ligne par e-mail (minuscules, unique) : langue, source (article ou communiqué), preuve du consentement (date et version du texte),
  jeton de désinscription (``secrets.token_urlsafe(32)``, 43 caractères), aucune adresse IP ;
- inscription : un e-mail déjà inscrit ne crée pas de ligne ; un désinscrit qui se réinscrit est réactivé (nouveau consentement, nouveau
  jeton). Le résultat interne (``nouveau``, ``deja``, ``reactive``) ne sort JAMAIS vers le site : la réponse est la même dans les trois cas ;
- désinscription par jeton, idempotente (jeton inconnu ou déjà utilisé : aucun effet, même réponse) ;
- anti-spam : champ piège, délai minimal d'affichage, 3 inscriptions par heure pour un même e-mail (empreinte dans le cache ``limites``) ;
- journal F-70 sans donnée personnelle (jamais l'e-mail ni le jeton) ; jamais d'e-mail ni de jeton dans les journaux techniques.
"""
import csv
import hashlib
import logging
import re
import time

from django.conf import settings
from django.core.cache import caches
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.core.validators import validate_email
from django.db import DatabaseError, IntegrityError, transaction
from django.utils import timezone

from virtrine.models import LANGUES_SITE, AbonneNewsletter, generer_jeton_desinscription

logger = logging.getLogger('virtrine.newsletter')

MAIL_MAX = 254
LIMITE_PAR_MAIL = 3  # inscriptions par heure pour un même e-mail
FENETRE = 3600
CONSENTEMENT_VERSION = '2026-12'  # version du texte de consentement affiché par le site ; à changer si le texte change
SOURCES = ('article', 'communique')
LANGUES = ('fr',) + tuple(code for code, _nom in LANGUES_SITE)
ACCUSE_INSCRIPTION = 'Inscription enregistrée.'
JETON_FORME = re.compile(r'^[A-Za-z0-9_-]{43}$')
PAR_PAGE = 25

NOUVEAU, DEJA, REACTIVE = 'nouveau', 'deja', 'reactive'


def valider(donnees, maintenant=None):
    """(valeurs nettoyées, erreurs, piege). ``erreurs`` : ``{champ: [messages]}`` (champs ``mail``, ``consentement``, ``source``, ``ouvert_le``,
    ``non_field_errors``). ``piege`` vrai seulement si ``site_web`` est rempli : faux succès, rien n'est enregistré. Une langue inconnue
    devient ``fr`` (ce n'est pas une erreur de saisie : la langue vient du site)."""
    from api.services import depots
    erreurs = {}
    piege = bool(str(donnees.get(depots.CHAMP_PIEGE) or '').strip())
    brut = donnees.get('mail')
    mail = ''
    if not isinstance(brut, str) or not brut.strip():
        erreurs['mail'] = ['Indiquez votre adresse e-mail.']
    else:
        mail = brut.strip().lower()
        try:
            if len(mail) > MAIL_MAX:
                raise ValidationError('trop long')
            validate_email(mail)
        except ValidationError:
            erreurs['mail'] = ["Cette adresse e-mail n'est pas valide."]
            mail = ''
    if not depots.booleen(donnees.get('consentement')):
        erreurs['consentement'] = ["Le consentement est obligatoire pour s'abonner."]
    source = donnees.get('source')
    if source not in SOURCES:
        erreurs['source'] = ['La source doit être « article » ou « communique ».']
    langue = donnees.get('langue')
    langue = langue.strip().lower() if isinstance(langue, str) and langue.strip().lower() in LANGUES else 'fr'
    for champ, message in depots.verifier_ouverture(donnees, maintenant).items():
        erreurs[champ] = [message]
    return {'mail': mail, 'langue': langue, 'source': source if source in SOURCES else ''}, erreurs, piege


def _empreinte(mail):
    return hashlib.sha256(mail.encode()).hexdigest()[:24]  # jamais l'adresse elle-même dans le cache


def limite_atteinte(mail, maintenant=None):
    """None si l'inscription passe ; sinon les secondes à attendre. Compte par e-mail dans le cache ``limites`` (empreinte seulement)."""
    maintenant = maintenant or time.time()
    cle = f'site-newsletter:{_empreinte(mail)}:{int(maintenant // FENETRE)}'
    cache = caches['limites']
    try:
        cache.add(cle, 0, FENETRE + 5)
        compte = cache.incr(cle)
    except (DatabaseError, ValueError) as erreur:
        logger.error("Limite d'inscription indisponible (%s) : inscription acceptée.", type(erreur).__name__)
        return None
    if compte > LIMITE_PAR_MAIL:
        return max(1, int(FENETRE - maintenant % FENETRE) + 1)
    return None


def _journaliser(action, abonne, avant, apres, motif):
    from compte.services.journal import journaliser
    journaliser(None, action, abonne, avant=avant, apres=apres, motif=motif, libelle=f'Abonné n°{abonne.pk}')


def inscrire(mail, langue, source, instant=None):
    """Inscrit `mail` (déjà normalisé en minuscules) : ``nouveau`` (ligne créée), ``deja`` (déjà actif : rien ne change) ou ``reactive``
    (désinscrit qui se réinscrit : réactivé, nouveau consentement, nouveau jeton). Verrou de ligne, contrainte unique en filet."""
    from compte.models import JournalAction
    instant = instant or timezone.now()
    try:
        with transaction.atomic():
            abonne = AbonneNewsletter.objects.select_for_update().filter(mail=mail).first()
            if abonne is None:
                abonne = AbonneNewsletter.objects.create(mail=mail, langue=langue, source=source, consentement_le=instant,
                                                         consentement_version=CONSENTEMENT_VERSION, cree_le=instant)
                _journaliser(JournalAction.Action.CREATION, abonne, None,
                             {'origine': 'site public', 'source': source, 'langue': langue, 'actif': True}, 'Inscription à la lettre (S-17)')
                return NOUVEAU
            if abonne.actif:
                return DEJA
            abonne.actif, abonne.desinscrit_le, abonne.langue, abonne.source = True, None, langue, source
            abonne.consentement_le, abonne.consentement_version = instant, CONSENTEMENT_VERSION
            abonne.jeton_desinscription = generer_jeton_desinscription()
            abonne.save(update_fields=['actif', 'desinscrit_le', 'langue', 'source', 'consentement_le', 'consentement_version',
                                       'jeton_desinscription'])
            _journaliser(JournalAction.Action.MODIFICATION, abonne, {'actif': False}, {'actif': True}, 'Réinscription à la lettre (S-17)')
            return REACTIVE
    except IntegrityError:
        # deux inscriptions simultanées du même e-mail : l'autre a gagné, c'est « déjà inscrit »
        logger.info("Inscription simultanée du même e-mail : une seule ligne conservée.")
        return DEJA


def jeton_bien_forme(jeton):
    return isinstance(jeton, str) and bool(JETON_FORME.match(jeton))


def desinscrire(jeton, instant=None):
    """Désinscrit l'abonné du jeton (idempotent). Vrai si l'état a changé ; faux si le jeton est inconnu ou déjà utilisé."""
    from compte.models import JournalAction
    if not jeton_bien_forme(jeton):
        return False
    with transaction.atomic():
        abonne = AbonneNewsletter.objects.select_for_update().filter(jeton_desinscription=jeton).first()
        if abonne is None or not abonne.actif:
            return False
        abonne.actif, abonne.desinscrit_le = False, instant or timezone.now()
        abonne.save(update_fields=['actif', 'desinscrit_le'])
        _journaliser(JournalAction.Action.MODIFICATION, abonne, {'actif': True}, {'actif': False}, 'Désinscription par le lien (S-17)')
    return True


# ---------------------------------------------------------------- écran F-69 (SU, ED, PR)

ETATS = ('actifs', 'desinscrits', 'tous')


def _filtrer(filtres):
    filtres = filtres or {}
    jeu = AbonneNewsletter.objects.all()
    q = (filtres.get('q') or '').strip()[:100].lower()
    if q:
        jeu = jeu.filter(mail__icontains=q)
    return jeu


def nombres(filtres=None):
    """Compteurs des puces : ``actifs``, ``desinscrits``, ``tous`` (selon la recherche seulement, pas selon l'état)."""
    jeu = _filtrer(filtres)
    actifs = jeu.filter(actif=True).count()
    total = jeu.count()
    return {'actifs': actifs, 'desinscrits': total - actifs, 'tous': total}


def nombre_actifs():
    return AbonneNewsletter.objects.filter(actif=True).count()


def lister(numero_page, filtres=None, par_page=PAR_PAGE):
    """Page d'abonnés (25 par défaut), du plus récent au plus ancien. ``filtres`` : ``q`` (e-mail) et ``etat`` (``actifs`` par défaut)."""
    jeu = _filtrer(filtres)
    etat = (filtres or {}).get('etat')
    etat = etat if etat in ETATS else 'actifs'
    if etat == 'actifs':
        jeu = jeu.filter(actif=True)
    elif etat == 'desinscrits':
        jeu = jeu.filter(actif=False)
    page = Paginator(jeu.order_by('-cree_le', '-pk'), par_page).get_page(numero_page)
    page.object_list = list(page.object_list)
    return page


def lien_desinscription(abonne):
    """Adresse de la page de désinscription du site : ``<SITE_PUBLIC_URL><NEWSLETTER_CHEMIN_DESINSCRIPTION><jeton>/``. La page du
    site affiche un bouton de confirmation (un simple clic sur le lien, par un antivirus de messagerie par exemple, ne désinscrit pas) puis
    envoie le jeton en POST à l'API : le jeton n'est jamais dans une adresse de l'API."""
    chemin = getattr(settings, 'NEWSLETTER_CHEMIN_DESINSCRIPTION', '/lettre/desinscription/')
    return f"{settings.SITE_PUBLIC_URL.rstrip('/')}{chemin}{abonne.jeton_desinscription}/"


def _neutraliser(valeur):
    """Protège contre l'injection de formule d'un tableur : une cellule qui commence par = + - @ est préfixée d'une apostrophe."""
    return "'" + valeur if valeur[:1] in ('=', '+', '-', '@') else valeur


def exporter_csv(flux, auteur):
    """Écrit dans `flux` (objet à ``write``) le CSV des seuls abonnés ACTIFS : ``mail, langue, inscrit_le, lien_desinscription`` (séparateur
    point-virgule). Écrit la ligne F-70 d'export (nombre de lignes seulement, aucune donnée personnelle). Retourne le nombre de lignes."""
    from compte.models import JournalAction
    from compte.services.journal import journaliser
    ecrivain = csv.writer(flux, delimiter=';')
    ecrivain.writerow(['mail', 'langue', 'inscrit_le', 'lien_desinscription'])
    n = 0
    for a in AbonneNewsletter.objects.filter(actif=True).order_by('cree_le', 'pk').iterator():
        ecrivain.writerow([_neutraliser(a.mail), a.langue, timezone.localtime(a.consentement_le).strftime('%Y-%m-%d'), lien_desinscription(a)])
        n += 1
    journaliser(auteur, JournalAction.Action.EXPORT, None, apres={'objet': 'abonnés à la lettre', 'format': 'csv', 'lignes': n},
                libelle="Abonnés à la lettre d'information")
    return n
