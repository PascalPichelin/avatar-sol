"""Lecture du PNG modèle (Forme_avatar.png).

Le PNG modèle est l'image de référence à 3 couleurs : fond noir, squelette
blanc (contour + nervures), cellules biodégradables vertes. Ce module en
extrait deux choses utiles aux étapes suivantes :

- la silhouette pleine de l'avatar (blanc + vert, bouchée) qui sert d'ancre
  au recalage ;
- la liste des cellules individuelles (un masque binaire par cellule), qui
  sont les régions à classer pleine/vide dans la photo.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np


# Aire minimale (en pixels) pour qu'une composante connexe biodégradable
# soit considérée comme une vraie cellule et non comme du bruit.
AIRE_MIN_CELLULE = 200


@dataclass
class Modele:
    """Représentation du PNG modèle après extraction.

    Attributes:
        silhouette: Masque binaire (uint8, 0/255) de l'avatar complet, bouché.
        cellules: Liste de masques binaires (uint8, 0/255), un par cellule
            biodégradable.
        ratio_bio_silhouette: Fraction de la silhouette qui est de la zone
            biodégradable (aire bio modèle / aire silhouette modèle).
            Constante du PNG, indépendante de la taille de la photo, sert
            au verdict par silhouette : aire_bio_attendue_photo =
            ratio_bio_silhouette × aire_silhouette_photo.
    """

    silhouette: np.ndarray
    cellules: list[np.ndarray]
    ratio_bio_silhouette: float


@lru_cache(maxsize=None)
def charger_modele(chemin_png: str | Path) -> Modele:
    """Charge le PNG modèle et en extrait silhouette + cellules.

    Args:
        chemin_png: Chemin vers le PNG modèle (3 couleurs : fond noir,
            squelette blanc, cellules vertes).

    Returns:
        Un objet `Modele` prêt à être utilisé par les étapes de recalage et
        de verdict.

    Raises:
        FileNotFoundError: Si le PNG n'est pas trouvé.
        ValueError: Si aucune cellule verte n'est détectée.
    """
    chemin = Path(chemin_png)
    if not chemin.exists():
        raise FileNotFoundError(f"PNG modèle introuvable : {chemin}")

    # cv2.imread lit l'image en BGR (l'ordre des canaux par défaut d'OpenCV).
    image_bgr = cv2.imread(str(chemin), cv2.IMREAD_COLOR)
    if image_bgr is None:
        raise ValueError(f"Impossible de décoder le PNG : {chemin}")

    # Conversion BGR -> HSV pour pouvoir seuiller proprement le vert et le
    # blanc indépendamment de la luminance.
    image_hsv = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2HSV)

    masque_blanc = _extraire_blanc(image_bgr, image_hsv)
    masque_vert = _extraire_vert(image_hsv)

    # La silhouette est l'union blanc + vert : tout ce qui n'est pas le fond
    # noir du PNG. MORPH_CLOSE léger pour boucher d'éventuels micro-trous au
    # bord. Kernel ELLIPSE 5x5 : forme arrondie qui respecte mieux les
    # contours qu'un kernel RECT.
    silhouette = cv2.bitwise_or(masque_blanc, masque_vert)
    noyau_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    silhouette = cv2.morphologyEx(silhouette, cv2.MORPH_CLOSE, noyau_close)

    # Les cellules sont la zone biodégradable du modèle, définie comme
    # « tout ce qui est dans la silhouette et qui n'est pas du plastique
    # blanc ». Cette définition s'auto-ajuste avec le recalage : si
    # l'homographie projette correctement la silhouette et le plastique,
    # alors la zone bio (et donc les cellules) suivent automatiquement.
    # On garde les composantes connexes pour le rendu individuel des
    # bordures dans la visualisation.
    zone_bio = cv2.bitwise_and(silhouette, cv2.bitwise_not(masque_blanc))
    cellules = _extraire_cellules(zone_bio)
    if not cellules:
        raise ValueError("Aucune cellule biodégradable détectée dans le PNG modèle.")

    aire_silhouette = float((silhouette > 0).sum())
    aire_bio = float((zone_bio > 0).sum())
    ratio_bio_silhouette = aire_bio / aire_silhouette if aire_silhouette else 0.0

    return Modele(
        silhouette=silhouette,
        cellules=cellules,
        ratio_bio_silhouette=ratio_bio_silhouette,
    )


def _extraire_blanc(image_bgr: np.ndarray, image_hsv: np.ndarray) -> np.ndarray:
    """Extrait le masque du squelette blanc du PNG.

    Le squelette est défini par : forte luminance ET faible saturation.
    On combine les deux critères pour éviter les confusions avec d'autres
    couleurs qui pourraient avoir une composante claire.
    """
    # max(B, G, R) > 200 : très clair sur au moins un canal.
    canal_max = np.max(image_bgr, axis=2)
    masque_clair = canal_max > 200

    # S < 50 dans HSV : peu coloré (proche du blanc / gris).
    saturation = image_hsv[:, :, 1]
    masque_desature = saturation < 50

    masque = np.logical_and(masque_clair, masque_desature)
    return (masque.astype(np.uint8)) * 255


def _extraire_vert(image_hsv: np.ndarray) -> np.ndarray:
    """Extrait le masque des cellules biodégradables vertes du PNG.

    Le vert du PNG est franc et saturé : une plage HSV large suffit, pas
    besoin de calibrer finement.
    """
    # cv2.inRange : binarise selon que chaque pixel HSV est compris dans
    # l'intervalle [bas, haut] sur chaque canal.
    # Plage de teinte du vert en HSV OpenCV : ~[40, 85] (0-179).
    bas = np.array([35, 80, 50], dtype=np.uint8)
    haut = np.array([90, 255, 255], dtype=np.uint8)
    return cv2.inRange(image_hsv, bas, haut)


def _extraire_cellules(zone_bio: np.ndarray) -> list[np.ndarray]:
    """Décompose la zone biodégradable en cellules individuelles.

    `zone_bio` est `silhouette − plastique` : tout ce qui n'est pas du
    squelette dans la silhouette du modèle. Ses composantes connexes
    correspondent une à une aux cellules.
    """
    # connectedComponentsWithStats segmente l'image binaire en composantes
    # connexes et renvoie pour chacune sa boîte englobante et son aire.
    # Le label 0 est le fond et est ignoré.
    nb_labels, labels, stats, _ = cv2.connectedComponentsWithStats(
        zone_bio, connectivity=8
    )

    cellules: list[np.ndarray] = []
    for label in range(1, nb_labels):  # 0 = fond.
        if stats[label, cv2.CC_STAT_AREA] < AIRE_MIN_CELLULE:
            continue
        cellules.append((labels == label).astype(np.uint8) * 255)
    return cellules


def eroder_cellules(cellules: list[np.ndarray], rayon_px: int) -> list[np.ndarray]:
    """Retire de chaque cellule une bande de `rayon_px` pixels le long de son bord.

    Sur la photo, une cellule vide est bordée d'une bande claire le long des
    nervures : la paroi du squelette transparent vue de biais. Ces pixels
    seraient comptés « intacts » et plafonneraient un avatar vide bien sous
    100 %. On mesure donc sur les cellules érodées. Méthode, effet de la
    largeur et limites : docs/methode-erosion-cellules.md.

    Érosion par transformée de distance : exacte (disque euclidien) et d'un
    coût indépendant du rayon.

    Args:
        cellules: Masques binaires (uint8, 0/255) des cellules du modèle.
        rayon_px: Largeur de la bande retirée, en pixels du modèle. 0 rend
            les cellules telles quelles.

    Returns:
        Nouveaux masques binaires (uint8, 0/255), dans le même ordre.
    """
    if rayon_px <= 0:
        return list(cellules)
    return [
        (cv2.distanceTransform(cellule, cv2.DIST_L2, cv2.DIST_MASK_PRECISE) > rayon_px)
        .astype(np.uint8) * 255
        for cellule in cellules
    ]


@lru_cache(maxsize=None)
def cellules_mesurees(chemin_png: str | Path, rayon_px: int) -> tuple[np.ndarray, ...]:
    """Cellules du modèle érodées de `rayon_px`, calculées une fois par rayon."""
    return tuple(eroder_cellules(charger_modele(chemin_png).cellules, rayon_px))
