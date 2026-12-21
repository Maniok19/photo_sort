---
Title: Carte — Remédiation photo_sort (audit)
Label: wayfinder:map
Status: closed
Closed: 2026-12-20
---

## Destination

Un plan de remédiation de photo_sort validé : les décisions de correction des bugs critiques et moyens de l'audit, ainsi que les choix de fond (tests, architecture, affichage, doublons, UX, packaging), sont tranchés et prêts à passer en `/to-spec` puis `/to-tickets`.

## Notes

- **Domaine** : application desktop PyQt6 de tri de photos (`photo_sort.py`, ~1 100 lignes, Pillow + imagehash + pillow-heif).
- **Audit de référence** : [audit.md](audit.md) — findings `C1`–`C8` (critiques) et `M1`–`M10` (moyens).
- **Skills à consulter** : `codebase-audit`, `codebase-design`, `tdd`, `diagnosing-bugs`, `domain-modeling`.
- **Préférences** : artefacts et échanges en français ; conserver PyQt6 et Python ≥ 3.10 ; pas de réécriture complète ; tracker local sous `.scratch/`.
- **Défauts adoptés (overrideables)** : cette carte produit des **décisions**, pas du code ; priorité aux critiques puis aux moyens ; v1.0.x = corrections critiques + tests, v2 = architecture/UX/packaging. Les tickets 08 et 09 ont été résolus avec les défauts recommandés (questionnaire sans réponse dans le délai). La carte est recâblée à la première correction de l'utilisateur.

## Decisions so far

- [Cadrage : périmètre, priorités et critères d'acceptation](issues/01-cadrage-perimetre-priorites.md) : tous les findings C1–C8 + M1–M10 ; v1.0.x = critiques + tests de régression, v2 = moyens/UX/packaging ; acceptation = pytest par critique + scénarios manuels ; hors scope confirmé.
- [Fiabilité des workers et cycle de vie](issues/04-fiabilite-workers.md) : signal `error(str)` + compteur d'échecs + message UI ; annulation coopérative (`requestInterruption` + `wait`) et `closeEvent` qui attend ; changement de dossier bloqué pendant un traitement ; réinitialisation de toutes les pages au changement de dossier.
- [Idempotence et réversibilité de la normalisation](issues/05-idempotence-normalisation.md) : ignorer un fichier déjà correctement nommé ; manifeste JSON par session (ancien → nouveau) + undo ; dry-run obligatoire ; manifeste `.photo_sort_manifest.json` dans le dossier traité.
- [Stratégie de tests et extraction du cœur métier](issues/06-tests-extraction-coeur.md) : module `core.py` sans Qt + UI mince ; pytest + fixtures Pillow + `tmp_path` ; CI pytest seule ; première suite = C1, C4, C5, M5 + fonctions pures (dates, `find_photos`, `move_to_trash`).
- [Modèle de notation et convention de nommage des fichiers](issues/07-modele-notation-noms.md) : préfixe `$` (1–5) conservé ; fichier non daté = nom d'origine préservé + préfixe (`$$_vacation.jpg`) ; collision = suffixe `_2`, `_3`… ; touche `0` pour retirer la note.
- [Parcours des fichiers : ordre déterministe, fichiers AppleDouble, élagage du trash](issues/10-parcours-fichiers.md) : tri stable par chemin ; exclusion `._*`, fichiers et dossiers cachés ; trash élagué pendant le walk ; erreurs de permission ignorées avec log.
- [UX et internationalisation : interface française, drag & drop, dernier dossier, aperçu](issues/11-ux-i18n.md) : interface en anglais ; drag & drop de dossier ; dernier dossier via `QSettings` ; retour arrière dans les doublons ; raccourcis + focus visible pour tous les boutons.
- [Packaging, CI et documentation](issues/12-packaging-ci-doc.md) : `pyproject.toml` + bornes + `requires-python >= 3.10` ; GitHub Actions pytest sur Python 3.12 ; README réécrit ; `logging` fichier + console ; licence MIT.
- [Recherche : affichage Qt6 des images (orientation EXIF, HEIC, décodage redimensionné)](issues/02-recherche-affichage-qt.md) : faisable sans nouvelle dépendance ; `QImageReader` autoTransform + scaledSize pour JPEG/TIFF, fallback Pillow pour PNG/WebP orientés et HEIC (via pillow-heif, `.copy()` obligatoire, ~1 s/12 MP) ; helper unique `load_pixmap` ; dimensions post-transformation.
- [Recherche : algorithmes de regroupement de hashes performants et transitifs](issues/03-recherche-doublons-performance.md) : MIH + DSU (seuil ≤ 8) → 0,14 s à 10k / ~1 s à 50k ; repli NumPy/BLAS au-delà ; cache SQLite (`path`, `mtime_ns`, `size`, `hash` + `meta(algo)`) ; seuil configurable 0–10 (défaut 5).
- [Affichage des images : orientation, HEIC, chargement redimensionné et asynchrone](issues/08-affichage-images.md) : helper unique `load_pixmap` (QImageReader + fallback Pillow) ; HEIC dans un worker ; chargement asynchrone + jeton + cache LRU ; dimensions post-transformation ; « Failed to load » + `errorString()` ; debounce du resize.
- [Détection des doublons : groupes transitifs, UI par groupe et performance](issues/09-doublons-groupes.md) : MIH + DSU (seuil ≤ 8) avec repli NumPy/BLAS ; vue par groupe (garder le meilleur / tout / supprimer le reste) ; gardien = plus grande résolution puis taille ; seuil configurable 0–10 (défaut 5) ; cache SQLite `~/.cache/photo_sort/hashes.sqlite3`.

## Not yet specified

- Migration des noms de fichiers existants et compatibilité avec les dossiers déjà normalisés.
- Refonte visuelle, thème et accessibilité.
- Distribution (binaire PyInstaller ?).

## Out of scope

- Support des RAW et des vidéos.
- Refonte complète de l'interface ou changement de framework UI.
- Fonctionnalités IA (tri sémantique, reconnaissance de visages).
- Synchronisation cloud / mobile.

## Clôture

Carte fermée le 2026-12-20 : les 12 tickets sont résolus, la frontière est vide. La destination (plan de remédiation validé) est atteinte ; **fermer n'est pas corriger** — aucun code de `photo_sort.py` n'a été modifié, les findings `C1`–`C8` et `M1`–`M10` restent présents jusqu'à l'implémentation.

### Proof

| Commande | Résultat |
|---|---|
| `ls .scratch/photo-sort/issues/*.md \| wc -l` | 12 tickets |
| `grep -L '^Status: resolved' .scratch/photo-sort/issues/*.md \| wc -l` | 0 ticket non résolu |
| `grep -h '^Status:' .scratch/photo-sort/issues/*.md \| sort \| uniq -c` | 12 `Status: resolved` |
| `grep -c '^- \[' .scratch/photo-sort/map.md` | 12 décisions dans Decisions so far |

### Left open, on purpose

- **Migration des noms de fichiers existants** — gelée, pas résolue : dépend d'une décision produit sur la compatibilité des dossiers déjà normalisés.
- **Refonte visuelle, thème et accessibilité** — gelée : hors du périmètre de la remédiation (le ticket 11 couvre seulement les raccourcis et le focus visible).
- **Distribution (binaire PyInstaller ?)** — gelée : décision de packaging à prendre après la v1.0.x.

### Known defects, not fixed

- Tous les findings de l'audit (`C1`–`C8`, `M1`–`M10`) restent dans `photo_sort.py` : cette carte a produit des décisions, pas des correctifs.
- Les décisions des tickets 08 et 09 reposent sur des défauts adoptés faute de réponse au questionnaire ; à valider avant implémentation.
- La recherche 03 recommande `numpy` (déjà dépendance transitive d'`imagehash`) pour le repli BLAS ; la dépendance directe n'est pas encore ajoutée au packaging.

## Implémentation (post-clôture)

Remédiation implémentée dans le commit `ed94c07` : `core.py` extrait (sans Qt), `photo_sort.py` réécrit (workers fiables, groupes de doublons, aperçu/undo de normalisation, affichage EXIF/HEIC asynchrone, drag & drop, `QSettings`), `tests/` (25 tests pytest, 0 échec), `pyproject.toml`, CI GitHub Actions, `README.md` réécrit, `LICENSE` MIT, `docs/manual-scenarios.md`. Les findings `C1`–`C8` et `M1`–`M10` sont traités ; les défauts adoptés des tickets 08 et 09 restent overrideables. Tests complémentaires (aperçu/undo de normalisation, garde busy, fermeture propre) dans `626fe0a`. CI GitHub Actions verte : run `50700334649` (job `test`, 29 s).
