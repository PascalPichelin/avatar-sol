"""Recalage du modèle PNG sur la photo par similitude.

Méthode en trois temps :

1. Pré-traitement : on bouche les trous du masque photo (utile pour le cas
   `Forme_bio_vide.png` où il n'y a que les nervures) et on travaille sur
   des copies downsamplées des deux silhouettes (recalage plus rapide et
   numériquement plus stable que sur les images d'origine 2000x3000).
2. Initialisation : moments / PCA donnent centroïdes, axe principal et
   échelle (similitude 4 DDL). Ambiguïté +-180 deg levée en testant les
   deux orientations et en gardant celle qui maximise l'IoU.
3. Raffinage : similitude (rotation, échelle uniforme, translation — 4 DDL).
   `cv2.findTransformECC` en `MOTION_EUCLIDEAN` ajuste rotation et
   translation ; l'échelle est cherchée autour de celle des moments. Le
   modèle est d'abord tourné de l'angle initial : l'ECC n'affine qu'un
   résidu, sinon il replie les rotations au-delà de ±90°.

Pourquoi pas une homographie (8 DDL, utilisée jusqu'en septembre 2026) :
elle se déformait pour épouser une silhouette photo tronquée — contour en
plastique translucide non capté par la segmentation — avec un IoU assez
bon pour passer le seuil, et le verdict portait sur un calage faux
(tests/images/deformation). Une similitude garde la forme du modèle :
sur une silhouette tronquée l'IoU chute et la photo est rejetée. Sur les
photos correctement segmentées, la perte d'IoU est de quelques millièmes.

La matrice retournée est une similitude sous forme 3x3 forward (modèle ->
photo), à utiliser avec `cv2.warpPerspective` en flags par défaut.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


# Constantes calibrables — valeur par défaut dans avatar_sol/_defaults.py.
from avatar_sol._defaults import (
    TAILLE_RECALAGE_PX,   # côté maximal (px) pour le downsample avant ECC
)


class EchecRecalage(RuntimeError):
    """Levée pour erreurs non récupérables (masque vide, etc.)."""


@dataclass
class ResultatRecalage:
    """Résultat du recalage modèle → photo.

    Attributes:
        transformation: Similitude 3x3 forward (modèle -> photo).
        iou: IoU final silhouette projetée / masque photo (0–1).
        rotation_deg: Angle de rotation de la transformation finale (degrés).
        echelle: Facteur d'échelle de la transformation finale.
        ratio_aire: aire(masque_photo) / aire(silhouette_projetée finale).
        occupation_silhouette: aire(silhouette_projetée) / aire de l'image
            entière (0–1). Contrairement à `iou` et `ratio_aire`, qui
            comparent la photo au modèle ajusté SUR cette photo, cette
            mesure est absolue : elle voit une silhouette dégénérée que
            l'IoU ne peut pas détecter.
    """

    transformation: np.ndarray
    iou: float
    rotation_deg: float
    echelle: float
    ratio_aire: float
    occupation_silhouette: float


@dataclass
class _ParametresSimilitude:
    """Paramètres bruts d'une similitude (avant construction de la matrice)."""

    centre_modele: tuple[float, float]
    centre_photo: tuple[float, float]
    echelle: float
    angle: float


def recaler_modele(
    masque_photo: np.ndarray,
    silhouette_modele: np.ndarray,
    forme_photo: tuple[int, int],
) -> ResultatRecalage:
    """Calcule la similitude modèle -> photo.

    Args:
        masque_photo: Masque binaire de l'avatar dans la photo (étape A).
        silhouette_modele: Silhouette pleine du modèle (étape B).
        forme_photo: Tuple (hauteur, largeur) de la photo, pour dimensionner
            les warps de sortie.

    Returns:
        ResultatRecalage contenant la similitude 3x3 forward et les métriques
        de qualité du recalage (IoU, rotation, échelle, ratio d'aires).
        Retourné même si l'IoU est sous le seuil — c'est pipeline.py qui
        décide GO/NO-GO pour pouvoir enregistrer les métriques dans le CSV.

    Raises:
        EchecRecalage: Pour les erreurs non récupérables (masque vide, etc.).
    """
    # Bouche d'éventuels trous internes du masque photo. Pour
    # Forme_bio_vide le masque entrant est un treillis ; ici on a besoin
    # d'une silhouette pleine pour comparer au modèle.
    silhouette_photo = boucher_silhouette(masque_photo)

    # Downsample les deux silhouettes pour accélérer et stabiliser ECC. On
    # garde le rapport de downsample pour pouvoir ramener la matrice dans
    # le repère d'origine en fin de pipeline.
    photo_down, k_photo = _downsample_silhouette(silhouette_photo, TAILLE_RECALAGE_PX)
    modele_down, k_modele = _downsample_silhouette(silhouette_modele, TAILLE_RECALAGE_PX)

    # Initialisation des paramètres dans le repère downsamplé.
    try:
        parametres_init = _initialiser_par_moments(photo_down, modele_down)
    except ValueError as exc:
        raise EchecRecalage(str(exc)) from exc

    # Lever l'ambiguïté +-180 deg sur une similitude 2x3 (inverse-map).
    # Tout le pipeline interne travaille en convention inverse-map (dst -> src)
    # parce que c'est la convention que cv2.findTransformECC produit et
    # consomme. On convertit en forward-map juste avant de retourner.
    meilleure_M_down_2x3_inv = None
    meilleure_iou = -1.0
    forme_photo_down = photo_down.shape
    for offset_angle_deg in (0.0, 180.0):
        angle_candidat = parametres_init.angle + np.deg2rad(offset_angle_deg)
        M_2x3 = _construire_warp_affine(
            centre_modele=parametres_init.centre_modele,
            centre_photo=parametres_init.centre_photo,
            echelle=parametres_init.echelle,
            angle=angle_candidat,
        )
        modele_warped = cv2.warpAffine(
            modele_down,
            M_2x3,
            (forme_photo_down[1], forme_photo_down[0]),
            flags=cv2.INTER_NEAREST + cv2.WARP_INVERSE_MAP,
        )
        iou = _iou(modele_warped, photo_down)
        if iou > meilleure_iou:
            meilleure_iou = iou
            meilleure_M_down_2x3_inv = M_2x3

    assert meilleure_M_down_2x3_inv is not None

    M_init_3x3 = np.vstack(
        [meilleure_M_down_2x3_inv, [0.0, 0.0, 1.0]]
    ).astype(np.float32)
    M_final_down_3x3_inv = _raffiner_similitude(M_init_3x3, modele_down, photo_down)

    # Reprojection de la matrice du repère downsamplé vers le repère original.
    M_final_3x3_inv = _remonter_echelle(
        M_final_down_3x3_inv, k_photo, k_modele
    )

    # IoU final calculé dans le repère d'origine (pour décision GO/NO-GO).
    modele_final_full = cv2.warpPerspective(
        silhouette_modele,
        M_final_3x3_inv,
        (forme_photo[1], forme_photo[0]),
        flags=cv2.INTER_NEAREST + cv2.WARP_INVERSE_MAP,
    )
    iou_final = _iou(modele_final_full, silhouette_photo)
    aire_photo = float(np.sum(silhouette_photo > 0))
    aire_proj = float(np.sum(modele_final_full > 0))
    ratio_aire = aire_photo / max(aire_proj, 1.0)
    occupation_silhouette = aire_proj / float(forme_photo[0] * forme_photo[1])

    transformation = np.linalg.inv(M_final_3x3_inv).astype(np.float32)
    A_final = transformation[:2, :2].astype(np.float64)
    return ResultatRecalage(
        transformation=transformation,
        iou=iou_final,
        rotation_deg=float(np.degrees(np.arctan2(A_final[1, 0], A_final[0, 0]))),
        echelle=float(np.sqrt(abs(np.linalg.det(A_final)))),
        ratio_aire=ratio_aire,
        occupation_silhouette=occupation_silhouette,
    )


def boucher_silhouette(masque: np.ndarray) -> np.ndarray:
    """Bouche les trous internes d'un masque pour obtenir une silhouette pleine.

    Combinaison : CLOSE morphologique agressif puis flood-fill depuis
    l'extérieur — tout ce qui n'est pas atteint depuis le bord est de
    l'intérieur, donc à remplir.
    """
    # CLOSE relativement gros pour relier les nervures dans le cas
    # Forme_bio_vide où il n'y a plus que la trame du squelette.
    noyau = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
    ferme = cv2.morphologyEx(masque, cv2.MORPH_CLOSE, noyau)

    # Bordure de fond ajoutée avant le flood-fill. Le germe doit être du fond ;
    # or le masque atteint parfois le coin (0,0) — segmentation qui déborde,
    # avatar coupé par le cadre. Le remplissage se propageait alors DANS le
    # masque au lieu du fond, et l'inversion déclarait tout le fond
    # « intérieur » : la silhouette couvrait 100 % de l'image, le modèle était
    # recalé dessus, et l'IoU restait mécaniquement haut (union bornée par
    # l'image) — le garde-fou ne voyait rien passer.
    ferme_bordee = cv2.copyMakeBorder(
        ferme, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0
    )

    # Le buffer passé à floodFill doit être 2 pixels plus grand que l'image —
    # c'est une exigence de l'API OpenCV.
    h, w = ferme_bordee.shape
    flood = ferme_bordee.copy()
    buffer = np.zeros((h + 2, w + 2), dtype=np.uint8)
    cv2.floodFill(flood, buffer, (0, 0), 255)

    # Inversion : ce qui n'a PAS été atteint depuis le bord = intérieur.
    interieur = cv2.bitwise_not(flood)
    rempli = cv2.bitwise_or(ferme_bordee, interieur)
    return rempli[1:-1, 1:-1]


def _downsample_silhouette(
    masque: np.ndarray, cote_max: int
) -> tuple[np.ndarray, float]:
    """Réduit le masque pour que son plus grand côté vaille `cote_max`.

    Returns:
        Tuple `(masque_reduit, k)` où `k = taille_origine / taille_reduite`
        est le facteur de réduction (>= 1).
    """
    h, w = masque.shape
    cote_origine = max(h, w)
    if cote_origine <= cote_max:
        return masque, 1.0
    k = cote_origine / float(cote_max)
    nouvelle_taille = (int(round(w / k)), int(round(h / k)))
    # INTER_AREA : interpolation par moyenne sur la zone source, plus propre
    # qu'INTER_LINEAR pour réduire un masque binaire.
    reduit = cv2.resize(masque, nouvelle_taille, interpolation=cv2.INTER_AREA)
    _, reduit_bin = cv2.threshold(reduit, 127, 255, cv2.THRESH_BINARY)
    return reduit_bin, k


def _remonter_echelle(
    matrice_down: np.ndarray, k_photo: float, k_modele: float
) -> np.ndarray:
    """Convertit une matrice 3x3 du repère downsamplé vers l'origine.

    `matrice_down` envoie le repère photo downsamplé vers le repère modèle
    downsamplé (convention inverse-map). On passe la matrice en repères
    d'origine en l'encadrant par les deux changements d'échelle :

        M_orig = S_modele @ M_down @ S_photo^-1

    où `S` passe d'un pixel réduit au pixel d'origine. `cv2.resize` aligne
    les centres de pixels : x_orig = k·x_down + (k - 1)/2. Sans ce
    demi-pixel, l'erreur de translation se compense à 0° mais s'additionne
    à 180° : une photo pointe en bas perdait ~0,01 d'IoU.
    """
    M = matrice_down.astype(np.float64)

    def vers_origine(k: float) -> np.ndarray:
        d = (float(k) - 1.0) / 2.0
        return np.array([[k, 0.0, d], [0.0, k, d], [0.0, 0.0, 1.0]])

    # src_orig = S_modele @ M_down @ S_photo^-1 @ dst_orig (coordonnées homogènes)
    M_orig = vers_origine(k_modele) @ M @ np.linalg.inv(vers_origine(k_photo))
    return M_orig.astype(np.float32)


def _initialiser_par_moments(
    silhouette_photo: np.ndarray, silhouette_modele: np.ndarray
) -> _ParametresSimilitude:
    """Calcule les paramètres bruts d'une similitude initiale.

    Returns:
        Centres des deux masques, échelle (rapport des √aires) et angle de
        rotation à appliquer au modèle pour l'aligner sur la photo.
    """
    cx_p, cy_p, theta_p, aire_p = _stats_masque(silhouette_photo)
    cx_m, cy_m, theta_m, aire_m = _stats_masque(silhouette_modele)

    # Échelle : rapport des racines carrées des aires (les aires varient en
    # carré de l'échelle).
    echelle = float(np.sqrt(aire_p / max(aire_m, 1.0)))

    # Angle de rotation à appliquer au modèle pour l'aligner sur la photo.
    angle = theta_p - theta_m

    return _ParametresSimilitude(
        centre_modele=(cx_m, cy_m),
        centre_photo=(cx_p, cy_p),
        echelle=echelle,
        angle=angle,
    )


def _stats_masque(masque: np.ndarray) -> tuple[float, float, float, float]:
    """Renvoie (cx, cy, angle_principal_rad, aire) pour un masque binaire."""
    moments = cv2.moments(masque, binaryImage=True)
    aire = moments["m00"]
    if aire == 0:
        raise ValueError("Masque vide, impossible de calculer les moments.")
    cx = moments["m10"] / aire
    cy = moments["m01"] / aire

    # Moments centraux normalisés permettent de calculer l'angle de l'axe
    # principal d'inertie : 0.5 * atan2(2*mu11, mu20 - mu02).
    mu20 = moments["mu20"] / aire
    mu02 = moments["mu02"] / aire
    mu11 = moments["mu11"] / aire
    angle = 0.5 * np.arctan2(2.0 * mu11, mu20 - mu02)
    return cx, cy, float(angle), float(aire)


def _construire_warp_affine(
    centre_modele: tuple[float, float],
    centre_photo: tuple[float, float],
    echelle: float,
    angle: float,
) -> np.ndarray:
    """Construit une matrice de similitude en convention inverse-map.

    Convention adoptée : la matrice M renvoyée va du repère DESTINATION vers
    le repère SOURCE. C'est ce qu'attend `cv2.warpAffine(..., flags=...
    + cv2.WARP_INVERSE_MAP)` et c'est aussi ce que produit/consomme
    `cv2.findTransformECC`. Le pipeline interne reste donc cohérent ; la
    conversion en forward-map (modèle -> photo) est faite par
    `np.linalg.inv` juste avant le retour de `recaler_modele`.

    Args:
        centre_modele: Pivot dans le repère modèle (= source).
        centre_photo: Point où `centre_modele` doit se retrouver dans la photo.
        echelle: Facteur d'agrandissement modèle -> photo.
        angle: Angle de rotation à appliquer au modèle, en radians.

    Returns:
        Matrice 2x3 float32 directement utilisable par cv2.warpAffine.
    """
    cos_a = np.cos(angle)
    sin_a = np.sin(angle)
    inv_s = 1.0 / max(echelle, 1e-12)
    a = cos_a * inv_s
    b = sin_a * inv_s
    cx_m, cy_m = centre_modele
    tx, ty = centre_photo
    # On vérifie facilement que cette matrice envoie bien (tx, ty, 1) sur
    # (cx_m, cy_m) — soit, dans la sémantique warpAffine, que le pixel
    # centroïde modèle apparaît au pixel centroïde photo dans la dst.
    matrice = np.array(
        [
            [a, b, cx_m - a * tx - b * ty],
            [-b, a, cy_m + b * tx - a * ty],
        ],
        dtype=np.float32,
    )
    return matrice


# Recherche de l'échelle autour de celle des moments : facteurs de la grille
# grossière, puis demi-pas successifs autour du meilleur.
_FACTEURS_ECHELLE = (0.90, 0.95, 1.00, 1.05, 1.10)
_PAS_AFFINAGE_ECHELLE = (0.025, 0.0125)
# Critère complet de l'affinage final : 500 itérations au plus, arrêt sous
# 1e-6. Il était réglable jusqu'au 2026-12-06, sans que le changer ait servi
# sur de vraies photos.
_CRITERE_FINAL = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_COUNT, 500, 1e-6)
# Critère léger pour comparer les échelles entre elles : ECC peut osciller
# sans jamais atteindre le critère complet et aller jusqu'à ses 500
# itérations, soit plusieurs secondes par essai. Seul l'affinage final
# utilise le critère complet.
_CRITERE_RECHERCHE = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_COUNT, 50, 1e-4)


def _raffiner_similitude(
    transformation_init: np.ndarray,
    silhouette_modele: np.ndarray,
    silhouette_photo: np.ndarray,
) -> np.ndarray:
    """Raffine une similitude (convention inverse-map, photo -> modèle).

    ECC n'a pas de mode similitude. Pour une échelle fixée, on met le modèle
    à l'échelle de la photo, et `MOTION_EUCLIDEAN` ajuste alors rotation et
    translation. L'échelle est cherchée par grille grossière puis affinée,
    en gardant celle qui maximise l'IoU, avec un critère ECC léger ; un
    dernier ECC au critère complet polit la meilleure. Chaque essai part de
    la meilleure rotation connue, centrée sur le centroïde de la silhouette
    photo.

    Returns:
        Similitude 3x3 inverse-map (photo -> modèle), float32.
    """
    A = transformation_init[:2, :2].astype(np.float64)
    t = transformation_init[:2, 2].astype(np.float64)
    k0 = float(np.sqrt(abs(np.linalg.det(A))))   # échelle photo -> modèle
    ys, xs = np.nonzero(silhouette_photo)
    centre_photo = np.array([xs.mean(), ys.mean()])
    centre_modele = A @ centre_photo + t

    cible = silhouette_photo.astype(np.float32) / 255.0
    h_photo, w_photo = silhouette_photo.shape
    h_mod, w_mod = silhouette_modele.shape

    def projeter(W: np.ndarray, sigma: float) -> tuple[float, np.ndarray]:
        # Le modèle réduit d'un facteur sigma garde les centres de pixels
        # alignés (cv2.resize) : x_modele = u / sigma + (1/sigma - 1)/2.
        M = np.vstack([W / sigma, [0.0, 0.0, 1.0]])
        M[:2, 2] += (1.0 / sigma - 1.0) / 2.0
        M = M.astype(np.float32)
        projete = cv2.warpPerspective(
            silhouette_modele, M, (w_photo, h_photo),
            flags=cv2.INTER_NEAREST + cv2.WARP_INVERSE_MAP,
        )
        return _iou(projete, silhouette_photo), M

    def essayer(
        facteur: float,
        rotation: np.ndarray,
        centre_mod: np.ndarray,
        critere: tuple = _CRITERE_RECHERCHE,
    ):
        k = k0 * facteur
        sigma = 1.0 / k   # modèle -> repère « modèle à l'échelle de la photo »
        taille = (max(1, round(w_mod * sigma)), max(1, round(h_mod * sigma)))
        modele_s = cv2.resize(silhouette_modele, taille, interpolation=cv2.INTER_AREA)
        # u = sigma·x_modele - (1 - sigma)/2 = rotation·x_photo + translation
        t0 = sigma * (centre_mod - k * rotation @ centre_photo) - (1.0 - sigma) / 2.0
        W0 = np.hstack([rotation, t0[:, None]])

        # MOTION_EUCLIDEAN relit l'angle de la matrice par son sinus : partie
        # d'une rotation au-delà de ±90° (avatar pointe en bas), l'ECC la
        # replie vers son symétrique et le calage s'effondre. On tourne donc
        # d'abord le modèle de `rotation` (repère v, u = rotation·v + c) pour
        # que l'ECC n'affine qu'un résidu autour de l'identité.
        cote = int(np.ceil(np.hypot(*taille))) + 2
        c = np.array(taille) / 2.0 - rotation @ np.full(2, cote / 2.0)
        modele_v = cv2.warpAffine(
            modele_s, np.hstack([rotation, c[:, None]]).astype(np.float32),
            (cote, cote), flags=cv2.INTER_LINEAR + cv2.WARP_INVERSE_MAP,
        )
        V0 = np.hstack([np.eye(2), (rotation.T @ (t0 - c))[:, None]]).astype(np.float32)
        # Le point de départ reste candidat : l'ECC ne doit jamais dégrader
        # un calage initial meilleur que son résultat.
        candidats = [W0]
        try:
            _, V = cv2.findTransformECC(
                templateImage=cible,
                inputImage=modele_v.astype(np.float32) / 255.0,
                warpMatrix=V0,
                motionType=cv2.MOTION_EUCLIDEAN,
                criteria=critere,
                inputMask=None,
                gaussFiltSize=5,
            )
            candidats.append(
                np.hstack([rotation @ V[:, :2], (rotation @ V[:, 2] + c)[:, None]])
            )
        except cv2.error:
            pass   # ECC peut diverger : seul le point de départ reste candidat.
        iou, M = max((projeter(W, sigma) for W in candidats), key=lambda r: r[0])
        rot = M[:2, :2].astype(np.float64) * sigma
        return iou, M, rot, M[:2, :2] @ centre_photo + M[:2, 2]

    rotation0 = A / k0
    meilleur = max(
        (essayer(f, rotation0, centre_modele) + (f,) for f in _FACTEURS_ECHELLE),
        key=lambda r: r[0],
    )
    for pas in _PAS_AFFINAGE_ECHELLE:
        _, _, rot, cm, f = meilleur
        candidats = [essayer(f + d, rot, cm) + (f + d,) for d in (-pas, pas)]
        meilleur = max([meilleur, *candidats], key=lambda r: r[0])
    _, _, rot, cm, f = meilleur
    final = essayer(f, rot, cm, _CRITERE_FINAL) + (f,)
    return max(meilleur, final, key=lambda r: r[0])[1]


def _iou(masque_a: np.ndarray, masque_b: np.ndarray) -> float:
    """Calcule l'Intersection-over-Union de deux masques binaires."""
    a = masque_a > 0
    b = masque_b > 0
    intersection = np.logical_and(a, b).sum()
    union = np.logical_or(a, b).sum()
    if union == 0:
        return 0.0
    return float(intersection) / float(union)
