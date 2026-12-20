---
Title: Modèle de notation et convention de nommage des fichiers
Type: grilling
Status: resolved
Blocked by: 01
---

## Question

Trancher la convention de nommage : préfixe `$` de notation, préservation du nom d'origine pour les fichiers non datés, gestion des collisions, fichiers déjà notés, notation 0 / effacer une note. Utiliser `domain-modeling` pour fixer le vocabulaire (photo, note, nom normalisé, date de référence). Couvre `M5`.

## Answer

- **Notation** : conserver le préfixe `$` (1 à 5).
- **Fichier non daté** : préserver le nom d'origine et préfixer la note (`$$_vacation.jpg`).
- **Collision** : suffixe `_2`, `_3`… sur le nom cible.
- **Effacer une note** : touche `0` / bouton pour retirer le préfixe.
- **Vocabulaire** : photo, note (`$` × n), nom normalisé (`AAAA_MM_JJ_ID`), date de référence (EXIF puis dates fichier).
