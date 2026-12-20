---
Title: Recherche : algorithmes de regroupement de hashes performants et transitifs
Type: research
Status: resolved
Blocked by:
---

## Question

Comparer les approches pour remplacer la boucle O(n²) de `DupWorker` : union-find pour la transitivité, vectorisation NumPy, BK-tree / table de préfixes, cache disque des hashes. Donner les complexités, les limites mémoire pour 10k–50k photos, et une recommandation pour corriger `C5` et `C6`.

## Answer

**Recommandation : Multi-Index Hashing (MIH) + union-find (DSU) pour un seuil ≤ 8, repli NumPy/BLAS au-delà, cache SQLite des hashes** (benchmarks dans `/home/m/.hermes/cache/scratch/dup-research/`, 8 vCPU, Python 3.14.9, NumPy 2.5.5).

- **Mesures** (secondes) : actuel `imagehash.__sub__` 10,1 s à 2k / ~250 s à 10k / ~1 h 45 à 50k ; NumPy XOR+LUT 0,36 / 5,94 / 165,3 ; NumPy BLAS triangle sup. 0,09 / 0,92–1,02 / 19,2–22,8 ; **MIH + DSU (t=5) 0,017–0,019 / 0,143–0,146 / 0,94–1,16** (RSS ~60 Mo) ; BK-tree 1,1 / 22–23,6 / >45 (inutilisable à 50k).
- **Transitivité** : DSU corrige le glouton (démo A~B, B~C, A≁C → `[[0,1,2]]` au lieu de `[[0,1]]`). MIH est exact (pigeonhole : si d ≤ r, au moins un des r+1 blocs est identique) ; une table de préfixes simple n'est pas exacte ; BK-tree explose en 64 dimensions.
- **Seuil** : défaut 5 adapté (recompression/resize : max 2 ; luminosité +10 % : max 4 ; recadrage 2 % : 52,5 % ≤ 5, 96,2 % ≤ 8). Paires distinctes : 0 % ≤ 10. Théorie 64 bits : à 50k, t=10 → ~12,5 fausses paires ; t=5 → ~0,001. Exposer un réglage 0–10 (défaut 5, `QSettings` « duplicates/threshold ») ; au-delà de 8, MIH devient plus lent que BLAS.
- **Cache** : SQLite WAL, table `hashes(path TEXT PK, mtime_ns INT, size INT, hash BLOB(8))` + `meta(algo='phash64-v1')` ; 50k : 7,1 Mo, écriture 0,30 s, lecture 0,15 s, lookup ligne par ligne 0,47 s (charger en dict puis valider en mémoire) ; `os.stat` 9 µs/fichier ; le seuil n'entre pas dans la clé. Emplacement proposé : `~/.cache/photo_sort/hashes.sqlite3` ou `QStandardPaths.AppDataLocation`. Coût évité : pHash ~5,74 ms/image → ~57 s à 10k, ~5 min à 50k.
- **API proposée** (module cœur sans Qt, prépare le ticket 06) : `HashEntry(path, mtime_ns, size, hash)`, `DSU`, `find_duplicate_groups(hashes, threshold)` (MIH si ≤ 8, sinon NumPy chunké), `HashCache.load_valid/store/prune`, `collect_hashes(photos, cache, progress, should_cancel)`. `DupWorker.run` ne garde que énumération → `collect_hashes` → `find_duplicate_groups` → émission (groupes + vue paires).
- **Limites** : MIH suppose 64 bits et un seuil entier ; DSU non pondéré (le choix du gardien appartient au ticket 09, ex. plus grande taille/résolution) ; `groups_to_pairs` n'est qu'une compatibilité UI, le ticket 09 doit passer à des groupes.
- **Sources** : Norouzi, Punjani, Fleet, *Fast Search in Hamming Space with Multi-Index Hashing* (CVPR 2012) ; Burkhard & Keller (CACM 1973) ; Tarjan (JACM 1975) ; docs NumPy / imagehash / sqlite3.
