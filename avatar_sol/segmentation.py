"""Segmentation avatar / fond par seuillage de la saturation.

Principe : le fond est saturé (rouge-orangé), l'avatar (blanc translucide)
est désaturé. Le canal S de HSV est le discriminant naturel. Le seuil est
choisi automatiquement par la méthode d'Otsu, plafonné par une estimation
issue des bords de l'image pour résister aux fonds contaminés.

NB : on ne bouche PAS les trous du masque ici. Pour Forme_bio_vide.png le
masque est un treillis (nervures seules) et c'est précisément le signal
qu'on veut conserver pour les étapes suivantes. Le bouchage en silhouette
pleine est local à l'étape de recalage.
"""

from __future__ import annotations

import cv2
import numpy as np


# Constantes calibrables — valeur par défaut dans avatar_sol/_defaults.py.
from avatar_sol._defaults import (
    RATIO_MASQUE_MAX_ACCEPTE,  # au-delà, la segmentation est déclarée échouée
    TOLERANCE_TEINTE_FOND,  # tolérance angulaire teinte (unités OpenCV, 1=2°)
    SATURATION_MIN_FOND,    # plancher absolu de saturation pour le fond
    VALEUR_MIN_FOND,        # luminance minimale du fond (exclut la terre foncée)
)

# Marge soustraite au 10e percentile de saturation des pixels fond (Otsu)
# pour obtenir le seuil adaptatif par image. Calibrée pour laisser passer
# les pixels de fond légèrement désaturés tout en restant au-dessus du blanc.
_SATURATION_FOND_MARGE = 20

# Ratio maximal de pixels qu'un masque Otsu plausible peut couvrir. Interne
# à la segmentation : il déclenche la correction par les bords, il ne rejette
# pas l'image — c'est RATIO_MASQUE_MAX_ACCEPTE qui joue ce rôle, en aval.
# Un avatar occupe typiquement 10–15 % de l'image. Si Otsu en retourne
# davantage (fond contaminé → mauvaise vallée), on active la correction
# par les bords. Marge généreuse à 25 % pour les avatars grands ou
# peu dégradés sans risquer de déclencher la correction à tort.
_RATIO_MAX_MASQUE_AVATAR = 0.25

# Facteur appliqué à la médiane de saturation des bords pour obtenir
# le plafond de seuil de secours. Utilisé uniquement si le masque Otsu
# dépasse _RATIO_MAX_MASQUE_AVATAR.
_SATURATION_OTSU_FACTEUR_BORDS = 0.50


def segmenter_avatar(image_bgr: np.ndarray) -> tuple[np.ndarray, int]:
    """Isole l'avatar du fond et renvoie le masque binaire correspondant.

    Args:
        image_bgr: Image source en BGR (telle que renvoyée par cv2.imread).

    Returns:
        Tuple (masque, seuil_utilise) où masque est uint8 (0/255) valant 255
        sur l'avatar et seuil_utilise est le seuil de saturation appliqué
        (Otsu ou seuil corrigé depuis les bords si Otsu a dévié).
    """
    if image_bgr.ndim != 3 or image_bgr.shape[2] != 3:
        raise ValueError("image_bgr doit être une image BGR (HxWx3).")

    # BGR -> HSV : on travaille sur la saturation, plus stable que la
    # luminance face aux ombres modérées.
    image_hsv = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2HSV)
    saturation = image_hsv[:, :, 1]

    # Otsu choisit automatiquement le seuil qui sépare au mieux les deux
    # modes de la distribution (ici : avatar faible-S vs fond fort-S).
    # Limitation : quand le fond est contaminé (terre éparse, usure), son S
    # devient hétérogène et Otsu trouve la vallée entre « fond sale » et
    # « fond propre » plutôt qu'entre avatar et fond → seuil trop élevé,
    # masque couvrant 40–50 % de l'image au lieu de 10–15 %.
    # Correction : si le masque Otsu dépasse _RATIO_MAX_MASQUE_AVATAR,
    # le seuil est recalculé depuis la médiane S des bords (fond dominant).
    seuil_otsu, masque_brut = cv2.threshold(
        saturation, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU
    )
    seuil_utilise = int(seuil_otsu)
    if masque_brut.mean() / 255 > _RATIO_MAX_MASQUE_AVATAR:
        h_img, w_img = saturation.shape
        marge = max(50, min(h_img, w_img) // 8)
        S_bords = np.concatenate([
            saturation[:marge, :].ravel(),
            saturation[-marge:, :].ravel(),
            saturation[:, :marge].ravel(),
            saturation[:, -marge:].ravel(),
        ])
        seuil_utilise = max(30, int(np.median(S_bords) * _SATURATION_OTSU_FACTEUR_BORDS))
        _, masque_brut = cv2.threshold(saturation, seuil_utilise, 255, cv2.THRESH_BINARY_INV)

    # MORPH_OPEN retire les petits pixels isolés (érosion puis dilatation).
    # Kernel ELLIPSE 3x3 : minimal, pour ne pas attaquer les nervures fines.
    noyau_open = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    masque_propre = cv2.morphologyEx(masque_brut, cv2.MORPH_OPEN, noyau_open)

    masque_central = _garder_composante_centrale(masque_propre)
    return masque_central, seuil_utilise


def affiner_masque_fond(
    image_bgr: np.ndarray,
    masque_avatar: np.ndarray,
) -> tuple[np.ndarray, dict]:
    """Renvoie un masque booléen des pixels « fond visible » par teinte.

    On calibre la teinte du fond à partir des pixels qu'Otsu a déjà classés
    fond (`masque_avatar == 0`), puis on déclare « fond » TOUT pixel dont
    la teinte est proche de cette référence ET dont la saturation dépasse
    `SATURATION_MIN_FOND`.

    Cette définition par teinte+saturation remplace celle par Otsu seul,
    qui souffrait d'un double biais :
      - Otsu ratait les pixels de fond désaturés (ombres, reflets).
      - Otsu attrapait à tort les petites crevasses sombres saturées
        dans la bio/terre (couleur marron foncée, mais saturation haute).

    Le filtre par teinte rejette ces faux positifs marron parce que leur
    teinte est éloignée de celle du fond (bleu ou orange selon la photo).
    Le seuil saturation rejette le plastique blanc (S très bas, teinte
    aléatoire).

    Args:
        image_bgr: Photo originale en BGR.
        masque_avatar: Masque uint8 issu de `segmenter_avatar`. Sert
            uniquement à calibrer la teinte de référence du fond.

    Returns:
        Tuple (fond_visible, stats) où fond_visible est un tableau booléen
        (H, W) True là où le fond est visible, et stats est un dict avec les
        clés 'teinte_deg' (0-360), 'saturation_mediane', 'valeur_mediane',
        'seuil_sat' (seuil de saturation effectivement utilisé).
    """
    image_hsv = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2HSV)
    H = image_hsv[:, :, 0]
    S = image_hsv[:, :, 1]
    V = image_hsv[:, :, 2]

    fond_brut = masque_avatar == 0
    stats_vides: dict = {'teinte_deg': 0.0, 'saturation_mediane': 0.0, 'valeur_mediane': 0.0, 'seuil_sat': SATURATION_MIN_FOND}
    if not fond_brut.any():
        return fond_brut, stats_vides

    # Médiane circulaire de la teinte : la teinte vit sur un cercle, donc on
    # passe par les angles (cos, sin) avant de faire la moyenne. La teinte
    # OpenCV étant codée sur 0..179 (1 unité = 2°), on multiplie par 2°.
    angles = H[fond_brut].astype(np.float32) * (2.0 * np.pi / 180.0)
    cos_med = float(np.median(np.cos(angles)))
    sin_med = float(np.median(np.sin(angles)))
    teinte_ref = float(np.arctan2(sin_med, cos_med))

    # LUT sur les 180 valeurs possibles de H (0-179 en OpenCV, 1 unité = 2°).
    # Calcule cos(angle_h - teinte_ref) pour chaque valeur entière de H,
    # puis lookup vectorisé : H (uint8) indexe directement le tableau.
    # Évite 12M+ appels cos + arccos par pixel → 180 cos + lookup.
    h_lut = np.arange(180, dtype=np.float32) * (2.0 * np.pi / 180.0)
    cos_lut = np.cos(h_lut - teinte_ref)
    cos_diff = cos_lut[H]

    # arccos(cos_diff) < tolerance_rad  ⟺  cos_diff > cos(tolerance_rad)
    # (arccos décroissante sur [0, π] : on inverse la comparaison, pas d'arccos plein image)
    tolerance_rad = TOLERANCE_TEINTE_FOND * 2.0 * np.pi / 180.0
    # Seuil adaptatif : p10 de la saturation des pixels fond Otsu moins la
    # marge, planché à SATURATION_MIN_FOND. S'adapte automatiquement aux
    # fonds moins saturés (éclairage, matériau) sans réglage manuel.
    seuil_sat = max(SATURATION_MIN_FOND, int(np.percentile(S[fond_brut], 10)) - _SATURATION_FOND_MARGE)
    fond_visible = (cos_diff > float(np.cos(tolerance_rad))) & (S > seuil_sat) & (V > VALEUR_MIN_FOND)

    stats: dict = {
        'teinte_deg': float(np.degrees(teinte_ref)) % 360.0,
        'saturation_mediane': float(np.median(S[fond_brut])),
        'valeur_mediane': float(np.median(V[fond_brut])),
        'seuil_sat': seuil_sat,
    }
    return fond_visible, stats



def _garder_composante_centrale(masque: np.ndarray) -> np.ndarray:
    """Conserve uniquement la plus grande composante connexe proche du centre.

    L'avatar est censé être centré dans la photo. Cette fonction élimine les
    artefacts en périphérie (ombres, marques de table) en ne gardant que la
    grosse composante centrale.
    """
    nb_labels, labels, stats, centroides = cv2.connectedComponentsWithStats(
        masque, connectivity=8
    )
    if nb_labels <= 1:
        return masque  # aucune composante non-fond, on renvoie tel quel.

    h, w = masque.shape
    centre_image = np.array([w / 2.0, h / 2.0])

    # Score = aire pondérée par 1/(1 + distance au centre). Favorise les
    # composantes grandes ET centrées.
    meilleur_label = -1
    meilleur_score = -1.0
    for label in range(1, nb_labels):
        aire = stats[label, cv2.CC_STAT_AREA]
        cx, cy = centroides[label]
        distance = np.hypot(cx - centre_image[0], cy - centre_image[1])
        score = aire / (1.0 + distance)
        if score > meilleur_score:
            meilleur_score = score
            meilleur_label = label

    return ((labels == meilleur_label).astype(np.uint8)) * 255
