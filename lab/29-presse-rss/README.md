# 29 — Libertés culturelles — détection des entraves à la création dans la presse (RSS, sitemaps, Google actualités)

Prototype de recherche automatique de cas d'entrave à la liberté de
création et de diffusion culturelle dans la presse.

## Question

Peut-on repérer automatiquement, dans la presse française en ligne,
les cas d'entrave à la création et à la diffusion culturelle
(déprogrammation, censure, annulation, pression d'élus ou de
groupes…), avec une précision et un rappel suffisants pour proposer
des cas à valider par les utilisateurs métier, et remplir la grille
du cas (type d'entrave, motif, conséquence, secteur, auteurs,
communes…) ?

L'outil lit en continu des flux d'articles (RSS, sitemaps, Google
actualités), note chaque article, récupère la page des articles
prometteurs, puis prépare des **cas** structurés selon la grille du
projet (type d'entrave, motif, conséquence, secteur, auteurs, communes…).
Les cas sont ensuite validés par des personnes (à terme dans NocoDB).

Méthodes classiques uniquement : règles et lexiques (expressions
régulières), régression logistique pour le score ; aucun service
externe, aucun LLM, aucune dépendance hors bibliothèque standard en
fonctionnement.

## Comment lancer

Prérequis : Python 3.12 ou plus, [uv](https://docs.astral.sh/uv/).
Toutes les commandes se lancent depuis ce dossier (`lab/29-presse-rss/`) ;
uv retrouve le projet de la racine du dépôt.

```
cd lab/29-presse-rss
uv run python src/data_ref/init_base.py                 # base neuve (lab/data/libertes_culturelles.db)
uv run python src/fournisseurs/ajouter_fournisseur.py --help   # déclarer les médias et leurs flux
uv run python src/data_ref/import_communes.py --csv v_commune_2026.csv  # référentiel INSEE (voir ci-dessous)
uv run python src/polling/poller.py --once              # un passage : flux, scoring, scraping
uv run python src/polling/poller.py                     # en continu
uv run python src/polling/poller.py --google            # recherches Google actualités tout de suite
uv run python src/rapports/rapports_validation.py --rapport bilan   # bilan de la détection
uv run python -m unittest discover -s tests -t .        # tests
```

Référentiel des communes : télécharger la « Liste des communes » du
Code officiel géographique de l'INSEE (fichier `v_commune_2026.csv`,
page « Code officiel géographique au 1er janvier 2026 -
Téléchargement des fichiers » de insee.fr), puis l'importer comme
ci-dessus ; relançable sans doublon. Seules les communes et les
arrondissements de Paris, Lyon et Marseille sont gardés, avec leur
nom usuel (« La Rochelle »). La « Liste des communes de France » de
data.gouv.fr s'importe de la même façon et apporte la population, qui
départage les homonymes (Castres du Tarn plutôt que de l'Aisne) quand
le texte ne le fait pas. Ensuite, pour relier les communes aux
cas existants sans rescorer :
`uv run python src/scoring/nlp_scoring.py --extraction-seule`.

Réentraîner le score (seule étape qui demande numpy et scipy, sans
les déclarer dans le projet) :

```
uv run --with numpy --with scipy python src/scoring/entrainer_score.py
```

Repartir d'une base vide avec les médias, flux, orientations et communes
d'une base existante :

```
uv run python src/data_ref/exporter_referentiel.py   # CSV dans output/referentiel/
uv run python src/data_ref/init_base.py --db output/nouvelle.db
uv run python src/data_ref/importer_referentiel.py --db output/nouvelle.db
```

Base existante d'une version précédente : `uv run python src/data_ref/maj_base.py`
(ajoute ce qui manque, sans perte de données utiles ; `--reperage` pour
simuler ; `--compacter` pour rendre au disque la place libérée).
Le poller refuse une base antérieure au schéma v17 (dernier schéma : v19) :
lancer `maj_base.py` après chaque `git pull` qui fait évoluer le
schéma, poller arrêté (refus sinon) ; la base est copiée avant la
migration (`sauvegardes/`, copie « _avant-vN »).

**Accès simultanés et sauvegarde** : tous les scripts ouvrent la base
par `src/commun/base.py`, qui la passe en mode WAL : NocoDB, DBeaver
et les rapports peuvent lire pendant que le poller écrit. Deux fichiers
accompagnent la base (`libertes_culturelles.db-wal`, `-shm`) : ne pas
les supprimer. La base doit rester sur un disque local (jamais un
dossier réseau ou synchronisé type OneDrive). Un seul écrivain à la
fois : un rescorage pendant que le poller tourne attend son tour. Un
seul poller par base (fichier `libertes_culturelles.db.verrou-poller`).
Le poller copie la base une fois par jour dans `lab/data/sauvegardes/`
(après un passage, si la dernière copie a plus de 24 h ; 7 jours gardés
par défaut, `retention_max_jours` ; section `[sauvegarde]` de
`config/poller.toml`, un autre disque y est conseillé) et signale les
liens cassés (clés étrangères) dans son journal ; copie à la
main : `uv run python src/data_ref/sauvegarder_base.py`. Pour
restaurer : poller arrêté, remplacer la base par une copie et
supprimer les fichiers `-wal` et `-shm`. Revue complète :
`docs/revue-sqlite.md`.

**Données** : rien n'entre dans le dépôt (public). La base est à la
racine du Lab, `lab/data/libertes_culturelles.db`, commune à tous les
travaux (ils alimentent les mêmes tables) ; les rapports de ce travail
sont dans `output/` et ses journaux dans `monitoring/` (ce dossier).
Trois dossiers non versionnés. L'emplacement de la base est défini à un seul endroit,
`src/commun/chemins.py` (constante `BASE_DEFAUT`, option `--db`
déclarée par `ajouter_option_db`) ; chaque script accepte `--db` pour
une autre base. Une base restée à un ancien emplacement
(`lab/29-presse-rss/data/`, `data/` à la racine du dépôt, `output/`)
est encore trouvée, avec un avertissement. Pour la déplacer, poller
arrêté, depuis ce dossier :

```
mkdir ..\data & move data\libertes_culturelles.db* ..\data\     (Windows)
mkdir -p ../data && mv data/libertes_culturelles.db* ../data/      (Linux, macOS)
```

Penser à mettre à jour le chemin de la base dans DBeaver et NocoDB.

## Résultats

Chiffres agrégés, base de travail locale (novembre-décembre 2026) :

- **Score de détection** (modèle n°4, 02/12/2026, régression logistique
  sur 52 critères : mots du lexique, titre, cooccurrences) : AUC 0,95 sur les titres et résumés des
  flux (780 articles étiquetés, dont 146 cas), 0,82 sur les pages.
- **Avec les anciens seuils** (cas créé au-dessus de 80, tranche « à
  revoir » en dessous) : précision 91 %, rappel 41 % sur la revue des
  cas du 18 au 29/11 (257 vrais cas).
- **Seuil unique retenu (60 sur le résumé, 50 sur la page)** : rappel
  estimé à environ 74 % sur la même période ; précision à mesurer
  sur les premières semaines de validation. Détail, gains et pertes :
  `docs/seuils-detection.md`.
- **Grille du cas** : remplie par extraction à base de règles (type
  d'entrave, motif, conséquence, secteur, auteurs, communes) ; les
  champs non trouvés restent « (à préciser) ».

## Limites

- **Précision au seuil retenu non mesurée** : davantage de faux cas
  sont proposés qu'avec l'ancien seuil haut ; les vrais cas sous le
  seuil sont écartés sans relecture (contrôle par échantillon : rapport
  `priorites`).
- **Couverture** : dépend des médias déclarés et de leurs flux ;
  certains médias bloquent la lecture des pages ou sont payants (le
  résumé du flux reste alors la seule source). La presse étrangère est
  écartée d'office.
- **Scraping** : petits volumes, pause entre deux pages d'un même site,
  et un média qui bloque n'est pas forcé (essai une fois par jour) :
  la légalité du scraping n'est pas encore tranchée.
- **Google actualités** : liens de redirection à résoudre, résultats
  peu renouvelés (lecture toutes les 4 h) ; voir
  `docs/pistes-google-news-et-medias.md`.
- **Extraction par règles** : homonymes de communes, auteurs ou motifs
  implicites mal reconnus ; les cas restent à compléter à la main.
- **Pas d'envoi automatique** : les cas possibles sont proposés à la
  validation des utilisateurs métier, qui décident de leur saisie.

# Référence

## Fonctionnement

```
flux RSS / sitemaps / Google actualités
        │  polling/poller.py
        ▼
pre_sources (titre + résumé) ── score v2 ≥ seuil (60) ? ──► oui : cas possible
        │                                                  non : écartée
        │  scraping des seules pre_sources retenues, en priorité
        ▼
sources (texte de la page) ──── score v2 ≥ seuil (50) ? ──► complète le cas
        │  extraction des champs de la grille
        ▼
cas (cas_avere : vide = à valider dans NocoDB, 1 = avéré, 0 = pas un cas)
```

1. **Collecte** (`polling/poller.py`) : chaque nouvel article devient une
   *pre_source*. Les URL sont nettoyées (paramètres de suivi, AMP…) pour
   ne jamais stocker deux fois le même article. Chaque type de flux a sa
   fréquence de lecture (`[frequences]` de `config/poller.toml` : Google
   actualités toutes les 4 h, RSS et sitemaps à chaque passage). Les
   articles de la **presse étrangère** trouvés par Google actualités
   (média belge, suisse, canadien…) sont ignorés dès la lecture du flux,
   avant même la résolution du lien Google (`[presse_etrangere]`).
2. **Score de détection** (`scoring/score_detection.py`) : un score de
   0 à 100 (probabilité d'être un cas) calculé à partir de critères
   explicables (mots d'entrave et objets culturels dans la même phrase,
   négatifs comme la météo ou une grève…), avec des poids appris sur des
   articles validés. Un **seuil unique** décide : au-dessus, un cas
   possible est créé (à valider dans NocoDB) ; en dessous, l'article est
   écarté (`config/parametres.toml`, choix et révision :
   `docs/seuils-detection.md`).
   **Périmètre** (`scoring/perimetre.py`) : un article de la presse
   étrangère (domaine .be, .ch, .ca…, ou média étranger listé dans
   `config/lexique_perimetre.toml`), un article écrit dans une
   autre langue que le français, ou dont le cas se passe à l'étranger
   (lieu principal étranger comme « à Bruxelles », ou indices étrangers
   « en Belgique », média .be/.ch/.ca… sans aucun lieu français), est
   écarté quel que soit son score ; la raison est gardée
   (`scores_criteres`, critère « hors périmètre »). Un lieu français
   l'emporte toujours, pour ne pas perdre de vrai cas.
3. **Scraping** : les pages des articles retenus (cas possibles) sont
   récupérées en priorité, en alternant les médias ; les articles
   écartés ne sont pas scrapés. Pause aléatoire de 1 à 3 s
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
   partir du résumé ; si plusieurs entrées du même article (flux,
   recherche Google) ont créé chacune un cas, ils sont fusionnés (sauf
   si plusieurs ont été validés ou corrigés à la main : à trancher dans
   le rapport des doublons). Une correction faite à la main n'est
   jamais écrasée.

L'ancien score v1 (barème sur 500) est retiré depuis le schéma v15 ;
les anciens scripts (collecte en CSV, score v1) ne sont plus dans le
dépôt : ils restent consultables dans l'historique git.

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
| seuil, décision | score ≥ seuil -> l'article est retenu (`cas_possible` = 1) et un cas est créé ; sinon il est écarté (0) |
| périmètre | France et articles en français : un article hors périmètre est écarté quel que soit son score |
| cas possible | article retenu par le score (`cas_possible` = 1) : il reçoit un cas à valider |
| cas, brouillon | un cas d'entrave décrit avec la grille (`cas/cas_entrave.py`) ; brouillon = cas créé automatiquement, à valider dans NocoDB |
| grille | champs d'un cas : type d'entrave, motif, conséquence, secteur, structure ciblée, auteurs, communes |
| extraction | remplissage automatique des champs de la grille à partir du texte, avec une confiance H / M / F |
| validation humaine | `cas.cas_avere` (validation du cas dans NocoDB), `cas_flag_reel` (étiquette d'un article pour l'entraînement), `cas_sma` (revue métier d'une page) |
| exécution | une relance du scoring ou un lancement du poller (table `executions`), pour comparer deux calculs |
| URL d'origine, URL nettoyée | `url_origine` = lien exact du flux (lien Google compris) ; `url_norm` = URL sans paramètres de suivi, clé de dédoublonnage |

Schéma de la base, table par table :
`docs/schéma-de-base-de-données-libertés-culturelles.md`.

## Colonnes de décision et de validation

| Où | Colonne | Valeurs |
|---|---|---|
| pre_sources, sources | `score_detection` | 0-100 (dernier score v2) |
| pre_sources, sources | `cas_possible` | 1 = score au seuil, cas créé ; 0 = écartée ; vide = pas scorée |
| pre_sources, sources | `cas_flag_reel` | étiquette humaine pour l'entraînement : 1 = vrai cas, 0 = non |
| cas | `cas_avere` | validation dans NocoDB : vide = à valider, 1 = avéré, 0 = pas un cas |
| cas | `origine` | pre_source, source, url, manuel |

Seuils (`config/parametres.toml`, `[detection]`) : pre_source 60,
source 50. Ce qu'ils font gagner et perdre, et comment les revoir à
chaque réentraînement : `docs/seuils-detection.md`.

## Lancer le poller

| Commande | Effet |
|---|---|
| `polling/poller.py` | boucle continue ; 1er passage à l'échéance (15 min) ou touche « r » |
| `polling/poller.py --immediat` | boucle continue, 1er passage tout de suite |
| `polling/poller.py --once` | un passage (flux + jusqu'à 20 pages), puis arrêt |
| `polling/poller.py --hours N` | arrêt au bout de N heures |
| `polling/poller.py --scrape-en-attente [--limite N] [--media M]` | scraper les pages en attente (meilleurs scores d'abord), puis arrêt |
| `polling/poller.py --urls URL…` / `--urls-fichier F` | analyser des articles précis (cas d'origine « url ») |
| `polling/poller.py --check` | vérifier les flux actifs, puis arrêt |
| `polling/poller.py --couverture` | couverture du polling (jours et tranches lus par média), puis arrêt |
| `polling/poller.py --sans-nlp` | sans scoring, extraction ni création de cas |
| `polling/poller.py --google` | un passage limité aux recherches Google actualités, lues tout de suite (sans attendre leur échéance de 4 h), avec scraping, puis arrêt |
| `polling/poller.py --tous-flux` | lire tous les flux à chaque passage, sans tenir compte de leur fréquence |

Touches pendant la boucle : **g** lire tout de suite les recherches
Google actualités, **r** relancer un passage, **s** scraper à
la demande, **u** saisir des URL, **h** poll sur 24 h, **o** un passage
puis arrêt, **a** arrêt.

Ordre de scraping (toutes les commandes) : 1) les articles
**prioritaires** (cas possibles, à compléter par leur page), 2) les
pages **à re-scraper**, 3) les articles pas encore scorés (score de
détection coupé), en alternant les médias ; les articles écartés ne
sont jamais scrapés. Plafond, partagé par les
trois vagues : 20 pages avec `--once` et la touche « s » (nombre
demandé, 20 par défaut), 30 à chaque passage en boucle, aucun avec
`--scrape-en-attente` sans `--limite`. Les pages au-delà du plafond
restent en attente : en boucle, elles sont scrapées **pendant
l'attente entre deux passages** (lots de 10, arrêt 2 minutes avant le
passage suivant ou dès qu'une touche du menu est pressée), jusqu'à ce
qu'il n'en reste plus.

Pages en échec : une page qui échoue est retentée après les autres ;
après 5 échecs elle est abandonnée et sort de la file (liste dans
`monitoring/etat_poller.json`, clé `pages_en_erreur` : supprimer
une entrée, poller arrêté, pour la retenter). Un lien Google non résolu
est mis en pause 6 h, puis 12 h, 24 h, 48 h (clé `google_non_resolus`).

Fréquence de lecture des flux (`config/poller.toml`, section
`[frequences]`) : minutes minimales entre deux lectures d'un même flux,
par type : `google = 240` (toutes les 4 h), `rss = 0` et `sitemap = 0`
(à chaque passage) ; `[frequences.par_flux]` pour un flux particulier
(`"12" = 60`). Un passage a toujours lieu toutes les 15 minutes (lecture
des flux à échéance, puis scraping) ; l'échéance d'un flux se lit dans
`flux.dernier_passage_utc`, avec une tolérance d'un demi-intervalle de
passage (un flux Google lu à 8 h l'est de nouveau vers 12 h, pas à
12 h 15). `--tous-flux` lit tout à chaque passage.

Presse étrangère (`config/poller.toml`, section `[presse_etrangere]`) :
dans les flux Google actualités, un article dont le média annoncé par
Google (`<source>` de l'item) ou l'URL finale est étranger est ignoré :
ni pre_source, ni score, ni média créé, ni résolution du lien.
`types_flux` (défaut `["google"]`) peut s'étendre aux flux `"rss"` et
`"sitemap"`. Règle, dans l'ordre : domaine déclaré français
(`domaines_france`) gardé ; domaine de média étranger listé écarté ;
suffixe national à deux lettres autre que français (.fr, .re, .nc…) ou
générique (.tv, .fm…) écarté ; les .com, .net, .org… sont gardés, sauf
nom de média étranger affiché par Google (`noms`). Listes :
`config/lexique_perimetre.toml`, section `[presse_etrangere]`. La même
règle écarte au scoring un article déjà en base (périmètre, motif
« presse étrangère », réglage `exclure_presse_etrangere`).
`polling/poller.py --check` signale une recherche Google sans l'édition
France (`hl=fr&gl=FR&ceid=FR:fr`).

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

## Organisation du dossier

Fréquence d'utilisation :
**[courant]** lancé régulièrement ;
**[au besoin]** après une évolution ou pour un réglage ;
**[une fois]** remise à niveau d'une base ancienne, déjà passée sur la
base actuelle (gardé pour une base plus ancienne, relançable sans
risque) ;
**[module]** utilisé par les scripts, ne se lance pas ;
**[à modifier]** réglages et lexiques, modifiables sans toucher au code.

```
lab/data/                                       la base SQLite, commune aux travaux du Lab, non versionnée
lab/29-presse-rss/
├── README.md                                   question, comment lancer, résultats, limites ; référence
├── ruff.toml, .gitignore                       règles Ruff durcies ; exclusions propres au dossier
├── config/                                     [à modifier] (voir « Configuration »)
│   ├── poller.toml                             réglages du poller (réseau, scraping, Google actualités)
│   ├── parametres.toml                         mode de travail, confiances d'extraction, périmètre
│   ├── lexique_score.toml                      mots du score v2 (en changer demande de réentraîner)
│   ├── lexiques_extraction.toml                valeurs des champs du cas, partis, personnes, festivals,
│   │                                           pays, villes étrangères
│   └── lexique_perimetre.toml                  pays, médias étrangers et repères français du périmètre
├── src/                                        le code (racine des imports : from commun import …)
│   ├── polling/                                polling et scraping (une fonctionnalité comme les autres)
│   │   ├── poller.py              [courant]    point d'entrée : flux RSS, sitemaps, Google actualités, puis
│   │   │                                       scraping ; en boucle, --once, --google, --urls, --check…
│   │   ├── boucle.py, passage.py               boucle, menu clavier, rattrapage ; un passage (flux puis scraping)
│   │   ├── base.py, journaux.py                ouverture de la base, état du poller ; journaux CSV et tables
│   │   ├── verification.py                     --check et --couverture
│   │   ├── parametres.py, outils.py            réglages (config/poller.toml) ; HTTP, traces, texte
│   │   ├── reseau.py, clavier.py               surveillance de la connexion ; touches du menu
│   │   ├── flux/                               lecture des flux
│   │   │   ├── lecture.py, google_news.py      RSS / sitemaps / Google ; liens news.google.com
│   │   │   ├── liens_google.py                 liens Google avant scraping (résolution, doublons)
│   │   │   ├── presse_etrangere.py, frequences.py  presse étrangère ignorée ; fréquence par type de flux
│   │   │   └── integration.py                  articles lus -> entrée commune des pre_sources
│   │   └── scraping/                           lecture des pages des articles
│   │   ├── file.py, scraper.py                 choix des pages à scraper ; une page -> entrée commune des sources
│   │   ├── pages.py                            téléchargement et extraction du contenu d'une page
│   │   ├── contenu.py                          corps de l'article seul (sans auteur, articles liés, pied de page)
│   │   └── blocages.py                         médias qui bloquent le scraping
│   ├── ingestion/                 [module]     entrées COMMUNES à tous les parsers (poller et futurs) :
│   │   ├── pre_sources.py                      ajouter_pre_source : dédoublonnage, média, insertion, score
│   │   ├── sources.py                          enregistrer_source : garde-fou qualité, liaison, score
│   │   ├── medias.py                           média d'une URL (domaine, création, nom)
│   │   └── detection.py                        score de détection isolé, traces [CAS POSSIBLE]…
│   ├── scoring/                                détection des cas
│   │   ├── nlp_scoring.py         [au besoin]  rescorer toute la base (nouveau modèle, lexique, règles),
│   │   │                                       --extraction-seule ; aussi appelé par le poller à chaque article
│   │   ├── entrainer_score.py     [au besoin]  réentraîner le score v2 à partir des validations humaines
│   │   ├── modele_score_v2.json   [données]    modèle en service : poids, seuils, historique des versions
│   │   ├── score_detection.py     [module]     score v2 (0-100) : critères, décision, statut
│   │   ├── perimetre.py           [module]     écarte les articles en langue étrangère et les cas à l'étranger
│   │   ├── extraction_grille.py   [module]     remplit les champs du cas (type, motif, commune, auteurs…)
│   │   └── victimes.py            [module]     victimes de l'entrave (structure ciblée du brouillon)
│   ├── rapports/
│   │   ├── rapports_validation.py     [courant]    bilan, revue_cas, priorites, comparaison_scores, scoring_details,
│   │                                           erreurs_media, etat_medias, export_cas, comparaison_extractions,
│   │                                           corrections_manuelles, nouveaux_cas, doublons_probables,
│   │                                           communes_a_verifier
│   │   ├── communes.py                [module]     méthode du rapport communes_a_verifier
│   │   ├── doublons.py                [module]     méthode du rapport doublons_probables (paires de cas
│   │   │                                           qui décrivent sans doute le même événement)
│   │   └── priorites_validation.sql   [courant]    requête des articles à valider en priorité (rapport
│   │                                           priorites, ou DBeaver)
│   ├── data_ref/                               base de données et référentiels
│   │   ├── init_base.py           [une fois]   créer une base vide au dernier schéma
│   │   ├── maj_base.py            [au besoin]  migrer la base au dernier schéma (après un pull qui le change ;
│   │   │                                       refus si le poller tourne, copie de la base avant)
│   │   ├── sauvegarder_base.py    [courant]    copie contrôlée de la base, avec rotation (lancée aussi par
│   │   │                                       le poller une fois par jour)
│   │   ├── import_communes.py     [une fois]   importer le référentiel INSEE des communes (relançable :
│   │   │                                       met à jour sans doublon)
│   │   ├── exporter_referentiel.py    [au besoin]  exporter fournisseurs, flux, orientations, communes en CSV
│   │   ├── importer_referentiel.py    [au besoin]  recharger ces CSV dans une base (vide ou non, sans écraser)
│   │   ├── referentiel.py         [module]     tables et colonnes exportées, règles d'import
│   │   └── orientations.py        [module]     référentiel des orientations politiques
│   ├── fournisseurs/                           sources à surveiller
│   │   ├── ajouter_fournisseur.py     [au besoin]  déclarer un média et ses flux
│   │   └── config_google_news.py  [au besoin]  ajouter des recherches Google actualités
│   ├── diagnostic/
│   │   └── tester_acces_media.py  [au besoin]  tester l'accès à un média (RSS, sitemap, page, Google)
│   │                                           avant de l'ajouter
│   ├── nettoyage/                              remise à niveau de données anciennes
│   │   ├── regrouper_cas_articles.py [au besoin] un seul cas par article, une ligne par article dans
│   │   │                                       un cas (cas créés avant le 08/12/2026)
│   │   ├── normaliser_urls.py     [au besoin]  recalculer les URL nettoyées (à relancer si les règles
│   │   │                                       d'URL de commun/urls.py changent)
│   │   ├── corriger_presources_google.py [au besoin] liens Google : supprimer les pages « Google
│   │   │                                       Actualités » scrapées à tort, remplacer les liens par l'URL de
│   │   │                                       l'article, ranger les articles sous le média de leur domaine
│   │   │                                       (relancer tant que des liens restent non résolus)
│   │   ├── normaliser_dates.py    [une fois]   uniformiser les formats de date
│   │   ├── importer_avis.py       [au besoin]  reporter dans cas_flag_reel (et cas_sma) les avis d'un
│   │   │                                       fichier de relecture du rapport priorites, ou les
│   │   │                                       validations d'un export_cas (base restaurée)
│   │   ├── recuperer_urls_non_articles.py [une fois] retrouver les articles derrière des URL d'images…
│   │   └── purger_urls_non_articles.py [une fois]  …puis supprimer celles qui restent (dans cet ordre)
│   ├── cas/
│   │   └── cas_entrave.py         [module]     grille des cas : valeurs autorisées, contrôle, export
│   └── commun/                                 outils partagés
│   ├── chemins.py                 [module]     emplacement de la base (seul endroit où il est défini),
│   │                                           option --db commune à tous les scripts
│   ├── base.py                    [module]     ouverture de la base (clés étrangères, attente, mode WAL),
│   │                                           reprise sur verrou, verrou d'exécution du poller ; ce qui
│   │                                           dépend du moteur SQL (structure, dates)
│   ├── reglages.py                [module]     lecture des fichiers de config/
│   ├── journal.py                 [module]     journaux (console + monitoring/), progression, séparateurs
│   ├── dates.py                   [module]     dates UTC au format de la base
│   └── urls.py                    [module]     nettoyage d'URL, URL d'article, URL de référence, domaine
├── tests/                         [courant]    tests automatiques (voir « Tests »)
├── docs/                                       schéma de la base, analyse du modèle de données
├── output/                        (créé)       rapports CSV et exports, non versionnés
└── monitoring/                    (créé)       journaux mensuels par opération, non versionnés
```

## Lire le code

Chaque script commence par un en-tête qui dit à quoi il sert, comment
il fonctionne et comment le lancer. Ordre de lecture conseillé :

1. `polling/poller.py` : l'en-tête décrit un passage et le rôle de
   chaque module de `polling/` ; suivre ensuite `main()`, puis
   `polling/boucle.py` (`BouclePolling.executer`) et
   `polling/passage.py` (`passage()` : lecture des flux ->
   `flux.integration.integrer_resultat()` ->
   `ingestion.pre_sources.ajouter_pre_source()`, puis
   `scraping.file.rattraper_scraping()` ->
   `scraping.scraper.scraper_vers_source()` ->
   `ingestion.sources.enregistrer_source()`) ;
2. `ingestion/__init__.py` : les entrées communes, à utiliser par tout
   nouveau parser ;
3. `scoring/nlp_scoring.py` : `scorer_pre_source()` / `scorer_source()`,
   appelées par les entrées communes pour chaque nouvel article ;
4. `scoring/score_detection.py` (critères et décision), puis
   `scoring/perimetre.py` et `scoring/extraction_grille.py` ;
5. `data_ref/init_base.py` : le schéma commenté de la base.

Chaque dossier de code est un paquet Python (fichier `__init__.py`) et
les imports partent de `src/` : `from commun import urls`,
`from scoring import nlp_scoring`, `from polling.flux.lecture import lire_source`.
On lit donc dans l'import d'où vient chaque module. Un script lancé comme
fichier ajoute seulement `src/` au chemin de recherche (trois lignes
commentées en tête de script) ; les tests font de même
(`tests/commun.py`).

## Ajouter une autre source d'articles (parser)

Le poller n'est qu'une entrée parmi d'autres. Un nouveau parser
(lettre d'information, réseau social, import de fichier, API d'un
éditeur…) se range dans son propre paquet de `src/`, lit
ses données, puis écrit par les entrées communes de `ingestion/` :

- `ingestion.pre_sources.ajouter_pre_source(conn, url, titre, résumé, …)`
  pour un article repéré : mêmes règles que le poller (URL non article
  écartée, dédoublonnage sur l'URL nettoyée, média, score de détection,
  cas possible au seuil). Ses articles retenus sont ensuite scrapés par
  le poller, comme ceux des flux ;
- `ingestion.sources.enregistrer_source(conn, url, page, provenance=…)`
  quand le parser a déjà le texte complet (garde-fou qualité, liaison
  avec la pre_source, score).

Le parser valide sa transaction (`conn.commit()`). Exemple dans
`ingestion/__init__.py`.

## Opérations courantes

```
uv run python src/scoring/nlp_scoring.py                     # rescorer tout (historique conservé)
uv run python src/scoring/nlp_scoring.py --extraction-seule  # refaire seulement l'extraction des cas
uv run python src/rapports/rapports_validation.py --rapport bilan               # cas identifiés, statuts, par jour / semaine
uv run python src/rapports/rapports_validation.py --rapport revue_cas           # cas des 21 derniers jours / validation humaine
uv run python src/rapports/rapports_validation.py --rapport priorites           # articles à valider en priorité
uv run python src/rapports/rapports_validation.py --rapport comparaison_scores  # modèle actuel / précédent (après réentraînement)
uv run python src/rapports/rapports_validation.py --rapport corrections_manuelles
uv run python src/rapports/rapports_validation.py --rapport priorites --avec-texte  # articles à valider, avec résumé et texte, pour relecture
uv run python src/nettoyage/importer_avis.py output/priorites_avis.csv               # reporter les avis du fichier relu (simulation)
uv run python src/nettoyage/importer_avis.py output/priorites_avis.csv --appliquer   # ... puis écriture dans cas_flag_reel
uv run python src/nettoyage/importer_avis.py export_article_detail.csv                 # base restaurée : reprendre les validations d'un export_cas (simulation)
uv run python src/rapports/rapports_validation.py --rapport etat_medias         # médias qui marchent bien ou non (flux, pages, cas)
uv run python src/rapports/rapports_validation.py --rapport export_cas          # une ligne par cas : export_article.csv (simple : cas, provenance, doublon possible), export_article_detail.csv (complet), export_article_doublons.csv (paires) ; doublons recalculés d'abord
uv run python src/rapports/rapports_validation.py --rapport doublons_probables  # cas qui décrivent sans doute le même événement ; paires écrites dans la table cas_doublons, avis (NocoDB) conservés
uv run python src/rapports/rapports_validation.py --rapport export_doublons     # table cas_doublons + champs des deux cas (CSV) et dossiers JSON par paire (.jsonl)
uv run python src/rapports/rapports_validation.py --rapport communes_a_verifier # communes douteuses des cas (homonymes, prénoms pris pour un lieu), après chaque rescorage
uv run python src/polling/poller.py --urls https://...        # analyser un article précis
uv run python src/nettoyage/corriger_presources_google.py --reperage   # liens Google à corriger (sans rien modifier)
uv run python src/nettoyage/corriger_presources_google.py              # les corriger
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
(`cas_flag_reel`, `cas_sma`, validation du cas `cas_avere`) :
- cas identifiés : avérés, non avérés (faux positifs), à valider, et
  précision ;
- cas avérés **manqués**, avec la raison (résumé ou page sous le
  seuil, hors périmètre, pas encore scoré), et rappel ;
- les mêmes chiffres par ancienneté (récents / anciens), par niveau de
  détection (résumé du flux seul / page au seuil) et par type de flux
  (RSS, sitemap, Google actualités), avec pour chaque type le nombre
  de cas avérés qu'aucun autre type n'a apportés ;
- les mêmes chiffres par fournisseur du flux (Google, ou le média pour
  son RSS / sitemap) : quels flux apportent des cas, lesquels du bruit ;
- pour chaque article : son parcours (résumé seul, résumé puis page,
  page seule, avec la décision de chaque étape) et les critères qui ont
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

Effet des seuils sur la base existante : rapport `nouveaux_cas`
(fichier `output/nouveaux_cas.csv`), simulation sans écriture qui
applique les seuils au dernier score de chaque article et prévoit ce
que fera le prochain rescorage complet : **nouveau cas**, cas conservé,
cas retiré, cas gardé (validé dans NocoDB, ou corrigé à la main). En
console : les nombres, les nouveaux cas par niveau (résumé / page) et
par type de flux, et la précision estimée sur ceux déjà étiquetés à la
main. `--seuil-pre-source N` / `--seuil-source N` pour essayer d'autres
seuils. À lancer après `maj_base.py` et avant `nlp_scoring.py`.

Articles à valider en priorité pour améliorer le modèle : rapport
`priorites` (fichier `output/priorites.csv`), qui exécute la requête
`rapports/priorites_validation.sql` (aussi utilisable dans DBeaver,
poller arrêté de préférence). Par ordre :
1) pages proches du seuil, 2) résumé et page en désaccord, 3) cas
créés à valider, 4) résumés écartés juste sous le seuil,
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
(`cas_flag_reel`) :
`uv run --with numpy --with scipy python src/scoring/entrainer_score.py --modele output/modele_test.json`,
comparer, et seulement ensuite remplacer `src/scoring/modele_score_v2.json`
(`--cible source` ou `--cible pre_source` pour ne remplacer qu'une partie).

## Configuration

| Fichier | Rôle |
|---|---|
| `config/parametres.toml` | mode de travail, confiances d'extraction retenues, contrôle du périmètre (`[perimetre]` : langues acceptées, exclusion des cas à l'étranger) |
| `config/lexique_perimetre.toml` | pays (« en Belgique », « au Québec »…), médias étrangers et repères français (festivals, lieux, institutions qui gardent un article dans le périmètre) du contrôle du périmètre |
| `config/lexique_score.toml` | mots-clés du score v2 (réapprendre les poids après modification) |
| `config/lexiques_extraction.toml` | lexiques des champs, partis, personnes, festivals, pays, villes étrangères (aussi utilisées par le contrôle du périmètre) |
| `config/poller.toml` | réglages du poller : intervalle entre passages, fréquence par type de flux, réseau, pages scrapées par passage, délais entre pages, blocage des médias, rattrapage, Google actualités, presse étrangère |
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
| `[CAS POSSIBLE] pre_source 1234 score 92 : titre -> cas #57` puis `<- Le Monde [Flux RSS] https://…` | article au seuil : cas créé, page mise en tête du scraping ; flux d'où il vient |
| `[VAGUE 1/3]`, `[VAGUE 3/3]` | scraping : d'abord les cas possibles, puis les articles pas encore scorés |
| `[CAS POSSIBLE] source 88 score 81 (pre_source : 65, retenue) : titre -> cas #58` puis `<- média : URL de la page` | page scrapée au seuil : cas créé ou complété |
| `[ÉCARTÉE] source 89 score 30 (pre_source : 65, retenue) : titre -> cas #58` | page sous le seuil : elle complète quand même le cas de son article |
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
| `[DÉTECTION] pre_sources : 5 cas possible, 420 écartée ; sources scrapées : …` | résumé des décisions du passage |
| `[FRÉQUENCE] 3 flux pas encore à échéance (google : 3, prochain dans 2 h 10 min)` | flux non lus à ce passage (fréquence de leur type) |
| `[PRESSE ÉTRANGÈRE] Google [Google actualités] https://… : 4 article(s) ignoré(s) : domaine étranger rtbf.be ; …` | articles de médias étrangers ignorés à la lecture d'un flux |
| `==================== FIN : passage n°3 ====================` | fin d'un passage, après ses synthèses |

Les pre_sources écartées ne sont pas listées une à une (trop
nombreuses) : elles sont comptées dans la ligne `[DÉTECTION]`.

## Tests

```
uv run python -m unittest discover -s tests -t .     # tous les tests
uv run python -m unittest tests.test_urls            # un seul fichier
```

Bibliothèque standard seule (unittest). Les tests créent leurs bases
dans des dossiers temporaires et ne touchent ni à `data/`, ni à
`output/`, ni à `monitoring/` ; ceux de l'entraînement du score
(numpy, scipy) sont sautés si ces bibliothèques manquent.

Vérification du code : `uvx ruff check .` (corrections sûres :
`uvx ruff check --fix .`). Règles : celles du dépôt Data for Good
(`ruff.toml` de la racine : erreurs réelles, imports, syntaxe), durcies
pour ce dossier par `ruff.toml` (pièges courants, noms ambigus, dates
sans fuseau, `except Exception` à justifier par un commentaire
`# noqa: BLE001 (raison)`, ordre des imports, syntaxe Python 3.12…).
La longueur des lignes n'est pas encore contrôlée.

Avant chaque commit (pre-commit) : installer une fois par poste avec
`uvx pre-commit install` ; ruff (avec correction automatique), conflits
de fusion et fins de ligne sont alors vérifiés à chaque `git commit`.
Sur tout le dépôt : `uvx pre-commit run --all-files`.

Sur GitHub : les tests sont joués à chaque push et pull request
(`.github/workflows/tests.yaml`), ainsi que ruff (`python-lint.yaml`)
quand du Python change ; le lint des workflows YAML (`yaml.yaml`,
règles `.yamllint`) sur les pull requests. Les workflows sont en `.yaml`, commencent par `---` et
épinglent les actions par empreinte de commit.

Éditeur (VS Code / Pylance) : ouvrir le dossier racine du dépôt ; les
imports (`from commun import ...`) sont reconnus grâce au réglage
`extraPaths` (dossier `src/`) de `[tool.pyright]` dans le
`pyproject.toml` de la racine.
Un nouveau dossier de code reçoit un fichier `__init__.py`.

## Mise à jour de ce document

Ce README décrit l'état courant de l'outil : il est mis à jour dans le
même commit que toute évolution qui change une commande, une option,
un réglage, un statut, un rapport, le schéma de la base ou un fichier
(ajout, suppression, changement de rôle : arbre de « Organisation du
dossier ») ; règle aussi inscrite dans `docs/specs.md`.

## Documentation

- `docs/schéma-de-base-de-données-libertés-culturelles.md` : tables et colonnes du schéma actuel
- `docs/analyse-modele-donnees.md` : usage de chaque champ, pistes de nettoyage et de rétention
- `docs/historique-versions.md` : notes de version des principaux scripts
- `docs/seuils-detection.md` : seuil de création des cas, ce qu'il fait gagner et perdre, révision à chaque réentraînement
- `docs/revue-sqlite.md` : revue de l'usage de SQLite (accès simultanés, sécurité, volumétrie, angles morts, solutions)
- `docs/pistes-google-news-et-medias.md` : pistes pour Google actualités (blocages, doublons) et les médias qui bloquent le scraping (à traiter)
