"""Contrôle de doublon à la CRÉATION directe d'un membre (F-20) : même nom (mots, quel que soit l'ordre), même date de naissance et même
téléphone (9 derniers chiffres) qu'un membre non supprimé. Même règle que la confirmation d'un pré-enregistrement
(``preinscriptions.chercher_membre``).

- l'identifiant du doublon n'est montré QUE s'il est dans le périmètre de l'utilisateur ; sinon : « membre existant dans une autre antenne » ;
- passer outre (« créer quand même ») est réservé aux rôles qui peuvent valider (``droits_membre['peut_valider']``) ;
- le contrôle ne dit jamais plus que ce que le périmètre autorise (ni état, ni antenne, ni nom du doublon hors périmètre).
"""
from django.utils.translation import gettext as _

from compte.services.droits import droits_membre, membres_du_perimetre
from coptapp.services.preinscriptions import chercher_membre


class DoublonCreation(Exception):
    """Un membre identique existe. ``membre`` : le doublon (INTERNE, ne pas l'afficher sans ``visible``), ``visible`` : dans le
    périmètre de l'auteur, ``peut_passer_outre`` : l'auteur peut valider et donc créer quand même. ``str(exception)`` : message clair."""

    def __init__(self, membre, visible, peut_passer_outre, message):
        self.membre, self.visible, self.peut_passer_outre = membre, visible, peut_passer_outre
        super().__init__(message)


def peut_passer_outre(user):
    return bool(droits_membre(user).get('peut_valider'))


def controler_doublon(user, nom, date_naissance, telephone, creer_quand_meme=False):
    """Lève ``DoublonCreation`` si un membre identique existe, sauf si ``creer_quand_meme`` ET l'auteur peut valider (l'option est ignorée
    pour les autres rôles). Sans doublon : retourne None."""
    existant = chercher_membre(nom, date_naissance, telephone)
    if existant is None:
        return None
    outre = peut_passer_outre(user)
    if creer_quand_meme and outre:
        return None
    visible = membres_du_perimetre(user).filter(pk=existant.pk).exists()
    if visible:
        message = _("Un membre existe déjà avec ce nom, cette date de naissance et ce téléphone : %(ident)s.") % {
            'ident': existant.identifiant or existant.identifiant_mbr or f'#{existant.pk}'}
    else:
        message = _("Un membre existant dans une autre antenne a ce nom, cette date de naissance et ce téléphone.")
    if outre:
        message += ' ' + _("Si ce n'est pas la même personne, cochez « Créer quand même ».")
    raise DoublonCreation(existant, visible, outre, message)
