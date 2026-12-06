# tests/test_main.py
"""Tests de la ligne de commande : collecte, paramètres, sortie JSON."""

import json
from dataclasses import fields
from pathlib import Path

import pytest

from avatar_sol.config import Config
from avatar_sol.pipeline import ResultatAnalyse
from main import (
    BORNES,
    collecter_images,
    config_depuis_arguments,
    construire_parseur,
    ligne_json,
    main,
)


@pytest.fixture
def arbo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Dossier A contenant B et C, plus un homonyme `autre/A`."""
    for rel in ("A/a.jpg", "A/B/b.jpg", "A/C/c.jpg", "autre/A/B/d.jpg", "x.jpg"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes(b"x")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _sorties(images: list[tuple[Path, Path]]) -> dict[str, str]:
    return {p.as_posix(): sd.as_posix() for p, sd in images}


def test_collecter_images_conserve_le_dossier_de_depart(arbo: Path):
    """`A/**/*.jpg` produit A, A/B et A/C sous le dossier de sortie."""
    assert _sorties(collecter_images(["A/**/*.jpg"])) == {
        "A/a.jpg": "A",
        "A/B/b.jpg": "A/B",
        "A/C/c.jpg": "A/C",
    }


def test_collecter_images_homonyme_suffixe(arbo: Path):
    """Deux racines nommées A : la seconde est écrite sous A_2."""
    sorties = _sorties(collecter_images(["A/**/*.jpg", "autre/A/**/*.jpg"]))
    assert sorties["A/B/b.jpg"] == "A/B"
    assert sorties["autre/A/B/d.jpg"] == "A_2/B"


def test_collecter_images_meme_racine_meme_prefixe(arbo: Path):
    """Deux motifs sur la même racine partagent le même dossier de sortie."""
    sorties = _sorties(collecter_images(["A/*.jpg", "A/**/*.jpg"]))
    assert sorties["A/a.jpg"] == "A"
    assert sorties["A/B/b.jpg"] == "A/B"


def test_collecter_images_sans_dossier_fixe_ecrit_a_la_racine(arbo: Path):
    """`*.jpg` et un chemin littéral n'ont pas de dossier de départ."""
    assert _sorties(collecter_images(["*.jpg", "A/a.jpg"])) == {
        "x.jpg": ".",
        "A/a.jpg": ".",
    }


def test_collecter_images_dossier_recursif_par_defaut(arbo: Path):
    """Un dossier est parcouru avec ses sous-dossiers, comme dans le GUI."""
    assert _sorties(collecter_images(["A"])) == {
        "A/a.jpg": "A",
        "A/B/b.jpg": "A/B",
        "A/C/c.jpg": "A/C",
    }


def test_collecter_images_dossier_sans_recursion(arbo: Path):
    """Sans récursion, seules les images au premier niveau du dossier."""
    assert _sorties(collecter_images(["A"], recursif=False)) == {"A/a.jpg": "A"}


def test_collecter_images_dossier_absolu_et_homonyme(arbo: Path):
    """Un dossier en chemin absolu, homonyme d'un autre, reçoit A_2."""
    sorties = _sorties(collecter_images(["A", str(arbo / "autre" / "A")]))
    assert sorties[(arbo / "autre" / "A" / "B" / "d.jpg").as_posix()] == "A_2/B"


def test_collecter_images_chemin_absent_avertit(
    arbo: Path, capsys: pytest.CaptureFixture[str]
):
    """Un chemin absolu inexistant est signalé, sans faire échouer la collecte."""
    absent = str(arbo / "absent.jpg")
    assert collecter_images([absent, "x.jpg"]) == [(Path("x.jpg"), Path("."))]
    assert "absent.jpg" in capsys.readouterr().err


# ── Paramètres ────────────────────────────────────────────────────────────────


def test_sans_option_config_par_defaut():
    """Sans option, la configuration est celle par défaut."""
    args = construire_parseur().parse_args(["img.jpg"])
    assert config_depuis_arguments(args) == Config()


def test_chaque_champ_de_config_a_une_option_documentee():
    """Tout réglage de Config est accessible en ligne de commande, avec une aide."""
    actions = {a.dest: a for a in construire_parseur()._actions}
    for champ in fields(Config):
        assert champ.name in actions, champ.name
        assert actions[champ.name].help, champ.name


def test_options_modifient_la_config():
    """Les options numériques et booléennes passent dans Config."""
    args = construire_parseur().parse_args([
        "img.jpg",
        "--erosion-cellules-px", "50",
        "--iou-min-acceptable", "0.9",
        "--no-corriger-ilots-isoles",
        "--taux-par-cellule",
    ])
    config = config_depuis_arguments(args)
    assert config.erosion_cellules_px == 50
    assert config.iou_min_acceptable == 0.9
    assert config.corriger_ilots_isoles is False
    assert config.taux_par_cellule is True


def test_option_entiere_refuse_un_decimal():
    """Un réglage entier n'accepte pas 2.5 : erreur d'usage, code 2."""
    with pytest.raises(SystemExit) as exc:
        construire_parseur().parse_args(["img.jpg", "--erosion-cellules-px", "2.5"])
    assert exc.value.code == 2


def test_valeur_hors_plage_refusee_en_francais(capsys: pytest.CaptureFixture[str]):
    """Une valeur hors des bornes du GUI est refusée, code 2, message en français."""
    with pytest.raises(SystemExit) as exc:
        main(["img.jpg", "--iou-min-acceptable", "5"])
    assert exc.value.code == 2
    erreur = capsys.readouterr().err
    assert "--iou-min-acceptable" in erreur
    assert "0.5" in erreur and "0.99" in erreur
    assert "error" not in erreur


def test_bornes_identiques_a_celles_du_gui():
    """Les bornes de la ligne de commande sont celles des curseurs du GUI."""
    gui = pytest.importorskip("gui")
    curseurs = gui.SettingsWindow.PARAMS + gui.SettingsWindow.PARAMS_VERDICT
    assert {attr: (vmin, vmax) for attr, _, vmin, vmax, _, _ in curseurs} == BORNES


def test_aide_en_francais(capsys: pytest.CaptureFixture[str]):
    """L'aide n'a plus de libellé anglais d'argparse, et donne les défauts."""
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    aide = capsys.readouterr().out
    assert "utilisation :" in aide
    assert "(défaut : oui)" in aide
    for anglais in ("usage:", "default", "show this help", "positional arguments"):
        assert anglais not in aide


def test_argument_manquant_en_francais(capsys: pytest.CaptureFixture[str]):
    """Sans entrée : erreur d'usage en français, code 2."""
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 2
    erreur = capsys.readouterr().err
    assert "erreur" in erreur
    assert "error" not in erreur and "required" not in erreur


# ── Sortie JSON ───────────────────────────────────────────────────────────────


def test_ligne_json_succes():
    """Une ligne JSON par image : chemins en texte, valeurs absentes à null."""
    resultat = ResultatAnalyse(
        succes=True,
        chemin_sortie=Path("out/A/img_annote.jpg"),
        pourcentage_cellules=12.5,
        iou_recalage=0.97,
    )
    ligne = ligne_json(Path("A/img.jpg"), Path("A"), resultat)
    assert "\n" not in ligne
    donnees = json.loads(ligne)
    assert donnees["image"] == "A/img.jpg"
    assert donnees["dossier"] == "A"
    assert donnees["succes"] is True
    assert donnees["chemin_sortie"] == "out/A/img_annote.jpg"
    assert donnees["pourcentage_cellules"] == 12.5
    assert donnees["erreur"] is None


def test_ligne_json_echec_a_la_racine():
    """Image à la racine de sortie : dossier vide, comme dans le CSV."""
    resultat = ResultatAnalyse(succes=False, erreur="Recalage échoué")
    donnees = json.loads(ligne_json(Path("img.jpg"), Path("."), resultat))
    assert donnees["dossier"] == ""
    assert donnees["succes"] is False
    assert donnees["chemin_sortie"] is None
    assert donnees["erreur"] == "Recalage échoué"


# ── Bout en bout ──────────────────────────────────────────────────────────────

IMAGE_REELLE = Path(__file__).parent / "images" / "Forme_bio_pleine.png"


@pytest.mark.skipif(not IMAGE_REELLE.exists(), reason="image de test absente")
def test_main_une_image(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    """Une ligne JSON sur stdout, l'image annotée écrite, pas de CSV par défaut."""
    code = main([str(IMAGE_REELLE), "--sortie", str(tmp_path), "--processus", "1"])
    assert code == 0
    lignes = capsys.readouterr().out.splitlines()
    assert len(lignes) == 1
    donnees = json.loads(lignes[0])
    assert donnees["succes"] is True
    assert Path(donnees["chemin_sortie"]).is_file()
    assert not list(tmp_path.glob("*.csv"))


@pytest.mark.skipif(not IMAGE_REELLE.exists(), reason="image de test absente")
def test_main_csv_sur_demande(tmp_path: Path):
    """Avec --csv, le CSV du lot est écrit à la racine de sortie."""
    main([str(IMAGE_REELLE), "--sortie", str(tmp_path), "--processus", "1", "--csv"])
    assert len(list(tmp_path.glob("*.csv"))) == 1


def test_main_aucune_image_code_2(tmp_path: Path):
    """Rien à traiter : code 2, distinct d'un échec d'analyse (code 1)."""
    assert main([str(tmp_path / "absent.jpg"), "--sortie", str(tmp_path)]) == 2
