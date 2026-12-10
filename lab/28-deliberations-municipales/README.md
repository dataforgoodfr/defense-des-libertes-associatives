# 28 — Délibérations municipales

Repérer des cas d'entrave à la liberté de création et de diffusion culturelle dans les actes
publiés par les collectivités : délibérations au format SCDL (`scdl/deliberations`) d'abord,
Delib'IA ensuite. Des essais hors SCDL complètent la recherche : arrêtés, décisions du maire,
commissions permanentes, décisions des tribunaux administratifs. Spécification : `lab/docs/specs.md` § 10. Plan : `lab/docs/progress.md` § 5.
Avancement et comptes rendus d'itération : `docs/`.

## Arborescence

```
28-deliberations-municipales/
├── README.md
├── docs/
│   ├── avancement.md                 synthèse, une ligne par itération
│   ├── synthese-niveaux-actes.md     où trouver les actes, par niveau et type d'acte
│   ├── iteration-0-reconnaissance.md compte rendu de l'itération 0
│   └── iteration-0-sources-hors-scdl.md  arrêtés, décisions du maire, commissions permanentes,
│                                     tribunaux administratifs (§ 9)
├── src/
│   ├── exploration/
│   │   ├── chercher_cas_scdl.py      recherche de cas connus dans le SCDL
│   │   └── brouillons/               scripts jetables des essais hors SCDL, dont tribunaux
│   │                                 administratifs (voir leur README)
│   └── requetes/
│       └── cas_sma_actes.sql         export des cas de référence (lecture seule)
├── inputs/    exports fournis (cas) ─────────────┐
├── outputs/   résultats CSV                      │ non versionnés
├── cache/     fichiers téléchargés, par source   │ (.gitignore)
└── logs/      journaux mensuels ─────────────────┘
```

`config/` et `tests/` arrivent avec le collecteur (itération 1). Le script d'exploration
ci-dessous n'a pas de test : c'est un outil de mesure ponctuel, pas du code de production.

## Rechercher des cas connus dans le SCDL

1. Exporter les cas avec `src/requetes/cas_sma_actes.sql` (base SQLite du Lab, lecture seule).
   Le filtre `reference` de la requête choisit les cas. Déposer le CSV dans `inputs/`.
   Séparateur tabulation, « ; » ou « , », avec ou sans ligne d'en-tête.
2. Lancer, depuis ce dossier :

   ```
   uv run python src/exploration/chercher_cas_scdl.py --cas inputs/cas_reel.csv --sortie outputs/cas_reel
   ```

| Option | Défaut | Rôle |
|---|---|---|
| `--cas` | `inputs/cas_sma.csv` | fichier des cas |
| `--sortie` | `outputs/` | dossier des résultats |
| `--fenetre-jours` | 180 | délibérations retenues à ± N jours de la date du cas |
| `--cache` | `cache/` | fichiers SCDL téléchargés (environ 1 Go au premier passage) |
| `--logs` | `logs/` | journal `chercher_cas_scdl_AAAA-MM.log` |
| `--rafraichir` | non | retélécharger catalogues et fichiers |

Durée : environ 20 min au premier passage (téléchargements), 2 à 5 min ensuite.
Suivi pendant l'exécution : `Get-Content -Wait logs\chercher_cas_scdl_AAAA-MM.log`.

Sorties :
- `cas_scdl_resultats.csv` : une ligne par cas, avec le verdict, la présence de la commune dans
  le SCDL et les collectivités publiées (avec leur nombre de délibérations dans la fenêtre) ;
- `cas_scdl_detail.csv` : les délibérations trouvées. La force est « forte » si un nom propre
  du cas est dans l'objet, « faible » si l'objet a le vocabulaire culture + subvention ou
  annulation.

Verdicts possibles : « aucune collectivité du cas dans le SCDL », « collectivité publiée, cas
non trouvé », « à relire », « trouvé (nom propre dans l'objet) ». Un « trouvé » se relit
toujours : les prénoms et les mots courants donnent des faux positifs (voir
`docs/iteration-0-reconnaissance.md` § 3.7 et 3.8).

## Rechercher des cas dans les décisions des tribunaux administratifs (brouillon)

Essai sur l'open data de la justice administrative (`docs/iteration-0-sources-hors-scdl.md` § 9).
Scripts non testés, dans `src/exploration/brouillons/` (voir leur README).

1. Télécharger les archives mensuelles (55 à 95 Mo chacune, 46 mois de 06/2022 à 12/2026, environ
   3 Go) dans `cache/justice_administrative/ta/`. `ta_chercher_decisions.py --mois AAAA-MM`
   télécharge le mois demandé et tient l'index à jour.
2. Rapprocher les décisions des cas (environ 1 h pour 46 mois) :

   ```
   uv run python src/exploration/brouillons/ta_chercher_cas.py --cas inputs/cas_reel.csv --sma inputs/cas_sma.csv
   ```

   Pour chaque cas, le script lit les décisions d'un mois avant à deux mois après la date du cas.
   Il ne télécharge rien : un mois absent du cache est signalé. Les rapprochements sont écrits au
   fil de l'eau, et une relance reprend après un arrêt (`--recommencer` pour tout refaire).
   Suivi : `Get-Content -Wait logs	a_chercher_cas_AAAA-MM.log`.

Sorties dans `outputs/exploration/` :
- `ta_cas_resultats.csv` : une ligne par cas ;
- `ta_cas_detail.csv` : les décisions rapprochées, avec le type de décision, la solution et le
  référé-liberté ;
- `ta_cas_termes_ecartes.csv` : les termes trop fréquents, écartés ;
- `ta_trouvailles.md` : synthèse nominative, écrite à la main.

## Cache

```
cache/
├── referentiels/              communes (Banatic), départements, régions
├── datagouv/
│   ├── catalogue/             réponses de l'API data.gouv.fr, en-têtes déjà lus
│   └── fichiers/              CSV SCDL (nom = empreinte de la ressource) + _index.csv
├── opendatasoft/
│   ├── catalogue/             réponses du catalogue OpenDataSoft
│   └── fichiers/              CSV SCDL exportés (nom court) + _index.csv
└── justice_administrative/
    └── ta/                    archives mensuelles des tribunaux administratifs
                               (TA_AAAAMM.zip) + _index.csv
```

Chaque `_index.csv` relie un fichier à son producteur, son titre et son URL, avec sa taille et sa
date de téléchargement : c'est le point d'entrée pour s'y retrouver. Une nouvelle source
(arrêtés d'une ville, plateforme Mégalis...) aura son dossier, sur le même modèle.

## Données

Le dépôt est public : aucun cas ni aucun export n'est versionné. `inputs/`, `outputs/`,
`cache/` et `logs/` sont exclus par `.gitignore`. Les comptes rendus ne donnent que des
chiffres agrégés.
