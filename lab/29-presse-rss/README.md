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
| `medias.py` | Conventions sur les médias (blocage posé automatiquement ou saisi à la main) |
| `reglages.py` | Lecture des réglages modifiables sans toucher au code (fichiers TOML de `config/`) |

**Base de données** (`src/data_ref/`) :

| Module | Rôle |
|---|---|
| `init_base.py` | Création d'une base vide ; le schéma y est commenté table par table, et détaillé dans [`docs/schema-base.md`](docs/schema-base.md) |
| `orientations.py` | Orientations politiques écrites à la création de la base |
| `exporter_referentiel.py`, `importer_referentiel.py` | Export en CSV des données de référence (médias, flux, orientations, communes) et import dans une base (règles dans `referentiel.py`) |

**Médias et flux** (`src/fournisseurs/`) : `ajouter_fournisseur.py` ajoute un média et ses flux RSS.

Bibliothèque standard uniquement, Python 3.12 ou plus.

## Comment lancer

Depuis `lab/29-presse-rss/`, créer une base vide (`lab/data/libertes_culturelles.db` par défaut, ou `--db CHEMIN`) :

```
uv run python src/data_ref/init_base.py
```

Une base existante n'est jamais écrasée, sauf avec `--recommencer` (données perdues).

Ajouter un média et son flux :

```
uv run python src/fournisseurs/ajouter_fournisseur.py --nom "WebThéâtre" --domaine webtheatre.fr --categorie National --flux "https://www.webtheatre.fr/spip.php?page=backend"
```

Exporter les médias et flux d'une base, puis les importer dans une autre :

```
uv run python src/data_ref/exporter_referentiel.py --tables fournisseurs flux
uv run python src/data_ref/importer_referentiel.py --db AUTRE.db
```

Les fichiers sont dans `output/referentiel/` (ou `--repertoire`) : CSV en UTF-8, séparateur « ; ». Pour les remplir à la main :

| Fichier | Colonnes |
|---|---|
| `fournisseurs.csv` | `nom;type;domaine_principal;categorie;copyright;paywall;blocage_anti_bot;date_maj_utc` ; `categorie` : National, Régional ou Autre ; `paywall` : 1, 0 ou vide |
| `flux.csv` | `media;type;url;actif;a_retravailler;notes_probleme` ; `media` : nom exact du média ; `type` : `flux_rss` ou `sitemap` ; `actif` : 1 ou 0 |
| `orientations.csv` | `nom;famille` |
| `communes.csv` | `code_insee;nom;population` (population facultative) |

L'import laisse telles quelles les lignes déjà en base (sauf avec `--mettre-a-jour`) et saute un fichier absent ; une erreur dans un fichier annule tout l'import.

Les tests :

```
uv run python -m unittest discover -s tests -t .
```

## Résultats

Pas encore de résultats : ils viendront avec la collecte et la détection.

## Limites

- Aucune donnée n'est versionnée : la base, les rapports (`output/`) et les journaux (`monitoring/`) restent en local.
- Scraping : petits volumes, et on ne force pas un site qui bloque, tant que la légalité n'est pas tranchée.
