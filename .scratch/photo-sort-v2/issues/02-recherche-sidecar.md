---
Title: Recherche : format de sidecar non destructif (JSON vs XMP)
Type: research
Status: resolved
Blocked by:
---

## Question

Comparer un sidecar JSON `.photo_sort.json` et un sidecar XMP standard pour stocker note (1–5), couleur, tags, favori et date corrigée. Couvrir : format et champs, compatibilité avec les visionneuses (Lightroom, digiKam, Windows Photos), lecture des préfixes `$` existants, écriture atomique, performances pour 10k photos, dépendances (exiftool ou Python pur), et recommandation.

## Answer

**Verdict : sidecar JSON `photo.jpg.photo_sort.json` comme source de vérité ; XMP uniquement en import/export optionnel (lot M6), jamais en double écriture.**

- **Format** : `{"version":1,"rating":0-5,"color":"none|red|yellow|green|blue|purple","tags":[...],"favorite":bool,"date":"YYYY-MM-DDTHH:MM:SS"|null,"date_source":"exif|file|manual"|null,"updated":ISO}` ; clés inconnues conservées ; validation avant écriture ; `rating` hors bornes → `ValueError`.
- **Nom** : `Path(photo).name + ".photo_sort.json"` (évite la collision `IMG_1.jpg` / `IMG_1.heic`).
- **Compatibilité** : Lightroom ne lit pas de sidecar pour JPEG (XMP embarqué seulement) ; Windows Photos ignore les sidecars ; digiKam lit `image.jpg.xmp` (`xmp:Rating`, `xmp:Label`/`digiKam:ColorLabel`, `dc:subject`). XMP = export M6 vers un nouveau `.xmp` (refuser d'écraser sans confirmation), pas de synchro continue.
- **Migration `$`** : réutiliser `core.get_rating()` / `strip_rating()` ; `$` sans sidecar → créer le sidecar puis retirer le préfixe ; sidecar existant → le sidecar gagne (conflit listé) ; collision après retrait → préfixe conservé ; sidecar corrompu → `skipped` ; undo via manifeste ; idempotent.
- **Écriture atomique** : validation → `tempfile.mkstemp(dir=parent)` → `fsync` → `os.replace` → fsync dossier (POSIX). Statuts : `ok`, `absent` (ne créer qu'à la première modification), `corrupt` (ne pas écraser, badge UI), `unsupported` (version ≠ 1, lecture seule).
- **Performances 10k** : lecture 0,19–0,26 s ; écriture atomique 0,78 s sans fsync / 25,6 s avec fsync (2,56 ms/photo) ; fsync unitaire pour un clic de notation, `fsync=False` en lot pour migration/export. JSON ~169 o (1,7 Mo/10k) vs XMP ~758 o (7,6 Mo/10k).
- **Dépendances** : stdlib uniquement (`json`, `os.replace`, `tempfile`) ; ExifTool non requis dans le cœur (153 ms/fichier en processus unique, 4,2–4,6 ms/fichier en lot `-@` pour un export M6 éventuel).
- **API** : `sidecar_path`, `read_sidecar -> (Sidecar|None, SidecarStatus)`, `write_sidecar(photo, sc, fsync=True)`, `delete_sidecar`, `migrate_legacy_ratings(photos, strip_prefix=True, dry_run=False) -> MigrationResult`, `export_xmp`, `import_xmp`.
- **Normalisation** : `apply_normalization` / `undo_last_normalization` doivent déplacer le sidecar avec la photo et tenir compte de `dest + ".photo_sort.json"` dans les collisions.
