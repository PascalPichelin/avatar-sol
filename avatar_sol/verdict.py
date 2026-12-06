"""Mesure du pourcentage de surface biodégradable disparue.

Principe : pour la zone bio du modèle projetée dans la photo, on compte la
fraction de pixels où la segmentation a classé `fond` (mask == 0). Ces
pixels correspondent à des trous dans l'avatar : le fond est visible donc
la portion biodégradable a disparu à cet endroit. Les pixels classés
`avatar` (mask != 0) couvrent ce qui reste : bio intacte, terre posée sur
la bio, ou résidus — tous comptés comme `intact` côté surface.

Limite connue : une cellule entièrement comblée par de la terre (sans fond
visible) est classée intacte. C'est un choix assumé : le verdict est un
pourcentage global de fond visible, pas un vote par cellule.

Correction optionnelle (`detecter_ilots_isoles`) : la bio intacte reste
toujours rattachée au squelette. Un îlot « intact » entièrement cerné de fond
visible est donc de la terre ou un débris tombé dans une zone disparue.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass
class Verdict:
    """Verdict global pour une photo (approche cellulaire).

    Attributes:
        pourcentage_disparu_global: Pourcentage de surface biodégradable
            disparue, mesuré sur l'union des cellules du modèle projetées
            dans la photo.
        aire_totale: Nombre de pixels dans la zone cellules (dénominateur).
        aire_disparue: Nombre de pixels fond visible dans la zone cellules.
        cellules_touchees: Taux par cellule seulement : pour chaque cellule,
            True si son taux vient du cœur (trou au bord du cœur).
    """

    pourcentage_disparu_global: float
    aire_totale: int = 0
    aire_disparue: int = 0
    cellules_touchees: np.ndarray | None = None


def projeter_union_cellules(
    cellules_modele: list[np.ndarray],
    transformation: np.ndarray,
    forme: tuple[int, int],
) -> np.ndarray:
    """Masque booléen (H, W) de l'union des cellules projetée dans la photo."""
    h, w = forme
    # Union des cellules dans le repère modèle, puis un seul warp. INTER_NEAREST
    # pour préserver le caractère binaire.
    union_modele = np.zeros_like(cellules_modele[0])
    for cellule in cellules_modele:
        union_modele = cv2.bitwise_or(union_modele, cellule)
    union_projetee = cv2.warpPerspective(
        union_modele, transformation, (w, h), flags=cv2.INTER_NEAREST,
    )
    return union_projetee > 0


def detecter_ilots_isoles(
    fond_visible: np.ndarray,
    cellules_modele: list[np.ndarray],
    transformation: np.ndarray,
) -> np.ndarray:
    """Repère les îlots « intacts » sans lien avec le squelette.

    Une composante connexe de pixels non-fond est rattachée si elle touche
    au moins un pixel hors des cellules projetées (contour, nervures). Les
    autres, entièrement cernées de fond visible, sont renvoyées : ce sont
    des débris ou de la terre tombés dans une zone disparue.

    Connexité 8 volontairement : un simple contact par un coin suffit à
    rattacher. On préfère laisser passer une motte posée contre une nervure
    plutôt que requalifier à tort une bio intacte reliée par un pont fin.

    Args:
        fond_visible: Tableau booléen (H, W) du fond visible.
        cellules_modele: Masques de cellules du modèle.
        transformation: Similitude 3x3 forward du recalage.

    Returns:
        Tableau booléen (H, W), True sur les pixels des îlots isolés. Il est
        destiné à être combiné par OU avec `fond_visible`.
    """
    dans_cellules = projeter_union_cellules(
        cellules_modele, transformation, fond_visible.shape[:2]
    )
    non_fond = ~fond_visible
    nb_labels, labels = cv2.connectedComponents(
        non_fond.astype(np.uint8), connectivity=8
    )
    rattache = np.zeros(nb_labels, dtype=bool)
    rattache[np.unique(labels[non_fond & ~dans_cellules])] = True
    return non_fond & ~rattache[labels]


def detecter_bandes_fines(
    fond_visible: np.ndarray,
    cellules_modele: list[np.ndarray],
    transformation: np.ndarray,
    largeur_px: int,
) -> np.ndarray:
    """Repère les bandes « intactes » plus fines que `largeur_px` au bord du fond.

    Quand une cellule a disparu, la paroi du squelette transparent, vue de
    biais, laisse une bande claire le long des nervures, comptée intacte. Une
    ouverture morphologique de la zone intacte des cellules efface les
    structures plus fines que le noyau. Seules celles qui touchent le fond
    visible sont renvoyées : les coins d'une cellule pleine, arrondis eux aussi
    par l'ouverture, restent intacts.

    Args:
        fond_visible: Tableau booléen (H, W) du fond visible.
        cellules_modele: Masques de cellules du modèle.
        transformation: Similitude 3x3 forward du recalage.
        largeur_px: Largeur maximale d'une bande, en pixels du modèle,
            convertie en pixels photo par l'échelle du recalage. 0 désactive.

    Returns:
        Tableau booléen (H, W), True sur les pixels des bandes fines. Il est
        destiné à être combiné par OU avec `fond_visible`.
    """
    echelle = float(np.sqrt(abs(np.linalg.det(np.asarray(transformation)[:2, :2]))))
    # Noyau de taille impaire : en taille paire, l'ellipse d'OpenCV est
    # asymétrique et l'ouverture pèle 1 px sur tout le bord des zones intactes.
    rayon = int(round(largeur_px * echelle / 2))
    if largeur_px <= 0 or rayon < 1:
        return np.zeros_like(fond_visible, dtype=bool)
    taille_noyau = 2 * rayon + 1

    intact = projeter_union_cellules(
        cellules_modele, transformation, fond_visible.shape[:2]
    ) & ~fond_visible
    noyau = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (taille_noyau, taille_noyau))
    ouvert = cv2.morphologyEx(intact.astype(np.uint8), cv2.MORPH_OPEN, noyau) > 0
    retire = intact & ~ouvert

    nb_labels, labels = cv2.connectedComponents(retire.astype(np.uint8), connectivity=8)
    contre_fond = cv2.dilate(fond_visible.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    touche_fond = np.zeros(nb_labels, dtype=bool)
    touche_fond[np.unique(labels[retire & contre_fond])] = True
    return retire & touche_fond[labels]


def _projeter_etiquettes(
    cellules: list[np.ndarray],
    transformation: np.ndarray,
    forme: tuple[int, int],
) -> np.ndarray:
    """Image (H, W) uint16 du numéro de cellule projeté : i + 1 pour la i-ème, 0 ailleurs."""
    h, w = forme
    etiquettes = np.zeros(cellules[0].shape[:2], dtype=np.uint16)
    for i, cellule in enumerate(cellules):
        etiquettes[cellule > 0] = i + 1
    return cv2.warpPerspective(
        etiquettes, transformation, (w, h), flags=cv2.INTER_NEAREST,
    )


def _touches(coeur_de: np.ndarray, fond_visible: np.ndarray, nb_cellules: int) -> np.ndarray:
    """Pour chaque cellule, True si le fond visible de son cœur atteint le bord du cœur."""
    coeur = (coeur_de > 0).astype(np.uint8)
    bord = (coeur > 0) & (cv2.erode(coeur, np.ones((3, 3), np.uint8)) == 0)
    touche = np.zeros(nb_cellules + 1, dtype=bool)
    touche[coeur_de[bord & fond_visible]] = True
    return touche[1:]


def _compter(etiquettes: np.ndarray, fond_visible: np.ndarray, nb: int) -> tuple[np.ndarray, np.ndarray]:
    """Aire et nombre de pixels de fond visible de chaque numéro 1..nb-1.

    Un seul histogramme sur (numéro × 2 + fond) : bien plus rapide que deux
    `np.bincount` avec indexation booléenne sur une photo de 12 Mpx. Les
    compteurs sont des float32, exacts jusqu'à 16,7 millions de pixels par
    cellule.
    """
    code = etiquettes * np.uint16(2) + fond_visible.astype(np.uint16)
    histo = cv2.calcHist([code], [0], None, [2 * nb], [0, 2 * nb]).ravel()
    paires = histo.reshape(nb, 2).astype(np.int64)
    return paires.sum(axis=1)[1:], paires[1:, 1]


def verdict_par_cellule(
    fond_visible: np.ndarray,
    cellules_entieres: list[np.ndarray],
    cellules_coeur: list[np.ndarray],
    transformation: np.ndarray,
) -> Verdict:
    """Pourcentage disparu avec un taux choisi cellule par cellule.

    Si le fond visible du cœur atteint le bord du cœur, la disparition peut se
    poursuivre dans la bande, où la paroi du squelette la cache : le taux de la
    cellule est celui du cœur, comme avec l'érosion simple. Si les trous restent
    à l'intérieur du cœur, la bande est encore intacte autour : le taux est
    mesuré sur la cellule entière, ce qui évite de surestimer les trous
    centraux. Une cellule sans cœur (trop fine pour l'érosion) est écartée.

    Chaque cellule pèse son aire entière, quel que soit le choix : sinon les
    cellules vides, mesurées sur leur seul cœur, pèseraient moins que les
    cellules intactes.

    La décision porte sur toute la cellule : un liseré intact au bord du cœur
    (bande plus large que l'érosion) ne suffit pas à garder la bande intacte.

    Args:
        fond_visible: Tableau booléen (H, W) du fond visible.
        cellules_entieres: Masques des cellules du modèle, non érodées.
        cellules_coeur: Les mêmes cellules érodées, dans le même ordre
            (`modele.eroder_cellules`).
        transformation: Similitude 3x3 forward du recalage.

    Returns:
        Un Verdict : aire_totale est l'aire des cellules retenues,
        aire_disparue la somme, arrondie, de aire × taux de chaque cellule,
        cellules_touchees le choix fait pour chaque cellule.
    """
    forme = fond_visible.shape[:2]
    cellule_de = _projeter_etiquettes(cellules_entieres, transformation, forme)
    coeur_de = _projeter_etiquettes(cellules_coeur, transformation, forme)
    nb = len(cellules_entieres) + 1
    touche = _touches(coeur_de, fond_visible, len(cellules_coeur))

    aire, fond_cellule = _compter(cellule_de, fond_visible, nb)
    aire_coeur, fond_coeur = _compter(coeur_de, fond_visible, nb)

    retenue = aire_coeur > 0
    taux = np.where(
        touche,
        fond_coeur / np.maximum(aire_coeur, 1),
        fond_cellule / np.maximum(aire, 1),
    )
    aire_totale = int(aire[retenue].sum())
    aire_disparue = int(round(float((aire * taux)[retenue].sum())))
    pourcentage = 100.0 * aire_disparue / aire_totale if aire_totale else 0.0
    return Verdict(
        pourcentage_disparu_global=pourcentage,
        aire_totale=aire_totale,
        aire_disparue=aire_disparue,
        cellules_touchees=touche,
    )


def verdict_image(
    fond_visible: np.ndarray,
    cellules_modele: list[np.ndarray],
    transformation: np.ndarray,
) -> Verdict:
    """Calcule le pourcentage de surface bio disparue.

    On projette l'union des cellules du modèle dans le repère photo, puis
    on rapporte les pixels « fond visible » au total.

    Aucun critère de couleur n'écarte de pixel : bio et plastique sont tous
    deux blancs, et un filtre « plastique » retirait à tort la bio intacte
    claire. Le débord des cellules sur les nervures se traite en amont, en
    passant des cellules érodées (`modele.eroder_cellules`).

    Args:
        fond_visible: Tableau booléen (H, W) où True marque les pixels où
            le fond est visible, typiquement renvoyé par
            `segmentation.affiner_masque_fond`.
        cellules_modele: Liste des masques de cellules du modèle (étape B).
        transformation: Similitude 3x3 forward issue du recalage (étape C),
            à utiliser avec cv2.warpPerspective en flags par défaut.

    Returns:
        Un Verdict contenant le pourcentage global de surface disparue.
    """
    dans_cellules = projeter_union_cellules(
        cellules_modele, transformation, fond_visible.shape[:2]
    )
    aire_totale = int(dans_cellules.sum())
    aire_disparue = int(np.logical_and(dans_cellules, fond_visible).sum())

    pourcentage = 100.0 * aire_disparue / aire_totale if aire_totale else 0.0
    return Verdict(
        pourcentage_disparu_global=pourcentage,
        aire_totale=aire_totale,
        aire_disparue=aire_disparue,
    )


