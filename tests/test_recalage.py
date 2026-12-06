# tests/test_recalage.py
"""Tests du recalage — bouchage de silhouette et similitude."""

from pathlib import Path

import cv2
import numpy as np
import pytest

from avatar_sol._defaults import IOU_MIN_ACCEPTABLE
from avatar_sol.modele import charger_modele
from avatar_sol.pipeline import CHEMIN_MODELE
from avatar_sol.recalage import boucher_silhouette, recaler_modele
from avatar_sol.segmentation import segmenter_avatar

IMAGES_TEST = Path(__file__).parent / "images"
IMG_DEFORMEE = IMAGES_TEST / "deformation" / "8_b.jpg"
IMG_REELLE = IMAGES_TEST / "Forme_bio_pleine.png"


def _anneau(taille: int, bord: int, epaisseur: int) -> np.ndarray:
    """Carré creux : un contour fermé avec un trou intérieur."""
    m = np.zeros((taille, taille), dtype=np.uint8)
    m[bord:-bord, bord:-bord] = 255
    interne = bord + epaisseur
    m[interne:-interne, interne:-interne] = 0
    return m


def test_bouche_un_trou_interieur():
    """Comportement de base : le trou d'un anneau centré est rempli."""
    rempli = boucher_silhouette(_anneau(200, 40, 20))

    assert rempli[100, 100] == 255, "le centre doit être rempli"
    assert rempli[2, 2] == 0, "le fond hors de l'anneau doit rester fond"


def test_masque_touchant_un_coin_ne_remplit_pas_tout():
    """Un masque atteignant le coin (0, 0) ne doit pas avaler l'image entière.

    Le flood-fill part du coin en supposant qu'il est du fond. Quand la
    segmentation atteint ce coin, le germe tombe dans le masque : le
    remplissage se propage dans le masque au lieu du fond, et l'inversion
    déclare tout le fond « intérieur ». La silhouette couvre alors 100 % de
    l'image, ce qui fausse le recalage et l'IoU en aval.
    """
    m = np.zeros((200, 200), dtype=np.uint8)
    m[0:60, 0:60] = 255  # bloc collé au coin supérieur gauche

    rempli = boucher_silhouette(m)

    fraction = float((rempli > 0).mean())
    assert fraction < 0.5, (
        f"la silhouette couvre {fraction:.1%} de l'image alors que le masque "
        "n'en occupe que 9 %"
    )
    assert rempli[150, 150] == 0, "le coin opposé doit rester du fond"


def test_masque_touchant_un_coin_bouche_quand_meme_les_trous():
    """La correction du germe ne doit pas désactiver le bouchage."""
    m = _anneau(200, 40, 20)
    m[0:30, 0:30] = 255  # bloc parasite collé au coin, en plus de l'anneau

    rempli = boucher_silhouette(m)

    assert rempli[100, 100] == 255, "le trou de l'anneau doit rester rempli"
    assert float((rempli > 0).mean()) < 0.9


# ── Similitude ───────────────────────────────────────────────────────────────


def _parametres(transformation: np.ndarray) -> tuple[float, float, float, np.ndarray]:
    """(anisotropie, angle°, échelle, termes de perspective) d'une matrice 3x3."""
    H = transformation.astype(np.float64) / transformation[2, 2]
    sv = np.linalg.svd(H[:2, :2], compute_uv=False)
    angle = float(np.degrees(np.arctan2(H[1, 0], H[0, 0])))
    return float(sv[0] / sv[1]), angle, float(np.sqrt(abs(np.linalg.det(H[:2, :2])))), H[2, :2]


def _ecart_angle(a: float, b: float) -> float:
    """Écart signé entre deux angles en degrés, ramené dans [-180, 180)."""
    return (a - b + 180.0) % 360.0 - 180.0


# Au-delà de 90°, l'avatar a la pointe en bas : cas réel du corpus, que l'ECC
# repliait vers une rotation fausse (review 2026-10-10, constat #2).
@pytest.mark.parametrize("rotation", [30, 135, 150, 180, 210, -170])
def test_recalage_retrouve_une_similitude_connue(rotation):
    """Silhouette du modèle tournée, réduite à 0,4 : on retrouve la similitude."""
    modele = charger_modele(CHEMIN_MODELE)
    # Toile assez grande pour contenir le modèle réduit sous toute rotation.
    h, w = 1800, 1800
    M = cv2.getRotationMatrix2D((0, 0), -rotation, 0.4)
    M[:, 2] += (900, 900) - M[:, :2] @ (np.array(modele.silhouette.shape[::-1]) / 2)
    photo = cv2.warpAffine(modele.silhouette, M, (w, h), flags=cv2.INTER_NEAREST)

    res = recaler_modele(photo, modele.silhouette, (h, w))

    anisotropie, angle, echelle, perspective = _parametres(res.transformation)
    assert res.iou > 0.97
    assert anisotropie == pytest.approx(1.0, abs=1e-3)
    assert np.allclose(perspective, 0.0)
    assert _ecart_angle(angle, rotation) == pytest.approx(0.0, abs=1.0)
    assert echelle == pytest.approx(0.4, rel=0.02)
    # Le CSV rapporte la transformation retenue, pas l'estimation initiale.
    assert _ecart_angle(res.rotation_deg, angle) == pytest.approx(0.0, abs=1e-3)
    assert res.echelle == pytest.approx(echelle, rel=1e-4)


@pytest.mark.parametrize("rotation", [0, 170, 180])
def test_recalage_affine_une_init_imparfaite_a_tout_angle(rotation):
    """Un appendice (fil, clip) fausse l'init par moments : l'ECC doit la
    corriger, pointe en bas comme en haut. Sans ECC l'IoU plafonne à ~0,956 ;
    sans pré-rotation du modèle, l'ECC repliait les angles au-delà de 90°."""
    silhouette = charger_modele(CHEMIN_MODELE).silhouette
    avec_appendice = silhouette.copy()
    ys, xs = np.nonzero(silhouette)
    cx, cy = int(xs.mean()), int(ys.mean())
    cv2.rectangle(avec_appendice, (cx + 200, cy - 100), (cx + 1400, cy + 100), 255, -1)
    h, w = 1800, 1800
    M = cv2.getRotationMatrix2D((0, 0), -rotation, 0.4)
    M[:, 2] += (900, 900) - M[:, :2] @ (np.array(silhouette.shape[::-1]) / 2)
    photo = cv2.warpAffine(avec_appendice, M, (w, h), flags=cv2.INTER_NEAREST)

    res = recaler_modele(photo, silhouette, (h, w))

    assert res.iou > 0.97


@pytest.mark.skipif(not IMG_REELLE.exists(), reason="Forme_bio_pleine.png absent")
def test_recalage_photo_reelle_pointe_en_bas():
    """Une vraie photo retournée de 180° se recale aussi bien que l'originale."""
    bgr = cv2.imdecode(np.fromfile(str(IMG_REELLE), np.uint8), cv2.IMREAD_COLOR)
    silhouette = charger_modele(CHEMIN_MODELE).silhouette

    ious = []
    for image in (bgr, cv2.rotate(bgr, cv2.ROTATE_180)):
        masque, _ = segmenter_avatar(image)
        ious.append(recaler_modele(masque, silhouette, image.shape[:2]).iou)

    assert ious[0] > IOU_MIN_ACCEPTABLE
    assert ious[1] == pytest.approx(ious[0], abs=0.01)


@pytest.mark.skipif(not IMG_DEFORMEE.exists(), reason="deformation/8_b.jpg absent")
def test_recalage_ne_deforme_pas_le_modele():
    """Silhouette photo tronquée (plastique translucide non capté) : le modèle
    garde sa forme. L'homographie le cisaillait (anisotropie 1,38)."""
    bgr = cv2.imdecode(np.fromfile(str(IMG_DEFORMEE), np.uint8), cv2.IMREAD_COLOR)
    masque, _ = segmenter_avatar(bgr)
    res = recaler_modele(masque, charger_modele(CHEMIN_MODELE).silhouette, bgr.shape[:2])

    anisotropie, _, _, perspective = _parametres(res.transformation)
    assert anisotropie == pytest.approx(1.0, abs=1e-3)
    assert np.allclose(perspective, 0.0)
