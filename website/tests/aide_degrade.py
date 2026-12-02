"""Vérifications communes : le visiteur ne voit aucun message de mode dégradé (S-12), sauf verrou F-07."""
MARQUEURS_DEGRADE = ("bandeau-degrade", "bandeau-ferme", "Service ralenti", "Plateforme momentanément fermée",
                     "Les pages affichent les informations du", "Les pages affichent les dernières informations")


def aucun_message_degrade(html):
    return not [m for m in MARQUEURS_DEGRADE if m in html]


def bandeau_ferme_present(html):
    return "bandeau-ferme" in html and "Plateforme momentanément fermée." in html
