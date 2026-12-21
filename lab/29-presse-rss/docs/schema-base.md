# Schéma de la base « libertés culturelles »

Base SQLite `lab/data/libertes_culturelles.db`, version 19 du schéma. La référence est `SCHEMA` dans [`src/data_ref/init_base.py`](../src/data_ref/init_base.py) ; ce document explique les tables et leurs champs, et se met à jour avec lui.

Les programmes qui remplissent ces tables (poller, détection, cas, doublons) arrivent dans les PR suivantes : la base est créée vide, avec seulement les orientations.

## 1. Vue d'ensemble

```
fournisseur_source ──< flux ──< pre_sources ──> sources
        (médias)                (articles vus      (pages
                                 dans un flux)      lues)
                                     │                 │
                                     ├──── scores ─────┤   (un score par calcul)
                                     │      └──< scores_criteres
                                     │                 │
                                     └──< cas_sources >┘
                                              │
                                             cas ──< cas_auteurs ──> orientations
                                              ├──< cas_communes ──> communes
                                              ├──< cas_champs_auto
                                              └──< cas_doublons >── cas
                                                   (paires de cas)
```

| Bloc | Tables | Rôle |
|---|---|---|
| Stockage brut | `fournisseur_source`, `flux`, `pre_sources`, `sources` | médias, flux surveillés, articles repérés, pages lues |
| Référentiels | `communes`, `orientations`, `schema_version` | communes INSEE, orientations politiques, version du schéma |
| Détection | `scores`, `scores_criteres`, `executions`, `extractions_champs` | historique des scores, des traitements et des valeurs extraites |
| Analyse | `cas`, `cas_auteurs`, `cas_communes`, `cas_sources`, `cas_champs_auto`, `cas_doublons` | cas d'entrave, auteurs, communes, articles, valeurs automatiques, doublons probables |
| Journaux | `journal_lectures`, `journal_scrapings` | tentatives de lecture des flux et des pages |

Conventions :

- `id` : clé primaire ;
- dates en texte `AAAA-MM-JJ HH:MM:SS` UTC (colonnes `*_utc`) ;
- booléens en INTEGER 0/1 ; vide = pas encore tranché pour les validations humaines ;
- `cible_type` (`pre_source` ou `source`) + `cible_id` désignent un article ou une page, sans clé étrangère puisque la ligne peut viser l'une ou l'autre table.

## 2. Stockage brut

**`fournisseur_source`** : un média, ou un autre fournisseur (association, syndicat…).

- `nom` (unique), `type` (libre, « Média » par défaut), `categorie` (National, Régional, Autre), `domaine_principal` (rattache une URL à son média) ;
- `paywall`, `copyright`, `date_maj_utc` ;
- `blocage_anti_bot` : renseigné quand le média bloque la lecture de ses pages. « auto : … » est posé et levé par le poller ; une valeur saisie à la main n'est jamais modifiée.

**`flux`** : un flux surveillé. Une recherche Google actualités est un `flux_rss`, reconnu à son URL.

- `media_id`, `type` (`flux_rss`, `sitemap`), `url` (unique), `actif` (0 = n'est plus lu) ;
- statistiques de lecture : `dernier_passage_utc`, `date_premier_passage_utc`, `nb_passages`, `nb_items_moyen_flux`, `frequence_publication_items_h`, `date_maj_stats_utc` ;
- suivi manuel d'un flux à revoir : `a_retravailler`, `notes_probleme`.

**`pre_sources`** : un article repéré dans un flux, avec son titre et son résumé. Le couple `flux_id` + `url_page` est unique.

- `flux_id`, `media_id`, `date_publication_utc`, `titre`, `contenu_rss`, `guid`, `copyright`, `taille_titre_rss`, `taille_contenu_rss`, `date_import_utc` ;
- trois URL : `url_origine` (lien exact du flux, lien Google compris, jamais modifié), `url_page` (URL finale de l'article), `url_norm` (URL nettoyée par `commun/urls.py`, clé de dédoublonnage et de liaison) ;
- `source_id` : la page lue ;
- `prioritaire` : page à lire en premier ;
- dernière détection : `score_detection` (0-100), `cas_possible` (1 = score au seuil, un cas est créé ; 0 = écartée ; vide = pas scorée), `date_detection_utc` ;
- `cas_flag_reel` : validation humaine (1 = vrai cas, 0 = non), pour mettre au point le modèle de détection.

**`sources`** : une page lue sur le site du média.

- `url` (unique), `media_id`, `type_source`, `provenance` (poller ou URL saisie), `titre`, `sous_titre`, `contenu`, `statut` (qualité du contenu), `paywall`, `taille_titre`, `taille_sous_titre`, `taille_contenu` ;
- dates : `date_scraping_utc` (lecture), `date_import_utc`, `date_publication_page`, `date_modification_page` ;
- identité de la page : `url_finale`, `url_canonique`, `og_url`, `url_norm`, `id_editeur` (identifiant de l'article chez l'éditeur), `est_live`, `disparu_utc` (page supprimée du site) ;
- `a_rescraper` : page à relire ;
- dernière détection : `score_detection`, `cas_possible`, `date_detection_utc`, comme pour `pre_sources` ;
- validations humaines : `cas_flag_reel` (mise au point du modèle), `cas_sma` (revue par un utilisateur métier).

## 3. Référentiels

**`communes`** : `code_insee` (unique), `nom`, `population` (facultative, départage les communes de même nom).

**`orientations`** : `nom`, `famille`. 17 orientations politiques en 6 familles, définies dans `data_ref/orientations.py`.

**`schema_version`** : `version`, `applique_utc`. Les scripts la lisent pour refuser une base trop ancienne.

## 4. Détection

**`scores`** : une ligne par calcul de score. `cible_type`, `cible_id`, `score`, `criteres` (résumé de la décision), `moteur_version`, `date_score_utc`, `execution_id`. Le plus récent est recopié dans `pre_sources` ou `sources`.

**`scores_criteres`** : le détail d'un score, pour l'expliquer. `score_id`, `cible_type`, `cible_id`, `critere`, `valeurs`, `moteur_version`, `date_score_utc`. Une ligne « décision », éventuellement une ligne « hors périmètre » (raison), puis une ligne par critère avec sa contribution signée.

**`executions`** : un lancement du scoring ou du poller. `nature`, `moteurs`, `parametres`, `debut_utc`, `fin_utc`, `nb_cibles`, `commentaire`.

**`extractions_champs`** : une valeur de la grille extraite d'un article, par exécution (historique, jamais remplacé). `execution_id`, `cible_type`, `cible_id`, `champ`, `valeur`, `confiance` (H haute, M moyenne, F faible), `indice` (ce qui explique la valeur), `moteur_version`, `date_extraction_utc`.

## 5. Analyse

**`cas`** : un cas d'entrave, décrit selon la grille de saisie. Les valeurs permises sont contrôlées par la base ; « (à préciser) » est la valeur d'attente.

- `titre`, `description`, `date_cas` (date de l'événement visé, même future, et non celle de la décision) ;
- `structure_ciblee`, `structure_ciblee_type` (Artiste, Organisateur/ice) : qui est visé ;
- `type_entrave`, `motif`, `consequence`, `secteur` ;
- `cas_avere` : validation humaine (1 = avéré, 0 = pas un cas, vide = à valider) ;
- `origine` : ce qui a créé le cas (`pre_source`, `source`, `url` saisie, `manuel`) ; `niveau_donnees` : rempli d'après le résumé du flux (`pre_source`) ou la page (`source`) ;
- `date_creation_utc`, `date_modification_utc`, `date_dernier_affinage_utc` (relecture humaine).

**`cas_auteurs`** : qui a décidé ou provoqué l'entrave. `cas_id`, `nom`, `auteur_type`, `orientation_id`.

**`cas_communes`** : `cas_id`, `commune_id`.

**`cas_sources`** : les articles du cas. `cas_id`, `url` (URL à citer), `media_id`, `pre_source_id`, `source_id`.

**`cas_champs_auto`** : la dernière valeur écrite automatiquement dans chaque champ d'un cas. `cas_id`, `champ`, `valeur`, `confiance`, `cible_type`, `cible_id`, `execution_id`, `date_utc`. Une valeur actuelle différente est une correction humaine : elle n'est jamais écrasée.

**`cas_doublons`** : une paire de cas qui décrivent sans doute le même événement.

- `cas_id_1` < `cas_id_2` (paire unique), `groupe`, `cas_principal_propose` ;
- calcul : `score` (ressemblance de 0 à 100, pas une probabilité), `indices` (lisible), `indices_json`, `donnees_manquantes`, `methode`, `date_calcul_utc`, `au_seuil` (0 = la paire n'est plus au seuil) ;
- avis humain : `avis` (doublon, différent, incertain), `commentaire`, `date_avis_utc` ;
- avis automatique éventuel, jamais une décision : `avis_auto`, `justification_auto`, `moteur_avis_auto`, `date_avis_auto_utc`.

## 6. Journaux

Une ligne par tentative, jamais modifiée.

**`journal_lectures`** : lecture d'un flux. `flux_id`, `media_id`, `date_tentative_utc`, `duree_s`, `statut` (succès, échec), `nb_items`, `nb_nouveaux`, `nb_doublons`, `diagnostic` (cause de l'échec).

**`journal_scrapings`** : lecture d'une page. `url`, `source_id`, `pre_source_id`, `media_id`, `date_tentative_utc`, `duree_s`, `statut`, `no_tentative` (rang de l'essai pour cette URL), `statut_contenu`, `paywall`, `taille_titre`, `taille_sous_titre`, `taille_contenu`, `diagnostic`. Sert à repérer les médias qui bloquent.

## 7. Suppressions

- Un cas : ses auteurs, communes, articles, valeurs automatiques et paires de doublons sont supprimés avec lui.
- Un score : ses critères sont supprimés avec lui.
- Une page ou un article : les liens qui le visent sont vidés, le reste de la ligne est gardé.

Ces règles ne s'appliquent que si les clés étrangères sont actives. Les scripts les activent (`commun/base.py`) ; dans un autre outil (DBeaver, NocoDB), à vérifier.

## 8. Utilisation

- Fichier sur un disque local, jamais dans un dossier réseau ou synchronisé.
- Mode WAL : on peut lire la base pendant qu'un script écrit. Les fichiers `-wal` et `-shm` à côté de la base en font partie : ne pas les supprimer, et ne pas copier la base seule pendant qu'un programme l'utilise.
- Un seul écrivain à la fois : les autres attendent leur tour (30 s, puis nouvelles tentatives).
