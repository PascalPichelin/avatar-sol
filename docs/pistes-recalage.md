# Pistes : vitesse et méthode du recalage

Note de travail (septembre 2026). Elle recense les solutions envisagées pour
accélérer le recalage sans déformer le modèle, en fonction des futures versions
de l'application. Rien de ce qui suit n'est implémenté, sauf la piste A.

## Contexte

Depuis septembre 2026, le recalage est une **similitude** : rotation, échelle
uniforme et translation, sans déformation du modèle. Une homographie
(8 degrés de liberté) déformait le modèle pour épouser des silhouettes
tronquées (`tests/images/deformation`) ; voir le guide, étape C.

OpenCV ne propose pas la similitude dans `findTransformECC`. Le code essaie
donc 9 échelles avec un ECC « rotation + translation » léger, puis affine la
meilleure avec un ECC complet : 10 calculs au lieu d'un. Mesure sur 43 photos :
recalage de 1,9 s en moyenne (0,95 s pour le choix de l'échelle, 0,71 s pour
l'affinage final), 8,6 s au pire (l'ECC final n'atteint pas la précision
demandée et va jusqu'à 500 itérations).

**Qu'est-ce que l'ECC ?** *Enhanced Correlation Coefficient* (Evangelidis et
Psarakis, 2008). Méthode itérative de type Gauss-Newton : on part d'une
position approchée et on la corrige pas à pas pour maximiser la corrélation
entre les deux images superposées. Elle est **dense** : chaque pas utilise tous
les pixels des deux silhouettes (environ 160 000 à 512 px de côté). Aucun
point de correspondance n'est cherché.

## Versions visées et exigence de vitesse

| Version | Usage | Exigence |
|---|---|---|
| Poste de travail (actuelle) | Lots de photos, réglages | Confort |
| **Serveur** | Données rangées en dossiers par projet, traitement par lot | Pas critique, tant que ce n'est pas trop long |
| **Téléphone** | Photo sur le terrain, résultat immédiat | Importante : quelques secondes au plus, sur un processeur de téléphone |
| **Téléphone, vidéo en direct** | Contour et nervures affichés en surimpression pendant le cadrage ; on recadre, on nettoie ou on change de fond si besoin | Temps réel : de l'ordre de 10 images par seconde ou plus |

La version vidéo en direct change la nature du problème : il ne s'agit plus de
recaler une photo isolée, mais de **suivre** l'avatar d'une image à la suivante.
La position de l'image précédente est un excellent point de départ, et un ou
deux pas d'optimisation suffisent. Elle permettrait aussi de guider la prise de
vue (appareil au-dessus de l'avatar, distance, fond), ce qui réduit à la source
la parallaxe et les échecs de segmentation.

### Vidéo : suivi d'image en image

« Image précédente » désigne l'image précédente **de la vidéo du même
avatar**, pas l'avatar précédent. Pendant qu'on cadre un avatar, la caméra
capte environ 30 images par seconde, sur lesquelles il ne bouge presque pas.
Seule la première image demande un recalage complet (recherche de position,
d'orientation et d'échelle). Pour les suivantes, on repart de la position
trouvée juste avant et on la corrige en 1 à 3 itérations, sur une image
réduite : quelques millisecondes au lieu de secondes. Un nouvel avatar posé
sur le fond repart de zéro. Si le suivi décroche (IoU qui chute, main devant
l'objectif), on relance la recherche complète.

### Guider la prise de vue (téléphone)

L'intérêt principal n'est pas la vitesse : **l'opérateur voit le problème
avant de prendre la photo** et corrige tout de suite (recadrer, nettoyer,
changer de fond, redresser l'appareil), au lieu d'un rejet découvert au
traitement.

**Option 1 : un cadre à l'écran.** L'avatar doit être placé dans un cadre
fixe. On connaît alors la zone de recherche et la taille approximative :
- segmentation limitée au cadre, qui ignore la terre et les objets autour ;
- la bande entre le cadre et le bord de l'image est forcément du fond, ce
  qui calibre sa couleur de façon fiable ;
- distance à peu près constante (résolution stable) et avatar au centre de
  l'image, là où la parallaxe est la plus faible.

Limite : l'orientation reste à déduire de la silhouette (erreur possible,
voir 7_a de `Test_deformation`).

**Option 2 : une silhouette d'avatar à l'écran.** L'opérateur fait
coïncider grossièrement l'avatar réel avec une silhouette dessinée. Position,
taille et orientation (pointe et base comprises) sont alors connues d'avance :

| Problème actuel | Avec la silhouette à l'écran |
|---|---|
| Orientation fausse, ambiguïté pointe/base | Connue d'avance |
| Recalage lent (9 essais d'échelle) | Affinage depuis une position presque juste : quelques itérations |
| Contour translucide non détecté | Taille attendue connue : une tache détectée trop petite est signalée **en direct** (« contour non détecté ») |
| Téléphone incliné | L'avatar vu de biais ne coïncide plus avec la silhouette : l'opérateur redresse l'appareil |
| Parallaxe variable | Hauteur quasi imposée : parallaxe à peu près constante, donc corrigeable avec l'épaisseur connue de l'avatar |

Simplification : avec une silhouette fixe, **pas besoin de suivi en
direct**. Il suffit de segmenter chaque image en basse résolution et de
mesurer son recouvrement avec la silhouette dessinée, ce qui est très
rapide. Quand le recouvrement est bon et l'image stable, le contour passe
au vert et la photo se déclenche seule. L'analyse complète se fait ensuite
sur cette photo, en partant de la pose connue.

Sur le terrain : plus exigeant qu'un cadre, mais accessible avec une
tolérance large (par exemple ±15° et ±15 %) et un retour visuel (contour
rouge puis vert). À tester avec de vrais utilisateurs.

Ne règle pas : la segmentation du plastique translucide (mais, la position
du contour étant connue, on peut le chercher dans une bande étroite avec un
seuil local, ce qui est bien plus facile), la terre posée sur la bio, ni
les photos déjà prises (version serveur).

### Prototype PC + webcam (à faire plus tard)

But : valider le guidage à la prise de vue avant d'investir dans une
application téléphone. Faisable rapidement : OpenCV lit la webcam
(`cv2.VideoCapture`) et affiche des tracés par-dessus, et le pipeline actuel
fournit la segmentation et l'analyse. Un seul script, environ une journée
pour une première version.

Déroulé :
1. aperçu en direct avec la silhouette de l'avatar (tirée du PNG modèle, à
   taille et orientation fixes) dessinée par-dessus ;
2. à chaque image : segmentation en basse résolution (~640 px), recouvrement
   avec la silhouette, contour rouge, orange ou vert ;
3. messages en direct : « contour incomplet » (tache nettement plus petite
   que la silhouette, cas des avatars translucides), « fond non uniforme »
   (tache trop grande ou morcelée), « trop près » ou « trop loin »,
   « décalez vers… » ;
4. déclenchement au clavier, ou automatique quand le contour reste vert une
   seconde ;
5. analyse complète de l'image capturée avec le pipeline existant, en
   partant de la pose connue, et affichage de l'image annotée.

Ce que le test doit dire : l'ergonomie (facile de faire coïncider la
feuille ? quelle tolérance ?), la pertinence des messages (translucides,
fonds sales), la stabilité du déclenchement automatique, la sensibilité à
l'éclairage.

Points d'attention :
- monter la caméra au-dessus de l'avatar : webcam USB sur support, ou mieux
  **le téléphone utilisé comme webcam** (Lien avec Windows, DroidCam,
  Continuity Camera sur Mac), pour tester avec la vraie optique ;
- exposition et balance des blancs automatiques : elles changent les
  couleurs, donc la saturation dont dépend la segmentation ; il peut falloir
  les bloquer ;
- une webcam (720p ou 1080p) suffit pour le guidage, pas pour juger la
  précision du pourcentage ;
- un PC n'est pas un téléphone : le test valide l'idée et l'ergonomie, pas
  les performances mobiles. Les algorithmes se transposent (OpenCV sur
  Android et iOS, OpenCV.js dans le navigateur) ; une page web utilisant la
  caméra du téléphone pourrait être une étape intermédiaire.

**Ordre conseillé :** d'abord la version cadre, puis la silhouette, sur la
même base. La comparaison dira vite si la silhouette vaut l'effort.

## Pistes

### A. Traiter plusieurs photos en parallèle — **implémentée**

Les photos d'un lot sont indépendantes : plusieurs processus en traitent une
chacun (`pipeline.analyser_lot`, utilisé par l'interface et la ligne de
commande). Utile pour le poste de travail et le serveur ; sans effet sur le
traitement d'une photo unique (téléphone).

Mesuré sur 43 photos, machine à 22 cœurs : 55,8 s à 1 processus, 25,0 s à 4,
**21,8 s à 8**, 24,1 s à 21. Le gain (×2,5) est moindre que le nombre de cœurs
car OpenCV occupait déjà plusieurs cœurs pour une seule photo : en parallèle,
chaque photo prend 2,8 fois plus longtemps. Plafond retenu : 8 processus
(`NB_PROCESSUS_MAX`), ce qui borne aussi la mémoire (pic d'environ 350 Mo par
processus pour une photo de 10 Mpx). Le gain devrait être meilleur sur les
gros lots d'un serveur, où le démarrage des processus (2 à 3 s) pèse moins.

### B. Régler l'ECC actuel

- **Pyramide** : premiers pas sur une image très réduite (128 px), puis 256,
  puis 512. Les premiers pas ne coûtent presque rien.
- **Précision finale** : 1e-6 est bien plus fin que ce que distingue une image
  de 512 px. Un epsilon plus grand ou moins d'itérations raccourcit le pire cas.
- **Moins d'échelles** : l'échelle tirée des aires est déjà juste à quelques
  pour cent près.

Gain probable ×2 à ×5. À valider sur les pourcentages (corpus de
calibration), pas seulement sur l'IoU.

### C. Autres algorithmes, sans déformation

| Méthode | Principe | Atouts / limites |
|---|---|---|
| **Correspondance de contours (ICP + Umeyama)** | On compare environ 1 000 points des deux contours au lieu des images. Chaque point est apparié au plus proche, puis une formule directe (Umeyama) donne la meilleure similitude. On répète une dizaine de fois. | Très rapide (quelques dizaines de ms), similitude par construction, numpy et OpenCV seulement. Risque de s'égarer si le départ est très faux ; l'initialisation par moments actuelle est bonne. Bon candidat pour le téléphone et le suivi vidéo. |
| **Chamfer** | On calcule une fois la carte des distances au contour de la photo (`cv2.distanceTransform`), puis on cherche la similitude qui rapproche le plus le contour du modèle. | Rapide, tolère un contour bruité. |
| **Fourier-Mellin (corrélation de phase)** | Transformées de Fourier en coordonnées log-polaires : rotation, échelle et translation d'un coup, sans itérer. | Déterministe et rapide. Précision plus faible : à compléter par quelques pas d'ECC. |
| **ECC « similitude » écrit pour le projet** | Même algorithme qu'OpenCV, avec 4 paramètres au lieu de 8 : un seul calcul au lieu de dix. | Même qualité qu'aujourd'hui, environ 5 à 10 fois plus rapide. Une cinquantaine de lignes à écrire et à tester. |

### D. Bibliothèques existantes

- **OpenCV** : `estimateAffinePartial2D` (similitude à partir de points
  appariés, avec RANSAC) pour l'ICP ; `phaseCorrelate` et `warpPolar` pour
  Fourier-Mellin. OpenCV existe aussi sur Android et iOS.
- **scikit-image** : `estimate_transform('similarity')`, `ransac`.
- **SimpleITK** : bibliothèque de recalage d'images médicales (similitudes,
  optimiseurs, métriques pour masques). Très complète, mais lourde pour ce
  besoin et peu adaptée au téléphone.

## Recommandation

1. A (fait) pour les lots.
2. Pour préparer le téléphone : ICP sur contours ou ECC similitude, comparé à la
   méthode actuelle sur le corpus (IoU **et** pourcentages) avant adoption.
3. La segmentation doit suivre la même exigence de vitesse : en vidéo, c'est
   elle qui fixe la cadence autant que le recalage.

Points liés, à reprendre avec le modèle constructeur : parallaxe et bande
résiduelle des avatars vides, segmentation du plastique translucide
(`tests/images/deformation`).
