---
Title: Détection des doublons : groupes transitifs, UI par groupe et performance
Type: grilling
Status: resolved
Blocked by: 03
---

## Question

À partir de la recherche 03, décider l'algorithme (union-find + vectorisation / cache), la présentation par groupe (garder le meilleur, garder tout, supprimer le reste), le seuil pHash configurable, et le comportement quand la base d'une paire est supprimée. Couvre `C5`, `C6`, `M6`.

## Answer

*Questionnaire sans réponse dans le délai — défauts recommandés adoptés, overrideables.*

- **Algorithme** : MIH + DSU pour un seuil ≤ 8, repli NumPy/BLAS au-delà ; groupes transitifs exacts.
- **UI par groupe** : oui — vue par groupe avec actions « garder le meilleur », « garder tout », « supprimer le reste » ; plus de paires orphelines quand la base est supprimée.
- **Gardien par défaut** : plus grande résolution, puis plus grande taille.
- **Seuil pHash** : configurable 0–10, défaut 5 (`QSettings` « duplicates/threshold »).
- **Cache** : SQLite dans `~/.cache/photo_sort/hashes.sqlite3` (ou `QStandardPaths.AppDataLocation`), clé `(path, mtime_ns, size)`, `meta(algo='phash64-v1')` ; le seuil n'entre pas dans la clé.
- **Divers** : « Keep Both » persistant, retour arrière (voir ticket 11), compteur basé sur les groupes restants.
