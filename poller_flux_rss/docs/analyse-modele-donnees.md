# Analyse du modèle de données (schéma v14) — préparation à l'exploitation

> **Suite donnée (29/11/2026)** : schéma v15 (`maj_base.py` v3.1). Fait :
> colonnes jamais utilisées retirées (flux.cree_utc,
> flux.duree_presence_moyenne_min, fournisseur_source.observations_blocage) ;
> 4 index ajoutés ; liens ON DELETE SET NULL (pre_sources.source_id,
> cas_sources.source_id / pre_source_id) ; ancien score v1 retiré (lignes
> de scores / scores_criteres, table extractions, colonnes cas_candidat,
> moteur archivé dans legacy/, victimes reprises dans scoring/victimes.py) ;
> url_proxy fusionné dans url_origine. Gardés : champs de trace (décision
> du 29/11 : aucun retiré), cas_sma (revue métier). Reporté : script de
> purge de l'historique (point 7). v16 (30/11/2026) : sources.a_rescaper
> renommée a_rescraper. Le texte ci-dessous est l'analyse faite sur le
> schéma v14 (noms de l'époque).

État au 29/11/2026. Base SQLite `output/libertes_culturelles.db`, créée par
`data_ref/init_base.py`, migrée par `data_ref/maj_base.py`. Objectif :
savoir à quoi sert chaque table et chaque champ, et repérer ce qui peut être
retiré ou simplifié avant la mise en exploitation (validation métier dans
NocoDB).

Méthode : chaque table et chaque colonne a été cherchée dans le code actif
(hors `legacy/`, tests et scripts de création/migration de la base), en
distinguant les champs **lus** (servent à une décision, un rapport, un
dédoublonnage) des champs seulement **écrits** (trace).

## 1. Vue d'ensemble : 19 tables en 4 blocs

| Bloc | Tables | Rôle |
|---|---|---|
| Référentiels | `schema_version`, `fournisseur_source`, `flux`, `communes`, `orientations` | version du schéma, médias, flux surveillés, communes INSEE, orientations politiques |
| Collecte | `pre_sources`, `sources`, `journal_lectures`, `journal_scrapings` | articles vus dans les flux (résumé), pages scrapées, historique des lectures de flux et des scrapings |
| Détection | `scores`, `scores_criteres`, `executions`, `extractions`, `extractions_champs` | historique des scores et de leurs critères, traitements de rescoring, champs extraits (ancienne et nouvelle extraction) |
| Cas | `cas`, `cas_auteurs`, `cas_communes`, `cas_sources`, `cas_champs_auto` | cas d'entrave (grille), auteurs, communes, articles liés, valeurs proposées automatiquement |

Le flux de données : `flux` → `pre_sources` (score sur le résumé) →
`sources` (score sur la page) → `cas` (+ `cas_*`). `scores` /
`scores_criteres` gardent l'historique de chaque calcul ; `journal_*` gardent
l'historique de chaque accès réseau.

## 2. Table par table

### Référentiels

- **schema_version** (`version`, `applique_utc`) : version du schéma, lue par
  tous les scripts pour refuser une base trop ancienne. À garder.
- **fournisseur_source** (médias) : `nom`, `type`, `domaine_principal`
  (rattachement d'une URL à son média), `categorie` (National / Régional /
  Autre), `paywall`, `blocage_anti_bot` (blocage automatique ou manuel),
  `date_maj_utc` servent. `copyright` : écrit, jamais lu.
  **`observations_blocage` : jamais utilisé** (reste de l'import CSV) — à
  supprimer, ou à garder comme note libre si NocoDB l'affiche.
- **flux** : `media_id`, `type`, `url`, `actif` servent. Statistiques de
  rotation (`nb_items_moyen_flux`, `frequence_publication_items_h`,
  `nb_passages`, `date_premier_passage_utc`, `date_maj_stats_utc`,
  `dernier_passage_utc`) : calculées par le poller, utiles au réglage de la
  fréquence de polling mais lues par aucun rapport. `a_retravailler` /
  `notes_probleme` : posées par le poller sur un flux en erreur répétée.
  **`cree_utc` et `duree_presence_moyenne_min` : jamais utilisés** — à
  supprimer.
- **communes** (`code_insee`, `nom`) et **orientations** (`nom`, `famille`) :
  référentiels de l'extraction. À garder.

### Collecte

- **pre_sources** (un article vu dans un flux) :
  - servent : `flux_id`, `media_id`, `date_publication_utc`, `titre`,
    `contenu_rss`, `url_page` (URL de l'article), `url_norm` (clé de
    dédoublonnage), `source_id` (page scrapée), `date_import_utc`,
    `score_detection` / `statut_detection` / `date_detection_utc` (dernière
    détection), `prioritaire` (à scraper en premier), `cas_flag_reel`
    (validation humaine, sert à l'entraînement) ;
  - liens Google : `url_origine` (lien exact du flux, jamais modifié) et
    `url_proxy` (lien Google) — **redondants** pour Google (`url_origine` =
    `url_proxy`) ; `url_proxy` peut disparaître au profit de `url_origine` ;
  - trace seulement : `copyright`, `taille_titre_rss`, `taille_contenu_rss`,
    `guid` ;
  - **obsolète : `cas_candidat`** (décision du score v1, remplacée par
    `statut_detection`) ; encore écrit, lu seulement par le rapport
    `scoring_details`.
- **sources** (une page scrapée) :
  - servent : `url`, `url_norm`, `media_id`, `titre`, `sous_titre`, `contenu`,
    `statut` (qualité du contenu : complet, coupé…), `paywall`,
    `date_scraping_utc`, `date_publication_page`, `provenance` (polling ou
    saisie manuelle), `a_rescaper`, `disparu_utc` (404/410),
    `score_detection` / `statut_detection` / `date_detection_utc`,
    `cas_flag_reel` et `cas_sma` (validations humaines) ;
  - identité de la page (URL de référence des cas, dédoublonnage) :
    `url_finale`, `url_canonique`, `og_url`, `id_editeur` ;
  - trace seulement : `type_source` (toujours « web article »),
    `taille_titre`, `taille_sous_titre`, `taille_contenu`,
    `date_modification_page`, `est_live`, `date_import_utc` ;
  - **obsolète : `cas_candidat`** (comme pour pre_sources) ;
  - deux validations humaines : `cas_flag_reel` (validation de mise au
    point du modèle) et `cas_sma` (revue manuelle par un utilisateur
    métier). `cas_sma` a son propre sens métier : **à garder tel quel**
    (décision du 29/11/2026).
- **journal_lectures** / **journal_scrapings** : une ligne par tentative
  (append-only). Servent au repérage des médias qui bloquent et au rapport
  `erreurs_media`. Les tailles et `statut_contenu` de `journal_scrapings`
  sont des traces. Ces tables grossissent sans fin : prévoir une purge.

### Détection

- **scores** : une ligne par calcul de score (v1 et v2), avec `criteres`
  (résumé lisible), `moteur_version`, `execution_id`. Historique complet :
  chaque rescoring ajoute une ligne par article.
- **scores_criteres** : le détail de chaque score (une ligne par critère
  actif, plus « décision » et « hors périmètre »). C'est de loin la table
  la plus volumineuse (≈ 10 à 20 lignes par score).
- **executions** : un rescoring ou une ré-extraction (paramètres,
  nombre de cibles) ; sert aux comparaisons entre deux exécutions.
- **extractions** : **ancienne extraction v1** (commune, acteur, action,
  événement) ; remplacée par `extractions_champs`, encore écrite par le
  moteur v1, lue par aucun rapport. À supprimer avec le moteur v1.
- **extractions_champs** : champs de la grille extraits par exécution, avec
  confiance et indice. Sert à `comparaison_extractions`.

### Cas

- **cas** : la grille (titre, description, date, structure ciblée, type
  d'entrave, motif, conséquence, secteur), `statut` (à valider / validé /
  rejeté), `origine` (pre_source, source, url, manuel), `niveau_donnees`,
  dates de création / modification / dernier affinage. Tout sert.
- **cas_auteurs**, **cas_communes**, **cas_sources** : liens du cas. À
  garder. `cas_sources` porte l'URL de référence et les liens vers
  pre_source / source.
- **cas_champs_auto** : la valeur proposée automatiquement pour chaque champ
  d'un cas ; permet de ne jamais écraser une correction humaine et de
  mesurer les corrections (`corrections_manuelles`). À garder.

## 3. Ce qui peut être nettoyé

Par ordre de priorité. Chaque suppression de colonne passe par une
migration de `maj_base.py` (schéma v15), avec mise à jour d'`init_base.py`,
des tests et de la documentation.

### Tout de suite (sans risque)

1. **Colonnes jamais utilisées** : `fournisseur_source.observations_blocage`
   (sauf si on la garde comme note pour NocoDB), `flux.cree_utc`,
   `flux.duree_presence_moyenne_min`.
2. **Index manquants** pour les jointures les plus fréquentes :
   `cas_sources(pre_source_id)`, `cas_sources(source_id)`,
   `pre_sources(source_id)`, `journal_scrapings(media_id, id)` (repérage
   des médias qui bloquent).
3. **Clés étrangères sans règle de suppression** (`pre_sources.source_id`,
   `cas_sources.source_id` / `pre_source_id`) : ajouter `ON DELETE SET NULL`
   pour que la suppression d'une page ne demande plus de détacher ses liens
   à la main (comme le fait aujourd'hui `corriger_presources_google.py`).

### À la fin du POC (quand le moteur v1 n'est plus utile pour comparer)

4. **Retirer le score v1** : moteur `scoring/moteur_scoring.py`, option
   `--decision v1`, colonne `cas_candidat` (pre_sources, sources), table
   `extractions`, et les lignes v1 de `scores` / `scores_criteres`
   (`moteur_version` hors `score_detection%`). Le rapport `scoring_details`
   passe sur `statut_detection`.
5. **Liens Google** : fusionner `pre_sources.url_proxy` dans `url_origine`.
6. **Champs de trace jamais relus** (`copyright`, tailles, `guid`,
   `type_source`, `est_live`, `date_modification_page`,
   `sources.date_import_utc`) : les garder s'ils servent au diagnostic, sinon
   les retirer. Ils pèsent peu ; la décision est surtout de lisibilité dans
   NocoDB (on peut aussi simplement les masquer dans les vues NocoDB).

### Pour l'exploitation (volumétrie)

7. **Politique de rétention** :
   - `scores` / `scores_criteres` : garder le dernier score de chaque article
     et les scores des exécutions de référence ; purger le reste au-delà de
     N mois. Les valeurs utiles au quotidien sont déjà recopiées sur
     l'article (`score_detection`, `statut_detection`).
   - `journal_lectures` / `journal_scrapings` : garder 3 à 6 mois.
   - `extractions_champs` : garder la dernière exécution et celles qui
     servent de référence.
   - `pre_sources` écartées depuis plus de N mois, non liées à un cas ni
     validées : archivables.
8. **NocoDB** : n'exposer aux utilisateurs métier que `cas` et ses tables
   liées, plus une vue de lecture sur les articles (titre, média, URL, date,
   statut) ; les tables de détection et de journal restent techniques.

## 4. Mesurer avant de décider

Requête à lancer sur la base pour voir le poids de chaque table et
l'historique des scores :

```sql
SELECT 'pre_sources', COUNT(*) FROM pre_sources
UNION ALL SELECT 'sources', COUNT(*) FROM sources
UNION ALL SELECT 'scores', COUNT(*) FROM scores
UNION ALL SELECT 'scores (v1)', COUNT(*) FROM scores
          WHERE moteur_version NOT LIKE 'score_detection%'
UNION ALL SELECT 'scores_criteres', COUNT(*) FROM scores_criteres
UNION ALL SELECT 'extractions (v1)', COUNT(*) FROM extractions
UNION ALL SELECT 'extractions_champs', COUNT(*) FROM extractions_champs
UNION ALL SELECT 'journal_lectures', COUNT(*) FROM journal_lectures
UNION ALL SELECT 'journal_scrapings', COUNT(*) FROM journal_scrapings
UNION ALL SELECT 'cas', COUNT(*) FROM cas;
```
