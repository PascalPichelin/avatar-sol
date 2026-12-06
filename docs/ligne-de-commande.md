# Ligne de commande

`main.py` analyse une liste de photos d'avatar et rend, pour chacune, le
pourcentage de surface biodégradable disparue et une image annotée. Il est
fait pour être lancé par un autre programme : une ligne JSON par image sur
la sortie standard, les messages humains sur la sortie d'erreur.

`uv run python main.py --help` affiche la même liste de paramètres, avec
leurs plages et leurs valeurs par défaut.

## Installation

Python 3.13 et les dépendances du projet :

```bash
uv sync
```

Le calcul n'a besoin que de `numpy` et `opencv-python`. `customtkinter` et
`pillow` ne servent qu'à l'interface graphique `gui.py`.

Le modèle de l'avatar est lu dans `avatar_modele/Forme_avatar.png`, à côté
du dossier `avatar_sol/` : les deux doivent rester ensemble.

## Appel

```
python main.py ENTREE [ENTREE ...] [options]
```

Chaque `ENTREE` est :

- une **image** : son image annotée est écrite directement dans le dossier
  de sortie ;
- un **dossier** : ses images (`.jpg`, `.jpeg`, `.png`, `.bmp`, `.tif`,
  `.tiff`) sont traitées, sous-dossiers compris sauf avec `--no-recursif`.
  Les images annotées reproduisent l'arborescence sous le nom du dossier :
  `photos/Site_A/T1/img.jpg` donne `<sortie>/Site_A/T1/img_annote.jpg` ;
- un **motif glob** relatif (`photos/**/*.jpg`), développé par le programme.

On peut mélanger images et dossiers dans une même commande. Les chemins
absolus sont acceptés pour les images et les dossiers. Lancé depuis
Node.js avec un tableau d'arguments, aucun shell n'intervient : les espaces
et accents des chemins passent tels quels.

| Option | Défaut | Effet |
|---|---|---|
| `--sortie DOSSIER` | `output` | Dossier des images annotées (et du CSV) |
| `--recursif` / `--no-recursif` | récursif | Parcours des sous-dossiers des dossiers donnés |
| `--csv` | non | Écrit aussi un CSV du lot à la racine de sortie |
| `--processus N` | cœurs − 1, au plus 8 | Nombre de photos traitées en parallèle |

### Codes de sortie

| Code | Signification |
|---|---|
| 0 | Toutes les images ont été analysées |
| 1 | Au moins une image a échoué (le détail est dans son JSON) |
| 2 | Arguments invalides (option inconnue, valeur manquante ou hors plage), ou aucune image trouvée. Le motif est écrit en français sur la sortie d'erreur |

## Résultat : une ligne JSON par image

Les lignes arrivent dans l'ordre où les photos finissent, pas dans l'ordre
des arguments ; le champ `image` permet de les rattacher. Chaque ligne est
écrite dès que sa photo est terminée.

```json
{"image": "photos/Site_A/T1/img.jpg", "dossier": "Site_A/T1", "succes": true,
 "chemin_sortie": "output/Site_A/T1/img_annote.jpg", "pourcentage_cellules": 8.627,
 "erreur": null, "iou_recalage": 0.9793, "rotation_deg": -0.815, "echelle": 0.4974,
 "ratio_aire": 0.9984, "occupation_silhouette": 0.1937, "teinte_fond_deg": 178.0,
 "saturation_fond": 160.0, "valeur_fond": 167.0, "seuil_sat_auto": 89,
 "seuil_segmentation": 92, "nb_pixels_cellules": 1323623,
 "nb_pixels_squelette": 739404, "nb_pixels_fond_visible": 114189,
 "largeur_px": 2580, "hauteur_px": 4128}
```

Exemple tiré d'une vraie photo, mis sur plusieurs lignes et arrondi pour la
lecture. En sortie, c'est une seule ligne et les nombres ne sont pas
arrondis.

| Champ | Sens |
|---|---|
| `image` | Chemin de la photo, tel que donné, séparateurs `/` |
| `dossier` | Sous-dossier de sortie, vide pour une image donnée seule |
| `succes` | `true` si la photo a été mesurée |
| `chemin_sortie` | Image annotée écrite, `null` si aucune |
| `pourcentage_cellules` | **Résultat** : % de surface biodégradable disparue |
| `erreur` | Motif du rejet ou de l'erreur, `null` en cas de succès |
| `iou_recalage` | Qualité du calage du modèle sur la photo (0–1) |
| `rotation_deg`, `echelle` | Rotation et échelle du modèle calé |
| `ratio_aire` | Aire de l'avatar photo / aire du modèle calé |
| `occupation_silhouette` | Part de l'image couverte par le modèle calé (0–1) |
| `teinte_fond_deg`, `saturation_fond`, `valeur_fond` | Couleur médiane mesurée du fond |
| `seuil_sat_auto` | Seuil de saturation calculé pour reconnaître le fond |
| `seuil_segmentation` | Seuil utilisé pour séparer l'avatar du fond |
| `nb_pixels_cellules` | Surface mesurée (cellules biodégradables), en pixels |
| `nb_pixels_fond_visible` | Partie disparue de cette surface, en pixels |
| `nb_pixels_squelette` | Surface du squelette plastique, en pixels |
| `largeur_px`, `hauteur_px` | Dimensions de la photo |

En cas d'échec, `pourcentage_cellules` vaut `null` et les champs remplis
dépendent de l'étape qui a échoué :

- **segmentation** (fond non reconnu) : dimensions et `seuil_segmentation` ;
- **recalage** (IoU trop bas) : en plus, les champs du calage ;
- **erreur de lecture** ou imprévue : `erreur` seulement.

L'image annotée met côte à côte deux panneaux. À gauche, le calage : le
contour du modèle en magenta, les cellules en cyan. À droite, le résultat :
les zones disparues en rouge, les intactes en vert, avec le pourcentage
inscrit en haut.

## Paramètres d'analyse

Ce sont les réglages de la fenêtre Paramètres de `gui.py`, sous le même
nom. La colonne Plage reprend les bornes des curseurs de cette fenêtre :
une valeur en dehors est refusée (code 2). Les paramètres marqués *avancé*
servent à la calibration et n'ont pas à être exposés aux utilisateurs.

Un booléen se règle par une paire d'options : `--corriger-ilots-isoles` ou
`--no-corriger-ilots-isoles`.

### Segmentation (séparer l'avatar du fond)

| Option | Défaut | Plage | Effet |
|---|---|---|---|
| `--tolerance-teinte-fond` | 20 | 1–90 | Écart de teinte toléré autour de la couleur du fond (1 unité = 2°) |
| `--saturation-min-fond` | 30 | 0–255 | Saturation minimale d'un pixel de fond ; exclut le plastique blanc |
| `--valeur-min-fond` | 20 | 0–255 | Luminosité minimale d'un pixel de fond ; exclut la terre très foncée |
| `--ratio-masque-max-accepte` | 0.55 | 0.20–0.95 | Part maximale de l'image couverte par l'avatar ; au-delà, photo rejetée (fond blanc ou peu saturé) |

### Recalage (poser le modèle sur la photo)

| Option | Défaut | Plage | Effet |
|---|---|---|---|
| `--iou-min-acceptable` | 0.93 | 0.50–0.99 | Calage minimal accepté ; en dessous, photo rejetée |
| `--taille-recalage-px` | 512 | 128–1024 | *Avancé.* Taille des images réduites utilisées pour le calage |

### Verdict (mesurer la disparition)

| Option | Défaut | Plage | Effet |
|---|---|---|---|
| `--corriger-ilots-isoles` | oui | oui/non | Compte comme disparus les îlots de terre ou de débris entièrement entourés de fond visible |
| `--erosion-cellules-px` | 0 | 0–100 | Bande retirée au bord des cellules avant mesure (px du modèle). En cours de validation, désactivée par défaut |
| `--taux-par-cellule` | oui | oui/non | Complète l'érosion ; sans effet quand elle vaut 0 |
| `--largeur-bande-fine-px` | 0 | 0–100 | *Avancé.* Correction expérimentale le long des nervures, désactivée |
| `--traiter-images-rejetees` | non | oui/non | *Test.* Annote quand même une photo rejetée, sous `<nom>_error.<ext>` |

### Visualisation

| Option | Défaut | Plage | Effet |
|---|---|---|---|
| `--alpha-overlay` | 0.70 | 0–1 | Opacité du rouge et du vert sur l'image annotée |

## Temps de traitement

Mesuré sur un PC de bureau, photos de téléphone de 3,5 à 11 Mpx :

- une commande pour **une** photo : 2,7 s, dont environ 1 s de démarrage
  (chargement de Python, d'OpenCV et du modèle) ;
- une commande pour **12** photos : 8,5 s au total, soit 0,7 s par photo.

Le démarrage se paie à chaque commande : mieux vaut passer toutes les photos
d'un envoi dans une seule commande. Une érosion supérieure à 0 ajoute
environ 0,5 s au démarrage.

## Exemples

Pour essayer : les trois photos du dépôt, dont les résultats attendus
(images annotées, `resultats.jsonl`, CSV) sont déjà dans `exemples/resultats/`.

```bash
python main.py exemples/photos --sortie essai --csv
```

Une image, réglages par défaut :

```bash
python main.py "photos/Site A/img_001.jpg" --sortie resultats
```

Plusieurs images et un dossier, sans ses sous-dossiers :

```bash
python main.py photos/img_001.jpg photos/img_002.jpg photos/Site_B --no-recursif --sortie resultats
```

Un dossier avec des seuils plus tolérants pour des photos difficiles :

```bash
python main.py photos/Site_A --iou-min-acceptable 0.90 --tolerance-teinte-fond 30
```

Usage local, avec le CSV du lot :

```bash
python main.py photos/Site_A --csv
```

Depuis Node.js, en lisant les résultats au fil de l'eau :

```js
const { spawn } = require("node:child_process");
const readline = require("node:readline");

const proc = spawn("python", ["main.py", ...images, "--sortie", dossierSortie], {
  cwd: dossierProjetPython,
});
readline.createInterface({ input: proc.stdout }).on("line", (ligne) => {
  const resultat = JSON.parse(ligne);
  // resultat.succes, resultat.pourcentage_cellules, resultat.chemin_sortie…
});
proc.stderr.on("data", (texte) => console.log(texte.toString()));
proc.on("close", (code) => {
  // 0 : tout analysé, 1 : au moins un échec, 2 : rien à traiter
});
```

Si le projet est installé avec `uv`, l'exécutable Python est
`.venv/Scripts/python.exe` sous Windows et `.venv/bin/python` sous Linux.
