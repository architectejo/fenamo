"""Vérification publique (S-03, § 2.4) : ``verifier/membre/<x>/`` et ``verifier/engin/<x>/``. Vues minces : tout ce que le public voit est décidé par
``coptapp.services.verification_publique`` (liste blanche). Jamais de cache, jamais de clé primaire, 404 identique pour un identifiant inconnu et
un dossier non actif."""
import re

from api import reponses
from api.decorateurs import cle_site_requise
from api.services import alerte_verification
from coptapp.services import verification_publique

_MBR = re.compile(r'^MBR\d+$', re.IGNORECASE)
LONGUEUR_JETON_MIN = 16  # un jeton QR a 16 caractères au moins ; un numéro d'engin FENAMO est plus court


def _repondre(mode, valeur, objet):
    resultat = verification_publique.verifier(mode, valeur, objet=objet)
    if resultat['resultat'] == 'inconnu':
        alerte_verification.controler_seuil()
        return reponses.json_prive({'detail': 'Introuvable.'}, 404)
    return reponses.json_prive(resultat)


@cle_site_requise(prive=True)
def membre(request, x):
    """`x` : identifiant public (MBR + chiffres) ou jeton QR. 200 ``trouve`` ou ``non_valide`` ; 404 sinon."""
    return _repondre('identifiant' if _MBR.match(x) else 'jeton', x, 'membre')


@cle_site_requise(prive=True)
def membre_identifiant(request, code, numero):
    """Nouvel identifiant ``CODE/NNNNNNN`` (F-20) : la barre oblique est coupée en deux segments de chemin (pas de %2F). Le serveur
    reconstitue ``CODE/NNNNNNN`` en majuscules puis cherche dans ``Membre.identifiant`` (et l'ancien MBR si l'identifiant correspond)."""
    return _repondre('identifiant', f'{code}/{numero}'.upper(), 'membre')


@cle_site_requise(prive=True)
def engin(request, x):
    """`x` : numéro FENAMO de l'engin (moins de 16 caractères) ou jeton QR (16 caractères ou plus)."""
    return _repondre('numero' if len(x) < LONGUEUR_JETON_MIN else 'jeton', x, 'engin')
