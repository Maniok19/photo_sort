---
Title: Export : CSV, dossiers par note/date, préfixe `$`
Type: grilling
Status: resolved
Blocked by: 06, 09
---

## Question

Décider les sorties : export CSV des notes/tags/dates, déplacement ou copie vers des dossiers par note ou par date, export du préfixe `$` optionnel, et aperçu/confirmation avant écriture.

## Answer

- **Sorties** : CSV (notes, tags, dates, chemins) + dossiers par note ou par date + préfixe `$` optionnel ; export XMP optionnel (recherche 02).
- **Copie par défaut** (non destructif), déplacement en option explicite.
- **Aperçu + confirmation** avant toute écriture ; collisions gérées par suffixe.
- **Manifeste** d'export pour undo éventuel.
