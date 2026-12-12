# 003. Le site public est construit en Next.js et lit NocoDB côté serveur

2026-12-10 · Site public · Proposée · Sifeddine, avec Cléo, Nader, Mathieu, Séverine et Jun

## Contexte

Le site public doit afficher les cas validés : carte, graphique par année, liste paginée avec filtres (#5, #8). Le MVP est attendu pour le 8 janvier 2027.

Contraintes :
- l'équipe front connaît surtout React (et Next.js pour une partie) ;
- le site sert au plaidoyer, donc il doit être bien référencé et accessible ;
- un POC de page d'accueil existe en HTML/CSS + p5.js (carte, graphique, curseur temporel, filtres) ;
- les cas sont saisis et validés dans NocoDB, et un cas validé doit apparaître sur le site sans délai ;
- les textes éditoriaux et les logos doivent pouvoir être modifiés par l'administrateur (#17, #68, #69).

## Décision

- **Front en Next.js (React)** : la majorité de l'équipe peut contribuer, et le rendu côté serveur (SSR) améliore le référencement.
- **Le POC p5.js est repris pour le MVP** : la carte et le graphique restent dessinés en p5.js, dans des composants client. La logique de filtrage du POC est conservée. Le reste de la page (header, listes, footer) est réécrit en composants React.
- **Next.js lit NocoDB côté serveur** : le jeton NocoDB n'est jamais envoyé au navigateur. Pas de back dédié pour le MVP.
- **Mise à jour du site** : un webhook NocoDB déclenche la revalidation des pages dès qu'un cas change. Une revalidation périodique (par ex. toutes les heures) sert de filet de sécurité si un webhook échoue.
- **Textes éditoriaux et logos** : stockés dans des tables NocoDB et lus par le site de la même façon que les cas. L'administrateur les modifie dans NocoDB, sans espace admin à développer dans le site (#17).

## Options écartées

- **p5.js pour tout le site** : bibliothèque de dessin, peu adaptée à la navigation, aux formulaires, à l'accessibilité et au référencement.
- **Angular** : moins connu de l'équipe que React.
- **React seul, sans Next.js** : pas de rendu côté serveur, donc moins bon référencement.
- **Back dédié (API intermédiaire)** : plus de contrôle, mais du travail en plus pour le MVP. À reconsidérer si les besoins de droits l'imposent (#42).
- **Export périodique des données vers le site** : abandonné, car un cas validé doit être visible tout de suite (weekly du 2026-12-08).
- **Carte et graphique en SVG dès le MVP** (`d3-geo`, Recharts) : meilleur pour l'accessibilité, mais plus long à développer. Reporté après le MVP.

## Conséquences

- La carte et le graphique en `<canvas>` ne sont ni accessibles ni indexables. La liste paginée des cas (#59) donne une version accessible et indexable des mêmes données.
- Le site a besoin d'un hébergement Node.js (#44).
- Next.js expose une route de revalidation protégée par un secret, appelée par le webhook NocoDB.
- Les tables des textes éditoriaux et des logos restent à créer dans le schéma. À confirmer pour le MVP (#68, #69).
- La connexion des administrateurs passe par NocoDB (#18, #70). La double authentification (#71) reste à vérifier.
- À revoir après le MVP : carte et graphique en SVG, back dédié si nécessaire.

Voir #41, #42, #44, #59, #68, #69, #70, #71.
