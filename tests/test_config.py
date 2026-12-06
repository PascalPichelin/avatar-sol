# tests/test_config.py
import avatar_sol.recalage as rec
import avatar_sol.segmentation as seg
import avatar_sol.visualisation as visu
from avatar_sol.config import Config


def test_valeurs_par_defaut_coherentes_avec_modules():
    """Les défauts Config doivent correspondre aux constantes des modules."""
    c = Config()
    assert c.tolerance_teinte_fond == seg.TOLERANCE_TEINTE_FOND
    assert c.saturation_min_fond == seg.SATURATION_MIN_FOND
    assert c.taille_recalage_px == rec.TAILLE_RECALAGE_PX
    assert c.alpha_overlay == visu.ALPHA_OVERLAY


def test_appliquer_patche_les_modules():
    """appliquer() doit modifier les constantes des modules."""
    c = Config(
        tolerance_teinte_fond=42,
        saturation_min_fond=111,
        taille_recalage_px=256,
        alpha_overlay=0.30,
    )
    c.appliquer()
    assert seg.TOLERANCE_TEINTE_FOND == 42
    assert seg.SATURATION_MIN_FOND == 111
    assert rec.TAILLE_RECALAGE_PX == 256
    assert visu.ALPHA_OVERLAY == 0.30
    # Restaurer les valeurs par défaut pour ne pas polluer les autres tests
    Config().appliquer()


def test_appliquer_idempotent():
    """Appeler appliquer() deux fois de suite ne doit pas poser de problème."""
    c = Config()
    c.appliquer()
    c.appliquer()
    assert seg.TOLERANCE_TEINTE_FOND == c.tolerance_teinte_fond
