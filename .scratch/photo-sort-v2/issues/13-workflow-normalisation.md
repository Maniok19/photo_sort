---
Title: Assistant de workflow, correction de dates EXIF et aperçu de normalisation enrichi
Type: grilling
Status: resolved
Blocked by: 06
---

## Question

Décider le parcours guidé (Importer → Dédoublonner → Corriger dates → Normaliser → Classer → Exporter), la correction de date EXIF par photo ou par lot (décalage horaire), et l'aperçu de normalisation enrichi (N fichiers, dates min/max, conflits, dossiers vidés, exclusion de fichiers).

## Answer

- **Assistant** : parcours guidé en 6 étapes — Importer → Dédoublonner → Corriger dates → Normaliser → Classer → Exporter.
- **Correction de dates** : par photo + par lot avec décalage horaire ; stockée dans le sidecar (`date` + `date_source="manual"`), jamais dans l'EXIF original.
- **Aperçu de normalisation enrichi** : N fichiers, dates min/max, conflits, dossiers vidés, exclusion de fichiers, tri.
- **Normalisation** : déplace le sidecar avec la photo et tient compte de `dest + ".photo_sort.json"` dans les collisions.
