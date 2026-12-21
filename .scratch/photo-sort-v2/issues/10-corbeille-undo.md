---
Title: Corbeille intégrée, undo global, historique et toasts
Type: grilling
Status: resolved
Blocked by: 06
---

## Question

Décider la corbeille intégrée (lister, restaurer, vider, taille), l'undo global (dernier lot de suppressions, renommages, notes), l'historique consultable des actions, les toasts « Annuler », et la politique de rétention/emplacement de la corbeille.

## Answer

- **Corbeille** : corbeille applicative dans `~/.cache/photo_sort/trash` (table `trash` du catalogue), avec restauration, vidage et affichage de la taille ; les fichiers déplacés gardent leur chemin d'origine.
- **Undo global** : dernier lot (suppressions, renommages, notes) annulable ; historique consultable (append-only, `undone_at`, `session_id`).
- **Toasts** : « Annuler » après chaque action destructive, disparition automatique.
- **Rétention** : conservation jusqu'au vidage manuel ; purge possible par ancienneté.
- **Sécurité** : jamais de suppression définitive sans confirmation ; restauration vers le chemin d'origine (collision → suffixe).
