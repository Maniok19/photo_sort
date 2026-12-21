# Scénarios manuels de vérification

À exécuter après installation (`pip install -e ".[dev,heic]"`). Les tests automatisés couvrent les mêmes points ; ces scénarios valident l'expérience réelle.

## 1. Normalisation idempotente (C1)

1. Créer un dossier avec `sub/a.jpg` et `sub/b.jpg` ayant la même date EXIF (`2023:10:25 10:00:00`).
2. Ouvrir le dossier, aller sur **Name Normaliser**, cliquer **Preview & Normalise**.
3. Vérifier que l'aperçu liste 2 lignes `sub/a.jpg → 2023_10_25_1.jpg` et `sub/b.jpg → 2023_10_25_2.jpg`.
4. Cliquer **Apply** : les fichiers sont à la racine, nommés `2023_10_25_1.jpg` et `2023_10_25_2.jpg`, et `.photo_sort_manifest.json` existe.
5. Relancer **Preview & Normalise** : l'aperçu indique « 0 file(s) will be moved/renamed; 2 already normalised » et le bouton **Apply** est désactivé.

## 2. Erreurs et fermeture (C2, C3)

1. Rendre un fichier illisible (`chmod 000 photo.jpg`) puis lancer une normalisation : le résultat affiche « Normalised N photo(s), 1 failed » (pas de succès mensonger).
2. Lancer une analyse de doublons sur un dossier volumineux puis fermer la fenêtre pendant l'analyse : l'application se ferme sans crash (`QThread: Destroyed while thread is still running` ne doit pas apparaître).

## 3. Photo Ranker (C4, M5)

1. Dossier avec une seule photo `vacation.jpg`. Aller sur **Photo Ranker**.
2. Appuyer sur `→` : le message « ✓ All photos rated! » s'affiche.
3. Appuyer sur `←` : la photo redevient visible (pas de zone vide).
4. Appuyer sur `2` : le fichier devient `$$_vacation.jpg` (nom d'origine préservé).
5. Revenir sur la photo et appuyer sur `0` : le fichier redevient `vacation.jpg`.

## 4. Doublons : groupes et performance (C5, C6, M6)

1. Dossier avec 3 images identiques `a.jpg`, `b.jpg`, `c.jpg` (même contenu, tailles différentes).
2. Aller sur **Duplicate Deleter** : un seul groupe de 3 est annoncé, la meilleure (plus grande résolution) est à gauche, un doublon à droite, compteur « Group 1/1 — 1/2 ».
3. Appuyer sur `K` (Keep Best) : les 2 autres partent dans `_photo_sort_trash`, la meilleure reste.
4. Avec 2 doublons, appuyer sur `B` (Keep All) puis relancer l'analyse : le groupe est ignoré.
5. Modifier le seuil pHash dans le champ **Threshold** (0–10), relancer : la valeur est conservée après redémarrage (`QSettings`).
6. Sur un dossier de 10 000 photos, l'analyse doit rester de l'ordre de la seconde après le premier calcul (cache SQLite dans `~/.cache/photo_sort/hashes.sqlite3`).

## 5. Affichage (C7)

1. Ouvrir une JPEG portrait avec `Orientation=6` : elle s'affiche droite, dimensions affichées `50×100` pour une source `100×50`.
2. Ouvrir un fichier `.heic` : l'image s'affiche (si `pillow-heif` est installé) ; sinon message « Failed to load » avec la raison.
3. Ouvrir un PNG/WebP avec orientation EXIF : l'image s'affiche droite.
4. Ouvrir un fichier corrompu : « Failed to load » + `errorString()` dans la ligne d'info, sans crash.

## 6. Changement de dossier (C8)

1. Sur **Photo Ranker** avec le dossier A, sélectionner le dossier B : la liste est rechargée avec les photos de B.
2. Pendant une analyse de doublons, tenter de changer de dossier : un message « Busy » bloque le changement.

## 7. Parcours des fichiers (M3, M4)

1. Dossier contenant `a.jpg`, `b.jpg`, `sub/c.jpg`, `.hidden.jpg`, `._apple.jpg`, `.hiddendir/d.jpg`, `_photo_sort_trash/e.jpg`.
2. L'ordre du Ranker est `a.jpg`, `b.jpg`, `sub/c.jpg` (tri stable par chemin) ; les fichiers cachés, `._*` et le trash sont exclus.

## 8. Packaging et documentation (M9, M10)

1. `pip install -e ".[dev,heic]"` fonctionne sur Python ≥ 3.10.
2. `QT_QPA_PLATFORM=offscreen pytest -q` passe (21 tests).
3. Le README décrit l'installation, les raccourcis, le trash, le manifeste, le cache, les limites et la licence MIT.
4. Les erreurs vont dans `~/.cache/photo_sort/photo_sort.log` et la console (plus de `print`).
