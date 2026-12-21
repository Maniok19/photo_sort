---
Title: Cadrage v2 : périmètre, lots et critères d'acceptation
Type: grilling
Status: resolved
Blocked by:
---

## Question

Confirmer le périmètre de la v2 (features `F1`–`F10` de [audit.md](../audit.md)), les lots de livraison (M1 socle, M2 grille, M3 culling, M4 sécurité, M5 polish, M6 export), et les critères d'acceptation vérifiables (tests automatisés + scénarios manuels).

## Answer

- **Périmètre** : toutes les features `F1`–`F10` de l'audit UI.
- **Profil** : tri de photos perso (quelques milliers), priorité esthétique/plaisir, notation non destructive en sidecar, gros chantier grille + catalogue SQLite, interface française.
- **Lots** : M1 socle (catalogue SQLite, sidecar, i18n FR, design tokens) → M2 grille de vignettes → M3 culling plein écran → M4 corbeille/undo/historique → M5 polish (animations, thèmes, états vides, aide) → M6 export.
- **Critères d'acceptation** : tests pytest core + UI offscreen (cible ≥ 50 tests), scénarios manuels documentés, CI GitHub Actions verte.
- **Hors scope** : RAW/vidéo, IA, cloud/mobile, changement de framework UI.
