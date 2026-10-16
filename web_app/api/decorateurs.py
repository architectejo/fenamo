"""Décorateur des points d'accès ``/api/v1/site/`` : clé du site, limite de débit, méthodes.

Ordre des contrôles (le verrou F-07 passe avant, dans le middleware) : clé (401) -> limite de débit (429) -> méthode (405) -> données
réelles (403 inactif) -> [paiement F-65 éteint : 403 paiement_inactif] ; la vue fait ensuite corps (413, 400), introuvable (404), limite par expéditeur (429).
Aucune session ni cookie : la réponse est débarrassée de tout cookie, et la vue est exemptée de la connexion et du CSRF
(l'authentification est la clé, pas un cookie)."""
import functools
import logging

from django.contrib.auth.decorators import login_not_required
from django.views.decorators.csrf import csrf_exempt

from api import reponses
from api.services import cles, limites

logger = logging.getLogger('api.cles')


def _donnees_reelles_actives():
    from virtrine.models import Config
    return Config.instance().donnees_reelles_actif


def _paiement_actif():
    from virtrine.models import Config
    return bool(Config.instance().paiement_en_ligne_actif)


ENTETE_CLE = 'X-Site-Key'


def cle_site_requise(methodes=('GET',), donnees_reelles=True, paiement=False, prive=False):
    """`methodes=None` : toutes les méthodes sont transmises à la vue (route inconnue). `donnees_reelles=True` (défaut) : point d'accès de
    DONNÉES, refusé en 403 ``{"statut": "inactif"}`` tant que l'interrupteur « données réelles » (Config) est faux (défense en profondeur :
    une erreur du site ne doit jamais exposer de donnée réelle). `False` : la configuration, toujours disponible.
    `paiement=True` : initiation d'un paiement, refusée en 403 ``{"statut": "paiement_inactif"}`` tant que F-65 est éteint (après le contrôle
    des données réelles). `prive=True` : réponse personnelle (vérification, suivi, paiement), jamais stockée (``Cache-Control: no-store``)."""
    def decorateur(vue):
        @functools.wraps(vue)
        def enveloppe(request, *args, **kwargs):
            cle = request.headers.get(ENTETE_CLE, '')
            identite = cles.verifier(cle)
            if identite is None:
                # Jamais la clé elle-même dans le journal : seulement le préfixe s'il a le bon format.
                logger.warning("Clé du site refusée : adresse %s, %s %s, préfixe %s.", request.META.get('REMOTE_ADDR', '?'),
                               request.method, request.path, cles.extraire_prefixe(cle) or ('absent' if not cle else 'invalide'))
                reponse = reponses.erreur(401, 'Clé du site absente ou invalide.')
            else:
                nature, objet = identite
                attente = limites.controler(objet.prefixe if objet else 'dev', request.method)
                if attente is not None:
                    reponse = reponses.erreur(429, 'Trop de requêtes.', Retry_After=attente)
                elif methodes is not None and request.method not in methodes:
                    reponse = reponses.erreur(405, 'Méthode non permise.', Allow=', '.join(methodes))
                elif donnees_reelles and not _donnees_reelles_actives():
                    reponse = reponses.inactif()
                elif paiement and not _paiement_actif():
                    reponse = reponses.paiement_inactif()
                else:
                    reponse = vue(request, *args, **kwargs)
            reponse.cookies.clear()
            reponse.headers['Cache-Control'] = 'no-store' if prive else 'no-cache'
            return reponse
        return login_not_required(csrf_exempt(enveloppe))
    return decorateur
