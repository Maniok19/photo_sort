---
Title: Affichage des images : orientation, HEIC, chargement redimensionné et asynchrone
Type: grilling
Status: resolved
Blocked by: 02
---

## Question

À partir des résultats de la recherche 02, décider l'implémentation de l'affichage : `QImageReader` avec `autoTransform` + `scaledSize`, conversion HEIC, chargement hors thread UI ou debounce du `resizeEvent`, et comportement en cas d'échec de décodage. Couvre `C7` et `M7`.

## Answer

*Questionnaire sans réponse dans le délai — défauts recommandés adoptés, overrideables.*

- **Helper unique** : `load_pixmap(path, box_w, box_h) -> (QPixmap | None, (w, h) | None)` utilisé par `ImageCard.set_image` et `RankPage._show` ; `QImageReader` (`setAutoTransform(True)`, `setScaledSize` avec échange de boîte si axe tourné, pas d'agrandissement) + fallback Pillow pour PNG/WebP orientés et HEIC/HEIF.
- **HEIC/HEIF** : chemin Pillow/pillow-heif exécuté dans un worker (hors thread UI).
- **Chargement asynchrone** : oui — worker + jeton de génération/annulation + cache LRU de quelques `QPixmap` ; préchargement de la photo suivante dans le Ranker.
- **Dimensions** : retournées post-transformation par le helper ; `get_resolution()` retiré du chemin d'affichage.
- **Échec de décodage** : afficher « Failed to load » + `errorString()` dans la ligne d'info ; ne pas planter sur fichier corrompu/absent.
- **Resize** : debounce du `resizeEvent` (recharger via le helper, pas de décodage pleine résolution).
