---
Title: Recherche : catalogue SQLite local et cache de vignettes
Type: research
Status: resolved
Blocked by:
---

## Question

Définir le schéma SQLite du catalogue (photos, notes, tags, historique, corbeille, sessions, vignettes), le scan incrémental (mtime/taille/hash), les migrations de schéma, les performances pour 10k–50k photos, l'emplacement (`~/.cache/photo_sort/catalog.sqlite3`), et la stratégie de cache de vignettes (taille, clé, éviction, génération Pillow/QImageReader). Fournir un squelette d'API et les pièges.

## Answer

- **Schéma v1 (`PRAGMA user_version = 1`)** : `meta`, `photos` (path, folder, name, ext, size_bytes, mtime_ns, inode, device, width, height, taken_at, date_source, EXIF, phash, state active/missing/trashed, last_scan_id), `notes` (rating 0–5, color_label, favorite, comment, updated_at, sidecar_dirty, sidecar_mtime_ns/size), `tags` + `photo_tags`, `sessions`, `history` (append-only, `undone_at`, `session_id`), `trash`, `thumbnails` (photo_id, size_px 256/512, key, rel_path, format, bytes, last_used_at, hits). Index composites `(folder, taken_at DESC, id DESC)`, `(state, taken_at DESC, id DESC)`, `(device, inode, size_bytes)`, `(phash)`, `(rating)` partiel.
- **Migrations** : source de vérité `PRAGMA user_version`, liste ordonnée `MIGRATIONS`, chaque migration dans `BEGIN IMMEDIATE` + `foreign_key_check`, sauvegarde `backup()` avant, `executescript()` commit implicitement (à éviter au milieu), `PRAGMA foreign_keys` par connexion.
- **Scan incrémental** : `os.scandir` récursif (prune `.*`, `._*`, trash), chemins absolus normalisés ; diff par `(size_bytes, mtime_ns, inode)` ; déplacements via `(device, inode, size_bytes)` puis fallback `(size_bytes, phash)` en conservant `id` ; disparus → `state='missing'` (jamais de DELETE auto) ; lots de 500–1000 ; pas de passe « disparus » si scan annulé. Mesures 10k : marche+stat 32–41 ms, diff 4,8 ms, mutations 9,8 ms, insertion initiale 211 ms ; build 50k 1,89 s (21,2 MiB).
- **Requêtes** : grille par défaut 0,43 ms (10k) / 0,56 ms (50k) ; filtre note 0,86/1,84 ms ; dossier 0,24 ms avec index composite ; tag via `IN (SELECT …)` 1,74–2,07 ms ; pagination **keyset** 0,31/0,47 ms (pas OFFSET profond) ; `COUNT` filtré ~30 ms à 50k → débouncer ; `ANALYZE` après scan ; FTS5 optionnel (fallback LIKE).
- **Emplacement / intégrité** : base `~/.cache/photo_sort/catalog.sqlite3`, vignettes `~/.cache/photo_sort/thumbs/{2 hex}/{clé}.webp`, surcharge `PHOTO_SORT_CACHE_DIR` ; pragmas `foreign_keys=ON`, `journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=5000`, `temp_store=MEMORY` ; `wal_checkpoint(TRUNCATE)` à la fermeture ; `quick_check` seulement après arrêt sale ; une connexion par thread.
- **Vignettes** : clé `sha1(f"{photo_id}:{mtime_ns}:{size_bytes}:{size_px}:{THUMB_VERSION}")[:24]` ; **256 px WebP q80** pour la grille (~8,8 Ko, 28 ms Qt / 52 ms Pillow), **512 px à la demande** pour la loupe (~28 Ko, 74 ms Qt) ; génération `QImageReader` (autoTransform + scaledSize calculé depuis `reader.size()`) avec fallback Pillow (`draft`, `exif_transpose`, `thumbnail`, WebP q80) pour HEIC/erreurs ; écriture atomique ; pool 2–4 workers ; éviction LRU budget 512 Mo (256 prioritaire, 512 évincée d'abord) ; sweep des orphelins.
- **API** : `Catalog(db_path, thumbs_dir)`, `scan(root, progress, should_cancel) -> ScanStats`, `upsert_photo`, `update_photo_meta`, `query(filters, sort, limit, after)`, `count`, `get_photo`, `set_rating`, `set_tags`, `add_tag`, `list_tags`, `begin_session`/`end_session`, `record_history`, `history`, `undo_last`, `trash_photo`/`restore_trash`/`purge_trash`/`list_trash`, `thumb_path`/`register_thumb`/`touch_thumbs`/`evict_thumbs`/`sweep_orphan_thumbs`.
- **Pièges** : `setScaledSize(QSize(256,256))` déforme (calculer le ratio) ; `autoTransform` faux par défaut ; HEIC non décodé par Qt ; `WITHOUT ROWID` + `INTEGER PRIMARY KEY` auto = erreur ; inode réutilisable ; notes = sidecar source de vérité, catalogue = index/cache ; `COUNT`/OFFSET profonds coûteux ; pas de `json_valid` en CHECK sur SQLite ancien.
