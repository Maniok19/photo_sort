---
Title: Grille de vignettes : filtres, tri, multi-sélection, actions par lot
Type: grilling
Status: resolved
Blocked by: 04, 06
---

## Question

À partir de la recherche 04 et du modèle de données, décider le comportement de la grille : filtres (note, couleur, date, format, doublons, non notées), tri, multi-sélection (Ctrl/Shift), notation clavier depuis la grille, actions par lot (noter, taguer, corbeille, export), double-clic vers la loupe, et reprise de session.

## Answer

- **Densité** : grille adaptative 4–6 colonnes, vignettes 160–220 px (cellule selon DPR).
- **Tri par défaut** : date de prise décroissante ; tri alternatif nom (naturel), note, taille, date d'ajout.
- **Filtres** : note, couleur, favori, plage de dates, format, dossier, doublons, non notées, tags.
- **Sélection** : multi-sélection Ctrl/Shift/Ctrl+A, navigation clavier (flèches, Home/End, PageDown), restauration de l'item courant après reset (`scrollTo`).
- **Notation clavier** : `0`–`5`, `F` favori, `P`/`X` (choisir/rejeter) depuis la grille.
- **Actions par lot** : noter, taguer, corbeille, export ; double-clic → mode culling ; reprise de session (filtre, tri, position).
- **Implémentation** : `QListView` IconMode + `QAbstractListModel` + `QStyledItemDelegate`, filtre/tri Python, `QThreadPool(3)` + `QRunnable`, cache disque 256 px WebP, `uniformItemSizes` + `sizeHint` constant, `wanted`/`skipped` pour ne pas décoder hors écran.
