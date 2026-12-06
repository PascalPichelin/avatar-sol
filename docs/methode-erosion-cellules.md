# Érosion des cellules et taux par cellule : méthode, réglage et limites

L'érosion des cellules corrige la sous-estimation des avatars fortement
dégradés. Elle retire de la mesure une bande de largeur fixe le long des
nervures et du contour, là où la photo montre du plastique clair à la place
du fond. On ne mesure plus que le cœur de chaque cellule. Le taux par
cellule complète l'érosion : il évite de surestimer les trous situés au
milieu des cellules.

En résumé :

- **Le problème.** Sur la photo, une cellule vide est bordée d'une bande
  claire (la paroi du squelette transparent, vue de biais). L'application la
  compte comme bio intacte. Un avatar vide lit environ 85 % au lieu de 100 %.
- **La correction.** Chaque cellule du modèle est rétrécie de N pixels tout
  autour avant la mesure. La bande n'est plus comptée, ni comme intacte, ni
  dans la surface totale.
- **Le prix.** La surface mesurée diminue (27 % de moins à 50 px). Un trou
  situé au milieu d'une cellule pèse alors plus lourd qu'en réalité, et un
  trou collé à une nervure peut ne plus être vu du tout.
- **Le taux par cellule.** Chaque cellule choisit d'où vient son taux. Si
  ses trous restent à l'intérieur du cœur, la bande est encore intacte : le
  taux est mesuré sur la cellule entière. Si un trou atteint le bord du cœur,
  le taux est celui du cœur, comme avec l'érosion seule. Chaque cellule pèse
  sa surface entière (sections 6 et 7).
- **La résolution.** L'érosion suit la taille de l'avatar sur la photo, pas
  la résolution du fichier. L'effet reste faible tant que l'avatar fait au
  moins 700 px de haut ; en dessous, la mesure sous-estime un peu plus
  (section 10).

Réglage retenu : érosion de 70 px (`EROSION_CELLULES_PX`) avec le taux
par cellule (`TAUX_PAR_CELLULE`). Sur les 70 photos d'avatars papier du
1er décembre, l'écart moyen avec le taux réel passe de 8,4 points sans
correction à 1,5 point. La valeur reste à confirmer sur des avatars réels :
en attendant, l'érosion est désactivée par défaut (0 px) depuis le
2026-12-06.

---

## 1. Le problème à corriger

L'application calcule le pourcentage disparu ainsi :

> pourcentage disparu = pixels de fond visible dans les cellules ÷ pixels des cellules

Les cellules sont les zones vertes du modèle (`avatar_modele/Forme_avatar.png`),
replacées sur la photo par le recalage. Un pixel est « disparu » si on y voit
le fond bleu, « intact » sinon.

Sur une cellule vide, on devrait voir du fond partout. En pratique, le long de
chaque nervure, la photo montre une bande claire : la paroi du squelette
transparent vue de biais, et le léger décalage entre le squelette du dessus et
celui du dessous. Cette bande n'est pas du fond, donc elle compte « intact ».

![Le problème sur une cellule rectangulaire](images/erosion/fig1_probleme.png)

*Figure 1. Une cellule de 400 × 200 px. Sur la photo d'une cellule vide, une
bande claire de 10 px borde la cellule. Sans correction, l'application lit
85,5 % au lieu de 100 %.*

Les mesures réelles donnent le même ordre de grandeur : 84,5 % pour l'avatar
vide `tests/images/Forme_bio_vide.png`, et 85,3 % pour le papier vidé à 100 %.

L'erreur grandit avec la dégradation, parce que la bande n'apparaît que le
long des cellules vidées. Sur une cellule intacte, la bande est posée sur de la
bio et compte « intact », ce qui est juste. Plus il y a de cellules vides, plus
il y a de bande comptée à tort.

## 2. Le principe : ne mesurer que le cœur des cellules

On ne peut pas reconnaître la bande à sa couleur : sur un vrai avatar, la bio
est blanche comme le plastique. L'érosion contourne le problème : elle renonce
à mesurer tout ce qui est à moins de N pixels d'une nervure ou du contour.

Les pixels de cette bande sortent du calcul des deux côtés de la division :
ils ne comptent ni comme disparus, ni comme intacts, ni dans le total.

Autrement dit, on suppose que la bande non mesurée est dégradée dans la même
proportion que le cœur des cellules. Avec l'érosion seule, cette proportion
est calculée sur l'ensemble des cœurs réunis, pas cellule par cellule. Le
taux par cellule (section 6) remet en cause cette hypothèse cellule par
cellule.

## 3. Les étapes

Les étapes 1 à 3 se font une seule fois par valeur de N, sur le modèle.
Les étapes 4 et 5 se font sur chaque photo.

**Étape 1 — Extraire les cellules du modèle.** Chaque zone verte d'un seul
tenant du PNG est une cellule. Le modèle actuel en compte 8.

**Étape 2 — Calculer, pour chaque pixel d'une cellule, sa distance au bord.**
Une transformée de distance donne à chaque pixel sa distance en ligne droite
jusqu'au bord le plus proche de sa cellule, c'est-à-dire jusqu'à la nervure ou
au contour le plus proche. Les pixels du bord valent environ 1, ceux du centre
valent le plus.

**Étape 3 — Ne garder que les pixels à plus de N pixels du bord.** La cellule
rétrécit d'une bande de N pixels sur tout son pourtour. C'est la « cellule
érodée ».

![Le principe : distance au bord puis seuil](images/erosion/fig2_principe.png)

*Figure 2. À gauche, la distance au bord (plus foncé = plus loin du bord). Au
milieu et à droite, la cellule érodée pour N = 10 et N = 30 px : la zone verte
est mesurée, la bande grise sort de la mesure.*

**Étape 4 — Replacer les cellules érodées sur la photo.** Le recalage donne la
rotation, l'échelle et la position de l'avatar sur la photo. Les cellules
érodées sont transformées de la même façon que les cellules entières. La
bande retirée suit donc la taille de l'avatar : N pixels du modèle
deviennent N × échelle pixels sur la photo. Sur les photos papier (échelle
0,27 à 0,29), 50 px du modèle font environ 14 px sur la photo.

**Étape 5 — Compter.** Dans la zone érodée seulement, on rapporte les pixels
de fond visible au total. La détection du fond visible ne change pas. La
correction des îlots isolés travaille toujours sur les cellules entières.

Sur l'image annotée, seule la zone mesurée est colorée (rouge disparu, vert
intact). La bande retirée garde la couleur de la photo : c'est pour cela qu'on
voit du bleu non coloré le long des nervures quand l'érosion est active
(figure 6).

![Effet de l'érosion sur la cellule vide](images/erosion/fig3_cellule_vide.png)

*Figure 3. La cellule vide de la figure 1, avec une bande claire de 10 px.
Tant que l'érosion est plus étroite que la bande, une partie de la bande reste
comptée « intact ». À partir de 10 px, la mesure est juste : 100 %.*

## 4. Effet du nombre de pixels

### Sur une cellule simple

Le tableau donne le pourcentage mesuré sur la cellule rectangulaire, avec une
bande claire de 10 px, pour quatre situations.

| Situation | Vrai | 0 px | 5 px | 10 px | 15 px | 20 px | 30 px |
|---|---|---|---|---|---|---|---|
| Cellule vide | 100 | 85,5 | 92,3 | 100 | 100 | 100 | 100 |
| Moitié vide | 50 | 42,8 | 46,2 | 50 | 50 | 50 | 50 |
| Trou au centre | 6,25 | 6,25 | 6,75 | 7,31 | 7,95 | 8,68 | 10,5 |
| Petit trou contre une nervure | 1,5 | 0,75 | 0,81 | 0,88 | 0,48 | 0 | 0 |

![Mesuré en pourcentage du vrai selon l'érosion](images/erosion/fig4_courbe.png)

*Figure 4. Les mêmes valeurs, exprimées en pourcentage de la vraie valeur
(100 = mesure juste). La cellule vide et la moitié vide donnent la même
courbe.*

Ce que montre la courbe :

- **Tant que N est plus petit que la bande**, la cellule vide reste
  sous-estimée. L'érosion réduit l'erreur à mesure que N augmente.
- **Quand N atteint la largeur de la bande**, une cellule vide ou à moitié
  vide est mesurée juste. Au-delà, elle reste juste : augmenter N ne gagne
  plus rien sur ces cas.
- **Un trou au centre est de plus en plus surestimé** quand N augmente. Ses
  pixels restent tous mesurés, mais le total diminue. Son poids est multiplié
  par la surface de la cellule divisée par la surface restante.
- **Un petit trou contre une nervure disparaît** dès que N dépasse sa largeur
  plus celle de la bande. Il est entièrement dans la zone retirée.
- **Une cellule pleine reste à 0 %** quelle que soit la valeur : il n'y a pas
  de fond visible à compter.

### Sur le vrai modèle

La surface retirée grandit vite, parce que la bande court le long de toutes
les nervures et du contour.

| Érosion (px du modèle) | 10 | 20 | 30 | 40 | 50 | 60 | 70 | 80 |
|---|---|---|---|---|---|---|---|---|
| Surface des cellules encore mesurée | 94 % | 89 % | 83 % | 78 % | 73 % | 68 % | 64 % | 59 % |

![Le modèle avec une érosion de 50 px](images/erosion/fig5_modele_50px.png)

*Figure 5. Le modèle avec une érosion de 50 px : le vert est mesuré, le gris
est retiré. Les pointes étroites des cellules perdent une grande part de leur
surface.*

À 50 px, un trou situé loin des nervures pèse 1 / 0,73 ≈ 1,36 fois son poids
réel. C'est le cas le plus défavorable.

### Sur les avatars papier de contrôle (première série, 30 novembre)

Les avatars papier ont un taux de dégradation connu. Le tableau donne l'écart
entre l'application et ce taux (en points), sur les photos sans clips et avec
clips (`_c`), mesuré par un script de contrôle (non publié). La série du
1er décembre, plus complète (10 papiers, 7 prises de vue chacun), est
présentée à la section 7.

| Érosion (px) | Img_30 | Img_c_30 | Img_50 | Img_c_50 | Img_100 | Img_c_100 | Écart moyen (8 photos) |
|---|---|---|---|---|---|---|---|
| 0 | +0,4 | −0,1 | −6,1 | −2,8 | −14,3 | −13,2 | 4,7 |
| 20 | +1,9 | +1,8 | −2,2 | −0,3 | −6,5 | −4,7 | 2,2 |
| 30 | +2,3 | +2,4 | −0,9 | +0,2 | −3,8 | −2,4 | 1,5 |
| 40 | +2,9 | +3,1 | 0,0 | +0,4 | −1,8 | −1,1 | 1,2 |
| 50 | +3,6 | +3,8 | +0,2 | +0,4 | −0,4 | −0,3 | 1,1 |
| 60 | +4,4 | +4,6 | +0,4 | +0,4 | +0,2 | +0,1 | 1,3 |

Les papiers à 0 % restent à 0 (à 0,6 point près) pour toutes les valeurs. On
retrouve les deux effets de la cellule simple : le papier 100 se rapproche de
100 % quand N augmente, et le papier 30, dont les trous sont surtout au centre
des cellules, est de plus en plus surestimé.

![Photo réelle sans et avec érosion](images/erosion/fig6_photo_reelle.png)

*Figure 6. Le papier vidé à 100 %. À gauche, sans érosion : la bande verte le
long des nervures compte « intact ». À droite, avec 50 px : la bande n'est
plus mesurée (le bleu non coloré le long des nervures) et le résultat passe à
99,2 %.*

### L'unité : des pixels du modèle

N est exprimé en pixels du PNG modèle, qui fait 5 396 px de haut. 50 px
représentent environ 1 % de la hauteur de l'avatar. Si le PNG modèle change de
résolution, la valeur doit être recalculée dans la même proportion : les 30 px
réglés sur l'ancien modèle (3 507 px de haut) correspondent à 46 px sur le
modèle actuel.

## 5. Limites

Les deux premières limites sont des cas où la bande n'est pas dégradée comme
le cœur (voir la section 2).

1. **Les trous éloignés des nervures sont surestimés.** La surface de
   référence diminue, pas le trou. À 50 px, l'écart atteint +3,6 à +3,8 points
   sur le papier 30. Le taux par cellule (section 6) corrige ce cas.

2. **Une disparition limitée au bord d'une cellule n'est pas vue.** Tout ce
   qui se passe à moins de N pixels d'une nervure est hors mesure. Si la bio
   commence à disparaître le long des nervures, les premiers stades seront
   sous-estimés, voire invisibles.

   ![Trou central et petit trou contre une nervure](images/erosion/fig7_limites.png)

   *Figure 7. En haut, un trou au centre (vrai 6,25 %) passe à 8,68 % avec
   20 px d'érosion. En bas, un petit trou contre une nervure (vrai 1,5 %),
   déjà à moitié caché par la bande, n'est plus vu du tout à 20 px.*

3. **La bande n'a pas la même largeur partout.** Elle dépend de l'angle de
   prise de vue (elle est plus large d'un côté de la feuille), de la distance
   et de l'épaisseur des squelettes. Une largeur unique est un compromis :
   trop étroite d'un côté, trop large de l'autre.

4. **Aucune valeur ne rend tous les cas justes.** Augmenter N corrige les
   cellules vidées jusqu'à la nervure mais aggrave les trous centraux. La
   valeur retenue est celle qui minimise l'erreur moyenne sur un jeu
   d'exemples. Elle dépend donc de ce que contient ce jeu. Avec le taux par
   cellule, augmenter N ne pénalise plus les trous centraux, ce qui permet
   une érosion plus large.

5. **Le réglage fait sur papier peut être un peu trop fort.** Le bord blanc de
   la découpe du papier passe sous le squelette transparent et élargit la
   bande : le squelette du papier vidé à 100 % occupe 37,5 % de la feuille,
   contre 35,8 % pour le modèle. Une vraie bio n'a pas ce bord. La valeur
   devra être vérifiée sur des avatars réels.

6. **La valeur est liée à la résolution du modèle** (voir la section 4,
   « L'unité »).

## 6. Le taux par cellule

### Pourquoi

Sur les avatars enterrés, la dégradation commence en général à l'intérieur
des cellules, par petites zones qui s'agrandissent, et non le long des
nervures. Avec l'érosion seule, le cas courant est donc la limite 1 : les
premiers stades sont surestimés, parce que le taux du cœur, plus troué que la
bande, est appliqué à toute la cellule.

Or la bande claire n'existe que là où la cellule est vide jusqu'à la nervure.
Tant que la bio touche la nervure, elle couvre la paroi du squelette, et le
blanc vu dans la bande est de la vraie bio. On peut donc décider, cellule par
cellule, si la bande doit être mesurée ou non.

### Le principe

Pour chaque cellule, on regarde le bord du cœur (les pixels du cœur qui
touchent la bande retirée) :

- **les trous restent à l'intérieur du cœur** : la bande est encore intacte.
  Le taux est mesuré sur la cellule entière, bande comprise ;
- **un trou atteint le bord du cœur** : la disparition peut continuer dans la
  bande, où la paroi du squelette la cache. Le taux est celui du cœur, comme
  avec l'érosion seule.

![Trois façons de traiter la bande sur deux cas](images/erosion/fig8_trois_methodes.png)

*Figure 8. Une cellule de 400 × 200 px, érosion de 30 px. En haut, un trou
au centre : l'érosion seule le surestime (10,50 % au lieu de 6,25 %), le
taux par cellule mesure la cellule entière et trouve la bonne valeur. En bas,
une cellule vide photographiée de biais, avec une bande claire de 40 px à
gauche, plus large que l'érosion : le bord gauche du cœur reste clair (le
liseré vert). Le taux par cellule prend le taux du cœur, comme l'érosion
seule (97,06 %). Le prolongement, une piste abandonnée (section 8), tombe à
90 %.*

### Les étapes

1. **Cœurs.** Les cellules du modèle sont érodées de N pixels, comme pour
   l'érosion seule (étapes 1 à 4 de la section 3).
2. **Contact.** Pour chaque cellule, on cherche du fond visible sur le bord
   de son cœur. Un seul pixel suffit pour que la cellule soit « touchée ».
3. **Taux de la cellule.** Touchée : fond visible dans le cœur ÷ surface du
   cœur. Non touchée : fond visible dans la cellule entière ÷ surface de la
   cellule.
4. **Pourcentage de l'avatar.** Chaque cellule pèse sa surface entière :
   somme des (surface de la cellule × taux) ÷ somme des surfaces. Une cellule
   trop fine pour avoir un cœur est écartée, comme avec l'érosion seule.

### Pourquoi chaque cellule pèse sa surface entière

La première version mesurait chaque cellule sur sa zone retenue (le cœur pour
une cellule touchée, la cellule entière sinon) et réunissait ces zones. Une
cellule vidée ne pesait alors que son cœur, tandis qu'une cellule intacte
pesait sa surface entière. Sur le papier 50, à moitié vide, elle donnait
41,9 % au lieu d'environ 50 %.

![Biais de pondération](images/erosion/fig9_ponderation.png)

*Figure 9. Deux cellules de même taille, l'une vide, l'autre intacte,
érosion de 30 px. Compter chaque cellule sur sa zone mesurée donne 37,3 % :
la cellule vide ne pèse que son cœur (60 % de sa surface). Appliquer le taux
du cœur à la cellule entière donne 50 %.*

### Sur l'image annotée

Le panneau résultat colore la zone d'où vient chaque taux : le cœur des
cellules touchées, les autres cellules entières. Les compteurs « disparu » et
« intact » sont ceux du CSV (`nb_pixels_fond_visible`, `nb_pixels_cellules`).
Avec le taux par cellule, ce sont des pixels équivalents (surface × taux de
chaque cellule) : ils ne correspondent pas au décompte des pixels colorés.

![Taux par cellule sur deux photos papier](images/erosion/fig13_par_cellule_reel.jpg)

*Figure 13. Érosion de 70 px avec taux par cellule. À gauche, le papier 1
(trous au centre, photo à plat) : les cellules sont mesurées entières,
12,7 % (théorique 15,2 %, référence recalée 13,0 %). À droite, le papier 100
photographié incliné vers la gauche : les cellules sont touchées et seuls
les cœurs sont colorés. Le liseré vert le long du côté droit de chaque
cellule est la partie de la bande plus large que 70 px. Il explique les
89,5 % au lieu de 100 %.*

## 7. Résultats sur la série du 1er décembre

### Le jeu de photos

Dix avatars papier (taux théoriques de 0,1 à 100 %), chacun photographié
entre les squelettes transparents dans sept conditions, soit 70 photos :

- à plat, téléphone parallèle à la table, à trois hauteurs : basse,
  moyenne, haute ;
- à hauteur moyenne, téléphone incliné vers le bas, la droite, le haut, la
  gauche.

### Deux références, qui encadrent la vérité

Le taux réel d'un papier se mesure sur la photo du papier seul, de deux
façons :

- **le théorique nettoyé** : bleu ÷ (bleu + vert), par comptage des
  couleurs. Il exclut le bord blanc laissé par la découpe du papier le long
  des nervures. Il est juste pour les cellules vidées, mais trop haut pour
  les trous centraux ;
- **la référence recalée** : le modèle est recalé sur la photo du papier
  seul et le bleu est compté dans ses cellules. Le bord blanc de découpe y
  compte comme intact. Elle est juste pour les trous centraux (sur un vrai
  avatar, la bio va jusqu'à la nervure), mais trop basse pour les cellules
  vidées (93,5 % pour le papier 100).

Une méthode n'est vraiment meilleure qu'une autre que si elle l'est par
rapport aux deux références.

### Écart moyen selon la largeur

![Écart moyen selon l'érosion, deux références](images/erosion/fig10_balayage.png)

*Figure 10. Écart absolu moyen sur les 70 photos, selon la largeur
d'érosion, pour les quatre méthodes essayées. À 0 px, toutes valent 8,4
(théorique) et 4,2 (référence recalée).*

| Réglage | Écart avec le théorique | Écart avec la référence recalée |
|---|---|---|
| Sans correction | 8,42 | 4,23 |
| Érosion seule, 50 px (réglage précédent) | 2,03 | 3,71 |
| Érosion seule, 60 px | 1,96 | 4,45 |
| Taux par cellule, 60 px | 1,89 | 2,88 |
| **Taux par cellule, 70 px (retenu)** | **1,54** | **3,33** |
| Taux par cellule, 80 px | 1,40 | 3,88 |

À largeur égale, à partir de 60 px, le taux par cellule fait mieux que
l'érosion seule par rapport aux deux références. Le réglage retenu, 70 px,
fait mieux que l'ancien réglage (érosion seule à 50 px) sur les deux. Au-delà
de 70 px, le gain sur le théorique est faible et l'écart avec la référence
recalée grandit : les trous des papiers 1 et 5 touchent plus souvent le bord
du cœur.

Dans le panneau de droite, le prolongement et les bandes fines paraissent
bons. C'est un effet de la référence recalée, qui compte le bord blanc du
papier comme intact et favorise donc les méthodes qui gardent la bande
intacte. Sur le papier 100, où la vérité ne fait aucun doute, ces méthodes
sont les plus mauvaises (section 8).

### Selon la prise de vue

Écart absolu moyen avec le théorique nettoyé (points, 10 papiers) :

| Réglage | Bas | Moyenne | Haute | Inclinée bas | Inclinée droite | Inclinée haut | Inclinée gauche |
|---|---|---|---|---|---|---|---|
| Sans correction | 7,4 | 5,8 | 8,8 | 7,0 | 9,8 | 8,6 | 11,6 |
| Érosion seule, 50 px | 1,5 | 1,1 | 1,2 | 1,2 | 3,0 | 2,2 | 4,2 |
| Taux par cellule, 70 px | 0,8 | 1,0 | 1,9 | 0,9 | 2,2 | 1,4 | 2,6 |

Les inclinaisons latérales restent les prises de vue les plus difficiles,
mais leur écart baisse d'environ un tiers. La hauteur haute est un peu moins
bonne qu'avec l'érosion seule. C'est la prise de vue où l'avatar est le plus
petit sur la photo (641 px de haut) ; la cause n'a pas été recherchée.

### Selon le papier

Pourcentage mesuré, moyenne des photos à plat | moyenne des photos
inclinées :

| Papier | Théorique | Référence recalée | Sans correction | Érosion seule 50 px | Taux par cellule 70 px |
|---|---|---|---|---|---|
| 1 (trous centraux) | 15,2 | 13,0 | 12,0 \| 12,6 | 16,4 \| 17,2 | 12,3 \| 13,7 |
| 5 (trous centraux) | 12,9 | 12,1 | 10,2 \| 11,3 | 13,9 \| 15,3 | 12,7 \| 13,6 |
| 30 | 31,7 | 28,8 | 27,0 \| 26,0 | 32,4 \| 31,9 | 30,8 \| 31,5 |
| 50 | 51,7 | 46,2 | 42,8 \| 40,6 | 49,6 \| 47,4 | 49,9 \| 48,7 |
| 100 | 100 | 93,5 | 86,0 \| 75,3 | 99,0 \| 91,7 | 99,9 \| 95,4 |

![Écart par papier, entre les deux références](images/erosion/fig11_series.png)

*Figure 11. Écart avec le théorique nettoyé pour chaque papier. La bande
grise va de la référence recalée au théorique : une mesure juste tombe
dedans. L'érosion seule (ronds) sort à droite pour les papiers 1 et 5,
troués au centre. Le taux par cellule (losanges) les ramène dans la bande ou
juste à côté, et rapproche le papier 100 incliné de 100 %.*

## 8. Pistes abandonnées

### Le prolongement du bord du cœur

**Principe.** Au lieu de décider pour toute la cellule, chaque pixel de la
bande prend l'état du pixel du cœur le plus proche : disparu si le fond y est
visible, intact sinon. L'idée était de suivre la forme de chaque trou au
plus près.

**Pourquoi il échoue.** Quand la bande claire est plus large que l'érosion,
le bord du cœur tombe encore dans la bande et paraît intact. Le prolongement
recopie alors ce mince liseré intact sur toute la largeur de la bande en
face. Un liseré de quelques pixels décide d'une bande entière, là où
l'érosion seule ne le comptait que pour sa propre surface (figure 8, en
bas).

![Le prolongement sur un avatar vide réel](images/erosion/fig12_prolongement_reel.png)

*Figure 12. L'avatar vide réel `tests/images/Forme_bio_vide.png`, érosion de
50 px. Par endroits, la bande claire dépasse 50 px : le bord du cœur reste
clair (blanc), et le prolongement garde intacte toute la bande en face
(jaune). Résultat : 91,1 % au lieu de 97,9 % avec l'érosion seule.*

Il faut monter à 80 px pour retrouver 99 % sur cet avatar. Sur le papier 100,
même à 80 px, les photos inclinées restent bien plus basses qu'avec le taux
par cellule à 70 px :

| Papier 100 | Inclinée bas | Inclinée droite | Inclinée haut | Inclinée gauche |
|---|---|---|---|---|
| Prolongement, 80 px | 99,3 | 91,6 | 89,2 | 81,6 |
| Taux par cellule, 70 px | 99,9 | 96,3 | 95,9 | 89,5 |

Sur les trous centraux, le prolongement donnait des valeurs proches de
celles du taux par cellule (papier 1 à plat : 12,7 à 13,2 % contre 12,3 %).
Il n'apportait donc rien de plus, et il échoue sur le cas
qu'il devait le mieux traiter, les photos inclinées. Il a été retiré du code.

### Les bandes fines

`LARGEUR_BANDE_FINE_PX` requalifie en disparu les bandes intactes plus fines
qu'une largeur donnée qui bordent le fond visible. Sur la série du
1er décembre, elle reste moins bonne que l'érosion seule à toutes les
largeurs (2,7 points au mieux, à 80 px). Des points de fond le long du bord
de cellules intactes déclenchent des requalifications à tort. L'option reste
dans le code, désactivée (0) par défaut.

### Une érosion selon le taux global

L'érosion aurait pu dépendre du taux de dégradation de l'avatar : faible pour
un avatar peu dégradé, forte pour un avatar très dégradé. Cette piste n'a pas
été essayée. Un même taux peut venir d'une cellule vidée jusqu'aux nervures
(avec bande claire) ou de petits trous dans toutes les cellules (sans bande).
Le taux par cellule fait ce choix là où il compte, cellule par cellule.

## 9. Limites du taux par cellule

1. **Les photos inclinées sur le côté restent sous-estimées.** D'un côté de
   l'avatar, la bande claire dépasse 70 px, et sa partie au-delà du cœur
   compte intacte (le liseré vert de la figure 13). Le papier 100 incliné
   vers la gauche lit 89,5 %. Une prise de vue parallèle à la table reste la
   meilleure correction.

2. **Un trou qui touche le bord du cœur fait basculer toute la cellule.** La
   cellule prend alors le taux du cœur, et le trou est un peu surestimé,
   comme avec l'érosion seule. C'est le cas d'un trou qui grandit et
   approche d'une nervure.

3. **Un seul pixel de fond au bord du cœur suffit.** Un faux « fond visible »
   (reflet, terre de couleur proche) au bord du cœur fait passer la cellule
   au taux du cœur. Pour cette cellule, la mesure revient alors à celle de
   l'érosion seule.

4. **Un trou situé dans la bande, sans toucher le cœur, est compté tel qu'on
   le voit.** La paroi du squelette en cache une partie : il est sous-estimé.
   Avec l'érosion seule, il n'était pas vu du tout (limite 2 de la section 5).

5. **La largeur de 70 px est réglée sur papier.** Le bord blanc de découpe du
   papier élargit la bande claire (limite 5 de la section 5). La valeur doit
   être vérifiée sur des avatars réels.

## 10. Effet de la résolution de la photo

### Ce qui dépend de la résolution, et ce qui n'en dépend pas

La largeur d'érosion est fixée en pixels du modèle, puis projetée sur la
photo avec le recalage. Elle suit donc la taille de l'avatar sur la photo,
pas la résolution du fichier : 70 px du modèle font toujours 1,3 % de la
hauteur de l'avatar. Sur une photo où l'avatar fait 2 000 px de haut, cela
représente environ 26 px ; sur une photo où il en fait 250, environ 3 px.

D'autres effets, eux, se comptent en pixels de la photo et ne suivent pas la
taille de l'avatar :

- le flou des bords et le halo de la compression JPEG, sur 1 à 3 px ;
- les petits nettoyages morphologiques de la segmentation (3 × 3 px) ;
- le bord du cœur qui décide du taux de chaque cellule (3 × 3 px).

Quand l'avatar est petit sur la photo, ces quelques pixels pèsent plus
lourd par rapport à la cellule. La bande claire paraît alors plus large, en
proportion, que sur une photo bien définie, et l'érosion la couvre moins
bien.

### Le test

Les 70 photos papier du 1er décembre ont été réduites pour que l'avatar y
fasse 1 400, 1 000, 700, 500, 350 puis 250 px de haut. Sur les photos
d'origine, il en fait de 1 400 à 3 300. Chaque réduction moyenne les pixels
voisins puis réenregistre en JPEG (qualité 92) : elle imite un capteur moins
défini ou un avatar photographié de plus loin. Une photo n'est réduite que si
l'avatar y dépasse la taille visée : les moyennes ci-dessous portent sur les
43 photos présentes à toutes les tailles.

![Effet de la résolution](images/erosion/fig14_resolution.png)

*Figure 14. À gauche, le papier 100 incliné vers la gauche (la photo la plus
touchée), à pleine résolution puis réduit à 250 px de haut, réglages par
défaut. La bande verte comptée intacte s'élargit. À droite, écart absolu
moyen au théorique selon la hauteur de l'avatar sur la photo.*

### Résultats

Avec les réglages par défaut (taux par cellule, 70 px) :

| Hauteur de l'avatar (px) | origine | 1 400 | 1 000 | 700 | 500 | 350 | 250 |
|---|---|---|---|---|---|---|---|
| Écart absolu moyen au théorique | 1,49 | 1,59 | 1,60 | 1,78 | 1,92 | 2,13 | 2,69 |
| Variation moyenne par rapport à l'origine | — | −0,06 | −0,15 | −0,28 | −0,45 | −0,72 | −1,25 |
| Plus grande variation sur une photo | — | 1,3 | 0,8 | 1,6 | 2,5 | 4,6 | 7,1 |

- **Le recalage ne bouge pas.** Aucun échec, et l'IoU moyen reste entre
  0,971 et 0,972 à toutes les tailles. Seul le comptage des pixels change.
- **La mesure glisse vers la sous-estimation.** Peu jusqu'à 700 px (−0,3
  point en moyenne), puis plus vite : −1,25 point à 250 px. Le papier 100
  passe de 97,3 % à 94,6 % en moyenne ; les papiers 0 restent à 0 %.
- **La résolution aggrave l'inclinaison.** À 250 px, les photos à plat
  perdent 0,5 point en moyenne, les photos inclinées 1,2 point. Les trois plus
  fortes baisses sont celles du papier 100 incliné (−7,1, −4,7 et −3,9
  points) : la bande y dépassait déjà 70 px à pleine résolution.
- **La largeur idéale augmente un peu.** À 250 px, 90 px font mieux que 70
  (1,92 contre 2,69 point). Jusqu'à 1 000 px, les deux se valent.

### Ce qu'on en retient

- Au-dessus de 700 px de haut pour l'avatar, la résolution est négligeable
  devant les autres causes d'écart (inclinaison, choix de la référence).
- En dessous de 500 px, la mesure sous-estime d'environ un point de plus.
  Une érosion qui grandirait quand l'avatar rapetisse corrigerait une partie
  de la dérive. Ce n'est pas utile tant que les photos restent bien définies.
- Le test n'imite ni le flou de mise au point ni le bougé : une photo floue à
  pleine résolution peut perdre davantage.
- Point de vigilance pour les versions téléphone et serveur : si l'image est
  réduite avant l'analyse pour gagner du temps, garder l'avatar au-dessus
  d'environ 700 px de haut.

## 11. Utilisation

- **Dans l'interface :** fenêtre Paramètres, section Verdict, curseur
  « Érosion cellules (px modèle) » et case « Taux par cellule ». Le bouton
  « ▶ Test » relance l'analyse de la photo affichée avec les nouveaux
  réglages.
- **Valeurs par défaut :** `EROSION_CELLULES_PX` (0, désactivée ; 70 retenu) et
  `TAUX_PAR_CELLULE` (activé) dans `avatar_sol/_defaults.py`. Sans érosion (0 px), le taux par
  cellule n'a pas d'effet.
- **Contrôle sur papiers :** un script de contrôle (non publié) mesure les
  avatars papier sans correction, puis pour
  l'érosion seule, les bandes fines et le taux par cellule, de 10 à 80 px.
  Il écrit `references.csv` et `photos.csv` (tous les écarts) dans
  `output/Controle_papier/`, avec les images annotées dans `base/`,
  `erosion_<N>/`, `bandes_<N>/` et `par_cellule_<N>/`.

Dans le code : `modele.eroder_cellules` (étapes 2 et 3),
`modele.cellules_mesurees` (cache par valeur), `verdict.verdict_image`
(érosion seule) et `verdict.verdict_par_cellule` (taux par cellule),
appelés depuis `pipeline._mesurer_et_annoter`.
