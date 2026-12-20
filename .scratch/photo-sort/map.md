---
Title: Carte — Remédiation photo_sort (audit)
Label: wayfinder:map
Status: open
---

## Destination

Un plan de remédiation de photo_sort validé : les décisions de correction des bugs critiques et moyens de l'audit, ainsi que les choix de fond (tests, architecture, affichage, doublons, UX, packaging), sont tranchés et prêts à passer en `/to-spec` puis `/to-tickets`.

## Notes

- **Domaine** : application desktop PyQt6 de tri de photos (`photo_sort.py`, ~1 100 lignes, Pillow + imagehash + pillow-heif).
- **Audit de référence** : [audit.md](audit.md) — findings `C1`–`C8` (critiques) et `M1`–`M10` (moyens).
- **Skills à consulter** : `codebase-audit`, `codebase-design`, `tdd`, `diagnosing-bugs`, `domain-modeling`.
- **Préférences** : artefacts et échanges en français ; conserver PyQt6 et Python ≥ 3.10 ; pas de réécriture complète ; tracker local sous `.scratch/`.
- **Défauts adoptés (overrideables)** : cette carte produit des **décisions**, pas du code ; priorité aux critiques puis aux moyens ; v1.0.x = corrections critiques + tests, v2 = architecture/UX/packaging. La carte est recâblée à la première correction de l'utilisateur.

## Decisions so far

- [Cadrage : périmètre, priorités et critères d'acceptation](issues/01-cadrage-perimetre-priorites.md) : tous les findings C1–C8 + M1–M10 ; v1.0.x = critiques + tests de régression, v2 = moyens/UX/packaging ; acceptation = pytest par critique + scénarios manuels ; hors scope confirmé.
- [Fiabilité des workers et cycle de vie](issues/04-fiabilite-workers.md) : signal `error(str)` + compteur d'échecs + message UI ; annulation coopérative (`requestInterruption` + `wait`) et `closeEvent` qui attend ; changement de dossier bloqué pendant un traitement ; réinitialisation de toutes les pages au changement de dossier.
- [Idempotence et réversibilité de la normalisation](issues/05-idempotence-normalisation.md) : ignorer un fichier déjà correctement nommé ; manifeste JSON par session (ancien → nouveau) + undo ; dry-run obligatoire ; manifeste `.photo_sort_manifest.json` dans le dossier traité.
- [Stratégie de tests et extraction du cœur métier](issues/06-tests-extraction-coeur.md) : module `core.py` sans Qt + UI mince ; pytest + fixtures Pillow + `tmp_path` ; CI pytest seule ; première suite = C1, C4, C5, M5 + fonctions pures (dates, `find_photos`, `move_to_trash`).
- [Modèle de notation et convention de nommage des fichiers](issues/07-modele-notation-noms.md) : préfixe `$` (1–5) conservé ; fichier non daté = nom d'origine préservé + préfixe (`$$_vacation.jpg`) ; collision = suffixe `_2`, `_3`… ; touche `0` pour retirer la note.
- [Parcours des fichiers : ordre déterministe, fichiers AppleDouble, élagage du trash](issues/10-parcours-fichiers.md) : tri stable par chemin ; exclusion `._*`, fichiers et dossiers cachés ; trash élagué pendant le walk ; erreurs de permission ignorées avec log.
- [UX et internationalisation : interface française, drag & drop, dernier dossier, aperçu](issues/11-ux-i18n.md) : interface en anglais ; drag & drop de dossier ; dernier dossier via `QSettings` ; retour arrière dans les doublons ; raccourcis + focus visible pour tous les boutons.
- [Packaging, CI et documentation](issues/12-packaging-ci-doc.md) : `pyproject.toml` + bornes + `requires-python >= 3.10` ; GitHub Actions pytest sur Python 3.12 ; README réécrit ; `logging` fichier + console ; licence MIT.

## Not yet specified

- Découpage en lots de livraison (v1.0.x vs v2) — dépend du cadrage.
- Migration des noms de fichiers existants et compatibilité avec les dossiers déjà normalisés.
- Politique de cache des hashes (emplacement, invalidation).
- Refonte visuelle, thème et accessibilité.
- Distribution (binaire PyInstaller ?).
- Support RAW et vidéo (probablement hors scope).

## Out of scope

- Support des RAW et des vidéos.
- Refonte complète de l'interface ou changement de framework UI.
- Fonctionnalités IA (tri sémantique, reconnaissance de visages).
- Synchronisation cloud / mobile.
