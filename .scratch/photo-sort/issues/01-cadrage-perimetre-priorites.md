---
Title: Cadrage : périmètre, priorités et critères d'acceptation
Type: grilling
Status: resolved
Blocked by:
---

## Question

Trancher ce qui entre dans la remédiation (findings `C1`–`C8`, `M1`–`M10` de [audit.md](../audit.md)), l'ordre de traitement, la séparation v1.0.x / v2, et les critères d'acceptation vérifiables pour chaque lot. Décider aussi ce qui reste hors scope.

## Answer

- **Périmètre** : tous les findings de l'audit, `C1`–`C8` (critiques) et `M1`–`M10` (moyens).
- **Lots** : `v1.0.x` = corrections `C1`–`C8` + tests de régression ; `v2` = `M1`–`M10`, UX et packaging.
- **Critères d'acceptation** : un test pytest de régression par critique, plus des scénarios manuels documentés.
- **Hors scope** : confirmé — RAW/vidéo, refonte UI/framework, IA, cloud/mobile. Ne rien faire hors scope.
- **Ordre** : suivre les dépendances de la carte ; les recherches 02 et 03 tournent en parallèle et débloquent 08 et 09.
