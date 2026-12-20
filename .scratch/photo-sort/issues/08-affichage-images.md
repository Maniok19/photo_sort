---
Title: Affichage des images : orientation, HEIC, chargement redimensionné et asynchrone
Type: grilling
Status: open
Blocked by: 02
---

## Question

À partir des résultats de la recherche 02, décider l'implémentation de l'affichage : `QImageReader` avec `autoTransform` + `scaledSize`, conversion HEIC, chargement hors thread UI ou debounce du `resizeEvent`, et comportement en cas d'échec de décodage. Couvre `C7` et `M7`.
