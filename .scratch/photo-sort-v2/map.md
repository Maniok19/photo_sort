---
Title: Carte — photo_sort v2 (catalogue, grille, culling, français)
Label: wayfinder:map
Status: open
---

## Destination

photo_sort v2 : application desktop française de tri de photos personnelles, avec catalogue SQLite local, grille de vignettes virtualisée, mode culling plein écran, notation non destructive en sidecar, corbeille/undo, design soigné (thème clair/sombre) et export — testée et livrée.

## Notes

- **Domaine** : application PyQt6 de tri de photos (`photo_sort.py`, `core.py`, 25 tests, CI verte). v1 livrée dans `ed94c07` / `626fe0a`.
- **Audit UI de référence** : [audit.md](audit.md) — findings `U1`–`U10`, features `F1`–`F10`.
- **Profil utilisateur (déjà tranché)** : tri de photos perso (quelques milliers) ; priorité **esthétique/plaisir** ; notation **non destructive en sidecar** (préfixe `$` en option) ; **gros chantier grille + catalogue SQLite** ; interface **française**.
- **Skills à consulter** : `qt-desktop-app-development`, `codebase-design`, `tdd`, `domain-modeling`, `codebase-audit`.
- **Préférences** : artefacts et échanges en français ; conserver PyQt6 et Python ≥ 3.10 ; pas de réécriture du framework UI ; tracker local sous `.scratch/`.
- **Défauts adoptés (overrideables)** : les lots M1–M6 de l'audit UI ; sidecar JSON `.photo_sort.json` + export XMP optionnel ; catalogue SQLite dans `~/.cache/photo_sort/catalog.sqlite3` ; vignettes dans `~/.cache/photo_sort/thumbs/`.

## Decisions so far

- [Cadrage v2 : périmètre, lots et critères d'acceptation](issues/01-cadrage-v2.md) : F1–F10 ; lots M1 socle → M2 grille → M3 culling → M4 sécurité → M5 polish → M6 export ; acceptation = ≥ 50 tests pytest + scénarios manuels + CI verte ; profil perso/esthétique/sidecar/FR.
- [Design system et thème (tokens, clair/sombre, icônes, animations)](issues/05-design-system.md) : sombre par défaut + clair à bascule ; direction sombre élégant violet raffinée ; icônes SVG ; animations discrètes ; composants hiérarchisés ; contrastes AA.
- [Interface française, aide raccourcis et accessibilité](issues/11-francais-accessibilite.md) : interface 100 % française (i18n centralisé, prêt EN) ; overlay `?` + infobulles ; navigation clavier + focus visible ; contraste AA ; taille de police réglable.
- [Tests, CI, packaging et documentation v2](issues/14-tests-ci-packaging.md) : pytest + UI offscreen (≥ 50 tests) ; GitHub Actions pytest 3.12 ; `pyproject.toml` + extras ; README v2 + scénarios manuels.

## Not yet specified

- Migration des notations `$` existantes vers le sidecar.
- Politique d'éviction du cache de vignettes.
- Support multi-dossiers / multi-disques.
- CLI headless et plugins.
- Détail des animations et micro-interactions.

## Out of scope

- Support des RAW et des vidéos.
- Fonctionnalités IA (visages, tri sémantique).
- Synchronisation cloud / mobile.
- Changement de framework UI (rester PyQt6).
