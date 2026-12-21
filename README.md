# photo_sort

A desktop application to clean up, rename, and rank photo collections.

## Features

1. **Duplicate Deleter** — Finds visually similar photos with perceptual hashing (pHash), groups them transitively (A~B and B~C puts A, B and C in one group), and shows the best photo next to each duplicate. Keep the best, keep the whole group, delete one duplicate, or delete the group; deleted files go to `_photo_sort_trash` (never permanently removed).
2. **Name Normaliser** — Flattens photos from subfolders into the root folder and renames them to `YYYY_MM_DD_ID` using EXIF dates (falling back to file dates). A mandatory preview shows every move before anything happens; each session writes a `.photo_sort_manifest.json` manifest so the last run can be undone.
3. **Photo Ranker** — Scroll through photos one by one and rate them with keys `1`–`5`. Ratings are prepended to the filename as `$` prefixes (e.g. `$$$_2023_10_25_1.jpg`); `0` clears a rating. Non-dated names keep their original stem (`$$_vacation.jpg`).

## Requirements

- Python ≥ 3.10
- PyQt6 ≥ 6.5
- Pillow ≥ 10, imagehash, NumPy
- Optional: `pillow-heif` for HEIC/HEIF support (`pip install -e ".[heic]"`)

## Install and run

```bash
python3 -m venv venv
source venv/bin/activate
pip install -e ".[heic]"
python3 photo_sort.py
```

Or, with the quick-start requirements file:

```bash
pip install -r requirements.txt
python3 photo_sort.py
```

## Keyboard shortcuts

**Global**

- `Ctrl+O` — select a folder (drag & drop also works)
- `Ctrl+1` / `Ctrl+2` / `Ctrl+3` — switch mode

**Duplicate Deleter**

- `↑` / `←` — previous group
- `K` — keep best (move the other members to trash)
- `B` — keep all (remember the group so it is skipped next time)
- `→` — delete the current duplicate
- `D` — delete the whole group

**Photo Ranker**

- `1`–`5` — rate and move to the next photo
- `0` — clear the rating
- `←` — previous photo
- `→` — skip

## How it works

- **Trash**: deletions move files to `_photo_sort_trash/` inside the selected folder, with collision suffixes (`_1`, `_2`…). The trash folder is skipped by every scan.
- **Normalisation manifest**: `.photo_sort_manifest.json` in the selected folder records each session's `old → new` moves; **Undo Last** reverses the most recent session.
- **Duplicate cache**: pHash values are cached in `~/.cache/photo_sort/hashes.sqlite3`, keyed by path, mtime and size. The threshold (0–10, default 5) is stored in `QSettings` under `duplicates/threshold`.
- **Image display**: EXIF orientation is applied, JPEG/TIFF are decoded at display size, and HEIC/HEIF are decoded through `pillow-heif`. Loading happens off the UI thread with a small LRU cache.
- **Logging**: `~/.cache/photo_sort/photo_sort.log` and the console.

## Tests

```bash
pip install -e ".[dev,heic]"
QT_QPA_PLATFORM=offscreen pytest -q
```

The suite covers the core module (dates, traversal, idempotent normalisation, manifest/undo, rating, duplicate grouping, hash cache) and the UI flows (orientation, HEIC, ranker navigation, duplicate groups, folder changes). Manual scenarios are listed in `docs/manual-scenarios.md`.

## Project layout

```
photo_sort.py      PyQt6 UI, workers, image loader
core.py            Qt-free logic: traversal, dates, normalisation, rating, hashing, duplicates
tests/             pytest suite (core + offscreen UI)
docs/              agent docs and manual scenarios
```

## Limitations

- RAW files and videos are not supported.
- HEIC/HEIF requires the optional `pillow-heif` extra.
- A very large PNG (above Qt's 256 MB decoded-image allocation limit) may fail to display.
- The interface is in English.

## License

MIT — see [LICENSE](LICENSE).
