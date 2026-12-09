# 002. Le serveur Next.js lit les cas validés directement dans NocoDB

2026-12-03 · Architecture · Acceptée · Mathieu Raimbault, avec l'équipe Front

## Contexte

Le site public n'affiche que les cas au statut « Validé » (décidé le 2026-10-25 : validé = publié). Il faut choisir comment il lit ces cas dans la base NocoDB, hébergée sur Clever Cloud.

Contraintes relevées dans #42 :

- un jeton NocoDB voit toute la base, brouillons compris : il ne doit jamais être exposé au navigateur ;
- aucun cas n'entre dans ce dépôt public, car un cas retiré resterait dans l'historique git, les forks et les clones ;
- un cas retiré doit pouvoir disparaître rapidement du site.

La piste de départ était un export à plat des cas validés, produit depuis la base par un job journalier (décision du 2026-10-02, non consignée).

## Décision

Le serveur Next.js du site, hébergé sur Clever Cloud, interroge directement le service NocoDB :

- seul le serveur Next.js récupère les cas, et uniquement ceux au statut « Validé » ;
- le jeton NocoDB est stocké uniquement sur le serveur Next.js et n'est jamais accessible depuis le front ;
- les données affichées sont revalidées après un délai fixe (de l'ordre de 10 minutes) ou par un webhook NocoDB quand les données changent ;
- pour retirer un cas en urgence, on change son statut dans NocoDB.

L'équipe Front récupère ainsi directement les données dont elle a besoin. Le choix des champs exposés et leur mise en forme (auteurs, sources, secteurs, commune et coordonnées) lui reviennent et sortent du cadre de cet ADR.

## Options écartées

- **Export des cas validés (job qui produit un fichier lu par le site)** : il demande un stockage, ajoute de la latence entre la validation d'un cas et sa publication, et impose un workflow supplémentaire inutile.

## Conséquences

- Il n'y a ni export ni stockage intermédiaire. Un cas validé apparaît sur le site à la revalidation suivante.
- La règle « seuls les cas Validé » repose sur le code serveur de Next.js. Toute nouvelle route qui lit NocoDB doit appliquer ce filtre.
- Le site dépend de la disponibilité de NocoDB.
- La décision du 2026-10-02 (export à plat lu par le site) est abandonnée.

Voir #42, #41 (stack du site public) et #43 (implémentation).
