---
Title: Tests, CI, packaging et documentation v2
Type: grilling
Status: resolved
Blocked by: 01
---

## Question

Décider la stratégie de tests v2 (catalogue, sidecar, modèle de grille, culling, corbeille/undo, export, UI offscreen), la CI GitHub Actions, le packaging (`pyproject.toml`, extras), le README et les scénarios manuels.

## Answer

- **Tests** : pytest + UI offscreen, cible ≥ 50 tests (catalogue, sidecar, modèle de grille, culling, corbeille/undo, export, i18n, thème).
- **CI** : GitHub Actions, pytest sur Python 3.12, `QT_QPA_PLATFORM=offscreen`.
- **Packaging** : `pyproject.toml` + extras (`heic`, `dev`), pas de PyInstaller pour l'instant.
- **Documentation** : README v2 + `docs/manual-scenarios.md` mis à jour.
