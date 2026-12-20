---
Title: Idempotence et réversibilité de la normalisation
Type: grilling
Status: resolved
Blocked by: 01
---

## Question

Décider comment rendre `NormWorker` idempotent (ignorer un fichier déjà correctement nommé), comment tracer les renommages (manifeste JSON / undo), et si un aperçu (dry-run) est requis avant application. Couvre `C1` et la perte des noms d'origine.

## Answer

- **Fichier déjà correctement nommé** : ignorer (ne pas renommer) — si `p.parent == folder` et `p.name == name` cible, passer au fichier suivant.
- **Traçabilité** : manifeste JSON par session (ancien → nouveau) permettant un undo.
- **Aperçu** : dry-run obligatoire avant application (tableau ancien → nouveau).
- **Emplacement** : `.photo_sort_manifest.json` dans le dossier traité.
