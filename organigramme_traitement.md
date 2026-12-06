# Organigramme du pipeline de traitement

Ce document décrit les étapes du pipeline `avatar_sol`, dans l'ordre où
`pipeline.analyser` les enchaîne, et liste les constantes de calibration de
chaque étape, classées par impact attendu sur le résultat. Les lettres
d'étape sont celles de [docs/guide-utilisateur.md](docs/guide-utilisateur.md),
qui détaille le raisonnement et les mesures.

## Schéma

```text
   Photo (fichier)                         PNG modèle (fabricant)
        │                                          │
        ▼                                          ▼
┌─────────────────────────────────────┐  ┌──────────────────────────────────┐
│ A. SEGMENTATION AVATAR / FOND       │  │ B. CHARGEMENT DU MODÈLE (1 fois) │
│   segmentation.segmenter_avatar     │  │   modele.charger_modele          │
│   • HSV → canal S                   │  │   • blanc = max(BGR)>200 ∧ S<50  │
│   • Otsu inversé sur S              │  │   • vert = HSV [35,80,50] à      │
│   • si le masque dépasse 25 % de    │  │     [90,255,255]                 │
│     l'image : seuil recalculé sur   │  │   • silhouette = blanc ∪ vert,   │
│     la saturation des bords         │  │     CLOSE 5×5                    │
│   • MORPH_OPEN ellipse 3×3          │  │   • cellules = silhouette−blanc, │
│   • composante la plus grande et    │  │     composantes ≥ AIRE_MIN       │
│     la plus centrée                 │  └────────────────┬─────────────────┘
│   REJET si masque > RATIO_MASQUE_   │                   │
│   MAX_ACCEPTE de l'image            │                   │
└──────────────────┬──────────────────┘                   │
                   └───────────────────┬──────────────────┘
                                       ▼
            ┌──────────────────────────────────────────────────┐
            │ C. RECALAGE MODÈLE → PHOTO (similitude)          │
            │   recalage.recaler_modele                        │
            │   • boucher_silhouette (CLOSE 15×15 + floodfill) │
            │   • réduction à TAILLE_RECALAGE_PX               │
            │   • init par moments (centroïde, axe PCA, √aire) │
            │   • ambiguïté ±180° levée par l'IoU              │
            │   • modèle tourné de l'angle initial, puis ECC   │
            │     MOTION_EUCLIDEAN sur le résidu               │
            │   • échelle cherchée de 0,90 à 1,10 puis affinée │
            │   REJET si IoU < IOU_MIN_ACCEPTABLE              │
            └────────────────────────┬─────────────────────────┘
                                     ▼
            ┌──────────────────────────────────────────────────┐
            │ D. FOND VISIBLE                                  │
            │   segmentation.affiner_masque_fond               │
            │   • teinte de réf. = médiane circulaire de H     │
            │     sur les pixels classés fond à l'étape A      │
            │   • fond visible si, à la fois :                 │
            │     |H − réf| < TOLERANCE_TEINTE_FOND            │
            │     S > max(SATURATION_MIN_FOND, p10(S fond)−20) │
            │     V > VALEUR_MIN_FOND                          │
            │   Corrections (verdict.py) :                     │
            │   • îlots intacts cernés de fond → disparus      │
            │     (CORRIGER_ILOTS_ISOLES)                      │
            │   • bandes intactes fines → disparues            │
            │     (LARGEUR_BANDE_FINE_PX, 0 = désactivé)       │
            └────────────────────────┬─────────────────────────┘
                                     ▼
            ┌──────────────────────────────────────────────────┐
            │ E. ZONE MESURÉE                                  │
            │   modele.cellules_mesurees                       │
            │   • cellules du modèle, érodées de               │
            │     EROSION_CELLULES_PX (0 = cellules entières)  │
            └────────────────────────┬─────────────────────────┘
                                     ▼
            ┌──────────────────────────────────────────────────┐
            │ F. VERDICT                                       │
            │   érosion = 0, ou TAUX_PAR_CELLULE désactivé :   │
            │     verdict_image : % = fond ∩ zone / zone       │
            │   érosion > 0 et TAUX_PAR_CELLULE :              │
            │     verdict_par_cellule : taux du cœur si son    │
            │     fond touche son bord, sinon de la cellule    │
            │     entière ; chaque cellule pèse son aire       │
            └────────────────────────┬─────────────────────────┘
                                     ▼
            ┌──────────────────────────────────────────────────┐
            │ G. IMAGE ANNOTÉE (2 panneaux côte à côte)        │
            │   visualisation.generer_overlay                  │
            │   • gauche : contours silhouette (magenta) et    │
            │     cellules (cyan) projetés                     │
            │   • droite : rouge = disparu, vert = intact,     │
            │     opacité ALPHA_OVERLAY                        │
            └──────────────────────────────────────────────────┘
```

Une photo rejetée (étape A ou C) n'a ni pourcentage ni image annotée. Avec
`TRAITER_IMAGES_REJETEES`, elle est quand même mesurée et annotée sous
`<nom>_error.<ext>`, pour comprendre le rejet ; le résultat reste un rejet.

## Leviers de calibration

Les constantes réglables ont leur valeur par défaut dans
[avatar_sol/_defaults.py](avatar_sol/_defaults.py). Chacune a une option du
même nom en ligne de commande (`--saturation-min-fond`…, voir
[docs/ligne-de-commande.md](docs/ligne-de-commande.md)) et un réglage dans la
fenêtre Paramètres de `gui.py`. Les constantes internes (préfixe `_` ou
littéraux) se changent dans le code.

### Impact fort

Premier endroit où regarder si les chiffres dérivent.

| Constante | Défaut | Étape | Effet si on l'augmente |
|---|---|---|---|
| `TOLERANCE_TEINTE_FOND` | 20 (≈ 40°) | D | Plus de pixels classés fond. Trop haut : de la bio ou de la terre teintée comptée comme disparue. |
| `SATURATION_MIN_FOND` | 30 | D | Plancher du seuil de saturation, qui est calculé pour chaque photo. Plus haut : moins de fond détecté dans les ombres faiblement saturées. |
| `VALEUR_MIN_FOND` | 20 | D | Écarte davantage de pixels sombres. Trop haut : les zones disparues à l'ombre ne sont plus comptées. |
| `IOU_MIN_ACCEPTABLE` | 0.93 | C | Plus de photos rejetées. Trop bas : des verdicts sur un calage faux (silhouettes tronquées entre 0,80 et 0,92, calages corrects au-dessus de 0,948). |
| `EROSION_CELLULES_PX` | 0 | E | Écarte la bande claire le long des nervures (avatars vides sous-estimés). 70 px avec `TAUX_PAR_CELLULE` est le réglage retenu sur avatars papier, à confirmer sur avatars réels. |

### Impact moyen

À toucher si symptômes spécifiques.

| Constante | Défaut | Étape | Effet |
|---|---|---|---|
| `RATIO_MASQUE_MAX_ACCEPTE` | 0.55 | A | Au-delà, segmentation jugée échouée (fond blanc ou peu saturé). Les cadrages serrés légitimes plafonnent à 0,43, les fonds non discriminables partent de 0,73. |
| `CORRIGER_ILOTS_ISOLES` | activé | D | Compte comme disparus les îlots de terre ou de débris entièrement cernés de fond visible. |
| `TAUX_PAR_CELLULE` | activé | F | Sans effet tant que l'érosion vaut 0. Évite de surestimer les trous centraux quand l'érosion est active. |
| `_RATIO_MAX_MASQUE_AVATAR` | 0.25 | A | Au-delà, le seuil d'Otsu est jugé dévié et recalculé sur les bords ([segmentation.py](avatar_sol/segmentation.py)). Ne rejette rien. |
| `_SATURATION_OTSU_FACTEUR_BORDS` | 0.50 | A | Seuil de secours = 0,5 × médiane de la saturation des bords, au moins 30. |
| `_SATURATION_FOND_MARGE` | 20 | D | Marge retirée au 10e percentile de saturation du fond pour obtenir le seuil de la photo. |
| `AIRE_MIN_CELLULE` | 200 px | B | Plus haut : moins de bruit du PNG pris pour une cellule ([modele.py](avatar_sol/modele.py)). |
| seuil blanc du PNG (`max(BGR) > 200`, `S < 50`) | — | B | Définit le squelette du modèle, donc les cellules = silhouette − blanc. |

### Impact faible

Rarement utile à toucher.

| Constante | Défaut | Étape | Effet |
|---|---|---|---|
| `TAILLE_RECALAGE_PX` | 512 | C | Résolution du recalage. Plus haut : plus lent. |
| `LARGEUR_BANDE_FINE_PX` | 0 | D | Correction expérimentale le long des nervures, moins bonne que l'érosion sur avatars papier ; désactivée. |
| `_FACTEURS_ECHELLE`, `_PAS_AFFINAGE_ECHELLE` | 0,90 à 1,10 ; demi-pas 0,025 et 0,0125 | C | Plage et finesse de la recherche d'échelle autour de celle des moments ([recalage.py](avatar_sol/recalage.py)). |
| `_CRITERE_FINAL` | 500 itérations, 1e-6 | C | Critère d'arrêt de l'ECC final. Fixe : le régler n'a jamais servi sur de vraies photos. |
| ECC `gaussFiltSize` | 5 | C | Lissage avant ECC. Plus haut : départ plus tolérant, résultat moins net. |
| Noyaux morphologiques (3×3, 5×5, 15×15) | — | A, B, C | Calibrés pour la résolution actuelle des photos et du modèle. |
| `ALPHA_OVERLAY` | 0.70 | G | Opacité du rouge et du vert de l'image annotée. N'affecte pas le pourcentage. |

## Pistes d'expérimentation (au-delà des seuils)

- **Médiane circulaire de H** : robuste mais traite tous les pixels du fond
  à égalité. On pourrait pondérer par S pour donner plus de poids aux
  pixels franchement fond.
- **Recalage plus rapide** : pistes chiffrées dans
  [docs/pistes-recalage.md](docs/pistes-recalage.md).
- **Plage HSV du vert modèle** (`[35,80,50]` à `[90,255,255]`) : fixe car on
  contrôle le PNG, rien à faire tant qu'il garde un vert franc.
