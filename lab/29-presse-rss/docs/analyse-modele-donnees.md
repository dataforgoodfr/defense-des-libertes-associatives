# Analyse du modèle de données (schéma v17)

Base SQLite `lab/data/libertes_culturelles.db`, créée par
`data_ref/init_base.py`, migrée par `data_ref/maj_base.py`. Ce document
dit à quoi sert chaque table et chaque champ, et ce qui reste à décider
avant l'exploitation (validation métier dans NocoDB). Le détail des
colonnes est dans `docs/schéma-de-base-de-données-libertés-culturelles.md`.

Le nettoyage du schéma v14 est fait (schéma v15, 29/11/2026) : colonnes
inutilisées retirées, index et liens `ON DELETE SET NULL` ajoutés, ancien
score v1 retiré, `url_proxy` fusionné dans `url_origine`. Historique :
`docs/progress.md` et `docs/historique-versions.md`.

## 1. Vue d'ensemble : 18 tables en 4 blocs

| Bloc | Tables | Rôle |
|---|---|---|
| Référentiels | `schema_version`, `fournisseur_source`, `flux`, `communes`, `orientations` | version du schéma, médias, flux surveillés, communes INSEE, orientations politiques |
| Collecte | `pre_sources`, `sources`, `journal_lectures`, `journal_scrapings` | articles vus dans les flux (résumé), pages scrapées, historique des lectures de flux et des scrapings |
| Détection | `scores`, `scores_criteres`, `executions`, `extractions_champs` | historique des scores et de leurs critères, traitements de rescoring, champs extraits |
| Cas | `cas`, `cas_auteurs`, `cas_communes`, `cas_sources`, `cas_champs_auto` | cas d'entrave (grille), auteurs, communes, articles liés, valeurs proposées automatiquement |

Le flux de données : `flux` → `pre_sources` (score sur le résumé) →
`sources` (score sur la page) → `cas` (+ `cas_*`). `scores` /
`scores_criteres` gardent l'historique de chaque calcul ; `journal_*` gardent
l'historique de chaque accès réseau.

## 2. Table par table

Champs **lus** : servent à une décision, un rapport ou un dédoublonnage.
Champs de **trace** : écrits mais jamais relus ; gardés pour le
diagnostic (décision du 29/11/2026), à masquer dans les vues NocoDB.

### Référentiels

- **schema_version** : version du schéma, lue par tous les scripts pour
  refuser une base trop ancienne.
- **fournisseur_source** (médias) : `nom`, `type`, `domaine_principal`
  (rattachement d'une URL à son média), `categorie` (National / Régional /
  Autre), `paywall`, `blocage_anti_bot` (pause automatique ou manuelle),
  `date_maj_utc`. Trace : `copyright`.
- **flux** : `media_id`, `type`, `url`, `actif`. Statistiques de rotation
  (`nb_items_moyen_flux`, `frequence_publication_items_h`, `nb_passages`,
  `date_premier_passage_utc`, `date_maj_stats_utc`, `dernier_passage_utc`)
  calculées par le poller, utiles au réglage de la fréquence de polling.
  `a_retravailler` / `notes_probleme` : posés sur un flux en erreur répétée.
- **communes** (`code_insee`, `nom`) et **orientations** (`nom`, `famille`) :
  référentiels de l'extraction.

### Collecte

- **pre_sources** (un article vu dans un flux) :
  - lus : `flux_id`, `media_id`, `date_publication_utc`, `titre`,
    `contenu_rss`, `url_origine` (lien exact du flux, Google compris,
    jamais modifié), `url_page` (URL finale), `url_norm` (clé de
    dédoublonnage), `source_id` (page scrapée), `date_import_utc`,
    `score_detection` / `cas_possible` / `date_detection_utc` (dernière
    détection : cas créé ou écartée, seuil unique), `prioritaire` (à scraper en premier), `cas_flag_reel`
    (validation humaine, sert à l'entraînement) ;
  - trace : `copyright`, `taille_titre_rss`, `taille_contenu_rss`, `guid`.
- **sources** (une page scrapée) :
  - lus : `url`, `url_norm`, `media_id`, `titre`, `sous_titre`, `contenu`,
    `statut` (complet, coupé…), `paywall`, `date_scraping_utc`,
    `date_publication_page`, `provenance` (polling ou saisie manuelle),
    `a_rescraper`, `disparu_utc` (404/410), `score_detection` /
    `cas_possible` / `date_detection_utc` ;
  - identité de la page (URL de référence des cas, dédoublonnage) :
    `url_finale`, `url_canonique`, `og_url`, `id_editeur` ;
  - deux validations humaines : `cas_flag_reel` (étiquette pour l'entraînement du modèle)
    et `cas_sma` (revue manuelle par un utilisateur métier, sens métier
    propre : à garder tel quel) ;
  - trace : `type_source` (toujours « web article »), `taille_titre`,
    `taille_sous_titre`, `taille_contenu`, `date_modification_page`,
    `est_live`, `date_import_utc`.
- **journal_lectures** / **journal_scrapings** : une ligne par tentative,
  jamais modifiée. Servent à la mise en pause des médias qui bloquent et
  aux rapports `erreurs_media` et `etat_medias`. Grossissent sans fin
  (voir § 3).

### Détection

- **scores** : une ligne par calcul du score de détection, avec `criteres`
  (résumé lisible), `moteur_version`, `execution_id`. Chaque rescoring
  ajoute une ligne par article.
- **scores_criteres** : détail de chaque score (une ligne par critère actif,
  contribution signée, plus « décision » et « hors périmètre »). Table la
  plus volumineuse (≈ 10 à 20 lignes par score).
- **executions** : un rescoring ou une ré-extraction (paramètres, nombre de
  cibles) ; sert aux comparaisons entre deux exécutions.
- **extractions_champs** : champs de la grille extraits par exécution, avec
  confiance et indice ; sert à `comparaison_extractions`.

### Cas

- **cas** : la grille (titre, description, date, structure ciblée, type
  d'entrave, motif, conséquence, secteur), `cas_avere` (validation dans
  NocoDB : vide = à valider, 1 = avéré, 0 = pas un cas), `origine` (pre_source, source, url, manuel), `niveau_donnees`,
  dates de création / modification / dernier affinage.
- **cas_auteurs**, **cas_communes**, **cas_sources** : liens du cas.
  `cas_sources` porte l'URL de référence et les liens vers pre_source /
  source.
- **cas_champs_auto** : valeur proposée automatiquement pour chaque champ ;
  permet de ne jamais écraser une correction humaine et de mesurer les
  corrections (`corrections_manuelles`).

## 3. Reste à décider

1. **Rétention (taille de la base)** — historique qui grossit sans fin :
   - `scores` / `scores_criteres` : garder les 2 derniers scores de chaque
     article (comparaison actuel / précédent) et ceux des exécutions de
     référence. Les valeurs du quotidien sont déjà recopiées sur l'article
     (`score_detection`, `cas_possible`) ;
   - `extractions_champs` : garder les 2 dernières exécutions ;
   - `journal_lectures` / `journal_scrapings` : garder 3 mois ;
   - `pre_sources` écartées depuis plus de N mois, non liées à un cas ni
     validées : archivables.

   Proposé : un script `nettoyage/purger_historique.py` suivi d'un VACUUM
   (`maj_base.py --compacter` fait déjà le VACUUM). Non lancé.
2. **NocoDB** : n'exposer aux utilisateurs métier que `cas` et ses tables
   liées, plus une vue de lecture sur les articles (titre, média, URL, date,
   statut) ; les tables de détection et de journal restent techniques ; les
   champs de trace sont masqués.

## 4. Mesurer avant de décider

Nombre de lignes par table :

```sql
SELECT 'pre_sources', COUNT(*) FROM pre_sources
UNION ALL SELECT 'sources', COUNT(*) FROM sources
UNION ALL SELECT 'scores', COUNT(*) FROM scores
UNION ALL SELECT 'scores_criteres', COUNT(*) FROM scores_criteres
UNION ALL SELECT 'extractions_champs', COUNT(*) FROM extractions_champs
UNION ALL SELECT 'journal_lectures', COUNT(*) FROM journal_lectures
UNION ALL SELECT 'journal_scrapings', COUNT(*) FROM journal_scrapings
UNION ALL SELECT 'cas', COUNT(*) FROM cas;
```

Nombre de scores par article (au-delà de 2, c'est de l'historique
purgeable) :

```sql
SELECT nb, COUNT(*) AS articles
FROM (SELECT cible_type, cible_id, COUNT(*) AS nb FROM scores
      GROUP BY cible_type, cible_id)
GROUP BY nb ORDER BY nb;
```
