# Scénarios manuels de vérification — photo_sort v2

À exécuter après installation (`pip install -e ".[dev,heic]"`). Les tests automatisés couvrent les mêmes points ; ces scénarios valident l'expérience réelle.

## 1. Premier lancement et scan

1. Lancer `python3 photo_sort.py` : l'écran Accueil s'affiche en français, thème sombre.
2. Choisir un dossier de photos (ou glisser-déposer) : la barre de statut indique le scan, puis un toast « N photo(s) indexée(s) ».
3. La grille affiche les vignettes ; le compteur en haut à droite correspond au nombre de photos.

## 2. Grille : filtres, tri, actions par lot

1. Taper un nom dans « Rechercher… » : la grille se filtre.
2. Filtrer par note (4+), couleur, favori ou doublons : seules les photos correspondantes restent.
3. Changer le tri (Date de prise ↓, Nom, Note ↓, Taille ↓, Ajout récent) : l'ordre change.
4. Sélectionner plusieurs photos (Ctrl/Shift), appuyer sur `4` : toutes passent à 4 étoiles et un sidecar `photo.jpg.photo_sort.json` est créé à côté de chaque photo.
5. Appuyer sur `F` : favori activé ; `Suppr` : les photos partent à la corbeille et un toast « Annuler » apparaît.
6. `Ctrl+Z` : les photos reviennent à leur emplacement d'origine.

## 3. Culling plein écran

1. Double-cliquer une photo : la vue culling s'ouvre (image, compteur `1 / N`, bande de vignettes, panneau EXIF).
2. Molette = zoom, glisser = déplacer, double-clic = ajuster/100 %.
3. `3` note 3 étoiles et avance ; `X` rejette (note 0 + couleur rouge) ; `F` bascule favori.
4. « Comparer » : 2 à 4 photos côte à côte, zoom synchronisé.
5. « EXIF » : le panneau se replie/déplie ; « Corriger la date » ouvre le dialogue de date.
6. `Échap` : retour à la grille, la photo notée reflète sa nouvelle note.

## 4. Doublons

1. Dossier avec 3 images identiques `a.jpg`, `b.jpg`, `c.jpg` (tailles différentes).
2. Aller sur Doublons : un groupe de 3 est annoncé, la meilleure (plus grande résolution) à gauche, un doublon à droite, compteur « Groupe 1/1 — 1/2 ».
3. `K` (garder le meilleur) : les 2 autres partent à la corbeille, la meilleure reste.
4. Avec 2 doublons, `B` (tout garder) puis relancer l'analyse : le groupe est ignoré.
5. Modifier le seuil (0–10) : la valeur est conservée après redémarrage.
6. Sur un dossier de 10 000 photos, l'analyse reste de l'ordre de la seconde après le premier calcul (cache SQLite).

## 5. Normalisation et annulation

1. Dossier avec `sub/a.jpg` et `sub/b.jpg` de même date EXIF (`2023:10:25 10:00:00`).
2. Aller sur Normaliser → « Aperçu » : le dialogue liste 2 lignes `sub/a.jpg → 2023_10_25_1.jpg` et `sub/b.jpg → 2023_10_25_2.jpg`, avec dates min/max, conflits et dossiers vidés.
3. Décocher une ligne : elle est exclue ; « Appliquer » ne déplace que les lignes cochées.
4. Les fichiers sont à la racine et `.photo_sort_manifest.json` existe ; un sidecar éventuel suit sa photo.
5. « Annuler la dernière » : les fichiers reviennent dans `sub/`.
6. Relancer l'aperçu : « déjà normalisé » et aucune modification proposée.

## 6. Corbeille

1. Mettre 2 photos à la corbeille depuis la grille.
2. Aller sur Corbeille : les 2 lignes apparaissent avec taille totale.
3. Sélectionner une ligne → « Restaurer » : le fichier revient à son emplacement d'origine.
4. « Vider la corbeille » : confirmation, puis suppression définitive.

## 7. Dates, tags, export

1. Sélectionner une photo dans la grille → « Dates » : régler la date et un décalage (+2 h), appliquer ; la date EXIF affichée dans le culling est mise à jour et le sidecar contient `date_source: manual`.
2. Sélectionner une photo → « Taguer » : saisir `famille, vacances` ; les tags sont enregistrés dans le sidecar et le catalogue.
3. « Exporter » → CSV : `photo_sort_export.csv` est créé avec notes, tags, dates, dimensions.
4. « Exporter » → dossiers par note avec préfixe `$` : les copies sont rangées dans `4 etoiles/` / `non notees/` avec le préfixe `$$$$_`.
5. Option « déplacer » : les originaux sont déplacés au lieu d'être copiés.

## 8. Thème, réglages, aide

1. Bouton « ☀ Clair » / « ☾ Sombre » : toute l'interface bascule, y compris la barre latérale et les cartes ; le choix persiste au redémarrage.
2. Réglages : taille de police, seuil de doublons, dossier de cache affiché.
3. « Migration des notations `$` » : les fichiers préfixés `$` reçoivent un sidecar et perdent leur préfixe (conflits et collisions listés).
4. `?` ou « Aide (?) » : la table des raccourcis s'ouvre.

## 9. Affichage et robustesse

1. JPEG portrait avec `Orientation=6` : affichée droite.
2. Fichier `.heic` : affiché si `pillow-heif` est installé, sinon message d'erreur explicite.
3. Fichier corrompu : message d'erreur sans crash.
4. Fermer la fenêtre pendant un scan, une analyse de doublons ou une normalisation : l'application attend les workers et se ferme proprement.
5. Pendant un traitement, changer de dossier ou naviguer : un message « Occupé » bloque l'action.

## 10. Packaging et documentation

1. `pip install -e ".[dev,heic]"` fonctionne sur Python ≥ 3.10.
2. `QT_QPA_PLATFORM=offscreen pytest -q` passe (≥ 50 tests).
3. Le README décrit l'installation, les raccourcis, le sidecar, le catalogue, la corbeille, les limites et la licence MIT.
4. Les erreurs vont dans `~/.cache/photo_sort/photo_sort.log` et la console.
