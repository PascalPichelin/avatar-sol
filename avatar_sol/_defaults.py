# avatar_sol/_defaults.py
"""Valeurs par défaut des constantes calibrables du pipeline.

Source unique de vérité : c'est ici qu'on change un défaut.
Importé par les modules (initialisation au chargement) et par Config
(valeurs par défaut des champs).
"""

# ── Segmentation ──────────────────────────────────────────────────────────────
# Tolérance angulaire (unités OpenCV, 1 unité = 2°) autour de la teinte
# médiane du fond. 20 ≈ 40° : large pour les variations d'éclairage,
# assez serré pour ne pas capter la bio.
TOLERANCE_TEINTE_FOND: int = 20

# Plancher absolu de saturation : un pixel en dessous n'est jamais classé fond
# quelle que soit l'auto-calibration. Exclut le plastique blanc (S ≈ 0–20).
SATURATION_MIN_FOND: int = 30

# Luminance minimale (canal V de HSV) pour être candidat fond.
# Exclut la terre très foncée dont la teinte HSV est peu fiable.
VALEUR_MIN_FOND: int = 20

# Ratio maximal du masque avatar sur l'image entière au-delà duquel on
# déclare la segmentation échouée. Sépare deux populations mesurées sur le
# corpus : les cadrages serrés légitimes plafonnent à 0.43, tandis que les
# fonds non discriminables (fond blanc ou très peu saturé) partent de 0.73.
# À ne pas confondre avec le seuil interne d'Otsu de segmentation.py, qui
# déclenche la correction par les bords et ne rejette rien.
RATIO_MASQUE_MAX_ACCEPTE: float = 0.55

# ── Recalage ──────────────────────────────────────────────────────────────────
# IoU minimal accepté en sortie de recalage ; en dessous → EchecRecalage.
# Avec le recalage par similitude, mesuré sur 44 photos : calages corrects
# 0,948–0,993 ; silhouettes tronquées (plastique translucide non capté,
# tests/images/deformation) 0,797–0,923. Le seuil passe entre les deux.
IOU_MIN_ACCEPTABLE: float = 0.93

# Côté maximal (px) pour le downsample avant ECC.
TAILLE_RECALAGE_PX: int = 512

# ── Verdict ───────────────────────────────────────────────────────────────────
# Bande retirée au bord de chaque cellule avant mesure, en pixels du PNG modèle
# (5396 px de haut, fichier du fabricant). 0 : la zone mesurée est exactement
# le vert du PNG. Une bande claire borde les nervures sur les photos :
# Forme_bio_vide lit 84,5 % à 0 px, 97,9 % à 50 px. Sur les avatars papier
# (contrôle sur papier, série du 2026-12-01), 70 px avec le taux par
# cellule donne l'écart moyen le plus faible. Valeur à confirmer sur des
# avatars réels : désactivée par défaut depuis le 2026-12-06 (0 px), elle
# coûte aussi ~0,5 s au lancement. Voir docs/methode-erosion-cellules.md.
EROSION_CELLULES_PX: int = 0

# Avec une érosion > 0, taux choisi cellule par cellule : taux du cœur si son
# fond visible atteint son bord, taux de la cellule entière sinon (trous
# centraux, bande encore intacte autour). Chaque cellule pèse son aire entière.
# False : la bande est écartée et le taux est celui des cœurs réunis, ce qui
# surestime les trous centraux.
TAUX_PAR_CELLULE: bool = True

# Requalifie en « disparu » les îlots intacts entièrement cernés de fond
# visible (terre, débris tombés dans une zone disparue). Les îlots sont alors
# comptés et affichés comme n'importe quel pixel disparu.
CORRIGER_ILOTS_ISOLES: bool = True

# Requalifie en « disparu » les bandes intactes plus fines que cette largeur
# (px du PNG modèle) qui bordent le fond visible : paroi du squelette
# transparent vue de biais dans une cellule disparue. 0 désactive.
LARGEUR_BANDE_FINE_PX: int = 0

# Mode test : une image rejetée (masque trop grand, IoU trop bas) est quand
# même mesurée et annotée sous `<nom>_error.<ext>`, pour comprendre le rejet.
# Le résultat et la ligne CSV restent ceux du rejet.
TRAITER_IMAGES_REJETEES: bool = False

# ── Visualisation ─────────────────────────────────────────────────────────────
# Niveau de transparence du highlight (0 = invisible, 1 = opaque).
ALPHA_OVERLAY: float = 0.70
