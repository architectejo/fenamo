"""Écrans des pré-enregistrements (F-17, F-17b, F-20d) : accueil d'une antenne, jours fériés, rendez-vous du jour, modales d'accueil.

Vues minces : les règles sont dans ``services.calendrier_antenne`` et ``services.preinscriptions`` ; les calculs d'alerte des modales dans
``services.accueil_ecrans`` (lectures seulement).

Chaque vue : connexion (LoginRequiredMiddleware), RÔLE (403 : aucun rôle d'accueil, ou rôle sans droit d'écriture), PÉRIMÈTRE (404 : antenne ou
pré-enregistrement hors du périmètre). Un GET n'écrit jamais ; toute écriture est en POST + CSRF.
Réponses HTMX : succès 204 (modale fermée, toast, événement de rafraîchissement) ; erreur : la modale re-rendue (422). Hors HTMX : repli en page
complète, puis redirection avec message.
"""
from datetime import date, datetime, time, timedelta

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.template.defaultfilters import filesizeformat
from django.utils import timezone
from django.utils.dateformat import format as formater_date
from django.utils.translation import gettext as _, gettext_lazy as _l, ngettext
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from compte.services import droits
from coptapp.forms_preinscriptions import ConfirmationPreinscriptionForm
from coptapp.models import ConfigPreinscriptionAntenne, JourFerme
from coptapp.services import accueil_ecrans as ecrans
from coptapp.services import calendrier_antenne as calendrier
from coptapp.services import preinscriptions as service
from fenamo.htmx import ajouter_declencheurs, reponse_succes, veut_fragment

EVENEMENT_ACCUEIL = 'accueilMaj'
EVENEMENT_FERIES = 'feriesMaj'
EVENEMENT_RDV = 'rdvMaj'
PAR_PAGE = 20
RACINE = 'coptapp/preinscriptions/'
JOURS_SEMAINE = ((0, 'L', _l('lundi')), (1, 'M', _l('mardi')), (2, 'M', _l('mercredi')), (3, 'J', _l('jeudi')), (4, 'V', _l('vendredi')),
                 (5, 'S', _l('samedi')), (6, 'D', _l('dimanche')))


# ---------------------------------------------------------------- aides communes

def _jour_long(jour):
    """« jeudi 03/12 » (langue active)."""
    return formater_date(jour, 'l d/m')


def _exiger_role(user):
    """403 si le compte n'a aucun rôle d'accueil (nu, VI, ED, compte sans antenne) : avant tout contrôle de périmètre."""
    if not droits.antennes_accueil_du_compte(user).exists():
        raise PermissionDenied


def _antenne(request, id):
    _exiger_role(request.user)
    return get_object_or_404(droits.antennes_accueil_du_compte(request.user).select_related('coordination'), pk=id)


def _antenne_ecriture(request, id):
    antenne = _antenne(request, id)
    if not droits.peut_configurer_accueil(request.user, antenne):
        raise PermissionDenied
    return antenne


def _preinscription(request, id):
    _exiger_role(request.user)
    pre = get_object_or_404(droits.preinscriptions_du_compte(request.user), pk=id)
    if not droits.peut_accueillir(request.user, pre.antenne):
        raise PermissionDenied
    return pre


def _exiger_feries(user):
    if not droits.peut_gerer_feries(user):
        raise PermissionDenied


def _date(valeur, defaut=None):
    try:
        return date.fromisoformat((valeur or '').strip())
    except ValueError:
        return defaut


def _entier(valeur):
    try:
        return int(str(valeur).strip())
    except (TypeError, ValueError):
        return None


def _succes(request, message, evenement, redirection, detail=None, niveau='success'):
    """HTMX : 204 (ferme la modale, toast, événement). Hors HTMX : message Django puis redirection."""
    if request.htmx:
        return reponse_succes(message, niveau=niveau, evenements=[evenement], detail=detail)
    getattr(messages, {'success': 'success', 'info': 'info'}.get(niveau, 'error'))(request, f'{message}. {detail}' if detail else message)
    return redirect(redirection)


def _nom_compte(compte):
    if compte is None:
        return ''
    return compte.get_full_name().strip() or str(compte.username)


# ---------------------------------------------------------------- fiche d'une antenne : accueil (F-17)

def _contexte_accueil(request, antenne):
    config = calendrier.config_de(antenne)
    ouverts = config.jours_ouverts_liste if config else set()
    aujourdhui = calendrier.jour_local()
    return {
        'antenne': antenne, 'config': config, 'peut_regler': droits.peut_configurer_accueil(request.user, antenne),
        'prochaine_date': calendrier.prochaine_date(antenne) if config and config.actif else None,
        'jours': [{'lettre': lettre, 'nom': nom, 'ouvert': numero in ouverts} for numero, lettre, nom in JOURS_SEMAINE],
        'remplissage': ecrans.remplissage(antenne, config), 'nb_gardes': ecrans.nombre_a_gerer(antenne),
        'fermetures': ecrans.fermetures_a_venir(antenne, aujourdhui),
        'prochain_ferie': ecrans.prochain_ferie_national(aujourdhui), 'modifie_par_nom': _nom_compte(config.modifie_par) if config else '',
        'aujourdhui': aujourdhui,
    }


@require_GET
def antenne_accueil(request, id):
    """``/antennes/<id>/preinscriptions/`` : bloc « Accueil des pré-enregistrements » de la fiche d'une antenne (AT : lecture seule).
    Fragment HTMX : la zone seule (rafraîchie après chaque réglage)."""
    antenne = _antenne(request, id)
    modele = RACINE + 'partials/_accueil.html' if veut_fragment(request) else RACINE + 'accueil.html'
    return render(request, modele, _contexte_accueil(request, antenne))


def _valeurs_accueil(config, source=None):
    if source is None:
        return {'actif': '1' if config.actif else '0', 'capacite_jour': config.capacite_jour, 'jours': [str(j) for j in sorted(config.jours_ouverts_liste)],
                'delai_min_jours': config.delai_min_jours, 'horizon_jours': config.horizon_jours,
                'adresse_bureau': config.adresse_bureau, 'horaires': config.horaires}
    return {'actif': source.get('actif', '0'), 'capacite_jour': source.get('capacite_jour', ''), 'jours': source.getlist('jours'),
            'delai_min_jours': source.get('delai_min_jours', ''), 'horizon_jours': source.get('horizon_jours', ''),
            'adresse_bureau': source.get('adresse_bureau', ''), 'horaires': source.get('horaires', '')}


@require_http_methods(['GET', 'POST'])
def accueil_regler(request, id):
    """``/antennes/<id>/preinscriptions/regler/`` : GET modale « Régler l'accueil » (``?capacite_jour=`` vers ``#alerte-capacite`` : alerte de
    baisse), POST réglages. VA et au-dessus ; l'AT reçoit 403."""
    antenne = _antenne_ecriture(request, id)
    config = calendrier.config_de(antenne) or ConfigPreinscriptionAntenne(antenne=antenne)
    persistee = config.pk is not None
    if request.method == 'GET' and getattr(request.htmx, 'target', None) == 'alerte-capacite':
        alerte = ecrans.alerte_capacite(antenne, config if persistee else None, _entier(request.GET.get('capacite_jour')))
        return render(request, RACINE + 'partials/_alerte_capacite.html', {'alerte': alerte})
    contexte = {'antenne': antenne, 'config': config, 'action': request.path, 'jours_semaine': JOURS_SEMAINE, 'erreurs': {}}
    if request.method == 'GET':
        return render(request, RACINE + 'partials/_modale_accueil.html', {**contexte, 'valeurs': _valeurs_accueil(config)})
    valeurs = _valeurs_accueil(config, request.POST)
    donnees = {'actif': valeurs['actif'] == '1', 'capacite_jour': valeurs['capacite_jour'], 'jours_ouverts': valeurs['jours'],
               'delai_min_jours': valeurs['delai_min_jours'], 'horizon_jours': valeurs['horizon_jours'],
               'adresse_bureau': valeurs['adresse_bureau'], 'horaires': valeurs['horaires']}
    try:
        config = calendrier.configurer_accueil(request.user, antenne, donnees)
    except calendrier.DonneesAccueilInvalides as erreur:
        alerte = ecrans.alerte_capacite(antenne, config if persistee else None, _entier(valeurs['capacite_jour']))
        return render(request, RACINE + 'partials/_modale_accueil.html',
                      {**contexte, 'valeurs': valeurs, 'erreurs': erreur.erreurs, 'alerte': alerte}, status=422)
    detail = ngettext('Capacité : %(n)d demandeur par jour pour les nouveaux dépôts.',
                      'Capacité : %(n)d demandeurs par jour pour les nouveaux dépôts.', config.capacite_jour) % {'n': config.capacite_jour}
    return _succes(request, _('Accueil enregistré'), EVENEMENT_ACCUEIL, reverse('antenne-accueil', args=[antenne.pk]), detail)


@require_http_methods(['GET', 'POST'])
def accueil_fermer(request, id):
    """``/antennes/<id>/preinscriptions/fermer/`` : GET modale de conséquences, POST ferme l'accueil (les rendez-vous donnés sont gardés)."""
    antenne = _antenne_ecriture(request, id)
    if request.method == 'GET':
        return render(request, RACINE + 'partials/_modale_fermer_accueil.html',
                      {'antenne': antenne, 'action': request.path, 'nb_gardes': ecrans.nombre_a_gerer(antenne)})
    calendrier.configurer_accueil(request.user, antenne, {'actif': False})
    return _succes(request, _('Accueil fermé'), EVENEMENT_ACCUEIL, reverse('antenne-accueil', args=[antenne.pk]),
                   _("Le site ne propose plus l'antenne de %(nom)s.") % {'nom': antenne.nom})


@require_POST
def accueil_ouvrir(request, id):
    """``/antennes/<id>/preinscriptions/ouvrir/`` : POST seulement, sans modale (rouvrir n'a aucune conséquence à confirmer)."""
    antenne = _antenne_ecriture(request, id)
    try:
        calendrier.configurer_accueil(request.user, antenne, {'actif': True})
    except calendrier.DonneesAccueilInvalides as erreur:
        texte = ' '.join(erreur.erreurs.values())
        if request.htmx:
            return ajouter_declencheurs(HttpResponse(status=204), {'toast': {'message': texte, 'niveau': 'danger'}})
        messages.error(request, texte)
        return redirect('antenne-accueil', id=antenne.pk)
    return _succes(request, _('Accueil ouvert'), EVENEMENT_ACCUEIL, reverse('antenne-accueil', args=[antenne.pk]),
                   _("Le site propose de nouveau l'antenne de %(nom)s.") % {'nom': antenne.nom})


@require_http_methods(['GET', 'POST'])
def fermeture_ajouter(request, id):
    """``/antennes/<id>/fermetures/ajouter/`` : GET modale (``?date=`` vers ``#alerte-fermeture`` : alerte calculée dès la saisie de la date),
    POST date + motif ; les rendez-vous de ce jour sont reprogrammés (F-20c)."""
    antenne = _antenne_ecriture(request, id)
    if request.method == 'GET' and getattr(request.htmx, 'target', None) == 'alerte-fermeture':
        jour = _date(request.GET.get('date'))
        return render(request, RACINE + 'partials/_alerte_fermeture.html',
                      {'alerte': ecrans.alerte_fermeture(antenne, jour) if jour else None})
    contexte = {'antenne': antenne, 'action': request.path, 'aujourdhui': calendrier.jour_local(), 'erreurs': {}}
    if request.method == 'GET':
        return render(request, RACINE + 'partials/_modale_fermeture.html', {**contexte, 'valeurs': {'date': '', 'libelle': ''}})
    valeurs = {'date': request.POST.get('date', ''), 'libelle': request.POST.get('libelle', '')}
    jour = _date(valeurs['date'])
    try:
        if jour is None:
            raise calendrier.DonneesAccueilInvalides({'date': _('Choisissez la date de la fermeture.')})
        _ferme, rapport = calendrier.ajouter_fermeture(request.user, antenne, jour, valeurs['libelle'])
    except calendrier.DonneesAccueilInvalides as erreur:
        return render(request, RACINE + 'partials/_modale_fermeture.html',
                      {**contexte, 'valeurs': valeurs, 'erreurs': erreur.erreurs,
                       'alerte': ecrans.alerte_fermeture(antenne, jour) if jour else None}, status=422)
    return _succes(request, _('Fermeture ajoutée'), EVENEMENT_ACCUEIL, reverse('antenne-accueil', args=[antenne.pk]),
                   _detail_reprogrammation(antenne, jour, rapport))


def _detail_reprogrammation(antenne, jour, rapport):
    n = rapport['deplaces']
    if not n and not rapport['sans_date']:
        return _("Aucun rendez-vous n'était fixé ce jour-là.")
    config = calendrier.config_de(antenne)
    vers = ecrans.prochain_jour_ouvert(config, jour) if config else None
    texte = ngettext('%(n)d rendez-vous du %(jour)s reprogrammé', '%(n)d rendez-vous du %(jour)s reprogrammés', n) % {'n': n, 'jour': _jour_long(jour)}
    if vers:
        texte += ' ' + _('à partir du %(vers)s') % {'vers': _jour_long(vers)}
    texte += '.'
    if rapport['sans_date']:
        texte += ' ' + ngettext('%(n)d rendez-vous reste sans nouvelle date : à traiter à la main.',
                                '%(n)d rendez-vous restent sans nouvelle date : à traiter à la main.', len(rapport['sans_date'])) % {'n': len(rapport['sans_date'])}
    return texte


@require_http_methods(['GET', 'POST'])
def fermeture_retirer(request, id, fid):
    """``/antennes/<id>/fermetures/<fid>/retirer/`` : GET confirmation, POST retire la fermeture (les rendez-vous déjà déplacés ne reviennent pas)."""
    antenne = _antenne_ecriture(request, id)
    ferme = get_object_or_404(JourFerme, pk=fid, antenne=antenne)
    if request.method == 'GET':
        return render(request, RACINE + 'partials/_modale_retirer_fermeture.html', {'antenne': antenne, 'ferme': ferme, 'action': request.path})
    calendrier.retirer_fermeture(request.user, ferme)
    return _succes(request, _('Fermeture retirée'), EVENEMENT_ACCUEIL, reverse('antenne-accueil', args=[antenne.pk]),
                   _('Le %(jour)s redevient un jour ouvrable.') % {'jour': _jour_long(ferme.date)})


# ---------------------------------------------------------------- jours fériés (F-17b)

PERIODES_FERIES = ('annuels', 'avenir', 'passes')


@require_GET
def jours_feries(request):
    """``/reglages/jours-feries/`` : calendrier national (VN, PR, SU). ``?periode=annuels|avenir|passes`` (défaut : annuels). Fragment HTMX : la
    zone seule. Annuels : une ligne par férié annuel avec sa prochaine occurrence ; avenir/passés : fériés ponctuels."""
    _exiger_feries(request.user)
    periode = request.GET.get('periode') if request.GET.get('periode') in PERIODES_FERIES else 'annuels'
    aujourdhui = calendrier.jour_local()
    annuels = ecrans.feries_annuels(aujourdhui)
    ponctuels = ecrans.feries_ponctuels()
    nb_avenir = ponctuels.filter(date__gte=aujourdhui).count()
    nb_passes = ponctuels.filter(date__lt=aujourdhui).count()
    if periode == 'annuels':
        lignes = annuels
    elif periode == 'avenir':
        lignes = ponctuels.filter(date__gte=aujourdhui).order_by('date')
    else:
        lignes = ponctuels.filter(date__lt=aujourdhui).order_by('-date')
    page = Paginator(lignes, 25).get_page(request.GET.get('page'))
    for ligne in page:
        if not ligne.annuel:
            ligne.prochaine_date = ligne.date if ligne.date >= aujourdhui else None
            ligne.annees_levees = []
    par_jour = ecrans.rendez_vous_par_jour([ligne.prochaine_date for ligne in page if ligne.prochaine_date])
    for ligne in page:
        ligne.nb_rendez_vous = par_jour.get(ligne.prochaine_date, 0)
        ligne.auteur_nom = _nom_compte(ligne.cree_par)
    contexte = {'page_obj': page, 'periode': periode, 'nb_annuels': len(annuels), 'nb_avenir': nb_avenir, 'nb_passes': nb_passes,
                'total': len(lignes) if isinstance(lignes, list) else lignes.count(), 'annee_courante': aujourdhui.year}
    modele = RACINE + 'partials/_feries_zone.html' if veut_fragment(request) else RACINE + 'jours_feries.html'
    reponse = render(request, modele, contexte)
    demandee = request.GET.get('page')
    if request.htmx and demandee and str(page.number) != demandee:  # page redevenue vide après un retrait : l'URL suit la page réellement affichée
        reponse['HX-Push-Url'] = f'{request.path}?periode={periode}' + (f'&page={page.number}' if page.number > 1 else '')
    return reponse


@require_http_methods(['GET', 'POST'])
def ferie_ajouter(request):
    """``/reglages/jours-feries/ajouter/`` : GET modale (``?date=`` vers ``#alerte-ferie`` : alerte calculée), POST date + nom."""
    _exiger_feries(request.user)
    if request.method == 'GET' and getattr(request.htmx, 'target', None) == 'alerte-ferie':
        jour = _date(request.GET.get('date'))
        return render(request, RACINE + 'partials/_alerte_ferie.html', {'alerte': ecrans.alerte_ferie(jour) if jour else None})
    contexte = {'action': request.path, 'aujourdhui': calendrier.jour_local(), 'erreurs': {}}
    if request.method == 'GET':
        return render(request, RACINE + 'partials/_modale_ferie.html', {**contexte, 'valeurs': {'date': '', 'libelle': '', 'annuel': True}})
    valeurs = {'date': request.POST.get('date', ''), 'libelle': request.POST.get('libelle', ''), 'annuel': 'annuel' in request.POST}
    jour = _date(valeurs['date'])
    try:
        if jour is None:
            raise calendrier.DonneesAccueilInvalides({'date': _('Choisissez la date du jour férié.')})
        _ferie, rapports = calendrier.ajouter_ferie(request.user, jour, valeurs['libelle'], annuel=valeurs['annuel'])
    except calendrier.DonneesAccueilInvalides as erreur:
        return render(request, RACINE + 'partials/_modale_ferie.html',
                      {**contexte, 'valeurs': valeurs, 'erreurs': erreur.erreurs, 'alerte': ecrans.alerte_ferie(jour) if jour else None}, status=422)
    deplaces = sum(r['deplaces'] for r in rapports)
    sans_date = sum(len(r['sans_date']) for r in rapports)
    if deplaces or sans_date:
        detail = ngettext('%(n)d rendez-vous reprogrammé dans %(a)d antenne.', '%(n)d rendez-vous reprogrammés dans %(a)d antennes.',
                          deplaces) % {'n': deplaces, 'a': len(rapports)}
        if sans_date:
            detail += ' ' + ngettext('%(n)d rendez-vous reste sans nouvelle date : à traiter à la main.',
                                     '%(n)d rendez-vous restent sans nouvelle date : à traiter à la main.', sans_date) % {'n': sans_date}
    else:
        detail = _("Aucun rendez-vous n'était fixé ce jour-là.")
    return _succes(request, _('Jour férié annuel ajouté') if valeurs['annuel'] else _('Jour férié ajouté'), EVENEMENT_FERIES,
                   reverse('jours-feries'), detail)


@require_http_methods(['GET', 'POST'])
def ferie_retirer(request, id):
    """``/reglages/jours-feries/<id>/retirer/`` : GET confirmation, POST retire le jour férié."""
    _exiger_feries(request.user)
    ferie = get_object_or_404(JourFerme, pk=id, antenne__isnull=True)
    if request.method == 'GET':
        return render(request, RACINE + 'partials/_modale_retirer_ferie.html', {'ferie': ferie, 'action': request.path})
    calendrier.retirer_ferie(request.user, ferie)
    if ferie.annuel:
        return _succes(request, _('Jour férié annuel retiré'), EVENEMENT_FERIES, reverse('jours-feries'),
                       _('Le %(jour)s redevient un jour ouvrable, chaque année.') % {'jour': formater_date(ferie.date, 'd/m')})
    return _succes(request, _('Jour férié retiré'), EVENEMENT_FERIES, reverse('jours-feries'),
                   _('Le %(jour)s redevient un jour ouvrable.') % {'jour': formater_date(ferie.date, 'l d/m/Y')})


def _ferie_annuel(request, id):
    _exiger_feries(request.user)
    return get_object_or_404(JourFerme, pk=id, antenne__isnull=True, annuel=True)


def _annees_levables(ferie, aujourdhui):
    return [o.year for o in calendrier.occurrences_annuelles(ferie, aujourdhui, aujourdhui + timedelta(days=366 * 4))]


@require_http_methods(['GET', 'POST'])
def ferie_lever(request, id):
    """``/reglages/jours-feries/<id>/lever/`` : lever un férié annuel pour UNE année. GET modale (``?annee=`` facultatif), POST ``annee``."""
    ferie = _ferie_annuel(request, id)
    aujourdhui = calendrier.jour_local()
    annees = _annees_levables(ferie, aujourdhui)
    if request.method == 'GET':
        annee = _entier(request.GET.get('annee'))
        annee = annee if annee in annees else (annees[0] if annees else None)
        alerte = ecrans.alerte_ferie(date(annee, ferie.date.month, ferie.date.day)) if annee else None
        return render(request, RACINE + 'partials/_modale_lever_ferie.html',
                      {'ferie': ferie, 'action': request.path, 'annees': annees, 'annee': annee, 'erreurs': {}, 'alerte': alerte})
    annee = _entier(request.POST.get('annee')) or (annees[0] if annees else None)
    try:
        calendrier.lever_ferie_annee(request.user, ferie, annee)
    except calendrier.DonneesAccueilInvalides as erreur:
        return render(request, RACINE + 'partials/_modale_lever_ferie.html',
                      {'ferie': ferie, 'action': request.path, 'annees': annees, 'annee': annee, 'erreurs': erreur.erreurs, 'alerte': None},
                      status=422)
    return _succes(request, _('Jour férié levé pour %(annee)s') % {'annee': annee}, EVENEMENT_FERIES, reverse('jours-feries'),
                   _('Le %(jour)s redevient un jour ouvrable en %(annee)s seulement.') % {'jour': formater_date(ferie.date, 'd/m'), 'annee': annee})


@require_POST
def ferie_retablir(request, id):
    """``/reglages/jours-feries/<id>/retablir/`` : POST ``annee`` : annule la levée d'une année (le jour redevient férié ; rendez-vous reprogrammés)."""
    ferie = _ferie_annuel(request, id)
    annee = _entier(request.POST.get('annee'))
    try:
        rapports = calendrier.retablir_ferie_annee(request.user, ferie, annee)
    except calendrier.DonneesAccueilInvalides as erreur:
        return _succes(request, ' '.join(erreur.erreurs.values()), EVENEMENT_FERIES, reverse('jours-feries'), niveau='error')
    deplaces = sum(r['deplaces'] for r in rapports)
    detail = ngettext('%(n)d rendez-vous reprogrammé.', '%(n)d rendez-vous reprogrammés.', deplaces) % {'n': deplaces} if deplaces else None
    return _succes(request, _('Jour férié rétabli pour %(annee)s') % {'annee': annee}, EVENEMENT_FERIES, reverse('jours-feries'), detail)


# ---------------------------------------------------------------- rendez-vous du jour (F-20d)

@require_GET
def rendez_vous(request):
    """``/rendez-vous/`` : entrée du menu. Une seule antenne accessible : redirection vers ses rendez-vous ; sinon choix de l'antenne."""
    _exiger_role(request.user)
    antennes = droits.antennes_accueil_du_compte(request.user).select_related('coordination').order_by('nom')
    q = (request.GET.get('q') or '').strip()[:60]
    if q:
        antennes = antennes.filter(nom__icontains=q)
    elif antennes.count() == 1:
        return redirect('rendez-vous-jour', id=antennes[0].pk)
    page = Paginator(antennes, 25).get_page(request.GET.get('page'))
    return render(request, RACINE + 'rendez_vous_choix.html', {'page_obj': page, 'q': q})


def _jour_voisin(config, jour, sens):
    """Jour d'accueil précédent (-1) ou suivant (+1) selon les jours d'ouverture de l'antenne (lundi à vendredi sans configuration)."""
    ouverts = config.jours_ouverts_liste if config else {0, 1, 2, 3, 4}
    voisin = jour
    for _i in range(8):
        voisin += timedelta(days=sens)
        if voisin.weekday() in ouverts:
            return voisin
    return jour + timedelta(days=sens)


def _membre_visible(request, membre):
    """Vrai si le membre est dans le périmètre de l'utilisateur. Hors périmètre, on ne montre NI identifiant, NI état, NI antenne."""
    return droits.membres_du_perimetre(request.user).filter(pk=membre.pk).exists()


def _signaler_doublons(request, lignes):
    """Signaux internes pour l'agent (jamais montrés au site) : ``signal_doublon`` (un membre identique existe ; ``doublon_identifiant`` et
    ``doublon_lien`` seulement s'il est dans le périmètre, sinon ``doublon_hors_perimetre``) et ``telephone_partage`` (le téléphone sert aussi
    à une autre identité, acceptée)."""
    partages = service.telephones_partages(lignes)
    for pre in lignes:
        pre.doublon_identifiant, pre.doublon_lien, pre.doublon_hors_perimetre = '', None, False
        pre.telephone_partage = pre.telephone in partages and pre.etat in service.ETATS_ACTIFS
        pre.signal_doublon = pre.etat in service.ETATS_ACTIFS and pre.doublon_membre
        if not pre.signal_doublon:
            continue
        membre = service.chercher_membre(pre.nom_complet, pre.date_naissance, pre.telephone)
        if membre is None:
            continue
        if _membre_visible(request, membre):
            pre.doublon_identifiant = membre.identifiant or membre.identifiant_mbr or ''
            pre.doublon_lien = reverse('membre-view', args=[membre.pk])
        else:
            pre.doublon_hors_perimetre = True


@require_GET
def rendez_vous_jour(request, id):
    """``/antennes/<id>/rendez-vous/`` : « Rendez-vous du jour ». ``?jour=AAAA-MM-JJ`` ``?etat=accueillir|confirmes|absents|annules|tous`` ``?q=``
    ``?page=``. Fragment HTMX (cible ``rdv-resultats``) : puces, résumé, liste et pagination seulement."""
    antenne = _antenne(request, id)
    aujourdhui = calendrier.jour_local()
    jour = _date(request.GET.get('jour'), aujourdhui)
    etat = request.GET.get('etat') if request.GET.get('etat') in ecrans.FILTRES else ecrans.FILTRE_DEFAUT
    q = (request.GET.get('q') or '').strip()[:80]
    config = calendrier.config_de(antenne)
    tout = service.rendez_vous_du_jour(request.user, antenne, jour, '', ecrans.FILTRES['tous'])
    liste = service.rendez_vous_du_jour(request.user, antenne, jour, q, ecrans.FILTRES[etat]).select_related('membre')
    page = Paginator(liste, PAR_PAGE).get_page(request.GET.get('page'))
    lignes = list(page.object_list)
    _signaler_doublons(request, lignes)
    compteurs = ecrans.compteurs_filtres(tout)
    vide = not compteurs['tous']
    ferie = ecrans.ferie_du_jour(antenne, jour) if vide else None
    suivant_avec = ecrans.prochain_jour_avec_rendez_vous(antenne, jour) if vide else None
    contexte = {
        'antenne': antenne, 'jour': jour, 'etat': etat, 'q': q, 'page_obj': page, 'peut_annuler_plage': droits.peut_configurer_accueil(request.user, antenne), 'lignes': lignes, 'compteurs': compteurs,
        'precedent': _jour_voisin(config, jour, -1), 'suivant': _jour_voisin(config, jour, 1), 'ferie': ferie,
        'ferie_ensuite': ecrans.prochain_jour_ouvert(config, jour) if ferie and config else None, 'suivant_avec': suivant_avec,
        'filtres': [(code, libelle, compteurs[code]) for code, libelle in (
            ('accueillir', _l('À accueillir')), ('confirmes', _l('Confirmés')), ('absents', _l('Absents')), ('annules', _l('Annulés')),
            ('tous', _l('Tous')))],
    }
    cible = getattr(request.htmx, 'target', None)
    if veut_fragment(request) and cible == 'rdv-resultats':
        return render(request, RACINE + 'partials/_rendez_vous_resultats.html', contexte)
    return render(request, RACINE + 'rendez_vous.html', contexte)


@require_GET
def rendez_vous_imprimer(request, id):
    """``/antennes/<id>/rendez-vous/imprimer/?jour=`` : liste du jour imprimable (A4, toute la journée, sans pagination de l'écran)."""
    antenne = _antenne(request, id)
    jour = _date(request.GET.get('jour'), calendrier.jour_local())
    lignes = list(service.rendez_vous_du_jour(request.user, antenne, jour, '', ('programmee', 'confirmee', 'absente', 'annulee')))
    for pre in lignes:
        pre.nom_imprime = pre.nom.upper()
        pre.reste_nom = ' '.join(v for v in (pre.postnom, pre.prenom) if v)
    maintenant = timezone.localtime(timezone.now(), calendrier.FUSEAU)
    return render(request, RACINE + 'rendez_vous_imprimer.html', {
        'antenne': antenne, 'jour': jour, 'lignes': lignes, 'imprime_le': maintenant, 'imprime_par': _nom_compte(request.user)})


def _contexte_action(request, pre, **plus):
    return {'pre': pre, 'action': request.path, 'erreurs': {}, **plus}


@require_http_methods(['GET', 'POST'])
def rendez_vous_absent(request, id):
    """``/rendez-vous/<id>/absent/`` : GET modale, POST marque le demandeur absent (il peut demander une autre date, sinon expire)."""
    pre = _preinscription(request, id)
    contexte = _contexte_action(request, pre, expiration=ecrans.date_expiration(), reports_max=settings.PREINSCRIPTION_REPORTS_MAX)
    if request.method == 'GET':
        return render(request, RACINE + 'partials/_modale_absent.html', contexte)
    try:
        service.marquer_absente(request.user, pre)
    except service.NonModifiable as erreur:
        return render(request, RACINE + 'partials/_modale_absent.html', {**contexte, 'erreur': str(erreur)}, status=422)
    return _succes(request, _('Demandeur marqué absent'), EVENEMENT_RDV, _retour_rdv(pre),
                   _('%(nom)s, n° %(ordre)s.') % {'nom': pre.nom_complet, 'ordre': pre.ordre})


@require_http_methods(['GET', 'POST'])
def rendez_vous_reporter(request, id):
    """``/rendez-vous/<id>/reporter/`` : GET modale (nouvelle date calculée), POST report au premier jour libre. Ne consomme pas les reports du
    demandeur (``reporter_au_bureau``)."""
    pre = _preinscription(request, id)
    proposition = ecrans.proposition_report(pre)
    contexte = _contexte_action(request, pre, proposition=proposition, courriel=bool(pre.mail))
    if request.method == 'GET':
        return render(request, RACINE + 'partials/_modale_reporter.html', contexte)
    try:
        nouveau = service.reporter_au_bureau(request.user, pre)
    except (service.NonModifiable, service.AgendaComplet) as erreur:
        return render(request, RACINE + 'partials/_modale_reporter.html', {**contexte, 'erreur': str(erreur)}, status=422)
    return _succes(request, _('Rendez-vous reporté'), EVENEMENT_RDV, _retour_rdv(pre),
                   _('%(nom)s : %(jour)s, n° %(ordre)s.') % {'nom': nouveau.nom_complet, 'jour': _jour_long(nouveau.rendez_vous), 'ordre': nouveau.ordre})


@require_http_methods(['GET', 'POST'])
def rendez_vous_annuler(request, id):
    """``/rendez-vous/<id>/annuler/`` : GET modale, POST annule ; motif OBLIGATOIRE (liste) + précision facultative, gardés au journal."""
    pre = _preinscription(request, id)
    motifs = list(ecrans.MOTIFS_ANNULATION)
    contexte = _contexte_action(request, pre, motifs=motifs, valeurs={'motif': '', 'precision': ''},
                                purge_jours=settings.PREINSCRIPTION_CONSERVATION_CLOTURE_JOURS)
    if request.method == 'GET':
        return render(request, RACINE + 'partials/_modale_annuler.html', contexte)
    valeurs = {'motif': request.POST.get('motif', ''), 'precision': ' '.join(request.POST.get('precision', '').split())[:200]}
    libelle = str(dict(motifs).get(valeurs['motif']) or '')
    erreurs = {}
    if not libelle:
        erreurs['motif'] = _('Choisissez un motif : il est gardé dans le journal.')
    elif valeurs['motif'] == 'autre' and not valeurs['precision']:
        erreurs['precision'] = _("Précisez le motif : « Autre motif » seul ne dit rien dans le journal.")
    else:
        try:
            service.annuler_au_bureau(request.user, pre, f"{libelle} — {valeurs['precision']}" if valeurs['precision'] else libelle)
        except service.MotifRequis:
            erreurs['motif'] = _('Choisissez un motif : il est gardé dans le journal.')
        except service.NonModifiable as erreur:
            return render(request, RACINE + 'partials/_modale_annuler.html', {**contexte, 'valeurs': valeurs, 'erreur': str(erreur)}, status=422)
    if erreurs:
        return render(request, RACINE + 'partials/_modale_annuler.html', {**contexte, 'valeurs': valeurs, 'erreurs': erreurs}, status=422)
    return _succes(request, _('Pré-enregistrement annulé'), EVENEMENT_RDV, _retour_rdv(pre),
                   _('%(nom)s, n° %(ordre)s.') % {'nom': pre.nom_complet, 'ordre': pre.ordre})


def _heure(valeur):
    try:
        return time.fromisoformat((valeur or '').strip())
    except ValueError:
        return None


@require_http_methods(['GET', 'POST'])
def rendez_vous_annuler_plage(request, id):
    """``/antennes/<id>/rendez-vous/annuler-plage/`` : annulation EN LOT des pré-enregistrements actifs REÇUS un jour, entre deux heures (heure de
    Kinshasa), en réponse à un dépôt massif. VA, VP, VN, PR, SU (l'AT reçoit 403). GET modale, POST ; motif obligatoire, gardé au journal."""
    antenne = _antenne_ecriture(request, id)
    aujourdhui = calendrier.jour_local()
    contexte = {'antenne': antenne, 'action': request.path, 'aujourdhui': aujourdhui, 'erreurs': {}}
    if request.method == 'GET':
        valeurs = {'jour': aujourdhui.isoformat(), 'de': '', 'a': '', 'motif': ''}
        return render(request, RACINE + 'partials/_modale_annuler_plage.html', {**contexte, 'valeurs': valeurs})
    valeurs = {'jour': request.POST.get('jour', ''), 'de': request.POST.get('de', ''), 'a': request.POST.get('a', ''),
               'motif': ' '.join(request.POST.get('motif', '').split())[:200]}
    jour, de, a = _date(valeurs['jour']), _heure(valeurs['de']), _heure(valeurs['a'])
    erreurs = {}
    if jour is None:
        erreurs['jour'] = _('Choisissez le jour de réception.')
    if de is None:
        erreurs['de'] = _("Indiquez l'heure de début (HH:MM).")
    if a is None:
        erreurs['a'] = _("Indiquez l'heure de fin (HH:MM).")
    if not valeurs['motif']:
        erreurs['motif'] = _('Le motif est obligatoire : il est gardé dans le journal.')
    if not erreurs:
        try:
            debut = datetime.combine(jour, de, tzinfo=calendrier.FUSEAU)
            fin = datetime.combine(jour, a, tzinfo=calendrier.FUSEAU)
            nombre = service.annuler_plage(request.user, antenne, debut, fin, valeurs['motif'])
        except service.PlageInvalide as erreur:
            erreurs['a'] = str(erreur)
        except service.MotifRequis as erreur:
            erreurs['motif'] = str(erreur)
    if erreurs:
        return render(request, RACINE + 'partials/_modale_annuler_plage.html', {**contexte, 'valeurs': valeurs, 'erreurs': erreurs}, status=422)
    detail = _("Reçus le %(jour)s entre %(de)s et %(a)s.") % {'jour': _jour_long(jour), 'de': de.strftime('%H:%M'), 'a': a.strftime('%H:%M')}
    if not nombre:  # personne n'est atteint : information, pas un succès « 0 annulé »
        return _succes(request, _('Aucun pré-enregistrement actif dans cette plage'), EVENEMENT_RDV,
                       reverse('rendez-vous-jour', args=[antenne.pk]), detail, niveau='info')
    return _succes(request, ngettext('%(n)d pré-enregistrement annulé', '%(n)d pré-enregistrements annulés', nombre) % {'n': nombre},
                   EVENEMENT_RDV, reverse('rendez-vous-jour', args=[antenne.pk]), detail)


def _retour_rdv(pre):
    return reverse('rendez-vous-jour', args=[pre.antenne_id]) + f'?jour={pre.rendez_vous:%Y-%m-%d}'


def _taille(fichier):
    """Taille lisible (« 286 Ko ») d'une pièce reçue, '' si elle est absente ou illisible (journalisé par le stockage)."""
    if not fichier:
        return ''
    try:
        return filesizeformat(fichier.size)
    except OSError:
        return ''


def _initial_confirmation(pre):
    telephone = pre.telephone[4:] if pre.telephone.startswith('+243') else pre.telephone
    return {'nom': pre.nom, 'postnom': pre.postnom, 'prenom': pre.prenom, 'date_naissance': pre.date_naissance, 'sexe': pre.genre.upper(),
            'telephone': ' '.join((telephone[:3], telephone[3:6], telephone[6:])).strip(), 'qualite_motard': pre.qualite in ('motard', 'les_deux'),
            'qualite_proprietaire': pre.qualite in ('proprietaire', 'les_deux'), 'association': pre.association_id, 'code_parking': '',
            'originaux_vus': False}


@require_http_methods(['GET', 'POST'])
def rendez_vous_confirmer(request, id):
    """``/rendez-vous/<id>/confirmer/`` : GET formulaire F-20 prérempli (modale), POST crée la fiche membre à l'état « saisi » ; l'identifiant est
    attribué à ce moment. Doublon F-20 : la modale reste ouverte avec une alerte ; l'agent peut passer outre en cochant la case."""
    pre = _preinscription(request, id)
    existant = service.chercher_membre(pre.nom_complet, pre.date_naissance, pre.telephone)
    contexte = {'pre': pre, 'action': request.path, 'doublon': existant, 'doublon_visible': existant is not None and _membre_visible(request, existant),
                'parking_site': pre.parking_libre, 'multipart': True, 'large': True,
                'taille_photo': _taille(pre.photo), 'taille_piece': _taille(pre.piece_identite),
                'association_site': pre.association.nom if pre.association_id and pre.association.nom else ''}
    if request.method == 'GET':
        form = ConfirmationPreinscriptionForm(initial=_initial_confirmation(pre), antenne=pre.antenne, pre=pre)
        return render(request, RACINE + 'partials/_modale_confirmer.html', {**contexte, 'form': form})
    form = ConfirmationPreinscriptionForm(request.POST, request.FILES, antenne=pre.antenne, pre=pre)
    erreur_doublon = None
    if form.is_valid():
        try:
            membre = service.confirmer_preinscription(request.user, pre, champs=form.champs_membre(), fichiers=form.fichiers_bureau(),
                                                      ignorer_doublon=form.cleaned_data['ignorer_doublon'])
        except service.DoublonMembre as doublon:
            erreur_doublon = doublon.membre
        except service.NonModifiable as erreur:
            form.add_error(None, str(erreur))
        else:
            detail = _('%(ident)s · %(nom)s, état « saisi ».') % {'ident': membre.identifiant or membre.identifiant_mbr, 'nom': membre.nom}
            return _succes(request, _('Fiche membre créée'), EVENEMENT_RDV, reverse('membre-view', args=[membre.pk]), detail)
    return render(request, RACINE + 'partials/_modale_confirmer.html',
                  {**contexte, 'form': form, 'erreur_doublon': erreur_doublon,
                   'erreur_doublon_visible': erreur_doublon is not None and _membre_visible(request, erreur_doublon)}, status=422)
