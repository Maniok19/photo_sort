# Docs de domaine

Comment les skills d'ingénierie consomment la documentation de domaine de ce dépôt lors de l'exploration du codebase.

## Avant d'explorer, lire

- **`CONTEXT.md`** à la racine du dépôt, ou
- **`CONTEXT-MAP.md`** à la racine s'il existe : il pointe vers un `CONTEXT.md` par contexte. Lire chacun de ceux pertinents pour le sujet.
- **`docs/adr/`** : lire les ADRs qui touchent la zone où l'on va travailler. Dans les dépôts multi-contextes, vérifier aussi `src/<context>/docs/adr/` pour les décisions propres au contexte.

Si un de ces fichiers n'existe pas, **continuer silencieusement**. Ne pas signaler son absence ; ne pas proposer de le créer d'avance. La skill `/domain-modeling` (atteinte via `/grill-with-docs` et `/improve-codebase-architecture`) les crée paresseusement quand des termes ou des décisions sont réellement tranchés.

## Structure des fichiers

Dépôt single-context (la plupart des dépôts) :

```
/
├── CONTEXT.md
├── docs/adr/
│   ├── 0001-event-sourced-orders.md
│   └── 0002-postgres-for-write-model.md
└── src/
```

Dépôt multi-context (présence de `CONTEXT-MAP.md` à la racine) :

```
/
├── CONTEXT-MAP.md
├── docs/adr/                          ← décisions globales au système
└── src/
    ├── ordering/
    │   ├── CONTEXT.md
    │   └── docs/adr/                  ← décisions propres au contexte
    └── billing/
        ├── CONTEXT.md
        └── docs/adr/
```

## Utiliser le vocabulaire du glossaire

Quand une sortie nomme un concept de domaine (titre d'issue, proposition de refactoring, hypothèse, nom de test), utiliser le terme tel que défini dans `CONTEXT.md`. Ne pas dériver vers des synonymes que le glossaire évite explicitement.

Si le concept nécessaire n'est pas encore dans le glossaire, c'est un signal : soit on inventé un langage que le projet n'utilise pas (reconsidérer), soit il y a un vrai manque (le noter pour `/domain-modeling`).

## Signaler les conflits d'ADR

Si une sortie contredit un ADR existant, le signaler explicitement plutôt que de passer outre silencieusement :

> _Contredit ADR-0007 (event-sourced orders), mais vaut la peine de rouvrir parce que…_
