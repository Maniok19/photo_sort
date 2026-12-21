---
Title: Interface française, aide raccourcis et accessibilité
Type: grilling
Status: resolved
Blocked by:
---

## Question

Décider la traduction française complète (chaînes centralisées), l'aide raccourcis `?`, la navigation clavier, le focus visible, les contrastes AA, la taille de police et le thème clair/sombre. Prévoir une structure i18n prête pour l'anglais plus tard.

## Answer

- **Langue** : interface 100 % française, chaînes centralisées dans un module i18n (structure prête pour l'anglais plus tard).
- **Aide** : overlay `?` des raccourcis + infobulles sur tous les boutons.
- **Clavier** : navigation complète, raccourcis par mode, focus visible (`:focus`), `StrongFocus` sur les boutons.
- **Contraste** : AA (texte secondaire éclairci), taille de police réglable.
- **Thème** : clair/sombre avec bascule (voir ticket 05).
