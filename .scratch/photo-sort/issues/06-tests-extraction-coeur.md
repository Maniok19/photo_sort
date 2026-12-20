---
Title: Stratégie de tests et extraction du cœur métier
Type: grilling
Status: resolved
Blocked by: 01
---

## Question

Décider les seams de test (fonctions pures vs module `core.py` sans Qt), l'outillage (pytest, fixtures images, CI GitHub Actions), et le périmètre de la première suite de tests de régression couvrant `C1`, `C4`, `C5`, `M5`. S'appuyer sur `codebase-design` et `tdd`.

## Answer

- **Architecture** : extraire un module `core.py` sans Qt (hashing, nommage, dates, notation, parcours) et garder une UI mince dans `photo_sort.py`.
- **Outillage** : `pytest` + fixtures d'images générées avec Pillow + `tmp_path`.
- **CI** : `pytest` seulement (pas de lint ni de matrice Python pour l'instant).
- **Première suite** : tests de régression pour `C1`, `C4`, `C5`, `M5` + tests des fonctions pures (dates, `find_photos`, `move_to_trash`).
