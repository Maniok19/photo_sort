---
Title: Recherche : affichage Qt6 des images (orientation EXIF, HEIC, décodage redimensionné)
Type: research
Status: resolved
Blocked by:
---

## Question

Établir les capacités réelles de PyQt6 6.12 / Pillow 13 / pillow-heif pour : rotation EXIF automatique (`QImageReader.setAutoTransform`), décodage à taille réduite (`setScaledSize`), conversion HEIC → `QImage`, formats supportés par les plugins Qt. Fournir les extraits d'API et un verdict de faisabilité pour corriger `C7` sans dépendance lourde.

## Answer

**Verdict : faisable sans nouvelle dépendance** (PyQt6 6.12.1 / Qt 6.12.0 / Pillow 13.0.0 / pillow-heif 1.9.0, probes dans `/home/m/.hermes/cache/scratch/probe02/`).

- **Orientation EXIF** : `QImageReader.setAutoTransform(True)` fonctionne pour JPEG et TIFF (8 orientations vérifiées). **Ne fonctionne pas pour PNG ni WebP** → fallback Pillow (`ImageOps.exif_transpose`) si le tag 274 ≠ 1.
- **Décodage réduit** : `setScaledSize` s'applique **avant** la rotation EXIF → échanger la boîte cible si `transformation()` vaut Rotate90/270/FlipAndRotate90/MirrorAndRotate90. Ne pas fournir deux dimensions sans calcul de ratio (déformation) ; ne pas agrandir (`s < 1` seulement). Gain mesuré sur JPEG 6000×4000 : 321 ms / 150 Mo → 81 ms / 63 Mo (PSNR ~41,5 dB vs Smooth). PNG/WebP : pas de gain mémoire (décodage complet puis scale).
- **HEIC/HEIF** : Qt 6.12 ne le décode pas (`canRead() == False`). Chemin Pillow : `Image.open` → `ImageOps.exif_transpose` (no-op, pillow-heif normalise déjà l'orientation) → `thumbnail(box, LANCZOS)` → `convert(RGB/RGBA)` → `QImage(bytes, w, h, bpl, fmt).copy()` (le `.copy()` est obligatoire, QImage alias le buffer). Coût : ~1 s / 12 MP, RSS ~171–317 Mo → à déporter hors thread UI. `draft()` ignoré par pillow-heif ; pas d'AVIF dans ce wheel.
- **Limite Qt** : `allocationLimit` par défaut 256 Mo (image décodée finale) ; un PNG > ~85 MP peut être rejeté.
- **Dimensions** : `get_resolution()` renvoie la taille non transformée (100×50 au lieu de 50×100) ; utiliser `size()` + `transformation()` (compatible PyQt6 ≥ 6.5 ; `effectiveSize()` n'existe que depuis Qt 6.12).
- **Recommandation** : helper unique `load_pixmap(path, box_w, box_h) -> (QPixmap | None, (w, h) | None)` utilisé par `ImageCard.set_image` et `RankPage._show` ; `QImageReader` pour JPEG/TIFF/autres, fallback Pillow pour HEIC/HEIF et PNG/WebP orientés ; retourner les dimensions post-transformation et supprimer `get_resolution()` du chemin d'affichage ; gérer `canRead()`/`isNull()`/`errorString()` ; préchargement de la photo suivante et cache LRU ; HEIC dans un worker avec jeton de génération/annulation.
- **Sources** : docs Qt `QImageReader` / Qt Image Formats, Pillow `ImageOps.exif_transpose` / `ImageQt`, pillow-heif 1.9.0.
