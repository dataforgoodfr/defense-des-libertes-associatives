# 001. La structure de la base NocoDB est décrite en code et appliquée par scripts

2026-11-19 · Outillage · Acceptée · Jun Suzuki, avec l'équipe technique

## Contexte

Une base construite à la main dans l'interface de NocoDB ne se relit pas, ne se reproduit pas sur une autre instance et ne se reconstruit pas après une erreur. La base de test vivait sur l'instance partagée de Data For Good, et la base de production devait se construire de zéro sur Clever Cloud.

## Décision

`nocodb/schema/schema_v1.py` décrit la structure de la base : tables, champs, liens entre tables, options des listes déroulantes. Des scripts y conforment n'importe quelle instance :

- `apply.py` crée ce qui manque. Il ne supprime rien, ne change jamais le type d'un champ et signale chaque écart (`DRIFT`).
- `drop.py` est le seul moyen de supprimer un champ ou une valeur, avec une date et une raison par entrée, parce qu'une suppression peut détruire des données saisies.
- Chaque script se relance sans risque, et son `--dry-run` montre le plan avant toute modification.

Les scripts n'utilisent que Python 3 et curl, sans bibliothèque à installer.

Les valeurs des listes de référence (secteurs, motifs…) sont aujourd'hui elles aussi dans `schema_v1.py`. Ce sont des lignes de tables, donc des données et non de la structure : faut-il les gérer dans le code ou dans NocoDB ? La question reste ouverte.

## Options écartées

- **Construire la base dans l'interface** : rien ne garde la trace des changements, et la base ne se reconstruit pas.
- **Vérifier en continu (CI) que la base de production suit le schéma** : non retenu, raison non documentée. Cela aurait demandé un jeton NocoDB dans les secrets d'un dépôt public.

## Conséquences

- Un changement de structure passe par une pull request relue, puis par un `--dry-run` lancé à la main.
- Changer le type d'un champ ou renommer un champ demande une migration : `apply.py` retrouve les champs par leur titre, et un titre modifié crée un nouveau champ vide.
- Un écart introduit dans l'interface n'apparaît qu'au `--dry-run` suivant.
- Les vues et la fiche de saisie ne sont pas scriptées.
