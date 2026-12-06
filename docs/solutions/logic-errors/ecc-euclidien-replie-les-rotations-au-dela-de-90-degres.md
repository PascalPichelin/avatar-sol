---
title: L'ECC euclidien replie les rotations au-delà de 90° (avatar pointe en bas rejeté)
date: 2026-10-10
category: logic-errors
module: avatar_sol/recalage
problem_type: logic_error
component: service_layer
symptoms:
  - "Photo dont l'avatar a la pointe en bas : IoU de recalage 0, photo rejetée"
  - "La même photo à l'endroit passe (IoU ~0,98)"
  - "L'angle PCA est juste (~180°) mais la rotation finale vaut ~0° (135° donne 45°)"
  - "Après correction du repli, une photo retournée reste ~0,012 d'IoU sous l'originale"
root_cause: wrong_api
resolution_type: code_fix
severity: high
tags: [recalage, ecc, findtransformecc, motion-euclidean, rotation, demi-pixel, cv2-resize, pointe-en-bas]
---

# L'ECC euclidien replie les rotations au-delà de 90° (avatar pointe en bas rejeté)

## Problem

Tout avatar photographié pointe en bas (rotation de plus de 90° par rapport au modèle)
était rejeté par le recalage, alors que la rotation est libre et que le
corpus réel contient de telles photos. Sur 62 photos retournées de 180°, 5 seulement
étaient acceptées.

## Symptoms

- IoU final 0 et rejet « Recalage échoué » pour une photo retournée, alors que la même
  photo à l'endroit donne ~0,98.
- La PCA trouve le bon angle (~179,5°) et le test d'ambiguïté ±180° choisit bien
  l'orientation : c'est l'affinage qui casse.
- Rotation finale repliée : 100° donne ~90°, 135° donne 45°, 180° donne 0°, soit le
  comportement d'un `asin(sin θ)`.
- Les silhouettes synthétiques tournées de 30° passaient : le seul test existant ne
  dépassait pas 90°.

## What Didn't Work

- **Croire que le recalage ne cassait pas.** Le diagnostic de juin (homographie ECC)
  trouvait des angles d'initialisation à ~0° ou ~180° et un recalage correct partout
  (auto memory [claude]). Le passage à la similitude (`MOTION_EUCLIDEAN`, septembre 2026)
  a introduit le repli sans qu'un test le voie.
- **Attribuer une orientation fausse à la seule translucidité.** Dans la session de
  septembre, l'orientation fausse de `Test_deformation/7_a` a été expliquée par le contour
  translucide non segmenté ; le repli d'angle de l'ECC n'a pas été envisagé, et aucun cas
  proche de 180° n'a été testé (session history).
- **Corriger seulement le repli.** Une fois le modèle pré-tourné, la vraie photo retournée
  passait (0,974) mais restait 0,012 sous l'originale (0,987), alors qu'une rotation de
  180° est une permutation exacte des pixels et que la segmentation était identique. La
  cause était un second défaut, indépendant (voir ci-dessous).

## Solution

Trois changements dans `avatar_sol/recalage.py`.

**1. Pré-tourner le modèle avant l'ECC** (`essayer`, `avatar_sol/recalage.py:443-470`).
Au lieu de passer à l'ECC une matrice de départ contenant la rotation (jusqu'à 180°), on
tourne d'abord le modèle mis à l'échelle de cette rotation, dans un canevas carré assez
grand pour toute rotation (`cote = ceil(hypot(w, h)) + 2`, ligne 448). L'ECC part alors de
l'identité et n'affine qu'un résidu ; on recompose ensuite `W = rotation ∘ V` :

```python
# repère v : u = rotation·v + c
modele_v = cv2.warpAffine(modele_s, [rotation | c], (cote, cote),
                          flags=cv2.INTER_LINEAR + cv2.WARP_INVERSE_MAP)
V0 = [I | rotation.T @ (t0 - c)]
_, V = cv2.findTransformECC(cible, modele_v, V0, cv2.MOTION_EUCLIDEAN, ...)
W = [rotation @ V[:, :2] | rotation @ V[:, 2] + c]
```

Le point de départ `W0` reste candidat (`candidats = [W0]`, ligne 457) : l'IoU tranche,
et l'ECC ne peut pas dégrader un calage initial meilleur que son résultat.

**2. Remettre à l'échelle avec la convention des centres de pixels.** `cv2.resize` aligne
les centres : `x_orig = k·x_down + (k − 1)/2`. `_remonter_echelle_homography` multipliait
seulement par `k` ; elle utilise maintenant `vers_origine(k)` (lignes 274-276). La même
convention s'applique au modèle réduit d'un facteur `sigma` dans `essayer`
(`projeter`, ligne 421, et `t0`, ligne 440).

**3. Rapporter la transformation finale dans le CSV.** `rotation_deg` et `echelle` sont
calculées sur la similitude finale (lignes 191-192), plus sur l'estimation PCA.

Mesure sur 62 photos, chacune à 0° et retournée à 180° : à 180°, 5 → 50 acceptées
(autant qu'à 0°) ; à 0°, exactement les mêmes photos acceptées, IoU de −0,0003 à +0,022 ;
`Test_deformation` reste rejeté (IoU max 0,925 < 0,93). Coût : ~+0,1 s par photo.
Correctif sur la branche `fix/review-globale`, non fusionnée au 2026-10-10.

## Why This Works

- **Repli.** En `MOTION_EUCLIDEAN`, OpenCV ne stocke pas l'angle : à chaque itération il
  le relit depuis la matrice par un arc sinus de son terme de rotation, ce qui le ramène
  dans [−90°, 90°] (conclusion de cette session, cohérente avec les angles mesurés :
  135° → 45°, 180° → 0°). Partir d'une rotation de 180° revient donc à partir de 0° :
  le modèle est retourné et l'IoU tombe à 0. Pré-tourner le modèle ramène le départ de
  l'ECC à l'identité, où l'arc sinus est sans ambiguïté.
- **Demi-pixel.** En ignorant `(k − 1)/2`, on commet une erreur de translation de l'ordre
  de `o_modele − échelle·o_photo` dans le repère du modèle. À 0° les deux décalages ont le
  même sens et se compensent en partie ; à 180° la rotation inverse celui de la photo et
  ils s'additionnent (~5 px sur une photo de 4128 px, ~0,012 d'IoU). Avec la bonne
  convention, l'IoU d'une photo et de sa version retournée est identique (0,9854 / 0,9854
  sur une photo du corpus, contre 0,9867 / 0,9745 avant).

## Prevention

- **Tester les rotations au-delà de 90°.** `test_recalage_retrouve_une_similitude_connue`
  (`tests/test_recalage.py:93`) est paramétré sur 30, 135, 150, 180, 210 et −170°, sur une
  toile de 1800 px qui contient le modèle sous toute rotation (1400 px rognait à 135°).
- **Une init exacte ne teste pas l'affinage.** Sur une silhouette synthétique exacte, l'init
  par moments est déjà parfaite : le candidat `W0` suffit et les tests restent verts même
  avec l'ECC désactivé. `test_recalage_affine_une_init_imparfaite_a_tout_angle`
  (ligne 116) colle un appendice au modèle pour fausser l'init : IoU ~0,975 avec l'ECC,
  ~0,956 sans, à 0, 170 et 180°. Vérifier qu'un test d'affinage échoue quand on remplace
  `cv2.findTransformECC` par une fonction qui lève `cv2.error`.
- **Exiger l'invariance par retournement sur une vraie photo.**
  `test_recalage_photo_reelle_pointe_en_bas` (ligne 136) compare l'IoU d'une photo et de sa
  rotation de 180° à 0,01 près : c'est ce test qui a révélé le demi-pixel.
- **Toute remise à l'échelle entre `cv2.resize` et le repère d'origine** doit utiliser
  `x_orig = k·x_down + (k − 1)/2`, pas `k·x_down`.
- **Mesurer sur le corpus à 0° et à 180°** avant de changer le recalage : un script qui
  passe chaque photo et sa version retournée par `analyser` compare acceptations et IoU.
- Les colonnes `echelle` et `rotation_deg` des CSV d'avant octobre 2026 ne sont pas
  comparables aux nouvelles (voir `docs/guide-utilisateur.md`).

## Related Issues

- Section recalage du guide : `docs/guide-utilisateur.md` (étape B, raffinage et
  performance).
