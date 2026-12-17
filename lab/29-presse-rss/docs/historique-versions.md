# Historique des versions des scripts

Notes de version reprises des en-têtes des scripts, pour garder la trace des choix faits au fil du prototype. Les en-têtes ne décrivent plus que le fonctionnement actuel ; le suivi daté est dans `docs/progress.md`.

## Dates : audience, lieu long, événement reporté (13/12/2026)

extraction_grille v1.11 : « l'audience devant le tribunal… est prévue le »
reconnue comme date de procès ; jusqu'à 8 mots (5 avant) entre « prévu »
et la date, dans la même phrase ; « devait se tenir du 28 avril au 2 mai
avant d'être reporté » : année passée, et non la suivante.

## Dates de procès, date proposée par groupe (13/12/2026)

extraction_grille v1.10 : la date d'un procès à venir (« sera jugé
le… ») n'est plus prise pour date_cas. rapports_validation v2.23 :
colonne date_groupe_proposee (export_article.csv et
export_article_detail.csv), date commune proposée aux cas d'un même
groupe, sans modifier date_cas ; groupe_doublon ajouté à l'export simple.

## Doublons : groupes par lien moyen (13/12/2026)

doublons v2.0 : les groupes ne sont plus formés de proche en proche par
les paires d'au moins 70, mais par lien moyen (score moyen d'au moins 40
entre tous les cas). Jamais réunis : dates à plus de 180 jours, décisions
de collectivités de niveau différent (commune, département, région),
paire jugée « différent ». Écart de dates : le plus petit entre dates de
référence et premières publications. rapports_validation v2.22 : fichiers
du rapport export_cas renommés export_article.csv,
export_article_detail.csv, export_article_doublons.csv ; les paires
d'anciens calculs sans avis ne sont plus exportées.

## Pages lues vides (08/12/2026)

poller v0.17.3 : contenu.py ne prend plus <html>, <body>, <main> ni les
classes de page (WordPress, sidebar) pour des blocs annexes ; pages.py
cherche les conteneurs courants (Elementor, entry-content, articleBody)
avant <article>, saute les <article> de commentaire, commence la lecture
à la balise du conteneur ; légendes « © » écartées.

## Re-scraping par fichier d'URL (08/12/2026)

poller v0.17.2 : --urls / --urls-fichier dédoublonnent les URL et les
répartissent par site à tour de rôle (repartir_par_site), progression
« [URL n/total] ».

## Scraping : fin d'article, renvois, dates seules (08/12/2026)

poller v0.17.1 : pages.py arrête la lecture au premier paragraphe de fin
d'article (articles voisins, commentaires), écarte « À LIRE - », la date
seule, « Lien interne vers l'article n°… » ; les mots de renvoi (« AFP »,
« partager »…) n'écartent plus qu'un paragraphe court.

## Accès commun à la base, verrous et sauvegarde (07/12/2026)

commun/base.py : ouverture unique de la base (clés étrangères, attente
du verrou, mode WAL), reprise sur « database is locked », verrou
d'exécution. poller v0.17.0 : un seul poller par base, transactions
courtes (un flux, une page), sauvegarde quotidienne. maj_base v3.7 :
refus si le poller tourne, copie de la base avant migration.
data_ref/sauvegarder_base.py v1.0.

## Rangement dans lab/29-presse-rss/ (05/12/2026)

Code dans lab/29-presse-rss/src/, config, tests et docs à côté ; base,
rapports et journaux dans lab/29-presse-rss/ (data/, output/,
monitoring/). commun/chemins.py : anciens emplacements de la base
(data/ et output/ à la racine du dépôt) lus en secours. tox retiré,
pyproject sans dépendance. tester_acces_media.py : urllib au lieu de
requests. Ruff durci (lab/29-presse-rss/ruff.toml) : code mis en
conformité sans changement de comportement.

## Réorganisation : polling/ et ingestion/ (04/12/2026)

poller v0.16.0 : poller_sqlite.py devient polling/poller.py ; collecte/
devient polling/ (flux/, scraping/) ; écritures des pre_sources et des
sources déplacées dans ingestion/ (pre_sources.ajouter_pre_source,
sources.enregistrer_source, medias, detection) ; option --google et
touche g ; fichiers de monitoring etat_poller.json et erreurs_poller.csv
(anciens noms repris au démarrage). scorer_pendant_collecte devient
ingestion.detection.scorer_sans_bloquer ; le réglage
nlp_scoring.activer coupe le scoring au démarrage du poller.

## Presse étrangère et fréquence des flux (04/12/2026)

perimetre.py v1.2 : presse étrangère écartée d'office (presse_etrangere,
motif « presse étrangère »), réglage exclure_presse_etrangere.
poller v0.15.0 : collecte/presse_etrangere.py (articles Google
actualités de médias étrangers ignorés avant et après résolution du
lien), collecte/frequences.py (fréquence par type de flux, option
--tous-flux), --check signale une recherche Google sans édition France.
rapports_validation.py v2.12 : rapport nouveaux_cas (simulation des
seuils sur la base), options --seuil-pre-source / --seuil-source ;
bilan : motif « presse étrangère » compté à part.

## Seuil unique de détection (03/12/2026, schéma v17)

score_detection.py v3.0 : un seuil unique par type de cible, lu dans
config/parametres.toml ([detection] seuil_pre_source = 60,
seuil_source = 50) ; décisions « retenir » / « écarter » (au lieu de
écarter / scraper / promouvoir et écarter / tri humain / confirmer) ;
modes « mise au point » / « production » supprimés.
nlp_scoring.py v4.0 : cas_possible (1 / 0) remplace statut_detection ;
la validation d'un cas se lit dans cas.cas_avere (1 / 0 / vide)
au lieu de cas.statut ; la source d'un article retenu complète son cas
même sous le seuil.
maj_base.py v3.4 / init_base.py v3.2 : schéma v17 (migration des
colonnes, valeurs converties).
entrainer_score.py : précision, rappel et articles retenus au seuil
d'exploitation, tableau par seuil de 5 en 5.
rapports_validation.py v2.11 : bilan, revue_cas, priorites, etat_medias,
export_cas et scoring_details sur cas_possible et cas_avere.
Choix des seuils et procédure de révision : docs/seuils-detection.md.

## polling/poller.py (ex-poller_sqlite.py)

v0.14.0 (03/12/2026) : schéma v17 requis ; traces [CAS POSSIBLE] /
[ÉCARTÉE] ; file de scraping : cas possibles d'abord, articles écartés
jamais scrapés (seuil unique, config/parametres.toml).
v0.13.0 (30/11/2026) : code découpé en paquet collecte/ (un module par
sujet) ; poller_sqlite.py ne garde que le point d'entrée ; boucle et menu
dans collecte/boucle.py (BouclePolling) ; schéma v16 requis (colonne
a_rescraper).
v0.12.0 (29/11/2026) : réglages dans config/poller.toml ; --help et
--version sans trace dans le journal ; precheck renommé verifier_flux.
v0.11.0 (schéma v15) : le lien Google d'un article est gardé dans
url_origine (url_proxy retiré) ; base v15 requise ; détection par le
seul score v2 (nlp_scoring v3.0).

v0.10.6 : la file de scraping avance — pages abandonnées (trop
d'échecs) retirées de la file, pages déjà en échec placées après les
autres, pages ordinaires avant les liens Google résolus, résolutions
Google plafonnées à la taille du lot, lien Google non résolu mis en
pause 6 h puis 12 h, 24 h, 48 h (mémorisé dans l'état du poller).

v0.10.5 : doublon Google avec un cas ou une validation : fusionné dans
la pre_source qui porte déjà l'article (cas, validation, valeurs
automatiques et priorité reportés) au lieu d'être gardé ; gardé, il
restait dans la file et était résolu à chaque lot du rattrapage.

v0.10.4 : lien Google dont l'article est déjà en base (même URL, ou
même flux et même url_page) : doublon supprimé s'il n'a ni cas ni
validation, sinon gardé et lié (plus d'IntegrityError sur la
contrainte UNIQUE (flux_id, url_page), qui suspendait le rattrapage) ;
une erreur sur un article n'arrête plus la file ; l'agrégateur Google
n'est plus évalué comme média bloquant (blocage automatique levé).

v0.10.3 : liens Google actualités — un lien de redirection Google
n'est plus jamais scrapé (on obtenait la page « Google Actualités ») :
il est résolu avant le scraping (pre_source corrigée) ou laissé pour
le passage suivant ; flux dont les liens sont des liens Google (Google
déclaré sous une autre forme d'URL, news.google.fr...) résolus comme
un flux Google ; domaine inconnu d'un résultat Google : fournisseur
créé (nom = domaine, catégorie Autre) au lieu de « Google » ;
sous-domaines reconnus (fr.news.yahoo.com -> yahoo.com). Titre des
pages : og:title / twitter:title lus quel que soit le format, puis
JSON-LD, h1, <title>, et à défaut titre du flux. Débit : 30 pages par
passage en boucle, et rattrapage des pages en attente PENDANT
l'attente entre deux passages (lots de 10, arrêt 2 min avant le
passage suivant ou à la première touche du menu).

v0.10.2 : journal plus lisible — chaque page scrapée annoncée avec son
rang dans le total réel ([SCRAPING 3/20] média : URL), passages
numérotés ([PASSAGE n°k]), synthèse puis séparateur après la lecture
des flux et après le scraping (« ---- fin : … ---- »), séparateur de
fin de passage (« ==== FIN : passage n°k ==== »). La file de scraping
(trois vagues) est construite en entier avant de scraper.

v0.10.1 : contrôle du périmètre (scoring/perimetre.py, appelé par le
score v2) : article dans une autre langue ou cas à l'étranger ->
écarté, trace [HORS PÉRIMÈTRE] avec la raison (sources, et pre_sources
dont le score aurait conduit à un cas ou à un scraping).

v0.10.0 : boucle de rétroaction sur les médias qui bloquent le
scraping (scraping.blocage) : avant chaque scraping, chaque média est
évalué sur ses dernières tentatives (journal_scrapings) ; au-delà du
taux d'échec, fournisseur_source.blocage_anti_bot = « auto : ... »,
ses pages sont reportées (une page d'essai par jour) ; un essai réussi
lève le blocage. Traces [MÉDIA BLOQUÉ], [MÉDIA DÉBLOQUÉ], [ESSAI],
[MÉDIAS BLOQUÉS]. Une valeur saisie à la main n'est jamais modifiée.

v0.9.4 : les traces d'un flux (résumé, avertissement, filtre, erreur)
donnent le média, le TYPE du flux (Flux RSS, Sitemap, Google
actualités) et son URL ; une ligne de détection est suivie du flux
d'origine (pre_source) ou de l'URL de la page (source).

v0.9.3 : traces de détection lisibles (score v2) : une ligne par
pre_source « cas probable » ou « à revoir » / « à scraper », une ligne
par source scrapée (score de la page, score de la pre_source d'origine,
cas créé ou complété), résumé [DÉTECTION] en fin de passage ; l'ancienne
ligne [NLP CAS] (score v1 sur 500) est remplacée.

v0.9.2 : file de scraping par score qui alterne les médias (jamais deux
pages du même média à la suite quand un autre attend) ; écart minimum
entre deux pages d'un même site (scraping.delai_min_meme_site_s, 20 s
par défaut), en plus de la pause aléatoire de 1 à 3 s.

v0.9.1 : traces via commun/journal.py (même fichier
monitoring/poller_AAAA-MM.log), dossier monitoring/ ancré à la racine
du dépôt, progression de la lecture des flux et du scraping.

v0.9.0 (schéma v13) : scraping guidé par le score v2 — les
pre_sources « à écarter » ne sont plus scrapées
(scraping.ignorer_ecartees), les autres le sont des mieux notées aux
moins bien notées (scraping.ordre = "score" ; "roulement" pour
l'ancien ordre), les promues passent en vague 1 (prioritaire) ; en
mode boucle, scraping.pages_par_passage_en_boucle pages à chaque
passage (0 = pas de scraping en boucle) ; texte de l'article lu aussi
dans le JSON-LD (articleBody) quand il est plus complet que les
paragraphes HTML. Base v13 requise (cas.statut, cas.origine).

v0.8.0 (schéma v12) : une ligne executions par lancement (scores et
extractions de champs écrits pendant le passage y sont rattachés) ;
les brouillons de cas des candidats sont remplis par l'extraction
des champs de la grille (nlp_scoring v2.1). Base v12 requise.

v0.7.1 : flux Google actualités avec résolution désactivée
(google_news.activer = False) : url_proxy est quand même renseigné
avec le lien google, pour que ces pre_sources soient repérées et
résolues ensuite par nettoyage/corriger_presources_google.py.

v0.7.0 (schéma v11) : URL nettoyées par les règles communes
(commun/urls.py) — chaque pre_source garde le lien EXACT du flux
(url_origine) et son URL nettoyée (url_norm, indexée, aussi dans
sources) ; dédoublonnage à l'insertion et liaisons pre_source /
source sur url_norm (fin des balayages complets de tables à chaque
scraping) ; identifiants d'article par groupe de presse. La base
doit être au schéma v11 (maj_base.py).

Refactoring SQLite du poller_sources.py v36 (CSV) : même cœur réseau
et mêmes réflexes éprouvés (retries, diagnostic des causes racines,
reprises de flux, surveillance réseau, self-healing du menu), mais
lecture et écriture DIRECTEMENT dans la base SQLite créée par
import_csv_vers_sqlite.py (modèle v3, schéma v2).

CE QUI CHANGE PAR RAPPORT AU v36 :
- les flux viennent de la table `flux` (actif = 1), plus de liste en
  dur dans CONFIG ; pour arrêter un flux : flux.actif = 0 en SQL
- collecte -> table pre_sources (UNIQUE (flux_id, url_page) :
  dédoublonnage par la base, plus de fichier d'état d'articles)
- scraping -> table sources + liaison pre_sources.source_id (jointure
  par URL normalisée ; le même lien se complète au fil de l'eau)
- PAS de NLP, PAS de scoring, PAS de listes en dur (lieux_connus,
  personnes_connues, communes BFM, partis...) : les annotations
  vivront dans les tables extractions / scores, remplies plus tard
  par un moteur dédié et versionné
- stats de flux dans flux : dernier_passage_utc, nb_passages,
  date_premier_passage_utc (fenêtre d'observation RÉELLE : les
  fréquences ne supposent plus un polling continu), nb_items_moyen,
  frequence_publication_items_h calculée sur la durée réellement
  observée
- fichiers de monitoring conservés (compatibles avec le --log de
  l'import : log mensuel poller_AAAA-MM.log, erreurs, journal de
  scraping, journal des exécutions) ; état minimal (file d'erreurs
  de pages) dans monitoring/etat_poller_sqlite.json
- menu clavier identique : r passage, a arrêt, s scraping à la
  demande, h poll 24 h, o un passage puis arrêt, u URLs saisies

## rapports/rapports_validation.py

v2.8 — rapports CSV pour validation
============================================================

rapports_validation v2.10 : rapport « export_cas » — les cas, une ligne
par article, avec la grille, les identifiants de jointure, le média et le
flux d'origine, les scores et les validations.

nettoyage/importer_avis.py v1.0 : report dans cas_flag_reel des avis
d'un fichier de relecture du rapport priorites (simulation par défaut).

commun/chemins.py : base déplacée dans data/ (non versionné),
ajouter_option_db commun à tous les scripts.

v2.9 : rapport « priorites » avec --avec-texte : résumé du flux, début
du texte de la page (--longueur-texte) et colonnes avis / justification
vides, pour faire relire les articles à valider.

v2.8 : rapport « etat_medias » — une ligne par média, qu'il marche
bien ou non (erreurs_media ne montre que les médias en erreur) :
réussite des lectures de flux et des pages, pages complètes ou
coupées, articles collectés et retenus, cas apportés et validés, état
bon / partiel / mauvais / bloqué / sans activité.

v2.5 à v2.7 : revue_cas par niveau, type et fournisseur du flux,
définitions, parcours et critères (voir docs/progress.md).

v2.4 (schéma v15, ancien score v1 retiré) : scoring_details donne le
score actuel et le précédent du score de détection (décision,
critères, modèle), le statut de détection et l'URL d'origine ;
comparaison_scores compare le modèle actuel au modèle précédent.

v2.3 : bilan — médias créés automatiquement (sites trouvés via Google
actualités) pas encore revus, avec articles, articles retenus, pages,
échecs et cas : synthèse et fichier <bilan>_nouveaux_medias.csv.

v2.2 : rapport « priorites » (priorites.csv) — articles à valider en
priorité pour améliorer le modèle ; exécute la requête
rapports/priorites_validation.sql (partagée avec DBeaver).

v2.1 : revue_cas — synthèse aussi séparée entre articles RÉCENTS et
ANCIENS (publiés plus de BILAN_ANCIEN_JOURS jours avant d'être traités :
rattrapage Google actualités), colonne « ancienneté » du fichier.

v2.0 : rapport « revue_cas » (revue_cas.csv) — sur une période récente
(défaut : 21 derniers jours, --depuis / --jusqua), articles traités par
l'outil : cas identifiés croisés avec la validation humaine (avérés,
faux positifs, à valider, précision), cas avérés manqués avec leur
raison (score, hors périmètre, tranche moyenne, page non scrapée,
rappel), et cas saisis à la main : article présent dans la base ou
non, détecté ou manqué.

v1.9 : bilan — cibles écartées hors périmètre (autre langue, cas à
l'étranger ; perimetre.py) par motif, avec celles marquées cas réels
(à vérifier : erreur du contrôle ou marquage à revoir) ; ancienneté
des articles à l'import (publiés plus de BILAN_ANCIEN_JOURS jours
avant d'être importés : rattrapage Google actualités, poller arrêté),
en résumé et en colonne des fichiers par semaine / par jour.

v1.8 : bilan sur tout l'historique ou une période (--depuis, --jusqua),
articles comptés à leur date de publication (--par publication,
défaut ; cas : date de l'événement) ou de traitement (--par import),
jours sans aucun article importé signalés (poller arrêté).

v1.7 (schéma v14) : rapport « bilan » — statuts de détection des
pre_sources et sources avec la part de vrais cas parmi les validées
de chaque statut, « à revoir » restant à valider, nombre de cas
identifiés (statut, origine, niveau) et bilan.csv par semaine.

v1.6 (schéma v12) : rapports « comparaison_extractions » (champs
extraits par deux exécutions, --executions A,B ; défaut : les deux
dernières) et « corrections_manuelles » (valeurs automatiques des cas
corrigées ou confirmées à la main, précision observée par champ).

v1.5 : les scores du second moteur (score_detection, score v2
0-100, calculé en parallèle par nlp_scoring v1.9) ne se mélangent
pas à l'historique « actuel / précédent » (scores v1) : ils ont
leurs propres colonnes en fin de scoring_details (score v2,
décision v2, critères v2). Nouveau rapport « comparaison_scores ».

## nettoyage/corriger_presources_google.py

v1.2 (poller v0.10.3) : trois étapes en plus de la résolution des
liens, dans cet ordre :
  1. pages « Google Actualités » : les SOURCES dont l'URL est un lien
     de redirection Google (scrapées à tort : la page obtenue est
     celle de Google, pas l'article) sont supprimées avec leurs
     scores et extractions ; leurs pre_sources et cas_sources sont
     détachés, la pre_source sera re-scrapée sur l'URL finale par le
     poller une fois son lien résolu ;
  2. résolution des liens (étape historique), aussi pour les domaines
     nationaux news.google.fr... ; fournisseur = celui du domaine,
     créé au besoin (poller.media_pour_url) ;
  3. rattachement : les pre_sources et sources dont l'URL est déjà
     l'URL finale mais qui restent rangées sous le fournisseur
     « Google » sont rattachées au fournisseur de leur domaine (créé
     au besoin : nom = domaine, catégorie Autre).
--reperage compte tout sans rien modifier ni accéder au réseau.

v1.1 (schéma v11) : à la correction, url_norm est recalculée sur
l'URL finale, url_origine garde le lien google (rempli s'il était
vide), la pre-source est rattachée au vrai fournisseur (domaine de
l'URL finale) au lieu de Google ; les doublons sont détectés sur
l'URL nettoyée (url_norm) et non plus sur l'URL brute.

## data_ref/init_base.py (en-tête de la v3.0)

init_base.py v3.0 - création complète d'une base À NEUF (schema v15)

Crée la base avec TOUTES les tables du modèle, directement à la
dernière version du schéma (v15 : ménage — retrait de l'ancien score
v1 (table extractions, colonnes cas_candidat), de pre_sources.url_proxy
(fusionné dans url_origine), de flux.cree_utc,
flux.duree_presence_moyenne_min et fournisseur_source.observations_blocage
(jamais utilisés) ; liens vidés automatiquement à la suppression de la
page ou de l'article visé (ON DELETE SET NULL sur pre_sources.source_id,
cas_sources.source_id et cas_sources.pre_source_id) ; index sur
cas_sources (pre_source_id, source_id), pre_sources(source_id) et
journal_scrapings(media_id) ;
v14 : v13 + pre_sources / sources
score_detection, statut_detection, date_detection_utc (dernier score
v2 et statut lisible) ; v13 : v12 + cas.statut (à valider /
validé / rejeté) et cas.origine (pre_source / source / url / manuel) ;
v12 : v11 + table executions (une ligne
par exécution d'un traitement), extractions_champs (historique des
champs de la grille extraits, par exécution, avec confiance),
cas_champs_auto (dernière valeur automatique de chaque champ d'un
cas : protège les corrections manuelles) et scores.execution_id ;
v11 : v10 + colonnes d'URL url_origine
(pre_sources, lien exact du flux) et url_norm (pre_sources et
sources, URL nettoyée, indexée) ; v10 : v9 + booléens de validation des cas cas_flag_reel / cas_sma / cas_candidat en INTEGER 0/1 (SQLite n'a pas de type BOOLEAN : VRAI = 1, 0 = FAUX, NULL = pas encore tranché) ; v9 : grilles cas élargies — les
CHECK de cas.type_entrave / motif / consequence / secteur et
cas_auteurs.auteur_type acceptent « (à préciser) », valeur
d'attente des brouillons extraits automatiquement par nlp_scoring ;
index communes(nom) pour le référentiel INSEE) et peuple le
référentiel orientations
(17 libellés, familles : Extrême droite / Droite / Centre / Gauche /
Écologiste / Autre). Aucune donnée n'est importée : la base est
vide, prête pour le poller (poller_sqlite.py) ou vos INSERT
manuels (fournisseurs, flux...).

DDL identique à import_csv_vers_sqlite.py v3.0 après application de
maj_base.py v3.1 : les deux fichiers décrivent LE MÊME modèle
(schema_version tracé en base).

  REFUS d'écraser une base existante (sauf --recommencer).

## scoring/nlp_scoring.py

v3.0 (schéma v15) : l'ancien score v1 (moteur_scoring.py, table
extractions, colonne cas_candidat, options --moteur v1 / --decision
v1) est retiré ; la candidature se lit dans statut_detection (cas
probable, cas confirmé). Les victimes viennent de victimes.py.

Versions antérieures : voir docs/progress.md.

## data_ref/maj_base.py

v3.2 (30/11/2026) : migration v16 (sources.a_rescaper -> a_rescraper) ;
la reconstruction v15 copie les colonnes renommées depuis leur ancien nom.
v3.1 (29/11/2026) : migration v15 (ménage), option --compacter.

## data_ref/init_base.py

v3.1 (30/11/2026) : base neuve au schéma v16.

## scoring/entrainer_score.py

v1.2 (29/11/2026) : ancien score de la simulation = dernier score de
détection ; main découpé en étapes (30/11/2026, résultats identiques).
