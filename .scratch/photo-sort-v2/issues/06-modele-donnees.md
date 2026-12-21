---
Title: Modèle de données : catalogue + sidecar + identité photo
Type: grilling
Status: resolved
Blocked by: 02, 03
---

## Question

À partir des recherches 02 et 03, trancher le modèle de données : schéma du catalogue, clé d'identité d'une photo (chemin + hash + mtime), champs du sidecar, synchronisation catalogue ↔ sidecar, gestion des déplacements/renommages, migrations et compatibilité avec les fichiers `$` existants.

## Answer

- **Identité photo** : `path + mtime_ns + size_bytes + inode` (device + inode) ; fallback `phash` pour les déplacements multi-disques ; un renommage/déplacement conserve le `photo_id` (notes, tags, historique, vignettes restent valides).
- **Source de vérité** : sidecar JSON `photo.jpg.photo_sort.json` canonique ; le catalogue SQLite est un index/cache reconstructible. Écriture : valider → écrire le sidecar atomiquement → mettre à jour `notes` + `sidecar_dirty=0` ; au scan, relire les sidecars et signaler les conflits (sidecar modifié hors app = sidecar gagnant).
- **Migration `$`** : migration unique vers sidecar + retrait du préfixe avec manifeste d'undo ; réexport `$` optionnel en M6 ; idempotente ; conflits listés ; sidecar corrompu ignoré.
- **Vignettes** : 256 px WebP q80 pour la grille, 512 px à la demande pour la loupe ; clé `sha1(photo_id:mtime_ns:size_bytes:size_px:THUMB_VERSION)[:24]` ; budget LRU 512 Mo (256 prioritaire, 512 évincée d'abord) ; écriture atomique ; sweep des orphelins.
- **Schéma** : `photos` (identité, EXIF, taken_at, phash, state), `notes` (rating 0–5, color_label, favorite, comment, sidecar_dirty, sidecar_mtime_ns/size), `tags`/`photo_tags`, `sessions`, `history` (append-only, `undone_at`), `trash`, `thumbnails` ; `PRAGMA user_version` pour les migrations ; WAL + `foreign_keys=ON` par connexion.
- **Normalisation** : déplacer le sidecar avec la photo ; collision sur `dest` en tenant compte de `dest + ".photo_sort.json"`.
