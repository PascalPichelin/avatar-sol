# tests/test_modele.py
"""Tests de l'érosion des cellules du modèle."""

import numpy as np

from avatar_sol.modele import eroder_cellules


def _cellule_carree() -> np.ndarray:
    """Une cellule 60x60 au centre d'une image 100x100."""
    cellule = np.zeros((100, 100), dtype=np.uint8)
    cellule[20:80, 20:80] = 255
    return cellule


def test_eroder_cellules_retire_une_bande_au_bord():
    """Rayon 5 : il reste le carré intérieur 50x50, éloigné du squelette."""
    (erodee,) = eroder_cellules([_cellule_carree()], 5)
    assert int((erodee > 0).sum()) == 50 * 50
    assert erodee[25:75, 25:75].all()


def test_eroder_cellules_rayon_nul_ne_change_rien():
    cellule = _cellule_carree()
    (erodee,) = eroder_cellules([cellule], 0)
    assert np.array_equal(erodee, cellule)
