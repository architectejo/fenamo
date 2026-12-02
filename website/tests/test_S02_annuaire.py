"""S-02 : annuaire des associations membres (/associations/ et /associations/<slug>/). API simulée avec les fixtures
`api_site_associations.json` et `api_site_association_detail.json`. États : réel, exemple, dégradé."""
import copy
import re
from html import unescape

import pytest
from django.core.cache import cache

from contenu_statique import exemple
from services import api_client
from tests.conftest import charger
from tests.aide_degrade import aucun_message_degrade


def page(rep):
    return unescape(rep.content.decode()).replace(" ", " ").replace(" ", " ")


def appels_annuaire(api):
    return [a for a in api.appels if a[1].startswith("associations/")]


def gros_annuaire(api, n=45):
    """Annuaire de n associations fictives (la simulation filtre et pagine comme l'API)."""
    modele = api._associations["resultats"][0]
    liste = []
    for i in range(1, n + 1):
        a = copy.deepcopy(modele)
        a.update({"slug": f"asso-{i:02d}", "nom": f"Association {i:02d}", "sigle": f"A{i:02d}", "f92": f"F92/T/{i:03d}", "logo": None})
        a["qualite"] = "effectif" if i % 2 else "fondateur"
        a["coordination"] = {"code": "KIN", "nom": "Kinshasa"} if i % 3 else {"code": "KC", "nom": "Kongo Central"}
        liste.append(a)
    api._associations = {"total": n, "page": 1, "pages": 1, "resultats": liste}


def test_S02_liste_des_associations_membres(client, api):
    rep = client.get("/associations/")
    html = page(rep)
    assert rep.status_code == 200 and "<h1" in html and "Associations membres" in html
    assert "Alpha Motards" in html and "Beta Taximen" in html and "ALP" in html and "F92/2019/0123" in html
    assert "Fondateur" in html and "Effectif" in html and 'class="plaque-code"' in html and "Kongo Central" in html
    assert 'href="/associations/alpha-motards/"' in html
    assert "2 associations membres" in html
    assert '<img src="https://app.fenamordc.cd/media/logo/alpha_vignette.png"' in html  # logo : la vignette
    assert 'class="logo-asso-sigle">BET<' in html  # sans logo : le sigle, jamais une image de démonstration


def test_S02_recherche_pendant_la_frappe_htmx(client, api):
    html = page(client.get("/associations/"))
    assert 'hx-trigger="input changed delay:300ms from:#a-q, search from:#a-q, change from:#a-coord"' in html
    assert 'hx-target="#resultats"' in html and 'hx-push-url="true"' in html
    assert '<script src="/static/vendor/htmx.min.js"' in html


def test_S02_la_recherche_htmx_ne_rend_que_le_fragment(client, api):
    rep = client.get("/associations/?q=alpha", HTTP_HX_REQUEST="true")
    html = page(rep)
    assert rep.status_code == 200 and "<html" not in html and "<mark>Alpha</mark> Motards" in html and "Beta Taximen" not in html
    assert "HX-Request" in rep["Vary"]
    assert ("GET", "associations/", {"page": 1, "taille": 20, "q": "alpha"}) in api.appels


def test_S02_page_complete_et_fragment_ont_la_meme_source(client, api):
    complete = page(client.get("/associations/?q=alpha"))
    fragment = page(client.get("/associations/?q=alpha", HTTP_HX_REQUEST="true"))
    assert fragment.strip() in complete


def test_S02_filtres_coordination_et_qualite_transmis_a_l_api(client, api):
    html = page(client.get("/associations/?coordination=KC&qualite=effectif"))
    assert ("GET", "associations/", {"page": 1, "taille": 20, "coordination": "KC", "qualite": "effectif"}) in api.appels
    assert "Beta Taximen" in html and "Alpha Motards" not in html
    assert '<option value="KC" selected>' in html and 'name="qualite" value="effectif"' in html
    assert "Coordination : Kongo Central." in html


def test_S02_qualite_inconnue_ignoree(client, api):
    client.get("/associations/?qualite=n-importe-quoi")
    liste = [a for a in appels_annuaire(api) if a[2].get("taille") == 20]
    assert liste and all("qualite" not in a[2] for a in liste)


def test_S02_puces_de_qualite_avec_effectifs_et_lien_qui_garde_les_filtres(client, api):
    html = page(client.get("/associations/?coordination=KIN"))
    assert 'aria-label="Qualité (article 8 de la charte)"' in html
    assert 'aria-current="true">Toutes <span class="nombre">1</span>' in html  # un seul résultat dans KIN
    assert 'href="/associations/?coordination=KIN&qualite=fondateur">Fondateurs <span class="nombre">1</span>' in html
    assert 'href="/associations/?coordination=KIN&qualite=effectif">Effectifs <span class="nombre">0</span>' in html


def test_S02_pagination_20_par_page(client, api):
    gros_annuaire(api, 45)
    p1 = page(client.get("/associations/"))
    assert "45 associations membres" in p1 and p1.count('class="association"') == 20 and "Association 20" in p1 and "Association 21" not in p1
    assert 'class="pages"' in p1 and "Page 1 sur 3" in p1
    p3 = page(client.get("/associations/?page=3"))
    assert p3.count('class="association"') == 5 and "Association 45" in p3


def test_S02_page_hors_limite_404(client, api):
    gros_annuaire(api, 5)
    assert client.get("/associations/?page=9").status_code == 404


def test_S02_aucun_resultat_etat_vide_qui_dit_quoi_faire(client, api):
    html = page(client.get("/associations/?q=zzzzzz"))
    assert "Aucune association membre trouvée" in html and "Effacer la recherche" in html


def test_S02_recherche_d_un_seul_caractere_n_est_pas_lancee(client, api):
    html = page(client.get("/associations/?q=a"))
    assert "au moins deux caractères" in html
    assert all("q" not in a[2] for a in appels_annuaire(api))  # aucun appel de recherche


def test_S02_cache_d_une_heure_pour_la_liste(client, api, settings):
    assert settings.CACHE_TTL["associations"] == 3600
    client.get("/associations/")
    avant = len([a for a in appels_annuaire(api)])
    client.get("/associations/")
    assert len(appels_annuaire(api)) == avant  # servi par le cache


def test_S02_cache_d_une_heure_pour_la_fiche(client, api):
    client.get("/associations/alpha-motards/")
    n = len(appels_annuaire(api))
    client.get("/associations/alpha-motards/")
    assert len(appels_annuaire(api)) == n


# ---------- Fiche ----------

def test_S02_fiche_d_une_association(client, api):
    rep = client.get("/associations/alpha-motards/")
    html = page(rep)
    assert rep.status_code == 200 and "<h1" in html and "Alpha Motards" in html
    assert "ALP" in html and "F92/2019/0123" in html and "Fondateur" in html and "Kinshasa" in html
    assert "Siège" in html and "42" in html and "Membres actifs" in html and "10/10/2026" in html
    assert "Vérifier la carte d'un membre" in html
    assert "ne publie ni adresse, ni téléphone, ni nom de responsable" in html


def test_S02_fiche_ne_montre_que_les_champs_connus(client, api):
    corps = charger("api_site_association_detail.json")["body"]
    corps.update({"adresse_siege": "ADRESSE-SECRETE", "telephone": "+243999", "mail": "x@secret.invalid", "responsable": "RESPONSABLE-SECRET", "id": 12})
    api.repondre("associations/alpha-motards/", 200, corps)
    html = page(client.get("/associations/alpha-motards/"))
    assert "SECRET" not in html and "+243999" not in html


def test_S02_fiche_inconnue_404(client, api):
    assert client.get("/associations/inconnue/").status_code == 404


def test_S02_fiche_sans_api_ni_copie_page_indisponible_sobre(client, api):
    api.coupee()
    rep = client.get("/associations/alpha-motards/")
    assert rep.status_code == 503 and "momentanément indisponible" in page(rep)


# ---------- Mode dégradé ----------

def test_S02_api_coupee_derniere_copie_servie_sans_bandeau(client, api):
    client.get("/associations/")
    api.coupee()
    api_client.purger_cache()
    cache.delete("api:panne")
    html = page(client.get("/associations/"))
    assert "Alpha Motards" in html and aucun_message_degrade(html)


def test_S02_api_coupee_sans_copie_etat_indisponible(client, api):
    api.coupee()
    rep = client.get("/associations/")
    html = page(rep)
    assert rep.status_code == 200 and "L'annuaire n'est pas disponible pour le moment" in html and "Réessayer" in html


def test_S02_recherche_sans_api_message_dedie(client, api):
    api.coupee()
    assert "La recherche est momentanément indisponible" in page(client.get("/associations/?q=alpha", HTTP_HX_REQUEST="true"))


def test_S02_verrou_f07_copie_de_secours_servie(client, api):
    client.get("/associations/")
    api.verrouillee()
    api_client.purger_cache()
    html = page(client.get("/associations/"))
    assert "Alpha Motards" in html


# ---------- Mode exemple ----------

def test_S02_mode_exemple_jeu_fictif_et_bandeau_sans_appel(client, api):
    api.inactive()
    rep = client.get("/associations/")
    html = page(rep)
    assert rep.status_code == 200 and "Données d'exemple" not in html and "Association d'exemple 1" in html
    assert "Alpha Motards" not in html and "noindex" in html
    assert appels_annuaire(api) == []


def test_S02_mode_exemple_fiche_d_exemple(client, api):
    api.inactive()
    html = page(client.get("/associations/association-d-exemple-1/"))
    assert "Association d'exemple 1" in html and "Données d'exemple" not in html and "Ville d'exemple" in html
    assert client.get("/associations/alpha-motards/").status_code == 404
    assert appels_annuaire(api) == []


def test_S02_mode_exemple_recherche_et_filtres_sur_le_jeu_d_exemple(client, api):
    api.inactive()
    html = page(client.get("/associations/?q=exemple-7"))
    assert "Association d'exemple 7" in html and "Association d'exemple 8" not in html
    html = page(client.get("/associations/?page=2"))
    assert "Association d'exemple 21" in html


def test_S02_403_inactif_d_un_point_d_acces_bascule_en_exemple(client, api):
    client.get("/")
    api.repondre("associations/", 403, {"statut": "inactif", "detail": "Données réelles désactivées."})
    html = page(client.get("/associations/"))
    assert "Données d'exemple" not in html and "Association d'exemple 1" in html and "Alpha Motards" not in html


def test_S02_jeu_d_exemple_sans_donnee_reelle():
    """Les associations d'exemple sont fictives : sigles et numéros inventés, aucun contact, aucun nom de personne."""
    assert len(exemple.ASSOCIATIONS) >= 20
    for a in exemple.ASSOCIATIONS:
        assert "exemple" in a["nom"].lower() and a["sigle"].startswith("EXEMPLE") and "EXEMPLE" in a["f92"]
        assert set(a) == {"slug", "nom", "sigle", "f92", "qualite", "coordination", "ville_siege", "membres_actifs"}
        assert a["ville_siege"] == "Ville d'exemple"
    interdits = ("@", "+243", "http")
    assert not any(m in str(exemple.ASSOCIATIONS) for m in interdits)


def test_S02_menu_et_sitemap_referencent_l_annuaire(client, api):
    html = page(client.get("/"))
    assert 'href="/associations/"' in html and "Suivre une demande" in html
    sitemap = client.get("/sitemap.xml").content.decode()
    assert "/associations/</loc>" in sitemap and "/associations/alpha-motards/</loc>" in sitemap
    assert "/verifier/" not in sitemap and "/adhesion/suivi/" not in sitemap and "/adhesion/paiement/" not in sitemap


def test_S02_langues_actives_prefixe_et_repli_francais(client, api, langues_completes):
    api.config(langues_actives=["fr", "ln"])
    rep = client.get("/ln/associations/")
    assert rep.status_code == 200 and '<html lang="ln">' in rep.content.decode()
    assert "Alpha Motards" in page(rep)
