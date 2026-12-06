# tests/test_pipeline.py
"""Tests d'intégration du pipeline.

Utilise les images de test de tests/images/.
"""

import csv
import re
from pathlib import Path

import pytest

from avatar_sol.config import Config
from avatar_sol.pipeline import (
    LigneResultat,
    ResultatAnalyse,
    _formater_ligne,
    analyser,
    ecrire_csv,
)

IMAGES_TEST = Path(__file__).parent / "images"
IMG_PLEINE = IMAGES_TEST / "Forme_bio_pleine.png"
IMG_VIDE = IMAGES_TEST / "Forme_bio_vide.png"
# Bio intacte très claire (V > 200) : ancien piège du filtre « plastique ».
IMG_BIO_CLAIRE = IMAGES_TEST / "14_b.jpg"
# Contour translucide non capté : calage faux, à rejeter.
TEST_DEFORMATION = IMAGES_TEST / "deformation"


def test_resultat_analyse_dataclass():
    """ResultatAnalyse se construit sans erreur."""
    r = ResultatAnalyse(succes=True, pourcentage_cellules=12.3)
    assert r.succes is True
    assert r.pourcentage_cellules == pytest.approx(12.3)
    assert not hasattr(r, "pourcentage_silhouette")
    assert r.erreur is None


def test_analyser_image_introuvable(tmp_path):
    """analyser() renvoie succes=False si l'image n'existe pas."""
    resultat = analyser(tmp_path / "inexistante.jpg", tmp_path)
    assert resultat.succes is False
    assert resultat.erreur is not None
    assert "introuvable" in resultat.erreur.lower()


@pytest.mark.skipif(not IMG_PLEINE.exists(), reason="Forme_bio_pleine.png absent")
def test_analyser_image_pleine(tmp_path):
    """Pipeline complet sur une image de référence connue."""
    config = Config()
    resultat = analyser(IMG_PLEINE, tmp_path, config)
    assert resultat.succes is True, f"Échec pipeline : {resultat.erreur}"
    assert resultat.chemin_sortie is not None
    assert resultat.chemin_sortie.exists()
    assert resultat.pourcentage_cellules is not None
    assert 0.0 <= resultat.pourcentage_cellules <= 100.0


def _lire_csv(chemin: Path) -> list[dict]:
    with open(chemin, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_ecrire_csv_colonne_dossier_vide_par_defaut(tmp_path):
    """Une ligne sans sous-dossier laisse la colonne `dossier` vide."""
    ligne = LigneResultat(
        chemin=Path("photo.jpg"),
        resultat=ResultatAnalyse(succes=True, pourcentage_cellules=10.0),
    )
    chemin_csv = ecrire_csv(tmp_path, [ligne])

    lignes = _lire_csv(chemin_csv)
    assert lignes[0]["dossier"] == ""
    assert lignes[0]["nom_fichier"] == "photo.jpg"


def test_ecrire_csv_colonne_dossier_en_posix(tmp_path):
    """Le chemin relatif est écrit avec des séparateurs `/`, quelle que soit l'OS."""
    ligne = LigneResultat(
        chemin=Path("b1.jpg"),
        resultat=ResultatAnalyse(succes=True, pourcentage_cellules=10.0),
        sous_dossier=Path("Château_A") / "Parcelle_1",
    )
    chemin_csv = ecrire_csv(tmp_path, [ligne])

    assert _lire_csv(chemin_csv)[0]["dossier"] == "Château_A/Parcelle_1"


def test_ecrire_csv_dossier_est_la_premiere_colonne(tmp_path):
    """`dossier` précède `nom_fichier` pour un tri naturel dans un tableur."""
    ligne = LigneResultat(
        chemin=Path("photo.jpg"),
        resultat=ResultatAnalyse(succes=False, erreur="test"),
    )
    chemin_csv = ecrire_csv(tmp_path, [ligne])

    with open(chemin_csv, newline="", encoding="utf-8") as f:
        entete = next(csv.reader(f))
    assert entete[:2] == ["dossier", "nom_fichier"]


def test_ecrire_csv_colonne_occupation_silhouette(tmp_path):
    """La colonne `occupation_silhouette` suit `ratio_aire` dans le CSV."""
    ligne = LigneResultat(
        chemin=Path("photo.jpg"),
        resultat=ResultatAnalyse(succes=True, occupation_silhouette=0.3928),
    )
    chemin_csv = ecrire_csv(tmp_path, [ligne])

    with open(chemin_csv, newline="", encoding="utf-8") as f:
        entete = next(csv.reader(f))
    assert entete[entete.index("ratio_aire") + 1] == "occupation_silhouette"
    assert _lire_csv(chemin_csv)[0]["occupation_silhouette"] == "0.3928"


@pytest.mark.skipif(not IMG_PLEINE.exists(), reason="Forme_bio_pleine.png absent")
def test_analyser_renseigne_occupation_silhouette(tmp_path):
    """L'occupation est mesurée et reste dans (0, 1).

    Mesure ABSOLUE, contrairement à iou_recalage et ratio_aire : c'est elle
    qui peut voir une silhouette dégénérée couvrant toute l'image.
    """
    resultat = analyser(IMG_PLEINE, tmp_path, Config())

    assert resultat.succes is True, f"Échec pipeline : {resultat.erreur}"
    assert resultat.occupation_silhouette is not None
    assert 0.0 < resultat.occupation_silhouette < 1.0


# ── Garde-fou « masque trop grand » ────────────────────────────────────────


def _image_fond_blanc(chemin: Path) -> None:
    """Écrit une image sans fond discriminable : tout est désaturé.

    Otsu ne trouve alors pas de vallée utile et le masque avatar couvre
    quasiment toute l'image — le cas que le garde-fou doit rejeter.
    """
    import cv2
    import numpy as np

    image = np.full((200, 200, 3), 245, dtype=np.uint8)
    image[60:140, 60:140] = 255
    cv2.imencode(".png", image)[1].tofile(str(chemin))


def test_analyser_rejette_un_masque_trop_grand(tmp_path):
    """Un masque couvrant presque toute l'image est signalé comme échec."""
    chemin = tmp_path / "fond_blanc.png"
    _image_fond_blanc(chemin)

    resultat = analyser(chemin, tmp_path)

    assert resultat.succes is False
    assert resultat.erreur is not None
    assert "Segmentation échouée" in resultat.erreur


def test_analyser_relit_la_limite_courante(tmp_path, monkeypatch):
    """Le garde-fou lit la limite au moment de l'appel, pas à l'import.

    Sans cela, un Config appliqué après l'import de pipeline resterait sans
    effet sur la limite.
    """
    import avatar_sol.segmentation as seg

    chemin = tmp_path / "fond_blanc.png"
    _image_fond_blanc(chemin)

    monkeypatch.setattr(seg, "RATIO_MASQUE_MAX_ACCEPTE", 1.0)
    resultat = analyser(chemin, tmp_path)

    assert "Segmentation échouée" not in (resultat.erreur or "")


def test_config_patche_la_limite_de_masque():
    """Config.appliquer() propage la limite au module de segmentation."""
    import avatar_sol.segmentation as seg

    try:
        Config(ratio_masque_max_accepte=0.99).appliquer()
        assert seg.RATIO_MASQUE_MAX_ACCEPTE == pytest.approx(0.99)
    finally:
        Config().appliquer()
    assert seg.RATIO_MASQUE_MAX_ACCEPTE == pytest.approx(
        Config().ratio_masque_max_accepte
    )


# ── Îlots isolés ────────────────────────────────────────────────────────────


def test_correction_ilots_activee_par_defaut():
    """La correction des îlots isolés est appliquée sans action de l'utilisateur."""
    assert Config().corriger_ilots_isoles is True


def test_ecrire_csv_sans_colonnes_ilots(tmp_path):
    """Les îlots sont fondus dans le disparu : aucune colonne dédiée."""
    ligne = LigneResultat(
        chemin=Path("photo.jpg"),
        resultat=ResultatAnalyse(succes=True, pourcentage_cellules=50.0),
    )
    chemin_csv = ecrire_csv(tmp_path, [ligne])

    with open(chemin_csv, newline="", encoding="utf-8") as f:
        entete = next(csv.reader(f))
    assert "pourcentage_avant_correction" not in entete
    assert "nb_pixels_ilots_isoles" not in entete


@pytest.mark.skipif(not IMG_PLEINE.exists(), reason="Forme_bio_pleine.png absent")
def test_analyser_avec_correction_ne_diminue_jamais_le_disparu(tmp_path):
    """La correction ne fait que requalifier de l'intact en disparu."""
    brut = analyser(IMG_PLEINE, tmp_path / "brut", Config(corriger_ilots_isoles=False))
    corrige = analyser(IMG_PLEINE, tmp_path / "corrige", Config(corriger_ilots_isoles=True))
    assert brut.succes and corrige.succes, f"{brut.erreur} / {corrige.erreur}"
    assert corrige.pourcentage_cellules >= brut.pourcentage_cellules
    assert corrige.nb_pixels_fond_visible >= brut.nb_pixels_fond_visible


# ── Zone mesurée ────────────────────────────────────────────────────────────


def test_bandes_fines_desactivees_par_defaut():
    """Largeur 0 par défaut : l'algorithme reste celui d'avant la correction."""
    assert Config().largeur_bande_fine_px == 0


def test_erosion_desactivee_par_defaut():
    """Érosion 0 en attendant sa validation sur avatars réels (2026-12-06).

    Le taux par cellule reste coché : il n'agit qu'avec une érosion > 0.
    """
    assert Config().erosion_cellules_px == 0
    assert Config().taux_par_cellule is True


@pytest.mark.skipif(not IMG_VIDE.exists(), reason="Forme_bio_vide.png absent")
def test_analyser_erosion_ecarte_le_debord_des_nervures(tmp_path):
    """Bio entièrement retirée : avec une marge de 50 px, la bande claire qui
    borde les nervures sur la photo ne compte plus « intact »."""
    sans = analyser(IMG_VIDE, tmp_path / "sans", Config(erosion_cellules_px=0))
    avec = analyser(
        IMG_VIDE, tmp_path / "avec",
        Config(erosion_cellules_px=50, taux_par_cellule=False),
    )
    assert sans.succes and avec.succes, f"{sans.erreur} / {avec.erreur}"
    assert avec.nb_pixels_cellules < sans.nb_pixels_cellules
    assert avec.pourcentage_cellules > 97.0


@pytest.mark.skipif(not IMG_VIDE.exists(), reason="Forme_bio_vide.png absent")
def test_analyser_par_cellule_mesure_le_coeur_d_un_avatar_vide(tmp_path):
    """Bio entièrement retirée : chaque cœur est vide jusqu'à son bord, donc
    chaque cellule prend le taux de son cœur, comme avec l'érosion simple,
    mais pèse son aire entière."""
    erode = analyser(
        IMG_VIDE, tmp_path / "erode",
        Config(erosion_cellules_px=50, taux_par_cellule=False),
    )
    par_cellule = analyser(
        IMG_VIDE, tmp_path / "par_cellule",
        Config(erosion_cellules_px=50, taux_par_cellule=True),
    )
    assert erode.succes and par_cellule.succes, f"{erode.erreur} / {par_cellule.erreur}"
    assert par_cellule.nb_pixels_cellules > erode.nb_pixels_cellules
    assert par_cellule.pourcentage_cellules > 97.0


@pytest.mark.skipif(not IMG_BIO_CLAIRE.exists(), reason="14_b.jpg absent")
def test_analyser_bio_claire_reste_au_denominateur(tmp_path):
    """Une bio intacte très blanche n'est pas écartée comme du plastique.

    Sur 14_b l'intact domine visiblement ; le filtre couleur « plastique »
    retirait 82 % des pixels intacts du dénominateur et donnait 72 %.
    """
    resultat = analyser(IMG_BIO_CLAIRE, tmp_path, Config())
    assert resultat.succes is True, f"Échec pipeline : {resultat.erreur}"
    assert resultat.pourcentage_cellules < 50.0


# ── Nom du CSV ──────────────────────────────────────────────────────────────


def _ligne_dans(sous_dossier: str) -> LigneResultat:
    return LigneResultat(
        chemin=Path("photo.jpg"),
        resultat=ResultatAnalyse(succes=True),
        sous_dossier=Path(sous_dossier),
    )


def test_nom_csv_reprend_le_dossier_choisi(tmp_path):
    """Un dossier traité : son nom (premier niveau de sortie) nomme le CSV."""
    chemin_csv = ecrire_csv(tmp_path, [_ligne_dans("Projet_test/Site/B"), _ligne_dans("Projet_test")])
    assert chemin_csv.name.startswith("Projet_test_")
    assert re.fullmatch(r"Projet_test_\d{8}_\d{6}\.csv", chemin_csv.name)


def test_nom_csv_plusieurs_dossiers_garde_le_dossier_de_sortie(tmp_path):
    """Plusieurs dossiers : nom inchangé, celui du dossier de sortie."""
    lignes = [_ligne_dans("A/x"), _ligne_dans("B")]
    assert ecrire_csv(tmp_path, lignes).name.startswith(f"{tmp_path.name}_")


def test_nom_csv_dossier_et_images_isolees_garde_le_dossier_de_sortie(tmp_path):
    """Un dossier plus des images ajoutées une par une : nom inchangé."""
    lignes = [_ligne_dans("A/x"), _ligne_dans(".")]
    assert ecrire_csv(tmp_path, lignes).name.startswith(f"{tmp_path.name}_")


def test_nom_csv_fichiers_isoles_garde_le_dossier_de_sortie(tmp_path):
    """Images ajoutées une par une : pas de dossier choisi, nom inchangé."""
    assert ecrire_csv(tmp_path, [_ligne_dans(".")]).name.startswith(f"{tmp_path.name}_")


# ── Calages faux et squelette ───────────────────────────────────────────────


@pytest.mark.skipif(not TEST_DEFORMATION.exists(), reason="dossier deformation absent")
@pytest.mark.parametrize(
    "nom", sorted(p.name for p in TEST_DEFORMATION.glob("*.jp*g")) if TEST_DEFORMATION.exists() else []
)
def test_analyser_rejette_un_calage_faux(tmp_path, nom):
    """La silhouette détectée n'est qu'une partie de l'avatar : une similitude
    ne peut pas s'y ajuster, l'IoU tombe sous le seuil et la photo est rejetée
    au lieu de rendre un pourcentage faux."""
    resultat = analyser(TEST_DEFORMATION / nom, tmp_path, Config())
    assert resultat.succes is False
    assert "Recalage" in (resultat.erreur or "")


def test_ecrire_csv_colonne_nb_pixels_squelette(tmp_path):
    ligne = LigneResultat(
        chemin=Path("photo.jpg"),
        resultat=ResultatAnalyse(succes=True, nb_pixels_squelette=1234),
    )
    assert _lire_csv(ecrire_csv(tmp_path, [ligne]))[0]["nb_pixels_squelette"] == "1234"


@pytest.mark.skipif(not IMG_PLEINE.exists(), reason="Forme_bio_pleine.png absent")
def test_analyser_compte_les_pixels_du_squelette(tmp_path):
    """Squelette = silhouette projetée moins cellules projetées : non vide,
    et plus petit que les cellules (le squelette est fin)."""
    resultat = analyser(IMG_PLEINE, tmp_path, Config())
    assert resultat.succes is True, f"Échec pipeline : {resultat.erreur}"
    assert 0 < resultat.nb_pixels_squelette < resultat.nb_pixels_cellules


# ── Mode test : images rejetées ─────────────────────────────────────────────


def test_images_rejetees_non_traitees_par_defaut():
    assert Config().traiter_images_rejetees is False


@pytest.mark.skipif(not TEST_DEFORMATION.exists(), reason="dossier deformation absent")
def test_image_rejetee_sans_mode_test_ne_produit_pas_d_image(tmp_path):
    resultat = analyser(TEST_DEFORMATION / "8_b.jpg", tmp_path, Config())
    assert resultat.succes is False
    assert resultat.chemin_sortie is None
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(not TEST_DEFORMATION.exists(), reason="dossier deformation absent")
def test_mode_test_annote_l_image_rejetee_sans_changer_le_csv(tmp_path):
    """Image rejetée en mode test : annotée sous `_error`, mais le résultat
    (donc la ligne CSV) reste exactement celui du rejet."""
    image = TEST_DEFORMATION / "8_b.jpg"
    rejet = analyser(image, tmp_path / "normal", Config())
    force = analyser(image, tmp_path / "force", Config(traiter_images_rejetees=True))

    assert force.succes is False
    assert force.chemin_sortie is not None and force.chemin_sortie.exists()
    assert force.chemin_sortie.name == "8_b_error.jpg"
    ligne = lambda r: _formater_ligne(LigneResultat(chemin=image, resultat=r))
    assert ligne(force) == ligne(rejet)


@pytest.mark.skipif(not IMG_PLEINE.exists(), reason="Forme_bio_pleine.png absent")
def test_mode_test_ne_change_rien_pour_une_image_acceptee(tmp_path):
    resultat = analyser(IMG_PLEINE, tmp_path, Config(traiter_images_rejetees=True))
    assert resultat.succes is True
    assert resultat.chemin_sortie.name == "Forme_bio_pleine_annote.png"
