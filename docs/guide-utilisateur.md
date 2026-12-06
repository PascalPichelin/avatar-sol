# Guide utilisateur — Détection des cellules biodégradables disparues

## 1. Vue d'ensemble

Ce programme prend en entrée une ou plusieurs photos d'avatars de feuille
posés sur un fond uni, et mesure pour chaque photo la fraction de la zone
biodégradable disparue. Il écrit en sortie un pourcentage par image, un
CSV récapitulatif, et une image composite à deux panneaux qui illustre la
détection.

Pipeline complet :

```
photo --> A. Segmentation avatar
                            |
PNG modele --> B. Chargement modele
                            |
              C. Recalage modele -> photo (similitude)
                            |
              D. Fond visible par teinte    E. Zone mesurée (cellules)
                            |                      |
              F. Verdict cellulaire  <-------------+
              (% disparu)
                            |
              G. Visualisation composite --> PNG annote
```

- **A. Segmentation** isole l'avatar du fond par seuillage automatique
  (Otsu) sur la saturation HSV.
- **B. Chargement modèle** lit le PNG de référence à trois couleurs (fond
  noir, squelette blanc, cellules vertes) pour en extraire la silhouette
  pleine et la liste des cellules.
- **C. Recalage** calcule la similitude (rotation, échelle, translation)
  qui amène le modèle sur la photo : initialisation par moments / PCA
  puis raffinage par ECC en mode `MOTION_EUCLIDEAN` avec recherche de
  l'échelle. Le modèle n'est jamais déformé.
- **D. Fond visible** classifie pixel par pixel ceux où la couleur du
  fond est visible, par calibration de teinte HSV + filtre de saturation.
- **E. Zone mesurée** : les cellules vertes du PNG modèle, dont les
  nervures sont dessinées à la largeur réelle. Une érosion réglable
  (désactivée par défaut) écarte la bande claire qui borde les nervures
  sur les photos.
- **F. Verdict cellulaire** : projette les cellules du modèle dans la
  photo et calcule, cellule par cellule, la fraction de pixels « fond
  visible ». C'est le seul verdict rendu par le pipeline.
- **G. Visualisation** produit un PNG composite de deux panneaux côte à
  côte : contrôle visuel du recalage, et verdict cellulaire.

Schéma des étapes et liste complète des constantes réglables, classées par
impact : [organigramme_traitement.md](../organigramme_traitement.md).

## 2. Installation et utilisation

Prérequis : Python 3.13 et [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run python main.py exemples/photos --csv
```

Les photos à traiter sont passées en arguments : images, dossiers ou motifs
glob. Chaque réglage de la fenêtre Paramètres a son option
(`--erosion-cellules-px 50`, `--no-corriger-ilots-isoles`…). Liste
complète, format de sortie et exemples :
[ligne-de-commande.md](ligne-de-commande.md), ou `uv run python main.py --help`.

La sortie standard reçoit une ligne JSON par image, pour un programme
appelant. La progression s'affiche sur la sortie d'erreur :

```
exemples\photos\Forme_bio_pleine.jpg : 0.0% disparu  (IoU=0.988)
exemples\photos\Test1.jpg : 39.7% disparu  (IoU=0.967)
exemples\photos\Test2.jpg : 29.5% disparu  (IoU=0.989)
CSV : exemples\resultats\photos_20261206_174814.csv
Bilan : 3 succès, 0 échec(s) — temps moyen 1026 ms/image (total 3.1 s)
```

Sortie de `main.py exemples/photos --sortie exemples/resultats --csv` : les
images annotées, le CSV et les lignes JSON de cet exemple sont dans
`exemples/resultats/`.

L'IoU rapporté est celui du recalage : en dessous de `IOU_MIN_ACCEPTABLE`,
l'image est comptée en échec plutôt que de produire un verdict sur un
modèle mal posé. Le CSV n'est écrit qu'avec `--csv`.

L'image annotée est écrite dans `output/<dossier>/<nom_image>_annote.<ext>`
(voir ci-dessous pour `<dossier>`), en conservant l'extension de la photo
d'origine. Voir section 9 pour le
détail de ses deux panneaux.

### Sous-dossiers et structure de sortie

Un dossier passé en argument est parcouru avec ses sous-dossiers
(`--no-recursif` : premier niveau seulement), et son nom devient le premier
niveau de sortie, comme la racine d'un motif. Un motif glob peut descendre
dans une arborescence (`photos/Projet/**/*.jpg`). L'arborescence d'entrée
est reproduite sous le dossier de sortie, en conservant le dossier de
départ : un dossier `photos/Projet/` contenant `Site_A/Parcelle_1/photo.jpg`
produit `output/Projet/Site_A/Parcelle_1/photo_annote.jpg`. Le dossier de
départ (la racine) est la partie fixe du motif, avant le premier joker
(`*`, `?`, `[`) : pour `photos/Projet/**/*.jpg`, c'est `photos/Projet`,
dont seul le nom `Projet` est repris. Un motif à plat comme
`photos/Essai/*` écrit dans `output/Essai/`. Un chemin littéral
(`photos/photo.jpg`) ou un motif sans dossier fixe (`*.jpg`) écrit
directement dans `output/`.

Deux racines de même nom (`2026/Site_A/**/*.jpg` et `2027/Site_A/**/*.jpg`)
écriraient dans le même `output/Site_A/`, et les homonymes s'y
écraseraient : la seconde reçoit un suffixe numérique, `output/Site_A_2/`.

Les photos sont traitées plusieurs à la fois, dans des processus séparés
(jusqu'à 8, un par cœur moins un ; `pipeline.analyser_lot`). Les résultats
s'affichent dans l'ordre où les photos finissent, mais le CSV garde l'ordre
des motifs. Sur 43 photos : 55,8 s en séquentiel, 21,8 s à 8 processus.

Le CSV, lui, reste unique à la racine de `output/` même quand les images
proviennent de plusieurs sous-dossiers : une colonne `dossier`, en
première position, porte le chemin relatif (séparateurs `/`, par exemple
`Projet/Site_A/Parcelle_1`) et reste vide pour une image écrite à
la racine.

Le CSV est nommé `<nom>_AAAAMMJJ_HHMMSS.csv`. Quand toutes les images
viennent d'un seul dossier, `<nom>` est le nom de ce dossier
(`Projet_test_20260926_143012.csv`). Sinon (plusieurs dossiers, ou des
images ajoutées une par une), c'est le nom du dossier de sortie
(`output_20260926_143012.csv`). La règle est la même dans l'interface
graphique.

### Interface graphique

Une interface graphique (`uv run python gui.py`) permet de choisir les
photos et de régler les paramètres en voyant leur effet.

Le bouton « 📁 Dossier » ajoute les images d'un dossier ; la case à
cocher « Sous-dossiers » à sa droite contrôle la profondeur de l'ajout :
cochée (par défaut), l'ajout descend dans toute l'arborescence ;
décochée, seules les images posées directement dans le dossier sont
prises.
Les images ajoutées une par une via « + Images » forment un groupe
« (fichiers isolés) », toujours affiché en premier dans la liste.

La liste des photos est groupée par dossier d'origine : chaque groupe a
un en-tête affichant le chemin relatif, le nombre d'images, et des
compteurs `✓`/`✗` qui s'incrémentent
pendant le traitement. Le chevron `▼`/`▶` replie ou déplie le groupe ;
cliquer sur le nom de l'en-tête sélectionne ou désélectionne tout le
groupe d'un coup.

« ▶ Traiter tout » traite plusieurs photos à la fois, comme la ligne de
commande : le sablier `⏳` apparaît sur toutes les photos en cours. Pendant
le traitement, le bouton devient « Annuler » : les photos déjà lancées se
terminent, les suivantes restent en attente.

Comme en ligne de commande, l'interface conserve le dossier choisi dans
la sortie : ajouter un dossier `A` contenant les
sous-dossiers `B` et `C` produit `output/A/B/` et `output/A/C/` (les
images posées directement dans `A` vont dans `output/A/`). La colonne
`dossier` du CSV porte ce même chemin (`A/B`). Les images ajoutées une
par une via « + Images » sont écrites directement dans `output/`.

Deux dossiers ajoutés séparément et portant le même nom sont séparés par
un suffixe numérique, selon la même règle : `output/Site_A/` et
`output/Site_A_2/`.

Le suffixe est recalculé à chaque ajout, et les images déjà listées
d'un dossier suivent un éventuel déplacement. Celles qui avaient déjà été traitées
repassent alors en attente, leur image annotée ayant été écrite à
l'ancien emplacement — il suffit de relancer le traitement pour la
réécrire au bon endroit. Le fichier déjà écrit n'est pas supprimé.

La case « Corriger les îlots isolés (terre, débris) », en bas de la
fenêtre à côté de « ⚙ Paramètres », active la correction décrite en
section 8 ; elle est cochée par défaut. Elle est aussi présente dans la
fenêtre Paramètres, où le
bouton « ▶ Test » permet de comparer le résultat case cochée et décochée
sur une même photo.

**Mode test : « Traiter aussi les images rejetées (test) ».** Cette case,
sous la précédente (et aussi dans Paramètres), est décochée par défaut.
Cochée, une photo rejetée (masque trop grand, IoU sous le seuil) est
quand même mesurée et annotée, sous le nom `<nom>_error.<ext>`, pour voir
pourquoi elle a été rejetée. Son résultat reste un rejet : statut `✗`, et
ligne CSV identique à celle qu'on obtiendrait case décochée (`succes`
à 0, message d'erreur, pourcentage vide). Seul un recalage impossible
(masque vide) ne produit toujours pas d'image.

Une photo rejetée s'ouvre dans la visionneuse (le motif du rejet est
affiché en bas) et donne accès à Paramètres, pour essayer d'autres
réglages avec « ▶ Test ». Sans image `_error`, l'aperçu montre la photo
d'origine. Un test encore rejeté affiche son image `_error` et son motif
dans le titre de la fenêtre ; « Finaliser » n'est possible qu'avec des
réglages qui font accepter la photo, qui passe alors en `✓`.

En ligne de commande, seuls les fichiers écrits directement dans
`output/` (chemins littéraux, motifs sans dossier fixe) peuvent encore
entrer en collision. Une collision y est signalée sur la sortie d'erreur
avant le traitement, en nommant les images concernées ; le lot est
traité malgré tout, et seule la dernière image écrite subsiste.

## 3. Étape A — Segmentation avatar / fond

### Ce que fait l'étape

On sépare l'avatar du fond pour ne plus dépendre de la couleur du
support. On ne cherche pas à reconnaître la forme de la feuille, juste à
construire un masque binaire qui vaut 255 sur l'avatar et 0 ailleurs.

Le canal *saturation* (S de HSV) est le discriminant naturel : le fond
choisi est saturé (bleu ou vert franc), l'avatar est désaturé (plastique
blanc translucide et terre brunâtre, tous deux peu saturés). C'est plus
stable que la luminance, qui varie avec l'éclairage, et plus simple que
de borner explicitement trois canaux RVB.

### Fonctions OpenCV principales

- `cv2.cvtColor(img, cv2.COLOR_BGR2HSV)` — convertit l'image BGR en HSV.
- `cv2.threshold(saturation, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)`
  — binarise. `THRESH_OTSU` choisit automatiquement le seuil qui sépare
  au mieux les deux modes (avatar faible-S vs fond fort-S).
  `THRESH_BINARY_INV` met 255 sur les faibles saturations, donc sur
  l'avatar.
- `cv2.morphologyEx(masque, cv2.MORPH_OPEN, noyau)` — érosion puis
  dilatation. Supprime les petits pixels isolés. Noyau elliptique 3×3,
  minimal pour ne pas attaquer d'éventuelles nervures fines.
- `cv2.connectedComponentsWithStats(masque, connectivity=8)` — segmente
  en composantes connexes. Sert ici à ne garder que la plus grosse
  composante centrale (élimine d'éventuels artefacts en périphérie).

**On ne bouche pas les trous** à cette étape : pour un avatar dégradé
on veut garder le treillis ajouré comme signal pour les étapes suivantes.
Le bouchage en silhouette pleine est local à l'étape de recalage.

### Alternatives possibles

- `cv2.adaptiveThreshold` — seuil local. Plus puissant face à un gradient
  d'éclairage marqué, mais bruyant sur les grandes zones uniformes.
  Non retenu : ici le fond est globalement uniforme.
- `cv2.inRange(hsv, bas, haut)` avec bornes HSV fixes — nécessite de
  recalibrer pour chaque variation de fond ou d'éclairage. Otsu adapte
  automatiquement.

## 4. Étape B — Chargement du modèle PNG

### Ce que fait l'étape

On lit une fois pour toutes le PNG modèle (`avatar_modele/Forme_avatar.png`) et on
en extrait trois objets :

- la **silhouette complète** de l'avatar (squelette blanc + cellules
  vertes, fusionnés en un seul masque). C'est l'ancre géométrique du
  recalage.
- la **liste des cellules**, définie comme `silhouette − plastique` :
  une composante connexe = une cellule à surveiller.
- le **ratio bio/silhouette** (`aire bio / aire silhouette`), constante
  scalaire du PNG qui sert au verdict silhouette.

Les cellules sont **auto-dérivées** : pas de classification du vert
indépendante du blanc. Cela garantit que `cellules ∪ plastique =
silhouette` exactement, et donc que chaque pixel de l'avatar appartient
à une catégorie sans recouvrement.

### Fonctions OpenCV principales

- `cv2.imread(chemin, cv2.IMREAD_COLOR)` — lit l'image en BGR.
- `cv2.cvtColor(img, cv2.COLOR_BGR2HSV)` — pour borner le vert sans
  dépendre de la luminance.
- `cv2.inRange(image_hsv, bas, haut)` — extrait les pixels verts du PNG.
  Comme on contrôle le PNG, les bornes HSV peuvent être larges
  (`[35, 80, 50]` à `[90, 255, 255]`).
- `cv2.bitwise_and`, `cv2.bitwise_or`, `cv2.bitwise_not` — combinaisons
  ensemblistes des masques (silhouette = blanc ∪ vert ; cellules =
  silhouette ∩ ¬blanc).
- `cv2.morphologyEx(silhouette, cv2.MORPH_CLOSE, noyau)` — léger
  bouchage des micro-trous au bord de la silhouette modèle.
- `cv2.connectedComponentsWithStats` — décompose la zone biodégradable
  en cellules individuelles.

### Alternatives possibles

- `cv2.findContours` — donne directement les contours (listes de
  points) plutôt que des masques. Pratique pour dessiner, mais on a
  besoin des masques pour les étapes de projection et de verdict.

## 5. Étape C — Recalage modèle → photo

### Ce que fait l'étape

On connaît la géométrie exacte de l'avatar (le PNG modèle). On cherche
la transformation qui amène ce modèle pile sur l'avatar de la photo :
rotation, échelle (modèle synthétique vs feuille réelle), translation.
Cette transformation est une **similitude** (4 degrés de liberté) : le
modèle garde sa forme.

Trois sous-étapes :

1. **Initialisation par moments** : centroïdes (position), axe principal
   d'inertie (orientation), racine carrée du rapport des aires
   (échelle). Donne une similitude 4 DDL grossière.
2. **Levée d'ambiguïté ±180°** : l'axe principal d'un masque ne
   distingue pas pointe-haut de pointe-bas. On teste les deux
   orientations et on garde celle qui maximise l'IoU des silhouettes
   superposées.
3. **Raffinage de la similitude**. ECC (`cv2.findTransformECC`)
   maximise la corrélation entre source warpée et cible ; il n'a pas de
   mode similitude. Pour une échelle donnée, le modèle est mis à
   l'échelle de la photo et `MOTION_EUCLIDEAN` ajuste rotation et
   translation. L'échelle est cherchée autour de celle des moments
   (grille ±10 %, puis demi-pas), avec un critère ECC léger ; un dernier
   ECC au critère complet (500 itérations au plus, arrêt sous 1e-6) polit
   la meilleure. Le modèle est d'abord tourné de l'angle trouvé aux étapes
   1-2, et l'ECC n'affine que l'écart restant : `MOTION_EUCLIDEAN` relit
   l'angle par son sinus et replie toute rotation de départ au-delà de
   ±90°. Avant octobre 2026, une photo pointe en bas était ainsi rejetée
   (IoU 0). Le point de départ reste candidat : l'ECC ne peut pas dégrader
   un calage initial meilleur que son résultat.

**Pourquoi pas une homographie.** Jusqu'en septembre 2026, le raffinage
était une homographie (8 degrés de liberté), choisie pour absorber un
léger décalage des attaches entre PNG et avatar réel. Sur les photos où
la segmentation ne capte pas le contour en plastique translucide
(`tests/images/deformation`), l'homographie cisaillait le modèle
pour épouser la silhouette tronquée, avec un IoU assez bon (0,86–0,94)
pour passer le seuil : le pourcentage portait sur un calage faux, sans
alerte. La similitude ne peut pas épouser une silhouette tronquée :
l'IoU chute (0,80–0,92) et la photo est rejetée. Sur les photos
correctement segmentées, l'IoU ne perd que quelques millièmes et le
pourcentage varie de moins de 2 points.

Performance : le recalage est fait sur des copies downsamplées à 512 px
de côté. La matrice est ensuite reprojetée dans le repère d'origine en
encadrant par les changements d'échelle de chaque côté
(`M_orig = S_modele × M_down × S_photo^-1`). `S` tient compte du
demi-pixel de `cv2.resize`, qui aligne les centres de pixels
(x_orig = k·x_down + (k − 1)/2) : sans lui, l'erreur de translation se
compensait à 0° mais s'additionnait à 180°.

Les colonnes `rotation_deg` et `echelle` du CSV donnent la similitude
finale retenue, dans le repère des images d'origine ; `rotation_deg` est
comprise entre -180° et 180°. Avant octobre 2026, elles donnaient
l'estimation initiale par moments, mesurée entre silhouettes réduites à
512 px : l'ancienne `echelle` valait l'actuelle multipliée par
k_modele / k_photo (environ 0,85 pour une photo de 4128 px de côté). Ne pas
comparer directement des CSV des deux époques.

**Contrôle qualité** : si l'IoU final entre modèle warpé et silhouette
photo est inférieur à `IOU_MIN_ACCEPTABLE` (0,93), l'analyse s'arrête
avec une erreur « Recalage échoué » plutôt que de continuer avec un
alignement hasardeux. L'image est alors comptée comme échec dans le
bilan. Seuil mesuré sur 44 photos : calages corrects 0,948–0,993,
silhouettes tronquées 0,797–0,923.

### Fonctions OpenCV principales

- `cv2.moments(masque, binaryImage=True)` — moments d'inertie. Donne
  centroïde, aire, et axe principal via les moments centraux normalisés.
- `cv2.morphologyEx(masque, cv2.MORPH_CLOSE, ...)` + `cv2.floodFill` —
  combinaison qui produit une silhouette pleine à partir d'un masque
  ajouré. `floodFill` part du coin (0,0) ; tout ce qui n'a pas été
  atteint depuis le bord est de l'intérieur, donc à remplir.
  Particularité d'API : le buffer passé à `floodFill` doit être 2 pixels
  plus grand que l'image.
- `cv2.resize(img, taille, interpolation=cv2.INTER_AREA)` — réduit pour
  le downsample. `INTER_AREA` est plus propre que `INTER_LINEAR` pour
  un masque binaire.
- `cv2.warpAffine(img, M, taille, flags)` — applique une similitude 2×3
  pour les tests d'orientation. `INTER_NEAREST` + `WARP_INVERSE_MAP`
  car la convention interne est inverse-map (cohérent avec ECC).
- `cv2.findTransformECC(template, input, warp, motion_type, criteria, ...)`
  — affine la matrice par maximisation du *Enhanced Correlation
  Coefficient*. En `MOTION_EUCLIDEAN`, renvoie une matrice 2×3
  (rotation + translation) en convention inverse-map.
- `cv2.warpPerspective(img, M, taille, flags)` — applique une matrice
  3×3 (ici une similitude). En convention forward (par défaut) : `M`
  envoie source vers destination.

### Convention publique

`recaler_modele` retourne une **similitude sous forme de matrice 3×3
forward** (modèle → photo). Les modules en aval (verdict, visualisation) l'utilisent
directement avec `cv2.warpPerspective` en flags par défaut, ce qui évite
les pièges de convention.

### Alternatives possibles

- **Feature matching (ORB / SIFT) + RANSAC** — robuste à l'occlusion
  partielle, mais demande des textures riches. Notre avatar a peu de
  texture (juste le squelette).
- **Distance de Chamfer via `cv2.distanceTransform`** — alternative à
  ECC, parfois plus robuste sur silhouettes très bruitées, mais plus
  lente.
- **`MOTION_HOMOGRAPHY`** (8 DDL) — utilisé jusqu'en septembre 2026,
  abandonné : il déforme le modèle sur les silhouettes tronquées (voir
  ci-dessus).

## 6. Étape D — Fond visible par teinte

### Ce que fait l'étape

C'est le détecteur de fond sur lequel repose le verdict. On classifie
pixel par pixel ceux où la couleur du fond est visible, en calibrant
automatiquement la teinte de référence sur chaque photo.

Principe en deux temps :

1. **Calibration** : à partir des pixels que la segmentation d'Otsu a
   déjà classés fond (`masque_avatar == 0`), on calcule la **médiane
   circulaire** des teintes H. Médiane circulaire car la teinte vit sur
   un cercle ; on passe par les angles avant de moyenner.
2. **Classification** : un pixel est « fond visible » s'il vérifie
   simultanément :
   - distance angulaire à la teinte de référence < `TOLERANCE_TEINTE_FOND`
     (20 unités OpenCV ≈ 40°) ;
   - saturation S supérieure à un seuil calculé pour chaque photo : le 10e
     percentile de la saturation du fond, moins 20, sans descendre sous
     `SATURATION_MIN_FOND` (30) ;
   - luminosité V > `VALEUR_MIN_FOND` (20), qui écarte la terre très foncée.

Le filtre saturation rejette le plastique blanc (très désaturé) même
quand sa teinte résiduelle dérive vers celle du fond.

### Pourquoi pas Otsu seul

Le seuillage par Otsu sur la saturation (étape A) ne suffit pas :

- il rate les pixels de fond désaturés (ombres profondes, reflets) ;
- il attrape à tort les petites crevasses sombres mais saturées dans la
  terre (couleur marron foncée, saturation haute).

Le filtre par teinte rejette les faux positifs marron (teinte éloignée
du bleu/vert du fond). Le seuil saturation rejette le plastique blanc.

### Pourquoi pas Lab

Un détecteur en Lab (distance dans le plan a*/b*) a été prototypé :
il gagnerait théoriquement sur les ombres profondes en s'affranchissant
de l'effondrement de la saturation HSV. En pratique, sur le jeu de test :

- sans filtre chroma, il explose en faux positifs sur les fonds peu
  saturés (vert) à cause du plastique translucide qui dérive vers la
  référence ;
- avec filtre chroma (équivalent Lab du `S > 80`), il devient
  essentiellement équivalent à HSV, sans gain net.

### Fonctions OpenCV / numpy principales

- `cv2.cvtColor(img, cv2.COLOR_BGR2HSV)`.
- `np.cos`, `np.sin`, `np.arctan2`, `np.median` — pour la médiane
  circulaire.
- `np.arccos(np.clip(cos_diff, -1, 1))` — distance angulaire dans
  `[0, π]`, indépendante du signe du delta.

## 7. Étape E — Zone mesurée (cellules du modèle)

La zone mesurée est exactement celle des cellules vertes du PNG modèle
(`avatar_modele/Forme_avatar.png`), projetées dans la photo. Pour que ces
cellules ne débordent pas sur le plastique réel, les nervures et le
contour du PNG doivent avoir **la largeur réelle** : un débord serait du
plastique blanc compté « intact », et un avatar dont toute la bio a
disparu plafonnerait sous 100 %.

Le modèle actuel est le fichier fourni par le fabricant des avatars.
Pourtant, un avatar sans bio (`tests/images/Forme_bio_vide.png`)
lit 84,5 % au lieu de 100 % : sur la photo, une bande claire borde les
nervures à l'intérieur des cellules (paroi du squelette transparent vue de
biais) et compte « intact ». Ce qui est vert dans le PNG (fond noir,
squelette blanc, cellules vert pur) est ce qui est mesuré.

**Érosion des cellules.** `EROSION_CELLULES_PX` (curseur « Érosion
cellules » de la fenêtre Paramètres, section Verdict) retire une bande de
cette largeur au bord de chaque cellule, en pixels du PNG, qui fait 5 396 px
de haut (`modele.eroder_cellules`). Appliquée dans le repère du modèle, elle
suit l'échelle de la photo. Elle vaut 0 par défaut depuis le 2026-12-06, en
attendant d'être validée sur des avatars réels ; le réglage qui donne le
meilleur écart sur les avatars papier est 70 px (≈ 1,3 % de la hauteur). À
50 px, l'avatar sans bio passe de 84,5 % à 97,9 %, et l'avatar
plein reste à 0 %.

**Taux par cellule.** `TAUX_PAR_CELLULE` (case « Taux par cellule », même
section, activée par défaut) complète l'érosion. Si les trous d'une cellule
restent à l'intérieur de son cœur, la bande est encore intacte : le taux est
mesuré sur la cellule entière. Si un trou atteint le bord du cœur, le taux
est celui du cœur. Chaque cellule pèse sa surface entière
(`verdict.verdict_par_cellule`). Sans cette case, un trou au milieu d'une
cellule est surestimé, parce que le taux du cœur est appliqué à toute la
cellule. Sur les avatars papier à taux connu (70 photos), l'écart moyen avec le taux réel est de 1,5 point avec ce
réglage, contre 2,0 avec l'érosion seule à 50 px. La largeur reste à
confirmer sur des avatars réels. Méthode, résultats et limites :
[methode-erosion-cellules.md](methode-erosion-cellules.md).

**Bandes fines.** `LARGEUR_BANDE_FINE_PX` (curseur « Bandes fines »,
même section) vise la même bande que l'érosion, autrement. Quand une
cellule a disparu, la paroi du squelette transparent, vue de biais,
laisse une bande claire le long des nervures, comptée « intact ». Une
ouverture morphologique efface, dans la zone intacte des cellules, les
structures plus fines que cette largeur (en pixels du PNG). Celles qui
touchent le fond visible passent en « disparu » et sont colorées comme
lui (`verdict.detecter_bandes_fines`). Contrairement à l'érosion, la
surface mesurée ne change pas, et une cellule pleine n'est pas touchée.
Limite : un mince reste de bio intacte le long d'une nervure est compté
disparu, car il ressemble exactement à la bande. Vaut 0 par défaut
(désactivé).

**Pourquoi pas un filtre couleur.** Une version antérieure écartait du
dénominateur les pixels « manifestement plastique » (très désaturés
`S < 50` et très clairs `V > 200`). Elle supposait que la bio ne dépasse
pas V ≈ 186. C'est faux sous un éclairage plus fort : sur
`tests/images/14_b.jpg`, 82 % des pixels de bio intacte étaient
écartés et le verdict passait de 38 % à 72 % disparu. Bio et plastique
étant tous deux blancs, seule la géométrie les sépare de façon fiable.

## 8. Verdict cellulaire — % disparu (`verdict_image`)

Le pipeline rend un seul verdict, au bout de la chaîne segmentation A →
chargement modèle B → recalage C → fond visible D.

**Formule** :

```
% disparu = 100 × #(fond ∩ cellules_projetees) / #(cellules_projetees)
```

où `cellules_projetees` désigne les cellules de l'étape E (érodées).
C'est la formule de l'érosion seule. Avec le taux par cellule (par
défaut), chaque cellule i a un taux t_i, mesuré sur son cœur ou sur la
cellule entière, et pèse son aire entière A_i :

```
% disparu = 100 × Σ A_i × t_i / Σ A_i
```

On projette l'union des cellules modèle dans le repère photo
(`cv2.warpPerspective`) et on rapporte les pixels « fond visible » au
total. C'est le **pourcentage de la zone bio attendue qui est devenue
transparente**.

Borné par 100% par construction. **Interprétation directe** : « X% de la
bio attendue a disparu ». Le plastique des nervures est exclu par
construction (cellules = silhouette − plastique), et son débord par
l'érosion de l'étape E.

### Correction des îlots isolés (option)

Terre et débris tombés dans une zone disparue masquent le fond : ils sont
comptés « intact » à tort. Or la bio réellement intacte reste toujours
rattachée au squelette (contour ou nervures). Quand la case « Corriger
les îlots isolés » est cochée (`Config.corriger_ilots_isoles`, activée
par défaut), `detecter_ilots_isoles` cherche les composantes connexes de
pixels non-fond qui ne touchent aucun pixel hors des cellules projetées,
et les requalifie en « disparu ».

La connexité est 8 : un simple contact par un coin suffit à rattacher.
C'est un choix prudent — mieux vaut laisser passer une motte posée
contre une nervure que requalifier une bio intacte reliée par un pont
fin. Casser ces ponts par une ouverture morphologique a été essayé : le
gain restait faible (+0,3 à +0,8 point) et les bords de la bio intacte
étaient rognés à tort.

Les îlots requalifiés sont fondus dans le disparu : ils sont inclus dans
`pourcentage_disparu` et `nb_pixels_fond_visible` du CSV, et peints en
rouge comme les autres pixels disparus sur l'image annotée. Pour mesurer
l'effet de la correction sur une photo, comparer case cochée et décochée
avec le bouton « ▶ Test » de la fenêtre Paramètres.

Sur une série de photos d'éléments isolés (non publiée) :

| Image | sans correction | avec correction |
|---|---|---|
| 30_S2_R2 | 49,5 % | 52,1 % |
| 30_S4_R3 | 71,0 % | 71,5 % |
| 60_S5_R3 | 73,6 % | 75,4 % |

### Le verdict silhouette, et pourquoi il a été retiré

Un second verdict a existé en parallèle, dit **silhouette**
(`verdict_par_silhouette`, avec `VerdictSilhouette` et un troisième
panneau de visualisation). Il est retiré du code. Cette section garde
trace de ce qu'il faisait et de ce qui l'a fait échouer, pour éviter de
retenter l'approche telle quelle.

**Formule** :

```
% transparent = 100 × #(fond ∩ silhouette) / (aire_silhouette × ratio_bio)
```

Le point clé est le **dénominateur** : non pas l'aire de la silhouette,
mais l'**aire bio attendue** — la surface que la zone biodégradable
occuperait si l'avatar était neuf. Elle se déduisait de l'aire de la
silhouette et de `Modele.ratio_bio_silhouette`, constante tirée du PNG
modèle (aire verte / aire totale). Au numérateur, tous les pixels de fond
visible à l'intérieur de l'avatar, **nervures comprises**.

**Son intérêt** : une seconde mesure par un chemin indépendant. Aucune
projection de cellules n'était nécessaire, seulement un contour
correctement calé et un scalaire. Là où le verdict cellulaire exige que
chaque cellule tombe au bon endroit, celui-ci ne dépendait que de la
silhouette — la partie la plus robuste du recalage. Les deux concordaient
à 1-2 points près sur le jeu de développement :

| Image | cellulaire | silhouette |
|---|---|---|
| Pleine | 0.1 % | 1.1 % |
| Vide | 85.5 % | 85.9 % |
| Réelle pleine | 0.0 % | 2.1 % |
| Réelle vide | 81.9 % | 82.4 % |

**Ce qui l'a fait échouer** : son hypothèse fondatrice était qu'aucun
pixel n'est classé « fond » sur le plastique des nervures. Le plastique
translucide la brise. Sur `20260529_093703` — plastique vert translucide
sur fond vert — il est monté à **145 %**, là où le verdict cellulaire
restait juste à 98 %. Rien ne bornait le résultat : le numérateur
comptait le fond aperçu à travers *tout* l'avatar, alors que le
dénominateur ne couvrait que l'aire bio attendue.

C'est le même point faible que celui observé plus largement sur les
avatars translucides. Toute reprise de l'approche doit d'abord régler la
question du plastique qui laisse passer la couleur du fond — c'est elle,
et non le calcul, qui pose problème.

`Modele.ratio_bio_silhouette` est toujours calculé au chargement du PNG
mais plus lu par aucun code du pipeline : il ne servait qu'à ce verdict.

## 9. Visualisation (étape G)

Le composite final juxtapose deux panneaux issus de la même photo :

- **Panneau 1 — Calage** (`_panneau_calage`) : photo + contour magenta de
  la silhouette modèle projetée + contour cyan des cellules projetées.
  Sert au contrôle visuel du recalage : le magenta doit coller au
  pourtour de l'avatar et le cyan suivre l'intérieur des nervures.
- **Panneau 2 — Résultat** (`_panneau_resultat`) : pixels dans les
  cellules projetées recoloriés en rouge (fond visible = disparu) ou vert
  (intact) ; les îlots isolés requalifiés en disparu sont en rouge eux
  aussi. Texte surimprimé : `X.X% disparu` + compteurs de pixels
  disparu / intact.

Les deux panneaux tracent le **même contour magenta** (silhouette modèle
projetée) pour faciliter la comparaison visuelle des zones.

Le panneau 2 colore la zone d'où le verdict tire ses taux : le cœur des
cellules, ou la cellule entière quand le taux par cellule la mesure en
entier. Ses compteurs sont ceux du CSV (`nb_pixels_fond_visible` et
`nb_pixels_cellules − nb_pixels_fond_visible`), et
`disparu / (disparu + intact)` redonne le pourcentage affiché. Avec le taux
par cellule, ce sont des pixels équivalents (aire × taux de chaque
cellule), et non le décompte des pixels colorés. La colonne
`nb_pixels_squelette` compte le squelette du modèle projeté (contour,
nervures, attaches : silhouette moins cellules). Tirée du modèle et non
mesurée, elle vaut toujours environ un tiers de la silhouette : elle
renseigne sur la taille de l'avatar dans l'image, pas sur son état. Le
panneau 1 trace, lui, les cellules du PNG sans érosion, pour juger
le recalage le long des nervures.

### Fonctions principales

- `cv2.warpPerspective` — projette silhouette et union de cellules dans
  le repère photo (un seul warp par image, mutualisé entre les deux
  panneaux).
- `cv2.findContours` + `cv2.drawContours` — trace les contours sur
  l'image originale.
- Numpy alpha-blending — recolorise les pixels masqués (rouge/vert)
  avec transparence α = 0.55.
- `cv2.getTextSize` + `cv2.rectangle` + `cv2.putText` — texte blanc sur
  rectangle noir opaque, pour une lisibilité indépendante du fond.
- `np.hstack` — juxtaposition des deux panneaux.

## 10. Calibration et débogage

Les principaux seuils réglables (liste complète, classée par impact :
[organigramme_traitement.md](../organigramme_traitement.md)) :

| Constante | Valeur | Effet |
|---|---|---|
| `TOLERANCE_TEINTE_FOND` | 20 (≈ 40°) | Tolérance angulaire autour de la teinte de référence du fond (étape D) |
| `SATURATION_MIN_FOND` | 30 | Plancher du seuil de saturation du fond visible ; le seuil lui-même est calculé pour chaque photo (étape D) |
| `VALEUR_MIN_FOND` | 20 | Luminosité minimale d'un pixel de fond visible ; écarte la terre très foncée (étape D) |
| `RATIO_MASQUE_MAX_ACCEPTE` | 0.55 | Part de l'image au-delà de laquelle l'avatar segmenté est jugé faux et la photo rejetée (étape A) |
| `IOU_MIN_ACCEPTABLE` | 0.93 | Seuil d'IoU sous lequel le recalage est déclaré échoué |
| `EROSION_CELLULES_PX` | 0 (désactivée ; 70 px testé) | Bande retirée au bord des cellules avant mesure (étape E) |
| `TAUX_PAR_CELLULE` | activé | Taux mesuré sur la cellule entière quand ses trous restent à l'intérieur du cœur (étape F) |
| `AIRE_MIN_CELLULE` | 200 px | Aire minimale pour qu'une composante du modèle soit considérée comme une cellule |
| `TAILLE_RECALAGE_PX` | 512 | Côté maximal du downsample pour le recalage |

### Inspecter les étapes

Le contrôle visuel courant est l'image annotée : son panneau de gauche
montre le calage. Pour regarder une étape de plus près, on appelle ses
fonctions directement :

```python
import cv2
from avatar_sol.modele import charger_modele
from avatar_sol.pipeline import CHEMIN_MODELE
from avatar_sol.recalage import recaler_modele
from avatar_sol.segmentation import affiner_masque_fond, segmenter_avatar

modele = charger_modele(CHEMIN_MODELE)
img = cv2.imread("tests/images/Forme_bio_pleine.png")
masque, seuil = segmenter_avatar(img)              # avatar = 255
fond_visible, stats = affiner_masque_fond(img, masque)
res = recaler_modele(masque, modele.silhouette, img.shape[:2])
cv2.imwrite("masque_avatar.png", masque)
cv2.imwrite("fond_visible.png", fond_visible.astype("uint8") * 255)
print(seuil, stats, res.iou, res.rotation_deg, res.echelle)
```

## 11. Limites connues

- **Pas de distinction terre / bio** : une fine couche de terre par
  dessus la bio est comptée comme « intact » (pas de fond visible).
  Une cellule entièrement comblée par de la terre est donc classée
  intacte, ce qui sous-estime la dégradation réelle.
- **Plastique translucide** : quand les nervures laissent passer la
  couleur du fond, elles ressemblent à de la bio disparue. Tant que les
  cellules du PNG ne débordent pas sur les nervures (étape E), ce n'est
  pas un problème ; mais une nervure plus large que dans le PNG, ou un
  recalage décalé de quelques pixels, gonfle alors le pourcentage. C'est
  la limite principale sur les avatars les plus transparents.
- **Ombres profondes isolées** : la saturation HSV s'effondre dans les
  ombres très profondes du fond, qui ne sont alors pas reclassées par
  l'étape D. Effet marginal (< 2 points sur le verdict en moyenne) ;
  ignoré.
- **Fond uniforme et saturé requis** : la calibration de teinte suppose
  un fond globalement uniforme, mat, et saturé. Voir
  [fiche_consignes_prise_de_vue.md](../fiche_consignes_prise_de_vue.md).
- **Avatar centré** : la segmentation conserve la plus grosse composante
  proche du centre. Un avatar fortement décalé pourrait être perdu au
  profit d'un artefact en périphérie.
- **Terre rattachée au squelette** : la correction des îlots isolés ne
  requalifie que la terre complètement détachée. Une motte posée contre
  une nervure, ou contre une autre motte qui en touche une, reste
  comptée « intact ». La détecter demanderait une classe « terre » par
  couleur, peu fiable quand l'avatar est sale ou la terre de teinte
  proche du plastique.
