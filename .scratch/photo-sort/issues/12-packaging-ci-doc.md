---
Title: Packaging, CI et documentation
Type: grilling
Status: resolved
Blocked by: 01
---

## Question

Décider le packaging (`pyproject.toml`, bornes de dépendances, version Python minimale), la CI (GitHub Actions : lint + pytest), la mise à jour du README (PyQt6, HEIC, trash, limites, licence) et le logging à la place de `print`. Couvre `M9`, `M10`.

## Answer

- **Packaging** : `pyproject.toml` + bornes de dépendances + `requires-python >= 3.10`.
- **CI** : GitHub Actions, `pytest` sur Python 3.12.
- **README** : réécriture complète (PyQt6, HEIC, trash, limites, Python ≥ 3.10, licence).
- **Logging** : `logging` standard (fichier + console) à la place de `print`.
- **Licence** : MIT.
