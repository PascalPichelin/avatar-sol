# tests/test_verdict.py
"""Tests du verdict, des îlots isolés, des bandes fines et du verdict par cellule."""

import numpy as np

from avatar_sol.modele import eroder_cellules
from avatar_sol.verdict import (
    detecter_bandes_fines,
    detecter_ilots_isoles,
    verdict_image,
    verdict_par_cellule,
)

IDENTITE = np.eye(3, dtype=np.float64)


def _cellule_carree() -> list[np.ndarray]:
    """Une cellule 60x60 au centre d'une image 100x100, repère identité."""
    cellule = np.zeros((100, 100), dtype=np.uint8)
    cellule[20:80, 20:80] = 255
    return [cellule]


def _fond_dans_cellule() -> np.ndarray:
    """Fond visible partout dans la cellule, squelette plein autour."""
    fond = np.zeros((100, 100), dtype=bool)
    fond[20:80, 20:80] = True
    return fond


def test_ilot_entoure_de_fond_est_isole():
    """Un îlot non-fond sans contact avec le squelette est détecté."""
    fond = _fond_dans_cellule()
    fond[45:55, 45:55] = False

    ilots = detecter_ilots_isoles(fond, _cellule_carree(), IDENTITE)

    assert ilots[45:55, 45:55].all()
    assert int(ilots.sum()) == 100


def test_zone_rattachee_au_squelette_est_conservee():
    """Une zone intacte qui touche le bord de la cellule reste intacte."""
    fond = _fond_dans_cellule()
    fond[20:40, 20:40] = False

    ilots = detecter_ilots_isoles(fond, _cellule_carree(), IDENTITE)

    assert not ilots.any()


def test_contact_en_diagonale_suffit_a_rattacher():
    """Connexité 8 : un contact par un coin rattache au squelette.

    Choix prudent : on ne requalifie en disparu que ce qui est franchement
    détaché, jamais une bio intacte reliée par un pont fin.
    """
    fond = _fond_dans_cellule()
    fond[20:41, 20] = False    # bande rattachée à la nervure gauche
    fond[41:50, 21:30] = False  # îlot relié à la bande par le seul coin (40,20)-(41,21)

    ilots = detecter_ilots_isoles(fond, _cellule_carree(), IDENTITE)

    assert not ilots.any()


def test_correction_augmente_le_pourcentage_disparu():
    """Requalifier un îlot en fond augmente la surface disparue d'autant."""
    fond = _fond_dans_cellule()
    fond[45:55, 45:55] = False
    cellules = _cellule_carree()

    avant = verdict_image(fond, cellules, IDENTITE)
    apres = verdict_image(fond | detecter_ilots_isoles(fond, cellules, IDENTITE), cellules, IDENTITE)

    assert avant.aire_disparue == 3600 - 100
    assert apres.aire_disparue == 3600
    assert apres.pourcentage_disparu_global == 100.0


def test_bandes_fines_largeur_nulle_ne_change_rien():
    """Largeur 0 : aucun pixel requalifié, on garde l'algorithme actuel."""
    fond = _fond_dans_cellule()
    fond[20:80, 20:24] = False  # bande de 4 px le long de la nervure gauche

    bandes = detecter_bandes_fines(fond, _cellule_carree(), IDENTITE, 0)

    assert not bandes.any()


def test_bande_fine_le_long_d_une_nervure_est_detectee():
    """Cellule vide bordée d'une bande intacte de 4 px : la bande est requalifiée."""
    fond = _fond_dans_cellule()
    fond[20:80, 20:24] = False

    bandes = detecter_bandes_fines(fond, _cellule_carree(), IDENTITE, 10)

    assert bandes[20:80, 20:24].all()
    assert int(bandes.sum()) == 60 * 4


def test_cellule_pleine_reste_intacte():
    """Sans fond visible, l'ouverture qui arrondit les coins ne requalifie rien."""
    fond = np.zeros((100, 100), dtype=bool)

    bandes = detecter_bandes_fines(fond, _cellule_carree(), IDENTITE, 10)

    assert not bandes.any()


def test_zone_intacte_large_est_conservee():
    """Une moitié de cellule intacte (30 px de large) survit à l'ouverture.

    Seuls les deux coins qui touchent le fond peuvent être arrondis.
    """
    fond = _fond_dans_cellule()
    fond[20:80, 20:50] = False

    bandes = detecter_bandes_fines(fond, _cellule_carree(), IDENTITE, 10)

    assert int(bandes.sum()) < 50


def test_largeur_suit_l_echelle_du_recalage():
    """La largeur est en px du modèle : à l'échelle 0,5, 10 px modèle = 5 px photo.

    Une bande de 6 px photo dépasse 5 px : elle est conservée.
    """
    fond = _fond_dans_cellule()
    fond[20:80, 20:26] = False
    cellule_modele = np.zeros((200, 200), dtype=np.uint8)
    cellule_modele[40:160, 40:160] = 255
    demi = np.diag([0.5, 0.5, 1.0])

    bandes = detecter_bandes_fines(fond, [cellule_modele], demi, 10)

    assert not bandes[30:70, 20:26].any()


# ── Verdict par cellule ──────────────────────────────────────────────────────
# Cellule 20:80, érodée de 10 px : cœur 30:70 (bord compris), bande de 10 px.


def _coeur_carre() -> list[np.ndarray]:
    return eroder_cellules(_cellule_carree(), 10)


def test_trou_central_mesure_la_cellule_entiere():
    """Trous à l'intérieur du cœur : la bande intacte compte au dénominateur."""
    fond = np.zeros((100, 100), dtype=bool)
    fond[45:55, 45:55] = True

    verdict = verdict_par_cellule(fond, _cellule_carree(), _coeur_carre(), IDENTITE)

    assert verdict.aire_totale == 3600
    assert verdict.aire_disparue == 100


def test_coeur_vide_jusqu_au_bord_prend_le_taux_du_coeur():
    """Liseré intact au bord du cœur d'un côté : le taux reste celui du cœur,
    le liseré ne garde pas la bande intacte."""
    fond = _fond_dans_cellule()
    fond[20:80, 20:33] = False  # bande claire plus large que l'érosion à gauche

    verdict = verdict_par_cellule(fond, _cellule_carree(), _coeur_carre(), IDENTITE)

    taux_coeur = verdict_image(fond, _coeur_carre(), IDENTITE).pourcentage_disparu_global
    assert abs(verdict.pourcentage_disparu_global - taux_coeur) < 0.05


def test_cellule_vide_et_cellule_intacte_pesent_autant():
    """Deux cellules de même taille, l'une vide, l'autre intacte : 50 %.

    Mesurer la cellule vide sur son seul cœur et l'intacte en entier
    donnerait moins (la cellule vide pèserait moins)."""
    gauche = np.zeros((100, 200), dtype=np.uint8)
    gauche[20:80, 20:80] = 255
    droite = np.zeros((100, 200), dtype=np.uint8)
    droite[20:80, 120:180] = 255
    entieres = [gauche, droite]
    fond = np.zeros((100, 200), dtype=bool)
    fond[20:80, 20:80] = True

    verdict = verdict_par_cellule(fond, entieres, eroder_cellules(entieres, 10), IDENTITE)

    assert verdict.pourcentage_disparu_global == 50.0


def test_cellule_sans_coeur_est_ecartee():
    """Une cellule trop fine pour avoir un cœur ne compte pas, comme avec
    l'érosion simple."""
    fine = np.zeros((100, 100), dtype=np.uint8)
    fine[20:80, 82:88] = 255
    entieres = _cellule_carree() + [fine]

    verdict = verdict_par_cellule(
        _fond_dans_cellule(), entieres, eroder_cellules(entieres, 10), IDENTITE
    )

    assert verdict.aire_totale == 3600
    assert verdict.pourcentage_disparu_global == 100.0


def test_cellules_touchees_distingue_trou_central_et_trou_au_bord():
    central = np.zeros((100, 100), dtype=bool)
    central[45:55, 45:55] = True
    au_bord = np.zeros((100, 100), dtype=bool)
    au_bord[40:60, 55:71] = True

    def touchee(fond):
        return verdict_par_cellule(
            fond, _cellule_carree(), _coeur_carre(), IDENTITE
        ).cellules_touchees[0]

    assert not touchee(central)
    assert touchee(au_bord)
