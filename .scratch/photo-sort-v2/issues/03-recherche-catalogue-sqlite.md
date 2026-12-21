---
Title: Recherche : catalogue SQLite local et cache de vignettes
Type: research
Status: open
Blocked by:
---

## Question

Définir le schéma SQLite du catalogue (photos, notes, tags, historique, corbeille, sessions, vignettes), le scan incrémental (mtime/taille/hash), les migrations de schéma, les performances pour 10k–50k photos, l'emplacement (`~/.cache/photo_sort/catalog.sqlite3`), et la stratégie de cache de vignettes (taille, clé, éviction, génération Pillow/QImageReader). Fournir un squelette d'API et les pièges.
