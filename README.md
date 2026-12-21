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
| `nocodb/schema/` | Scripts qui créent et font évoluer le schéma de la base (voir `nocodb/schema/README.md`) |
| `decisions-architecture/` | Journal des décisions d'architecture (ADR), une par fichier |
| `lab/` | Travaux du Lab (détection et plaidoyer), un dossier par issue (voir `lab/README.md`) |
| `web/` | Site public en Next.js et design system dans Storybook (voir `web/README.md`) |

## Installation

Les scripts n'utilisent que la bibliothèque standard de Python (3.12 ou plus) et curl. [uv](https://docs.astral.sh/uv/) installe la bonne version de Python :

```bash
uv sync
uv run nocodb/schema/apply.py --dry-run
```

Les scripts de schéma lisent l'adresse de l'instance NocoDB, un token d'API et l'identifiant de la base dans `~/.config/d4g/nocodb.env`, hors du dépôt ; `nocodb/schema/README.md` détaille ce fichier.

## Vérifications

Chaque pull request passe par les hooks [pre-commit](https://pre-commit.com/) du dépôt (`.pre-commit-config.yaml`) : Ruff pour le Python, yamllint pour les fichiers YAML et quelques contrôles de base. La CI les lance avec le workflow commun de [d4g-ci](https://github.com/dataforgoodfr/d4g-ci). Pour lancer les mêmes vérifications en local :

```bash
uvx pre-commit run --all-files
```

Pour qu'elles se lancent à chaque commit, installer les hooks une fois :

```bash
uvx pre-commit install
```
