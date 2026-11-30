# Libertés culturelles — détection des entraves à la création

Prototype de recherche automatique de cas d'entrave à la liberté de
création et de diffusion culturelle dans la presse.

L'outil lit en continu des flux d'articles (RSS, sitemaps, Google
actualités), note chaque article, récupère la page des articles
prometteurs, puis prépare des **cas** structurés selon la grille du
projet (type d'entrave, motif, conséquence, secteur, auteurs, communes…).
Les cas sont ensuite validés par des personnes (à terme dans NocoDB).

Tout le traitement se fait par règles et lexiques (expressions
régulières, régression logistique pour le score) : pas de service
externe, pas de dépendance hors bibliothèque standard en
fonctionnement.

## Démarrage

Prérequis : Python 3.12 ou plus, [uv](https://docs.astral.sh/uv/).

```
uv sync                                   # environnement
uv run python data_ref/init_base.py       # base neuve (output/libertes_culturelles.db)
uv run python fournisseurs/ajouter_fournisseur.py --help   # déclarer les médias et leurs flux
uv run python data_ref/import_communes.py --csv communes.csv  # référentiel INSEE
uv run python poller_sqlite.py --once     # un passage : lecture des flux, scoring, scraping
uv run python poller_sqlite.py            # en continu
```

Base existante d'une version précédente : `uv run python data_ref/maj_base.py`
(ajoute ce qui manque, sans perte de données utiles ; `--reperage` pour
simuler ; `--compacter` pour rendre au disque la place libérée).
Le poller refuse une base qui n'est pas au dernier schéma (v16) :
lancer `maj_base.py` après chaque `git pull` qui fait évoluer le
schéma. Faire une copie de la base avant (le passage en v15 supprime
l'ancien score v1 et reconstruit cinq tables ; la v16 renomme la
colonne `sources.a_rescaper` en `a_rescraper` : à reporter dans les
vues NocoDB ou requêtes DBeaver qui la citent).

Les scripts des dossiers se lancent au choix comme fichier
(`uv run python data_ref/maj_base.py`) ou comme module depuis la
racine du dépôt (`uv run python -m data_ref.maj_base`) ; le résultat
est le même.

## Fonctionnement

```
flux RSS / sitemaps / Google actualités
        │  poller_sqlite.py
        ▼
pre_sources (titre + résumé) ── score v2 ──► écartée / à revoir / cas probable
        │  scraping (meilleurs scores d'abord)
        ▼
sources (texte de la page) ──── score v2 ──► écartée / à revoir / cas confirmé
        │  extraction des champs de la grille
        ▼
cas (statut : à valider / validé / rejeté)
```

1. **Collecte** (`poller_sqlite.py`) : chaque nouvel article devient une
   *pre_source*. Les URL sont nettoyées (paramètres de suivi, AMP…) pour
   ne jamais stocker deux fois le même article.
2. **Score de détection** (`scoring/score_detection.py`) : un score de
   0 à 100 (probabilité d'être un cas) calculé à partir de critères
   explicables (mots d'entrave et objets culturels dans la même phrase,
   négatifs comme la météo ou une grève…), avec des poids appris sur des
   articles validés. Deux seuils donnent le statut de l'article.
   **Périmètre** (`scoring/perimetre.py`) : un article écrit dans une
   autre langue que le français, ou dont le cas se passe à l'étranger
   (lieu principal étranger comme « à Bruxelles », ou indices étrangers
   « en Belgique », média .be/.ch/.ca… sans aucun lieu français), est
   écarté quel que soit son score ; la raison est gardée
   (`scores_criteres`, critère « hors périmètre »). Un lieu français
   l'emporte toujours, pour ne pas perdre de vrai cas.
3. **Scraping** : les pages des articles retenus sont récupérées, des
   mieux notés aux moins bien notés, en alternant les médias ; les
   articles écartés ne sont pas scrapés. Pause aléatoire de 1 à 3 s
   avant chaque page et 20 s minimum entre deux pages d'un même site.
   En boucle, chaque passage lit d'abord tous les flux, puis scrape
   30 pages, puis attend 15 minutes en scrapant les pages encore en
   attente (pas de scraping pendant la lecture des flux).
   Un média dont la plupart des tentatives échouent (anti-robot, 403…)
   est marqué bloqué automatiquement (`fournisseur_source.blocage_anti_bot`
   = « auto : … ») : ses pages sont reportées, avec une page d'essai
   par jour, et le blocage est levé dès qu'un essai réussit. Ses
   articles restent traités sur le résumé du flux.
4. **Extraction** (`scoring/extraction_grille.py`) : remplit les champs
   du cas avec une confiance (haute, moyenne, faible) ; seules les
   valeurs sûres sont reportées, les autres restent « (à préciser) ».
5. **Cas** : un seul cas par article ; la page complète celui créé à
   partir du résumé. Une correction faite à la main n'est jamais
   écrasée.

L'ancien score v1 (barème sur 500) est retiré depuis le schéma v15 ;
son moteur est archivé dans `legacy/`.

## Vocabulaire

| Terme | Sens |
|---|---|
| fournisseur, média | site ou organisation qui publie (table `fournisseur_source`) |
| flux | flux RSS, sitemap d'actualités ou recherche Google actualités surveillé (table `flux`) |
| pre_source | un article vu dans un flux : titre, résumé, lien ; scoré sur ce seul résumé |
| source | la page de l'article, récupérée (scrapée) : texte complet ; scorée à son tour |
| article, cible | une pre_source ou une source (`cible_type` + `cible_id` dans les tables de scores) |
| passage | un tour du poller : lecture de tous les flux, puis scraping d'un lot de pages |
| scraping | téléchargement de la page d'un article et extraction de son texte |
| score de détection (score v2) | probabilité 0-100 qu'un article rapporte un cas, avec la décision qui en découle |
| statut de détection | traduction lisible de la décision (écartée, à revoir, à scraper, cas probable / confirmé) |
| périmètre | France et articles en français : un article hors périmètre est écarté quel que soit son score |
| candidat | article dont le statut est « cas probable » (pre_source) ou « cas confirmé » (source) : il reçoit un brouillon de cas |
| cas, brouillon | un cas d'entrave décrit avec la grille (`cas/cas_entrave.py`) ; brouillon = cas créé automatiquement, « à valider » |
| grille | champs d'un cas : type d'entrave, motif, conséquence, secteur, structure ciblée, auteurs, communes |
| extraction | remplissage automatique des champs de la grille à partir du texte, avec une confiance H / M / F |
| validation humaine | `cas_flag_reel` (mise au point du modèle), `cas_sma` (revue métier), statut du cas (validé / rejeté) |
| exécution | une relance du scoring ou un lancement du poller (table `executions`), pour comparer deux calculs |
| URL d'origine, URL nettoyée | `url_origine` = lien exact du flux (lien Google compris) ; `url_norm` = URL sans paramètres de suivi, clé de dédoublonnage |

Schéma de la base, table par table :
`docs/schéma-de-base-de-données-libertés-culturelles.md`.

## Statuts à connaître

| Où | Colonne | Valeurs |
|---|---|---|
| pre_sources | `statut_detection` | écartée, à revoir, à scraper, cas probable |
| sources | `statut_detection` | écartée, à revoir, cas confirmé |
| pre_sources, sources | `score_detection` | 0-100 (dernier score v2) |
| pre_sources, sources | `cas_flag_reel` | validation humaine : 1 = vrai cas, 0 = non |
| cas | `statut` | à valider, validé, rejeté |
| cas | `origine` | pre_source, source, url, manuel |

Mode de travail (`config/parametres.toml`) : en **mise au point**, la
tranche moyenne est « à revoir » par une personne, pour régler le
modèle ; en **production**, elle est seulement scrapée.

## Lancer le poller

| Commande | Effet |
|---|---|
| `poller_sqlite.py` | boucle continue ; 1er passage à l'échéance (15 min) ou touche « r » |
| `poller_sqlite.py --immediat` | boucle continue, 1er passage tout de suite |
| `poller_sqlite.py --once` | un passage (flux + jusqu'à 20 pages), puis arrêt |
| `poller_sqlite.py --hours N` | arrêt au bout de N heures |
| `poller_sqlite.py --scrape-en-attente [--limite N] [--media M]` | scraper les pages en attente (meilleurs scores d'abord), puis arrêt |
| `poller_sqlite.py --urls URL…` / `--urls-fichier F` | analyser des articles précis (cas d'origine « url ») |
| `poller_sqlite.py --check` | vérifier les flux actifs, puis arrêt |
| `poller_sqlite.py --couverture` | couverture du polling (jours et tranches lus par média), puis arrêt |
| `poller_sqlite.py --sans-nlp` | sans scoring, extraction ni création de cas |

Touches pendant la boucle : **r** relancer un passage, **s** scraper à
la demande, **u** saisir des URL, **h** poll sur 24 h, **o** un passage
puis arrêt, **a** arrêt.

Ordre de scraping (toutes les commandes) : 1) les articles
**prioritaires** (cas probables, à compléter par leur page), 2) les
pages **à re-scraper**, 3) les autres, **meilleurs scores d'abord**
(les plus récentes à score égal), en alternant les médias ; les
articles écartés ne sont jamais scrapés. Plafond, partagé par les
trois vagues : 20 pages avec `--once` et la touche « s » (nombre
demandé, 20 par défaut), 30 à chaque passage en boucle, aucun avec
`--scrape-en-attente` sans `--limite`. Les pages au-delà du plafond
restent en attente : en boucle, elles sont scrapées **pendant
l'attente entre deux passages** (lots de 10, arrêt 2 minutes avant le
passage suivant ou dès qu'une touche du menu est pressée), jusqu'à ce
qu'il n'en reste plus.

Pages en échec : une page qui échoue est retentée après les autres ;
après 5 échecs elle est abandonnée et sort de la file (liste dans
`monitoring/etat_poller_sqlite.json`, clé `pages_en_erreur` : supprimer
une entrée, poller arrêté, pour la retenter). Un lien Google non résolu
est mis en pause 6 h, puis 12 h, 24 h, 48 h (clé `google_non_resolus`).

Liens Google actualités : un lien de redirection Google
(`news.google.com/rss/articles/…`) n'est jamais scrapé tel quel (on
obtiendrait la page « Google Actualités », pas l'article). Il est
résolu avant le scraping et l'article corrigé ; s'il ne peut pas être
résolu, il est retenté au passage suivant. Un article trouvé via Google
sur un site inconnu est rangé sous un média créé pour ce domaine
(catégorie Autre), pas sous « Google ».

Réglages du scraping (`config/poller.toml`, section `[scraping]`, chaque
réglage y est commenté) : `ordre` (« score » ou « roulement »),
`ignorer_ecartees`, `pages_par_passage_en_boucle` (30 ; 0 = pas de
scraping en boucle), `rattrapage_entre_passages` (`activer`,
`pages_par_lot` 10, `marge_avant_passage_s` 120),
`delai_min_meme_site_s` (20), `blocage` (médias
qui bloquent : `activer`, `fenetre_tentatives` 20, `min_tentatives` 10,
`taux_echec_min` 0.8, `essais_par_jour` 1). Une valeur saisie à la main
dans `blocage_anti_bot` (ne commençant pas par « auto ») n'est jamais
modifiée par le poller ; pour relancer tout de suite un média bloqué,
vider sa valeur « auto : … ».

## Organisation du dépôt

Fréquence d'utilisation :
**[courant]** lancé régulièrement ;
**[au besoin]** après une évolution ou pour un réglage ;
**[une fois]** remise à niveau d'une base ancienne, déjà passée sur la
base actuelle (gardé pour une base plus ancienne, relançable sans
risque) ;
**[module]** utilisé par les scripts, ne se lance pas ;
**[à modifier]** réglages et lexiques, modifiables sans toucher au code.

```
lib-culturelles/
├── poller_sqlite.py               [courant]    collecte (flux RSS, sitemaps, Google actualités), score,
│                                               scraping, cas ; en boucle ou --once ; --urls pour des pages
│                                               saisies à la main (point d'entrée : options, modes ponctuels)
├── collecte/                      [module]     le travail du poller, un module par sujet :
│   ├── boucle.py                               boucle de polling, menu clavier, rattrapage entre passages
│   ├── passage.py                              un passage : lecture des flux, intégration, scraping
│   ├── flux.py, google_news.py                 lecture des flux RSS / sitemaps / Google ; liens news.google.com
│   ├── integration.py, detection.py            nouveaux articles -> pre_sources ; score pendant la collecte
│   ├── pages.py, sources.py                    lecture d'une page d'article ; scraping -> sources
│   ├── file_scraping.py, liens_google.py       choix des pages à scraper ; liens Google avant scraping
│   ├── blocages.py                             médias qui bloquent le scraping
│   ├── base.py, journaux.py                    ouverture de la base, état, médias ; journaux CSV et tables
│   ├── verification.py                         --check et --couverture
│   ├── parametres.py, outils.py                réglages (config/poller.toml) ; HTTP, dates, texte, URL
│   └── reseau.py, clavier.py                   surveillance de la connexion ; touches du menu
├── scoring/                                    détection des cas
│   ├── nlp_scoring.py             [au besoin]  rescorer toute la base (nouveau modèle, lexique, règles),
│   │                                           --extraction-seule ; aussi appelé par le poller à chaque article
│   ├── entrainer_score.py         [au besoin]  réentraîner le score v2 à partir des validations humaines
│   ├── modele_score_v2.json       [données]    modèle en service : poids, seuils, historique des versions
│   ├── score_detection.py         [module]     score v2 (0-100) : critères, décision, statut
│   ├── perimetre.py               [module]     écarte les articles en langue étrangère et les cas à l'étranger
│   ├── extraction_grille.py       [module]     remplit les champs du cas (type, motif, commune, auteurs…)
│   └── victimes.py                [module]     victimes de l'entrave (structure ciblée du brouillon)
├── rapports/
│   ├── rapports_validation.py     [courant]    bilan, revue_cas, priorites, comparaison_scores, scoring_details,
│                                               erreurs_media, etat_medias, comparaison_extractions,
│                                               corrections_manuelles
│   └── priorites_validation.sql   [courant]    requête des articles à valider en priorité (rapport
│                                               priorites, ou DBeaver)
├── config/                                     [à modifier] (voir « Configuration »)
│   ├── poller.toml                             réglages du poller (réseau, scraping, Google actualités)
│   ├── parametres.toml                         mode de travail, confiances d'extraction, périmètre
│   ├── lexique_score.toml                      mots du score v2 (en changer demande de réentraîner)
│   ├── lexiques_extraction.toml                valeurs des champs du cas, partis, personnes, festivals,
│   │                                           pays, villes étrangères
│   └── lexique_perimetre.toml                  pays, médias étrangers et repères français du périmètre
├── data_ref/                                   base de données et référentiels
│   ├── init_base.py               [une fois]   créer une base vide au dernier schéma
│   ├── maj_base.py                [au besoin]  migrer la base au dernier schéma (après un pull qui le change)
│   ├── import_communes.py         [une fois]   importer le référentiel INSEE des communes (relançable :
│   │                                           met à jour sans doublon)
│   └── orientations.py            [module]     référentiel des orientations politiques
├── fournisseurs/                               sources à surveiller
│   ├── ajouter_fournisseur.py     [au besoin]  déclarer un média et ses flux
│   └── config_google_news.py      [au besoin]  ajouter des recherches Google actualités
├── diagnostic/
│   └── tester_acces_media.py      [au besoin]  tester l'accès à un média (RSS, sitemap, page, Google)
│                                               avant de l'ajouter
├── nettoyage/                                  remise à niveau de données anciennes
│   ├── normaliser_urls.py         [au besoin]  recalculer les URL nettoyées (à relancer si les règles
│   │                                           d'URL de commun/urls.py changent)
│   ├── corriger_presources_google.py [au besoin] liens Google : supprimer les pages « Google
│   │                                           Actualités » scrapées à tort, remplacer les liens par l'URL de
│   │                                           l'article, ranger les articles sous le média de leur domaine
│   │                                           (relancer tant que des liens restent non résolus)
│   ├── normaliser_dates.py        [une fois]   uniformiser les formats de date
│   ├── recuperer_urls_non_articles.py [une fois] retrouver les articles derrière des URL d'images…
│   └── purger_urls_non_articles.py [une fois]  …puis supprimer celles qui restent (dans cet ordre)
├── cas/
│   └── cas_entrave.py             [module]     grille des cas : valeurs autorisées, contrôle, export
├── commun/                                     outils partagés
│   ├── chemins.py                 [module]     emplacement de la base et des journaux
│   ├── reglages.py                [module]     lecture des fichiers de config/
│   ├── journal.py                 [module]     journaux (console + monitoring/), progression, séparateurs
│   └── urls.py                    [module]     nettoyage d'URL, URL de référence, domaine
├── tests/                         [courant]    tests automatiques (voir « Tests »)
├── docs/                                       specs.md, progress.md (suivi), règles de gestion, schéma de la
│                                               base, analyse du modèle de données, historique des versions
│                                               des scripts, notes et réflexions de cadrage
├── legacy/                        [archive]    anciens scripts à fichiers CSV et ancien moteur de score v1,
│                                               plus utilisés
├── .github/workflows/tests.yml                 tests automatiques sur GitHub à chaque push
├── AGENTS.md                                   consignes de développement du projet
├── pyproject.toml, uv.lock                     dépendances (uv), réglages de ruff et de l'éditeur
├── tox.ini                                     lancement des tests avec tox
├── output/                        (créé)       base SQLite et rapports CSV, non versionnés
└── monitoring/                    (créé)       journaux mensuels par opération, non versionnés
```

## Lire le code

Chaque script commence par un en-tête qui dit à quoi il sert, comment
il fonctionne et comment le lancer. Ordre de lecture conseillé :

1. `poller_sqlite.py` : l'en-tête décrit un passage et le rôle de
   chaque module de `collecte/` ; suivre ensuite `main()`, puis
   `collecte/boucle.py` (`BouclePolling.executer`) et
   `collecte/passage.py` (`passage()` : lecture des flux ->
   `integration.integrer_resultat()` -> `file_scraping.rattraper_scraping()`
   -> `sources.scraper_vers_source()`) ;
2. `scoring/nlp_scoring.py` : `scorer_pre_source()` / `scorer_source()`,
   appelées par le poller pour chaque nouvel article ;
3. `scoring/score_detection.py` (critères et décision), puis
   `scoring/perimetre.py` et `scoring/extraction_grille.py` ;
4. `data_ref/init_base.py` : le schéma commenté de la base.

Chaque dossier de code est un paquet Python (fichier `__init__.py`) et
les imports partent de la racine du dépôt : `from commun import urls`,
`from scoring import nlp_scoring`, `from collecte.flux import lire_source`.
On lit donc dans l'import d'où vient chaque module. Un script lancé comme
fichier ajoute seulement la racine du dépôt au chemin de recherche
(trois lignes commentées en tête de script).

## Opérations courantes

```
uv run python scoring/nlp_scoring.py                     # rescorer tout (historique conservé)
uv run python scoring/nlp_scoring.py --extraction-seule  # refaire seulement l'extraction des cas
uv run python rapports/rapports_validation.py --rapport bilan               # cas identifiés, statuts, par jour / semaine
uv run python rapports/rapports_validation.py --rapport revue_cas           # cas des 21 derniers jours / validation humaine
uv run python rapports/rapports_validation.py --rapport priorites           # articles à valider en priorité
uv run python rapports/rapports_validation.py --rapport comparaison_scores  # modèle actuel / précédent (après réentraînement)
uv run python rapports/rapports_validation.py --rapport corrections_manuelles
uv run python rapports/rapports_validation.py --rapport etat_medias         # médias qui marchent bien ou non (flux, pages, cas)
uv run python poller_sqlite.py --urls https://...        # analyser un article précis
uv run python nettoyage/corriger_presources_google.py --reperage   # liens Google à corriger (sans rien modifier)
uv run python nettoyage/corriger_presources_google.py              # les corriger
```

Pages enregistrées sans titre (anciennes lignes) : les faire re-scraper
au prochain passage (le titre est cherché dans plusieurs endroits de la
page, et à défaut repris du flux) :

```
UPDATE sources SET a_rescraper = 1 WHERE COALESCE(titre, '') = '';
```

Rapport `bilan` : statuts des articles (avec la part de vrais cas parmi
ceux validés), cas identifiés par statut et origine, jours sans aucun
article importé (poller arrêté), et deux fichiers `output/bilan.csv`
(par semaine) et `output/bilan_jours.csv` (par jour) couvrant tout
l'historique de la base : articles reçus et par statut, sources
scrapées et par statut, cas créés et par statut ; plus la liste des
médias bloqués et de leurs pages non scrapées, les articles écartés
hors périmètre (langue, étranger ; ceux marqués vrais cas sont à
vérifier) et les articles importés plus de 30 jours après leur
publication (rattrapage, colonne « pre_sources anciennes » des
fichiers), et les médias créés automatiquement pour des sites trouvés
via Google actualités, pas encore revus (`bilan_nouveaux_medias.csv` :
articles, articles retenus, pages, échecs, cas). Pour en revoir un :
lui donner un vrai nom et une catégorie dans `fournisseur_source` (il
sort alors de la liste), renseigner `paywall`, ajouter son flux RSS
(`fournisseurs/ajouter_fournisseur.py`) s'il est fréquent, ou son
domaine dans `config/lexique_perimetre.toml` s'il est étranger.
Options :
`--par publication` (défaut : articles comptés à leur date de
publication, cas à la date de l'événement, ce qui reste juste quand le
poller n'a pas tourné en continu) ou `--par import` (date de
traitement) ; `--depuis AAAA-MM-JJ` / `--jusqua AAAA-MM-JJ` pour une
période.

Rapport `revue_cas` : articles traités par l'outil sur les 21 derniers
jours (ou `--depuis` / `--jusqua`), croisés avec la validation humaine
(`cas_flag_reel`, `cas_sma`, cas « validé » / « rejeté ») :
- cas identifiés : avérés, non avérés (faux positifs), à valider, et
  précision ;
- cas avérés **manqués**, avec la raison (écarté sur le résumé, page
  écartée ou à revoir, hors périmètre, page pas encore scrapée), et
  rappel ;
- les mêmes chiffres par ancienneté (récents / anciens), par niveau de
  détection (résumé du flux seul / page confirmée) et par type de flux
  (RSS, sitemap, Google actualités), avec pour chaque type le nombre
  de cas avérés qu'aucun autre type n'a apportés ;
- les mêmes chiffres par fournisseur du flux (Google, ou le média pour
  son RSS / sitemap) : quels flux apportent des cas, lesquels du bruit ;
- pour chaque article : son parcours (résumé seul, résumé puis page,
  page seule, avec le statut de chaque étape) et les critères qui ont
  le plus fait monter ou baisser son score ; en console, les causes
  récurrentes des faux positifs et des manqués. Sens des catégories et
  des colonnes : fichier `revue_cas_definitions.csv` écrit à côté.
- cas saisis à la main (`cas.origine` = manuel) : article retrouvé
  dans la base (par son URL nettoyée) et détecté ou manqué, ou absent
  de la base (pas collecté par le polling).
La synthèse est donnée pour tous les articles, puis séparément pour
les articles **récents** (l'actualité de la période) et **anciens**
(publiés plus de 30 jours avant d'être traités : rattrapage Google
actualités), qui n'ont pas la même valeur pour juger l'outil.
Fichier `output/revue_cas.csv` (colonne « ancienneté ») : manqués
d'abord, puis faux positifs, cas saisis à la main, à valider, avérés.

Articles à valider en priorité pour améliorer le modèle : rapport
`priorites` (fichier `output/priorites.csv`), qui exécute la requête
`rapports/priorites_validation.sql` (aussi utilisable dans DBeaver,
poller arrêté de préférence). Par ordre :
1) pages où le modèle hésite (milieu de tranche), 2) résumé et page en
désaccord, 3) cas créés à valider, 4) résumés où le modèle hésite,
5) articles écartés avec un mot d'entrave dans le titre (vrais cas
ratés ?), 6) articles écartés hors périmètre malgré un score élevé.
Valider en renseignant `cas_flag_reel` (1 / 0) dans la table indiquée.

Google actualités renvoie souvent des articles de plusieurs mois. Avec
`--par publication` (défaut), ils sont comptés à leur date de
publication et ne gonflent pas la dernière semaine, mais ils
complètent après coup les semaines passées : un bilan de la semaine 40
relancé plus tard peut donc changer. `--par import` montre au
contraire tout ce qui a été découvert dans la semaine, anciens
articles compris.

Réapprendre les poids du score après de nouvelles validations
(`cas_flag_reel`) : `uv sync --group dev` puis
`uv run python scoring/entrainer_score.py --db output/libertes_culturelles.db --modele scoring/modele_test.json`,
comparer, et seulement ensuite remplacer `scoring/modele_score_v2.json`
(`--cible source` ou `--cible pre_source` pour ne remplacer qu'une partie).

## Configuration

| Fichier | Rôle |
|---|---|
| `config/parametres.toml` | mode de travail, confiances d'extraction retenues, contrôle du périmètre (`[perimetre]` : langues acceptées, exclusion des cas à l'étranger) |
| `config/lexique_perimetre.toml` | pays (« en Belgique », « au Québec »…), médias étrangers et repères français (festivals, lieux, institutions qui gardent un article dans le périmètre) du contrôle du périmètre |
| `config/lexique_score.toml` | mots-clés du score v2 (réapprendre les poids après modification) |
| `config/lexiques_extraction.toml` | lexiques des champs, partis, personnes, festivals, pays, villes étrangères (aussi utilisées par le contrôle du périmètre) |
| `config/poller.toml` | réglages du poller : intervalle entre passages, réseau, pages scrapées par passage, délais entre pages, blocage des médias, rattrapage, Google actualités |
| `scoring/modele_score_v2.json` | poids et seuils du score v2 (produit par `entrainer_score.py`) |

Les flux surveillés sont dans la base (table `flux`, colonne `actif`),
pas dans un fichier. Une modification de `config/` est prise en compte
au lancement suivant du script concerné.

## Journaux

Chaque script écrit dans la console et dans
`monitoring/<opération>_AAAA-MM.log` (poller, scoring, migration,
referentiels, nettoyage, rapports). Les traitements longs affichent leur
progression et le temps restant estimé. Chaque script se termine par
une ligne `==================== FIN : script.py (durée) ====================`,
pour retrouver facilement la fin d'une exécution en remontant le
fichier.

Lignes à repérer dans `monitoring/poller_AAAA-MM.log` :

| Ligne | Signification |
|---|---|
| `[PASSAGE n°3] lecture des flux, puis scraping` | début d'un passage (numéroté depuis le lancement) |
| `Le Monde [Flux RSS] https://… : 40 articles dans le flux, 3 nouveaux` | un flux lu : média, type de flux (Flux RSS, Sitemap, Google actualités), URL du flux |
| `[CAS PROBABLE] pre_source 1234 score 92 : titre -> cas #57` puis `<- Le Monde [Flux RSS] https://…` | article à fort score : cas créé, page mise en tête du scraping ; flux d'où il vient |
| `[À REVOIR] pre_source 1235 score 40 : titre` | tranche moyenne : à valider à la main (mode mise au point), page scrapée ensuite |
| `[VAGUE 1/3]`, `[VAGUE 3/3]` | scraping : d'abord les cas probables, puis les autres par score |
| `[CAS CONFIRMÉ] source 88 score 81 (pre_source : 40, à revoir) : titre -> cas #58` puis `<- média : URL de la page` | page scrapée qui confirme : cas créé ou complété |
| `[À REVOIR]` / `[ÉCARTÉE] source …` | page scrapée de la tranche moyenne / sous le seuil bas |
| `[HORS PÉRIMÈTRE] source 90 score 85 : titre` puis `étranger : Bruxelles (Belgique), lieu principal` | article écarté : autre langue ou cas à l'étranger (raison sur la ligne suivante) ; listé pour les sources, et pour les pre_sources dont le score aurait donné un cas ou un scraping |
| `[SCRAPING] 10 page(s) à scraper sur 57 en attente (plafond 10)` | début du scraping : pages prévues dans ce passage |
| `[SCRAPING 3/10] Le Monde : https://…` | page en cours / total prévu |
| `[SCRAPE OK] média [statut] : titre` | page récupérée (statut : complet, coupé, paywall…) |
| `[TEMPO]` | pause avant une page (aléatoire, ou délai minimum par site) |
| `[MÉDIA BLOQUÉ] Le Figaro : 18 échecs sur les 20 dernières tentatives (HTTP 403)` | média passé en blocage automatique |
| `[GOOGLE] liens de redirection avant scraping : 3 résolu(s), …` | liens Google résolus avant de scraper (les autres sont retentés plus tard) |
| `[GOOGLE NON RÉSOLU] … page non scrapée` | lien Google qui n'a pas pu être résolu : rien n'est scrapé |
| `[GOOGLE DOUBLON] pre_source 123 supprimée : article déjà en base` | lien Google qui mène à un article déjà présent : doublon supprimé ; s'il a un cas ou une validation, « fusionnée dans la pre_source 456 » (cas et validation reportés) |
| `[NOUVEAU MÉDIA] mesinfos.fr` | média créé pour un site trouvé via Google actualités |
| `[RATTRAPAGE] pages en attente scrapées avant le prochain passage (à 14:30:00)` | scraping des pages en attente pendant l'attente entre deux passages |
| `[ESSAI] Le Figaro (média bloqué) : page d'essai du jour` / `[MÉDIA DÉBLOQUÉ]` | essai quotidien / blocage levé après un essai réussi |
| `[MÉDIAS BLOQUÉS] 2 média(s) : …` | médias bloqués et pages reportées pendant ce scraping |
| `[FLUX] bilan : …` puis `-------------------- fin : lecture des flux --------------------` | synthèse et fin de la lecture des flux |
| `[SCRAPING] bilan : 9 page(s) réussie(s), 1 échec(s) en 4 min 10 s ; 47 page(s) restent en attente` puis `---- fin : scraping ----` | synthèse et fin du scraping |
| `[DÉTECTION] pre_sources : 3 cas probable, 12 à revoir, 410 écartée ; sources scrapées : …` | résumé des décisions du passage |
| `==================== FIN : passage n°3 ====================` | fin d'un passage, après ses synthèses |

Les pre_sources écartées ne sont pas listées une à une (trop
nombreuses) : elles sont comptées dans la ligne `[DÉTECTION]`.

## Tests

```
uv run python -m unittest discover -s tests -t .
```

ou `tox`. Les tests créent leurs bases dans des dossiers temporaires et
ne touchent ni à `output/` ni à `monitoring/`.

Vérification du code : `uv run ruff check .` (règles : erreurs réelles —
syntaxe, noms non définis, imports et variables inutilisés). Sur
GitHub, la vérification et les tests sont joués automatiquement à
chaque push (`.github/workflows/tests.yml`) : le résultat apparaît à
côté de chaque commit.

Éditeur (VS Code / Pylance) : ouvrir le dossier racine du dépôt ; les
imports (`from commun import ...`) sont alors reconnus sans réglage.
Un nouveau dossier de code reçoit un fichier `__init__.py`.

## Mise à jour de ce document

Ce README décrit l'état courant de l'outil : il est mis à jour dans le
même commit que toute évolution qui change une commande, une option,
un réglage, un statut, un rapport, le schéma de la base ou un fichier
(ajout, suppression, changement de rôle : arbre de « Organisation du
dépôt ») ; règle aussi inscrite dans `docs/specs.md`.

## Documentation

- `docs/specs.md` : spécifications (modèle de données, pipeline, score, extraction)
- `docs/progress.md` : historique des évolutions et travaux à venir
- `docs/règles-de-gestion-dfg-libertés-culturelles.md` : règles de gestion
- `docs/schéma-de-base-de-données-libertés-culturelles.md` : tables et colonnes du schéma actuel
- `docs/analyse-modele-donnees.md` : usage de chaque champ, pistes de nettoyage et de rétention
- `docs/historique-versions.md` : notes de version des principaux scripts
- `docs/pistes-google-news-et-medias.md` : pistes pour Google actualités (blocages, doublons) et les médias qui bloquent le scraping (à traiter)
- `docs/notes I29 - Flux RSS, sitemap et aggrégateur Google news.txt`, `docs/reflexions.txt` : notes de cadrage
- `AGENTS.md` : conventions de travail sur le dépôt
