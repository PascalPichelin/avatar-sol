# avatar_sol/config.py
"""Paramètres calibrables du pipeline, centralisés dans un objet Config.

Usage :
    config = Config()                # valeurs par défaut
    config.tolerance_teinte_fond = 25
    config.appliquer()               # patche les constantes des modules

Pour changer une valeur par défaut, modifier avatar_sol/_defaults.py.
"""

from __future__ import annotations

from dataclasses import dataclass

import avatar_sol.recalage as _rec
import avatar_sol.segmentation as _seg
import avatar_sol.visualisation as _visu
from avatar_sol._defaults import (
    ALPHA_OVERLAY,
    CORRIGER_ILOTS_ISOLES,
    EROSION_CELLULES_PX,
    IOU_MIN_ACCEPTABLE,
    LARGEUR_BANDE_FINE_PX,
    RATIO_MASQUE_MAX_ACCEPTE,
    SATURATION_MIN_FOND,
    TAILLE_RECALAGE_PX,
    TAUX_PAR_CELLULE,
    TOLERANCE_TEINTE_FOND,
    TRAITER_IMAGES_REJETEES,
    VALEUR_MIN_FOND,
)


@dataclass
class Config:
    # ── Segmentation (avatar_sol/segmentation.py) ─────────────────────────
    tolerance_teinte_fond: int = TOLERANCE_TEINTE_FOND
    saturation_min_fond: int = SATURATION_MIN_FOND
    valeur_min_fond: int = VALEUR_MIN_FOND
    ratio_masque_max_accepte: float = RATIO_MASQUE_MAX_ACCEPTE
    # ── Recalage (avatar_sol/recalage.py) ─────────────────────────────────
    iou_min_acceptable: float = IOU_MIN_ACCEPTABLE
    taille_recalage_px: int = TAILLE_RECALAGE_PX
    # ── Verdict (lu directement par pipeline.analyser) ─────────────────────
    corriger_ilots_isoles: bool = CORRIGER_ILOTS_ISOLES
    erosion_cellules_px: int = EROSION_CELLULES_PX
    taux_par_cellule: bool = TAUX_PAR_CELLULE
    largeur_bande_fine_px: int = LARGEUR_BANDE_FINE_PX
    traiter_images_rejetees: bool = TRAITER_IMAGES_REJETEES
    # ── Visualisation (avatar_sol/visualisation.py) ────────────────────────
    alpha_overlay: float = ALPHA_OVERLAY

    def appliquer(self) -> None:
        """Patche les constantes de modules avec les valeurs courantes."""
        _seg.TOLERANCE_TEINTE_FOND = self.tolerance_teinte_fond
        _seg.SATURATION_MIN_FOND = self.saturation_min_fond
        _seg.VALEUR_MIN_FOND = self.valeur_min_fond
        _seg.RATIO_MASQUE_MAX_ACCEPTE = self.ratio_masque_max_accepte
        _rec.TAILLE_RECALAGE_PX = self.taille_recalage_px
        _visu.ALPHA_OVERLAY = self.alpha_overlay
