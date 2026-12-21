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
- [Recherche : format de sidecar non destructif (JSON vs XMP)](issues/02-recherche-sidecar.md) : sidecar JSON `photo.jpg.photo_sort.json` canonique ; XMP en import/export optionnel M6 ; écriture atomique + fsync ; migration `$` idempotente ; 10k lectures 0,2 s, écriture 0,78 s sans fsync.
- [Recherche : catalogue SQLite local et cache de vignettes](issues/03-recherche-catalogue-sqlite.md) : schéma v1 (photos, notes, tags, sessions, history, trash, thumbnails) + migrations `user_version` ; scan incrémental 32–41 ms à 10k ; requêtes < 2 ms avec index composites ; vignettes 256 WebP q80 (~8,8 Ko) + 512 à la demande, LRU 512 Mo.
- [Recherche : grille de vignettes virtualisée en PyQt6](issues/04-recherche-grille-qt.md) : `QListView` IconMode + `QAbstractListModel` + `QStyledItemDelegate`, tri/filtre Python, `QThreadPool(3)` + `QRunnable`, `QImageReader.setScaledSize` (6,5 ms/image), `uniformItemSizes` + `sizeHint` constant, squelette 23 tests dans le scratch.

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
