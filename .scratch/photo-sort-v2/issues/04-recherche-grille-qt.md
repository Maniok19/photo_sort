---
Title: Recherche : grille de vignettes virtualisée en PyQt6
Type: research
Status: resolved
Blocked by:
---

## Question

Établir la meilleure implémentation PyQt6 pour une grille de 10k vignettes fluide : `QListView` + `QAbstractListModel` + `QStyledItemDelegate` (ou `QListWidget`), chargement asynchrone des vignettes, cache LRU, multi-sélection, navigation clavier, drag & drop, overlay de note, et pièges de performance. Fournir un squelette minimal testable.

## Answer

**Recommandation : `QListView` (IconMode) + `QAbstractListModel` custom + `QStyledItemDelegate`, filtre/tri en Python (pas de `QSortFilterProxyModel`), `QThreadPool(3)` + `QRunnable` pour les vignettes (`QImage` dans le worker, `QPixmap` dans le modèle), cache LRU dans le modèle.**

- **Comparatif 10k items (offscreen)** : construction 2,8 ms (QListView+modèle+délégué) vs 51,8 ms (QListWidget) vs 148–174 ms (QGraphicsView) ; RSS +12,7 Mo vs +19,9 Mo vs +34,1 Mo ; tri/filtre et accessibilité natifs.
- **Tri/filtre** : modèle custom `apply_query()` + reset (0,9 ms tri / 11,3 ms reset) vs `QSortFilterProxyModel` + `lessThan` Python (147 ms tri, 293 ms pour deux invalidations 10k→5k→10k) ; le reset perd `currentIndex`/sélection → restaurer par `id` ; `scrollTo(current, EnsureVisible)`.
- **Pièges** : `uniformItemSizes(True)` + `sizeHint` constant obligatoires (sinon 10 001 appels par reset, resize 185 ms → 1 s) ; `Batched` laisse la grille incomplète ; `IconMode` met `movement=Free` par défaut ; `gridSize` ignore `spacing`.
- **Chargement** : `QImageReader.setScaledSize` 6,5 ms/image vs 122,5 ms en plein décodage 4K (×19) ; pool 4 threads 5,9 ms/image ; `QPixmap.fromImage` sur le thread GUI (0,001 ms) ; `wanted`/`skipped` pour ne pas décoder hors écran (66 décodées sur 360 en scroll rapide).
- **Interactions vérifiées** : Ctrl/Shift/Ctrl+A, flèches/Home/End/PageDown, Shift+flèche, `0–5` et `F` ; drag sortant `text/uri-list` même avec `Movement.Static` ; dépôt d'URLs (dossiers dépliés, texte refusé) ; pas de réordonnancement interne (`moveRows` = False).
- **Accessibilité** : `QAccessible` absent de PyQt6 6.12.1 ; utiliser `accessibleName`/`accessibleDescription` + `AccessibleTextRole` ; test Orca manuel à prévoir.
- **Squelette** : `/home/m/.hermes/cache/scratch/grille-recherche/photo_grid.py` (698 l.) + `tests_photo_grid.py` (23 passed) ; à brancher au ticket 07 : cache disque du ticket 03, clé `mtime_ns`, HEIC via `pillow-heif`, tri naturel (`IMG_2` avant `IMG_10`), taille de cellule selon DPR, `scrollTo` de l'item courant.
- **Sources** : docs Qt 6 (`qlistview`, `qabstractitemview`, `qimagereader`, `qsortfilterproxymodel`, `model-view-programming`, `threads-modules`).
