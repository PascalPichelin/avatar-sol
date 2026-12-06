# tests/test_arborescence.py
"""Tests des fonctions pures de parcours d'arborescence."""

from pathlib import Path

import pytest

from avatar_sol.arborescence import (
    EXTENSIONS_IMAGE,
    lister_images,
    prefixe_anti_collision,
    prefixe_pour_racine,
    racine_de_motif,
    sous_dossier_avec_prefixe,
    sous_dossier_de,
)


@pytest.fixture
def arbo(tmp_path: Path) -> Path:
    """Arborescence miniature : sites, parcelles, noms accentués et espaces."""
    (tmp_path / "racine.jpg").write_bytes(b"x")
    (tmp_path / "notes.txt").write_bytes(b"x")
    (tmp_path / "Château_A" / "Parcelle_1").mkdir(parents=True)
    (tmp_path / "Château_A" / "Parcelle_1" / "b1.jpg").write_bytes(b"x")
    (tmp_path / "Château_A" / "Parcelle_1" / "b2.JPG").write_bytes(b"x")
    (tmp_path / "Essai_B" / "Cinétique 6 semaines in situ").mkdir(parents=True)
    (tmp_path / "Essai_B" / "Cinétique 6 semaines in situ" / "e1.png").write_bytes(b"x")
    return tmp_path


def test_lister_images_non_recursif(arbo: Path):
    """Sans récursion, seules les images du premier niveau sont retenues."""
    trouvees = lister_images(arbo, recursif=False)
    assert [p.name for p in trouvees] == ["racine.jpg"]


def test_lister_images_recursif(arbo: Path):
    """Avec récursion, toute la profondeur est explorée."""
    trouvees = lister_images(arbo, recursif=True)
    assert [p.name for p in trouvees] == ["b1.jpg", "b2.JPG", "e1.png", "racine.jpg"]


def test_lister_images_ignore_les_non_images(arbo: Path):
    """notes.txt n'a pas une extension d'image et n'est jamais retourné."""
    assert all(p.suffix.lower() in EXTENSIONS_IMAGE
               for p in lister_images(arbo, recursif=True))


def test_lister_images_tri_stable(arbo: Path):
    """Deux appels successifs renvoient exactement le même ordre."""
    assert lister_images(arbo, recursif=True) == lister_images(arbo, recursif=True)


def test_lister_images_dossier_vide(tmp_path: Path):
    """Un dossier sans image renvoie une liste vide, pas une erreur."""
    assert lister_images(tmp_path, recursif=True) == []


def test_sous_dossier_de_image_a_la_racine(arbo: Path):
    """Une image posée directement dans la racine donne Path('.')."""
    assert sous_dossier_de(arbo / "racine.jpg", arbo) == Path(".")


def test_sous_dossier_de_deux_niveaux(arbo: Path):
    """Le chemin relatif conserve toute la profondeur."""
    image = arbo / "Essai_B" / "Cinétique 6 semaines in situ" / "e1.png"
    assert sous_dossier_de(image, arbo) == Path("Essai_B") / "Cinétique 6 semaines in situ"


def test_prefixe_anti_collision_sans_homonyme():
    """Cas nominal : le nom du dossier choisi devient le premier niveau de sortie."""
    prefixe = prefixe_anti_collision(
        prefixes_utilises={Path("Campagne2026")},
        sous_dossiers_occupes={Path("Campagne2026") / "Site_A"},
        nouvelle_racine=Path("/data/Campagne2027"),
    )
    assert prefixe == Path("Campagne2027")


def test_prefixe_anti_collision_nom_deja_pris():
    """Si le nom de racine sert déjà de préfixe, un suffixe numérique est ajouté."""
    prefixe = prefixe_anti_collision(
        prefixes_utilises={Path("Campagne2027")},
        sous_dossiers_occupes={Path("Campagne2027") / "Site_A"},
        nouvelle_racine=Path("/ailleurs/Campagne2027"),
    )
    assert prefixe == Path("Campagne2027_2")


def test_prefixe_anti_collision_racine_sans_nom():
    """Une racine de type 'D:\' n'a pas de nom : repli sur 'dossier'."""
    prefixe = prefixe_anti_collision(
        prefixes_utilises=set(),
        sous_dossiers_occupes=set(),
        nouvelle_racine=Path("/"),
    )
    assert prefixe == Path("dossier")


def test_racine_de_motif_avec_globstar():
    """La partie fixe s'arrête au premier segment contenant un joker."""
    assert racine_de_motif("photos/Projet/**/*.jpg") == Path(
        "photos/Projet"
    )


def test_racine_de_motif_simple():
    """Un motif à un seul niveau donne le dossier parent."""
    assert racine_de_motif("imgs/*") == Path("imgs")


def test_racine_de_motif_sans_dossier():
    """Un motif sans segment fixe donne le dossier courant."""
    assert racine_de_motif("*.jpg") == Path(".")


def test_racine_de_motif_sans_joker():
    """Un chemin littéral est renvoyé tel quel — l'appelant traite ce cas à part."""
    assert racine_de_motif("imgs/photo.jpg") == Path("imgs/photo.jpg")


# ── sous_dossier_avec_prefixe ─────────────────────────────────────────────────

def test_sous_dossier_avec_prefixe_neutre():
    """Un préfixe Path('.') laisse le chemin relatif inchangé."""
    chemin = Path("/data/Camp/Site1/x.jpg")
    racine = Path("/data/Camp")
    assert sous_dossier_avec_prefixe(chemin, racine, Path(".")) == Path("Site1")


def test_sous_dossier_avec_prefixe_image_a_la_racine():
    """Une image posée dans la racine reçoit le préfixe seul, sans './'."""
    chemin = Path("/data/Camp/x.jpg")
    racine = Path("/data/Camp")
    assert sous_dossier_avec_prefixe(chemin, racine, Path("Camp")) == Path("Camp")


def test_sous_dossier_avec_prefixe_compose():
    """Préfixe et chemin relatif se composent dans cet ordre."""
    chemin = Path("/data/Camp/Site1/x.jpg")
    racine = Path("/data/Camp")
    assert sous_dossier_avec_prefixe(chemin, racine, Path("Camp")) == Path(
        "Camp"
    ) / "Site1"


# ── prefixe_pour_racine ───────────────────────────────────────────────────────

def test_prefixe_pour_racine_premiere_racine():
    """Rien d'occupé : la première racine reçoit son propre nom."""
    prefixe = prefixe_pour_racine(
        prefixes_par_racine={},
        sous_dossiers_occupes=set(),
        racine=Path("/data/Camp"),
    )
    assert prefixe == Path("Camp")


def test_arborescence_de_sortie_conserve_le_dossier_choisi():
    """Dossier A contenant B et C : la sortie reproduit A/B et A/C."""
    racine = Path("/data/A")
    prefixe = prefixe_pour_racine(
        prefixes_par_racine={}, sous_dossiers_occupes=set(), racine=racine,
    )
    assert sous_dossier_avec_prefixe(racine / "B" / "x.jpg", racine, prefixe) == Path("A/B")
    assert sous_dossier_avec_prefixe(racine / "C" / "y.jpg", racine, prefixe) == Path("A/C")
    assert sous_dossier_avec_prefixe(racine / "z.jpg", racine, prefixe) == Path("A")


def test_prefixe_pour_racine_ne_se_bloque_pas_elle_meme():
    """Une racine déjà préfixée `Camp` garde `Camp` lors d'un ré-ajout.

    Son propre préfixe est retiré des préfixes pris avant le calcul, sinon elle
    dériverait vers `Camp_2` à chaque ré-ajout.
    """
    prefixe = prefixe_pour_racine(
        prefixes_par_racine={Path("/data/Camp"): Path("Camp")},
        sous_dossiers_occupes=set(),
        racine=Path("/data/Camp"),
    )
    assert prefixe == Path("Camp")


def test_prefixe_pour_racine_stable_par_repetition():
    """Trois appels identiques rendent le même préfixe : c'est idempotent."""
    etat = {Path("/data/Camp"): Path("Camp"), Path("/data/Other"): Path("Other")}
    for _ in range(3):
        prefixe = prefixe_pour_racine(
            prefixes_par_racine=etat,
            sous_dossiers_occupes={Path("Other") / "Site1"},
            racine=Path("/data/Camp"),
        )
        etat[Path("/data/Camp")] = prefixe
    assert etat[Path("/data/Camp")] == Path("Camp")


def test_prefixe_pour_racine_homonyme_deja_pris():
    """Deux racines homonymes : la seconde est suffixée."""
    prefixe = prefixe_pour_racine(
        prefixes_par_racine={Path("/a/Camp"): Path("Camp")},
        sous_dossiers_occupes={Path("Camp") / "Site1"},
        racine=Path("/b/Camp"),
    )
    assert prefixe == Path("Camp_2")


def test_prefixe_anti_collision_evite_un_sous_dossier_occupe():
    """Le préfixe ne doit pas percuter un sous-dossier déjà produit ailleurs.

    Une racine `/data/Camp` ajoutée alors qu'une autre racine a déjà produit
    `output/Camp/` mélangerait ses images avec les siennes.
    """
    prefixe = prefixe_anti_collision(
        prefixes_utilises=set(),
        sous_dossiers_occupes={Path("Camp")},
        nouvelle_racine=Path("/data/Camp"),
    )
    assert prefixe == Path("Camp_2")


def test_prefixe_anti_collision_sous_dossier_occupe_profond():
    """Le test porte sur le premier segment du chemin de sortie occupé."""
    prefixe = prefixe_anti_collision(
        prefixes_utilises=set(),
        sous_dossiers_occupes={Path("Camp") / "Site1"},
        nouvelle_racine=Path("/data/Camp"),
    )
    assert prefixe == Path("Camp_2")


def test_prefixe_anti_collision_racine_de_sortie_ne_bloque_pas():
    """`Path('.')` occupé — des fichiers isolés — ne bloque aucun préfixe."""
    prefixe = prefixe_anti_collision(
        prefixes_utilises=set(),
        sous_dossiers_occupes={Path(".")},
        nouvelle_racine=Path("/data/Camp"),
    )
    assert prefixe == Path("Camp")
