# tests/test_visualisation.py
"""Tests de l'écriture des images annotées."""

from pathlib import Path

import cv2
import numpy as np
import pytest

import avatar_sol.visualisation as visu
from avatar_sol.visualisation import _ecrire_image


def test_ecrire_image_chemin_accentue(tmp_path: Path):
    """Un chemin non-ASCII produit bien un fichier non vide.

    cv2.imwrite échoue silencieusement dans ce cas sous Windows.
    """
    dossier = tmp_path / "Château_A" / "Hétérogénéité"
    dossier.mkdir(parents=True)
    chemin = dossier / "test_annote.jpg"

    _ecrire_image(chemin, np.full((10, 10, 3), 128, dtype=np.uint8))

    assert chemin.exists()
    assert chemin.stat().st_size > 0


def test_ecrire_image_relisible(tmp_path: Path):
    """L'image écrite se relit avec les bonnes dimensions."""
    chemin = tmp_path / "Cinétique 6 semaines" / "img.png"
    chemin.parent.mkdir(parents=True)

    _ecrire_image(chemin, np.zeros((7, 11, 3), dtype=np.uint8))

    relue = cv2.imdecode(np.fromfile(str(chemin), dtype=np.uint8), cv2.IMREAD_COLOR)
    assert relue is not None
    assert relue.shape[:2] == (7, 11)


def test_ecrire_image_extension_inconnue(tmp_path: Path):
    """Une extension qu'OpenCV ne sait pas encoder lève OSError."""
    with pytest.raises(OSError):
        _ecrire_image(tmp_path / "img.xyz", np.zeros((5, 5, 3), dtype=np.uint8))


# ── Mise à l'échelle des annotations selon la résolution ──────────────────


def test_facteur_echelle_vaut_un_a_la_resolution_de_reference():
    """Sur une image du corpus de calibration, le facteur est neutre."""
    image = np.zeros((visu.PETIT_COTE_REFERENCE, 4128, 3), dtype=np.uint8)
    assert visu._facteur_echelle(image) == pytest.approx(1.0)


def test_facteur_echelle_suit_le_petit_cote():
    """Le facteur est proportionnel au petit côté, orientation indifférente."""
    paysage = np.zeros((527, 350, 3), dtype=np.uint8)
    portrait = np.zeros((350, 527, 3), dtype=np.uint8)
    attendu = 350 / visu.PETIT_COTE_REFERENCE

    assert visu._facteur_echelle(paysage) == pytest.approx(attendu)
    assert visu._facteur_echelle(portrait) == pytest.approx(attendu)


def test_epaisseur_mise_a_l_echelle_reste_au_moins_un_pixel():
    """Une épaisseur ne doit jamais tomber à zéro (trait invisible)."""
    assert visu._epaisseur_mise_a_echelle(12, 1.0) == 12
    assert visu._epaisseur_mise_a_echelle(12, 0.136) == 2
    assert visu._epaisseur_mise_a_echelle(8, 0.01) == 1


def test_facteur_texte_neutre_au_dessus_du_plancher():
    """Tant que le texte reste lisible, le bloc suit le facteur de l'image."""
    assert visu._facteur_texte(1.0) == pytest.approx(1.0)
    assert visu._facteur_texte(0.5) == pytest.approx(0.5)


def test_facteur_texte_garde_la_plus_petite_police_lisible():
    """Sous le plancher, la plus petite police du bloc s'arrête à la borne."""
    ft = visu._facteur_texte(0.136)
    assert visu.ECHELLE_COMPTES * ft == pytest.approx(visu.ECHELLE_TEXTE_MIN)
    # Le bloc reste homothétique : l'interligne suit le même facteur.
    assert ft > 0.136


def test_facteur_contour_neutre_au_dessus_du_plancher():
    """Tant que les traits restent visibles, les contours suivent le facteur."""
    assert visu._facteur_contour(1.0) == pytest.approx(1.0)
    assert visu._facteur_contour(0.5) == pytest.approx(0.5)


def test_facteur_contour_garde_le_trait_le_plus_fin_visible():
    """Sous le plancher, le trait des nervures s'arrête à EPAISSEUR_TRAIT_MIN."""
    fc = visu._facteur_contour(0.136)
    assert visu._epaisseur_mise_a_echelle(visu.EPAISSEUR_CELLULES, fc) == (
        visu.EPAISSEUR_TRAIT_MIN
    )
    # Le rapport silhouette / nervures reste lisible : magenta plus épais.
    assert visu._epaisseur_mise_a_echelle(visu.EPAISSEUR_SILHOUETTE, fc) > (
        visu.EPAISSEUR_TRAIT_MIN
    )
