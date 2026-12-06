"""Parcours d'arborescence et calcul des chemins relatifs de sortie.

Fonctions pures : aucune dépendance à Tk, OpenCV ou au pipeline. Toute la
logique de chemins de l'application vit ici, ce qui la rend testable sans
lancer d'interface ni décoder d'image.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

EXTENSIONS_IMAGE = frozenset({".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif"})

_JOKERS = "*?["


def lister_images(racine: Path, recursif: bool) -> list[Path]:
    """Images contenues dans `racine`, triées par chemin.

    Args:
        racine: Dossier à explorer.
        recursif: Si True, descend dans les sous-dossiers.

    Returns:
        Liste triée des fichiers dont l'extension est dans EXTENSIONS_IMAGE.
        Liste vide si le dossier n'en contient aucun.
    """
    motif = "**/*" if recursif else "*"
    return sorted(
        p
        for p in racine.glob(motif)
        if p.is_file() and p.suffix.lower() in EXTENSIONS_IMAGE
    )


def sous_dossier_de(chemin: Path, racine: Path) -> Path:
    """Chemin du dossier parent de `chemin`, relatif à `racine`.

    Renvoie Path('.') quand l'image est posée directement dans la racine.
    """
    return chemin.parent.relative_to(racine)


def racine_de_motif(motif: str) -> Path:
    """Partie fixe d'un motif glob, utilisée comme racine du miroir de sortie.

    `photos/Projet/**/*.jpg` → `photos/Projet`.

    Un motif dépourvu de joker est renvoyé intégralement : c'est alors un
    chemin littéral, que l'appelant traite séparément.
    """
    fixes: list[str] = []
    for segment in Path(motif).parts:
        if any(joker in segment for joker in _JOKERS):
            break
        fixes.append(segment)
    return Path(*fixes) if fixes else Path(".")


def prefixe_anti_collision(
    prefixes_utilises: set[Path],
    sous_dossiers_occupes: set[Path],
    nouvelle_racine: Path,
) -> Path:
    """Préfixe à appliquer aux images d'une racine qu'on vient d'ajouter.

    Le nom du dossier choisi devient toujours le premier niveau de sortie :
    un dossier `A` contenant `B` et `C` produit `output/A/B` et `output/A/C`.

    Deux racines homonymes (`/2026/Site_A` et `/2027/Site_A`) mélangeraient
    alors leurs images dans le même `output/Site_A/` : la seconde reçoit un
    suffixe numérique.

    Args:
        prefixes_utilises: Préfixes déjà attribués à d'autres racines.
        sous_dossiers_occupes: Chemins relatifs déjà produits par d'autres racines.
        nouvelle_racine: Dossier qu'on vient d'ajouter.

    Returns:
        Path(nom de la racine), suffixé `_2`, `_3`… si ce nom est déjà pris —
        soit comme préfixe d'une autre racine, soit comme sous-dossier de
        sortie déjà occupé.
    """
    # Le préfixe est le premier segment de TOUS les chemins de sortie de cette
    # racine. Il doit donc éviter aussi les sous-dossiers déjà occupés, pas
    # seulement les préfixes. `Path('.')` — des fichiers isolés à la racine de
    # sortie — n'a pas de segment et ne bloque donc aucun candidat.
    segments_occupes = {sd.parts[0] for sd in sous_dossiers_occupes if sd.parts}

    # `name` est vide pour une racine de volume ("D:\\", "/") : repli neutre.
    base = nouvelle_racine.name or "dossier"
    candidat = base
    suffixe = 2
    while Path(candidat) in prefixes_utilises or candidat in segments_occupes:
        candidat = f"{base}_{suffixe}"
        suffixe += 1
    return Path(candidat)


def sous_dossier_avec_prefixe(chemin: Path, racine: Path, prefixe: Path) -> Path:
    """Chemin de sortie relatif d'une image, préfixe compris.

    Formule unique partagée par l'ajout initial et par la ré-application d'un
    préfixe recalculé : les deux chemins de code doivent produire exactement le
    même résultat, sans quoi une même image changerait de destination selon la
    route empruntée.

    Une image posée directement dans la racine reçoit le préfixe seul.
    """
    return prefixe / sous_dossier_de(chemin, racine)


def prefixe_pour_racine(
    prefixes_par_racine: Mapping[Path, Path],
    sous_dossiers_occupes: set[Path],
    racine: Path,
) -> Path:
    """Préfixe à attribuer — ou à RÉ-attribuer — à `racine` lors d'un ajout.

    L'ancien préfixe de `racine` est retiré des préfixes déjà pris avant le
    calcul : sans cela une racine se bloquerait elle-même et passerait de
    `Camp` à `Camp_2` à chaque ré-ajout, sans raison.

    Args:
        prefixes_par_racine: État courant — racine ajoutée → préfixe attribué.
        sous_dossiers_occupes: Chemins de sortie relatifs déjà produits par les
            autres racines (préfixe compris).
        racine: Dossier qu'on ajoute ou ré-ajoute.

    Returns:
        Le préfixe à appliquer à toutes les images de `racine` — celles qu'on
        ajoute comme celles déjà présentes. L'appelant doit ré-appliquer le
        préfixe rendu aux images déjà enregistrées de cette racine (voir
        `sous_dossier_avec_prefixe`), sans quoi une racine verrait ses images
        réparties entre deux emplacements.
    """
    prefixes_utilises = {
        prefixe for autre, prefixe in prefixes_par_racine.items() if autre != racine
    }
    return prefixe_anti_collision(
        prefixes_utilises=prefixes_utilises,
        sous_dossiers_occupes=sous_dossiers_occupes,
        nouvelle_racine=racine,
    )
