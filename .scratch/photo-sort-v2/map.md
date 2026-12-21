---
Title: Carte — photo_sort v2 (catalogue, grille, culling, français)
Label: wayfinder:map
Status: closed
Closed: 2026-12-21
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
- [Modèle de données : catalogue + sidecar + identité photo](issues/06-modele-donnees.md) : identité `path + mtime_ns + size + inode` (fallback phash) ; sidecar JSON canonique, catalogue = index/cache ; migration `$` unique avec undo ; vignettes 256 WebP q80 + 512 à la demande, LRU 512 Mo.
- [Grille de vignettes : filtres, tri, multi-sélection, actions par lot](issues/07-grille-vignettes.md) : grille adaptative 4–6 colonnes (160–220 px) ; tri date de prise décroissante ; filtres note/couleur/favori/date/format/dossier/doublons/non notées/tags ; multi-sélection + notation clavier ; actions lot noter/taguer/corbeille/export ; double-clic → culling.
- [Mode culling plein écran : loupe, filmstrip, zoom/pan, comparaison, EXIF](issues/08-culling-plein-ecran.md) : image + filmstrip bas + panneau EXIF repliable à droite ; comparaison 2–4 avec zoom synchronisé ; raccourcis P/X/0–5/F/←→/Échap ; notation sidecar mise à jour en direct.
- [Notation non destructive en sidecar et compatibilité préfixe `$`](issues/09-notation-sidecar.md) : JSON `.photo_sort.json` canonique ; champs note/couleur/tags/favori/date corrigée ; migration `$` au premier scan avec confirmation + undo ; écriture atomique ; corrompu non écrasé.
- [Corbeille intégrée, undo global, historique et toasts](issues/10-corbeille-undo.md) : corbeille app `~/.cache/photo_sort/trash` (restaurer/vider/taille) ; undo global du dernier lot ; historique append-only ; toasts « Annuler ».
- [Export : CSV, dossiers par note/date, préfixe `$`](issues/12-export.md) : CSV notes/tags/dates + dossiers par note/date + préfixe `$` optionnel ; copie par défaut, déplacement en option ; aperçu + confirmation ; XMP optionnel.
- [Assistant de workflow, correction de dates EXIF et aperçu de normalisation enrichi](issues/13-workflow-normalisation.md) : assistant 6 étapes (Importer → Dédoublonner → Corriger dates → Normaliser → Classer → Exporter) ; correction de dates par photo/lot dans le sidecar ; aperçu enrichi (N, dates min/max, conflits, dossiers vidés, exclusion).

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

## Clôture

Carte fermée le 2026-12-21 : les 14 tickets sont résolus, la frontière est vide. La destination (décisions v2 tranchées) est atteinte ; **fermer n'est pas implémenter** — le code v2 reste à écrire.

### Proof

| Commande | Résultat |
|---|---|
| `ls .scratch/photo-sort-v2/issues/*.md \| wc -l` | 14 tickets |
| `grep -L '^Status: resolved' .scratch/photo-sort-v2/issues/*.md \| wc -l` | 0 ticket non résolu |
| `grep -h '^Status:' .scratch/photo-sort-v2/issues/*.md \| sort \| uniq -c` | 14 `Status: resolved` |
| `grep -c '^- \[' .scratch/photo-sort-v2/map.md` | 14 décisions dans Decisions so far |

### Left open, on purpose

- **Support multi-dossiers / multi-disques** — gelé : hors périmètre v2, à rouvrir plus tard.
- **CLI headless et plugins** — gelé : pas nécessaire pour le tri perso.
- **Détail des animations et micro-interactions** — gelé : à affiner en polish (M5).
- **Export XMP** — optionnel M6, non prioritaire.

### Known defects, not fixed

- Aucun code v2 n'existe encore : la v1 reste la version livrée jusqu'à l'implémentation.
- Les décisions de design (tickets 05/11) et de tests (14) restent à mettre en œuvre.
- Le squelette de grille (recherche 04) et les probes sidecar/catalogue vivent dans le scratch, pas dans le dépôt.

## Implémentation (post-clôture)

Implémentée dans le commit `d8b3068`, complétée par `29455f1` (décodage QImage hors thread UI), `26bf07e` (slots faibles inter-threads + arrêt des timers) et le commit XMP (export/import XMP depuis les Réglages, 53 tests, aperçu des fichiers cibles dans le dialogue d'export, arrêt du timer du toast à la fermeture ; 54 tests ; CI run `50894309093` success) (« feat(v2): catalogue SQLite, grille virtualisée, culling, sidecar non destructif et interface française »).

### Proof

| Commande | Résultat |
|---|---|
| `QT_QPA_PLATFORM=offscreen pytest -q` | 54 passed |
| `python -c "import photo_sort, catalog, sidecar, i18n, theme, ui_common, ui_grid, ui_culling"` | imports OK |
| Smoke offscreen (scan 6 photos, grille, culling, captures) | OK, captures `home.png`, `grid.png`, `culling.png` |
| `git log --oneline -1` | `d8b3068` |
| CI GitHub Actions (run `50868777808`, commit `26bf07e`) | success |

### Left open, on purpose

- Support multi-dossiers / multi-disques, CLI headless, plugins — hors périmètre v2.
- Animations et micro-interactions avancées — polish ultérieur.

### Known defects, not fixed

- La migration `$` ne couvre pas les notations présentes dans un sidecar XMP externe.
