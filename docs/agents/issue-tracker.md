# Issue tracker : Markdown local

Les issues et les specs de ce dépôt vivent sous forme de fichiers markdown dans `.scratch/`.

## Conventions

- Un feature par dossier : `.scratch/<feature-slug>/`
- La spec est `.scratch/<feature-slug>/spec.md`
- Les issues d'implémentation sont un fichier par ticket dans `.scratch/<feature-slug>/issues/<NN>-<slug>.md`, numérotées à partir de `01`, jamais un seul fichier combiné
- L'état de triage est une ligne `Status:` en haut de chaque fichier d'issue (voir `triage-labels.md` pour les chaînes de rôle)
- Les commentaires et l'historique de conversation s'ajoutent en bas du fichier sous un titre `## Comments`

## Quand une skill dit « publier dans l'issue tracker »

Créer un nouveau fichier sous `.scratch/<feature-slug>/` (en créant le dossier au besoin).

## Quand une skill dit « récupérer le ticket concerné »

Lire le fichier au chemin référencé. L'utilisateur passe normalement le chemin ou le numéro d'issue directement.

## Opérations wayfinder

Utilisées par `/wayfinder`. La **carte** est un fichier avec un fichier **enfant** par ticket.

- **Carte** : `.scratch/<effort>/map.md` (le corps Notes / Décisions prises / Brouillard).
- **Ticket enfant** : `.scratch/<effort>/issues/NN-<slug>.md`, numéroté à partir de `01`, avec la question dans le corps. Une ligne `Type:` enregistre le type (`research`/`prototype`/`grilling`/`task`) ; une ligne `Status:` enregistre `claimed`/`resolved`.
- **Blocage** : une ligne `Blocked by: NN, NN` en haut. Un ticket est débloqué quand chaque fichier listé est `resolved`.
- **Frontière** : parcourir `.scratch/<effort>/issues/` pour les fichiers ouverts, non bloqués et non réclamés ; le premier par numéro gagne.
- **Réclamer** : mettre `Status: claimed` et sauvegarder avant tout travail.
- **Résoudre** : ajouter la réponse sous un titre `## Answer`, mettre `Status: resolved`, puis ajouter un pointeur de contexte (résumé + lien) aux Décisions prises de la carte dans `map.md`.
