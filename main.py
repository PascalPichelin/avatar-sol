"""Point d'entrée en ligne de commande : analyse une liste de photos d'avatar.

Usage :
    uv run python main.py ENTREE [ENTREE ...] [options]
    uv run python main.py --help        # liste des paramètres

Chaque ENTREE est une image, un dossier (parcouru avec ses sous-dossiers,
sauf `--no-recursif`) ou un motif glob (`photos/Projet/**/*.jpg`).
Les motifs sont développés par le programme : pas besoin de shell.

Sortie standard : une ligne JSON par image, dans l'ordre où les photos
finissent. Messages de progression et avertissements : sortie d'erreur.
Sortie fichier : <sortie>/<sous_dossier>/<nom_image>_annote.<ext> (image
                 annotée). Le sous-dossier reproduit l'arborescence à partir
                 du dossier donné, nom du dossier compris : le dossier
                 `photos/Projet` écrit sous `Projet/...`.
                 Une image donnée seule écrit directement dans <sortie>.
Sortie CSV     : avec `--csv`, <sortie>/<nom>_YYYYMMDD_HHMMSS.csv (une ligne
                 par image, colonne `dossier` = chemin relatif). <nom> est le
                 dossier traité s'il est seul, sinon le nom de <sortie>.

Deux dossiers homonymes (`a/Site` et `b/Site`) sont séparés comme dans
l'interface graphique : le second est écrit sous `Site_2`. Deux images
seules homonymes s'écraseraient, ce qui est signalé avant de traiter le lot.

Code de sortie : 0 si toutes les images sont analysées, 1 si au moins une
échoue, 2 si les arguments sont invalides ou qu'aucune image n'est trouvée.

Liste détaillée des paramètres et exemples : docs/ligne-de-commande.md.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import asdict, fields
from pathlib import Path

from avatar_sol.arborescence import (
    lister_images,
    prefixe_pour_racine,
    racine_de_motif,
    sous_dossier_avec_prefixe,
)
from avatar_sol.config import Config
from avatar_sol.pipeline import (
    LigneResultat,
    ResultatAnalyse,
    analyser_lot,
    ecrire_csv,
    nb_processus_par_defaut,
)

# Aide de chaque réglage de Config, regroupée par étape du pipeline. Un réglage
# absent d'ici n'aurait pas d'option : un test le vérifie.
AIDE_REGLAGES: dict[str, dict[str, str]] = {
    "Segmentation": {
        "tolerance_teinte_fond": (
            "Écart de teinte toléré autour de la teinte médiane du fond, en "
            "unités OpenCV (1 unité = 2°)."
        ),
        "saturation_min_fond": (
            "Saturation minimale d'un pixel de fond. En dessous, il "
            "n'est jamais classé fond : exclut le plastique blanc."
        ),
        "valeur_min_fond": (
            "Luminosité minimale (canal V) d'un pixel de fond. Exclut "
            "la terre très foncée."
        ),
        "ratio_masque_max_accepte": (
            "Part maximale de l'image couverte par l'avatar segmenté. "
            "Au-delà, photo rejetée : fond non discriminable (blanc, peu saturé)."
        ),
    },
    "Recalage": {
        "iou_min_acceptable": (
            "IoU minimal entre la silhouette du modèle recalé et celle "
            "de la photo. En dessous, photo rejetée."
        ),
        "taille_recalage_px": (
            "(avancé) Plus grand côté, en pixels, des silhouettes réduites "
            "sur lesquelles se fait le recalage."
        ),
    },
    "Verdict": {
        "corriger_ilots_isoles": (
            "Compte comme disparus les îlots intacts entièrement cernés de "
            "fond visible (terre ou débris tombés dans une zone disparue)."
        ),
        "erosion_cellules_px": (
            "Bande retirée au bord de chaque cellule avant mesure, en pixels "
            "du modèle. 0 désactive. En cours de validation."
        ),
        "taux_par_cellule": (
            "Avec une érosion > 0 : taux pris sur le cœur de la cellule si "
            "ses trous touchent la bande, sur la cellule entière sinon. Sans "
            "effet quand l'érosion vaut 0."
        ),
        "largeur_bande_fine_px": (
            "(avancé) Compte comme disparues les bandes intactes plus fines "
            "que cette largeur (px du modèle) qui bordent le fond visible. "
            "0 désactive."
        ),
        "traiter_images_rejetees": (
            "(test) Une image rejetée est quand même mesurée et annotée sous "
            "<nom>_error.<ext>. Le résultat reste un rejet."
        ),
    },
    "Visualisation": {
        "alpha_overlay": (
            "Opacité des couleurs sur l'image annotée (0 = invisible, 1 = opaque)."
        ),
    },
}

# Plage acceptée pour chaque réglage numérique : celle des curseurs de la
# fenêtre Paramètres du GUI (un test vérifie qu'elles restent identiques).
BORNES: dict[str, tuple[float, float]] = {
    "tolerance_teinte_fond": (1, 90),
    "saturation_min_fond": (0, 255),
    "valeur_min_fond": (0, 255),
    "ratio_masque_max_accepte": (0.20, 0.95),
    "iou_min_acceptable": (0.5, 0.99),
    "taille_recalage_px": (128, 1024),
    "erosion_cellules_px": (0, 100),
    "largeur_bande_fine_px": (0, 100),
    "alpha_overlay": (0.0, 1.0),
}


def _type_borne(type_valeur: type, vmin: float, vmax: float | None = None):
    """Conversion d'une option numérique, refusée hors de [vmin, vmax]."""
    def convertir(texte: str):
        try:
            valeur = type_valeur(texte)
        except ValueError:
            attendu = "un entier" if type_valeur is int else "un nombre"
            raise argparse.ArgumentTypeError(f"{attendu} attendu, reçu « {texte} »")
        if valeur < vmin or (vmax is not None and valeur > vmax):
            plage = f"entre {vmin} et {vmax}" if vmax is not None else f"au moins {vmin}"
            raise argparse.ArgumentTypeError(f"{texte} refusé : valeur {plage} attendue")
        return valeur
    return convertir


# Messages d'argparse traduits. argparse les fait passer par sa fonction de
# traduction `argparse._` au moment de les produire : `main` la remplace le
# temps de lire les arguments. Un message absent d'ici reste en anglais.
_TRADUCTIONS_ARGPARSE = {
    "usage: ": "utilisation : ",
    "positional arguments": "arguments",
    "options": "options",
    "%(heading)s:": "%(heading)s :",
    "show this help message and exit": "affiche cette aide et quitte",
    "%(prog)s: error: %(message)s\n": "%(prog)s : erreur : %(message)s\n",
    "argument %(argument_name)s: %(message)s": "argument %(argument_name)s : %(message)s",
    "the following arguments are required: %s": "arguments obligatoires manquants : %s",
    "unrecognized arguments: %s": "arguments non reconnus : %s",
    "expected one argument": "une valeur est attendue",
    "ambiguous option: %(option)s could match %(matches)s":
        "option ambiguë : %(option)s peut désigner %(matches)s",
    "ignored explicit argument %r": "valeur %r ignorée",
}


@contextmanager
def _argparse_en_francais():
    """Le temps du bloc, argparse affiche ses messages en français."""
    origine = argparse._
    argparse._ = lambda message: _TRADUCTIONS_ARGPARSE.get(message, message)
    try:
        yield
    finally:
        argparse._ = origine


def _aide(texte: str, defaut: object, bornes: tuple[float, float] | None = None) -> str:
    """Texte d'aide complété de la plage acceptée et de la valeur par défaut."""
    if isinstance(defaut, bool):
        defaut = "oui" if defaut else "non"
    plage = f" Plage : {bornes[0]} à {bornes[1]}." if bornes else ""
    return f"{texte}{plage} (défaut : {defaut})"


def construire_parseur() -> argparse.ArgumentParser:
    """Parseur des arguments : entrées, sortie, et une option par réglage."""
    parseur = argparse.ArgumentParser(
        prog="main.py",
        description="Mesure la surface biodégradable disparue sur des photos d'avatar.",
    )
    parseur.add_argument(
        "entrees", nargs="+", metavar="ENTREE",
        help="Image, dossier d'images ou motif glob.",
    )
    parseur.add_argument(
        "--sortie", type=Path, default=Path("output"), metavar="DOSSIER",
        help=_aide("Dossier des images annotées (et du CSV).", "output"),
    )
    parseur.add_argument(
        "--recursif", action=argparse.BooleanOptionalAction, default=True,
        help=_aide("Parcourt aussi les sous-dossiers des dossiers donnés.", True),
    )
    parseur.add_argument(
        "--csv", action="store_true",
        help=_aide("Écrit aussi le CSV du lot à la racine de sortie.", False),
    )
    nb_processus = nb_processus_par_defaut()
    parseur.add_argument(
        "--processus", type=_type_borne(int, 1), default=nb_processus, metavar="N",
        help=_aide(
            "Nombre de photos traitées en parallèle. Par défaut, un par cœur "
            "moins un, au plus 8.", nb_processus,
        ),
    )

    defauts = Config()
    for etape, aides in AIDE_REGLAGES.items():
        groupe = parseur.add_argument_group(etape)
        for nom, aide in aides.items():
            defaut = getattr(defauts, nom)
            option = "--" + nom.replace("_", "-")
            if isinstance(defaut, bool):
                groupe.add_argument(
                    option, dest=nom, action=argparse.BooleanOptionalAction,
                    default=defaut, help=_aide(aide, defaut),
                )
            else:
                groupe.add_argument(
                    option, dest=nom, type=_type_borne(type(defaut), *BORNES[nom]),
                    default=defaut, metavar="VALEUR",
                    help=_aide(aide, defaut, BORNES[nom]),
                )
    return parseur


def config_depuis_arguments(args: argparse.Namespace) -> Config:
    """Config construite à partir des options lues."""
    return Config(**{champ.name: getattr(args, champ.name) for champ in fields(Config)})


def collecter_images(entrees: list[str], recursif: bool = True) -> list[tuple[Path, Path]]:
    """Développe les entrées en couples (image, sous-dossier de sortie).

    Une entrée est une image, un dossier ou un motif glob. Chaque dossier,
    comme la partie fixe d'un motif, reçoit son préfixe — son nom, suffixé
    s'il est déjà pris — la première fois qu'il apparaît, selon la même règle
    que l'interface graphique. Une image seule et un motif sans dossier fixe
    (`*.jpg`) écrivent directement à la racine de sortie. Une image vue par
    deux entrées n'est retenue qu'une fois, avec le sous-dossier de la
    première.
    """
    images: list[tuple[Path, Path]] = []
    vus: set[Path] = set()
    prefixes_par_racine: dict[Path, Path] = {}

    def prefixe_de(racine: Path) -> Path:
        if racine not in prefixes_par_racine:
            prefixes_par_racine[racine] = (
                Path(".") if racine == Path(".") else prefixe_pour_racine(
                    prefixes_par_racine=prefixes_par_racine,
                    sous_dossiers_occupes={sd for _, sd in images},
                    racine=racine,
                )
            )
        return prefixes_par_racine[racine]

    for entree in entrees:
        chemin = Path(entree)
        if chemin.is_file():
            trouves = [(chemin, Path("."))]
        elif chemin.is_dir():
            prefixe = prefixe_de(chemin)
            trouves = [
                (p, sous_dossier_avec_prefixe(p, chemin, prefixe))
                for p in lister_images(chemin, recursif)
            ]
        elif racine_de_motif(entree) == chemin:
            # Pas de joker : c'est un chemin, et il n'existe pas.
            print(f"Avertissement : `{entree}` introuvable", file=sys.stderr)
            continue
        else:
            racine = racine_de_motif(entree)
            prefixe = prefixe_de(racine)
            trouves = [
                (p, sous_dossier_avec_prefixe(p, racine, prefixe))
                for p in sorted(Path(".").glob(entree))
                if p.is_file()
            ]
        if not trouves:
            print(f"Avertissement : aucune image pour `{entree}`", file=sys.stderr)
            continue
        for p, sous_dossier in trouves:
            if p not in vus:
                vus.add(p)
                images.append((p, sous_dossier))
    return images


def ligne_json(chemin: Path, sous_dossier: Path, resultat: ResultatAnalyse) -> str:
    """Résultat d'une image en une ligne JSON.

    Champs : `image` (chemin source), `dossier` (sous-dossier de sortie, vide
    à la racine, comme dans le CSV), puis ceux de `ResultatAnalyse`. Les
    chemins utilisent `/`, les valeurs absentes valent null.
    """
    donnees = {
        "image": chemin.as_posix(),
        "dossier": "" if sous_dossier == Path(".") else sous_dossier.as_posix(),
        **asdict(resultat),
    }
    if resultat.chemin_sortie is not None:
        donnees["chemin_sortie"] = resultat.chemin_sortie.as_posix()
    return json.dumps(donnees, ensure_ascii=False)


def _avertir_collisions(images: list[tuple[Path, Path]], sortie: Path) -> None:
    """Signale les images qui écriraient le même fichier annoté.

    Deux images seules homonymes visent le même fichier à la racine de
    sortie. On avertit sans bloquer : seule la dernière écrite subsiste.
    """
    par_sortie: dict[tuple[Path, str], list[Path]] = defaultdict(list)
    for chemin, sous_dossier in images:
        nom = f"{chemin.stem}_annote{chemin.suffix}"
        par_sortie[(sous_dossier, nom)].append(chemin)
    for (sous_dossier, nom), sources in par_sortie.items():
        if len(sources) > 1:
            print(
                f"Avertissement : {len(sources)} images visent "
                f"`{sortie / sous_dossier / nom}` et s'écraseront — "
                + ", ".join(str(s) for s in sources),
                file=sys.stderr,
            )


def main(argv: list[str] | None = None) -> int:
    """Analyse les entrées données en arguments. Renvoie le code de sortie."""
    with _argparse_en_francais():
        args = construire_parseur().parse_args(argv)
    config = config_depuis_arguments(args)
    sortie: Path = args.sortie

    images = collecter_images(args.entrees, args.recursif)
    if not images:
        print("Erreur : aucune image à analyser.", file=sys.stderr)
        return 2
    _avertir_collisions(images, sortie)
    sortie.mkdir(parents=True, exist_ok=True)

    nb_echecs = 0
    par_index: dict[int, ResultatAnalyse] = {}
    # Plusieurs photos à la fois, une par cœur. Les résultats arrivent dans
    # l'ordre où les photos finissent ; le CSV reprend l'ordre des entrées.
    t_debut = time.perf_counter()
    taches = [(chemin, sortie / sous_dossier) for chemin, sous_dossier in images]
    try:
        for i, resultat in analyser_lot(taches, config, nb_processus=args.processus):
            par_index[i] = resultat
            chemin, sous_dossier = images[i]
            print(ligne_json(chemin, sous_dossier, resultat), flush=True)
            if resultat.succes:
                print(
                    f"{chemin} : {resultat.pourcentage_cellules:.1f}% disparu"
                    f"  (IoU={resultat.iou_recalage:.3f})",
                    file=sys.stderr,
                )
            else:
                nb_echecs += 1
                print(f"{chemin} : erreur : {resultat.erreur}", file=sys.stderr)
    finally:
        # Même interrompu (Ctrl-C, erreur inattendue), le CSV garde les
        # photos déjà analysées.
        if args.csv and par_index:
            lignes = [
                LigneResultat(chemin=chemin, resultat=par_index[i], sous_dossier=sous_dossier)
                for i, (chemin, sous_dossier) in enumerate(images)
                if i in par_index
            ]
            print(f"CSV : {ecrire_csv(sortie, lignes)}", file=sys.stderr)

    duree_totale = time.perf_counter() - t_debut
    print(
        f"Bilan : {len(images) - nb_echecs} succès, {nb_echecs} échec(s) — "
        f"temps moyen {1000.0 * duree_totale / len(images):.0f} ms/image "
        f"(total {duree_totale:.1f} s)",
        file=sys.stderr,
    )
    return 0 if nb_echecs == 0 else 1


if __name__ == "__main__":
    # Sous Windows, un flux redirigé (lu par un autre programme) n'est pas en
    # UTF-8 par défaut : les chemins accentués arriveraient abîmés.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
