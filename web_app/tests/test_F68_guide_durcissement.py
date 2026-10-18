"""F-68 : durcissement du guide (audit sécurité et relecture) : marques indentées, liens des légendes, nom de fichier des captures, figure absente."""
import json

import pytest

from coptapp.services import guide
from tests.test_F68_guide_utilisateur import CAPTURES, cache_vide, dossier_essai  # noqa: F401
from tests.test_F21_matrice_roles import monde  # noqa: F401


def test_F68_guide_marque_indentee_refusee_jamais_de_fuite(dossier_essai):
    """Un bloc « pour » décalé dans une liste ne serait pas reconnu par le filtre : il est refusé, pas laissé passer."""
    dossier_essai('01-un.md', '- élément\n\n  :::: pour VA\n  Secret du validateur.\n  ::::\n')
    with pytest.raises(guide.GuideErreur, match='indentée'):
        guide._construire('ED')
    with pytest.raises(guide.GuideErreur, match='indentée'):
        guide.filtrer_blocs_par_role('1. étape\n   ::: attention\n   texte\n   :::\n', 'AT')


def test_F68_guide_lien_dans_une_legende_de_capture_meme_politique_que_le_corps(dossier_essai):
    dossier_essai('01-un.md', ':::: capture c1\nVoir [le lien](https://exemple.invalid/x) et [la section](#un)\n::::\n')
    html = str(guide._construire('AT')['sections'][0]['html'])
    assert 'href="https://exemple.invalid' not in html and 'le lien' in html and 'href="#un"' in html


def test_F68_guide_legende_de_figure_avec_lien_exterieur_sans_erreur(dossier_essai):
    dossier_essai('01-un.md', ':::: figure circuit\nLégende [piège](javascript:alert(1)) [ext](https://x.invalid)\n::::\n')
    html = str(guide._construire('AT')['sections'][0]['html'])
    assert 'href="javascript:' not in html and 'href="https://x.invalid' not in html and 'piège' in html


@pytest.mark.parametrize('fichier', ['../secret.webp', 'sous/dossier.webp', 'c1.png', '', 'c1.webp\\x', '/etc/passwd.webp'])
def test_F68_guide_nom_de_fichier_de_capture_invalide_refuse(dossier_essai, tmp_path, fichier):
    donnees = json.loads(json.dumps(CAPTURES))
    donnees['captures']['c1']['fichier'] = fichier
    (tmp_path / 'img' / 'captures.json').write_text(json.dumps(donnees), encoding='utf-8')
    dossier_essai('01-un.md', ':::: capture c1\nLégende\n::::\n')
    with pytest.raises(guide.GuideErreur, match='nom de fichier invalide'):
        guide._construire('AT')


def test_F68_guide_figure_sans_gabarit_leve_une_erreur_journalisee(dossier_essai, monkeypatch, caplog):
    from django.template import TemplateDoesNotExist

    def absent(*_a, **_k):
        raise TemplateDoesNotExist('guide/figures/_circuit.html')
    monkeypatch.setattr(guide, 'get_template', absent)
    dossier_essai('01-un.md', ':::: figure circuit\nLégende\n::::\n')
    with pytest.raises(guide.GuideErreur, match='absent'):
        guide._construire('AT')
    assert any('gabarit de figure absent' in r.getMessage() for r in caplog.records)


def test_F68_guide_toutes_les_figures_connues_ont_leur_gabarit():
    from django.template.loader import get_template
    for nom in guide.FIGURES_CONNUES:
        get_template(f'guide/figures/_{nom}.html')
