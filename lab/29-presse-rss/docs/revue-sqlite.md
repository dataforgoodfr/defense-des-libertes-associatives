# Revue de l'usage de SQLite (07/12/2026)

> **Suivi (07/12/2026)** : solutions 1 à 5 et 7 du § 6 faites
> (`commun/base.py`, mode WAL, transactions courtes du poller, reprise
> sur verrou, `data_ref/sauvegarder_base.py`, verrou d'exécution ; voir
> `specs.md` § 4 ter). Angles morts 1 à 5 et 9 du § 5 traités. Restent,
> avant la mise en exploitation : purge et archivage de l'historique
> (solution 6), règles RGPD (solution 8), et la vérification de
> l'emplacement du fichier (§ 2.4), et la décision sur les écritures de
> NocoDB dans la base (options dans `progress.md`, à faire, point 18).
> `PRAGMA foreign_key_check` sur la vraie base : aucun lien cassé. Les
> § 2 et 3 décrivent l'état avant ces corrections.

Revue du code qui lit et écrit la base `lab/data/libertes_culturelles.db`
(schéma v19) : charge, accès simultanés, sécurité, volumétrie, angles
morts. Faite sur le code, sans lire la base : les volumes du § 4 sont des
estimations à confirmer avec la requête du § 4.3.

## 1. Synthèse

- **Charge : SQLite suffit**, largement. Le projet écrit par rafales
  (un passage toutes les 15 min, un rescorage de temps en temps) avec un
  seul programme qui collecte. SQLite tient des milliers d'écritures par
  seconde et des bases de plusieurs dizaines de Go. Le problème n'est pas
  le débit, c'est le **verrou** : un seul écrivain à la fois, et, dans le
  mode actuel (journal « rollback »), un lecteur qui garde une transaction
  ouverte (DBeaver, NocoDB, un long rapport) empêche l'écrivain de
  valider.
- **Croissance : surtout de l'historique.** Ce sont `scores_criteres`,
  `scores` (chaque rescorage complet rajoute une ligne par article) et
  `journal_lectures` (une ligne par flux et par passage) qui grossissent,
  pas les données utiles. Ordre de grandeur : quelques centaines de Mo par
  mois sans purge (§ 4).
- **Sécurité : pas de faille d'injection SQL**, mais aucun contrôle
  d'accès dans SQLite lui-même (qui a le fichier a tout), pas de
  sauvegarde automatique (la base a déjà été perdue une fois), et des
  **données personnelles**, dont certaines sensibles au sens du RGPD
  (orientation politique d'auteurs qui peuvent être des particuliers).
- **Corrections prioritaires** (§ 6) : mode WAL, transactions courtes
  dans le poller, une seule fonction d'ouverture de la base, sauvegarde
  quotidienne, purge de l'historique.

## 2. Accès à la base aujourd'hui

### 2.1 Qui ouvre la base

| Programme | Écrit | Quand | Transactions |
|---|---|---|---|
| `polling/poller.py` (boucle) | pre_sources, sources, journaux, flux, scores, cas | toutes les 15 min, en continu | lecture des flux : **une seule transaction pour tous les flux** (validée à la fin, après les reprises et leur attente de 30 s) ; scraping : validation après chaque page réussie, **pas après un échec** |
| `poller.py --google / --once / --urls` | idem | à la demande | idem ; peut tourner **en même temps** que la boucle |
| `scoring/nlp_scoring.py` (rescorage) | scores, scores_criteres, extractions_champs, cas… | à la demande | validation tous les 500 articles |
| `rapports/rapports_validation.py` | `cas_doublons` (rapport doublons_probables), sinon lecture | à la demande | lectures longues (tout l'historique) |
| `data_ref/maj_base.py` | schéma | migrations | exige le poller arrêté (consigne, non vérifiée) |
| `nettoyage/*`, `data_ref/import_*`, `fournisseurs/*` | ponctuel | à la demande | une transaction par script ou par lot |
| NocoDB | validations (`cas_avere`, `cas_flag_reel_*`), corrections des cas, avis des doublons | en continu (relecture métier) | une écriture par saisie |
| DBeaver | lecture, parfois écriture | à la main | **transaction laissée ouverte** en mode manuel (cas du 06/12 : données périmées) |

Le poller ne parallélise que le réseau (6 fils pour lire les flux) : une
seule connexion écrit, depuis le fil principal. Pas de risque de partage
d'une connexion entre fils.

### 2.2 Ouverture de la base : 20 copies du même code

Chaque script ouvre la base lui-même (`sqlite3.connect(chemin,
timeout=30)`), avec des réglages différents :

- `PRAGMA foreign_keys = ON` **absent** dans : `nlp_scoring.py` (sauf
  une branche), `rapports_validation.py`, `importer_avis.py`,
  `import_communes.py`, `normaliser_dates.py`, `entrainer_score.py`,
  `exporter_referentiel.py`, `importer_referentiel.py`. Les règles ON
  DELETE CASCADE / SET NULL du schéma n'y jouent pas : une suppression
  peut laisser des lignes orphelines (le scoring supprime explicitement
  les lignes liées pour cette raison).
- `busy_timeout` absent dans `init_base.py`, `maj_base.py`,
  `entrainer_score.py`, `normaliser_urls.py`.
- aucun script ne règle `journal_mode` : la base est en mode « rollback »
  (défaut).

### 2.3 Verrous : ce qui peut bloquer, et ce qui se passe alors

Mode rollback : un écrivain doit attendre qu'**aucun** lecteur ne lise
pour valider ; il attend au plus 30 s (`busy_timeout`), puis échoue avec
« database is locked ». Aucun code ne traite cette erreur
(`sqlite3.OperationalError`) : elle remonte et interrompt l'étape en
cours (un passage du poller, un rescorage, un import).

Situations réelles qui provoquent l'attente :

1. **Poller pendant la lecture des flux** : le verrou d'écriture est pris
   dès le premier article inséré et gardé jusqu'à la fin de tous les
   flux, reprises comprises (attente de 30 s incluse). Pendant ce temps,
   une saisie dans NocoDB attend, et échoue au-delà de son délai.
2. **Scraping en série d'échecs** (médias qui bloquent) : les lignes
   `journal_scrapings` des échecs ne sont pas validées ; la transaction
   reste ouverte pendant les accès réseau et les pauses de politesse
   jusqu'à la prochaine page réussie.
3. **Rescorage pendant que le poller tourne** : deux écrivains ; chacun
   garde le verrou pendant un paquet de 500 articles (plusieurs
   secondes à dizaines de secondes avec l'extraction). Le second peut
   dépasser 30 s d'attente.
4. **DBeaver en mode manuel** ou **long rapport** (`doublons_probables`,
   `export_doublons`, `bilan` lisent tout) : en mode rollback, le
   lecteur empêche le poller de valider.
5. **Migration** (`maj_base.py`) pendant que le poller tourne : la
   consigne « arrêter le poller » n'est pas vérifiée.

### 2.4 Où est le fichier

SQLite suppose un disque local. Sur un dossier réseau (partage Windows,
NAS) ou un dossier synchronisé (OneDrive, Dropbox, Google Drive), les
verrous ne sont pas fiables : risque de **base corrompue**. NocoDB et
DBeaver doivent ouvrir le fichier sur la même machine, sur disque local.
**À vérifier** : où tourne NocoDB et comment il accède au fichier.

## 3. Sécurité et accès

- **Injection SQL : rien de dangereux.** Les valeurs passent en
  paramètres (`?`). Les noms de table ou de colonne insérés dans le
  texte des requêtes viennent de constantes du code. Seule exception
  douce : `--depuis` / `--jusqua` du rapport `bilan` sont collés dans la
  requête, mais vérifiés comme dates avant (`date.fromisoformat`) ; à
  passer en paramètres par principe.
- **Pas de contrôle d'accès dans SQLite** : qui peut lire le fichier lit
  tout (y compris les textes d'articles et les noms), qui peut l'écrire
  peut tout modifier. Le contrôle d'accès repose sur : les droits du
  fichier et du dossier `lab/data/` sur la machine, et les comptes et
  rôles NocoDB pour les utilisateurs métier.
- **NocoDB** : n'y exposer que les tables métier (`cas` et liées,
  `cas_doublons`, une vue de lecture des articles) avec des rôles
  « éditeur » limités ; tables de détection et journaux réservées aux
  développeurs (déjà proposé dans `analyse-modele-donnees.md` § 3.2).
  Accès distant : HTTPS obligatoire, comptes nominatifs.
- **Données personnelles (RGPD)** : noms d'auteurs (`cas_auteurs.nom`,
  parfois des particuliers : « Individu isolé-e »), noms dans les textes
  d'articles, et **orientation politique** de l'auteur
  (`cas_auteurs.orientation_id`) : pour une personne physique, c'est une
  donnée sensible (opinion politique, article 9). Pour un élu ou un parti
  agissant publiquement, l'information est publique, mais l'enregistrer
  reste un traitement. À traiter avec l'association : registre de
  traitement, finalité, durée de conservation, et ne pas renseigner
  l'orientation d'un particulier.
- **Sauvegarde : aucune automatique.** `lab/data/` n'est pas versionné
  (à raison : taille, données personnelles) ; la base a été perdue le
  29/11 (`git clean`) et récupérée par un outil de récupération de
  fichiers. `maj_base.py` demande de sauvegarder avant une migration,
  sans le faire.
- **Chiffrement** : le fichier n'est pas chiffré ; une copie (clé USB,
  sauvegarde) expose tout. Chiffrer le disque ou le dossier de
  sauvegarde.

## 4. Volumétrie

### 4.1 Hypothèses

Faute de mesure sur la base, estimation à partir du code et de la
configuration (`config/poller.toml`) :

- un passage toutes les 15 min, soit 96 par jour ; flux RSS et sitemaps
  lus à chaque passage, recherches Google toutes les 4 h ;
- **F = 100 flux lus par passage** (à mesurer) ;
- **400 nouvelles pre_sources par jour** (à mesurer ; ~16 000 au 29/11
  après une semaine et demie de collecte, rattrapage initial compris) ;
- ~10 % des pre_sources scrapées (cas possibles et priorités ; plafond
  de 30 pages par passage, soit 2 880 par jour) ;
- un score = ~15 lignes `scores_criteres` ;
- **un rescorage complet par semaine** (en ce moment, plusieurs par
  semaine : il ajoute une ligne `scores` par article de la base) ;
- ~5 % des articles en cas possible, ~10 champs extraits par article.

### 4.2 Estimation

| Table | Rythme de croissance | Par semaine | Par mois | Taille / mois (indicative) |
|---|---|---|---|---|
| `pre_sources` | nouveaux articles | 2 800 | 12 000 | 15 Mo (résumé RSS ~1 Ko) |
| `sources` | pages scrapées | 300 | 1 200 | 15 Mo (texte de page ~10 Ko) |
| `journal_lectures` | F × 96 par jour | 67 000 | 290 000 | 40 Mo |
| `journal_scrapings` | ~1,5 tentative par page | 450 | 2 000 | < 1 Mo |
| `scores` | nouveaux + **tous les articles à chaque rescorage** | 23 000 | 100 000 | 15 Mo |
| `scores_criteres` | × 15 par score | 350 000 | 1 500 000 | **150 à 200 Mo** |
| `extractions_champs` | cas possibles × champs × exécutions | 12 000 | 50 000 | 10 Mo |
| `executions` | une par traitement | < 10 | < 50 | négligeable |
| `cas` | nouveaux cas | 15 à 40 | 60 à 150 | négligeable |
| `cas_auteurs`, `cas_communes`, `cas_sources`, `cas_champs_auto` | × 1 à 10 par cas | < 400 | < 1 500 | négligeable |
| `cas_doublons` | paires au seuil, suit les cas | dizaines | centaines | négligeable |
| `communes`, `orientations`, `fournisseur_source`, `flux` | référentiels | ~0 | ~0 | stable (~35 000 communes) |

Total sans purge : **de l'ordre de 250 à 300 Mo par mois, 3 Go par an**,
dont plus de 80 % d'historique (`scores_criteres`, `journal_lectures`,
`scores`). Le volume utile (articles, pages, cas) reste autour de
30 Mo par mois.

Conséquences : rien de bloquant pour SQLite, mais
- les rescorages et rapports qui lisent tout ralentissent avec le temps
  (`nlp_scoring` charge toutes les pre_sources en mémoire) ;
- la sauvegarde et la copie de la base s'alourdissent ;
- NocoDB devient lent si on y ouvre les grandes tables.

### 4.3 Mesurer (à lancer sur la base)

Lignes ajoutées par semaine (à rapprocher du tableau ci-dessus) :

```sql
SELECT 'pre_sources' AS t, strftime('%Y-%W', date_import_utc) AS semaine, COUNT(*) FROM pre_sources GROUP BY 2
UNION ALL SELECT 'sources', strftime('%Y-%W', date_import_utc), COUNT(*) FROM sources GROUP BY 2
UNION ALL SELECT 'journal_lectures', strftime('%Y-%W', date_tentative_utc), COUNT(*) FROM journal_lectures GROUP BY 2
UNION ALL SELECT 'journal_scrapings', strftime('%Y-%W', date_tentative_utc), COUNT(*) FROM journal_scrapings GROUP BY 2
UNION ALL SELECT 'scores', strftime('%Y-%W', date_score_utc), COUNT(*) FROM scores GROUP BY 2
UNION ALL SELECT 'scores_criteres', strftime('%Y-%W', date_score_utc), COUNT(*) FROM scores_criteres GROUP BY 2
UNION ALL SELECT 'extractions_champs', strftime('%Y-%W', date_extraction_utc), COUNT(*) FROM extractions_champs GROUP BY 2
UNION ALL SELECT 'cas', strftime('%Y-%W', date_creation_utc), COUNT(*) FROM cas GROUP BY 2
ORDER BY 1, 2;
```

Taille par table (SQLite 3.31 et plus, si la table virtuelle `dbstat`
est disponible, ce qui est le cas dans DBeaver) :

```sql
SELECT name, SUM(pgsize) / 1024 / 1024 AS mo FROM dbstat GROUP BY name ORDER BY mo DESC;
```

Nombre de flux lus par passage : `SELECT COUNT(*) FROM flux WHERE actif = 1;`

## 5. Angles morts

1. « database is locked » non traité : une écriture concurrente fait
   échouer un passage du poller ou un rescorage sans reprise (§ 2.3).
2. Transactions longues du poller (lecture des flux, échecs de
   scraping) : elles bloquent NocoDB pendant de longues secondes.
3. Clés étrangères non activées dans 8 scripts : orphelins possibles.
4. Migration sans vérification que le poller est arrêté.
5. Pas de sauvegarde automatique, pas de contrôle d'intégrité
   (`PRAGMA integrity_check`) régulier.
6. Base sur un dossier synchronisé ou réseau : non vérifié (§ 2.4).
7. Historique sans limite (§ 4) ; `maj_base.py --compacter` (VACUUM)
   existe mais aucune purge.
8. Données personnelles sensibles (orientation politique de
   particuliers) sans règle de conservation (§ 3).
9. Plusieurs instances du poller possibles en même temps (boucle et
   `--google` lancé à côté) : rien ne l'empêche.

## 6. Solutions proposées

Par ordre d'intérêt (effort entre parenthèses) :

1. **Une seule fonction d'ouverture** `commun/base.py` `ouvrir_base()`
   (petit) : chemin (`commun/chemins.py`), `foreign_keys = ON`,
   `busy_timeout = 30000`, contrôle du schéma, et **mode WAL**. Tous les
   scripts l'utilisent. Corrige les angles morts 3 et l'essentiel de 2.
2. **Mode WAL** (`PRAGMA journal_mode = WAL`, réglage enregistré dans le
   fichier, une fois pour toutes, par `maj_base.py`) (petit) : les
   lecteurs (NocoDB, DBeaver, rapports) ne bloquent plus l'écrivain, et
   l'inverse. Reste un seul écrivain à la fois. Conditions : disque
   local (WAL ne marche pas sur un dossier réseau), et deux fichiers en
   plus à côté de la base (`-wal`, `-shm`) à ne pas supprimer ni copier
   séparément.
3. **Transactions courtes dans le poller** (petit) : valider après
   chaque flux intégré et après chaque page, réussie ou non ; jamais de
   transaction ouverte pendant un accès réseau ou une attente.
4. **Reprise sur verrou** (petit) : sur « database is locked », attendre
   et réessayer l'étape une ou deux fois, avec un message clair, au lieu
   d'interrompre le passage.
5. **Sauvegarde quotidienne** (petit) : `nettoyage/sauvegarder_base.py`
   avec l'API de sauvegarde de SQLite (`conn.backup()`, sûre pendant que
   le poller tourne), dans un dossier hors du dépôt, 7 copies
   quotidiennes et 4 hebdomadaires, contrôle d'intégrité de la copie ;
   lancée par le poller une fois par jour ou par le planificateur de
   tâches. Avant chaque migration, `maj_base.py` fait la copie lui-même.
6. **Purge de l'historique** (moyen) : `nettoyage/purger_historique.py`
   (déjà proposé dans `analyse-modele-donnees.md` § 3.1) : garder les 2
   derniers scores par article et ceux des exécutions de référence,
   2 dernières extractions, 3 mois de journaux ; puis VACUUM mensuel.
   Divise la croissance par 5 environ.
7. **Verrou d'exécution** (petit) : un fichier verrou pour empêcher deux
   pollers en même temps, et `maj_base.py` refuse de migrer s'il est
   présent.
8. **RGPD** (organisationnel) : décider avec l'association de la
   conservation des articles écartés, ne pas renseigner l'orientation
   politique d'un particulier, registre de traitement, accès NocoDB par
   rôles.

Au-delà : passer à PostgreSQL ne se justifie que si plusieurs programmes
doivent écrire en même temps de façon soutenue, ou si la base doit être
partagée par plusieurs machines (dépôt Data for Good, hébergement
commun). Le code n'utilise que du SQL standard et quelques fonctions de
date SQLite : migration faisable plus tard, pas nécessaire aujourd'hui.

## 7. Passer un jour à un autre moteur (PostgreSQL)

Question posée le 07/12/2026 : le code est-il prêt pour un autre moteur
de base de données ?

**Le SQL est en grande partie standard** (l'essentiel du SQL-92 :
jointures, GROUP BY, CASE, COALESCE, `||`, contraintes CHECK, clés
étrangères avec ON DELETE) et SQLite prend souvent PostgreSQL comme
référence de comportement. Le coût d'un changement ne vient pas du
SQL, mais de sa dispersion : les requêtes sont écrites directement dans
une trentaine de fichiers (environ 420 appels), sans couche d'accès
aux données ni ORM (contrainte : bibliothèque standard seule ; un
passage à PostgreSQL ajoute de toute façon une dépendance, le pilote
psycopg).

**Fait (07/12/2026)** : ce qui dépend du moteur hors migrations est
rassemblé dans `commun/base.py` : ouverture et verrous ; structure de
la base (`tables`, `table_existe`, `colonnes`, au lieu de
`sqlite_master` et `PRAGMA table_info` dans 13 fichiers) ; expressions
de date (`expr_jour`, `expr_semaine`, `expr_mois`,
`expr_ecart_jours`). Les dates « maintenant » et « il y a 7 jours » sont
calculées en Python et passées en paramètre (plus de `datetime('now')`
ni de `date(?, '+1 day')`).

**Reste propre à SQLite, à adapter le jour venu :**

| Point | Où | Équivalent PostgreSQL |
|---|---|---|
| paramètres `?` | toutes les requêtes | `%s` (psycopg) : remplacement mécanique |
| `INSERT OR IGNORE`, `INSERT OR REPLACE`, `UPDATE OR IGNORE` | ingestion/pre_sources.py, scoring/nlp_scoring.py, data_ref/import_communes.py, nettoyage/normaliser_urls.py (une douzaine) | `ON CONFLICT (...) DO NOTHING / DO UPDATE` (déjà accepté par SQLite) ; attention : `OR IGNORE` ignore aussi les erreurs CHECK et NOT NULL, `ON CONFLICT` seulement les doublons : à revoir au cas par cas |
| `cursor.lastrowid` | ingestion/ (pre_sources, sources, medias), scoring/nlp_scoring.py, fournisseurs/ (11) | `RETURNING id` (déjà accepté par SQLite) |
| `rowid` | rapports/communes.py, nettoyage/normaliser_dates.py | colonne `id` |
| migrations | data_ref/maj_base.py (PRAGMA, sqlite_master, reconstruction de tables) | scripts SQL de migration ; maj_base.py n'a pas d'équivalent direct |
| `executescript`, sauvegarde par l'API SQLite, mode WAL, verrou d'exécution | data_ref/, commun/base.py | `pg_dump` ; WAL et verrou inutiles (PostgreSQL gère plusieurs écrivains) |
| types souples | toutes les tables | dates en texte -> `timestamptz` (ou texte gardé), booléens 0/1 -> `boolean` (ou entier gardé) |

**Comportements différents à vérifier** : `LIKE` insensible à la casse
dans SQLite, sensible dans PostgreSQL (`ILIKE`) ; dans un tri, NULL en
premier dans SQLite, en dernier dans PostgreSQL ; SQLite tolère une
colonne non agrégée dans un `GROUP BY`, PostgreSQL la refuse.

**Estimation** : quelques jours pour le code et les tests, plus le
transfert des données (l'outil pgloader sait passer de SQLite à
PostgreSQL). **Règle pour le code nouveau** : passer par `commun/base.py`
pour la structure et les dates, écrire `ON CONFLICT` et `RETURNING id`
plutôt que `OR IGNORE` et `lastrowid`.
