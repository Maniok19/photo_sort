# Audit photo_sort — findings de référence

Source : audit du 2026-12-20 sur `photo_sort.py` (1 092 lignes, PyQt6 + Pillow 13 + imagehash).
Statut des preuves : **[vérifié]** = reproduit par exécution ; sinon lecture de code.

## Critiques

- **C1 — Normalisation non idempotente** (`NormWorker.run`, l. 279-290). `dest.exists()` est vrai quand le fichier est déjà correctement nommé ; il est renommé `_2`, `_3`… à chaque passage. `elif p != dest` (l. 289) est du code mort. **[vérifié]** run 1 : `_1,_2` ; run 2 : `_1,_3` ; run 3 : `_1,_2`.
- **C2 — Erreurs avalées dans les workers**. `NormWorker` fait `print()` et émet `done(total)` même si des renommages échouent → « Successfully normalised N photos » mensonger. Une exception non prévue (ex. `path.stat()` dans `get_photo_date`, l. 85) tue le thread sans signal `done` → UI figée. `DupWorker` idem.
- **C3 — Crash à la fermeture pendant un worker**. Aucun `closeEvent`/annulation ; `QThread` détruit en cours → `abort`. **[vérifié]** exit 134, `QThread: Destroyed while thread is still running`.
- **C4 — Ranker : Previous après la fin** (`_show`, l. 845-856). L'image est masquée à la fin ; `prev()` recharge le pixmap mais ne remet jamais `img.setVisible(True)` ni ne cache « All photos rated! ». **[vérifié]**.
- **C5 — Doublons : groupement non transitif et paires orphelines** (l. 222-248). A~B et B~C mais A≁C → C perdu. Groupes aplatis en `(base, autre)` : si la base est supprimée, les autres doublons ne sont jamais proposés. **[vérifié]**.
- **C6 — Performance doublons O(n²)**. **[vérifié]** 2 000 hashes → 21 s ; ~9 min pour 10 000.
- **C7 — Affichage photos**. Orientation EXIF ignorée (`QPixmap(path)` sans `autoTransform`) **[vérifié]** ; HEIC dans `SUPPORTED_EXT` mais Qt ne le décode pas → « Failed to load » **[vérifié]** (formats Qt sans `heic`) ; décodage pleine résolution puis redimensionnement → pic mémoire.
- **C8 — Changement de dossier incohérent**. `_select_folder` (l. 1053) ne réinitialise aucune page ; `DupPage._act` (l. 606) met à la corbeille dans le nouveau dossier des paires de l'ancien ; `RankPage` garde l'ancienne liste.

## Moyens

- **M1 — API privée** : `img._getexif()` (l. 72) fonctionne sur Pillow 13 mais est non publique/dépréciée ; préférer `getexif()` + `get_ifd(ExifTags.IFD.Exif)`.
- **M2 — Dates** : `min(EXIF, mtime, ctime)` ; sous Linux `ctime` = changement d'inode, pas création ; une date EXIF erronée gagne ; pas de sous-secondes/terminateurs nuls.
- **M3 — Fichiers AppleDouble `._foo.jpg`** inclus par `find_photos` → renommés comme photos ou « Failed to load ».
- **M4 — Ordre non déterministe** : `find_photos` ne trie pas ; le dossier trash est parcouru avant d'être filtré.
- **M5 — Ranker destructif sur noms** : `_apply` (l. 890) renomme un fichier non daté en `$$$$_AAAA_MM_JJ_1.jpg` en perdant le nom d'origine **[vérifié]** ; collision off-by-one ; `date_re` non ancré.
- **M6 — DupPage** : « Keep Both » non mémorisé ; pas de retour arrière ; compteur « Pair x/y » faux après paires ignorées ; `resizeEvent` recharge les deux images.
- **M7 — Thread UI** : `ImageCard.set_image`, `RankPage._show` et `resizeEvent` décodent sur le thread UI → gel ; `get_resolution` rouvre l'image (3ᵉ décodage).
- **M8 — Code mort / mineur** : `ImageCard.clear` jamais appelé ; `RankPage.rbtns` inutilisé ; `DupWorker` n'émet pas la progression finale ; « No duplicates found! » aussi quand le dossier est vide/illisible.
- **M9 — Projet** : aucun test, aucune CI, pas de `pyproject.toml`, erreurs en `print`, Python ≥ 3.10 non documenté, `pillow-heif` requis dans `requirements.txt` mais optionnel dans le code, UI en anglais.
- **M10 — README** : « based on EXIF metadata dates » alors que repli sur dates fichier ; ne mentionne ni PyQt6, ni trash, ni HEIC, ni version Python.

## Forces

Découpage UI lisible par page ; thème centralisé ; workers `QThread` avec signaux ; suppression vers `_photo_sort_trash` ; collisions de noms gérées ; dossier trash exclu ; HEIC optionnel ; fonctions pures exploitables (`get_photo_date`, `find_photos`, `move_to_trash`, `RankPage._apply`) ; UX raccourcis + comparaison côte à côte + progression + confirmation.
