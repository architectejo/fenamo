"""Plan d'URL de l'application web (cahier des charges § 7.3 et annexe B).

Les noms de routes sont conservés : les gabarits, les redirections et `mobapp`
les utilisent. Les adresses sont celles de la cible (racine du domaine).

Les routes qui modifient des données n'acceptent que POST (CSRF) ; la connexion est
exigée partout par LoginRequiredMiddleware.
"""
from django.urls import path

from coptapp.views import *
from coptapp.views.mobile import definir_mot_de_passe_mobile
from coptapp.views.fichiers import fichier_par_nom, fichier_prive
from coptapp.views import preinscriptions as vues_pre, antennes as vues_antennes, cartes, deplacement as vues_deplacement, communiques, demandes_adhesion, tarifs as vues_tarifs, signature as vues_signature
from coptapp.views.guide import guide as vue_guide
from coptapp.views.tableau_bord import circuit_graphique, circuit_serie, tableau_bord
from virtrine.views_newsletter import abonnes, abonnes_export
from virtrine.views_donnees_reelles import donnees_reelles, donnees_reelles_etat
from virtrine.views_paiement_en_ligne import paiement_en_ligne, paiement_en_ligne_changer

urlpatterns = [
    # Tableau de bord
    path('', tableau_bord, name="tableau-bord"),  # § 7.3 : « / » est le tableau de bord
    path('tableau-de-bord/circuit/graphique/', circuit_graphique, name="circuit-graphique"),  # GET : fragment (modale) du graphique du circuit
    path('tableau-de-bord/circuit/serie/', circuit_serie, name="circuit-serie"),  # GET : JSON ?periode=30j|90j|12m|tout

    # Aide : guide utilisateur filtré par rôle (GET seulement, tout compte connecté)
    path('aide/guide/', vue_guide, name="guide-utilisateur"),

    # Associations membres
    path('associations/', structures_liste, name="str-list"),
    # Demandes d'adhésion (F-12b, F-13) : VA, VP, VN, PR, SU ; cases des pièces, validation et renvoi en POST
    path('associations/demandes/', demandes_adhesion.demandes_liste, name="demandes-adhesion"),
    path('associations/demandes/<int:id>/', demandes_adhesion.demande_fiche, name="demande-adhesion"),
    path('associations/demandes/<int:id>/pieces/', demandes_adhesion.demande_piece, name="demande-adhesion-piece"),  # POST : coche une pièce
    path('associations/demandes/<int:id>/valider/', demandes_adhesion.demande_valider, name="demande-adhesion-valider"),  # POST
    path('associations/demandes/<int:id>/renvoyer/', demandes_adhesion.demande_renvoyer, name="demande-adhesion-renvoyer"),  # GET modale, POST motif
    path('associations/mon-association/', session, name="home-session"),
    path('associations/ajouter/', add_structure, name="add-structure"),
    path('associations/<int:id>/', sessionById, name="structure-admin"),
    path('associations/<int:id>/modifier/', edit_structure, name="edit-structure"),
    path('associations/<int:sid>/ville/<int:id>/', ville_attr, name="ville-attr"),
    path('associations/<int:id>/antennes/ajouter/', addAntenne, name="add-antenne"),

    # Coordinations provinciales
    path('provinces/ajouter/', addProvince, name="add-province"),
    path('provinces/<int:id>/', province_view, name="province-view"),
    path('provinces/<int:id>/villes/ajouter/', addVille, name="add-ville"),
    path('provinces/<int:id>/antennes/ajouter/', vues_antennes.ajouter, name="province-antenne-ajouter"),  # F-11 : GET modale, POST ; VN, PR, SU

    # Villes (niveau hérité, remplacé par l'antenne)
    path('villes/<int:id>/', ville_view, name="ville-view"),
    path('villes/<int:id>/selectionner/', ville_select, name="ville-select"),  # <id> = association

    # Antennes
    path('antennes/<int:id>/', antenneView, name="antenne-view"),
    path('antennes/<int:id>/modifier/', vues_antennes.modifier, name="edit-antenne"),  # F-11 : GET modale, POST (coordination non modifiable)
    path('antennes/<int:id>/supprimer/', vues_antennes.supprimer, name="delete-antenne"),  # F-11 : GET confirmation, POST suppression définitive

    # Pré-enregistrements des demandeurs de carte (F-17, F-17b, F-20d) : GET sans effet ; écriture en POST + CSRF ; AT en lecture seule
    path('antennes/<int:id>/preinscriptions/', vues_pre.antenne_accueil, name="antenne-accueil"),  # F-17 : bloc de la fiche d'une antenne
    path('antennes/<int:id>/preinscriptions/regler/', vues_pre.accueil_regler, name="antenne-accueil-regler"),  # GET modale, POST ; VA et au-dessus
    path('antennes/<int:id>/preinscriptions/fermer/', vues_pre.accueil_fermer, name="antenne-accueil-fermer"),  # GET modale, POST
    path('antennes/<int:id>/preinscriptions/ouvrir/', vues_pre.accueil_ouvrir, name="antenne-accueil-ouvrir"),  # POST seulement
    path('antennes/<int:id>/fermetures/ajouter/', vues_pre.fermeture_ajouter, name="antenne-fermeture-ajouter"),  # GET modale, POST
    path('antennes/<int:id>/fermetures/<int:fid>/retirer/', vues_pre.fermeture_retirer, name="antenne-fermeture-retirer"),  # GET confirmation, POST
    path('reglages/jours-feries/', vues_pre.jours_feries, name="jours-feries"),  # F-17b : VN, PR, SU
    path('reglages/jours-feries/ajouter/', vues_pre.ferie_ajouter, name="jour-ferie-ajouter"),  # GET modale, POST
    path('reglages/jours-feries/<int:id>/retirer/', vues_pre.ferie_retirer, name="jour-ferie-retirer"),  # GET confirmation, POST
    path('reglages/jours-feries/<int:id>/lever/', vues_pre.ferie_lever, name="jour-ferie-lever"),  # GET modale, POST annee : lever pour UNE année
    path('reglages/jours-feries/<int:id>/retablir/', vues_pre.ferie_retablir, name="jour-ferie-retablir"),  # POST annee : annule une levée
    path('rendez-vous/', vues_pre.rendez_vous, name="rendez-vous"),  # F-20d : entrée du menu (AT, VA)
    path('antennes/<int:id>/rendez-vous/', vues_pre.rendez_vous_jour, name="rendez-vous-jour"),  # liste du jour, ?jour= ?etat= ?q= ?page=
    path('antennes/<int:id>/rendez-vous/imprimer/', vues_pre.rendez_vous_imprimer, name="rendez-vous-imprimer"),  # liste A4
    path('antennes/<int:id>/rendez-vous/annuler-plage/', vues_pre.rendez_vous_annuler_plage, name="rendez-vous-annuler-plage"),  # GET modale, POST ; VA et au-dessus
    path('rendez-vous/<int:id>/confirmer/', vues_pre.rendez_vous_confirmer, name="rendez-vous-confirmer"),  # GET formulaire F-20 prérempli, POST
    path('rendez-vous/<int:id>/absent/', vues_pre.rendez_vous_absent, name="rendez-vous-absent"),  # GET modale, POST
    path('rendez-vous/<int:id>/reporter/', vues_pre.rendez_vous_reporter, name="rendez-vous-reporter"),  # GET modale, POST
    path('rendez-vous/<int:id>/annuler/', vues_pre.rendez_vous_annuler, name="rendez-vous-annuler"),  # GET modale, POST (motif obligatoire)

    # Membres
    path('membres/', membreListe, name="liste-membre"),
    path('membres/valider-tous/', validerTous, name="valider-tous"),  # POST : « Valider tout le monde » (plafond VALIDER_TOUS_PLAFOND, 100 par défaut)
    path('membres/deplacer/choisir/', vues_deplacement.choisir, name="membres-deplacer-choisir"),  # F-24 : GET modale, ?m=<pk>… (&liste=1&q= : associations)
    path('membres/deplacer/', vues_deplacement.deplacer, name="membres-deplacer"),  # F-24 : POST, m=… (plafond DEPLACEMENT_LOT_PLAFOND) + association
    path('membres/cartes/apercu/', cartes.apercu, name="cartes-apercu"),  # F-27 : GET lecture seule, ?m=KN-E/0000123 (9 au plus) ; VN, PR, SU
    # Signature du président sur la carte (F-27) : page et dépôt (PR), image (VN, PR, SU)
    path('membres/cartes/signature/', vues_signature.signature, name="cartes-signature-page"),
    path('membres/cartes/signature/deposer/', vues_signature.signature_deposer, name="cartes-signature-deposer"),  # GET modale, POST multipart
    path('membres/cartes/signature/image/', vues_signature.signature_image, name="cartes-signature"),
    path('membres/ajouter/', add_membre_from_fenamo, name="add-fenamo-membre"),
    path('membres/ajouter/choix-association/', membre_choix_association, name="add-membre-choix"),  # GET : modale de choix
    path('membres/ajouter/association/<int:id>/', addMembre, name="add-membre"),
    path('membres/<int:id>/', membre_view, name="membre-view"),
    path('membres/<int:id>/valider/', validate, name="validate"),
    path('membres/<int:id>/renvoyer/', renvoyer, name="renvoyer-membre"),  # POST : motif obligatoire (F-23)
    path('membres/<int:id>/supprimer/', demandeSuppression, name="delete-membre"),
    path('membres/<int:idM>/rattachement/association/<int:id>/', structure_attr_membre, name="structure-attribution"),
    path('membres/<int:idM>/rattachement/ville/<int:id>/', ville_attr_membre, name="ville-attribution"),
    path('membres/<int:idM>/rattachement/antenne/<int:id>/', antenne_attr_membre, name="antenne-attribution"),
    path('membres/<int:id>/compte/', viewUser, name="view-user"),
    path('membres/<int:id>/mot-de-passe-mobile/', definir_mot_de_passe_mobile, name="mot-de-passe-mobile"),
    path('membres/<int:id>/famille/ajouter/', addFamily, name="add-family"),
    path('membres/<int:id>/motos/ajouter/', addMoto, name="add-moto"),

    # Famille
    path('famille/<int:id>/modifier/', editFamily, name="edit-family"),
    path('famille/<int:id>/supprimer/', deleteFamily, name="delete-family"),

    # Engins (motos et tricycles)
    path('engins/', enginListe, name="engin-liste"),
    path('engins/ajouter/', engin_choix_membre, name="add-engin-choix"),  # GET : modale de choix du membre, puis add-moto
    path('motos/<int:id>/', moto_view, name="view-moto"),
    path('motos/<int:id>/modifier/', editMoto, name="edit-moto"),
    path('motos/<int:id>/supprimer/', deleteMoto, name="delete-moto"),
    path('motos/<int:id>/attribuer/', attributMoto, name="moto-attribution"),  # <id> = membre (POST seulement)

    # Pièces et photos privées (vue contrôlée, jamais /media/)
    path('fichiers/nom/<path:nom>', fichier_par_nom, name="fichier-nom"),
    path('fichiers/<str:type_objet>/<int:id>/<str:champ>/', fichier_prive, name="fichier"),

    # Compte, recherche, notifications
    path('recherche/', recherche, name="recherche"),
    path('notifications/', notificationsView, name="notifys"),

    # Communiqués
    # Communiqués (F-40) : reçus comme notifications dans l'application
    path('communiques/', communiques.listMessage, name="list-message"),
    path('communiques/ajouter/', communiques.addCommunique, name="message"),  # GET modale, POST publication (ED, SU)
    path('communiques/non-lus/', communiques.compteur, name="communique-compteur"),  # fragment du badge, hx-trigger="every 120s"
    path('communiques/<int:id>/', communiques.messageView, name="communique"),  # lecture seule (GET)
    path('communiques/<int:id>/lu/', communiques.lu, name="communique-lu"),  # POST : marque lu pour le compte connecté

    # Tarifs des frais (F-66) : PR et SU
    path('administration/tarifs/', vues_tarifs.tarifs, name="tarifs"),
    path('administration/tarifs/fixer/', vues_tarifs.tarif_fixer, name="tarif-fixer"),  # GET modale, POST : nouvelle ligne datée

    # Contenu du site public
    path('contenu-site/', site, name="site"),
    path('contenu-site/donnees-reelles/', donnees_reelles, name="donnees-reelles"),
    path('contenu-site/donnees-reelles/etat/', donnees_reelles_etat, name="donnees-reelles-etat"),  # super-utilisateur seul, POST + CSRF
    path('contenu-site/paiement-en-ligne/', paiement_en_ligne, name="paiement-en-ligne"),  # F-65 : super-utilisateur seul
    path('contenu-site/paiement-en-ligne/changer/', paiement_en_ligne_changer, name="paiement-en-ligne-changer"),  # GET modale, POST + CSRF
    path('contenu-site/articles/<int:id>/modifier/', article, name="article"),
    path('contenu-site/articles/<int:id>/publier/', publierArticle, name="publier-article"),  # POST + CSRF : action=publier|depublier
    path('contenu-site/articles/<int:id>/supprimer/', deleteArticle, name="delete-article"),
    path('contenu-site/abonnes/', abonnes, name='abonnes'),  # F-69 : SU, ED, PR
    path('contenu-site/abonnes/export/', abonnes_export, name='abonnes-export'),  # POST + CSRF, journalisé
    path('contenu-site/messages/', contact, name='contact'),
    path('contenu-site/messages/<int:id>/', contactView, name='contact-view'),
]
