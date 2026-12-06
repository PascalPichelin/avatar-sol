# tests/test_lot.py
"""Tests du traitement d'un lot de photos en parallèle."""

import os
import threading
import time
from pathlib import Path

import pytest

from avatar_sol import pipeline
from avatar_sol.config import Config
from avatar_sol.pipeline import ResultatAnalyse, analyser, analyser_lot

IMAGES_TEST = Path(__file__).parent / "images"
IMAGES = [IMAGES_TEST / n for n in ("Forme_bio_pleine.png", "Forme_bio_vide.png")]
_IMAGES_PRESENTES = pytest.mark.skipif(
    not all(p.exists() for p in IMAGES), reason="images de tests/images absentes"
)


def _taches(tmp_path: Path) -> list[tuple[Path, Path]]:
    return [(p, tmp_path / p.stem) for p in IMAGES] + [(tmp_path / "absente.jpg", tmp_path)]


@_IMAGES_PRESENTES
@pytest.mark.parametrize("nb_processus", [1, 2])
def test_lot_rend_les_memes_resultats_que_analyser(tmp_path, nb_processus):
    """Chaque tâche est rendue une fois, avec son index, et le même résultat
    qu'une analyse isolée — y compris l'échec d'une image absente."""
    taches = _taches(tmp_path)
    obtenus = dict(analyser_lot(taches, Config(), nb_processus=nb_processus))

    assert sorted(obtenus) == [0, 1, 2]
    for i, (chemin, dossier) in enumerate(taches):
        attendu = analyser(chemin, tmp_path / "ref" / str(i), Config())
        assert obtenus[i].succes == attendu.succes
        assert obtenus[i].pourcentage_cellules == attendu.pourcentage_cellules
    assert obtenus[0].chemin_sortie.parent == tmp_path / "Forme_bio_pleine"


@_IMAGES_PRESENTES
def test_lot_signale_le_demarrage_de_chaque_tache(tmp_path):
    demarrees = []
    list(analyser_lot(_taches(tmp_path), Config(), nb_processus=2,
                      au_demarrage=demarrees.append))
    assert sorted(demarrees) == [0, 1, 2]


@_IMAGES_PRESENTES
def test_lot_annule_ne_lance_rien(tmp_path):
    annuler = threading.Event()
    annuler.set()
    assert list(analyser_lot(_taches(tmp_path), Config(), nb_processus=2,
                             annuler=annuler)) == []


@_IMAGES_PRESENTES
def test_lot_annule_en_cours_termine_les_photos_lancees(tmp_path):
    """Annuler après le premier résultat : les photos déjà lancées se
    terminent et sont rendues, les suivantes ne partent pas."""
    annuler = threading.Event()
    taches = _taches(tmp_path) * 3            # 9 tâches, 1 processus
    rendus = []
    for i, _ in analyser_lot(taches, Config(), nb_processus=1, annuler=annuler):
        rendus.append(i)
        annuler.set()
    assert rendus == [0]


def _analyse_ou_mort(chemin: Path, dossier: Path, config) -> ResultatAnalyse:
    """Remplace l'analyse dans les processus : « tueur.jpg » tue son processus
    comme le ferait un manque de mémoire, les autres réussissent sans calcul.

    Définie au niveau du module : les processus la réimportent par son nom."""
    if chemin.name == "tueur.jpg":
        os._exit(1)
    time.sleep(0.3)
    return ResultatAnalyse(succes=True)


@pytest.mark.parametrize("position", [0, 3])
def test_lot_survit_a_la_mort_d_un_processus(monkeypatch, tmp_path, position):
    """Un processus tué casse tout le pool : le lot doit quand même rendre un
    résultat pour chaque tâche, sans lever, et la photo fautive en échec."""
    monkeypatch.setattr(pipeline, "_analyser_sans_exception", _analyse_ou_mort)
    taches = [(tmp_path / f"photo_{k}.jpg", tmp_path) for k in range(6)]
    taches[position] = (tmp_path / "tueur.jpg", tmp_path)

    obtenus = dict(analyser_lot(taches, Config(), nb_processus=2))

    assert sorted(obtenus) == list(range(6))
    assert not obtenus[position].succes
    assert "interrompu" in obtenus[position].erreur
    # Les processus ont vraiment tourné avant la casse, et les photos jamais
    # lancées sont rendues par le chemin du pool cassé.
    if position == 3:
        assert obtenus[0].succes and obtenus[1].succes
    assert any("non traitée" in (r.erreur or "") for r in obtenus.values())


def test_nb_processus_par_defaut_plafonne():
    from avatar_sol.pipeline import NB_PROCESSUS_MAX, nb_processus_par_defaut
    assert 1 <= nb_processus_par_defaut() <= NB_PROCESSUS_MAX
