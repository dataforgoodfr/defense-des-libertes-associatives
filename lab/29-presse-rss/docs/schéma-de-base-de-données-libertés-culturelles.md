# Schéma de la base « libertés culturelles » (v19)

Base SQLite `lab/data/libertes_culturelles.db`. Source de vérité : le DDL
`SCHEMA` de `data_ref/init_base.py` (commenté colonne par colonne) ;
`data_ref/maj_base.py` amène une base existante au même schéma. La
version appliquée est dans la table `schema_version`. L'historique des
versions est en §5.

## 1. Vue d'ensemble

```
fournisseur_source ──< flux ──< pre_sources ──> sources
        (médias)                (articles vus      (pages
                                 dans un flux)      scrapées)
                                     │                 │
                                     └──── scores ─────┘   (un score par calcul,
                                           scores_criteres  cible_type + cible_id)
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
| Référentiels | `schema_version`, `fournisseur_source`, `flux`, `communes`, `orientations` | version du schéma, médias, flux surveillés, communes INSEE, orientations politiques |
| Collecte | `pre_sources`, `sources`, `journal_lectures`, `journal_scrapings` | articles vus dans les flux, pages scrapées, historique des accès réseau |
| Détection | `scores`, `scores_criteres`, `executions`, `extractions_champs` | historique des scores, traitements, champs extraits |
| Cas | `cas`, `cas_auteurs`, `cas_communes`, `cas_sources`, `cas_champs_auto`, `cas_doublons` | cas d'entrave (grille), auteurs, communes, articles, valeurs proposées automatiquement, paires de doublons probables |

Conventions :
- dates en texte `AAAA-MM-JJ HH:MM:SS` UTC (colonnes `*_utc`), `AAAA-MM-JJ`
  pour une date seule ;
- booléens en INTEGER 0/1 (NULL = non tranché pour les validations
  humaines) ;
- `scores`, `scores_criteres`, `extractions_champs` et `cas_champs_auto`
  désignent un article par `cible_type` (`pre_source` ou `source`) et
  `cible_id` (pas de clé étrangère : une ligne peut viser l'une ou l'autre
  table).

## 2. Référentiels

**schema_version** — `version`, `applique_utc` : une ligne par version
appliquée ; lue par tous les scripts pour refuser une base trop ancienne.

**fournisseur_source** — un média ou autre fournisseur (association,
syndicat...).
- `nom` (unique), `type` (libre, défaut « Média »), `categorie` (National,
  Régional, Autre), `domaine_principal` (rattache une URL à son média) ;
- `paywall`, `copyright` ;
- `blocage_anti_bot` : « auto : ... » posé et levé par le poller quand le
  média bloque le scraping ; une autre valeur, saisie à la main, n'est
  jamais modifiée ;
- `date_maj_utc`.

**flux** — un flux surveillé (RSS, sitemap ; un flux Google actualités est
un `flux_rss` reconnu à son URL).
- `media_id`, `type` (`flux_rss`, `sitemap`), `url` (unique), `actif`
  (0 = n'est plus lu) ;
- statistiques tenues par le poller : `dernier_passage_utc`, `nb_passages`,
  `date_premier_passage_utc`, `nb_items_moyen_flux`,
  `frequence_publication_items_h`, `date_maj_stats_utc` ;
- `a_retravailler`, `notes_probleme` : suivi manuel d'un flux à revoir.

**communes** — `code_insee` (unique), `nom` (indexé), `population`
(population municipale, vide si le fichier importé ne la donne pas ; sert à
départager les homonymes) : référentiel INSEE (`data_ref/import_communes.py`).

**orientations** — `nom`, `famille` : 17 orientations politiques en 6
familles (`data_ref/orientations.py`).

## 3. Collecte

**pre_sources** — un article vu dans un flux (titre et résumé). Unicité
(`flux_id`, `url_page`).
- `flux_id`, `media_id`, `date_publication_utc`, `titre`, `contenu_rss`,
  `guid`, `copyright`, tailles, `date_import_utc` ;
- trois URL : `url_origine` (lien exact reçu du flux, lien Google compris,
  jamais modifié), `url_page` (URL de l'article), `url_norm` (URL nettoyée
  par `commun/urls.py`, indexée : dédoublonnage et liaison) ;
- `source_id` : la page scrapée (vidé si la page est supprimée) ;
- `prioritaire` : à scraper en premier (cas possible) ;
- dernière détection : `score_detection` (0-100), `cas_possible` (1 =
  score au seuil, cas créé ; 0 = écartée ; vide = pas scorée ; seuils :
  `docs/seuils-detection.md`), `date_detection_utc` ;
- `cas_flag_reel` : validation humaine (1 = vrai cas, 0 = non), sert à
  l'entraînement du modèle.

**sources** — une page scrapée. `url` unique.
- `media_id`, `titre`, `sous_titre`, `contenu`, `statut` (qualité du
  contenu), `paywall`, `provenance` (poller ou URL saisie), dates
  (`date_scraping_utc`, `date_import_utc`, `date_publication_page`,
  `date_modification_page`), tailles, `type_source` ;
- identité de la page : `url_finale`, `url_canonique`, `og_url`,
  `id_editeur`, `url_norm`, `est_live`, `disparu_utc` (404 / 410) ;
- `a_rescraper` : à relire au prochain scraping ;
- dernière détection : `score_detection`, `cas_possible` (1 / 0 / vide),
  `date_detection_utc` ;
- validations humaines : `cas_flag_reel` (étiquette pour l'entraînement du modèle),
  `cas_sma` (revue par un utilisateur métier).

**journal_lectures** — une ligne par lecture de flux : `flux_id`,
`media_id`, `date_tentative_utc`, `duree_s`, `statut`, `nb_items`,
`nb_nouveaux`, `nb_doublons`, `diagnostic`.

**journal_scrapings** — une ligne par tentative de scraping : `url`,
`source_id`, `pre_source_id`, `media_id`, date, durée, `statut`,
`no_tentative` (rang de l'essai pour cette URL), `statut_contenu`,
`paywall`, tailles, `diagnostic`. Sert au repérage des médias qui bloquent
et au rapport `erreurs_media`.

## 4. Détection et cas

**scores** — une ligne par calcul de score : `cible_type`, `cible_id`,
`score`, `criteres` (résumé : décision et principales contributions),
`moteur_version` (« score_detection v2.0 (modèle <date> n°N) »),
`date_score_utc`, `execution_id`. Le plus récent est recopié sur l'article
(`score_detection`).

**scores_criteres** — détail d'un score (`score_id`, supprimé avec lui) :
une ligne « décision », éventuellement « hors périmètre » (raison), puis une
ligne par critère contributif (`valeurs` = contribution signée).

**executions** — une relance du scoring, une ré-extraction ou un
lancement du poller : `nature`, `moteurs`, `parametres`, `debut_utc`,
`fin_utc`, `nb_cibles`, `commentaire`.

**extractions_champs** — champs de la grille extraits d'un article, une
ligne par champ et par exécution (jamais remplacée) : `champ`, `valeur`,
`confiance` (H, M, F), `indice`, `moteur_version`.

**cas** — un cas d'entrave, décrit avec la grille de `cas/cas_entrave.py`
(valeurs contrôlées par CHECK) : `titre`, `description`, `date_cas`,
`structure_ciblee` + `structure_ciblee_type`, `type_entrave`, `motif`,
`consequence`, `secteur` (« (à préciser) » accepté pour un brouillon),
`niveau_donnees`, `cas_avere` (validation dans NocoDB : vide = à
valider, 1 = avéré, 0 = pas un cas), `origine`
(pre_source, source, url, manuel), dates de création, modification et
dernier affinage.

**cas_auteurs** — auteurs de l'entrave : `nom`, `auteur_type`,
`orientation_id`.

**cas_communes** — communes du cas (`commune_id`).

**cas_doublons** (v19) — paires de cas qui décrivent sans doute le même
événement : `cas_id_1` < `cas_id_2` (unique), `groupe`,
`cas_principal_propose`, `score` (0-100), `indices` (lisible) et
`indices_json`, `donnees_manquantes`, `methode`, `date_calcul_utc`,
`au_seuil` (0 : plus au seuil au dernier calcul ; exportée seulement avec
un avis ou un commentaire). Écrites par le rapport
`doublons_probables`. Avis jamais modifiés par le rapport : `avis`
(doublon / différent / incertain), `commentaire`, `date_avis_utc` (relecture
humaine, NocoDB) ; `avis_auto`, `justification_auto`, `moteur_avis_auto`,
`date_avis_auto_utc` (relecture automatique éventuelle, jamais une
décision). Suppression d'un cas : ses paires sont supprimées.

**cas_sources** — articles du cas : `url` (URL de référence), `media_id`,
`pre_source_id`, `source_id` (vidés si l'article ou la page est supprimé ;
le cas et l'URL restent).

**cas_champs_auto** — dernière valeur écrite automatiquement pour chaque
champ d'un cas (et la cible qui l'a fournie) : une valeur actuelle
différente est une correction humaine, jamais écrasée ; sert aussi au
rapport `corrections_manuelles`.

Suppressions : supprimer un cas supprime ses auteurs, communes, sources et
valeurs automatiques ; supprimer un score supprime ses critères ; supprimer
une page ou un article vide les liens qui le visent (pre_sources,
cas_sources, journaux).

## 5. Versions du schéma

| Version | Contenu |
|---|---|
| v3 | orientations « libellé + famille » |
| v4 | journaux de tentatives, colonnes d'identification des pages |
| v5 | `fournisseur_source` (ex-medias), fusion des doublons, `prioritaire` / `a_rescaper` (renommée en v16) |
| v6 | lien Google conservé (`url_proxy`, fusionné dans `url_origine` en v15) |
| v7 | `scores_criteres` |
| v8 | validations humaines `cas_flag_reel`, `cas_sma` |
| v9 | grilles des cas élargies à « (à préciser) », index `communes(nom)` |
| v10 | booléens INTEGER 0/1 |
| v11 | `url_origine`, `url_norm` |
| v12 | `executions`, `extractions_champs`, `cas_champs_auto`, `scores.execution_id` |
| v13 | `cas.statut`, `cas.origine` |
| v14 | `score_detection`, `statut_detection`, `date_detection_utc` |
| v15 | ménage : ancien score v1 retiré (table `extractions`, colonnes `cas_candidat`), `url_proxy` fusionné dans `url_origine`, colonnes jamais utilisées retirées, liens ON DELETE SET NULL, 4 index |
| v16 | `sources.a_rescaper` renommée `a_rescraper` (faute de frappe), avec son index |
| v17 | seuil unique : `statut_detection` remplacée par `cas_possible` (pre_sources, sources), `cas.statut` par `cas_avere`, index adaptés |
| v18 | `communes.population` (départage des homonymes) |
| v19 | table `cas_doublons` (paires de doublons probables, avis humain et automatique) |

Détail de chaque migration : en-tête de `data_ref/maj_base.py`. Analyse
des champs et pistes de rétention : `docs/analyse-modele-donnees.md`.

## 6. Volumétrie et exploitation

Estimation (07/12/2026, à confirmer par la mesure de `docs/revue-sqlite.md`
§ 4.3) : sans purge, la base grossit de l'ordre de 250 à 300 Mo par mois
(3 Go par an), dont plus de 80 % d'historique : `scores_criteres`
(~1,5 million de lignes par mois), `journal_lectures` (~300 000),
`scores` (~100 000, chaque rescorage complet ajoute une ligne par
article). Données utiles : ~12 000 pre_sources, ~1 200 sources et
quelques dizaines à centaines de cas par mois.

Règles d'exploitation (accès : `commun/base.py`, `specs.md` § 4 ter) :
- mode WAL (posé par les scripts, enregistré dans le fichier) : les
  lecteurs (NocoDB, DBeaver, rapports) ne bloquent pas l'écrivain ;
  fichiers `-wal` et `-shm` à côté de la base, à ne pas supprimer ;
- un seul écrivain à la fois : un rescorage pendant un passage du
  poller attend son tour (30 s, puis reprises) ; un seul poller par
  base (verrou `…db.verrou-poller`) ; migration refusée si le poller
  tourne ;
- fichier sur disque local (jamais un dossier réseau ou synchronisé) ;
- DBeaver de préférence en validation automatique ;
- sauvegarde : copie quotidienne par le poller (`data_ref/sauvegarder_base.py`,
  `sauvegardes/` à côté de la base, 7 jours + 4 semaines), copie
  automatique avant une migration ; à faire avant un nettoyage :
  `uv run python src/data_ref/sauvegarder_base.py` ;
- purge de l'historique : à mettre en place avant la mise en
  exploitation (`progress.md`, à faire).

Revue complète (accès simultanés, sécurité, données personnelles, angles
morts et solutions) : `docs/revue-sqlite.md`.
