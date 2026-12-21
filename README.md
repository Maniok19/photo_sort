# photo_sort v2

Application desktop **française** de tri de photos personnelles : locale, non destructive, pensée pour quelques milliers d'images.

## Fonctionnalités

1. **Accueil** — assistant en 6 étapes (Importer → Dédoublonner → Corriger les dates → Normaliser → Classer → Exporter), statistiques du catalogue, glisser-déposer d'un dossier.
2. **Grille** — vignettes virtualisées (QListView + modèle + délégué), recherche, filtres (note, couleur, favori, doublons), tri (date de prise, nom, note, taille, ajout), multi-sélection, actions par lot (noter 0–5, couleur, favori, taguer, corriger les dates, corbeille, exporter), double-clic → culling.
3. **Culling plein écran** — grande image avec zoom/pan (molette, glisser, double-clic fit/100 %), bande de vignettes, panneau EXIF repliable, comparaison 2 à 4 photos avec zoom synchronisé, raccourcis `0`–`5`, `P`, `X`, `F`, `←`/`→`, `Échap`.
4. **Doublons** — pHash + groupes transitifs, meilleur gardien à gauche, actions garder le meilleur / tout garder / supprimer ce doublon / supprimer le groupe, seuil réglable, cache SQLite des hashes.
5. **Normalisation** — aperçu obligatoire (N modifications, dates min/max, conflits, dossiers vidés, exclusion ligne par ligne), renommage `YYYY_MM_DD_N`, manifeste `.photo_sort_manifest.json`, annulation du dernier lot.
6. **Corbeille** — corbeille applicative (`~/.cache/photo_sort/trash`), restauration, vidage, taille totale, undo global du dernier lot, toasts « Annuler ».
7. **Export** — CSV (notes, tags, dates, dimensions) ou dossiers par note/date, préfixe `$` optionnel, copie par défaut ou déplacement.
8. **Réglages** — thème sombre (défaut) ou clair, taille de police, seuil de doublons, migration des notations `$`, export.
9. **Non destructif** — les notes, couleurs, tags, favoris et dates corrigées vivent dans un sidecar JSON `photo.jpg.photo_sort.json` ; le catalogue SQLite (`~/.cache/photo_sort/catalog.sqlite3`) n'est qu'un index/cache reconstruit au scan.

## Prérequis

- Python ≥ 3.10
- PyQt6 ≥ 6.5, Pillow ≥ 10, imagehash, NumPy
- Optionnel : `pillow-heif` pour HEIC/HEIF (`pip install -e ".[heic]"`)

## Installation et lancement

```bash
python3 -m venv venv
source venv/bin/activate
pip install -e ".[heic]"
python3 photo_sort.py
```

Ou avec le fichier de démarrage rapide :

```bash
pip install -r requirements.txt
python3 photo_sort.py
```

## Raccourcis clavier

**Global**

- `Ctrl+O` — choisir un dossier (le glisser-déposer fonctionne aussi)
- `Ctrl+1` … `Ctrl+5` — Accueil, Grille, Doublons, Normaliser, Corbeille
- `F5` — rescanner le dossier
- `Ctrl+Z` — annuler le dernier lot (corbeille, notation, dates)
- `?` — aide des raccourcis

**Grille**

- `0`–`5` — noter la sélection
- `F` — basculer favori
- `Suppr` — mettre la sélection à la corbeille
- `Entrée` / double-clic — ouvrir le culling

**Culling**

- `←` / `→` — photo précédente / suivante
- `0`–`5` — noter et avancer
- `P` — noter 5 et avancer
- `X` — rejeter (note 0 + couleur rouge)
- `F` — favori
- `Échap` — retour à la grille

**Doublons**

- `↑` / `←` — groupe précédent
- `K` — garder le meilleur
- `B` — tout garder (groupe ignoré au prochain scan)
- `→` — supprimer le doublon courant
- `D` — supprimer le groupe

## Fonctionnement

- **Sidecar** : `photo.jpg.photo_sort.json` contient `version`, `rating` (0–5), `color`, `tags`, `favorite`, `date`, `date_source`, `updated`. Écriture atomique (fichier temporaire + `fsync` + `os.replace`), clés inconnues conservées, sidecar corrompu jamais écrasé.
- **Catalogue** : SQLite `~/.cache/photo_sort/catalog.sqlite3`, migrations par `PRAGMA user_version`, scan incrémental, index composites, historique append-only, vignettes 256 px WebP q80 + 512 px à la demande (budget LRU 512 Mo).
- **Corbeille** : `~/.cache/photo_sort/trash`, avec restauration et vidage depuis l'écran Corbeille.
- **Normalisation** : manifeste `.photo_sort_manifest.json` dans le dossier choisi, annulation du dernier lot ; les sidecars suivent leur photo.
- **Doublons** : hashes pHash en cache dans `~/.cache/photo_sort/hashes.sqlite3` (clé chemin + mtime + taille), seuil 0–10 (défaut 5).
- **Affichage** : orientation EXIF appliquée, décodage à la taille d'affichage, HEIC via `pillow-heif`, chargement hors thread UI avec cache LRU.
- **Journal** : `~/.cache/photo_sort/photo_sort.log` et console.
- **Variable d'environnement** : `PHOTO_SORT_CACHE_DIR` déplace le dossier de cache (catalogue, vignettes, corbeille, hashes).

## Tests

```bash
pip install -e ".[dev,heic]"
QT_QPA_PLATFORM=offscreen pytest -q
```

La suite couvre le cœur sans Qt (`core.py`), le sidecar, le catalogue, le thème/i18n et les parcours UI offscreen (grille, culling, doublons, normalisation, dates, tags, corbeille, export, fenêtre principale). Scénarios manuels : `docs/manual-scenarios.md`.

## Structure du projet

```
photo_sort.py      fenêtre principale, pages, dialogues, workers
core.py            logique sans Qt : parcours, dates, normalisation, notation, hashing, doublons
catalog.py         catalogue SQLite, scan, requêtes, historique, corbeille, vignettes
sidecar.py         sidecar JSON, migration `$`, import/export XMP
i18n.py            chaînes françaises centralisées
theme.py           tokens clair/sombre, feuille de style, icônes SVG
ui_common.py       chargeurs d'images/vignettes, toasts, cartes, aide, workers scan/export/migration
ui_grid.py         grille virtualisée (modèle, délégué, filtres, actions par lot)
ui_culling.py      vue culling plein écran (zoom, filmstrip, EXIF, comparaison)
tests/             suite pytest (cœur, sidecar, catalogue, UI offscreen)
docs/              docs agents et scénarios manuels
```

## Limites

- RAW et vidéos non pris en charge.
- HEIC/HEIF nécessite l'extra `pillow-heif`.
- Un PNG très volumineux (au-delà de la limite Qt de 256 Mo décodés) peut ne pas s'afficher.
- Export XMP optionnel non prioritaire (le sidecar JSON reste la source de vérité).

## Licence

MIT — voir [LICENSE](LICENSE).
