---
Title: Notation non destructive en sidecar et compatibilité préfixe `$`
Type: grilling
Status: resolved
Blocked by: 02, 06
---

## Question

À partir de la recherche 02, décider le format et les champs du sidecar (note 1–5, couleur, tags, favori, date corrigée), l'écriture atomique, la lecture des préfixes `$` existants et leur migration, l'option d'export vers préfixe `$`, et le comportement quand un sidecar est absent ou corrompu.

## Answer

- **Format** : JSON `.photo_sort.json` canonique (recherche 02).
- **Champs** : note 0–5, couleur (`none/red/yellow/green/blue/purple`), tags, favori, date corrigée + `date_source` (`exif/file/manual`), `version`, `updated` ; clés inconnues conservées.
- **Migration `$`** : au premier scan du dossier, avec confirmation ; migration unique vers sidecar + retrait du préfixe (undo via manifeste) ; sidecar existant gagnant ; conflits listés ; idempotente ; réexport `$` optionnel en M6.
- **Écriture** : atomique (`mkstemp` + `fsync` + `os.replace`), validation avant écriture ; `fsync=True` pour un clic de notation, `False` en lot.
- **Sidecar absent** : métadonnées neutres, création à la première modification.
- **Sidecar corrompu** : ne pas écraser, badge UI, sauvegarde `.corrupt-<horodatage>.bak` sur action utilisateur, repli note = préfixe `$` puis catalogue.
- **Version ≠ 1** : lecture seule (`unsupported`).
