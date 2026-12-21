# Audit UI photo_sort v1 — findings de référence

Source : captures réelles des 4 écrans (welcome, duplicates, normaliser, ranker) + lecture de `photo_sort.py`.

## Forces

- Thème sombre cohérent, hiérarchie titre/sous-titre lisible, sidebar de modes claire.
- Gros aperçu image, raccourcis clavier, états vides explicites.
- Sécurité de base : corbeille `_photo_sort_trash`, aperçu + undo de normalisation, cache de hashes.

## Faiblesses UI

- **U1 — Écrans trop vides** : Normaliser ≈ 80 % de vide ; Ranker = une photo plein cadre sans contexte (ni vignettes, ni voisines).
- **U2 — Doublons** : 2 membres affichés à la fois, pas de bande de vignettes du groupe, pas de zoom, compteur « Group 1/2 — 1/1 » ambigu, deux boutons rouges de même poids, « Previous » peu contrasté.
- **U3 — Texte secondaire illisible** : infos image en 12 px `#8A8AA0` sur fond sombre.
- **U4 — Aucun feedback de sécurité** : suppression sans toast « Annuler », pas de gestionnaire de corbeille, pas d'historique.
- **U5 — Aucun contexte** : pas de barre de statut (N photos, sélection, taille), pas de panneau EXIF, pas de « révéler dans le dossier ».
- **U6 — Pas de vue d'ensemble** : impossible de voir 50 photos, filtrer, comparer, multi-sélectionner.
- **U7 — Interface 100 % anglaise** alors que l'utilisateur travaille en français.
- **U8 — Icônes emoji** incohérentes selon les plateformes, pas de design tokens, pas de thème clair.
- **U9 — Pas de reprise de session** : position du Ranker, groupes traités, filtres perdus à la fermeture.
- **U10 — Pas de correction de date / aperçu enrichi** avant normalisation.

## Features demandées (v2)

- **F1** Catalogue SQLite local (photos, notes, tags, historique, corbeille, sessions, vignettes).
- **F2** Grille de vignettes virtualisée + filtres + tri + multi-sélection.
- **F3** Mode culling plein écran : loupe, filmstrip, zoom/pan, comparaison 2–4, EXIF.
- **F4** Notation non destructive en sidecar JSON/XMP ; préfixe `$` en option d'export.
- **F5** Corbeille intégrée + undo global + historique + toasts.
- **F6** Interface française, aide raccourcis `?`, accessibilité (focus, contraste, thème clair/sombre).
- **F7** Design soigné : tokens, typographie, icônes SVG, animations discrètes, états vides illustrés.
- **F8** Export CSV, dossiers par note/date, préfixe `$`.
- **F9** Assistant de workflow + correction de dates EXIF + aperçu de normalisation enrichi.
- **F10** Tests, CI, packaging et README v2.

## Hors scope

RAW/vidéo, IA visages/tri sémantique, cloud/mobile, changement de framework UI.
