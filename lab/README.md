# Lab

Le Lab mène des explorations en parallèle du produit, en deux squads (EPIC #21, label `r&d`) :

- **Détection** (#23) : trouver de nouvelles sources de cas (presse, arrêtés, délibérations…) et mesurer ce qu'on peut en extraire automatiquement. Les cas potentiels vont au SMA, qui les trie et les saisit : le Lab n'alimente pas la base directement.
- **Plaidoyer** (#22) : analyser les cas déjà collectés par le SMA et l'OLA pour produire les chiffres et tendances dont le SMA a besoin pour son plaidoyer.

## Démarche

- Une issue, une question à la fois.
- Partir du modèle de données (`nocodb/schema/schema_v1.py`) et de ses champs.
- Détection : mesurer la précision (part de vrais cas), le rappel sur les cas connus du SMA, le volume par semaine, le remplissage par champ.
- Plaidoyer : partir des questions du SMA (#24) ; chaque chiffre indique ses données, sa période et son nombre de cas.
- Méthodes classiques d'abord ; un LLM seulement en dernier recours, signalé dans les résultats.

## Organisation

```
lab/<n° issue>-<description>/    ex. lab/29-presse-rss/, sur la branche poc/29-presse-rss
├── README.md    question, comment lancer, résultats, limites
├── config/      sources, lexiques, regex, seuils (TOML commentés)
├── src/         scripts ou notebooks
└── tests/
```

Ce qui sert à plusieurs travaux va dans `lab/commun/`, quand un deuxième en a besoin.

## Ce qu'on pousse

Le code qui reproduit le résultat, la config et le README avec ses chiffres agrégés. Pas tout son dossier de travail local : ni versions abandonnées, ni scripts ponctuels. Les notebooks sont poussés sans leurs sorties.

Le dépôt est public : aucune donnée n'y entre (fichiers du SMA et de l'OLA, articles, bases, exports, listes de cas). Les données restent en local et les extraits se partagent sur le canal Mattermost du Lab. Tant que la légalité du scraping n'est pas tranchée : petits volumes, et on ne force pas un site qui bloque.
