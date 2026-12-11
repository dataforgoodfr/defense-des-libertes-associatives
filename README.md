# Défense des libertés culturelles

Base des atteintes aux libertés culturelles recensées par le [SMA](https://www.sma-syndicat.org/) (syndicat des musiques actuelles) et l'[OLA](https://libertesassociatives.org/) (observatoire des libertés associatives), qui saisissent les cas dans NocoDB ; le futur site public ne montrera que les cas validés.

## Liens

- Documentation fonctionnelle : [Outline](https://outline.services.dataforgood.fr/collection/projet-saison-15-defense-des-libertes-culturelles-heYLqfnqYT)
- Discussions : [canal Mattermost du projet](https://mattermost.services.dataforgood.fr/data-for-good/channels/15-defense-libertes-associatives-onboarding)
- Backlog : [issues GitHub](https://github.com/dataforgoodfr/defense-des-libertes-associatives/issues)

## Contribuer

[CONTRIBUTING.md](CONTRIBUTING.md) explique comment prendre une issue, nommer sa branche, ouvrir une pull request et la faire relire. Le dépôt est public : aucun cas, fichier de données ni secret n'y entre.

## Contenu du dépôt

| Dossier | Contenu |
|---|---|
| `nocodb/` | Déploiement de NocoDB sur Clever Cloud et environnement local (voir `nocodb/README.md`) |
| `nocodb/postgres/` | Schéma SQL de la base des cas, droits Administrateur et Partenaire, et scripts d'installation (voir `nocodb/README.md`) |
| `decisions-architecture/` | Journal des décisions d'architecture (ADR), une par fichier |
| `lab/` | Travaux du Lab (détection et plaidoyer), un dossier par issue (voir `lab/README.md`) |

## Installation

Les scripts n'utilisent que la bibliothèque standard de Python (3.12 ou plus) et curl. [uv](https://docs.astral.sh/uv/) installe la bonne version de Python :

```bash
uv sync
uv run nocodb/postgres/installer.py
```

Le script crée la base dans le PostgreSQL local, qui doit tourner. `nocodb/README.md` détaille toutes les étapes et le fichier `nocodb/.env`, ignoré par git, que lisent les scripts.

## Vérifications

Une pull request qui modifie du code Python passe par Ruff ; une pull request qui modifie les workflows passe par yamllint. Pour lancer les mêmes vérifications en local :

```bash
uvx ruff check .
uvx yamllint .github/workflows/
```

Pour que Ruff corrige le code à chaque commit, installer les hooks [pre-commit](https://pre-commit.com/) une fois :

```bash
uvx pre-commit install
```
