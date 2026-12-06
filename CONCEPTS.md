# Concepts

> Shared domain vocabulary for this project — entities, named processes, and status concepts with project-specific meaning. Seeded with core domain vocabulary, then accretes as ce-compound and ce-compound-refresh process learnings; direct edits are fine. Glossary only, not a spec or catch-all.

## Avatar et recalage

### Avatar
Feuille artificielle enterrée puis photographiée, dont on mesure la part biodégradable disparue ; elle se compose d'un squelette et de cellules.

### Squelette
Le contour et les nervures rigides de l'avatar, qui ne disparaissent jamais.

### Cellule
Une partie biodégradable de l'avatar, située entre les nervures, susceptible de disparaître.

### Modèle
L'image de référence de l'avatar neuf, qui donne la géométrie exacte du squelette et des cellules ; on l'aligne sur chaque photo au lieu de détecter la forme dans la photo.

### Silhouette
La forme pleine de l'avatar, trous bouchés, qu'elle vienne du modèle ou d'une photo ; c'est elle qui porte le recalage, car le contour extérieur ne disparaît jamais.

### Recalage
L'alignement du modèle sur une photo par une similitude (rotation, échelle uniforme, translation), sans déformation du modèle.

Un recalage dont les silhouettes se recouvrent trop peu est rejeté plutôt que mesuré : un calage faux donnerait un pourcentage plausible mais faux. L'orientation de l'avatar sur la photo est libre, y compris pointe en bas, et le recalage doit donner le même résultat dans tous les cas.
