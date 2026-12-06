"""Génération du PNG annoté pour visualiser la dégradation.

Sortie : une image composite côte-à-côte en deux panneaux.
  - Calage : photo + contour silhouette modèle (magenta) + contour des
    cellules projetées (cyan), pour vérifier visuellement le calage.
  - Résultat : pixels disparus (fond visible dans une cellule projetée)
    surlignés en rouge, intacts en vert, comptes pixels et pourcentage.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from .verdict import Verdict

# Niveau de transparence du highlight — valeur par défaut dans avatar_sol/_defaults.py.
from avatar_sol._defaults import ALPHA_OVERLAY

# Couleurs des highlights en BGR (convention OpenCV).
COULEUR_DISPARU_BGR = (0, 0, 230)  # rouge vif.
COULEUR_INTACT_BGR = (0, 200, 0)  # vert.

# Couleurs de contour du panneau gauche.
COULEUR_SILHOUETTE_BGR = (255, 0, 255)  # magenta.
COULEUR_CELLULES_BGR = (255, 255, 0)  # cyan.

# Toutes les grandeurs de dessin ci-dessous (épaisseurs, échelles de police,
# interlignes, marges) sont exprimées pour une image dont le petit côté vaut
# PETIT_COTE_REFERENCE — la résolution du corpus de calibration. Elles sont
# multipliées à l'usage par le facteur rendu par `_facteur_echelle`, pour que
# les annotations gardent la même taille relative quelle que soit la
# résolution de la photo.
PETIT_COTE_REFERENCE = 2580

# Plancher d'échelle de police : en dessous, le texte devient illisible.
# Il borne le facteur appliqué au bloc de texte (voir `_facteur_texte`), si
# bien que sur une image très petite ce bloc occupe proportionnellement plus
# de place que sur une grande photo — c'est voulu.
ECHELLE_TEXTE_MIN = 0.35

EPAISSEUR_SILHOUETTE = 12
EPAISSEUR_CELLULES = 8

# Plancher d'épaisseur du trait le plus fin (les nervures) : en dessous, le
# contour se réduit au trait minimal de 1 px et devient difficile à suivre.
# Il borne le facteur appliqué aux contours (voir `_facteur_contour`).
EPAISSEUR_TRAIT_MIN = 2

# Couleur et taille du texte du pourcentage global.
COULEUR_TEXTE_BGR = (255, 255, 255)
COULEUR_OMBRE_BGR = (0, 0, 0)
ECHELLE_TEXTE = 3.0
EPAISSEUR_TEXTE = 6

# Texte des comptes de pixels (sous le pourcentage). Plus petit pour rester
# discret et tenir sur deux ou trois lignes.
ECHELLE_COMPTES = 1.6
EPAISSEUR_COMPTES = 3
INTERLIGNE_COMPTES = 60

# Position du pourcentage global et offset entre le pourcentage et le bloc
# des comptes de pixels.
ORIGINE_POURCENTAGE = (40, 100)
OFFSET_COMPTES = INTERLIGNE_COMPTES + 40

# Marge en pixels autour du texte pour le rectangle de fond.
PADDING_FOND_TEXTE = 10


def _facteur_echelle(image: np.ndarray) -> float:
    """Facteur de mise à l'échelle des annotations pour cette image.

    Vaut 1.0 sur une image dont le petit côté est PETIT_COTE_REFERENCE, et
    décroît proportionnellement en dessous. On prend le petit côté plutôt que
    la largeur pour que le facteur soit identique en portrait et en paysage.
    """
    h, w = image.shape[:2]
    return min(h, w) / PETIT_COTE_REFERENCE


def _epaisseur_mise_a_echelle(epaisseur_reference: int, facteur: float) -> int:
    """Épaisseur ou longueur (marge, interligne, origine) en pixels mise à
    l'échelle, jamais nulle (trait invisible)."""
    return max(1, round(epaisseur_reference * facteur))


def _facteur_contour(facteur: float) -> float:
    """Facteur appliqué aux contours, borné pour que le trait reste suivable.

    Comme pour le texte, le plancher porte sur le facteur et non sur chaque
    épaisseur : silhouette et nervures se réduisent solidairement et gardent
    leur rapport 12/8. Plancherer les épaisseurs une à une les écraserait
    toutes deux sur la même valeur, rendant les deux contours indiscernables.
    """
    return max(facteur, EPAISSEUR_TRAIT_MIN / EPAISSEUR_CELLULES)


def _facteur_texte(facteur: float) -> float:
    """Facteur appliqué au bloc de texte, borné pour rester lisible.

    Le plancher porte sur le facteur, pas sur chaque police : polices,
    interligne, marges et position se réduisent donc solidairement, et le
    bloc garde à toute résolution les proportions du rendu de référence.
    Plancherer les seules polices ferait chevaucher les lignes.

    La borne est choisie pour que la plus petite police du bloc
    (ECHELLE_COMPTES) ne descende jamais sous ECHELLE_TEXTE_MIN.
    """
    return max(facteur, ECHELLE_TEXTE_MIN / ECHELLE_COMPTES)


def _ecrire_image(chemin_sortie: Path, image: np.ndarray) -> None:
    """Écrit une image en gérant les chemins non-ASCII.

    cv2.imwrite transmet le chemin à l'API C, qui échoue silencieusement sous
    Windows quand il contient des caractères non-ASCII (accents, etc.) : la
    fonction renvoie False sans rien écrire. On encode donc en mémoire puis on
    écrit les octets via Python — symétrique de la lecture dans
    `pipeline.analyser`.

    Raises:
        OSError: si OpenCV ne sait pas encoder cette extension.
    """
    try:
        succes, tampon = cv2.imencode(chemin_sortie.suffix, image)
    except cv2.error as exc:
        raise OSError(f"Encodage impossible : {chemin_sortie}") from exc
    if not succes:
        raise OSError(f"Encodage impossible : {chemin_sortie}")
    tampon.tofile(str(chemin_sortie))


def generer_overlay(
    image_bgr: np.ndarray,
    fond_visible: np.ndarray,
    silhouette_modele: np.ndarray,
    cellules_modele: list[np.ndarray],
    transformation: np.ndarray,
    verdict: Verdict,
    chemin_sortie: Path,
    cellules_mesurees: list[np.ndarray] | None = None,
) -> None:
    """Sauvegarde le PNG annoté composite (calage | cellules).

    Args:
        image_bgr: Photo originale.
        fond_visible: Tableau booléen (H, W) — sortie de
            `segmentation.affiner_masque_fond`.
        silhouette_modele: Masque binaire (uint8) de la silhouette pleine
            du modèle.
        cellules_modele: Masques de cellules du modèle.
        transformation: Similitude 3x3 forward du recalage.
        verdict: Verdict cellulaire.
        chemin_sortie: Chemin du PNG à écrire. Le dossier parent est créé
            si nécessaire.
        cellules_mesurees: Zones d'où le verdict tire ses taux (cellules
            érodées, ou entières pour le taux par cellule quand les trous
            restent à l'intérieur du cœur). Le panneau résultat les colore.
            Par défaut, `cellules_modele`.

    Raises:
        OSError: si OpenCV ne sait pas encoder l'extension de `chemin_sortie`,
            ou si l'écriture du fichier échoue (voir `_ecrire_image`).
    """
    chemin_sortie.parent.mkdir(parents=True, exist_ok=True)
    h, w = image_bgr.shape[:2]

    # Projection unique de la silhouette et de l'union des cellules du modèle.
    # warpPerspective d'une union et OR des warps individuels donnent le même
    # résultat tant que INTER_NEAREST est utilisé (chaque pixel destination
    # tire sa valeur d'un unique pixel source).
    silhouette_projetee = cv2.warpPerspective(
        silhouette_modele, transformation, (w, h), flags=cv2.INTER_NEAREST,
    )
    union_cellules = _projeter_union(cellules_modele, transformation, (w, h))
    union_mesuree = (
        union_cellules if cellules_mesurees is None
        else _projeter_union(cellules_mesurees, transformation, (w, h))
    )

    facteur = _facteur_echelle(image_bgr)
    # Le panneau de calage garde les cellules entières : le cyan doit suivre
    # l'intérieur des nervures pour juger le recalage.
    panneau_gauche = _panneau_calage(
        image_bgr, silhouette_projetee, union_cellules, facteur
    )
    panneau_droit = _panneau_resultat(
        image_bgr, union_mesuree, silhouette_projetee, fond_visible, verdict, facteur
    )

    composite = np.hstack([panneau_gauche, panneau_droit])
    _ecrire_image(chemin_sortie, composite)


def _projeter_union(
    cellules: list[np.ndarray],
    transformation: np.ndarray,
    taille: tuple[int, int],
) -> np.ndarray:
    """Union des cellules projetée dans la photo (uint8, 0/255)."""
    union_modele = np.zeros_like(cellules[0])
    for cellule in cellules:
        union_modele = cv2.bitwise_or(union_modele, cellule)
    return cv2.warpPerspective(
        union_modele, transformation, taille, flags=cv2.INTER_NEAREST,
    )


def _panneau_calage(
    image_bgr: np.ndarray,
    silhouette_projetee: np.ndarray,
    union_cellules: np.ndarray,
    facteur: float,
) -> np.ndarray:
    """Photo + contour silhouette modèle (magenta) + contour cellules (cyan).

    Sert au contrôle visuel du recalage : le magenta doit coller au pourtour
    de l'avatar et le cyan suivre l'intérieur des nervures.
    """
    panneau = image_bgr.copy()
    fc = _facteur_contour(facteur)
    _tracer_contour(
        panneau, silhouette_projetee, COULEUR_SILHOUETTE_BGR,
        _epaisseur_mise_a_echelle(EPAISSEUR_SILHOUETTE, fc),
    )
    _tracer_contour(
        panneau, union_cellules, COULEUR_CELLULES_BGR,
        _epaisseur_mise_a_echelle(EPAISSEUR_CELLULES, fc),
    )
    return panneau


def _panneau_resultat(
    image_bgr: np.ndarray,
    union_cellules: np.ndarray,
    silhouette_projetee: np.ndarray,
    fond_visible: np.ndarray,
    verdict: Verdict,
    facteur: float,
) -> np.ndarray:
    """Photo + highlight rouge des pixels disparus + vert des intacts.

    `union_cellules` est la zone d'où le verdict tire ses taux (cellules
    érodées, ou entières pour le taux par cellule quand les trous restent à
    l'intérieur du cœur) : tout pixel à l'intérieur est soit fond visible
    (disparu, rouge) soit bio intacte / terre / résidus (intact, vert).
    Les compteurs affichés sont ceux du verdict, donc du CSV. Avec le taux
    par cellule, ce sont des pixels équivalents (aire × taux de chaque
    cellule), et non le décompte des pixels colorés.
    """
    dans_cellules = union_cellules > 0
    pixels_disparus = dans_cellules & fond_visible
    pixels_intacts = dans_cellules & ~fond_visible

    panneau = image_bgr.copy()
    _appliquer_calque(panneau, pixels_disparus, COULEUR_DISPARU_BGR)
    _appliquer_calque(panneau, pixels_intacts, COULEUR_INTACT_BGR)

    # Contour magenta de la silhouette modèle projetée — même repère
    # visuel que le panneau de calage.
    _tracer_contour(
        panneau, silhouette_projetee, COULEUR_SILHOUETTE_BGR,
        _epaisseur_mise_a_echelle(EPAISSEUR_SILHOUETTE, _facteur_contour(facteur)),
    )

    lignes = [
        f"disparu : {verdict.aire_disparue:>9d} px",
        f"intact  : {verdict.aire_totale - verdict.aire_disparue:>9d} px",
    ]
    libelle = f"{verdict.pourcentage_disparu_global:.1f}% disparu"
    _ecrire_bloc_texte(panneau, libelle, lignes, facteur)
    return panneau


def _appliquer_calque(
    panneau: np.ndarray,
    masque: np.ndarray,
    couleur_bgr: tuple[int, int, int],
) -> None:
    """Alpha-blend in-place : (1-α)·image + α·couleur sur les pixels masqués.

    Travaille en uint16 sur les seuls pixels masqués (pas de conversion
    float32 de toute l'image, pas d'allocation pleine image).
    Formule entière : (pixel*b + couleur*a) >> 8  avec a = round(α*256),
    b = 256-a. Exact à ±1 LSB près par rapport au calcul float.
    """
    if not masque.any():
        return
    a = round(ALPHA_OVERLAY * 256)
    b = 256 - a
    couleur = np.array(couleur_bgr, dtype=np.uint16)
    pixels = panneau[masque].astype(np.uint16)          # (N, 3)
    panneau[masque] = ((pixels * b + couleur * a) >> 8).astype(np.uint8)


def _tracer_contour(
    panneau: np.ndarray,
    masque: np.ndarray,
    couleur_bgr: tuple[int, int, int],
    epaisseur: int,
) -> None:
    """Trace le contour externe du masque sur `panneau` (in-place)."""
    contours, _ = cv2.findContours(masque, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    cv2.drawContours(panneau, contours, -1, couleur_bgr, epaisseur)


def _ecrire_bloc_texte(
    panneau: np.ndarray, libelle_principal: str, lignes: list[str], facteur: float
) -> None:
    """Écrit le libellé principal en gros + le bloc des comptes pixels en dessous.

    Toutes les grandeurs (position, police, interligne) sont mises à l'échelle
    de la résolution de l'image via `facteur`.
    """
    ft = _facteur_texte(facteur)
    x = _epaisseur_mise_a_echelle(ORIGINE_POURCENTAGE[0], ft)
    y0 = _epaisseur_mise_a_echelle(ORIGINE_POURCENTAGE[1], ft)
    interligne = _epaisseur_mise_a_echelle(INTERLIGNE_COMPTES, ft)
    padding = _epaisseur_mise_a_echelle(PADDING_FOND_TEXTE, ft)

    _ecrire_texte_sur_fond(
        panneau, libelle_principal, (x, y0),
        ECHELLE_TEXTE * ft,
        _epaisseur_mise_a_echelle(EPAISSEUR_TEXTE, ft),
        padding,
    )
    y = y0 + _epaisseur_mise_a_echelle(OFFSET_COMPTES, ft)
    for ligne in lignes:
        _ecrire_texte_sur_fond(
            panneau, ligne, (x, y),
            ECHELLE_COMPTES * ft,
            _epaisseur_mise_a_echelle(EPAISSEUR_COMPTES, ft),
            padding,
        )
        y += interligne


def _ecrire_texte_sur_fond(
    image: np.ndarray,
    texte: str,
    origine: tuple[int, int],
    echelle: float,
    epaisseur: int,
    padding: int,
) -> None:
    """Trace `texte` en blanc sur un rectangle de fond noir opaque.

    Le fond garantit la lisibilité quel que soit le contenu de l'image,
    sans dépendre d'un contour épais autour de chaque glyphe.
    """
    (text_w, text_h), baseline = cv2.getTextSize(
        texte, cv2.FONT_HERSHEY_SIMPLEX, echelle, epaisseur
    )
    x, y = origine
    cv2.rectangle(
        image,
        (x - padding, y - text_h - padding),
        (x + text_w + padding, y + baseline + padding),
        COULEUR_OMBRE_BGR,
        thickness=-1,
    )
    cv2.putText(
        image, texte, origine, cv2.FONT_HERSHEY_SIMPLEX,
        echelle, COULEUR_TEXTE_BGR, epaisseur, cv2.LINE_AA,
    )
