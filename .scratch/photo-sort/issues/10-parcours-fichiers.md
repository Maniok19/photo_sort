---
Title: Parcours des fichiers : ordre déterministe, fichiers AppleDouble, élagage du trash
Type: grilling
Status: resolved
Blocked by: 01
---

## Question

Décider les règles de `find_photos` : tri stable, exclusion des fichiers `._*` et cachés, élagage du dossier trash pendant le walk, gestion des erreurs de permission, et ordre du Ranker. Couvre `M3`, `M4`, `M8`.

## Answer

- **Ordre** : tri stable par chemin (ou par nom).
- **Exclusions** : fichiers `._*`, fichiers cachés et dossiers cachés.
- **Trash** : élaguer le dossier trash pendant le walk (ne pas y descendre).
- **Erreurs de permission** : ignorer avec log et continuer.
- **Ranker** : hérite du même ordre déterministe.
