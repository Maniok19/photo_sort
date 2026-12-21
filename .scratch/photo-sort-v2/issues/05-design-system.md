---
Title: Design system et thème (tokens, clair/sombre, icônes, animations)
Type: grilling
Status: resolved
Blocked by:
---

## Question

Décider les tokens de design (couleurs, typographie, espacements, rayons, ombres), le thème clair/sombre, le jeu d'icônes SVG, les animations discrètes (transitions, toasts, hover) et les composants (boutons, cartes, barre de statut, dialogues). Cible : plaisir d'utilisation, cohérence, accessibilité AA.

## Answer

- **Thème** : sombre par défaut, thème clair disponible avec bascule instantanée (persistée dans `QSettings`).
- **Direction visuelle** : sombre élégant violet, continuité v1 raffinée (tokens centralisés : couleurs, typographie, espacements, rayons, ombres).
- **Icônes** : SVG vectorielles cohérentes (plus d'emojis), états hover/focus/pressed.
- **Animations** : discrètes — fondu entre photos, transition de page, toast qui glisse, barre de progression fluide.
- **Composants** : boutons hiérarchisés (primaire / secondaire / danger / ghost), cartes, barre de statut, toasts, dialogues, états vides illustrés.
- **Accessibilité** : contrastes AA, focus visible, taille de police réglable.
