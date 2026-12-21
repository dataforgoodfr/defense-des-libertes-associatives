# 29 — Veille presse (RSS)

## Question

Peut-on repérer automatiquement, dans la presse en ligne, des cas d'entrave à la liberté de création et de diffusion culturelle (spectacles annulés, expositions retirées, subventions coupées…) survenus en France, et les préparer pour la saisie par le SMA ?

Démarche prévue : lire les flux RSS, sitemaps et recherches Google actualités des médias, garder les articles, repérer les cas probables par un score explicable (méthodes classiques, sans LLM), puis remplir automatiquement les champs de la grille de saisie d'un cas.

## Contenu actuel

Le travail arrive par petites PR successives. **Socle commun** (`src/commun/`), sur lequel s'appuient toutes les suivantes :

| Module | Rôle |
|---|---|
| `chemins.py` | Emplacement de la base SQLite (`lab/data/libertes_culturelles.db`, hors dépôt) et option `--db` commune à tous les scripts |
| `base.py` | Ouverture de la base avec les mêmes réglages partout (clés étrangères, mode WAL), reprise quand la base est occupée, verrou pour empêcher deux exécutions en même temps |
| `urls.py` | Nettoyage des URL d'articles (clé de dédoublonnage), URL à proposer dans un cas (jamais un lien Google), identifiant d'article de l'éditeur |
| `dates.py` | Dates UTC au format des colonnes de la base |
| `journal.py` | Traces horodatées en console et dans un fichier mensuel par opération (`monitoring/`), progression des traitements longs |
| `reglages.py` | Lecture des réglages modifiables sans toucher au code (fichiers TOML de `config/`) |

**Base de données** (`src/data_ref/`) :

| Module | Rôle |
|---|---|
| `init_base.py` | Création d'une base vide ; le schéma y est commenté table par table, et détaillé dans [`docs/schema-base.md`](docs/schema-base.md) |
| `orientations.py` | Orientations politiques écrites à la création de la base |

Bibliothèque standard uniquement, Python 3.12 ou plus.

## Comment lancer

Depuis `lab/29-presse-rss/`, créer une base vide (`lab/data/libertes_culturelles.db` par défaut, ou `--db CHEMIN`) :

```
uv run python src/data_ref/init_base.py
```

Une base existante n'est jamais écrasée, sauf avec `--recommencer` (données perdues).

Les tests :

```
uv run python -m unittest discover -s tests -t .
```

## Résultats

Pas encore de résultats : ils viendront avec la collecte et la détection.

## Limites

- Aucune donnée n'est versionnée : la base, les rapports (`output/`) et les journaux (`monitoring/`) restent en local.
- Scraping : petits volumes, et on ne force pas un site qui bloque, tant que la légalité n'est pas tranchée.
