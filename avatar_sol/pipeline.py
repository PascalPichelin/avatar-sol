# avatar_sol/pipeline.py
"""Pipeline complet d'analyse d'une photo d'avatar.

`analyser` traite une photo et renvoie un ResultatAnalyse ; `analyser_lot`
traite un lot en parallèle ; `ecrire_csv` exporte les résultats. Utilisé
par le GUI et la ligne de commande.
"""

from __future__ import annotations

import csv
import os
import threading
from collections import deque
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

import avatar_sol.segmentation as _seg
from avatar_sol._defaults import (
    CORRIGER_ILOTS_ISOLES,
    EROSION_CELLULES_PX,
    IOU_MIN_ACCEPTABLE,
    LARGEUR_BANDE_FINE_PX,
    TAUX_PAR_CELLULE,
    TRAITER_IMAGES_REJETEES,
)
from avatar_sol.config import Config
from avatar_sol.modele import cellules_mesurees, charger_modele
from avatar_sol.recalage import EchecRecalage, ResultatRecalage, recaler_modele
from avatar_sol.segmentation import affiner_masque_fond, segmenter_avatar
from avatar_sol.verdict import (
    detecter_bandes_fines,
    detecter_ilots_isoles,
    projeter_union_cellules,
    verdict_image,
    verdict_par_cellule,
)
from avatar_sol.visualisation import generer_overlay

# Chemin absolu vers le PNG modèle, relatif à ce fichier.
# avatar_sol/pipeline.py → parent = avatar_sol/ → parent.parent = racine projet
CHEMIN_MODELE = Path(__file__).parent.parent / "avatar_modele" / "Forme_avatar.png"

# La limite de ratio du masque vit dans avatar_sol/_defaults.py
# (RATIO_MASQUE_MAX_ACCEPTE) et est lue via le module segmentation au moment
# de l'appel, pour qu'un Config appliqué après l'import soit bien pris en
# compte — l'importer par valeur ici figerait le défaut.


@dataclass
class ResultatAnalyse:
    """Résultat d'une analyse, succès ou échec.

    Attributes:
        succes: True si le pipeline s'est terminé sans erreur.
        chemin_sortie: Chemin du PNG annoté généré (None si échec).
        pourcentage_cellules: % de surface bio disparue (approche cellulaire),
            îlots isolés inclus quand leur correction est activée.
        erreur: Message d'erreur si succes=False.
        iou_recalage: IoU final silhouette projetée / masque photo (0–1).
        rotation_deg: Angle de rotation du recalage final (degrés).
        echelle: Facteur d'échelle du recalage final.
        ratio_aire: aire(masque_photo) / aire(silhouette_projetée).
        occupation_silhouette: aire(silhouette_projetée) / aire de l'image
            entière (0–1). Mesure ABSOLUE, contrairement à iou_recalage et
            ratio_aire qui comparent la photo au modèle ajusté sur elle.
            Purement indicative : aucune décision n'en dépend pour l'instant.
        teinte_fond_deg: Teinte médiane du fond en degrés (0–360°).
        saturation_fond: Saturation médiane du fond (0–255).
        valeur_fond: Valeur (luminosité) médiane du fond (0–255).
        seuil_sat_auto: Seuil de saturation auto-calibré pour la détection fond.
        seuil_segmentation: Seuil Otsu ou corrigé utilisé pour segmenter l'avatar.
        nb_pixels_cellules: Nombre de pixels dans la zone cellules projetée.
        nb_pixels_fond_visible: Nombre de pixels fond visible dans la zone cellules.
        largeur_px: Largeur de l'image en pixels.
        hauteur_px: Hauteur de l'image en pixels.
    """

    succes: bool
    chemin_sortie: Path | None = None
    pourcentage_cellules: float | None = None
    erreur: str | None = None
    # Métriques de recalage
    iou_recalage: float | None = None
    rotation_deg: float | None = None
    echelle: float | None = None
    ratio_aire: float | None = None
    occupation_silhouette: float | None = None
    # Métriques du fond
    teinte_fond_deg: float | None = None
    saturation_fond: float | None = None
    valeur_fond: float | None = None
    seuil_sat_auto: int | None = None
    # Métriques de segmentation
    seuil_segmentation: int | None = None
    # Pixels bruts
    nb_pixels_cellules: int | None = None
    nb_pixels_squelette: int | None = None
    nb_pixels_fond_visible: int | None = None
    # Dimensions image
    largeur_px: int | None = None
    hauteur_px: int | None = None


def analyser(
    chemin_image: Path,
    dossier_sortie: Path,
    config: Config | None = None,
) -> ResultatAnalyse:
    """Exécute le pipeline complet sur une image.

    Args:
        chemin_image: Chemin vers la photo à analyser.
        dossier_sortie: Dossier où écrire le PNG annoté.
        config: Paramètres calibrables. Si None, utilise les valeurs courantes
            des modules (comportement identique à l'ancien main.py).

    Returns:
        ResultatAnalyse avec succes=True et les pourcentages, ou succes=False
        et un message d'erreur.

    Raises:
        OSError: propagée depuis `visualisation.generer_overlay` quand l'image
            annotée ne peut être ni encodée ni écrite. Les échecs d'analyse,
            eux, sont rendus sous forme de ResultatAnalyse(succes=False) :
            l'appelant qui traite un lot doit donc, en plus, encapsuler
            l'appel pour qu'une image en échec ne l'interrompe pas.
    """
    if config is not None:
        config.appliquer()

    if not chemin_image.exists():
        return ResultatAnalyse(
            succes=False, erreur=f"Image introuvable : {chemin_image}"
        )

    # cv2.imread échoue silencieusement sur Windows pour les chemins avec
    # des caractères non-ASCII (accents, etc.). On lit les octets via Python
    # puis on décode en mémoire, ce qui contourne le problème.
    raw = np.fromfile(str(chemin_image), dtype=np.uint8)
    image_bgr = cv2.imdecode(raw, cv2.IMREAD_COLOR)
    if image_bgr is None:
        return ResultatAnalyse(
            succes=False, erreur=f"Impossible de décoder {chemin_image}"
        )

    h_img, w_img = image_bgr.shape[:2]
    modele = charger_modele(CHEMIN_MODELE)
    masque_photo, seuil_seg = segmenter_avatar(image_bgr)

    # Mode test : un rejet n'arrête pas l'analyse. On la mène à son terme pour
    # produire une image `_error`, mais on renvoie le rejet tel quel.
    forcer = (
        config.traiter_images_rejetees if config is not None else TRAITER_IMAGES_REJETEES
    )
    rejet: ResultatAnalyse | None = None

    ratio_masque = float(masque_photo.sum()) / 255 / (h_img * w_img)
    if ratio_masque > _seg.RATIO_MASQUE_MAX_ACCEPTE:
        rejet = ResultatAnalyse(
            succes=False,
            erreur=(
                f"Segmentation échouée : le masque couvre {ratio_masque:.0%} de l'image "
                "(fond non discriminable — fond blanc ou très peu saturé non supporté)."
            ),
            largeur_px=w_img,
            hauteur_px=h_img,
            seuil_segmentation=seuil_seg,
        )
        if not forcer:
            return rejet

    try:
        res_rec = recaler_modele(
            masque_photo, modele.silhouette, image_bgr.shape[:2]
        )
    except EchecRecalage as exc:
        # Sans calage, rien à mesurer ni à dessiner, même en mode test.
        return ResultatAnalyse(
            succes=False,
            erreur=str(exc),
            largeur_px=w_img,
            hauteur_px=h_img,
            seuil_segmentation=seuil_seg,
        )

    iou_seuil = config.iou_min_acceptable if config is not None else IOU_MIN_ACCEPTABLE
    if rejet is None and res_rec.iou < iou_seuil:
        rejet = ResultatAnalyse(
            succes=False,
            erreur=f"Recalage échoué : IoU final {res_rec.iou:.3f} < {iou_seuil:.3f}.",
            iou_recalage=res_rec.iou,
            rotation_deg=res_rec.rotation_deg,
            echelle=res_rec.echelle,
            ratio_aire=res_rec.ratio_aire,
            occupation_silhouette=res_rec.occupation_silhouette,
            largeur_px=w_img,
            hauteur_px=h_img,
            seuil_segmentation=seuil_seg,
        )
        if not forcer:
            return rejet

    resultat = _mesurer_et_annoter(
        image_bgr, masque_photo, res_rec, seuil_seg, config,
        dossier_sortie / f"{chemin_image.stem}_{'error' if rejet else 'annote'}"
                         f"{chemin_image.suffix}",
    )
    if rejet is not None:
        return replace(rejet, chemin_sortie=resultat.chemin_sortie)
    return resultat


def _mesurer_et_annoter(
    image_bgr: np.ndarray,
    masque_photo: np.ndarray,
    res_rec: ResultatRecalage,
    seuil_seg: int,
    config: Config | None,
    chemin_sortie: Path,
) -> ResultatAnalyse:
    """Étapes D à G sur une photo recalée : verdict, image annotée, résultat."""
    h_img, w_img = image_bgr.shape[:2]
    modele = charger_modele(CHEMIN_MODELE)
    transformation = res_rec.transformation
    fond_visible, stats_fond = affiner_masque_fond(image_bgr, masque_photo)

    corriger = (
        config.corriger_ilots_isoles if config is not None else CORRIGER_ILOTS_ISOLES
    )
    if corriger:
        # Les îlots rejoignent le fond visible : ils sont comptés, colorés et
        # exportés exactement comme les autres pixels disparus. Leur détection
        # porte sur les cellules entières : un îlot n'est rattaché que s'il touche
        # le squelette lui-même, pas la marge d'érosion.
        fond_visible = fond_visible | detecter_ilots_isoles(
            fond_visible, modele.cellules, transformation
        )

    largeur_bande = (
        config.largeur_bande_fine_px if config is not None else LARGEUR_BANDE_FINE_PX
    )
    fond_visible = fond_visible | detecter_bandes_fines(
        fond_visible, modele.cellules, transformation, largeur_bande
    )

    erosion = config.erosion_cellules_px if config is not None else EROSION_CELLULES_PX
    cellules = list(cellules_mesurees(CHEMIN_MODELE, erosion))
    par_cellule = config.taux_par_cellule if config is not None else TAUX_PAR_CELLULE
    if erosion > 0 and par_cellule:
        # Le taux de chaque cellule vient de son cœur ou d'elle entière, et
        # chacune pèse son aire entière. L'image annotée colore la zone d'où
        # vient le taux : le cœur des cellules touchées, les autres entières.
        verdict = verdict_par_cellule(
            fond_visible, modele.cellules, cellules, transformation
        )
        cellules = [
            coeur if touche or not coeur.any() else entiere
            for coeur, entiere, touche in zip(
                cellules, modele.cellules, verdict.cellules_touchees
            )
        ]
    else:
        verdict = verdict_image(fond_visible, cellules, transformation)

    # Squelette (contour, nervures, attaches) du modèle projeté : silhouette
    # moins cellules entières, sans la marge d'érosion éventuelle.
    silhouette_projetee = cv2.warpPerspective(
        modele.silhouette, transformation, (w_img, h_img), flags=cv2.INTER_NEAREST,
    ) > 0
    nb_pixels_squelette = int(
        (silhouette_projetee & ~projeter_union_cellules(
            modele.cellules, transformation, (h_img, w_img)
        )).sum()
    )

    generer_overlay(
        image_bgr,
        fond_visible,
        modele.silhouette,
        modele.cellules,
        transformation,
        verdict,
        chemin_sortie,
        cellules_mesurees=cellules,
    )

    return ResultatAnalyse(
        succes=True,
        chemin_sortie=chemin_sortie,
        pourcentage_cellules=verdict.pourcentage_disparu_global,
        iou_recalage=res_rec.iou,
        rotation_deg=res_rec.rotation_deg,
        echelle=res_rec.echelle,
        ratio_aire=res_rec.ratio_aire,
        occupation_silhouette=res_rec.occupation_silhouette,
        teinte_fond_deg=stats_fond['teinte_deg'],
        saturation_fond=stats_fond['saturation_mediane'],
        valeur_fond=stats_fond['valeur_mediane'],
        seuil_sat_auto=stats_fond['seuil_sat'],
        seuil_segmentation=seuil_seg,
        nb_pixels_cellules=verdict.aire_totale,
        nb_pixels_fond_visible=verdict.aire_disparue,
        nb_pixels_squelette=nb_pixels_squelette,
        largeur_px=w_img,
        hauteur_px=h_img,
    )


# ── Traitement d'un lot ───────────────────────────────────────────────────────


def _analyser_sans_exception(
    chemin_image: Path, dossier_sortie: Path, config: Config | None
) -> ResultatAnalyse:
    """Point d'entrée d'un processus : une image en erreur n'arrête pas le lot."""
    try:
        return analyser(chemin_image, dossier_sortie, config)
    except Exception as exc:  # noqa: BLE001 — une image ne doit pas tuer le lot
        return ResultatAnalyse(succes=False, erreur=str(exc))


# Plafond du nombre de photos traitées à la fois. Mesuré sur 43 photos (22
# cœurs) : 55,8 s à 1 processus, 25,0 s à 4, 21,8 s à 8, 24,1 s à 21. OpenCV
# occupe déjà plusieurs cœurs pour une seule photo, le gain plafonne vite. Le
# plafond borne aussi la mémoire : pic d'environ 350 Mo par processus pour une
# photo de 10 Mpx.
NB_PROCESSUS_MAX = 8


def nb_processus_par_defaut() -> int:
    """Un processus par cœur moins un (interface fluide), plafonné."""
    return max(1, min(NB_PROCESSUS_MAX, (os.cpu_count() or 2) - 1))


def analyser_lot(
    taches: Sequence[tuple[Path, Path]],
    config: Config | None = None,
    nb_processus: int | None = None,
    annuler: threading.Event | None = None,
    au_demarrage: Callable[[int], None] | None = None,
) -> Iterator[tuple[int, ResultatAnalyse]]:
    """Analyse un lot de photos, plusieurs à la fois.

    Les photos sont indépendantes : chacune est traitée dans un processus
    séparé. Des processus et non des threads, car `Config.appliquer` règle
    des variables globales des modules. Une file glissante ne lance que
    `nb_processus` photos à la fois : `au_demarrage` signale donc les photos
    réellement en cours, et `annuler` arrête proprement — les photos lancées
    se terminent et sont rendues, les suivantes ne partent pas.

    Args:
        taches: Couples (image, dossier de sortie de son image annotée).
        config: Réglages, transmis à chaque processus.
        nb_processus: Nombre de photos traitées à la fois. Par défaut, un par
            cœur moins un, plafonné à `NB_PROCESSUS_MAX`. Avec 1, tout se fait
            dans le processus courant.
        annuler: Si positionné, plus aucune photo n'est lancée.
        au_demarrage: Appelé avec l'index d'une tâche au moment où elle part.

    Yields:
        (index de la tâche, résultat), dans l'ordre où les photos finissent.
    """
    n = min(nb_processus or nb_processus_par_defaut(), len(taches))
    annule = lambda: annuler is not None and annuler.is_set()  # noqa: E731

    if n <= 1:
        for i, (chemin, dossier) in enumerate(taches):
            if annule():
                return
            if au_demarrage:
                au_demarrage(i)
            yield i, _analyser_sans_exception(chemin, dossier, config)
        return

    suivantes = deque(enumerate(taches))
    # Un processus tué (manque de mémoire…) casse tout le pool : les photos en
    # cours échouent, et le pool refuse toute nouvelle photo.
    pool_casse = False
    with ProcessPoolExecutor(max_workers=n) as pool:
        en_cours: dict = {}

        def lancer() -> None:
            nonlocal pool_casse
            while suivantes and not pool_casse and len(en_cours) < n and not annule():
                i, tache = suivantes.popleft()
                try:
                    futur = pool.submit(_analyser_sans_exception, *tache, config)
                except BrokenProcessPool:
                    pool_casse = True
                    suivantes.appendleft((i, tache))
                    return
                if au_demarrage:
                    au_demarrage(i)
                en_cours[futur] = i

        lancer()
        while en_cours:
            finis, _ = wait(en_cours, return_when=FIRST_COMPLETED)
            for futur in finis:
                i = en_cours.pop(futur)
                try:
                    resultat = futur.result()
                except Exception as exc:  # noqa: BLE001 — processus tué (mémoire…)
                    resultat = ResultatAnalyse(
                        succes=False, erreur=f"Processus interrompu : {exc}"
                    )
                yield i, resultat
            lancer()

    # Le lot se termine quand même : chaque photo non lancée est rendue en
    # échec, pour que l'appelant écrive un CSV complet.
    if pool_casse and not annule():
        for i, _ in suivantes:
            yield i, ResultatAnalyse(
                succes=False,
                erreur="Processus interrompu : un processus de calcul est mort "
                       "(manque de mémoire ?), photo non traitée.",
            )


# ── Export CSV ────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class LigneResultat:
    """Une ligne du CSV : l'image, son résultat, et son dossier de sortie.

    Attributes:
        chemin: Chemin de l'image source.
        resultat: Résultat renvoyé par `analyser`.
        sous_dossier: Chemin relatif au dossier de sortie, Path('.') à la racine.
    """

    chemin: Path
    resultat: ResultatAnalyse
    sous_dossier: Path = Path(".")


_COLONNES_CSV = [
    "dossier",
    "nom_fichier",
    "succes",
    "erreur",
    "pourcentage_disparu",
    "iou_recalage",
    "rotation_deg",
    "echelle",
    "ratio_aire",
    "occupation_silhouette",
    "teinte_fond_deg",
    "saturation_fond",
    "valeur_fond",
    "seuil_sat_auto",
    "seuil_segmentation",
    "nb_pixels_cellules",
    "nb_pixels_fond_visible",
    "nb_pixels_squelette",
    "largeur_px",
    "hauteur_px",
]


def _formater_ligne(ligne: LigneResultat) -> dict:
    chemin, r = ligne.chemin, ligne.resultat

    def ff(v: float | None, d: int = 4) -> str:
        return "" if v is None else f"{v:.{d}f}"

    def fi(v: int | None) -> str:
        return "" if v is None else str(v)

    return {
        # Séparateurs `/` normalisés : le CSV doit être identique sous
        # Windows et POSIX.
        "dossier": "" if ligne.sous_dossier == Path(".") else ligne.sous_dossier.as_posix(),
        "nom_fichier": chemin.name,
        "succes": "1" if r.succes else "0",
        "erreur": r.erreur or "",
        "pourcentage_disparu": ff(r.pourcentage_cellules, 2),
        "iou_recalage": ff(r.iou_recalage, 4),
        "rotation_deg": ff(r.rotation_deg, 1),
        "echelle": ff(r.echelle, 4),
        "ratio_aire": ff(r.ratio_aire, 4),
        "occupation_silhouette": ff(r.occupation_silhouette, 4),
        "teinte_fond_deg": ff(r.teinte_fond_deg, 1),
        "saturation_fond": ff(r.saturation_fond, 1),
        "valeur_fond": ff(r.valeur_fond, 1),
        "seuil_sat_auto": fi(r.seuil_sat_auto),
        "seuil_segmentation": fi(r.seuil_segmentation),
        "nb_pixels_cellules": fi(r.nb_pixels_cellules),
        "nb_pixels_fond_visible": fi(r.nb_pixels_fond_visible),
        "nb_pixels_squelette": fi(r.nb_pixels_squelette),
        "largeur_px": fi(r.largeur_px),
        "hauteur_px": fi(r.hauteur_px),
    }


def _nom_csv(dossier_sortie: Path, lignes: Sequence[LigneResultat]) -> str:
    """Base du nom du CSV : le dossier traité, s'il est seul.

    Le premier niveau de sortie d'une image est le nom du dossier choisi
    (suffixé s'il a un homonyme) ; une image ajoutée seule n'en a pas.
    Quand toutes les images viennent d'un même dossier, son nom nomme le
    CSV. Sinon — plusieurs dossiers, ou des images ajoutées seules — on
    garde le nom du dossier de sortie.
    """
    premiers = {
        ligne.sous_dossier.parts[0] if ligne.sous_dossier.parts else None
        for ligne in lignes
    }
    if len(premiers) == 1 and None not in premiers:
        return premiers.pop()
    return dossier_sortie.name


def ecrire_csv(
    dossier_sortie: Path,
    lignes: Sequence[LigneResultat],
) -> Path:
    """Écrit le CSV de résultats et retourne son chemin.

    Nom du fichier : <dossier traité>_YYYYMMDD_HHMMSS.csv (voir `_nom_csv`).
    Le CSV reste unique, à la racine du dossier de sortie, même quand les
    images sont réparties dans des sous-dossiers : la colonne `dossier`
    porte le chemin relatif.
    """
    horodatage = datetime.now().strftime("%Y%m%d_%H%M%S")
    chemin_csv = dossier_sortie / f"{_nom_csv(dossier_sortie, lignes)}_{horodatage}.csv"
    dossier_sortie.mkdir(parents=True, exist_ok=True)
    with open(chemin_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=_COLONNES_CSV)
        writer.writeheader()
        for ligne in lignes:
            writer.writerow(_formater_ligne(ligne))
    return chemin_csv
