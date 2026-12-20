---
Title: Fiabilité des workers et cycle de vie (erreurs, annulation, fermeture, changement de dossier)
Type: grilling
Status: resolved
Blocked by: 01
---

## Question

Décider le contrat d'erreur des workers (signal `error`, compteur d'échecs, messages UI), la stratégie d'annulation (`requestInterruption` + `wait`), le comportement à la fermeture de fenêtre (`closeEvent`), et la réinitialisation des pages au changement de dossier. Couvre `C2`, `C3`, `C8`.

## Answer

- **Contrat d'erreur** : chaque worker émet un signal `error(str)` ; `NormWorker` et `DupWorker` comptent les échecs et les remontent distinctement du total ; l'UI affiche un message clair (succès partiel / échec) au lieu de « Successfully normalised N photos ».
- **Annulation et fermeture** : annulation coopérative via `requestInterruption()` vérifiée dans les boucles + `wait()` ; `MainWindow.closeEvent` demande l'interruption et attend la fin des workers avant de fermer.
- **Changement de dossier** : bloqué (bouton/dialog désactivé ou refusé) tant qu'un worker tourne.
- **Réinitialisation** : au changement de dossier, toutes les pages sont réinitialisées (paires, photos, progression, messages).
