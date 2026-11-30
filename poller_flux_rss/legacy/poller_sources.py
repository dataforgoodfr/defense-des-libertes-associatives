
# -*- coding: utf-8 -*-
"""
Poller sources paramétrable pour le suivi des libertés culturelles. Version v36.

- Vocabulaire v24 : PRE-SOURCE = flux RSS ou sitemap (type « Flux RSS »
  ou « Sitemap ») ; SOURCE = article web (type « web article ») ;
  le script est renommé poller_sources.py
- Poll tous les X minutes (paramétrable) les pre-sources du CONFIG.
- Sortie 1 : CSV des nouveaux articles (articles_presources.csv)
    [Média, URL pre-source, date heure publication, titre, contenu, URL de la page de détail]
- Sortie 2 : CSV de statistiques par pre-source (stats_presources.csv)
    fréquence de publication par tranche horaire, nb d'articles max dans le flux,
    estimation du temps de présence d'un article dans le flux par tranche horaire.
- Sortie 3 : journal d'erreurs avec cause racine (erreurs_poller_sources.csv)

Parsing direct d'URLs (sans polling RSS) :
- point d'entrée Python : parser_page(url) / parser_urls([url1, url2, ...])
- mode CLI --urls : scrape des pages d'articles données, média déduit du
  domaine (ou forcé avec --media), sortie dans sources_parsees.csv
- les URLs collées avec espaces, guillemets ou sauts de ligne sont
  automatiquement séparées et nettoyées (plus d'erreur "control characters")
- mode CLI --parse-local (v17) : re-extrait localement, sans réseau ni
  scraping, les 4 attributs déjà présents dans un CSV et réécrit les
  colonnes commune(s), acteur(s), action, événement ; --urls URL...
  limite le re-traitement à ces URLs ; un autre CSV peut être donné en
  argument ; v18 : sans fichier explicite, les DEUX CSV de sortie sont
  re-traités (articles_presources.csv, page scrapée si présente
  sinon titre + contenu RSS, puis sources_parsees.csv, contenu de la
  page scrapée), le format est détecté automatiquement ; un filtre qui
  ne matche aucune ligne produit une hint explicite
- mode CLI --score-presources (v24) : score les pre-sources (texte
  RSS = titre + contenu du flux) avec les MÊMES critères de scoring,
  sans réseau ni scraping ; ne remplit QUE les colonnes « score
  pre-source » / « critères pre-source » du CSV des articles, les
  autres colonnes (attributs, score cas, flag cas réel) restent
  intactes ; --urls URL... limite le scoring à ces URLs
- option --sans-nlp (v17) : désactive l'extraction NLP/regexp de ce
  lancement (attributs laissés vides), que le scraping soit web ou local

Extraction d'informations (NLP léger par expressions régulières) :
- 4 attributs extraits du texte (page ou RSS) : commune(s), acteur(s)
  (personne ou groupe), action (annulation, provocation...), événement
  (concert, spectacle...) ; valeurs multiples jointes par "; "
- branchée sur le parsing direct (--urls), le scraping RSS (phase 2)
  et les articles RSS non scrapés (calculés alors sur titre + contenu)
- sorties : nouvelles colonnes dans articles_presources.csv et
  sources_parsees.csv, et fichier pages_presources.csv (pages scrapées
  via les flux/sitemaps uniquement ; articles_presources.csv, qui
  contient flux + page, est conservé)

Détection de cas par score pondéré (v20) :
- critères pondérés de 1 à 20 : action (obligatoire, sinon score 0),
  contexte culture, événement, acteur provocateur, acteur victime,
  commune (détectée par le moteur de lieux) ; un critère matche si
  au moins un de ses motifs regex est trouvé (insensible à la casse)
- score 1-500 = bareme_max * poids des critères matchés / poids
  totaux ; motifs, pondérations et seuil modifiables dans
  CONFIG["scoring_cas"] (listes à enrichir directement)
- v26 : liste noire de mots-clés (CONFIG["scoring_cas"]["liste_noire"],
  ex. « sécurité routière », « stupéfiants ») : chaque motif trouvé
  soustrait malus_liste_noire (150 par défaut) du score ; le motif
  apparaît dans les critères (« liste noire : ... ») pour garder la
  trace de la pénalité dans le CSV
- les sous-données (commune, acteurs, action, événement) ne sont
  extraites qu'au-delà de seuil_extraction (180 par défaut) ; au-delà,
  trace [CAS DÉTECTÉ] dans les logs
- score et critères matchés toujours écrits : nouvelles colonnes
  « score cas » et « critères cas » en fin des deux CSV, avec
  migration automatique des fichiers existants
- --parse-local recalcule aussi les colonnes score et critères
- flag cas réel (v21) : dernière colonne des deux CSV, alimentée
  uniquement à la main (True / False) pour valider les cas détectés ;
  le script ne l'écrit jamais (vide pour les nouvelles lignes) et la
  conserve dans toutes les réécritures (re-parse local, rattrapage)
- séparateur CSV « ; » (v23) : tous les fichiers (output/ et
  monitoring/) sont lus et écrits avec CONFIG["separateur_csv"] ;
  les CSV existants en « , » sont convertis automatiquement au
  lancement (trace [MIGRATION]) ; le« ; »est retiré des textes scrapés,
  les virgules du texte français sont conservées

Robustesse (v02) :
- retries automatiques avec délai progressif
- diagnostic de cause racine : DNS, reset TCP, timeout, SSL, HTTP, anti-bot, XML invalide
- polling parallèle (un flux lent ne bloque pas les autres)
- v09 : toutes les traces sont horodatées [AAAA-MM-JJ HH:MM:SS] ;
  thread de surveillance réseau en parallèle (sonde toutes les 60 s,
  warning [RÉSEAU KO] à chaque perte, [RÉSEAU OK] au rétablissement)
- v13 : chaque trace est aussi écrite dans le fichier de log mensuel
  monitoring/poller_AAAA-MM.log (rotation automatique, sortie
  standard inchangée)
- v18 : chaque lancement est enregistré dans ce même log avec sa ligne
  de commande complète ([OPÉRATION] ...), et une alerte
  [LOG MENSUEL INACCESSIBLE] est émise au lieu d'un échec silencieux
  si le log ne peut pas être écrit (fichier ouvert, disque KO...)
- v13 : réseau KO au moment de lancer un passage -> passage différé
  de 5 min, re-décalé jusqu'au rétablissement ([RÉSEAU KO] passage
  différé, puis lancement dès que la sonde répond)
- v08 : les flux en échec sont re-pollés au sein du passage
  (nb_reprises_par_passage x delai_reprise_s) : une coupe réseau brève
  est rattrapée sans attendre le passage suivant
- sortie propre sur Ctrl+C (état sauvegardé)
- mode --check : vérifie tous les flux avant lancement

Boucle continue (v05) :
- après chaque passage, trace [PROCHAIN PASSAGE] : délai, heure du
  prochain lancement, et arrêt --hours prévu ; affichée même si le
  passage a échoué (panne réseau au-delà des retries, erreur interne)
- v27 : pendant l'attente entre deux passages, touches clavier (sans
  appui sur Entrée) : « r » = relancer le passage immédiatement,
  « a » = arrêt propre (l'état vient d'être sauvegardé) ; écoute
  active uniquement en boucle continue sur un terminal interactif,
  Ctrl+C reste utilisable
- v28 : touche « s » pendant la même attente : scraping à la demande
  des sources non déjà scrapées (statut vide ou « non scrapé » ou
  « en attente », jamais au cache), suivi du traitement NLP complet
  (commune(s), acteur(s), action, événement, score cas) ; nombre de
  sources demandé à l'utilisateur (défaut 20, Entrée pour accepter,
  0 pour annuler), les plus récentes d'abord
- v29 : lancement « en mise en attente » : SANS paramètre (ou
  --mise-en-attente), aucun passage au lancement, la boucle entre
  directement dans la phase d'attente (touches r/a/s actives) ; le
  1er passage part à l'échéance de l'intervalle, ou tout de suite par
  « r » ; --immediat lance le 1er passage tout de suite
  (comportement antérieur) ; --once et les autres modes sont inchangés
- v30 : menu de pause élargi : « h » = poll 24 h (passage immédiat,
  puis boucle poursuivie jusqu'à l'échéance des 24 h, signalée dans
  [PROCHAIN PASSAGE] puis arrêt automatique propre), « o » = un seul
  passage puis arrêt propre, « u » = scraper une liste d'URLs saisies
  au clavier (une par ligne, ligne vide = lancer, 0 = annuler ;
  scraping + NLP + scoring par défaut, comme le mode --urls) ;
  r/a/s inchangés ; plus aucune pause au changement de média pendant
  le scraping (seule reste la pause « avant scrape » par page)
- une erreur inattendue n'arrête plus la boucle : rollback des
  articles non écrits (redétectés au passage suivant) puis reprise
- v06 : les messages de retry indiquent l'URL concernée ; un CSV ou
  l'état impossible à écrire (disque déconnecté, fichier ouvert dans
  Excel) ne fait plus planter le script : message clair, boucle et
  trace du prochain passage maintenues

Scraping différé (v04) :
- en mode continu (--hours / boucle sans --once), seuls les flux RSS et
  sitemaps sont lus : les pages ciblées sont marquées « en attente de
  scraping » dans le CSV
- --scrape-en-attente les rattrape ensuite (cache et file d'erreur de
  l'état réutilisés) et met à jour articles_presources.csv en place
- v14 : renforcement : medias_scrap_integral dans CONFIG["scraping"] =
  liste de médias dont TOUS les nouveaux articles sont scrapés à
  chaque passage (nb_articles_par_media ignoré pour eux)
- v10 : une page déjà scrapée n'est jamais re-scrapée (statut persistant
  dans le fichier d'état, partagé avec le parsing direct --urls)

Sources prioritaires (v32) :
- CONFIG["sources_prioritaires"] : liste de sources à scraper EN PREMIER
  ({date, media, cas, url} ; l'ordre de la liste = ordre de priorité,
  les plus récentes d'abord) ; le scraping commence toujours par elles :
  phase 2 d'un passage --once, --scrape-en-attente, touche « s », ou
  CLI --priorites (elles seules, puis sortie)
- une source au cache etat["pages_scrapees"] (scrapée ou déjà sortie
  avec un statut, ex. « échec extraction ») n'est jamais re-scrapée ;
  les échecs réseau sont retentés jusqu'à max_echecs_avant_abandon
  (compteur etat["prioritaires_echecs"], puis abandon)
- NLP + score cas + date dernier scoring automatiques (même pipeline
  que le scraping normal), sortie dans sources_parsees.csv
- 13 flux RSS des médias des cas ajoutés au polling (vérifiés le
  2026-11-19) ; sans pré-source accessible : Euronews (406 anti-bot),
  ARTCENA (Cloudflare), Parlons Politique (flux désactivé),
  Que Choisir Ensemble (aucun flux)

Usage :
    python poller_sources.py --check         # pré-vérification de toutes les sources
    python poller_sources.py --once          # un seul passage (test)
    python poller_sources.py                 # boucle, mise en attente : 1er passage
                                             # à l'échéance de l'intervalle (r : tout
                                             # de suite)
    python poller_sources.py --mise-en-attente  # idem, explicite
    python poller_sources.py --immediat      # boucle, 1er passage immédiatement
    python poller_sources.py --hours 24      # s'arrête après 24 h
    python poller_sources.py --urls URL1 URL2        # parser directement des pages
    python poller_sources.py --urls URL1 URL2 --media "Le Monde"   # média forcé
    python poller_sources.py --parse-local         # re-extraction locale (attributs)
    python poller_sources.py --parse-local --urls URL1 URL2   # ... sur ces URLs
    python poller_sources.py --score-presources    # scoring du texte RSS uniquement
    python poller_sources.py --urls-fichier urls.txt # URLs depuis un fichier
                                                 # texte
    python poller_sources.py --urls-reference reference_data.py \
                       # URLs des cas depuis ReferenceData.cas
    python poller_sources.py --urls-reference reference_data.py \
                       --cas C1 C3  # seulement ces cas
    python poller_sources.py --scrape-en-attente     # rattraper les pages « en
                                                 # attente » laissées par un
                                                 # polling sans --once
    python poller_sources.py --priorites    # scraper uniquement les sources
                                            # prioritaires de CONFIG, puis
                                            # sortir
    python poller_sources.py --couverture            # couverture réelle des
                                                 # tranches/jours, 1 ligne
                                                 # par média (flux RSS +
                                                 # sitemaps regroupés),
                                                 # conseils

Aucune dépendance externe : bibliothèque standard uniquement.

Répertoires de sortie (v07, noms v10 puis v24) :
- output/ : fichiers métier -> articles_presources.csv (colonnes
  « type pre-source » = Flux RSS ou Sitemap, attributs extraits aussi pour
  les articles non scrapés), sources_parsees.csv (colonne
  « type source » = web article), pages_presources.csv
- monitoring/ : suivi de l'exécution -> erreurs_poller_sources.csv,
  journal_sources.csv, executions_presources.csv (1 ligne par
  pre-source et par passage : date, jour de semaine, heure, type, nb
  articles, statut), couverture_presources.csv (sortie de
  --couverture), stats_presources.csv, etat_poller_sources.json
- v24 : renommages automatiques des fichiers et des entêtes des
  versions précédentes ; les dates de scraping vidées par le bug du
  bloc de réordonnancement v13 rejoué à chaque nouvelle version
  (v20-v23) sont restaurées depuis journal_sources.csv ; 5 motifs
  d'action trop larges retirés (appel, soutien, abandon, manifest,
  organisa) et « instrument » resserré en « instrumentalis » ;
  colonnes « score pre-source » / « critères pre-source » pour le
  nouveau mode --score-presources
- v31 : scoring pre-source AUTOMATIQUE à la collecte : les colonnes
  « score pre-source » / « critères pre-source » sont remplies dès
  la collecte des pre-sources (comme les attributs et le score cas
  sur le texte RSS) ; --score-presources reste utile pour RE-scorer
  (ex. après enrichissement des critères). Nouvelle colonne
  « date dernier scoring (UTC) » dans les CSV articles ET pages :
  date du dernier scoring effectué (collecte RSS, scrape de la page,
  re-parse local ou --score-presources) ; migration automatique des
  CSV existants (colonne ajoutée, vide pour les anciennes lignes)
- v32 : SOURCES PRIORITAIRES : CONFIG["sources_prioritaires"]
  (32 cas du projet DFG, {date, media, cas, url}, ordre de la liste =
  priorité) scrapées EN PREMIER à chaque scraping (phase 2 d'un
  passage, --scrape-en-attente, touche « s », CLI --priorites) ;
  cache et compteur d'échecs dédié (abandon après
  max_echecs_avant_abandon) ; NLP + scoring automatiques comme tout
  scraping, sortie sources_parsees.csv. 13 flux RSS des médias des
  cas ajoutés au polling (vérifiés le 2026-11-19) ; sans pré-source
  accessible : Euronews (406 anti-bot), ARTCENA (Cloudflare),
  Parlons Politique (flux désactivé), Que Choisir Ensemble (aucun
  flux)
- v33 : exclusions de scraping (CONFIG scraping
  exclure_scrap_url_contient) : les URLs contenant un des motifs
  (par défaut « replay-emissions », « /video- » : le sitemap news de
  BFM est rempli à ~40 % de replays d'émissions et de pages vidéo
  sans texte d'article) ne sont plus JAMAIS scrapées : ni ciblées à
  la collecte, ni rattrapées (--scrape-en-attente, touche « s ») ;
  leurs lignes CSV portent le statut « exclu du scraping
  (replay/vidéo) » ; --urls et sources prioritaires non filtrés
- v34 : CSV très grands champs : csv.field_size_limit relevé au
  max de la plateforme au lancement ; sans cela, un champ de plus de
  131072 caractères (ex. colonne « contenu (page) » d'une page très
  longue) plantait la LECTURE des CSV avec « field larger than field
  limit (131072) » (migrer_fichiers, rattrapage, --parse-local,
  --dedup...), jusqu'à empêcher le démarrage
- v35 : critère « événement » enrichi (inputs utilisateur) :
  « liberté de création », « liberté de programmation »,
  « Observatoire de la liberté de création » ajoutés aux motifs du
  scoring ; attribut extrait « événement » aligné (liberté de
  création, liberté de programmation)
- v36 : MENU FIABLE ET TOUJOURS PRÉSENT : (1) l'action de la touche
  « s » est protégée par try/except comme la touche « u » : une
  erreur inattendue pendant le scraping à la demande (lecture CSV,
  disque...) JAMAIS plus ne tue la boucle et le menu (cause des
  « plus la main sur le menu » après un scrape) ; (2) à la fin de
  CHAQUE action interactive (s, u), l'état planifié
  ([PROCHAIN PASSAGE] + arrêt programmé éventuel) ET le menu des
  touches sont RE-TRACÉS : jamais de silence après une action ; (3)
  self-healing : si le thread d'écoute clavier meurt, il est
  relancé automatiquement dans l'attente ; (4) bannière
  [DÉMARRAGE] poller_sources.py v36 en 1re ligne de log pour
  vérifier que le fichier exécuté est à jour (les symptômes replay
  BFM / « field limit » venaient de versions antérieures encore
  exécutées) ; (5) « /podcasts/ » ajouté aux exclusions de scraping
  (pages podcasts sans texte d'article)
- v14 : « date heure (UTC) » renommée « date heure scraping (UTC) » (c'est
  la date du scraping ; migration incluse)
- v13 : sources_parsees.csv (ex-pages_parsees.csv) réordonné (URL,
  titre, sous-titre, contenu en fin de fichier, migration automatique)
- v10 : sitemaps d'actualités pollés comme les flux RSS (retries,
  reprises, monitoring, couverture) ; migration automatique des fichiers
  des versions précédentes au lancement (renommages, colonne « type
  source » ajoutée aux anciens articles = RSS)
"""

import argparse
import csv
import html
import json
import os
import random
import re
import socket
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

# v34 : le module csv de Python limite par défaut un champ à 131072
# caractères ; un très long contenu de page (ou une cellule aberrante
# d'un CSV) plantait le lancement (migrer_fichiers, rattrapage,
# --parse-local...) avec « field larger than field limit (131072) ».
# La limite est relevée au maximum que la plateforme accepte.
try:
    csv.field_size_limit(sys.maxsize)
except OverflowError:
    csv.field_size_limit(2 ** 31 - 1)

# Version du script : vérifiez avec `python rss_poller.py --version` que
# le fichier exécuté est bien à jour (les corrections d'URLs collées et
# d'anti-bot existent à partir de v03 ; le rattrapage de scraping
# --scrape-en-attente et la correction du bug de ligne sur échec de
# scraping à partir de v04 ; la trace [PROCHAIN PASSAGE] et la boucle
# insensible aux erreurs inattendues à partir de v05 ; l'URL dans les
# messages de retry et la robustesse aux écritures impossibles
# (disque indisponible, fichier ouvert) à partir de v06 ; répertoires
# output/ + monitoring/, journal des exécutions par flux et --couverture
# à partir de v07 ; reprises des flux en échec au sein du passage à
# partir de v08 ; traces horodatées et surveillance réseau parallèle à
# partir de v09 ; sitemaps d'actualités pollés comme les flux RSS,
# fichiers renommés *_rss_and_sitemap* (avec migration automatique),
# colonne « type source » (RSS/Sitemap) et statut persistant des pages
# scrapées à partir de v10 ; une ligne unique par média dans
# --couverture, colonnes « Traité RSS » / « Traité Sitemap » et
# colonne « type source » migrée dans le journal des exécutions
# à partir de v11 ; TOUS les URLs des sitemaps sont traités et le
# même article n'est jamais repris d'une source à l'autre (RSS <->
# sitemap, dédoublonnage par URL) à partir de v12 ; report des
# passages tant que le réseau est KO, fichier de log horodaté
# poller_AAAA-MM.log et colonnes longues de pages_parsees.csv
# déplacées en fin à partir de v13 ; paramètre medias_scrap_integral
# (scrap de TOUS les nouveaux articles des médias listés) et colonne
# « date heure scraping (UTC) » explicite dans pages_parsees.csv à
# partir de v14 ; --urls-reference (URLs et médias chargés depuis
# ReferenceData.cas, filtre --cas) à partir de v15 ; nouvelles
# sources vérifiées (TF1 Info, Les Jours, Culturelink, France 3
# régions, Ici, Actu.fr, Mediapart, Le Courrier de la Mayenne)
# à partir de v16 ; re-parse local des articles depuis le CSV
# (--parse-local, combinable avec --urls en filtre) et option
# --sans-nlp pour désactiver l'extraction NLP/regexp
# à partir de v17 ; --parse-local re-traite aussi pages_parsees.csv
# (défaut : les deux CSV, format détecté automatiquement, hint si le
# filtre ne matche rien) et chaque lancement est journalisé dans le log
# mensuel avec sa ligne de commande ([OPÉRATION]), avec alerte
# [LOG MENSUEL INACCESSIBLE] au lieu d'un échec silencieux
# à partir de v18 ; RSS et sitemaps culture des médias du corpus
# de cas ajoutés et vérifiés (France 3 Grand Est / Hauts-de-France /
# AURA général + culture, France 3 PdL culture, stations Ici Mayenne/
# Toulouse/Armorique/Isère/Picardie/Sud Lorraine, rubriques culture-
# loisirs du Bien Public / Est Républicain / Dauphiné, France Info
# musique / arts-expos) à partir de v19 ; détection de cas par score
# pondéré (critères action obligatoire + contexte culture + événement
# + acteur provocateur + acteur victime + commune, poids 1-20, score
# 1-500, seuil d'extraction configurable, colonnes « score cas » /
# « critères cas » avec migration automatique) à partir de v20 ;
# colonne « flag cas réel » (True/False) remplie uniquement à la main
# et jamais écrasée par le script, ajoutée aux deux CSV avec migration
# (à partir de v21) ; critère « groupe politique » ajouté et motifs
# enrichis pour tous les critères (retrait/suspension/sabotage/
# profanation... en action, concert et théâtre en contexte,
# happening en événement, parti/groupuscule/région/département/juge/
# collectivité en provocateur, acteur/actrice en victime)
# à partir de v22 ; séparateur CSV unifié « ; » (CONFIG
# separateur_csv, caractère retiré du texte scrapé) et conversion
# automatique des fichiers existants en « , » (à partir de v23) ;
# vocabulaire pre-source/source (« Flux RSS et Sitemap » ->
# pre-source type « Flux RSS » ou « Sitemap », « Page web » -> source
# type « web article »), renommage des fichiers de sortie et du
# script (poller_sources.py), correctif du bug qui vidait la colonne
# « date heure scraping (UTC) » à chaque nouvelle version (bloc v13
# rejoué : repli sur le nom actuel de colonne), retroplombage des
# dates perdues depuis journal_sources.csv, retrait de 5 motifs
# d'action trop larges (appel, soutien, abandon, manifest, organisa),
# « instrument » resserré en « instrumentalis », et mode
# --score-presources (scoring du texte RSS, colonnes dédiées « score
# pre-source » / « critères pre-source » uniquement) (à partir de
# v24) ; renforcement du dédoublonnage : les URLs déjà présentes
# dans le CSV des articles sont injectées dans l'index anti-doublons
# au démarrage du polling (immunise contre les interruptions avant
# sauvegarde de l'état, sources de doublons quand deux pre-sources
# publient le même article à des jours différents) et mode --dedup
# qui nettoie les doublons existants du CSV (première occurrence
# conservée intacte) (à partir de v25) ; liste noire de mot-clés /
# regexp (CONFIG scoring_cas.liste_noire, ex. « sécurité routière »,
# « stupéfiants ») : chaque motif trouvé soustrait malus_liste_noire
# (150) du score et est tracé dans les critères, motif « culturel »
# ajouté au critère événement, attributs action/événement alignés sur
# les motifs du scoring (intimidation, retrait, sabotage, profanation,
# condamnation, happening, soirée...) (à partir de v26) ; touches
# clavier pendant l'attente entre deux passages : « r » relance le
# passage immédiatement, « a » arrête proprement la boucle (état
# sauvegardé) ; écoute active uniquement en boucle continue sur un
# terminal interactif (à partir de v27) ; touche « s » pendant la même
# attente : scraping à la demande des sources non déjà scrapées (les
# plus récentes d'abord) suivi du traitement NLP complet (attributs
# et score cas), nombre demandé à l'utilisateur (défaut 20)
# (à partir de v28) ; lancement « en mise en attente » : SANS
# paramètre (ou --mise-en-attente), aucun passage au lancement, la
# phase d'attente démarre directement (touches r/a/s actives, 1er
# passage à l'échéance de l'intervalle ou tout de suite par « r ») ;
# --immediat = 1er passage immédiat (comportement antérieur)
# (à partir de v29) ; menu de pause élargi : touche « h » (poll 24 h),
# touche « o » (un seul passage puis arrêt propre), touche « u »
# (scraping d'une liste d'URLs saisies, NLP + scoring inclus) ; plus
# aucune temporisation au changement de média lors du scraping
# (à partir de v30) ; scoring PRE-SOURCE automatique dès la collecte
# (score pre-source / critères pre-source remplis comme le score cas
# RSS, sans attendre --score-presources qui reste utile pour
# re-scorer) et nouvelle colonne « date dernier scoring (UTC) » dans
# les DEUX CSV (articles + sources/pages), mise à jour à chaque
# scoring (collecte, scrape, re-parse local, --score-presources),
# migration automatique des fichiers existants
# (à partir de v31).
VERSION = "v36"

# v18 : ne l'alerter qu'une fois par lancement si le log mensuel
# ne peut pas être écrit
_ECHEC_LOG_MENSUEL = False

import moteur_scoring   # v18 : moteur NLP/scoring extrait de ce fichier
from moteur_scoring import (extraire_infos, evaluer_cas, extraire_cas)



# ===============================================================
# CONFIGURATION
# ===============================================================
CONFIG = {
    # Fréquence de polling en minutes
    "intervalle_minutes": 15,

    # Répertoires de sortie (relatifs au répertoire d'exécution, créés
    # automatiquement au lancement) :
    # - dossier_output : fichiers métier (articles, pages parsées)
    # - dossier_monitoring : suivi de l'exécution du poller (stats,
    #   erreurs, journaux, état) ; les noms ci-dessous sont relocalisés
    #   dans ces dossiers par preparer_dossiers()
    "dossier_output": "output",
    "dossier_monitoring": "monitoring",

    # Fichiers métier (dans dossier_output) — renommés *_rss* ->
    # *_rss_and_sitemap* en v10 (migrer_fichiers() migre les anciens)
    "fichier_csv_articles": "articles_presources.csv",
    "fichier_csv_pages": "sources_parsees.csv",   # parsing direct --urls
    "fichier_csv_pages_rss": "pages_presources.csv",  # pages scrapées

    # Fichiers de suivi / monitoring (dans dossier_monitoring)
    "fichier_csv_stats": "stats_presources.csv",
    "fichier_etat": "etat_poller_sources.json",   # mémoire
    "fichier_erreurs": "erreurs_poller_sources.csv",
    "fichier_journal_scraping": "journal_sources.csv",  # succès + échecs sources
    "fichier_journal_executions": "executions_presources.csv",  # 1 ligne/flux/passage
    "fichier_csv_couverture": "couverture_presources.csv",  # sortie de --couverture


    # Réseau
    "timeout_http": 20,      # délai max par requête (s)
    "retries": 3,            # nb de tentatives par flux et par passage
    "delai_retry_s": 5,      # délai entre tentatives (s)

    # Reprises de flux en échec AU SEIN du même passage (v08) : quand la
    # connexion revient (coupe brève, réseau instable), les flux en échec
    # sont re-pollés sans attendre le passage suivant
    "nb_reprises_par_passage": 2,   # re-lancements du sous-ensemble en échec
    "delai_reprise_s": 30,          # attente (s) avant chaque reprise

    # Surveillance réseau (v09) : thread parallèle qui sonde l'accès
    # internet ; alerte dans les logs à chaque changement d'état
    # (KO = warning avec diagnostic, puis OK au rétablissement)
    "surveillance_reseau": {
        "activer": True,
        "intervalle_s": 60,    # fréquence de la sonde
        "timeout_s": 5,        # délai max par sonde
        # v13 : réseau KO au moment de lancer un passage -> passage
        # différé de delai_report_s, re-décalé autant de fois que
        # nécessaire tant que le réseau n'est pas rétabli
        "delai_report_s": 300,
        "url_sondes": [        # testées dans l'ordre, 1 succès = OK
            "http://connectivitycheck.gstatic.com/generate_204",
            "http://www.msftconnecttest.com/connecttest.txt",
            "https://www.cloudflare.com/cdn-cgi/trace",
        ],
    },

    # Parallélisme : nb de flux interrogés simultanément
    "threads_max": 6,

    # Scraping des pages de détail (mode --once uniquement) :
    # pour les médias listés, scrape les N premiers articles du flux
    # et remplit les colonnes titre/sous-titre/contenu de la page.
    # Scraper les pages de détail des articles : par défaut seuls les
    # nb_articles_par_media premiers nouveaux articles de chaque média
    # de `medias` sont scrapés ; les autres attendent --scrape-en-attente.
    "scraping": {
        "activer": True,
        "nb_articles_par_media": 3,
        "medias": ["Le Monde", "Télérama (culture)", "L'Humanité (culture)",
                   "Le Figaro (culture)", "France Info (culture)",
                   "Le HuffPost (culture)"],
        # v14 : renforcement -> médias (formes normalisées, ex. « Le
        # Monde » pour « Le Monde (sitemap news) ») dont TOUS les
        # nouveaux articles sont scrapés à chaque passage, sans limite
        # nb_articles_par_media ; liste vide = comportement normal
        "medias_scrap_integral": [],
        # Temporisation aléatoire entre deux pages (anti-blocage) :
        # un tirage uniforme dans [min, max] secondes avant chaque scrape
        # non déjà en cache. Court par défaut, à augmenter si blocage.
        # (v30 : plus AUCUNE pause au changement de média, supprimée.)
        "delai_avant_scrape_s_min": 1.0,
        "delai_avant_scrape_s_max": 3.0,
        # Après ce nombre d'échecs, une page est abandonnée (jamais retentée)
        "max_echecs_avant_abandon": 5,
        # v33 : URLs contenant un de ces motifs JAMAIS scrapées (ni
        # ciblées à la collecte, ni rattrapées par --scrape-en-attente
        # ou la touche « s ») : le sitemap news de BFM est rempli à
        # ~40 % de replays d'émissions et de pages vidéo SANS texte
        # d'article -> autant de « échec extraction (contenu trop
        # court) » inutiles ; à enrichir pour d'autres médias
        # v36 : « /podcasts/ » ajouté (pages podcasts BFM : 130-220
        # caractères extraits, aucune valeur pour le corpus)
        "exclure_scrap_url_contient": ["replay-emissions", "/video-",
                                       "/podcasts/"],
    },

    # Extraction d'informations (NLP léger par expressions régulières) :
    # 4 attributs (commune(s), acteur(s), action, événement) extraits du
    # texte des
    # articles, page web comme RSS. Les listes ci-dessous détectent en
    # priorité ; les expressions génériques (métier + Nom, "à + Nom"...)
    # complètent. À enrichir au fil du projet.
    # Séparateur de TOUS les CSV (v23) : « ; » — les fichiers
    # existants en « , » sont convertis automatiquement au
    # lancement (migrer_separateur_csv) ; le caractère est retiré
    # des textes scrapés (retirer_separateur_csv)
    "separateur_csv": ";",

    # v18 : moteur NLP/scoring (CONFIG extraction_infos + scoring_cas)
    # -> moteur_scoring.py (meme moteur que nlp_scoring.py / poller_sqlite v0.6.2)

    "flux": [
        {"média": "Le Monde (Culture)", "url": "https://www.lemonde.fr/culture/rss_full.xml"},
        {"média": "Le Monde (société)", "url": "https://www.lemonde.fr/societe/rss_full.xml"},
        {"média": "Le Monde (politique)", "url": "https://www.lemonde.fr/politique/rss_full.xml"},
        {"média": "France Info (culture)", "url": "https://www.francetvinfo.fr/culture.rss"},
        {"média": "France Info (une)", "url": "https://www.francetvinfo.fr/titres.rss"},
        {"média": "Libération (culture)", "url": "https://www.liberation.fr/arc/outboundfeeds/rss/category/culture/"},
        # v03 : les pages Libération sont protégées par anti-bot JS (DataDome,
        # 403 même avec UA navigateur) ; ce flux capte les tribunes au niveau RSS
        {"média": "Libération (tribunes)", "url": "https://www.liberation.fr/arc/outboundfeeds/rss/category/idees-et-debats/tribunes/"},
        {"média": "Le Figaro (culture)", "url": "https://www.lefigaro.fr/rss/figaro_culture.xml"},
        {"média": "Le Figaro (musique)", "url": "https://www.lefigaro.fr/rss/figaro_musique.xml"},
        {"média": "Télérama (culture)", "url": "https://www.telerama.fr/rss/culture.xml"},
        {"média": "Télérama (une)", "url": "https://www.telerama.fr/rss/une.xml"},
        {"média": "La Croix (culture)", "url": "https://www.la-croix.com/feeds/rss/culture.xml"},
        # v02 : l'ancienne adresse /culture/rss était un flux de commentaires vide
        {"média": "L'Humanité (culture)", "url": "https://www.humanite.fr/sections/culture-et-savoir/feed"},
        {"média": "L'Humanité (une)", "url": "https://www.humanite.fr/rss"},
        {"média": "Le HuffPost", "url": "https://www.huffingtonpost.fr/rss/all_full.xml"},
        {"média": "Le HuffPost (culture)", "url": "https://www.huffingtonpost.fr/culture/rss_headline.xml"},
        {"média": "BFM (culture)", "url": "https://www.bfmtv.com/rss/culture/"},
        {"média": "Ouest France (une)", "url": "https://www.ouest-france.fr/rss/une"},
        {"média": "Le Bien Public", "url": "https://www.bienpublic.com/rss"},
        {"média": "L'Est Républicain", "url": "https://www.estrepublicain.fr/rss"},
        {"média": "Le Dauphiné Libéré", "url": "https://www.ledauphine.com/rss"},
        {"média": "Tsugi", "url": "https://www.tsugi.fr/feed/"},
        {"média": "La Scène", "url": "https://www.lascene.com/rss.xml"},
        {"média": "Place Grenet", "url": "https://www.placegrenet.fr/rss"},
        {"média": "Moselle TV", "url": "https://moselle.tv/feed/"},
        {"média": "Melty", "url": "https://www.melty.fr/rss"},
        {"média": "Splann", "url": "https://splann.org/feed/"},
        {"média": "La Semaine", "url": "https://www.lasemaine.fr/feed/"},
        {"média": "Rue 89 Lyon", "url": "https://www.rue89lyon.fr/feed/"},
        {"média": "Lyon Capitale", "url": "https://www.lyoncapitale.fr/feed/"},
        {"média": "Radio France (France Musique)", "url": "https://www.radiofrance.fr/francemusique/rss"},
        {"média": "France Inter", "url": "https://www.radiofrance.fr/franceinter/rss"},
        # Sources supplémentaires vérifiées (v16, ex-liste de couverture) :
        {"média": "TF1 Info (une)", "url": "https://www.tf1info.fr/feeds/rss-une.xml"},
        {"média": "Les Jours", "url": "https://lesjours.fr/rss.xml"},
        {"média": "Culturelink", "url": "https://www.culturelink.fr/rss.xml"},   # flux vide pour l'instant
        # Flux à paramètres régionaux (remplacer {region} / {ville}) :
        {"média": "France 3 Pays de la Loire",
         "url": "https://france3-regions.franceinfo.fr/pays-de-la-loire/rss"},
        {"média": "Ici (Alsace)",
         "url": "https://www.ici.fr/rss/alsace/a-la-une.xml"},
        {"média": "Actu.fr Rennes", "url": "https://actu.fr/rennes/rss.xml"},
        # Sources des médias du corpus de cas, vérifiées (v19) :
        # France 3 régions des cas (C9 Nancy, C12 Amiens, C16/C33 AURA),
        # flux général + flux culture dédié quand il existe
        {"média": "France 3 Grand Est",
         "url": "https://france3-regions.franceinfo.fr/grand-est/rss"},
        {"média": "France 3 Grand Est (culture)",
         "url": "https://france3-regions.franceinfo.fr/grand-est/culture/rss"},
        {"média": "France 3 Hauts-de-France",
         "url": "https://france3-regions.franceinfo.fr/hauts-de-france/rss"},
        {"média": "France 3 Hauts-de-France (culture)",
         "url": "https://france3-regions.franceinfo.fr/hauts-de-france/culture/rss"},
        {"média": "France 3 Auvergne-Rhône-Alpes",
         "url": "https://france3-regions.franceinfo.fr/auvergne-rhone-alpes/rss"},
        {"média": "France 3 Auvergne-Rhône-Alpes (culture)",
         "url": "https://france3-regions.franceinfo.fr/auvergne-rhone-alpes/culture/rss"},
        {"média": "France 3 Pays de la Loire (culture)",
         "url": "https://france3-regions.franceinfo.fr/pays-de-la-loire/culture/rss"},
        # Ici (ex-France Bleu), stations des cas (C9 C11 C12 C16 C17 C31)
        {"média": "Ici (Mayenne)",
         "url": "https://www.ici.fr/rss/mayenne/a-la-une.xml"},
        {"média": "Ici (Toulouse)",
         "url": "https://www.ici.fr/rss/toulouse/a-la-une.xml"},
        {"média": "Ici (Armorique)",
         "url": "https://www.ici.fr/rss/armorique/a-la-une.xml"},
        {"média": "Ici (Isère)",
         "url": "https://www.ici.fr/rss/isere/a-la-une.xml"},
        {"média": "Ici (Picardie)",
         "url": "https://www.ici.fr/rss/picardie/a-la-une.xml"},
        {"média": "Ici (Sud Lorraine)",
         "url": "https://www.ici.fr/rss/sud-lorraine/a-la-une.xml"},
        # rubriques culture des quotidiens régionaux du corpus (C3 C15 C16 C23)
        {"média": "Le Bien Public (culture-loisirs)",
         "url": "https://www.bienpublic.com/culture-loisirs/rss"},
        {"média": "L'Est Républicain (culture-loisirs)",
         "url": "https://www.estrepublicain.fr/culture-loisirs/rss"},
        {"média": "Le Dauphiné Libéré (culture-loisirs)",
         "url": "https://www.ledauphine.com/culture-loisirs/rss"},
        # sous-rubriques culture de France Info (C1 C2 : concerts annulés)
        {"média": "France Info (musique)",
         "url": "https://www.franceinfo.fr/culture/musique.rss"},
        {"média": "France Info (arts-expos)",
         "url": "https://www.franceinfo.fr/culture/arts-expos.rss"},
        # Bloqués par anti-bot depuis certains réseaux (décommenter si accessible) :
        # {"média": "Reporterre", "url": "https://reporterre.net/feed/"},  # 403
        # {"média": "La Voix du Nord", "url": "https://www.lavoixdunord.fr/rss/une"},   # 403 DataDome
        # {"média": "L'Ardennais", "url": "https://www.lardennais.fr/rss"},            # 403 DataDome
        # {"média": "L'Union", "url": "https://www.lunion.fr/rss"},                    # 403 DataDome
        # v32 : flux RSS des médias des CAS PRIORITAIRES (sources_prioritaires),
        # vérifiés le 2026-11-19 (tous en RSS 2.0 valide) :
        {"média": "Le Parisien", "url": "https://feeds.leparisien.fr/leparisien/rss"},
        {"média": "20 Minutes (une)", "url": "https://www.20minutes.fr/feeds/rss-une.xml"},
        {"média": "20 Minutes (culture)", "url": "https://www.20minutes.fr/feeds/rss-culture.xml"},
        {"média": "Public Sénat", "url": "https://www.publicsenat.fr/rss"},
        {"média": "ActuaLitté", "url": "https://actualitte.com/rss-main.rss"},
        {"média": "La Dépêche du Midi", "url": "https://www.ladepeche.fr/rss.xml"},
        {"média": "Kohen Avocats", "url": "https://kohenavocats.com/feed/"},
        {"média": "LDH", "url": "https://ldh-france.org/feed/"},
        {"média": "Blind Magazine", "url": "https://www.blind-magazine.com/feed/"},
        {"média": "Observatoire de la liberté de création", "url": "https://libertedecreation.fr/feed/"},
        {"média": "Force Ouvrière", "url": "https://www.force-ouvriere.fr/spip.php?page=backend"},
        {"média": "Observatoire des politiques culturelles", "url": "https://observatoire-culture.net/feed/"},
        {"média": "RMC", "url": "https://rmc.bfmtv.com/rss/actualites/people-culture/"},
        # v32 : médias des cas prioritaires SANS pré-source accessible
        # (vérifié le 2026-11-19) : Euronews ( rss/sitemap en 406
        # anti-bot, seul flux /rss est en anglais), ARTCENA (site
        # Drupal derrière Cloudflare, pas de flux), Parlons Politique
        # (WordPress au flux désactivé ; sitemap complet sans dates),
        # Que Choisir Ensemble (aucun flux ni sitemap). Ils restent
        # scrapables via sources_prioritaires.
    ],

    # Sitemaps d'actualités (v10) : pollés à la même fréquence que les
    # flux RSS, dans le même pipeline (retries, reprises, monitoring,
    # coverage). Sitemaps vérifiés le 2026-11-18 (urlset + news:title).
    # Les sites WordPress locaux (Tsugi, La Semaine, Moselle TV,
    # Splann...) n'exposent que des index sans tri par date : couverts
    # par RSS seul. Ouest France : googlenews.xml en 403, idem.
    "sitemaps": [
        {"média": "Le Monde (sitemap news)", "url": "https://www.lemonde.fr/sitemap_news.xml"},
        {"média": "France Info (sitemap news)", "url": "https://www.franceinfo.fr/sitemap_news.xml"},
        {"média": "Libération (sitemap news)", "url": "https://www.liberation.fr/arc/outboundfeeds/sitemap_news.xml?outputType=xml"},
        {"média": "Le Figaro (sitemap news)", "url": "https://www.lefigaro.fr/sitemap_news.xml"},
        {"média": "Télérama (sitemap news)", "url": "https://www.telerama.fr/sitemaps/sitemap_news.php"},
        {"média": "La Croix (sitemap news)", "url": "https://www.la-croix.com/feeds/sitemaps/sitemap_news.xml"},
        {"média": "L'Humanité (sitemap news)", "url": "https://www.humanite.fr/news.xml"},
        {"média": "Le HuffPost (sitemap news)", "url": "https://www.huffingtonpost.fr/sitemaps/news.xml"},
        {"média": "BFM (sitemap news)", "url": "https://www.bfmtv.com/sitemap_news.xml"},
        {"média": "Melty (sitemap news)", "url": "https://www.melty.fr/sitemap-news.xml"},
        {"média": "Lyon Capitale (sitemap news)", "url": "https://www.lyoncapitale.fr/sitemap-news.xml"},
        {"média": "France Inter (sitemap news)", "url": "https://www.radiofrance.fr/franceinter/sitemap-news.xml"},
        {"média": "France Musique (sitemap news)", "url": "https://www.radiofrance.fr/francemusique/sitemap-news.xml"},
        {"média": "Radio France (sitemap news)", "url": "https://www.radiofrance.fr/sitemap-news.xml"},
        # v16 : pas de RSS, mais sitemap d'actus vérifié
        {"média": "Mediapart (sitemap news)",
         "url": "https://www.mediapart.fr/news_sitemap_editor_choice.xml"},
        {"média": "Le Courrier de la Mayenne (sitemap news)",
         "url": "https://www.lecourrierdelamayenne.fr/cron/sitemaps_news.php"},
    ],

    # v32 : SOURCES PRIORITAIRES à scraper (l'ordre de la liste = ordre
    # de priorité, les plus récentes d'abord). Leur scraping est lancé
    # AVANT celui des pages du flux : en phase 2 d'un passage, via
    # --scrape-en-attente, via la touche « s », et en CLI --priorites.
    # Une source déjà au cache etat["pages_scrapees"] n'est jamais
    # re-scrapée ; les échecs (erreurs réseau/serveur) sont retentés
    # jusqu'à max_echecs_avant_abandon, puis abandonnées (compteur
    # etat["prioritaires_echecs"]).
    # Les URLs sans chemin (page d'accueil du média) ne donneront pas
    # d'extraction utile : remplacer par l'URL de l'article réel si
    # vous l'avez ; un avertissement est loggé dans ce cas.
    "sources_prioritaires": [
        {"date": "2026-11-18", "media": "Public Sénat",
         "cas": "Baisse de subvention à Rock en Seine (Kneecap) et remboursement exigé pour le film Le Repli",
         "url": "https://publicsenat.fr"},
        {"date": "2026-11-17", "media": "ActuaLitté",
         "cas": "Recrudescence des arrêtés d'interdiction, menaces sur les artistes et situation en Outre-mer",
         "url": "https://actualitte.com/article/135293/politique-publique/face-a-la-recrudescence-de-la-censure-une-loi-pour-sanctuariser-la-liberte-des-artistes"},
        {"date": "2026-11-16", "media": "Libération",
         "cas": "Retraits de subventions via le contrat d'engagement républicain",
         "url": "https://liberation.fr"},
        {"date": "2026-11-13", "media": "Le Parisien",
         "cas": "Annulation de 14 représentations théâtrales à Paris en marge des manifestations",
         "url": "https://www.leparisien.fr/culture-loisirs/jai-annule-14-representations-apres-un-mois-de-manifestations-des-theatres-a-la-peine-13-11-2026-KEYYDKR2ZZFYDDFOKQF7ZW5RKE.php"},
        {"date": "2026-09-10", "media": "Parlons Politique",
         "cas": "Boycott culturel et interruption du concert de Barbara Butch au Cabaret Frappé de Grenoble",
         "url": "https://www.parlons-politique.fr/analyses-opinions/quand-un-boycott-culturel-annule-un-concert-la-securite-devient-elle-un-choix-politique-pour-les-salles-francaises_26794/"},
        {"date": "2026-09-01", "media": "Que Choisir Ensemble",
         "cas": "Interdiction municipale du spectacle de Dieudonné et Francis Lalanne",
         "url": "https://quechoisirensemble.fr"},
        {"date": "2026-08-25", "media": "Le Parisien",
         "cas": "Demande d'annulation des concerts de Patrick Bruel au Zénith par le maire d'Amiens",
         "url": "https://www.leparisien.fr/culture-loisirs/musique/patrick-bruel-nest-pas-le-bienvenu-a-son-tour-le-maire-damiens-demande-au-chanteur-dannuler-son-concert-25-08-2026-POCHVUK5QNEUVKVDWE6W4GEZ3A.php"},
        {"date": "2026-08-08", "media": "ActuaLitté",
         "cas": "Autocensure et formes invisibles de censure culturelle selon le rapport annuel 2025",
         "url": "https://actualitte.com/article/133210/enquetes/et-si-la-nouvelle-censure-culturelle-etait-celle-qu-on-ne-voit-plus"},
        {"date": "2026-08-03", "media": "Kohen Avocats",
         "cas": "Analyse du délit d'entrave suite à l'interruption du concert de Barbara Butch à Grenoble",
         "url": "https://kohenavocats.com"},
        {"date": "2026-07-20", "media": "ARTCENA",
         "cas": "Bilan annuel recensant 76 atteintes à la liberté de création en France",
         "url": "https://www.artcena.fr/fil-vie-pro/la-liberte-de-creation-de-plus-en-plus-fragilisee"},
        {"date": "2026-07-19", "media": "BFMTV",
         "cas": "Annulation par la mairie RN d'Orange du concert hommage Queen Forever",
         "url": "https://bfmtv.com"},
        {"date": "2026-06-22", "media": "Euronews",
         "cas": "Déprogrammation municipale à Castres de la pièce Passeport d'Alexis Michalik",
         "url": "https://euronews.com"},
        {"date": "2026-06-18", "media": "LDH",
         "cas": "Alerte auprès de l'AMF face aux censures de nouveaux maires après les municipales de 2026",
         "url": "https://ldh-france.org"},
        {"date": "2026-06-16", "media": "Le Monde",
         "cas": "Condamnation ministérielle de l'annulation de la pièce Passeport à Castres",
         "url": "https://lemonde.fr"},
        {"date": "2026-05-05", "media": "Blind Magazine",
         "cas": "Censure, vol et menaces contre les œuvres des photographes Sandra Reinflet, Kamille Lévêque Jégo et Julie Balagué",
         "url": "https://www.blind-magazine.com/fr/stories/quand-les-femmes-photographes-sont-censurees-avec-violence/"},
        {"date": "2026-04-06", "media": "La Dépêche du Midi",
         "cas": "Annulation d'une exposition photo par un maire nouvellement élu",
         "url": "https://ladepeche.fr"},
        {"date": "2026-01-09", "media": "Observatoire de la liberté de création",
         "cas": "Intervention du maire de Cannes contre la projection du film Put Your Soul on Your Hand and Walk",
         "url": "https://libertedecreation.fr"},
        {"date": "2025-12-08", "media": "Observatoire de la liberté de création",
         "cas": "Expulsion de l'autrice de BD italienne Elena Mistrello à Toulouse-Blagnac",
         "url": "https://libertedecreation.fr"},
        {"date": "2025-11-29", "media": "Force Ouvrière",
         "cas": "Coupes budgétaires massives dans la culture par 49 % des collectivités territoriales",
         "url": "https://www.force-ouvriere.fr/collectivites-territoriales-des-budgets-culture-en-chute-libre"},
        {"date": "2025-11-14", "media": "Libération",
         "cas": "Vandalisme et vol d'une photographie de l'exposition de Julie Balagué à Paris",
         "url": "https://www.liberation.fr/culture/photographie/lexposition-de-julie-balague-vandalisee-a-paris-une-nouvelle-atteinte-a-la-liberte-de-creation-20251114_7M4MJEJHVVGTFMMU6GWKHYEB3M/"},
        {"date": "2025-08-14", "media": "Libération",
         "cas": "Projection en plein air du film Barbie empêchée sous la menace à Noisy-le-Sec",
         "url": "https://www.liberation.fr/societe/police-justice/annulation-du-film-barbie-a-noisy-le-sec-le-prefet-de-police-de-paris-saisit-la-justice-une-enquete-est-ouverte-20250814_FMEV3S6HGVBL3LZM6PS3XGOFQ4/"},
        {"date": "2025-07-31", "media": "Le Figaro",
         "cas": "Fragilisation financière des festivals en France face aux coupes budgétaires",
         "url": "https://www.lefigaro.fr/culture/financement-des-festivals-d-importantes-fragilites-en-2024-avant-meme-le-coup-frein-budgetaire-de-2025-20250731"},
        {"date": "2025-05-23", "media": "Le Parisien",
         "cas": "Mobilisation du monde culturel à Paris contre l'asphyxie des coupes budgétaires",
         "url": "https://www.leparisien.fr/paris-75/les-coupes-budgetaires-nous-asphyxient-a-paris-le-monde-de-la-culture-denonce-sa-fragilisation-23-05-2025-WTHOLM3PUVAJDC33Y62RIIKPSU.php"},
        {"date": "2024-12-20", "media": "Observatoire des politiques culturelles",
         "cas": "Baromètre des entraves à la liberté de création et coupes budgétaires (Pays de la Loire, Hérault)",
         "url": "https://observatoire-culture.net"},
        {"date": "2024-11-14", "media": "20 Minutes",
         "cas": "Procès pour cyberharcèlement suite à l'annulation du concert de Bilal Hassani à Metz",
         "url": "https://www.20minutes.fr/justice/4121231-20241114-metz-apres-concert-annule-bilal-hassani-2023-jusqu-six-mois-prison-requis-provocation-haine"},
        {"date": "2024-06-23", "media": "Ouest-France",
         "cas": "Annulation par la mairie de Cesson-Sévigné d'un spectacle animé par une drag-queen",
         "url": "https://ouest-france.fr"},
        {"date": "2023-09-27", "media": "Le Parisien",
         "cas": "Arrachage et dégradation de sept œuvres d'art au musée du Quai Branly à Paris",
         "url": "https://www.leparisien.fr/paris-75/sept-oeuvres-dart-arrachees-au-musee-du-quai-branly-a-paris-un-suspect-interpelle-28-09-2023-XJWQHRWZEBE4JCTUQNYJPR6FVY.php"},
        {"date": "2023-06-23", "media": "Le Parisien",
         "cas": "Demande d'annulation d'une lecture de contes par des drag-queens à la mairie de Lyon 9e",
         "url": "https://www.leparisien.fr/faits-divers/cest-une-prestation-artistique-a-lyon-polemique-autour-dune-lecture-pour-enfants-par-des-drag-queens-23-06-2023-O7YJXFQNVBHMVHY27U3BO2XCPI.php"},
        {"date": "2023-05-17", "media": "RMC / BFMTV",
         "cas": "Lecture de contes drag-queen perturbée par un groupe d'ultra-droite à Saint-Senoux",
         "url": "https://rmc.bfmtv.com/actualites/politique/lecture-drag-queen-perturbee-en-bretagne-la-mairie-denonce-l-extreme-droite_AD-202305170387.html"},
        {"date": "2023-05-07", "media": "Le Parisien",
         "cas": "Vandalisme du tableau Fuck abstraction ! de Miriam Cahn au Palais de Tokyo",
         "url": "https://leparisien.fr"},
        {"date": "2023-04-06", "media": "La Croix",
         "cas": "Annulation sous la pression du concert de Bilal Hassani dans une ancienne église à Metz",
         "url": "https://www.la-croix.com/Culture/Bilal-Hassani-concert-eglise-desacralisee-Metz-annule-pression-2023-04-06-1201262393"},
        {"date": "2023-01-25", "media": "20 Minutes",
         "cas": "Déprogrammation pour le jeune public d'un atelier de lecture par des drag-queens à Toulouse",
         "url": "https://www.20minutes.fr/toulouse/4020454-20230125-toulouse-deprogrammation-atelier-enfant-animee-deux-drag-queens-suscite-critique"},
    ],
}

# v23 : séparateur CSV unique pour toutes les lectures/écritures
SEP_CSV = CONFIG.get("separateur_csv", ";")

# ===============================================================
# OUTILS
# ===============================================================
JOURS_SEMAINE = ["lundi", "mardi", "mercredi", "jeudi", "vendredi",
                "samedi", "dimanche"]


def preparer_dossiers():
    """Crée output/ et monitoring/ et relocalise les fichiers (v07).

    Fichiers métier -> dossier_output ; fichiers de suivi (stats,
    erreurs, journaux, état) -> dossier_monitoring. Idempotent :
    appelée à la fois par main() et parser_urls, elle ne relocalise
    les chemins qu'une seule fois.
    """
    if CONFIG.get("_dossiers_prepares"):
        return
    CONFIG["_dossiers_prepares"] = True
    for base in (CONFIG["dossier_output"], CONFIG["dossier_monitoring"]):
        os.makedirs(base, exist_ok=True)
    for cle in ("fichier_csv_articles", "fichier_csv_pages",
                "fichier_csv_pages_rss"):
        CONFIG[cle] = os.path.join(CONFIG["dossier_output"], CONFIG[cle])
    for cle in ("fichier_csv_stats", "fichier_etat", "fichier_erreurs",
                "fichier_journal_scraping", "fichier_journal_executions",
                "fichier_csv_couverture"):
        CONFIG[cle] = os.path.join(CONFIG["dossier_monitoring"],
                                   CONFIG[cle])
    migrer_separateur_csv()   # v23 : « , » -> « ; » avant toute lecture
    migrer_fichiers()
    migrer_v24()   # v24 : entêtes pre-source/source + backfill dates
    migrer_colonnes_score()   # v20 : colonnes score cas des CSV existants
    migrer_date_scoring()     # v31 : colonne date dernier scoring


# (dossier, ancien nom, nouveau nom) — v10 : *_rss* -> *_rss_and_sitemap* ;
# les fichiers peuvent être à la racine (v03-v06) ou déjà dans
# output/ ou monitoring/ (v07-v09)
MIGRATIONS_FICHIERS = [
    ("dossier_output", "articles_rss.csv", "articles_presources.csv"),
    ("dossier_output", "pages_rss.csv", "pages_presources.csv"),
    ("dossier_output", "articles_rss_and_sitemap.csv", "articles_presources.csv"),
    ("dossier_output", "pages_rss_and_sitemap.csv", "pages_presources.csv"),
    ("dossier_output", "pages_parsees.csv", "sources_parsees.csv"),
    ("dossier_monitoring", "erreurs_poller_rss.csv", "erreurs_poller_sources.csv"),
    ("dossier_monitoring", "erreurs_poller_rss_and_sitemap.csv", "erreurs_poller_sources.csv"),
    ("dossier_monitoring", "stats_flux_rss.csv", "stats_presources.csv"),
    ("dossier_monitoring", "stats_flux_rss_and_sitemap.csv", "stats_presources.csv"),
    ("dossier_monitoring", "etat_poller_rss.json", "etat_poller_sources.json"),
    ("dossier_monitoring", "etat_poller_rss_and_sitemap.json", "etat_poller_sources.json"),
    ("dossier_monitoring", "executions_flux.csv", "executions_presources.csv"),
    ("dossier_monitoring", "couverture_flux.csv", "couverture_presources.csv"),
    ("dossier_monitoring", "scraping_journal.csv", "journal_sources.csv"),
]

# v18 : identifiants de colonnes du journal exécutions utilisés aussi
# par migrer_fichiers pour la migration v11 (colonnes type source/data)


def migrer_separateur_csv():
    """v23 : convertit les CSV existants du séparateur « , » vers « ; ».

    Détection par la ligne d'en-tête : si elle contient un « ; » le
    fichier est déjà au bon format (ignoré) ; sinon lecture en « , »
    et réécriture intégrale en « ; » (écriture atomique .tmp). Toutes
    les sorties CSV du CONFIG sont traitées, y compris monitoring.
    Doit être appelée AVANT toute autre lecture de CSV.
    """
    cles = ("fichier_csv_articles", "fichier_csv_pages",
            "fichier_csv_pages_rss", "fichier_csv_stats",
            "fichier_erreurs", "fichier_journal_scraping",
            "fichier_journal_executions", "fichier_csv_couverture")
    for cle in cles:
        chemin = CONFIG.get(cle)
        if not chemin or not os.path.exists(chemin):
            continue
        try:
            with open(chemin, newline="", encoding="utf-8-sig") as f:
                entete = f.readline()
                if ";" in entete or "," not in entete:
                    continue    # déjà en « ; » (ou format inconnu)
                f.seek(0)
                lignes = list(csv.reader(f, delimiter=","))
        except OSError:
            continue
        if not lignes:
            continue
        try:
            tmp = chemin + ".tmp"
            with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f, delimiter=SEP_CSV)
                w.writerows(lignes)
            os.replace(tmp, chemin)
            log(f"  [MIGRATION] {chemin} : séparateur converti de « , » "
                f"vers « {SEP_CSV} »")
        except OSError as e:
            log(f"  [MIGRATION IMPOSSIBLE] {chemin} : {e}", file=sys.stderr)


def migrer_colonnes_score():
    """v20/v21 : ajoute « score cas », « critères cas » et « flag cas
    réel » en fin de CSV existants.

    Idempotent (rien si la colonne existe déjà), écriture atomique
    (.tmp puis remplacement) ; séparé de migrer_fichiers pour ne pas
    hériter de ses retours anticipés. « flag cas réel » est vide après
    migration : alimenté uniquement à la main (True/False), le script
    ne l'écrit jamais.
    """
    nouvelles = ["score cas", "critères cas", "flag cas réel"]
    for cle in ("fichier_csv_articles", "fichier_csv_pages"):
        chemin = CONFIG.get(cle)
        if not chemin or not os.path.exists(chemin):
            continue
        try:
            with open(chemin, newline="", encoding="utf-8-sig") as f:
                lignes = list(csv.reader(f, delimiter=SEP_CSV))
        except OSError:
            continue
        if not lignes:
            continue
        manquantes = [c for c in nouvelles if c not in lignes[0]]
        if not manquantes:
            continue
        cible = len(lignes[0]) + len(manquantes)
        try:
            tmp = chemin + ".tmp"
            with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f, delimiter=SEP_CSV)
                w.writerow(lignes[0] + manquantes)
                for ligne in lignes[1:]:
                    # lignes plus courtes (versions antérieures) :
                    # complétées à droite, valeurs existantes conservées
                    w.writerow((ligne + [""] * cible)[:cible])
            os.replace(tmp, chemin)
            log(f"  [MIGRATION] colonnes « {' » + « '.join(manquantes)} » "
                f"ajoutée(s) à {chemin}")
        except OSError as e:
            log(f"  [MIGRATION IMPOSSIBLE] {chemin} : {e}", file=sys.stderr)


def migrer_date_scoring():
    """v31 : ajoute « date dernier scoring (UTC) » en fin des CSV
    existants (articles, sources parsees, pages RSS).

    Idempotent (rien si la colonne existe déjà), écriture atomique ;
    la colonne reste VIDE pour les lignes existantes (pas de
    rétro-datage possible), elle est remplie au prochain scoring de
    chaque ligne (collecte, scrape, re-parse local, --score-presources).
    """
    nouvelle = "date dernier scoring (UTC)"
    for cle in ("fichier_csv_articles", "fichier_csv_pages",
                "fichier_csv_pages_rss"):
        chemin = CONFIG.get(cle)
        if not chemin or not os.path.exists(chemin):
            continue
        try:
            with open(chemin, newline="", encoding="utf-8-sig") as f:
                lignes = list(csv.reader(f, delimiter=SEP_CSV))
        except OSError:
            continue
        if not lignes or nouvelle in lignes[0]:
            continue
        cible = len(lignes[0]) + 1
        try:
            tmp = chemin + ".tmp"
            with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f, delimiter=SEP_CSV)
                w.writerow(lignes[0] + [nouvelle])
                for ligne in lignes[1:]:
                    w.writerow((ligne + [""] * cible)[:cible])
            os.replace(tmp, chemin)
            log(f"  [MIGRATION] colonne « {nouvelle} » ajoutée à {chemin}")
        except OSError as e:
            log(f"  [MIGRATION IMPOSSIBLE] {chemin} : {e}", file=sys.stderr)


def migrer_v24():
    """v24 : vocabulaire pre-source / source dans les fichiers existants.

    - articles : entêtes renommés (« type source » -> « type
      pre-source », « URL flux RSS » -> « URL pre-source ») et lignes
      réécrites dans l'ordre complet d'ENTETES_ARTICLES (colonnes
      manquantes vides) ; valeurs « RSS » -> « Flux RSS ».
    - journal des exécutions : « URL flux » -> « URL pre-source »,
      « type source » -> « type pre-source », valeurs RSS converties.
    - journal de scraping : « URL page » -> « URL source ».
    - sources (pages_parsees + pages_presources) : colonne « type
      source » = « web article » insérée en tête ; dates de scraping
      vides retroplées depuis le journal de scraping (URL -> date
      la plus récente) : répare les dates vidées par le bug du bloc
      v13 rejoué (v20-v23).
    Idempotent : fichiers déjà au format v24 ignorés. Écriture
    atomique (.tmp + os.replace).
    """
    # ---- 1. CSV des articles : entêtes + ordre canonique 26 colonnes
    chemin = CONFIG["fichier_csv_articles"]
    if os.path.exists(chemin):
        try:
            with open(chemin, newline="", encoding="utf-8-sig") as f:
                lignes = list(csv.reader(f, delimiter=SEP_CSV))
        except OSError:
            lignes = []
        if (lignes and lignes[0]
                and list(lignes[0]) != list(ENTETES_ARTICLES)):
            # alias NOUVEAU -> ANCIEN : pour chaque colonne v24, on
            # cherche sa valeur sous son ancien nom si besoin
            alias = {"type pre-source": "type source",
                     "URL pre-source": "URL flux RSS"}
            vieux = {nom: i for i, nom in enumerate(lignes[0])}
            try:
                tmp = chemin + ".tmp"
                with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
                    w = csv.writer(f, delimiter=SEP_CSV)
                    w.writerow(ENTETES_ARTICLES)
                    for ligne in lignes[1:]:
                        nouvelle = []
                        for c in ENTETES_ARTICLES:
                            clef = alias.get(c, c)
                            if clef not in vieux and c in vieux:
                                clef = c   # fichier déjà renommé v24
                            val = (ligne[vieux[clef]]
                                   if clef in vieux
                                   and vieux[clef] < len(ligne) else "")
                            if c == "type pre-source" and val == "RSS":
                                val = "Flux RSS"
                            nouvelle.append(val)
                        w.writerow(nouvelle)
                os.replace(tmp, chemin)
                log(f"  [MIGRATION v24] entêtes pre-source appliquées à "
                    f"{chemin}")
            except OSError as e:
                log(f"  [MIGRATION IMPOSSIBLE] {chemin} : {e}", file=sys.stderr)

    # ---- 2. journal des exécutions : renommages d'entêtes
    chemin = CONFIG["fichier_journal_executions"]
    if os.path.exists(chemin):
        try:
            with open(chemin, newline="", encoding="utf-8-sig") as f:
                lignes = list(csv.reader(f, delimiter=SEP_CSV))
        except OSError:
            lignes = []
        if (lignes and lignes[0]
                and list(lignes[0]) != list(ENTETES_JOURNAL_EXECUTIONS)):
            alias = {"URL pre-source": "URL flux",
                     "type pre-source": "type source"}
            vieux = {nom: i for i, nom in enumerate(lignes[0])}
            i_type = vieux.get("type source",
                               vieux.get("type pre-source", -1))
            try:
                tmp = chemin + ".tmp"
                with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
                    w = csv.writer(f, delimiter=SEP_CSV)
                    w.writerow(ENTETES_JOURNAL_EXECUTIONS)
                    for ligne in lignes[1:]:
                        nouvelle = []
                        for c in ENTETES_JOURNAL_EXECUTIONS:
                            clef = alias.get(c, c)
                            if clef not in vieux and c in vieux:
                                clef = c   # fichier déjà renommé v24
                            val = (ligne[vieux[clef]]
                                   if clef in vieux
                                   and vieux[clef] < len(ligne) else "")
                            if c == "type pre-source" and val == "RSS":
                                val = "Flux RSS"
                            nouvelle.append(val)
                        w.writerow(nouvelle)
                os.replace(tmp, chemin)
                log(f"  [MIGRATION v24] journal des exécutions renommé "
                    f"(pre-source) : {chemin}")
            except OSError as e:
                log(f"  [MIGRATION IMPOSSIBLE] {chemin} : {e}", file=sys.stderr)

    # ---- 3. journal de scraping : « URL page » -> « URL source »
    chemin = CONFIG["fichier_journal_scraping"]
    if os.path.exists(chemin):
        try:
            with open(chemin, newline="", encoding="utf-8-sig") as f:
                lignes = list(csv.reader(f, delimiter=SEP_CSV))
        except OSError:
            lignes = []
        if (lignes and lignes[0]
                and list(lignes[0]) != list(ENTETES_JOURNAL_SCRAPE)):
            vieux = {nom: i for i, nom in enumerate(lignes[0])}
            alias = {"URL source": "URL page"}
            try:
                tmp = chemin + ".tmp"
                with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
                    w = csv.writer(f, delimiter=SEP_CSV)
                    w.writerow(ENTETES_JOURNAL_SCRAPE)
                    for ligne in lignes[1:]:
                        nouvelle = []
                        for c in ENTETES_JOURNAL_SCRAPE:
                            clef = alias.get(c, c)
                            if clef not in vieux and c in vieux:
                                clef = c   # fichier déjà renommé v24
                            nouvelle.append(
                                (ligne[vieux[clef]]
                                 if clef in vieux
                                 and vieux[clef] < len(ligne)
                                 else ""))
                        w.writerow(nouvelle)
                os.replace(tmp, chemin)
                log(f"  [MIGRATION v24] journal de scraping renommé "
                    f"(URL source) : {chemin}")
            except OSError as e:
                log(f"  [MIGRATION IMPOSSIBLE] {chemin} : {e}", file=sys.stderr)

    # ---- 4. fichiers de sources : « type source » = « web article »
    #         + réordonnancement + retroplombage des dates vides
    # dates de scraping connues : URL -> date la plus récente du journal
    dates_journal = {}
    chemin_journal = CONFIG["fichier_journal_scraping"]
    if os.path.exists(chemin_journal):
        try:
            with open(chemin_journal, newline="", encoding="utf-8-sig") as f:
                jl = list(csv.reader(f, delimiter=SEP_CSV))
            jd = {nom: i for i, nom in enumerate(jl[0])} if jl else {}
            i_date = jd.get("date heure (UTC)", -1)
            i_url = jd.get("URL source", jd.get("URL page", -1))
            if i_date >= 0 and i_url >= 0:
                for ligne in jl[1:]:
                    if (i_url < len(ligne) and i_date < len(ligne)
                            and ligne[i_url]):
                        u = ligne[i_url]
                        if u not in dates_journal or ligne[i_date] > dates_journal[u]:
                            dates_journal[u] = ligne[i_date]
        except (OSError, IndexError):
            pass
    for cle in ("fichier_csv_pages", "fichier_csv_pages_rss"):
        chemin = CONFIG.get(cle)
        if not chemin or not os.path.exists(chemin):
            continue
        try:
            with open(chemin, newline="", encoding="utf-8-sig") as f:
                lignes = list(csv.reader(f, delimiter=SEP_CSV))
        except OSError:
            continue
        if not lignes or not lignes[0]:
            continue
        vieux = {nom: i for i, nom in enumerate(lignes[0])}
        i_url_vieux = vieux.get("URL", -1)
        nb_dates = 0
        alias = {"date heure scraping (UTC)": "date heure scraping (UTC)"}
        entete_ok = list(lignes[0]) == list(ENTETES_PAGES)
        nouvelles_lignes = []
        for ligne in lignes[1:]:
            nouvelle = []
            for c in ENTETES_PAGES:
                clef = alias.get(c, c)
                val = (ligne[vieux[clef]]
                       if clef in vieux
                       and vieux[clef] < len(ligne) else "")
                if c == "type source" and not val:
                    val = "web article"
                if (c == "date heure scraping (UTC)" and not val
                        and i_url_vieux >= 0
                        and i_url_vieux < len(ligne)):
                    val = dates_journal.get(ligne[i_url_vieux], "")
                    if val:
                        nb_dates += 1
                nouvelle.append(val)
            nouvelles_lignes.append(nouvelle)
        # rien à faire : en-têtes déjà v24, aucune cellule à remplir
        if (entete_ok and not nb_dates
                and all(l and l[0] for l in nouvelles_lignes)):
            continue
        try:
            tmp = chemin + ".tmp"
            with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f, delimiter=SEP_CSV)
                w.writerow(ENTETES_PAGES)
                w.writerows(nouvelles_lignes)
            os.replace(tmp, chemin)
            if nb_dates:
                log(f"  [MIGRATION v24] {nb_dates} date(s) de scraping "
                    f"restaurée(s) depuis le journal : {chemin}")
            log(f"  [MIGRATION v24] sources migrées (type source = "
                f"web article) : {chemin}")
        except OSError as e:
            log(f"  [MIGRATION IMPOSSIBLE] {chemin} : {e}", file=sys.stderr)


def migrer_fichiers():
    """Migre les fichiers des versions précédentes (v10, v11).

    - fichiers *_rss* existants (racine, output/ ou monitoring/) :
      renommés en *_rss_and_sitemap* ; rien n'est écrasé
    - articles CSV antérieur à v10 : colonne « type source » ajoutée
      en tête (valeur RSS pour toutes les lignes existantes)
    - journal des exécutions antérieur à v10 : colonne « type source »
      insérée après « URL flux » (v11) pour que les nouvelles lignes
      restent alignées ; type des anciennes lignes déduit média/URL
    """
    for cle_dossier, ancien, nouveau in MIGRATIONS_FICHIERS:
        dossier = CONFIG[cle_dossier]
        cible = os.path.join(dossier, nouveau)
        if os.path.exists(cible):
            # v11 : le nouveau fichier existe déjà ; un éventuel
            # ancien (ex. sauvegarde restaurée) reste en place, sans
            # écrasement ni fusion ; avertissement pour l'utilisateur
            for origine in (os.path.join(dossier, ancien), ancien):
                if os.path.exists(origine):
                    log(f"  [MIGRATION IGNORÉE] {cible} existe déjà : "
                        f"{origine} est conservé tel quel (aucune "
                        f"fusion, aucun écrasement)", file=sys.stderr)
                    break
            continue
        for origine in (os.path.join(dossier, ancien), ancien):
            if os.path.exists(origine):
                os.replace(origine, cible)
                log(f"  [MIGRATION] {origine} -> {cible}")
                break
    # colonne « type source » pour un CSV des articles antérieur à v10
    # (les retours anticipés ne doivent pas court-circuiter la
    # migration du journal ci-dessous : on garde le flux séquentiel)
    chemin = CONFIG["fichier_csv_articles"]
    lignes = []
    if os.path.exists(chemin):
        try:
            with open(chemin, newline="", encoding="utf-8-sig") as f:
                lignes = list(csv.reader(f, delimiter=SEP_CSV))
        except OSError:
            pass
    # v24 : garder neutre si le fichier est déjà au format v24
    # (« type pre-source ») ou v10+ (« type source »)
    if (lignes
            and not (lignes[0] and lignes[0][0] in ("type source",
                                                    "type pre-source"))):
        # pas encore migré
        try:
            with open(chemin, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f, delimiter=SEP_CSV)
                w.writerow(["type source"] + lignes[0])
                for ligne in lignes[1:]:
                    w.writerow(["RSS"] + ligne)
            log(f"  [MIGRATION] colonne « type source » ajoutée à {chemin}")
        except OSError as e:
            log(f"  [MIGRATION IMPOSSIBLE] {chemin} : {e}", file=sys.stderr)

    # v13 : pages_parsees.csv réordonné (colonnes longues URL/titre/
    # sous-titre/contenu déplacées en fin) : réécriture de l'existant
    chemin = CONFIG["fichier_csv_pages"]
    if not os.path.exists(chemin):
        return
    try:
        with open(chemin, newline="", encoding="utf-8-sig") as f:
            lignes = list(csv.reader(f, delimiter=SEP_CSV))
    except OSError:
        return
    if (not lignes or not lignes[0]
            or list(lignes[0]) == list(ENTETES_PAGES)):
        return   # déjà au nouvel ordre (ou vide)
    try:
        # v14 : « date heure (UTC) » des anciens fichiers = « date heure
        # scraping (UTC) » (c'est la date du scraping, renommée
        # pour la clarté) ; réordonne via les noms de l'ancien en-tête
        ALIAS_PAGES = {"date heure scraping (UTC)": "date heure (UTC)"}
        vieux = {nom: i for i, nom in enumerate(lignes[0])}
        with open(chemin, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=SEP_CSV)
            w.writerow(ENTETES_PAGES)
            for ligne in lignes[1:]:
                # réordonne chaque ligne selon les noms de son en-tête,
                # cellule vide si la colonne est nouvelle/manquante ;
                # v24 : corrige la colonne date vidée à chaque nouvelle
                # version d'ENTETES_PAGES par le bloc ci-dessus qui se
                # rejouait : l'alias v14 ne doit s'appliquer QUE si la
                # colonne ancienne (« date heure (UTC) ») existe
                # vraiment dans le fichier, sinon on retombe sur le nom
                # v14+ (« date heure scraping (UTC) ») qui, lui, y est
                nouvelle_ligne = []
                for c in ENTETES_PAGES:
                    clef = ALIAS_PAGES.get(c, c)
                    if clef not in vieux:
                        clef = c          # v24 : repli sur le nom actuel
                    nouvelle_ligne.append(
                        ligne[vieux[clef]]
                        if clef in vieux and vieux[clef] < len(ligne)
                        else "")
                w.writerow(nouvelle_ligne)
        log(f"  [MIGRATION] colonnes réordonnées dans {chemin} "
            f"(URL, titre, sous-titre, contenu en fin)")
    except OSError as e:
        log(f"  [MIGRATION IMPOSSIBLE] {chemin} : {e}", file=sys.stderr)
    # v11 : journal des exécutions antérieur à v10 (sans « type
    # source ») : la colonne est insérée après « URL flux », sinon
    # les lignes v10+ (10 colonnes) y seraient décalées ; le type des
    # anciennes lignes est déduit du nom du média ou de l'URL
    chemin = CONFIG["fichier_journal_executions"]
    if not os.path.exists(chemin):
        return
    try:
        with open(chemin, newline="", encoding="utf-8-sig") as f:
            lignes = list(csv.reader(f, delimiter=SEP_CSV))
    except OSError:
        return
    if (not lignes or not lignes[0] or "type source" in lignes[0]
            or "type pre-source" in lignes[0]):
        return   # déjà migré (ou vide), y compris format v24
    i_media = lignes[0].index("Média") if "Média" in lignes[0] else -1
    i_url = lignes[0].index("URL flux") if "URL flux" in lignes[0] else -1
    pos = i_url + 1 if i_url >= 0 else 5
    try:
        with open(chemin, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=SEP_CSV)
            w.writerow(lignes[0][:pos] + ["type source"] + lignes[0][pos:])
            for ligne in lignes[1:]:
                if len(ligne) <= pos:
                    w.writerow(ligne)   # ligne partielle : telle quelle
                    continue
                media = ligne[i_media] if 0 <= i_media < len(ligne) else ""
                url = ligne[i_url] if 0 <= i_url < len(ligne) else ""
                type_src = ("Sitemap" if "sitemap" in media.lower()
                            or "sitemap" in url.lower() else "RSS")
                w.writerow(ligne[:pos] + [type_src] + ligne[pos:])
        log(f"  [MIGRATION] colonne « type source » ajoutée à {chemin} "
            f"(lignes anciennes : type déduit du média/URL)")
    except OSError as e:
        log(f"  [MIGRATION IMPOSSIBLE] {chemin} : {e}", file=sys.stderr)


UA = "Mozilla/5.0 (compatible; RSSpoller-libertes-culturelles/2.0)"


class ErreurFlux(Exception):
    """Erreur de flux avec diagnostic de cause racine."""
    def __init__(self, diagnostic, cause, type_erreur="autre", code_http=None):
        super().__init__(diagnostic)
        self.diagnostic = diagnostic
        self.cause = cause
        self.type_erreur = type_erreur
        self.code_http = code_http


def maintenant():
    return datetime.now(timezone.utc)


def date_scoring():
    """v31 : horodatage UTC « AAAA-MM-JJ HH:MM:SS » du dernier scoring
    (même format que « date heure publication » et « date heure
    scraping (UTC) ») ; à écrire dans la colonne « date dernier
    scoring (UTC) » des CSV à chaque fois qu'un score est calculé."""
    return maintenant().strftime("%Y-%m-%d %H:%M:%S")


def log(*args, **kwargs):
    """Trace horodatée : préfixe [AAAA-MM-JJ HH:MM:SS] heure locale (v09).

    Remplace print : même signature (file=sys.stderr, etc.).
    v13 : chaque trace est aussi recopiée dans le fichier de log
    mensuel poller_AAAA-MM.log (monitoring/), en plus de la sortie
    standard ; fichier inaccessible ne bloque jamais le poller.
    """
    horodatage = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}]"
    print(horodatage, *args, **kwargs)
    global _ECHEC_LOG_MENSUEL
    try:
        dossier = CONFIG.get("dossier_monitoring", "monitoring")
        os.makedirs(dossier, exist_ok=True)
        nom = datetime.now().strftime("poller_%Y-%m.log")
        # file=sys.stderr indique la gravité, pas la destination :
        # la copie fichier va toujours dans le log mensuel
        kw = dict(kwargs)
        kw.pop("file", None)
        with open(os.path.join(dossier, nom), "a", encoding="utf-8") as f:
            print(horodatage, *args, file=f, **kw)
    except Exception as exc:
        # v18 : ne plus échouer en silence ; une seule alerte par
        # lancement (fichier ouvert dans Excel ? disque indisponible ?),
        # la sortie standard reste fiable dans tous les cas
        if not _ECHEC_LOG_MENSUEL:
            _ECHEC_LOG_MENSUEL = True
            print(f"{horodatage} [LOG MENSUEL INACCESSIBLE] les traces "
                  f"ne sont PAS recopiées dans monitoring/poller_AAAA-MM.log "
                  f"(dossier ou fichier verrouillé ? fermé le fichier et "
                  f"relancez) : {type(exc).__name__}: {exc}",
                  file=sys.stderr)


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def diagnostiquer(e):
    """Classe une exception réseau en cause racine compréhensible."""
    if isinstance(e, urllib.error.HTTPError):
        code = e.code
        causes = {
            301: "redirection permanente (suivre la nouvelle URL)",
            302: "redirection temporaire (suivre la nouvelle URL)",
            400: "requête rejetée par le serveur (URL mal formée ?)",
            401: "authentification requise",
            403: "accès refusé (anti-bot / IP bloquée / headers manquants)",
            404: "ressource inexistante à cette adresse (page ou flux)",
            405: "méthode refusée (anti-bot / flux protégé)",
            429: "trop de requêtes (rate-limit : augmenter intervalle_minutes)",
            500: "erreur interne du serveur",
            503: "service indisponible (réessayer plus tard)",
        }
        racine = causes.get(code, "erreur HTTP inattendue")
        return f"HTTP {code} - {racine}", "http", code
    if isinstance(e, urllib.error.URLError):
        raison = e.reason
        if isinstance(raison, socket.gaierror):
            return ("DNS : domaine introuvable (getaddrinfo failed) - "
                    "vérifiez l'URL, la connexion internet ou changez de DNS "
                    "(ex. 8.8.8.8 / 1.1.1.1)"), "dns", None
        if isinstance(raison, (socket.timeout, TimeoutError)):
            return (f"délai dépassé ({CONFIG['timeout_http']} s) - "
                    "serveur lent ou réseau saturé"), "timeout", None
        if isinstance(raison, ConnectionRefusedError):
            return "connexion refusée par le serveur", "refus", None
        if isinstance(raison, ConnectionResetError):
            return ("connexion fermée par l'hôte distant (WinError 10054) - "
                    "coupure réseau temporaire, VPN/pare-feu, ou serveur "
                    "qui coupe les robots : le retry devrait suffire"), "reset", None
        if isinstance(raison, ssl.SSLError):
            msg = str(raison)
            if "UNEXPECTED_EOF" in msg or "EOF occurred" in msg:
                return ("TLS : connexion interrompue pendant la négociation "
                        "(EOF) - coupure réseau transitoire, pare-feu/VPN, "
                        "ou anti-bot au niveau TLS ; pas un problème de "
                        "certificat : réessayez"), "tls", None
            if "CERTIFICATE_VERIFY_FAILED" in msg or "certificate" in msg.lower():
                return (f"certificat SSL invalide/expiré/non reconnu : {raison} "
                        "(horloge système, antivirus MITM ou certificat du site)"),
                "ssl", None
            if "WRONG_VERSION_NUMBER" in msg:
                return ("TLS : version de protocole refusée (proxy ou pare-feu "
                        "qui intercepte la connexion)"), "tls", None
            return f"erreur TLS : {raison}", "tls", None
        return f"erreur réseau : {raison}", "reseau", None
    return f"erreur inattendue : {e}", "autre", None


HEADERS_PAGE = {
    # Certaines pages (Le Monde...) bloquent les UA non-navigateurs
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/124.0 Safari/537.36"),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "fr-FR,fr;q=0.9",
}


def telecharger(url, entetes=None):
    """Télécharge une URL avec retries ; lève ErreurFlux avec cause racine."""
    import gzip as _gzip
    essais = max(1, CONFIG["retries"])
    derniere = None
    for i in range(essais):
        try:
            req = urllib.request.Request(url, headers=entetes or {"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=CONFIG["timeout_http"]) as rep:
                donnees = rep.read()
                if rep.headers.get("Content-Encoding") == "gzip":
                    donnees = _gzip.decompress(donnees)
                return donnees
        except ValueError as e:
            # URL invalide (espaces, caractères de contrôle, format non HTTP) :
            # inutile de réessayer, l'erreur est certaine à chaque tentative
            raise ErreurFlux(f"URL invalide (espaces ou caractères de "
                             f"contrôle ?) : {e}", e, "url", None)
        except Exception as e:
            derniere = e
            racine, _, _ = diagnostiquer(e)
            # 401/403/404/405 : erreurs certaines (anti-bot, page absente),
            # retenter ne changera rien : échec immédiat, sans délai
            if (isinstance(e, urllib.error.HTTPError)
                    and e.code in (401, 403, 404, 405)):
                break
            if i < essais - 1:
                log(f"    retry {i + 1}/{essais - 1} dans "
                      f"{CONFIG['delai_retry_s']} s ({racine}) "
                      f"-> {url}", file=sys.stderr)
                time.sleep(CONFIG["delai_retry_s"])
    racine, type_, code = diagnostiquer(derniere)
    raise ErreurFlux(racine, derniere, type_, code)


_SANS_BALISES = re.compile(r"<[^>]+>")
_WSP = re.compile(r"\s+")


def texte_propre(txt):
    if not txt:
        return ""
    txt = html.unescape(txt)
    txt = _SANS_BALISES.sub(" ", txt)
    return _WSP.sub(" ", txt).strip()


def parser_date(valeur):
    """RSS pubDate ou Atom published/updated -> datetime UTC (ou None)."""
    if not valeur:
        return None
    valeur = valeur.strip()
    try:
        return parsedate_to_datetime(valeur).astimezone(timezone.utc)
    except (TypeError, ValueError):
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ",
                "%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(valeur, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except ValueError:
            continue
    return None


def extraire_entrees(racine):
    """RSS 2.0 ou Atom -> liste de dicts {id, titre, lien, date, contenu}."""
    entrees = []
    # RSS 2.0
    for item in racine.iter("item"):
        titre = item.findtext("title") or ""
        lien = item.findtext("link") or ""
        guid = (item.findtext("guid") or lien or "").strip()
        contenu = item.findtext("description") or ""
        date = parser_date(item.findtext("pubDate"))
        entrees.append({"id": guid, "titre": texte_propre(titre),
                        "lien": lien.strip(), "date": date,
                        "contenu": texte_propre(contenu)})
    # Atom
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for item in (racine.findall(".//a:entry", ns)
                 + racine.findall(".//{http://www.w3.org/2005/Atom}entry")):
        titre = item.findtext("a:title", default="", namespaces=ns)
        contenu = (item.findtext("a:summary", default="", namespaces=ns)
                   or item.findtext("a:content", default="", namespaces=ns))
        lien = ""
        for alt in item.findall("a:link", ns):
            if alt.get("rel") in (None, "alternate"):
                lien = alt.get("href") or ""
                break
        if not lien:
            lien = item.findtext("a:id", default="", namespaces=ns)
        guid = (item.findtext("a:id", default="", namespaces=ns) or lien).strip()
        date = (parser_date(item.findtext("a:published", default=None, namespaces=ns))
                or parser_date(item.findtext("a:updated", default=None, namespaces=ns)))
        entrees.append({"id": guid, "titre": texte_propre(titre),
                        "lien": lien.strip(), "date": date,
                        "contenu": texte_propre(contenu)})
    # dédoublonner par id
    vus, uniques = set(), []
    for e in entrees:
        if e["id"] and e["id"] not in vus:
            vus.add(e["id"])
            uniques.append(e)
    return uniques


def extraire_copyright(racine):
    """Copyright du flux : RSS <copyright>, Dublin Core <dc:rights> ou Atom <rights>."""
    # RSS 2.0 : <copyright> dans <channel>
    canal = racine.find("channel")
    if canal is not None:
        cp = (canal.findtext("copyright") or "").strip()
        if cp:
            return texte_propre(cp)
        # Dublin Core
        dc = canal.findtext("{http://purl.org/dc/elements/1.1/}rights")
        if dc and dc.strip():
            return texte_propre(dc.strip())
    # Atom : <rights> à la racine ou dans un feed/entrée
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for elem in racine.findall(".//a:rights", ns) + racine.findall(
            ".//{http://www.w3.org/2005/Atom}rights"):
        if elem.text and elem.text.strip():
            return texte_propre(elem.text)
    # RSS 2.0 : parfois placé à la racine
    cp = (racine.findtext("copyright") or "").strip()
    return texte_propre(cp) if cp else ""


def lire_flux(flux):
    """Interroge un flux de façon autonome (exécutable dans un thread).

    Retourne un dict :
      {"flux":..., "entrees": [...], "copyright": str,
       "erreur": ErreurFlux|None, "avertissement": str}
    Ne lève jamais : tout échec est dans "erreur".
    """
    media, url = flux["média"], flux["url"]
    resultat = {"flux": flux, "entrees": [], "copyright": "",
                "erreur": None, "avertissement": "", "type": "Flux RSS"}
    try:
        donnees = telecharger(url)
    except ErreurFlux as e:
        resultat["erreur"] = e
        return resultat
    try:
        racine = ET.fromstring(donnees)
    except ET.ParseError as e:
        apercu = donnees[:120].decode("utf-8", errors="replace").replace("\n", " ")
        if "<html" in apercu.lower():
            cause = ("XML invalide : le serveur renvoie une page HTML et non un "
                     "flux (mauvaise URL ou page anti-bot)")
        else:
            cause = f"XML invalide : {e}"
        resultat["erreur"] = ErreurFlux(cause, e, "xml", None)
        resultat["erreur"].apercu = apercu
        return resultat
    entrees = extraire_entrees(racine)
    resultat["copyright"] = extraire_copyright(racine)
    if not entrees:
        resultat["avertissement"] = "flux lu mais aucun article extrait"
    resultat["entrees"] = entrees
    return resultat


def parser_sitemap(donnees):
    """Sitemap d'actualités (urlset) -> liste de dicts comme extraire_entrees.

    Champs lus : loc (id + lien), news:title, lastmod ou
    news:publication_date. Un sitemap index n'est pas suivi : configurez
    directement le sous-sitemap des articles.
    """
    try:
        racine = ET.fromstring(donnees)
    except ET.ParseError as e:
        raise ErreurFlux(f"sitemap XML invalide : {e}", e, "xml", None)
    if racine.tag.split("}")[-1] == "sitemapindex":
        raise ErreurFlux("sitemap index (liste de sous-sitemaps) : "
                         "configurez directement le sous-sitemap des "
                         "articles dans CONFIG", None, "sitemap", None)
    entrees = []
    for u in racine:
        if not u.tag.split("}")[-1] == "url":
            continue
        loc = titre = None
        date = None
        for c in u.iter():
            t = c.tag
            if t.endswith("}loc") or t == "loc":
                loc = (c.text or "").strip()
            elif t.endswith("}lastmod"):
                try:
                    date = datetime.fromisoformat(
                        (c.text or "").strip().replace("Z", "+00:00")
                    ).astimezone(timezone.utc)
                except ValueError:
                    pass
            elif t.endswith("}publication_date"):
                date = date or parser_date((c.text or "").strip())
            elif (t.endswith("}title") and "news" in t.lower()
                  and c.text and c.text.strip()):
                titre = texte_propre(c.text)
        if loc:
            entrees.append({"id": loc, "titre": titre or "", "lien": loc,
                            "date": date, "contenu": ""})
    # dédoublonner par URL (id)
    vus, uniques = set(), []
    for e in entrees:
        if e["id"] and e["id"] not in vus:
            vus.add(e["id"])
            uniques.append(e)
    return uniques


def lire_sitemap(source):
    """Interroge un sitemap de façon autonome ; même contrat que lire_flux.

    Toutes les entrées du sitemap sont traitées (v12 : plus de limite
    à 100), triées de la plus récente à la plus ancienne (d'après
    lastmod ; les sans-date en fin de liste)."""
    media, url = source["média"], source["url"]
    resultat = {"flux": source, "entrees": [], "copyright": "",
                "erreur": None, "avertissement": "", "type": "Sitemap"}
    try:
        donnees = telecharger(url)
    except ErreurFlux as e:
        resultat["erreur"] = e
        return resultat
    try:
        entrees = parser_sitemap(donnees)
    except ErreurFlux as e:
        resultat["erreur"] = e
        return resultat
    if not entrees:
        resultat["avertissement"] = "sitemap lu mais aucune URL extraite"
    # les plus récentes d'abord (les sans-date en fin de liste)
    entrees.sort(key=lambda e: e["date"] or datetime(1970, 1, 1,
                                                     tzinfo=timezone.utc),
                 reverse=True)
    resultat["entrees"] = entrees
    return resultat


def lire_source(source):
    """Dispatch unifié RSS / sitemap (retries et reprises communs)."""
    if source.get("type") == "sitemap" or "sitemap" in source["média"].lower():
        return lire_sitemap(source)
    return lire_flux(source)


# ===============================================================
# SCRAPING DES PAGES DE DÉTAIL
# ===============================================================
# Zone de contenu principal : un petit réglage par média.
# Hors liste : repli générique sur la balise <article>, sinon page entière.
_CONTENEURS = {
    "Le Monde": r'<div[^>]*class="[^"]*article__content',
    "Télérama": r'(articlebody|class="[^"]*article--content|<article\b)',
    "L'Humanité": r'entry-content',
    "Le Figaro": r'class="[^"]*content-main',          # zone de corps d'article
    "France Info": r'<article\b',                       # 1 article principal par page
    "Le HuffPost": r'class="[^"]*article-content',
}

# Phrases signalant une coupure payante dans le texte affiché
_MARQUEURS_PAYWALL = [
    "il vous reste", "réservé aux abonnés", "cet article est réservé",
    "pour lire l'intégralité", "l'intégralité de l'article",
    "profitez de l'offre", "déjà abonné ?",
]

# Paragraphes à ignorer (navigation, incitations, légendes)
_JUNK = re.compile(
    r"(lire aussi|à lire aussi|voir aussi|newsletter|abonnez-vous|"
    r"suivez-nous|partager|publicité|crédit photo|photo :|afp|reuters|"
    r"suivez? .{0,40}grâce à l'application|à découvrir également|"
    r"lisez également|nos articles sur)",
    re.I)

_P_RE = re.compile(r"<p[^>]*>(.*?)</p>", re.S | re.I)


def media_normalise(nom):
    """Nom de média sans suffixe de rubrique : « Télérama (culture) » ->
    « Télérama ». Les libellés des flux diffèrent des clés de _CONTENEURS
    (« Le Monde (Culture) », « France Info (une) »...) : la recherche du
    conteneur doit toujours passer par la forme normalisée, sinon le
    réglage dédié d'un média est silencieusement ignoré."""
    return re.sub(r"\s*\([^)]*\)\s*$", "", (nom or "").strip())


def normaliser_url_article(u):
    """URL d'article canonique, clé de dédoublonnage (v12).

    Le même article peut arriver par RSS et par sitemap, ou par deux
    flux, avec des URLs presque identiques : schéma http/https
    (unifié), hôte en minuscules sans préfixe www, sans slash final
    ni fragment, paramètres de traçage ignorés (utm_*, fbclid,
    gclid...). Retourne "" si l'URL est vide."""
    u = (u or "").strip()
    if not u:
        return ""
    try:
        p = urllib.parse.urlsplit(u)
        chemin = p.path or "/"
        if chemin != "/" and chemin.endswith("/"):
            chemin = chemin.rstrip("/")
        params = [(k, v) for k, v in
                  urllib.parse.parse_qsl(p.query, keep_blank_values=True)
                  if not (k.lower().startswith("utm_")
                          or k.lower() in ("fbclid", "gclid",
                                           "mc_cid", "mc_eid", "ref"))]
        query = urllib.parse.urlencode(params, doseq=True)
        sch = "https" if p.scheme.lower() in ("", "http") else p.scheme.lower()
        # www.lemonde.fr et lemonde.fr : même article pour la dédup
        hote = p.netloc.lower()
        if hote.startswith("www."):
            hote = hote[4:]
        return urllib.parse.urlunsplit((sch, hote, chemin, query, ""))
    except ValueError:
        return u


# Domaine -> média de base, pour déduire le média d'une URL d'article.
# Les domaines absents (média inconnu) utilisent le repli générique.
_DOMAINES_MEDIAS = {
    "lemonde.fr": "Le Monde",
    "telerama.fr": "Télérama",
    "humanite.fr": "L'Humanité",
    "lefigaro.fr": "Le Figaro",
    "francetvinfo.fr": "France Info",
    "franceinfo.fr": "France Info",   # pages d'articles (flux sur francetvinfo.fr)
    "huffingtonpost.fr": "Le HuffPost",
    "la-croix.com": "La Croix",
    "liberation.fr": "Libération",
    "bfmtv.com": "BFM",
    "ouest-france.fr": "Ouest France",
    "bienpublic.com": "Le Bien Public",
    "estrepublicain.fr": "L'Est Républicain",
    "ledauphine.com": "Le Dauphiné Libéré",
    "tsugi.fr": "Tsugi",
    "lascene.com": "La Scène",
    "placegrenet.fr": "Place Grenet",
    "moselle.tv": "Moselle TV",
    "melty.fr": "Melty",
    "splann.org": "Splann",
    "lasemaine.fr": "La Semaine",
    "rue89lyon.fr": "Rue 89 Lyon",
    "lyoncapitale.fr": "Lyon Capitale",
    "radiofrance.fr": "Radio France",
    "marianne.net": "Marianne",
    "mediapart.fr": "Mediapart",
    "tf1info.fr": "TF1 Info",
    "lesjours.fr": "Les Jours",
    "culturelink.fr": "Culturelink",
    "lecourrierdelamayenne.fr": "Le Courrier de la Mayenne",
    "lavoixdunord.fr": "La Voix du Nord",
    "lardennais.fr": "L'Ardennais",
    "lunion.fr": "L'Union",
    "ici.fr": "Ici",
    "actu.fr": "Actu.fr",
    "france3-regions.franceinfo.fr": "France 3 régions",
    "reporterre.net": "Reporterre",
    "metropole.nantes.fr": "Nantes Métropole",
}


def deviner_media(url):
    """Déduit le média d'une URL d'après son domaine ('' si inconnu)."""
    try:
        hote = urllib.parse.urlsplit(url).hostname or ""
    except ValueError:
        return ""
    hote = hote.lower()
    if hote.startswith("www."):
        hote = hote[4:]
    for domaine, media in _DOMAINES_MEDIAS.items():
        if hote == domaine or hote.endswith("." + domaine):
            return media
    return ""


def extraire_titre_page(html_txt):
    m = (re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]*)"',
                   html_txt, re.I)
         or re.search(r'<meta[^>]+content="([^"]*)"[^>]+property="og:title"',
                      html_txt, re.I))
    if not m:
        m = re.search(r"<h1[^>]*>(.*?)</h1>", html_txt, re.S | re.I)
    return texte_propre(m.group(1)) if m else ""


def extraire_sous_titre(html_txt):
    m = re.search(
        r'<meta[^>]+(?:property|name)="(?:og:)?description"[^>]+content="([^"]*)"',
        html_txt, re.I)
    if not m:
        m = re.search(
            r'<meta[^>]+content="([^"]*)"[^>]+(?:property|name)="(?:og:)?description"',
            html_txt, re.I)
    return texte_propre(m.group(1)) if m else ""


def _paywall_jsonld(html_txt):
    """True si le JSON-LD déclare isAccessibleForFree=false."""
    for m in re.finditer(
            r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>',
            html_txt, re.S | re.I):
        try:
            data = json.loads(m.group(1))
        except (ValueError, TypeError):
            continue
        items = data if isinstance(data, list) else [data]
        for it in items:
            if isinstance(it, dict) and it.get("@type") in ("NewsArticle", "Article"):
                if it.get("isAccessibleForFree") is False:
                    return True
    return False


def extraire_contenu_page(html_txt, media):
    """Paragraphes de l'article : complet si accessible, tronqué au paywall."""
    zone = html_txt
    motif = _CONTENEURS.get(media_normalise(media))
    debut = None
    if motif:
        m = re.search(motif, html_txt, re.I)
        if m:
            debut = m.start()
    if debut is None:
        m = re.search(r"<article\b", html_txt, re.I)
        debut = m.start() if m else 0
    zone = html_txt[debut:]

    paragraphes, coupe = [], False
    for p in _P_RE.findall(zone):
        t = texte_propre(p)
        if any(k in t.lower() for k in _MARQUEURS_PAYWALL):
            # paragraphe promo paywall : exclu du contenu, mais on ne
            # s'arrête pas : il reste souvent du texte libre après le
            # bandeau (le contenu payant, lui, n'est pas dans le HTML).
            coupe = True
            continue
        if len(t) >= 40 and not _JUNK.search(t):
            paragraphes.append(t)
    # les retours chariot sont remplacés par des espaces
    return " ".join(paragraphes), coupe


def statut_contenu_page(html_txt, contenu, coupe):
    if _paywall_jsonld(html_txt) or coupe:
        return "coupé (paywall)"
    if not contenu or len(contenu) < 100:
        return "échec extraction (contenu trop court)"
    return "complet"


def url_exclue_scraping(url, scrape_cfg=None):
    """v33 : True si l'URL contient un motif de CONFIG scraping
    exclure_scrap_url_contient (par défaut replays/vidéos BFM : pages
    sans texte d'article, n'extrairaient que « échec extraction
    (contenu trop court) »). Appliqué au ciblage à la collecte et au
    rattrapage ; les URLs passées explicitement (--urls, sources
    prioritaires) ne sont PAS filtrées.
    """
    scrape_cfg = scrape_cfg if scrape_cfg is not None else CONFIG.get("scraping", {})
    return any(motif in (url or "")
               for motif in scrape_cfg.get("exclure_scrap_url_contient", []))


def temporisation_aleatoire(borne_min, borne_max, raison=""):
    """Pause aléatoire courte (politesse / anti-blocage).

    Trace la durée effectivement appliquée pour que les
    ralentissements restent visibles dans la sortie console.
    """
    delai = random.uniform(borne_min, borne_max)
    time.sleep(delai)
    libelle = f" ({raison})" if raison else ""
    log(f"    [TEMPO] pause de {delai:.1f} s{libelle}")
    return delai


def retirer_separateur_csv(txt):
    """Retire le caractère séparateur CSV (« ; », v23) du texte scrapé
    (remplacé par un espace, espaces multiples compactés) ; les
    virgules ne sont plus retirées, le texte français les garde."""
    if not txt:
        return txt
    sep = CONFIG.get("separateur_csv", ";")
    txt = re.sub(re.escape(sep) + r"\s*", " ", txt)
    return _WSP.sub(" ", txt).strip()


# v18 : constantes + extraire_infos / evaluer_cas / extraire_cas
# -> moteur_scoring.py (unique source de verite du moteur)



def parser_page(url, media=None):
    """Point d'entrée de parsing d'une page d'article.

    Télécharge la page (UA navigateur, retries) puis en extrait le titre,
    le sous-titre et le contenu. Le média est déduit du domaine si non
    fourni ; il sélectionne le conteneur dédié, sinon repli générique.

    Retourne un dict avec les clés :
      Média, URL, date heure scraping (UTC) (v14 : date du scraping),
      titre (page), sous-titre (page),
      contenu (page), statut contenu (page), et les 3 tailles en caractères.
    Lève ErreurFlux si l'URL est malformée ou si le téléchargement
    échoue après retries.

    Contournement des pages bloquées par anti-bot JS (ex. DataDome sur
    Libération, Ouest France) : enregistrer la page depuis un navigateur
    (Ctrl+S, « page web, HTML uniquement ») puis passer le chemin du
    fichier .html (ou une URL file://) à la place de l'URL ; le média
    peut être forcé avec l'argument `media`.
    """
    # fichiers HTML locaux (contournement manuel anti-bot)
    chemin = None
    if url.lower().startswith("file://"):
        chemin = urllib.parse.urlsplit(url).path
    elif not re.match(r"^https?://", url, re.I) and os.path.exists(url):
        chemin = url
    if chemin is not None:
        with open(chemin, encoding="utf-8", errors="replace") as f:
            html_txt = f.read()
        media = media_normalise(media) or ""
    else:
        # défense en profondeur (le nettoyage de parser_urls ne suffit pas si
        # parser_page est appelé directement depuis du code Python) : une URL
        # avec espaces = plusieurs URLs collées, une URL sans http(s):// est
        # un chemin relatif. Dans les deux cas, inutile de télécharger.
        if re.search(r"\s", url):
            raise ErreurFlux(f"URL invalide : espaces détectés (plusieurs URLs "
                             f"collées ensemble ?) : {url[:100]}", url, "url",
                            None)
        if not re.match(r"^https?://", url, re.I):
            raise ErreurFlux(f"URL invalide (doit commencer par http:// ou "
                             f"https://) : {url[:100]}", url, "url", None)
        media = media_normalise(media) or deviner_media(url) or ""
        html_txt = telecharger(url, HEADERS_PAGE).decode("utf-8",
                                                        errors="replace")
    contenu, coupe = extraire_contenu_page(html_txt, media)
    titre = extraire_titre_page(html_txt)
    sous_titre = extraire_sous_titre(html_txt)
    statut = statut_contenu_page(html_txt, contenu, coupe)
    # extraction d'informations (commune(s), acteur(s), action, événement)
    # et score de détection de cas (v20) : génériques cherchés dans
    # titre + sous-titre uniquement ; les attributs ne sont gardés que
    # si le score atteint seuil_extraction
    cas = extraire_cas(f"{titre} {sous_titre} {contenu}",
                       zone_entetes=f"{titre} {sous_titre}")
    if cas["cas_detecte"]:
        log(f"  [CAS DÉTECTÉ] score {cas['score']} "
            f"({cas['critères']}) : {titre[:70]}")
    return {
        "type source": "web article",   # v24 : page web = source
        "Média": media or "inconnu",
        "URL": url,
        "date heure scraping (UTC)": iso(maintenant()),
        # le séparateur CSV est retiré des champs texte
        "titre (page)": retirer_separateur_csv(titre),
        "sous-titre (page)": retirer_separateur_csv(sous_titre),
        "contenu (page)": retirer_separateur_csv(contenu),
        "statut contenu (page)": statut,
        "taille titre page (caractères)": len(titre),
        "taille sous-titre page (caractères)": len(sous_titre),
        "taille contenu page (caractères)": len(contenu),
        "commune(s)": cas["attributs"][0],
        "acteur(s)": cas["attributs"][1],
        "action": cas["attributs"][2],
        "événement": cas["attributs"][3],
        "score cas": cas["score"],
        "critères cas": cas["critères"],
        # v31 : date du dernier scoring (vide si NLP désactivé)
        "date dernier scoring (UTC)": ("" if cas["score"] == ""
                                       else date_scoring()),
    }


def scraper_vers_colonnes(url, media, etat):
    """Scrape une page de détail (chemin polling, avec cache et retentatives).

    Encapsule parser_page : le résultat est mis en cache dans
    etat["pages_scrapees"], journalisé, et écrit dans le CSV des pages
    RSS (fichier_csv_pages_rss : pages scrapées via les flux uniquement).

    - Succès : cache + journal CSV + pages_presources.csv.
    - Échec : placé dans etat["pages_en_erreur"] (file de retentative),
      jamais mis en cache succès ; sera retenté au prochain passage
      jusqu'à max_echecs_avant_abandon.

    Retourne 13 colonnes (v20) : [titre (page), sous-titre (page),
    contenu (page), statut, taille titre, taille sous-titre, taille
    contenu, commune(s), acteur(s), action, événement, score cas,
    critères cas].
    """
    cache = etat.setdefault("pages_scrapees", {})
    if url in cache:
        # v10 : le cache persiste aussi le statut et la date du scrape
        return cache[url]["colonnes"]
    # temporisation aléatoire courte avant chaque nouvelle page
    cfg = CONFIG["scraping"]
    temporisation_aleatoire(cfg.get("delai_avant_scrape_s_min", 1.0),
                            cfg.get("delai_avant_scrape_s_max", 3.0),
                            raison="avant scrape de page")
    try:
        page = parser_page(url, media)
        statut = page["statut contenu (page)"]
        resultat = [page["titre (page)"], page["sous-titre (page)"],
                    page["contenu (page)"], statut,
                    page["taille titre page (caractères)"],
                    page["taille sous-titre page (caractères)"],
                    page["taille contenu page (caractères)"],
                    page["commune(s)"], page["acteur(s)"],
                    page["action"], page["événement"],
                    page["score cas"], page["critères cas"]]
        cache[url] = {"scrapee_le": iso(maintenant()),   # v10 : statut
                      "statut": statut,                  # persistant
                      "colonnes": resultat}
        log(f"    [SCRAPE OK] {media} [{statut}] : "
              f"{page['titre (page)'][:60]}")
        journaliser_scraping(media, url, statut,
                             page["taille contenu page (caractères)"],
                             page=page)
        # sortie pages du chemin RSS (le direct écrit dans pages_parsees)
        ecrire_pages_csv(CONFIG["fichier_csv_pages_rss"], [page])
    except ErreurFlux as e:
        log(f"    [ERREUR SCRAPING PAGE] {media} : {e.diagnostic}",
              file=sys.stderr)
        log(f"      URL : {url} (mise en file pour retentative)",
              file=sys.stderr)
        journaliser_erreur({"média": media, "url": url}, e, cible="page détail")
        journaliser_scraping(media, url, f"erreur : {e.diagnostic}", 0)
        # file de retentative
        file_err = etat.setdefault("pages_en_erreur", {})
        info = file_err.get(url, {"média": media, "echecs": 0})
        info["média"] = media
        info["echecs"] += 1
        info["derniere_erreur"] = e.diagnostic
        if info["echecs"] >= cfg.get("max_echecs_avant_abandon", 5):
            info["abandonne"] = True
        file_err[url] = info
        resultat = ["", "", "",
                    f"erreur (tentative {info['echecs']}) : {e.diagnostic}",
                    "", "", ""]
    return resultat


def charger_urls_reference(chemin, cas_filtre=None):
    """Charge les URLs à parser depuis un fichier de référence (v15).

    Le fichier décrit les cas du projet (C1, C2...), soit une classe
    ReferenceData avec un attribut `cas`, soit un dict `cas` pur :

        cas = {"C1": {"medias": [{"média": "Le Monde",
                                  "url_article": "https://..."},
                                 ...],
                      "urls_complementaires": ["https://...", ...]},

    Retourne [(cas, média, url), ...] trié par cas, doublons d'URL
    ignorés (première occurrence) ; cas_filtre = ensemble de cases à
    traiter (None = toutes). Jamais d'exception : liste vide + trace
    en cas de fichier introuvable, illisible ou structure invalide.
    """
    if not os.path.exists(chemin):
        log(f"  [RÉFÉRENCE INTROUVABLE] {chemin}", file=sys.stderr)
        return []
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("reference_data", chemin)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except Exception as e:
        log(f"  [RÉFÉRENCE ILLISIBLE] {chemin} : {e}", file=sys.stderr)
        return []
    classe = getattr(module, "ReferenceData", None)
    cas_data = (getattr(classe, "cas", None) if classe is not None
                else None) or getattr(module, "cas", None)
    if not isinstance(cas_data, dict) or not cas_data:
        log(f"  [RÉFÉRENCE INVALIDE] {chemin} : aucun dict `cas` "
            f"(classe ReferenceData ou variable cas) trouvé",
            file=sys.stderr)
        return []
    sorties, vues = [], set()
    for cas in sorted(cas_data):
        if cas_filtre is not None and cas not in cas_filtre:
            continue
        bloc = cas_data[cas]
        if not isinstance(bloc, dict):
            log(f"  [RÉFÉRENCE IGNORÉE] cas {cas} : structure non dict",
                file=sys.stderr)
            continue
        items = []
        # medias : dict (média + url_article) ou URL simple
        for m in bloc.get("medias") or []:
            if isinstance(m, dict):
                items.append((m.get("média", "") or "",
                             m.get("url_article") or m.get("url") or ""))
            elif isinstance(m, str):
                items.append(("", m))
        # urls complémentaires : URL simple ou dict (média facultatif)
        for u in bloc.get("urls_complementaires") or []:
            if isinstance(u, dict):
                items.append((u.get("média", "") or "",
                             u.get("url_article") or u.get("url") or ""))
            elif isinstance(u, str):
                items.append(("", u))
        for media, url in items:
            url = (url or "").strip()
            if not url:
                continue
            cle = normaliser_url_article(url)
            if not cle or cle in vues:
                continue   # URL vide ou déjà prévue par un autre cas
            vues.add(cle)
            sorties.append((cas, media, url))
    if not sorties:
        log("  [RÉFÉRENCE VIDE] aucune URL à-parser trouvée",
            file=sys.stderr)
    return sorties


def parser_urls(urls, media=None, chemin_csv=None, media_par_url=None):
    """Point d'entrée direct : parse une ou plusieurs URLs d'articles.

    Sans passer par les flux RSS : scrape chaque page séquentiellement
    avec les temporisations de politesse du CONFIG, déduit le média du
    domaine (ou utilise celui forcé dans `media` ; v15 : ou celui du
    fichier de référence via `media_par_url`, prioritaire sur la
    déduction par domaine), journalise succès et
    échecs, et écrit le résultat dans le CSV des pages.

    Retourne la liste des dicts de parser_page ; en cas d'échec d'une
    page, son dict porte le statut « erreur : ... » - jamais d'exception.
    """
    preparer_dossiers()   # appel direct depuis un autre script (v07)
    cfg = CONFIG["scraping"]
    # v10 : statut persistant des pages scrapées (partagé avec le mode
    # polling, fichier d'état) -> une page déjà scrapée n'est pas refaite
    etat = charger_etat(CONFIG["fichier_etat"])
    cache_pages = etat.setdefault("pages_scrapees", {})
    # aplatir et nettoyer : les URLs collées dans un même argument
    # (espaces, sauts de ligne, guillemets oubliés) sont séparées ici,
    # sinon la requête échoue avec "URL can't contain control characters"
    urls_propres, vues = [], set()
    for brut in urls:
        for u in brut.split():
            u = u.strip("'\"[](),;")
            if u and u not in vues:
                vues.add(u)
                urls_propres.append(u)
    resultats = []
    for url in urls_propres:
        # v15 : média dédié du fichier de référence (--urls-reference)
        # prioritaire sur la déduction par domaine ; --media forcé
        # reste prioritaire sur tout
        media_url = (media
                     or (media_par_url or {}).get(normaliser_url_article(url))
                     or deviner_media(url))
        est_fichier = url.lower().startswith("file://") or os.path.exists(url)
        if not est_fichier and not re.match(r"^https?://", url, re.I):
            # pas de temporisation perdue sur une URL certainement invalide
            resultats.append({"type source": "web article",   # v24
                              "Média": media_url or "inconnu", "URL": url,
                              "date heure scraping (UTC)": iso(maintenant()),
                              "titre (page)": "", "sous-titre (page)": "",
                              "contenu (page)": "",
                              "statut contenu (page)":
                                  "erreur : URL invalide (http:// ou "
                                  "https:// attendu)",
                              "taille titre page (caractères)": "",
                              "taille sous-titre page (caractères)": "",
                              "taille contenu page (caractères)": "",
                              "commune(s)": "", "acteur(s)": "",
                              "action": "", "événement": ""})
            log(f"  [ERREUR PARSE] URL invalide : {url}", file=sys.stderr)
            continue
        # v10 : déjà scrapée (cache persistant) -> on ne la refait pas
        if url in cache_pages:
            info = cache_pages[url]
            log(f"  [DÉJÀ SCRAPÉE] {url[:90]}", file=sys.stderr)
            log(f"    scrapée le {info.get('scrapee_le') or '?'} "
                f"[{info.get('statut') or '?'}] : ignorée", file=sys.stderr)
            continue
        temporisation_aleatoire(cfg.get("delai_avant_scrape_s_min", 1.0),
                                cfg.get("delai_avant_scrape_s_max", 3.0),
                                raison="avant parse de page")
        try:
            page = parser_page(url, media_url)
            log(f"  [PARSE OK] {page['Média']} "
                  f"[{page['statut contenu (page)']}] : "
                  f"{page['titre (page)'][:60]}")
            journaliser_scraping(page["Média"], url,
                                 page["statut contenu (page)"],
                                 page["taille contenu page (caractères)"],
                                 page=page)
            # v10 : marquer la page comme scrapée dans la persistance
            cache_pages[url] = {
                "scrapee_le": iso(maintenant()),
                "statut": page["statut contenu (page)"],
                "colonnes": [page.get(c, "") for c in
                             ("titre (page)", "sous-titre (page)",
                              "contenu (page)", "statut contenu (page)",
                              "taille titre page (caractères)",
                              "taille sous-titre page (caractères)",
                              "taille contenu page (caractères)",
                              "commune(s)", "acteur(s)", "action",
                              "événement", "score cas", "critères cas")],
            }
        except ErreurFlux as e:
            log(f"  [ERREUR PARSE] {media_url or '?'} : {e.diagnostic}",
                  file=sys.stderr)
            log(f"    URL : {url}", file=sys.stderr)
            journaliser_erreur({"média": media_url or "inconnu", "url": url},
                               e, cible="page détail")
            journaliser_scraping(media_url or "inconnu", url,
                                 f"erreur : {e.diagnostic}", 0)
            page = {"type source": "web article",   # v24
                    "Média": media_url or "inconnu", "URL": url,
                    "date heure scraping (UTC)": iso(maintenant()),
                    "titre (page)": "", "sous-titre (page)": "",
                    "contenu (page)": "",
                    "statut contenu (page)": f"erreur : {e.diagnostic}",
                    "taille titre page (caractères)": "",
                    "taille sous-titre page (caractères)": "",
                    "taille contenu page (caractères)": "",
                    "commune(s)": "", "acteur(s)": "",
                    "action": "", "événement": ""}
        resultats.append(page)
    if resultats:
        ecrire_pages_csv(chemin_csv or CONFIG["fichier_csv_pages"], resultats)
        log(f"-> {len(resultats)} page(s) parsée(s), "
              f"écrites dans {chemin_csv or CONFIG['fichier_csv_pages']}")
    # v10 : persister le statut « scrapée ou pas » des pages
    sauver_etat(CONFIG["fichier_etat"], etat)
    return resultats


def reextraire_attributs_csv(chemin_csv=None, urls_filtre=None):
    """Re-parse local (v17/v18) : re-extrait les attributs depuis un CSV.

    Sans réseau ni scraping : relit un CSV d'articles ou de pages,
    recalcule commune(s), acteur(s), action et événement depuis le
    contenu déjà présent et réécrit les 4 colonnes. v18 : sans
    `chemin_csv`, les DEUX CSV de sortie sont re-traités
    (output/articles_presources.csv, page scrapée si présente
    sinon titre + contenu RSS, puis output/sources_parsees.csv, contenu
    de la page scrapée) ; le format est détecté par les en-têtes.
    `urls_filtre` (mode CLI --parse-local --urls ...) limite le
    re-traitement aux URLs données ; sans filtre, tout le CSV est
    re-traité. Réécriture atomique (fichier .tmp puis remplacement).
    Retourne 0 si OK, 1 si erreur fatale.
    """
    # NLP désactivé -> écraserait les colonnes par du vide : ne rien faire
    if not moteur_scoring.NLP_ACTIF or not moteur_scoring.CONFIG.get("extraction_infos",
                                      {}).get("activer", True):
        log("[RE-PARSE LOCAL] extraction NLP/regexp désactivée "
            "(--sans-nlp ou CONFIG extraction_infos.activer=false) : "
            "rien à faire, fichier inchangé", file=sys.stderr)
        return 0
    if chemin_csv is None:
        # v18 : sans fichier explicite, les deux CSV de sortie
        code = 0
        for chemin_defaut in (CONFIG["fichier_csv_articles"],
                              CONFIG["fichier_csv_pages"]):
            if os.path.exists(chemin_defaut):
                code = max(code,
                           reextraire_attributs_csv(chemin_defaut,
                                                    urls_filtre))
            else:
                log(f"[RE-PARSE LOCAL] {chemin_defaut} : absent, ignoré")
        return code
    chemin = chemin_csv
    if not os.path.exists(chemin):
        log(f"[RE-PARSE LOCAL] fichier introuvable : {chemin}",
            file=sys.stderr)
        return 1
    try:
        with open(chemin, newline="", encoding="utf-8-sig") as f:
            lecteur = list(csv.reader(f, delimiter=SEP_CSV))
    except OSError as exc:
        log(f"[RE-PARSE LOCAL] lecture impossible : {type(exc).__name__}: "
            f"{exc}", file=sys.stderr)
        return 1
    if len(lecteur) < 2:
        log(f"[RE-PARSE LOCAL] {chemin} vide : rien à re-traiter")
        return 0
    entetes, lignes = lecteur[0], lecteur[1:]
    # index des colonnes par nom d'en-tête (robuste aux réordonnancements)
    idx = {h: i for i, h in enumerate(entetes)}
    # v18 : format détecté par les en-têtes -- le CSV des articles a
    # « URL de la page de détail », celui des pages scrapées (sortie de
    # --urls) a « URL » + « contenu (page) » sans « URL de la page de
    # détail »
    format_pages = ("URL de la page de détail" not in entetes
                    and "URL" in entetes and "contenu (page)" in entetes)

    def col(row, nom):
        i = idx.get(nom)
        return row[i] if i is not None and i < len(row) else ""

    cibles = ["commune(s)", "acteur(s)", "action", "événement"]
    requis = (cibles + ["URL", "titre (page)", "contenu (page)"]
              if format_pages else cibles + ["titre"])
    manquantes = [c for c in requis if c not in idx]
    if manquantes:
        log(f"[RE-PARSE LOCAL] colonnes absentes dans {chemin} : "
            f"{', '.join(manquantes)} : abandon", file=sys.stderr)
        return 1
    filtre = ({normaliser_url_article(u) for u in urls_filtre}
              if urls_filtre else None)
    nb_retraites, nb_modifiees = 0, 0
    for ligne in lignes:
        if len(ligne) < len(entetes):   # ligne plus courte (ancien CSV)
            ligne.extend([""] * (len(entetes) - len(ligne)))
        url = col(ligne, "URL" if format_pages
                  else "URL de la page de détail")
        if filtre and normaliser_url_article(url) not in filtre:
            continue
        if format_pages:
            # sources_parsees.csv : toujours le contenu local de la page
            texte = f"{col(ligne, 'titre (page)')} " \
                    f"{col(ligne, 'sous-titre (page)')} " \
                    f"{col(ligne, 'contenu (page)')}"
            zone = f"{col(ligne, 'titre (page)')} " \
                   f"{col(ligne, 'sous-titre (page)')}"
        else:
            contenu_page = col(ligne, "contenu (page)")
            statut_page = col(ligne, "statut contenu (page)")
            if contenu_page.strip() and not statut_page.startswith("erreur"):
                # page déjà scrapée : contenu local le plus riche
                texte = f"{col(ligne, 'titre (page)')} " \
                        f"{col(ligne, 'sous-titre (page)')} {contenu_page}"
                zone = f"{col(ligne, 'titre (page)')} " \
                       f"{col(ligne, 'sous-titre (page)')}"
            else:
                # article non scrapé (ou en erreur) : texte RSS local
                texte = f"{col(ligne, 'titre')} {col(ligne, 'contenu')}"
                zone = col(ligne, "titre")
        # v20 : score de cas + seuil ; les attributs ne sont gardés que
        # si le score atteint seuil_extraction (sinon colonnes vides
        # mais score et critères toujours réécrits)
        cas = extraire_cas(texte, zone_entetes=zone)
        nouvelles = cas["attributs"]
        if "score cas" in idx:
            ligne[idx["score cas"]] = cas["score"]
        if "critères cas" in idx:
            ligne[idx["critères cas"]] = cas["critères"]
        # v31 : le re-parse local est un re-scoring : date mise à jour
        if "date dernier scoring (UTC)" in idx:
            ligne[idx["date dernier scoring (UTC)"]] = date_scoring()
        nb_retraites += 1
        anciennes = [col(ligne, c) for c in cibles]
        if nouvelles != anciennes:
            nb_modifiees += 1
            log(f"  [RE-PARSE LOCAL] score {cas['score']} "
                f"({cas['critères'] or 'aucun critère'}) : {url[:80]}")
            for nom, avant, apres in zip(cibles, anciennes, nouvelles):
                if avant != apres:
                    log(f"      {nom} : {avant or '(vide)'} -> "
                        f"{apres or '(vide)'}")
        for nom, valeur in zip(cibles, nouvelles):
            ligne[idx[nom]] = valeur
    # réécriture atomique : jamais de CSV à moitié écrit
    tmp = chemin + ".tmp"
    try:
        with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=SEP_CSV)
            w.writerow(entetes)
            w.writerows(lignes)
        os.replace(tmp, chemin)
    except OSError as exc:
        log(f"[RE-PARSE LOCAL] écriture impossible ({type(exc).__name__}: "
            f"{exc}) : fichier NON modifié", file=sys.stderr)
        return 1
    filtre_txt = (f" (filtrées sur {len(filtre)} URL(s) via --urls)"
                  if filtre else "")
    log(f"[RE-PARSE LOCAL] {chemin} : {nb_retraites} article(s) "
        f"re-traité(s) sur {len(lignes)}{filtre_txt}, {nb_modifiees} "
        f"article(s) avec attributs mis à jour")
    # v18 : diagnostic explicite quand un filtre ne matche aucune ligne
    # du fichier courant (le re-traitement peut continuer sur l'autre)
    if filtre and nb_retraites == 0:
        log(f"[RE-PARSE LOCAL] aucune URL du filtre --urls trouvée dans "
            f"{chemin} ; si ces pages ont été parsées via --urls, elles "
            f"sont dans sources_parsees.csv (re-traité aussi, ou seulement "
            f"lui avec : --parse-local output/sources_parsees.csv)",
            file=sys.stderr)
    return 0


def score_pre_sources_csv(chemin_csv=None, urls_filtre=None):
    """v24 : score les PRE-SOURCES (texte RSS) sans scraping ni réseau.

    Relit le CSV des articles (articles_presources.csv par défaut) et
    applique les MÊMES critères de scoring (CONFIG scoring_cas) sur le
    texte PRE-SOURCE uniquement : titre + contenu RSS (jamais le
    contenu de la page scrapée). Ne remplit QUE les colonnes
    « score pre-source » et « critères pre-source » : les attributs,
    le score cas (texte de la source), le flag cas réel et tout le
    reste sont laissés intacts. `urls_filtre` (mode CLI
    --score-presources --urls ...) limite le scoring aux URLs données ;
    sans filtre, tout le CSV est traité. Réécriture atomique.
    Retourne 0 si OK, 1 si erreur fatale.
    """
    # NLP désactivé -> rien à calculer : ne pas écraser les colonnes
    if not moteur_scoring.NLP_ACTIF or not moteur_scoring.CONFIG.get("extraction_infos",
                                      {}).get("activer", True):
        log("[SCORE PRE-SOURCE] extraction NLP/regexp désactivée "
            "(--sans-nlp ou CONFIG extraction_infos.activer=false) : "
            "rien à faire, fichier inchangé", file=sys.stderr)
        return 0
    chemin = chemin_csv or CONFIG["fichier_csv_articles"]
    if not os.path.exists(chemin):
        log(f"[SCORE PRE-SOURCE] fichier introuvable : {chemin}",
            file=sys.stderr)
        return 1
    try:
        with open(chemin, newline="", encoding="utf-8-sig") as f:
            lecteur = list(csv.reader(f, delimiter=SEP_CSV))
    except OSError as exc:
        log(f"[SCORE PRE-SOURCE] lecture impossible : "
            f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    if len(lecteur) < 2:
        log(f"[SCORE PRE-SOURCE] {chemin} vide : rien à scorer")
        return 0
    entetes, lignes = lecteur[0], lecteur[1:]
    idx = {h: i for i, h in enumerate(entetes)}

    def col(row, nom):
        i = idx.get(nom)
        return row[i] if i is not None and i < len(row) else ""

    requis = ["titre", "contenu", "URL de la page de détail",
              "score pre-source", "critères pre-source"]
    manquantes = [c for c in requis if c not in idx]
    if manquantes:
        log(f"[SCORE PRE-SOURCE] colonnes absentes dans {chemin} : "
            f"{', '.join(manquantes)} : abandon (relancez une fois le "
            f"poller pour déclencher la migration v24)", file=sys.stderr)
        return 1
    filtre = ({normaliser_url_article(u) for u in urls_filtre}
              if urls_filtre else None)
    nb_scores, nb_cas, nb_modifiees = 0, 0, 0
    for ligne in lignes:
        if len(ligne) < len(entetes):
            ligne.extend([""] * (len(entetes) - len(ligne)))
        url = col(ligne, "URL de la page de détail")
        if filtre and normaliser_url_article(url) not in filtre:
            continue
        # texte PRE-SOURCE : uniquement titre + contenu RSS
        texte = f"{col(ligne, 'titre')} {col(ligne, 'contenu')}"
        cas = extraire_cas(texte, zone_entetes=col(ligne, "titre"))
        nb_scores += 1
        if cas["cas_detecte"]:
            nb_cas += 1
        ancien = (col(ligne, "score pre-source"),
                  col(ligne, "critères pre-source"))
        nouveau = (str(cas["score"]), cas["critères"])
        if ancien != nouveau:
            nb_modifiees += 1
            if cas["cas_detecte"]:
                log(f"  [SCORE PRE-SOURCE] score {cas['score']} "
                    f"({cas['critères']}) : {url[:80]}")
        ligne[idx["score pre-source"]] = cas["score"]
        ligne[idx["critères pre-source"]] = cas["critères"]
        # v31 : trace de la date de ce dernier scoring
        if "date dernier scoring (UTC)" in idx:
            ligne[idx["date dernier scoring (UTC)"]] = date_scoring()
    # réécriture atomique : jamais de CSV à moitié écrit
    tmp = chemin + ".tmp"
    try:
        with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=SEP_CSV)
            w.writerow(entetes)
            w.writerows(lignes)
        os.replace(tmp, chemin)
    except OSError as exc:
        log(f"[SCORE PRE-SOURCE] écriture impossible "
            f"({type(exc).__name__}: {exc}) : fichier NON modifié",
            file=sys.stderr)
        return 1
    filtre_txt = (f" (filtrées sur {len(filtre)} URL(s) via --urls)"
                  if filtre else "")
    log(f"[SCORE PRE-SOURCE] {chemin} : {nb_scores} article(s) "
        f"scoré(s) sur {len(lignes)}{filtre_txt}, {nb_cas} cas(s) "
        f"détecté(s) au seuil {CONFIG['scoring_cas'].get('seuil_extraction')}, "
        f"{nb_modifiees} score(s) mis à jour")
    if filtre and nb_scores == 0:
        log(f"[SCORE PRE-SOURCE] aucune URL du filtre --urls trouvée "
            f"dans {chemin}", file=sys.stderr)
    return 0


# ===============================================================
# JOURNAL D'ERREURS (CSV)
# ===============================================================
ENTETES_ERREURS = ["date heure (UTC)", "cible", "Média", "URL",
                   "type d'erreur", "cause racine", "détail technique"]


def journaliser_erreur(flux, erreur, cible="flux RSS"):
    chemin = CONFIG["fichier_erreurs"]
    try:
        existe = os.path.exists(chemin)
        with open(chemin, "a", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=SEP_CSV)
            if not existe:
                w.writerow(ENTETES_ERREURS)
            w.writerow([iso(maintenant()), cible, flux["média"], flux["url"],
                        erreur.type_erreur, erreur.diagnostic,
                        f"{type(erreur.cause).__name__}: {erreur.cause}"])
    except OSError as e:
        # disque/dossier inaccessible ou fichier verrouillé : ne jamais
        # faire planter le polling pour un simple journal (v06)
        log(f"  [JOURNAL INACCESSIBLE] erreur non journalisée dans "
              f"{chemin} : disque ou dossier inaccessible, ou fichier "
              f"ouvert dans Excel/un autre logiciel ? Fermez-le et "
              f"vérifiez le disque.", file=sys.stderr)
        log(f"    détail technique : {type(e).__name__}: {e}",
              file=sys.stderr)
        log(f"    erreur concernée : {flux.get('média', '?')} "
              f"({erreur.diagnostic})", file=sys.stderr)


# ===============================================================
# JOURNAL DE SCRAPING (CSV) : succès et échecs de pages
# ===============================================================
ENTETES_JOURNAL_SCRAPE = ["date heure (UTC)", "Média", "URL source",
                          "statut", "taille contenu page (caractères)",
                          "commune(s)", "acteur(s)", "action", "événement"]


def journaliser_scraping(media, url, statut, taille_contenu, page=None):
    """Journalise une tentative de scraping (succès ou échec).

    `page` : dict de parser_page (remplit les colonnes d'attributs
    extraits commune(s)/acteur(s)/action/événement) ; None pour les
    échecs, où ces colonnes restent vides.
    """
    chemin = CONFIG["fichier_journal_scraping"]
    try:
        existe = os.path.exists(chemin)
        cles = ("commune(s)", "acteur(s)", "action", "événement")
        with open(chemin, "a", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=SEP_CSV)
            if not existe:
                w.writerow(ENTETES_JOURNAL_SCRAPE)
            w.writerow([iso(maintenant()), media, url, statut, taille_contenu]
                       + [(page or {}).get(c, "") for c in cles])
    except OSError as e:
        # même protection que journaliser_erreur (v06)
        log(f"  [JOURNAL INACCESSIBLE] scraping non journalisé dans "
              f"{chemin} : disque ou dossier inaccessible, ou fichier "
              f"ouvert dans Excel/un autre logiciel ? Fermez-le et "
              f"vérifiez le disque.", file=sys.stderr)
        log(f"    détail technique : {type(e).__name__}: {e}",
              file=sys.stderr)


# ===============================================================
# JOURNAL DES EXÉCUTIONS PAR FLUX (v07) : 1 ligne par flux et par passage
# ===============================================================
# Robuste aux exécutions partielles : chaque passage y laisse une trace,
# même si le polling s'arrête juste après. --couverture s'appuie dessus
# pour mesurer la couverture réelle des tranches (jour, heure).
ENTETES_JOURNAL_EXECUTIONS = ["date heure passage (UTC)", "jour semaine",
                              "heure (UTC)", "Média", "URL pre-source",
                              "type pre-source",
                              "nb articles dans le flux", "nb nouveaux",
                              "statut", "diagnostic"]


def journaliser_execution(media, url, nb_articles, nb_nouveaux, statut,
                          diagnostic="", type_source="Flux RSS"):
    """Journalise l'exécution d'un flux ou sitemap pour CE passage.

    statut : "ok" (données collectées) ou "erreur" (diagnostic rempli).
    Date, jour de semaine et heure sont en UTC.
    """
    chemin = CONFIG["fichier_journal_executions"]
    try:
        ts = maintenant()
        existe = os.path.exists(chemin)
        with open(chemin, "a", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=SEP_CSV)
            if not existe:
                w.writerow(ENTETES_JOURNAL_EXECUTIONS)
            w.writerow([iso(ts), JOURS_SEMAINE[ts.weekday()], ts.hour,
                        media, url, type_source,
                        nb_articles, nb_nouveaux, statut,
                        diagnostic])
    except OSError as e:
        # même protection que journaliser_erreur (v06)
        log(f"  [JOURNAL INACCESSIBLE] exécution non journalisée dans "
              f"{chemin} : disque ou dossier inaccessible, ou fichier "
              f"ouvert dans Excel/un autre logiciel ? Fermez-le et "
              f"vérifiez le disque.", file=sys.stderr)
        log(f"    détail technique : {type(e).__name__}: {e}",
              file=sys.stderr)


# ===============================================================
# ÉTAT (mémoire entre deux polls)
# ===============================================================
# ===============================================================
# SURVEILLANCE RÉSEAU (v09) : thread parallèle d'alerte
# ===============================================================
def tester_reseau():
    """Sonde l'accès réseau : ("ok", "") ou ("ko", diagnostic).

    Les sondes sont testées dans l'ordre : un seul succès suffit
    (une sonde bloquée n'entraîne pas de faux KO).
    """
    cfg = CONFIG["surveillance_reseau"]
    derniere = None
    for url in cfg.get("url_sondes", []):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(
                    req, timeout=cfg.get("timeout_s", 5)) as rep:
                rep.read(2048)
            return "ok", ""
        except Exception as e:
            derniere = e
    if derniere is not None:
        racine, _, _ = diagnostiquer(derniere)
        return "ko", racine
    return "ko", "aucune sonde configurée"


def surveiller_reseau(arret):
    """Thread daemon : alerte à chaque changement d'état du réseau.

    Sondé toutes les intervalle_s secondes ; en KO prolongé, une seule
    alerte (pas de spam), puis une alerte de rétablissement.
    """
    cfg = CONFIG["surveillance_reseau"]
    delai = max(5, cfg.get("intervalle_s", 60))
    precedent = None
    while not arret.wait(delai):
        etat, diag = tester_reseau()
        if etat == precedent:
            continue
        if etat == "ko":
            log(f"  [RÉSEAU KO] accès réseau perdu ({diag}) : les flux "
                f"vont échouer jusqu'au rétablissement",
                file=sys.stderr)
        elif precedent is not None:
            log("  [RÉSEAU OK] accès réseau rétabli", file=sys.stderr)
        else:
            log("  [RÉSEAU OK] accès réseau vérifié au démarrage",
                file=sys.stderr)
        precedent = etat


def attendre_reseau():
    """Diffère le lancement d'un passage tant que le réseau est KO (v13).

    Sonde avant chaque passage : si l'accès est perdu, le passage est
    reporté de delai_report_s (5 min par défaut), re-décalé autant de
    fois que nécessaire jusqu'au rétablissement ; évite de brûler les
    retries sur une panne totale. Sort dès que le réseau répond.
    """
    cfg = CONFIG.get("surveillance_reseau", {})
    delai = max(30, cfg.get("delai_report_s", 300))
    differe = False
    while True:
        etat, diag = tester_reseau()
        if etat == "ok":
            if differe:
                log("  [RÉSEAU OK] réseau rétabli : lancement du passage",
                    file=sys.stderr)
            return
        retry = datetime.fromtimestamp(time.time() + delai)
        log(f"  [RÉSEAU KO] passage différé ({diag}) : nouvelle tentative "
              f"dans {int(delai // 60)} min, à "
              f"{retry.strftime('%Y-%m-%d %H:%M:%S')}", file=sys.stderr)
        time.sleep(delai)
        differe = True


def vider_tampon_entree():
    """v30 : jette les caractères tapés entre la pression d'une touche
    du menu qui demande une saisie (« s », « u ») et l'arrêt effectif
    de l'écoute touche par touche ; sans ça, un début d'URL tapé trop
    vite (« h » de https...) serait interprété comme une touche du
    menu ou polluerait la saisie."""
    try:
        import termios
        termios.tcflush(sys.stdin, termios.TCIFLUSH)
    except Exception:
        pass   # plateforme sans termios (Windows) : rien à faire


def ecouter_clavier(touches, arret_thread):
    """Écoute les touches clavier (v27 à v30) du menu d'attente.

    Thread daemon démarré par main() en boucle continue, uniquement
    si l'entrée est un terminal interactif (sys.stdin.isatty()).
    `touches` (v30) : dictionnaire touche -> [événement à lever,
    libellé de l'action]. Chaque touche pressée lève son événement
    et trace «  [TOUCHE x] reçue : <libellé> » ; le main traite :
    - « r » : relance immédiate du passage
    - « a » : arrêt propre de la boucle (état déjà sauvegardé)
    - « s » : scraping à la demande + NLP (nombre demandé)
    - « h » (v30) : poll 24 h (boucle poursuivie 24 h) 
    - « o » (v30) : un seul passage, puis arrêt propre
    - « u » (v30) : scraper une liste d'URLs saisies au clavier
      (scraping + NLP + scoring par défaut)

    POSIX : terminal passé en mode cbreak sans écho (lecture des
    caractères un à un, Ctrl+C reste actif), terminal restauré en
    sortie. Windows : msvcrt. Sort silencieusement si le terminal ne
    permet pas la lecture touche par touche.
    """
    def traiter(touche):
        cible = touches.get(touche)
        if cible:
            cible[0].set()
            log(f"  [TOUCHE {touche}] reçue : {cible[1]}")

    try:
        if os.name == "nt":
            import msvcrt
            while not arret_thread.is_set():
                if msvcrt.kbhit():
                    traiter(msvcrt.getwch().lower())
                arret_thread.wait(0.2)
            return
        import select
        import termios
        import tty
        ancien = None
        try:
            ancien = termios.tcgetattr(sys.stdin)
            tty.setcbreak(sys.stdin)   # ICANON off : lecture char par char
            attribs = termios.tcgetattr(sys.stdin)
            if hasattr(termios, "ECHO"):
                attribs[3] = attribs[3] & ~termios.ECHO   # pas d'écho
                termios.tcsetattr(sys.stdin, termios.TCSADRAIN, attribs)
            while not arret_thread.is_set():
                pret, _, _ = select.select([sys.stdin], [], [], 0.2)
                if not pret:
                    continue
                traiter(sys.stdin.read(1).lower())
        finally:
            if ancien is not None:
                try:
                    termios.tcsetattr(sys.stdin, termios.TCSADRAIN, ancien)
                except termios.error:
                    pass
    except Exception:
        # terminal non interactif (redirection, IDE) ou plateforme sans
        # lecture touche par touche : touches r/a/s silencieusement off
        pass


def charger_etat(chemin):
    if os.path.exists(chemin):
        with open(chemin, encoding="utf-8") as f:
            etat = json.load(f)
        # clés minimales toujours présentes (état ancien ou partiel)
        etat.setdefault("articles", {})
        etat.setdefault("stats_flux", {})
        etat.setdefault("pages_scrapees", {})
        etat.setdefault("pages_en_erreur", {})
        # v10 : le cache des pages scrapées devient un dict avec statut
        # et date ; les anciens états (liste de colonnes) sont migrés
        cache = etat.setdefault("pages_scrapees", {})
        for url, val in cache.items():
            if isinstance(val, list):
                # ancien format v09 : [date_iso, statut, *colonnes]
                if len(val) >= 2 and not isinstance(val[0], dict):
                    cache[url] = {"scrapee_le": val[0], "statut": str(val[1]),
                                  "colonnes": val[2:]}
                else:   # format inconnu : conservé tel quel
                    cache[url] = {"scrapee_le": "", "statut": "",
                                  "colonnes": val}
        return etat
    return {"articles": {}, "stats_flux": {}}


def sauver_etat(chemin, etat):
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(etat, f, ensure_ascii=False, indent=1)
    os.replace(tmp, chemin)  # écriture atomique : pas d'état corrompu


# ===============================================================
# SORTIE 1 : CSV des articles
# ===============================================================
# v24 : vocabulaire pre-source/source : « Flux RSS et Sitemap » ->
# pre-source (type « Flux RSS » ou « Sitemap ») ; « Page web » ->
# source (type « web article »). Colonnes « score pre-source » /
# « critères pre-source » (v24 : scoring --score-presources, rempli
# automatiquement dès la collecte depuis v31, texte RSS sans
# scraping) ; « flag cas réel » : saisie manuelle seule ; « date
# dernier scoring (UTC) » (v31) : date du dernier scoring de la
# ligne (collecte RSS, scrape, re-parse local ou --score-presources).
ENTETES_ARTICLES = ["type pre-source", "Média", "URL pre-source", "date heure publication",
                    "titre", "contenu", "URL de la page de détail",
                    "copyright", "taille titre (caractères)",
                    "taille contenu (caractères)",
                    "titre (page)", "sous-titre (page)",
                    "contenu (page)", "statut contenu (page)",
                    "taille titre page (caractères)",
                    "taille sous-titre page (caractères)",
                    "taille contenu page (caractères)",
                    "commune(s)", "acteur(s)", "action", "événement",
                    "score cas", "critères cas",
                    "score pre-source", "critères pre-source",
                    "flag cas réel", "date dernier scoring (UTC)"]


def ecrire_article_csv(chemin, lignes):
    existe = os.path.exists(chemin)
    with open(chemin, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=SEP_CSV)
        if not existe:
            w.writerow(ENTETES_ARTICLES)
        w.writerows(lignes)


# ===============================================================
# SORTIE PAGES PARSÉES DIRECTEMENT (--urls / parser_urls)
# ===============================================================
# v13 : colonnes longues (URL, titre, sous-titre, contenu) à la fin,
# les courtes (date, médias, statut, tailles, attributs) en tête ;
# v14 : « date heure scraping (UTC) » explicite (c'est la date du
# scraping, exécuté par --urls ou en phase 2 du passage) ;
# v24 : colonne « type source » en tête = « web article » : chaque
# ligne de ce fichier est une SOURCE (page web parsée), par
# opposition aux pre-sources (flux RSS / sitemaps) ; v31 : colonne
# « date dernier scoring (UTC) » = date du dernier scoring calculé
# pour la ligne (scrape ou re-parse local).
ENTETES_PAGES = ["type source", "date heure scraping (UTC)", "Média", "statut contenu (page)",
                 "taille titre page (caractères)",
                 "taille sous-titre page (caractères)",
                 "taille contenu page (caractères)",
                 "commune(s)", "acteur(s)", "action", "événement",
                 "score cas", "critères cas", "flag cas réel",
                 "URL", "titre (page)", "sous-titre (page)",
                 "contenu (page)", "date dernier scoring (UTC)"]


def ecrire_pages_csv(chemin, pages):
    """Écrit les résultats de parser_urls en CSV (append, en-tête si création)."""
    existe = os.path.exists(chemin)
    with open(chemin, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=SEP_CSV)
        if not existe:
            w.writerow(ENTETES_PAGES)
        for page in pages:
            w.writerow([page.get(c, "") for c in ENTETES_PAGES])


# ===============================================================
# SORTIE 2 : CSV des statistiques par flux
# ===============================================================
ENTETES_STATS = ["Média", "URL pre-source", "tranche horaire",
                 "nb articles publiés (observés)",
                 "fréquence de publication (articles/h observés)",
                 "nb articles max dans le flux",
                 "durée moyenne de présence dans le flux (min)",
                 "nb articles disparus observés"]


def ecrire_stats_csv(chemin, etat):
    lignes = []
    for media, s in sorted(etat["stats_flux"].items()):
        max_flux = s.get("max_articles_dans_flux", 0)
        freqs = s.get("freq_par_heure", {})
        for h in range(24):
            nb_pub = s.get("pub_par_heure", {}).get(str(h), 0)
            freq = freqs.get(str(h), "")
            durs = s.get("durees_par_heure", {}).get(str(h), [])
            moyenne = round(sum(durs) / len(durs), 1) if durs else ""
            lignes.append([media, s["url"], f"{h:02d}h-{h + 1:02d}h",
                           nb_pub, freq, max_flux, moyenne, len(durs)])
    with open(chemin, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=SEP_CSV)
        w.writerow(ENTETES_STATS)
        w.writerows(lignes)


# ===============================================================
# POLL
# ===============================================================
def integrer_resultat(resultat, etat, nouvelles_lignes, erreurs, avertissements,
                      cibles_scrap, cles_ajoutees):
    """Met à jour l'état (articles + stats) avec le résultat d'un flux RSS.

    Pas de scraping ici (phase 1) : les pages ciblées sont mises dans
    cibles_scrap et seront scrapées en phase 2, au fil de l'eau.
    Les clés des nouveaux articles sont ajoutées à cles_ajoutees : elles
    servent au rollback si le passage est interrompu avant l'écriture
    du CSV (voir passage()).
    """
    flux = resultat["flux"]
    media, url = flux["média"], flux["url"]
    type_source = resultat.get("type", "Flux RSS")

    scrape_cfg = CONFIG.get("scraping", {})
    # v10 : media_normalise retire le suffixe « (sitemap news) » pour
    # que les articles sitemap des médias à scraper soient scrapés aussi
    scraping_media = (scrape_cfg.get("activer")
                      and media_normalise(media) in scrape_cfg.get("medias", []))
    nb_scrape = scrape_cfg.get("nb_articles_par_media", 3)
    # v14 : renforcement -> tous les nouveaux articles des médias de
    # medias_scrap_integral sont scrapés (limite ignorée pour eux)
    scrape_integral = (scrape_cfg.get("activer")
                       and media_normalise(media)
                       in scrape_cfg.get("medias_scrap_integral", []))

    if resultat["erreur"]:
        erreurs.append((flux, resultat["erreur"]))
        log(f"  [ERREUR {'SITEMAP' if type_source == 'Sitemap' else 'FLUX RSS'}] "
              f"{media} : {resultat['erreur'].diagnostic}",
              file=sys.stderr)
        log(f"    URL : {url}", file=sys.stderr)
        log(f"    Cause technique : "
              f"{type(resultat['erreur'].cause).__name__}: "
              f"{resultat['erreur'].cause}", file=sys.stderr)
        journaliser_execution(media, url, 0, 0, "erreur",
                              resultat["erreur"].diagnostic,
                              type_source=type_source)
        return

    entrees = resultat["entrees"]
    copyright = resultat.get("copyright", "")
    ts = maintenant()
    articles = etat["articles"]
    # v12 : index des URLs d'articles déjà vus, pour ne pas reprendre
    # un article traité par l'autre type de source (RSS <-> sitemap)
    # ou par un autre flux du même média
    urls_articles = etat.setdefault("urls_articles", {})

    # stats du flux
    s = etat["stats_flux"].setdefault(media, {"url": url})
    s["url"] = url
    s.setdefault("pub_par_heure", {str(h): 0 for h in range(24)})
    s.setdefault("durees_par_heure", {str(h): [] for h in range(24)})
    s["max_articles_dans_flux"] = max(s.get("max_articles_dans_flux", 0),
                                      len(entrees))

    nb_nouveaux = 0
    nb_doublons = 0
    for idx, e in enumerate(entrees):
        cle = f"{media}::{e['id']}"
        if cle not in articles:
            nb_nouveaux += 1
            cles_ajoutees.append(cle)
            date_pub = e["date"] or ts
            # v12 : déduplication inter-sources : cet article a-t-il
            # déjà été traité (autre type de source, ou autre flux) ?
            # -> pas de nouvelle ligne CSV, juste mémoire du doublon
            url_norm = normaliser_url_article(e["lien"])
            if url_norm and url_norm in urls_articles:
                nb_doublons += 1
                nb_nouveaux -= 1
                cles_ajoutees.pop()
                articles[cle] = {
                    "média": media,
                    "premiere_vue": iso(ts),
                    "derniere_vue": iso(ts),
                    "date_publication": iso(date_pub),
                    "titre": e["titre"],
                    "lien": e["lien"],
                    "contenu": e["contenu"][:2000],
                    "present_dans_flux": True,
                    "doublon_de": urls_articles[url_norm],
                }
                continue
            if url_norm:
                urls_articles[url_norm] = cle
            s["pub_par_heure"][str(date_pub.astimezone(timezone.utc).hour)] += 1
            articles[cle] = {
                "média": media,
                "premiere_vue": iso(ts),
                "derniere_vue": iso(ts),
                "date_publication": iso(date_pub),
                "titre": e["titre"],
                "lien": e["lien"],
                "contenu": e["contenu"][:2000],
                "present_dans_flux": True,
            }
            # extraction d'infos + score de cas (v20) sur le texte RSS ;
            # si la page est scrapée en phase 2, ces colonnes sont
            # remplacées par la version extraite de la page (plus riche :
            # sous-titre + contenu complet), score recalculé aussi ;
            # v31 : le scoring PRE-SOURCE est fait dès la collecte
            # (mêmes critères, texte RSS) : score pre-source et
            # critères pre-source remplis ici (plus besoin de relancer
            # --score-presources ensuite), et « date dernier scoring »
            # est posée (elle sera mise à jour à chaque re-scoring)
            cas = extraire_cas(f"{e['titre']} {e['contenu']}",
                               zone_entetes=e["titre"])
            if cas["cas_detecte"]:
                log(f"  [CAS DÉTECTÉ] score {cas['score']} "
                    f"({cas['critères']}) : {e['titre'][:70]}")
            colonnes_infos = cas["attributs"]
            # v33 : exclusions de scraping (replays/vidéos sans texte)
            exclu_v33 = url_exclue_scraping(e["lien"], scrape_cfg)
            # colonnes scraping : remplies en phase 2 (après le bloc RSS) ;
            # score cas / critères cas (v20) en fin de ligne
            if (scraping_media and (scrape_integral or idx < nb_scrape)
                    and not exclu_v33):
                cibles_scrap.append((media, e["lien"], len(nouvelles_lignes)))
                colonnes_scrape = ["", "", "", "en attente de scraping",
                                   "", "", "", *colonnes_infos,
                                   cas["score"], cas["critères"]]
            else:
                # v33 : statut dédié pour les URLs exclues (jamais
                # ciblées, jamais rattrapées, trace lisible dans le CSV)
                statut_scrape = ("exclu du scraping (replay/vidéo)"
                                 if exclu_v33
                                 else ("non scrapé" if scraping_media else ""))
                colonnes_scrape = ["", "", "",
                                   statut_scrape,
                                   "", "", "", *colonnes_infos,
                                   cas["score"], cas["critères"]]
            nouvelles_lignes.append([
                type_source, media, url,
                date_pub.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                e["titre"], e["contenu"], e["lien"],
                copyright,
                len(e["titre"]),
                len(e["contenu"]),
                *colonnes_scrape,
                cas["score"],    # v31 : score pre-source dès la collecte
                cas["critères"],  # v31 : critères pre-source dès la collecte
                "",   # v21 : flag cas réel, rempli uniquement à la main
                ("" if cas["score"] == "" else date_scoring()),  # v31
            ])
        else:
            a = articles[cle]
            a["derniere_vue"] = iso(ts)
            a["present_dans_flux"] = True

    # disparitions : estimation du temps de présence dans le flux
    ids_courants = {f"{media}::{x['id']}" for x in entrees}
    for cle, a in articles.items():
        if a["média"] != media or not a.get("present_dans_flux"):
            continue
        if cle not in ids_courants:
            a["present_dans_flux"] = False
            premiere = datetime.fromisoformat(a["premiere_vue"])
            duree_min = (ts - premiere).total_seconds() / 60
            heure_pub = datetime.fromisoformat(a["date_publication"]).hour
            s["durees_par_heure"][str(heure_pub)].append(round(duree_min, 1))

    if resultat["avertissement"]:
        avertissements.append((media, resultat["avertissement"]))
        log(f"  [ATTENTION] {media} : {resultat['avertissement']}",
              file=sys.stderr)
    resume = (f"  {media}: {len(entrees)} articles dans le flux, "
              f"{nb_nouveaux} nouveaux")
    if nb_doublons:
        resume += (f" ; {nb_doublons} doublon(s) déjà traité(s) par "
                   f"une autre source (RSS, sitemap ou autre flux)")
    log(resume)
    journaliser_execution(media, url, len(entrees), nb_nouveaux, "ok",
                          type_source=type_source)


# ===============================================================
# v32 : SOURCES PRIORITAIRES (scrapées avant tout le reste)
# ===============================================================
def scraping_sources_prioritaires(limite=None, etat=None):
    """v32 : scrape les sources PRIORITAIRES de CONFIG avant le reste.

    CONFIG["sources_prioritaires"] : liste de dicts {date, media, cas,
    url} ; l'ordre de la liste = ordre de priorité (les plus récentes
    d'abord). Lancée au début de la phase 2 d'un passage, au début
    de rattraper_scraping_en_attente (touche « s »,
    --scrape-en-attente) et en CLI --priorites.

    - URLs sans schéma : https:// ajouté ; doublons ignorés.
    - Une URL déjà au cache etat["pages_scrapees"] (scrapée avec
      succès OU sortie avec un statut de page, ex. « échec
      extraction (contenu trop court) ») n'est JAMAIS re-scrapée.
    - Une erreur ErreurFlux (réseau/serveur) ne passe PAS au cache :
      elle est comptée dans etat["prioritaires_echecs"] et retentée
      à l'appel suivant, jusqu'à max_echecs_avant_abandon (bloc
      scraping) ; ensuite la source est abandonnée (plus retentée).
    - Avertissement si l'URL n'a pas de chemin (page d'accueil) :
      l'extraction ne donnera probablement rien d'utile.
    - Succès : cache + journal scraping + ligne dans sources_parsees.csv
      (NLP complet via parser_page : commune(s), acteur(s), action,
      événement, score cas, critères cas, date dernier scoring).
    - Échec : journal des erreurs + journal scraping + ligne de
      statut dans sources_parsees.csv.
    - `limite` : nombre max de sources traitées à cet appel (None =
      toutes). L'état n'est PAS sauvegardé ici : l'appelant le fait.
    Retourne (nb_ok, nb_err).
    """
    sources = CONFIG.get("sources_prioritaires") or []
    if not sources:
        return 0, 0
    if etat is None:
        etat = charger_etat(CONFIG["fichier_etat"])
    cfg = CONFIG["scraping"]
    cache = etat.setdefault("pages_scrapees", {})
    echecs_url = etat.setdefault("prioritaires_echecs", {})
    nb_max_echecs = cfg.get("max_echecs_avant_abandon", 5)

    # sélection : schéma ajouté, doublons et cache écartés,
    # sources abandonnées (trop d'échecs) écartées
    a_faire, vues = [], set()
    for s in sources:
        if not isinstance(s, dict):
            continue
        url = (s.get("url") or "").strip()
        if not url:
            continue
        if not re.match(r"^https?://", url):
            url = "https://" + url
        if url in vues:
            continue
        vues.add(url)
        if url in cache:
            continue                        # déjà scrapée : jamais refaite
        if echecs_url.get(url, 0) >= nb_max_echecs:
            continue                        # abandonnée
        a_faire.append((url, s))
    if limite is not None and limite > 0:
        a_faire = a_faire[:limite]
    if not a_faire:
        return 0, 0

    log(f"[PRIORITÉ] scraping de {len(a_faire)} source(s) prioritaire(s) "
          f"avant le reste...")
    pages, nb_ok, nb_err = [], 0, 0
    for url, s in a_faire:
        media = (s.get("media") or "").strip()
        cas = (s.get("cas") or "").strip()
        log(f"  [PRIORITÉ] {media} : {cas[:90]}")
        if not re.search(r"^https?://[^/]+/.+", url):
            log("    [ATTENTION] URL sans chemin (page d'accueil ?) : "
                "remplacez par l'URL de l'article dans CONFIG "
                "sources_prioritaires.", file=sys.stderr)
        temporisation_aleatoire(cfg.get("delai_avant_scrape_s_min", 1.0),
                                cfg.get("delai_avant_scrape_s_max", 3.0),
                                raison="avant scrape prioritaire")
        try:
            page = parser_page(url, media or None)
        except ErreurFlux as e:
            echecs_url[url] = echecs_url.get(url, 0) + 1
            aband = echecs_url[url] >= nb_max_echecs
            nb_err += 1
            log(f"  [PRIORITÉ ERREUR] {media} : {e.diagnostic} "
                f"(tentative {echecs_url[url]}/{nb_max_echecs}"
                + (", abandon)" if aband else ")"), file=sys.stderr)
            journaliser_erreur({"média": media, "url": url}, e,
                               cible="page détail")
            journaliser_scraping(media, url, f"erreur : {e.diagnostic}", 0)
            statut_err = (f"erreur prioritaire (tentative "
                          f"{echecs_url[url]}) : {e.diagnostic}")
            pages.append({"type source": "web article",
                          "date heure scraping (UTC)": iso(maintenant()),
                          "Média": media or "inconnu", "URL": url,
                          "statut contenu (page)": statut_err})
            continue
        statut = page["statut contenu (page)"]
        cache[url] = {"scrapee_le": iso(maintenant()),
                      "statut": statut,
                      "colonnes": [page["titre (page)"],
                                   page["sous-titre (page)"],
                                   page["contenu (page)"], statut,
                                   page["taille titre page (caractères)"],
                                   page["taille sous-titre page (caractères)"],
                                   page["taille contenu page (caractères)"],
                                   page["commune(s)"], page["acteur(s)"],
                                   page["action"], page["événement"],
                                   page["score cas"], page["critères cas"]]}
        echecs_url.pop(url, None)       # succès : compteur remis à zéro
        nb_ok += 1
        log(f"  [PRIORITÉ OK] {media} [{statut}] : "
              f"{page['titre (page)'][:70]}")
        journaliser_scraping(media, url, statut,
                             page["taille contenu page (caractères)"],
                             page=page)
        pages.append(page)
    if pages:
        ecrire_pages_csv(CONFIG["fichier_csv_pages"], pages)
    log(f"[PRIORITÉ] {nb_ok} source(s) prioritaire(s) scrapée(s) "
          f"({nb_err} en erreur)")
    return nb_ok, nb_err


# ===============================================================
# PHASE 2 : scraping des pages (au fil de l'eau, après le bloc RSS)
# ===============================================================
def phase_scraping(cibles_scrap, nouvelles_lignes, etat):
    """Scrape les pages ciblées une par une, avec temporisations.

    Ordre de traitement :
    0. sources prioritaires (v32 : CONFIG sources_prioritaires,
       l'ordre de la liste = priorité) AVANT tout le reste
    1. retentatives des pages en erreur (file etat["pages_en_erreur"])
    2. nouvelles pages ciblées (si pas déjà scrapées avec succès)

    Remplit les colonnes scraping des lignes concernées de nouvelles_lignes.
    """
    cfg = CONFIG["scraping"]
    cache = etat.setdefault("pages_scrapees", {})

    # -- 0. v32 : sources prioritaires avant tout le reste --
    scraping_sources_prioritaires(etat=etat)

    # -- 1. retentatives --
    file_err = etat.setdefault("pages_en_erreur", {})
    a_retester = [u for u, info in file_err.items()
                  if not info.get("abandonne")]
    if a_retester:
        log(f"  [PHASE SCRAPING] retentative de {len(a_retester)} "
              f"page(s) en erreur...")
    for url in a_retester:
        info = file_err[url]
        resultat = scraper_vers_colonnes(url, info.get("média", ""), etat)
        if url in cache:
            # succès de la retentative : sort de la file
            del file_err[url]
            log(f"    [RETRY OK] {url[:80]}")

    # -- 2. nouvelles pages ciblées --
    if cibles_scrap:
        log(f"  [PHASE SCRAPING] {len(cibles_scrap)} nouvelle(s) page(s) "
              f"à scraper...")
    vus = set()
    for media, url, idx_ligne in cibles_scrap:
        # déjà scrapée avec succès (ce passage ou un précédent) -> cache
        if url in cache:
            # v20 : 13 colonnes ; les caches v10-v19 n'en ont que 11
            colonnes_cache = (cache[url]["colonnes"] + ["", ""])[:13]
            nouvelles_lignes[idx_ligne][10:23] = colonnes_cache
            # v31 : date du dernier scoring = date du scrape en cache
            nouvelles_lignes[idx_ligne][len(ENTETES_ARTICLES) - 1] = (
                cache[url].get("scrapee_le", "")[:19].replace("T", " "))
            continue
        # même URL en double dans ce passage : la 1re occurrence suffit
        if url in vus:
            continue
        vus.add(url)
        resultat = scraper_vers_colonnes(url, media, etat)
        if len(resultat) == 13:      # succès : 13 colonnes scraping (v20)
            nouvelles_lignes[idx_ligne][10:23] = resultat
            # v31 : le scrape vient de re-scorer la page sur son contenu
            nouvelles_lignes[idx_ligne][len(ENTETES_ARTICLES) - 1] = (
                cache[url].get("scrapee_le", "")[:19].replace("T", " ")
                if url in cache else date_scoring())
        else:                       # échec : 7 colonnes seules, les
                                    # attributs RSS (communes...) sont
                                    # conservés (v04 : corrige le bug de
                                    # ligne rétrécie à 16 colonnes) ;
                                    # score/critères RSS conservés (v20)
            nouvelles_lignes[idx_ligne][10:17] = resultat


def renforcer_urls_articles(etat, chemin_csv=None):
    """v25 : blinde la déduplication avec les URLs déjà dans le CSV.

    L'index urls_articles (dédup inter-sources, v12) vit dans le
    fichier d'état ; si celui-ci a des trous (interruption avant
    sauvegarde, état perdu, exécutions de versions différentes en
    parallèle), les articles encore présents dans les flux sont
    re-détectés comme nouveaux et réécrits ; l'ordre d'intégration
    variant d'un lancement à l'autre, deux pre-sources peuvent
    alors écrire la même URL à des jours différents. Correctif : au
    démarrage du polling, toute URL du CSV des articles absente de
    l'index y est ajoutée -> un article déjà enregistré n'est jamais
    ré-ajouté, quoi qu'il arrive à l'état. Retourne le nombre d'URLs
    ajoutées.
    """
    chemin = chemin_csv or CONFIG["fichier_csv_articles"]
    if not os.path.exists(chemin):
        return 0
    try:
        with open(chemin, newline="", encoding="utf-8-sig") as f:
            lecteur = list(csv.reader(f, delimiter=SEP_CSV))
    except OSError:
        return 0
    if len(lecteur) < 2:
        return 0
    entetes, lignes = lecteur[0], lecteur[1:]
    idx = {h: i for i, h in enumerate(entetes)}
    i_url = idx.get("URL de la page de détail")
    if i_url is None:
        return 0
    urls_articles = etat.setdefault("urls_articles", {})
    nb = 0
    for ligne in lignes:
        if i_url >= len(ligne) or not ligne[i_url]:
            continue
        url_norm = normaliser_url_article(ligne[i_url])
        if url_norm and url_norm not in urls_articles:
            urls_articles[url_norm] = "CSV (historique)"
            nb += 1
    return nb


def dedupliquer_articles_csv(chemin_csv=None):
    """v25 : supprime les lignes en doublon du CSV des articles.

    Doublon = même URL de page de détail (normalisée : http/https,
    www, slash final, paramètres de traçage ignorés) ; la PREMIÈRE
    occurrence (la plus ancienne en haut de fichier) est conservée
    telle quelle, y compris son flag cas réel, ses scores et ses
    attributs ; les suivantes sont supprimées. Les lignes sans URL
    sont conservées. Écriture atomique, en-têtes inchangés.
    Retourne 0 si OK, 1 si erreur.
    """
    chemin = chemin_csv or CONFIG["fichier_csv_articles"]
    if not os.path.exists(chemin):
        log(f"[DÉDOUBLONNAGE] fichier introuvable : {chemin}",
            file=sys.stderr)
        return 1
    try:
        with open(chemin, newline="", encoding="utf-8-sig") as f:
            lecteur = list(csv.reader(f, delimiter=SEP_CSV))
    except OSError as exc:
        log(f"[DÉDOUBLONNAGE] lecture impossible : "
            f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    if len(lecteur) < 2:
        log(f"[DÉDOUBLONNAGE] {chemin} vide : rien à faire")
        return 0
    entetes, lignes = lecteur[0], lecteur[1:]
    idx = {h: i for i, h in enumerate(entetes)}
    i_url = idx.get("URL de la page de détail")
    if i_url is None:
        log(f"[DÉDOUBLONNAGE] colonne « URL de la page de détail » "
            f"absente de {chemin} : abandon", file=sys.stderr)
        return 1
    vues, gardees, supprimes = {}, [], 0
    for ligne in lignes:
        url = ligne[i_url] if i_url < len(ligne) else ""
        url_norm = normaliser_url_article(url)
        if not url_norm or url_norm not in vues:
            if url_norm:
                vues[url_norm] = ligne
            gardees.append(ligne)
        else:
            supprimes += 1
            premiere = vues[url_norm]
            m1 = premiere[idx["Média"]] if "Média" in idx and idx["Média"] < len(premiere) else "?"
            m2 = ligne[idx["Média"]] if "Média" in idx and idx["Média"] < len(ligne) else "?"
            log(f"  [DOUBLON] {m2} : ligne supprimée, déjà enregistrée "
                f"par {m1} : {url[:90]}")
    if not supprimes:
        log(f"[DÉDOUBLONNAGE] {chemin} : aucun doublon "
            f"({len(lignes)} ligne(s))")
        return 0
    tmp = chemin + ".tmp"
    try:
        with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=SEP_CSV)
            w.writerow(entetes)
            w.writerows(gardees)
        os.replace(tmp, chemin)
    except OSError as exc:
        log(f"[DÉDOUBLONNAGE] écriture impossible "
            f"({type(exc).__name__}: {exc}) : fichier NON modifié",
            file=sys.stderr)
        return 1
    log(f"[DÉDOUBLONNAGE] {chemin} : {supprimes} doublon(s) supprimé(s) "
        f"sur {len(lignes)} ligne(s), {len(gardees)} conservée(s) "
        f"(première occurrence = la plus ancienne, conservée intacte)")
    return 0


def passage(etat, scraping_actif=False):
    """Un passage de polling (phase RSS puis phase scraping).

    Sur interruption (Ctrl+C) pendant le passage, les nouveaux articles
    sont retirés de l'état (rollback) : leurs lignes CSV n'ont pas encore
    été écrites, ils seront donc redétectés au prochain lancement au
    lieu d'être perdus. Le cache des pages déjà scrapées est conservé :
    le ré-scrapage après relance est immédiat.
    """
    nouvelles_lignes, erreurs, avertissements, cibles_scrap = [], [], [], []
    cles_ajoutees = []  # clés des articles nouveaux de CE passage

    try:
        # ---- PHASE 1 : tous les flux RSS, en bloc (parallèle) ----
        # ---- PHASE 1 : tous les flux RSS + sitemaps, en bloc (parallèle)
        sources = CONFIG["flux"] + CONFIG.get("sitemaps", [])
        log("  [PHASE RSS + SITEMAPS] interrogation des sources...")
        with ThreadPoolExecutor(max_workers=CONFIG["threads_max"]) as pool:
            futures = [pool.submit(lire_source, source)
                       for source in sources]
            for fut in as_completed(futures):
                integrer_resultat(fut.result(), etat, nouvelles_lignes,
                                  erreurs, avertissements, cibles_scrap,
                                  cles_ajoutees)

        # ---- REPRISES (v08) : re-poller les flux en échec sans attendre
        # le passage suivant ; si la connexion est revenue, le batch est
        # sauvé ici ; sinon l'erreur est journalisée une seule fois ----
        nb_reprises = max(0, CONFIG.get("nb_reprises_par_passage", 2))
        delai_rep = max(0, CONFIG.get("delai_reprise_s", 30))
        for no in range(1, nb_reprises + 1):
            if not erreurs:
                break
            log(f"  [REPRISE {no}/{nb_reprises}] {len(erreurs)} flux "
                  f"en échec : nouvelle tentative dans {delai_rep} s...")
            time.sleep(delai_rep)
            fluxs_en_echec = [f for f, _ in erreurs]
            erreurs = []
            with ThreadPoolExecutor(max_workers=CONFIG["threads_max"]) as pool:
                futures = [pool.submit(lire_source, source)
                           for source in fluxs_en_echec]
                for fut in as_completed(futures):
                    integrer_resultat(fut.result(), etat, nouvelles_lignes,
                                      erreurs, avertissements, cibles_scrap,
                                      cles_ajoutees)
        for flux, err in erreurs:
            journaliser_erreur(flux, err, cible="flux RSS")

        # ---- PHASE 2 : scraping des pages, au fil de l'eau ----
        if scraping_actif and CONFIG.get("scraping", {}).get("activer"):
            phase_scraping(cibles_scrap, nouvelles_lignes, etat)

        # ---- écritures ----
        if nouvelles_lignes:
            ecrire_article_csv(CONFIG["fichier_csv_articles"], nouvelles_lignes)
    except KeyboardInterrupt:
        # interruption avant l'écriture du CSV : retirer les articles
        # de l'état pour qu'ils soient redétectés au prochain passage
        for cle in cles_ajoutees:
            etat["articles"].pop(cle, None)
        log(f"    [INTERRUPTION] {len(cles_ajoutees)} article(s) non "
              f"enregistré(s) : ils seront redétectés au prochain lancement.",
              file=sys.stderr)
        raise
    except Exception as exc:
        # erreur inattendue (interne ou réseau au-delà des retries) :
        # même rollback pour ne pas perdre les articles non écrits, la
        # boucle principale reprendra au prochain passage (v05)
        for cle in cles_ajoutees:
            etat["articles"].pop(cle, None)
        log(f"    [ERREUR PASSAGE] {type(exc).__name__}: {exc}",
              file=sys.stderr)
        if isinstance(exc, OSError):
            log("    l'écriture d'un fichier a échoué : disque ou "
                  "dossier inaccessible, ou fichier CSV ouvert dans "
                  "Excel/un autre logiciel ? Fermez le fichier et "
                  "vérifiez que le disque est bien connecté.",
                  file=sys.stderr)
        log(f"    {len(cles_ajoutees)} article(s) non enregistré(s) : "
              f"ils seront redétectés au prochain passage.",
              file=sys.stderr)
        raise

    etat["_nb_polls"] = etat.get("_nb_polls", 0) + 1
    nb_polls = max(etat["_nb_polls"], 1)
    for media, s in etat["stats_flux"].items():
        s["freq_par_heure"] = s.get("freq_par_heure", {})
        for h in range(24):
            nb = s["pub_par_heure"].get(str(h), 0)
            s["freq_par_heure"][str(h)] = round(
                nb / (nb_polls * CONFIG["intervalle_minutes"] / 60), 4)
    ecrire_stats_csv(CONFIG["fichier_csv_stats"], etat)
    log(f"-> {len(nouvelles_lignes)} nouveaux article(s), "
          f"{len(erreurs)} erreur(s), {len(avertissements)} avertissement(s)")


# ================================================================
# RATTRAPAGE : --scrape-en-attente
# ================================================================
def rattraper_scraping_en_attente(media_filtre=None, limite=None,
                                  inclure_non_cibles=False, etat=None):
    """Scrape les articles non scrapés de articles_presources.csv.

    Statuts rattrapés :
    - « en attente de scraping »
    - « erreur (tentative N) : ... », sauf si la page a été abandonnée
      (max_echecs_avant_abandon atteint)
    - v28 (si `inclure_non_cibles`, touche « s » de l'attente) : lignes
      jamais ciblées par le scraping d'un passage (média hors liste,
      boucle sans --once) : statut vide ou « non scrapé », sans
      contenu de page, URL jamais au cache des pages scrapées.

    Chaque page scrapée subit AUSSI le traitement NLP complet
    (commune(s), acteur(s), action, événement, score cas, critères
    cas) : les colonnes sont mises à jour en place dans le CSV.

    `limite` (v28) : nombre MAX de lignes traitées ; ce sont les plus
    récentes (fin de fichier) qui sont retenues, traitées dans l'ordre
    du fichier. None = tout.
    `media_filtre` : limite le rattrapage à ce média (--media).
    `etat` : état déjà chargé (appel depuis la boucle du main, touche
    « s ») ; sinon chargé depuis le disque. L'état (cache des pages,
    file d'erreurs) est sauvegardé en fin de traitement.
    Retourne 0 si tout va bien, 1 si le CSV est introuvable.
    v32 : le rattrapage COMMENCE par les SOURCES PRIORITAIRES
    (scraping_sources_prioritaires), traitées même si le CSV est
    absent ou vide.
    """
    # v32 : d'abord les sources prioritaires (avant tout test de
    # fichier) ; l'état est chargé ici s'il ne l'est pas déjà
    if etat is None:
        etat = charger_etat(CONFIG["fichier_etat"])
    nb_ok_pri, nb_err_pri = scraping_sources_prioritaires(etat=etat)
    chemin = CONFIG["fichier_csv_articles"]
    if not os.path.exists(chemin):
        log(f"Aucun fichier {chemin} : lancez d'abord le polling RSS.",
              file=sys.stderr)
        if nb_ok_pri or nb_err_pri:
            # v32 : des priorités ont été scrapées : ne pas perdre l'état
            sauver_etat(CONFIG["fichier_etat"], etat)
        return 1
    with open(chemin, newline="", encoding="utf-8-sig") as f:
        lignes = list(csv.reader(f, delimiter=SEP_CSV))
    if len(lignes) < 2:
        log(f"{chemin} est vide : rien à rattraper.")
        return 0
    corps = lignes[1:]
    idx_media = ENTETES_ARTICLES.index("Média")
    idx_url = ENTETES_ARTICLES.index("URL de la page de détail")
    idx_statut = ENTETES_ARTICLES.index("statut contenu (page)")
    idx_contenu_page = ENTETES_ARTICLES.index("contenu (page)")
    # v31 : date du dernier scoring, si la colonne existe dans le CSV
    idx_ds = (lignes[0].index("date dernier scoring (UTC)")
              if "date dernier scoring (UTC)" in lignes[0] else None)

    if etat is None:
        etat = charger_etat(CONFIG["fichier_etat"])
    file_err = etat.setdefault("pages_en_erreur", {})
    # v28 : cache des pages déjà scrapées -> « sources non déjà
    # scrapées » = jamais au cache, sans résultat de page dans le CSV
    cache_pages = etat.setdefault("pages_scrapees", {})

    a_faire = []
    for i, ligne in enumerate(corps):
        if len(ligne) < len(ENTETES_ARTICLES) or not ligne[idx_url]:
            continue
        statut = ligne[idx_statut]
        en_attente = statut == "en attente de scraping"
        en_erreur = (statut.startswith("erreur (tentative")
                     and not file_err.get(ligne[idx_url], {})
                             .get("abandonne", False))
        jamais_faites = (inclure_non_cibles
                         and statut in ("", "non scrapé")
                         and not ligne[idx_contenu_page].strip()
                         and ligne[idx_url] not in cache_pages)
        if not (en_attente or en_erreur or jamais_faites):
            continue
        if media_filtre and ligne[idx_media] != media_filtre:
            continue
        # v33 : les URLs exclues du scraping (replays/vidéos sans
        # texte d'article) ne sont jamais rattrapées, quel que soit
        # leur statut
        if url_exclue_scraping(ligne[idx_url]):
            continue
        a_faire.append(i)

    # v28 : limite -> les plus récentes d'abord (fin de fichier),
    # puis traitement dans l'ordre du fichier
    if limite is not None:
        a_faire = a_faire[-limite:] if limite > 0 else []

    if not a_faire:
        log("Aucune page à rattraper (ni « en attente de scraping », "
              "ni en erreur non abandonnée"
              + (", ni source non scrapée" if inclure_non_cibles else "")
              + ").")
        # v32 : des sources prioritaires ont pu être scrapées plus
        # haut : l'état est sauvegardé avant de sortir
        sauver_etat(CONFIG["fichier_etat"], etat)
        return 0

    log(f"Rattrapage de scraping : {len(a_faire)} ligne(s) à traiter "
          f"dans {chemin}")
    cfg = CONFIG["scraping"]
    resultats_url = {}       # url -> colonnes retournées (7 ou 11)
    for i in a_faire:
        ligne = corps[i]
        media, url = ligne[idx_media], ligne[idx_url]
        if url in resultats_url:
            continue         # même URL : un seul scrape, résultat réutilisé
        resultats_url[url] = scraper_vers_colonnes(url, media, etat)

    # mise à jour des lignes du CSV (toutes les occurrences par URL)
    nb_ok = nb_err = 0
    for i in a_faire:
        ligne = corps[i]
        resultat = resultats_url[ligne[idx_url]]
        if len(resultat) == 13:   # succès : 13 colonnes scraping (v20)
            ligne[10:23] = resultat
            nb_ok += 1
            # v31 : le scrape vient de re-scorer la page : date du
            # dernier scoring mise à jour (celle du scrape en cache)
            if idx_ds is not None:
                if len(ligne) <= idx_ds:
                    ligne.extend([""] * (idx_ds + 1 - len(ligne)))
                ligne[idx_ds] = (cache_pages.get(ligne[idx_url], {})
                                 .get("scrapee_le", "")[:19]
                                 .replace("T", " ") or date_scoring())
        else:                     # échec : statut seul, les attributs
                                   # RSS (communes...) sont conservés
            ligne[10:17] = resultat
            nb_err += 1

    # réécriture du CSV complet, en-têtes inchangés ; les lignes plus
    # courtes que l'en-tête (versions antérieures) sont complétées à
    # droite, le flag cas réel (v21, saisie manuelle) est conservé tel quel
    with open(chemin, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=SEP_CSV)
        w.writerow(ENTETES_ARTICLES)
        cible = len(ENTETES_ARTICLES)
        for ligne in corps:
            if len(ligne) < cible:
                ligne = ligne + [""] * (cible - len(ligne))
            w.writerow(ligne)
    sauver_etat(CONFIG["fichier_etat"], etat)
    log(f"-> {nb_ok} page(s) scrapée(s) avec succès, {nb_err} en erreur "
          f"(elles seront retentées aux prochains rattrapages tant "
          f"qu'elles ne sont pas abandonnées)")
    return 0


# ===============================================================
# COUVERTURE : --couverture (analyse du journal des exécutions)
# ===============================================================
def _tranches_compactes(heures):
    """[0, 1, 2, 7] -> '00h-02h, 07h'."""
    heures = sorted(heures)
    if not heures:
        return ""
    blocs, debut, prec = [], heures[0], heures[0]
    for h in heures[1:]:
        if h == prec + 1:
            prec = h
            continue
        blocs.append((debut, prec))
        debut = prec = h
    blocs.append((debut, prec))
    return ", ".join(f"{a:02d}h" if a == b else f"{a:02d}h-{b:02d}h"
                     for a, b in blocs)


def _jour_semaine(date_str):
    try:
        return JOURS_SEMAINE[datetime.fromisoformat(date_str).weekday()]
    except ValueError:
        return "?"


def afficher_couverture():
    """Analyse le journal des exécutions et mesure la couverture (v07).

    Une seule ligne par média de base (v11) : les flux RSS et sitemaps
    du même média (ex. « Le Monde (Culture) », « Le Monde (sitemap
    news) ») sont regroupés en un seul « Le Monde », avec 2 colonnes
    « Traité RSS » et « Traité Sitemap ». Jours observés, jours
    complets (24 tranches couvertes) et tranches jamais couvertes sont
    leurs unions ; seuls les passages « ok » comptent comme couverture
    (une erreur n'a rien collecté). Détail par jour et média écrit
    dans couverture_presources.csv, avec au final des conseils pour orienter
    les prochaines exécutions vers les tranches et jours non couverts.
    """
    chemin = CONFIG["fichier_journal_executions"]
    if not os.path.exists(chemin):
        log(f"Aucun journal d'exécutions ({chemin}) : lancez d'abord "
              f"le polling.", file=sys.stderr)
        return 1
    with open(chemin, newline="", encoding="utf-8-sig") as f:
        lignes = list(csv.reader(f, delimiter=SEP_CSV))
    if len(lignes) < 2:
        log("Journal des exécutions vide : rien à analyser.")
        return 0
    entetes, corps = lignes[0], lignes[1:]
    i_date = entetes.index("date heure passage (UTC)")
    i_media = entetes.index("Média")
    i_url = entetes.index("URL pre-source") if "URL pre-source" in entetes else -1
    i_heure = entetes.index("heure (UTC)")
    i_statut = entetes.index("statut")
    # v11 : « type pre-source » (journal migré à lancement ; on reste
    # robuste si la colonne manque) : sinon le type est déduit du nom
    # du média ou de l'URL ; v24 : valeurs « Flux RSS » / « Sitemap »
    i_type = entetes.index("type pre-source") if "type pre-source" in entetes else None

    passages, erreurs = {}, {}
    couverture = {}   # média de base -> date (AAAA-MM-JJ) -> {heures couvertes}
    types_membres = {}   # v11 : média de base -> type -> {libellés membres}
    for ligne in corps:
        if len(ligne) <= max(i_date, i_media, i_heure, i_statut):
            continue
        media, date = ligne[i_media], ligne[i_date][:10]
        url = ligne[i_url] if 0 <= i_url < len(ligne) else ""
        if i_type is not None and len(ligne) > i_type:
            type_source = ligne[i_type]
        else:
            type_source = ("Sitemap" if "sitemap" in media.lower()
                           or "sitemap" in url.lower() else "Flux RSS")
        # v11 : une ligne unique par média de base, RSS et sitemaps
        # regroupés (« Le Monde (sitemap news) » -> « Le Monde »)
        base = media_normalise(media)
        types_membres.setdefault(base, {}).setdefault(
            type_source, set()).add(media)
        passages[base] = passages.get(base, 0) + 1
        if ligne[i_statut] == "ok":
            try:
                heure = int(ligne[i_heure])
            except ValueError:
                continue
            couverture.setdefault(base, {}).setdefault(date, set()).add(heure)
        else:
            erreurs[base] = erreurs.get(base, 0) + 1

    medias = sorted(passages)
    if not medias:
        log("Journal vide : rien à analyser.")
        return 0

    log(f"Couverture d'après {chemin} (heures en UTC) :")
    lignes_sortie = []
    for media in medias:
        jours = couverture.get(media, {})
        complets = sorted(d for d, hs in jours.items() if len(hs) == 24)
        heures_couvertes = set()
        for hs in jours.values():
            heures_couvertes |= hs
        jamais = sorted(set(range(24)) - heures_couvertes)
        nb_err = erreurs.get(media, 0)
        # v11 : 2 colonnes « Traité RSS » / « Traité Sitemap » : les
        # membres du média de base, flux RSS d'un côté, sitemap(s) de
        # l'autre ; « non » si le média n'est pas couvert par ce type
        membres = types_membres.get(media, {})
        nb_rss = len(membres.get("Flux RSS") or membres.get("RSS") or ())
        nb_sm = len(membres.get("Sitemap", ()))
        traite_rss = f"oui ({nb_rss} flux)" if nb_rss else "non"
        traite_sitemap = f"oui ({nb_sm} sitemap)" if nb_sm else "non"
        resume = (f"  {media} : {len(jours)} jour(s) observé(s), "
                  f"{len(complets)} complet(s), "
                  f"{nb_err}/{passages[media]} passage(s) en erreur ; "
                  f"Traité Flux RSS : {traite_rss} ; "
                  f"Traité Sitemap : {traite_sitemap}")
        if jamais:
            resume += (f" ; tranches jamais couvertes : "
                      f"{_tranches_compactes(jamais)}")
        log(resume)
        for date in sorted(jours):
            hs = jours[date]
            manquantes = sorted(set(range(24)) - hs)
            lignes_sortie.append([media, date, _jour_semaine(date),
                                  _tranches_compactes(hs),
                                  len(manquantes),
                                  _tranches_compactes(manquantes),
                                  traite_rss, traite_sitemap])

    # conseils globaux : heures couvertes par peu de flux, jours de
    # semaine jamais observés par personne
    faibles = [h for h in range(24)
               if sum(1 for m in medias
                      if any(h in hs
                             for hs in couverture.get(m, {}).values()))
               < len(medias)]
    jours_vus = {_jour_semaine(d)
                 for m in medias for d in couverture.get(m, {})}
    manquants_semaine = [j for j in JOURS_SEMAINE if j not in jours_vus]
    log("\n  [CONSEILS]")
    if faibles:
        log(f"    tranches horaires non couvertes par tous les flux : "
              f"{_tranches_compactes(faibles)} -> lancez le polling "
              f"sur ces heures pour compléter")
    if manquants_semaine:
        log(f"    jours de semaine jamais observés : "
              f"{', '.join(manquants_semaine)} -> lancez le polling "
              f"ces jours-là")
    if not faibles and not manquants_semaine:
        log("    couverture complète : toutes les tranches horaires et "
              "tous les jours observés sont couverts par tous les flux")

    chemin_sortie = CONFIG["fichier_csv_couverture"]
    with open(chemin_sortie, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=SEP_CSV)
        w.writerow(["Média", "date (UTC)", "jour semaine",
                    "tranches couvertes (UTC)",
                    "nb tranches manquantes",
                    "tranches manquantes (UTC)",
                    "Traité Flux RSS", "Traité Sitemap"])
        w.writerows(lignes_sortie)
    log(f"\n  Détail par jour et par média : {chemin_sortie}")
    return 0


# ===============================================================
# PRÉ-VÉRIFICATION : --check
# ===============================================================
def precheck():
    sources = CONFIG["flux"] + CONFIG.get("sitemaps", [])
    log(f"Pré-vérification de {len(sources)} sources "
          f"({len(CONFIG['flux'])} flux RSS, {len(CONFIG.get('sitemaps', []))} "
          f"sitemaps ; retries={CONFIG['retries']}, "
          f"timeout={CONFIG['timeout_http']} s, "
          f"threads={CONFIG['threads_max']})...\n")
    ok = echecs = vides = 0
    with ThreadPoolExecutor(max_workers=CONFIG["threads_max"]) as pool:
        resultats = [pool.submit(lire_source, s) for s in sources]
        for fut in as_completed(resultats):
            r = fut.result()
            media = r["flux"]["média"]
            if r["erreur"]:
                echecs += 1
                log(f"  [ECHEC] {media:<32} {r['erreur'].diagnostic}")
                log(f"          URL : {r['flux']['url']}")
            elif not r["entrees"]:
                vides += 1
                log(f"  [VIDE]  {media:<32} {r['avertissement']}")
            else:
                ok += 1
                log(f"  [OK]    {media:<32} {len(r['entrees'])} articles")
    log(f"\nBilan : {ok} OK, {vides} vides, {echecs} en échec "
          f"sur {len(sources)} sources")
    if echecs:
        log("Corrigez ou commentez les flux en échec dans CONFIG avant de "
              "lancer le polling. Les erreurs réseau transitoires n'empêchent "
              "pas les autres flux d'être pollés.")
        return 1
    log("Tous les flux répondent : vous pouvez lancer le polling.")
    return 0


# ===============================================================
# MAIN
# ===============================================================
def main():
    # v36 : bannière de version TOUT DE SUITE : permet de vérifier en
    # 1re ligne de log que LE FICHIER EXÉCUTÉ est bien à jour (les
    # symptômes « scrape replay BFM » / « field limit » / « menu
    # perdu » étaient ceux de versions antérieures encore en place)
    log(f"[DÉMARRAGE] poller_sources.py {VERSION}")
    preparer_dossiers()   # output/ et monitoring/ créés avant tout usage
    ap = argparse.ArgumentParser(
        description=f"Poller sources libertés culturelles ({VERSION})")
    ap.add_argument("--version", action="version", version=VERSION,
                    help="afficher la version et sortir")
    ap.add_argument("--once", action="store_true", help="un seul passage")
    ap.add_argument("--mise-en-attente", action="store_true",
                    dest="mise_en_attente",
                    help="v29 : démarrer en boucle SANS passage au "
                         "lancement (comportement par défaut sans "
                         "aucun paramètre) : le 1er passage part à "
                         "l'échéance de l'intervalle, ou tout de suite "
                         "par la touche « r »")
    ap.add_argument("--immediat", action="store_true",
                    help="v29 : lancer le 1er passage immédiatement "
                         "au démarrage (comportement des versions "
                         "antérieures)")
    ap.add_argument("--check", action="store_true",
                    help="vérifier tous les flux et sortir (avant lancement)")
    ap.add_argument("--scrape-en-attente", action="store_true",
                    dest="scrape_en_attente",
                    help="rattraper les pages marquées « en attente de "
                         "scraping » (ou en erreur non abandonnée) dans "
                         "articles_presources.csv, après un polling sans --once ; "
                         "--media limite à un média")
    ap.add_argument("--priorites", action="store_true",
                    help="v32 : scraper uniquement les sources "
                         "PRIORITAIRES de CONFIG (sources_prioritaires, "
                         "celles déjà au cache ne sont pas re-scrapées), "
                         "puis sortir")
    ap.add_argument("--couverture", action="store_true",
                    help="analyser le journal des exécutions "
                         "(monitoring/executions_presources.csv) : jours et "
                         "tranches horaires couverts par pre-source, conseils "
                         "pour compléter la couverture ; écrit "
                         "monitoring/couverture_presources.csv")
    ap.add_argument("--hours", type=float, default=None,
                    help="durée max d'exécution en heures")
    ap.add_argument("--urls", nargs="+", metavar="URL",
                    help="parser directement une ou plusieurs pages "
                         "d'articles, sans polling RSS")
    ap.add_argument("--parse-local", nargs="?", const="", default=None,
                    dest="parse_local", metavar="FICHIER",
                    help="re-extrait localement, sans réseau ni scraping, "
                         "les attributs commune(s), acteur(s), action, "
                         "événement d'un CSV (défaut : les DEUX CSV de "
                         "sortie, articles_presources.csv puis "
                         "sources_parsees.csv ; format détecté "
                         "automatiquement ; --urls URL... limite le "
                         "re-traitement à ces URLs)")
    ap.add_argument("--score-presources", nargs="?", const="", default=None,
                    dest="score_presources", metavar="FICHIER",
                    help="v24 : score les PRE-SOURCES (texte RSS = titre + "
                         "contenu du flux) avec les mêmes critères de "
                         "scoring, SANS scraping ni réseau ; ne remplit "
                         "que les colonnes score pre-source / critères "
                         "pre-source du CSV des articles (défaut : "
                         "articles_presources.csv) ; --urls URL... "
                         "limite le scoring à ces URLs")
    ap.add_argument("--dedup", action="store_true",
                    help="v25 : supprimer les lignes en doublon du CSV "
                         "des articles (même URL de page, la 1re "
                         "occurrence conservée intacte, y compris flag "
                         "cas réel et scores) ; à lancer après chaque "
                         "interruption anormale ou perte de l'état")
    ap.add_argument("--sans-nlp", action="store_true", dest="sans_nlp",
                    help="désactive l'extraction NLP/regexp pour ce "
                         "lancement (attributs laissés vides), que le "
                         "scraping soit web ou local")
    ap.add_argument("--urls-fichier", default=None, metavar="FICHIER",
                    help="lire les URLs depuis un fichier texte (une par "
                         "ligne, # pour commenter) : évite les problèmes "
                         "de guillemets/copier-coller du shell")
    ap.add_argument("--urls-reference", default=None, metavar="FICHIER",
                    help="charger les URLs à parser depuis un fichier de "
                         "référence Python (ReferenceData.cas : cas -> "
                         "medias + urls_complementaires) ; le média de "
                         "chaque URL est appliqué automatiquement")
    ap.add_argument("--cas", nargs="+", default=None, metavar="CAS",
                    help="cases à traiter parmi --urls-reference "
                         "(ex. --cas C1 C3 ; défaut : toutes)")
    ap.add_argument("--media", default=None,
                    help="média à forcer pour --urls (sinon déduit du domaine)")
    args = ap.parse_args()

    # v18 : chaque lancement est enregistré dans le log mensuel avec sa
    # ligne de commande complète (historique des opérations)
    log(f"[OPÉRATION] {' '.join(sys.argv[1:]) or '(aucun paramètre : mise en attente)'}")

    # v17 : interrupteur NLP global pour ce lancement (scraping web,
    # fichiers locaux, re-parse local et polling)
    # v18 : NLP coupe via moteur_scoring (moteur partage)
    if args.sans_nlp:
        moteur_scoring.desactiver()
        log("[NLP OFF] extraction commune(s) / acteur(s) / action / "
            "événement désactivée pour ce lancement (--sans-nlp)")

    # mode re-parse local (v17) : sans réseau ni scraping ; les --urls
    # éventuelles deviennent un filtre (elles ne sont PAS scrapées) ;
    # v18 : sans fichier explicite, les DEUX CSV de sortie sont
    # re-traités (articles puis sources_parsees)
    if args.parse_local is not None:
        sys.exit(reextraire_attributs_csv(args.parse_local or None,
                                          urls_filtre=args.urls))

    # mode scoring des pre-sources (v24) : texte RSS uniquement, sans
    # réseau ni scraping ; ne touche QUE score/critères pre-source
    if args.score_presources is not None:
        sys.exit(score_pre_sources_csv(args.score_presources or None,
                                       urls_filtre=args.urls))

    # v25 : nettoyage des doublons du CSV des articles (garder la
    # première occurrence de chaque URL, supprimer les suivantes)
    if args.dedup:
        sys.exit(dedupliquer_articles_csv())

    # mode parsing direct : pas de flux RSS, pas d'état persistant
    if args.urls_reference:
        cas_demandes = set(args.cas) if args.cas else None
        entrees_ref = charger_urls_reference(args.urls_reference,
                                             cas_filtre=cas_demandes)
        if entrees_ref:
            cas_present = sorted({c for c, _, _ in entrees_ref})
            log(f"Référence {args.urls_reference} : "
                f"{len(entrees_ref)} URL(s) à parser "
                f"(cas {', '.join(cas_present)})")
            # v15 : média de chaque URL depuis le fichier de référence
            medias_map = {normaliser_url_article(url): media
                          for cas, media, url in entrees_ref}
            parser_urls([url for _, _, url in entrees_ref],
                        media=args.media, media_par_url=medias_map)
        return
    if args.urls_fichier:
        urls = []
        with open(args.urls_fichier, encoding="utf-8") as f:
            for ligne in f:
                ligne = ligne.strip()
                if ligne and not ligne.startswith("#"):
                    urls.append(ligne)
        parser_urls(urls, media=args.media)
        return
    if args.urls:
        parser_urls(args.urls, media=args.media)
        return

    if args.check:
        sys.exit(precheck())

    if args.scrape_en_attente:
        sys.exit(rattraper_scraping_en_attente(media_filtre=args.media))

    if args.priorites:
        etat_pri = charger_etat(CONFIG["fichier_etat"])
        nb_ok, nb_err = scraping_sources_prioritaires(etat=etat_pri)
        try:
            sauver_etat(CONFIG["fichier_etat"], etat_pri)
        except OSError as e:
            log(f"[ÉTAT NON SAUVÉ] {type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(1 if nb_err else 0)

    if args.couverture:
        sys.exit(afficher_couverture())

    etat = charger_etat(CONFIG["fichier_etat"])
    # v25 : l'index de déduplication est renforcé avec les URLs déjà
    # présentes dans le CSV des articles (immunise contre les trous du
    # fichier d'état : un article déjà enregistré n'est jamais ré-écrit)
    nb_renforce = renforcer_urls_articles(etat)
    if nb_renforce:
        log(f"[DÉDOUBLONNAGE] {nb_renforce} URL(s) du CSV ajoutée(s) à "
            f"l'index anti-doublons de l'état")
    intervalle = CONFIG["intervalle_minutes"] * 60
    debut = time.time()

    # surveillance réseau parallèle (v09) : alerte KO/OK dans les logs
    arret_reseau = threading.Event()
    if CONFIG.get("surveillance_reseau", {}).get("activer", True):
        thread_reseau = threading.Thread(
            target=surveiller_reseau, args=(arret_reseau,),
            daemon=True, name="surveillance-reseau")
        thread_reseau.start()

    # v27 à v30 : écoute clavier pendant l'attente (menu de pause) :
    # « r » (relancer le passage immédiatement), « a » (arrêt propre),
    # « s » (scraping à la demande des sources non déjà scrapées,
    # suivi du traitement NLP complet), « h » (v30 : poll 24 h),
    # « o » (v30 : un seul passage puis arrêt), « u » (v30 : scraper
    # une liste d'URLs saisies, NLP + scoring inclus) ; uniquement en
    # boucle continue et sur un terminal interactif
    clavier_relance = threading.Event()
    clavier_arret = threading.Event()
    clavier_scrap = threading.Event()
    clavier_poll24 = threading.Event()
    clavier_once = threading.Event()
    clavier_urls = threading.Event()
    arret_clavier = threading.Event()   # v28 : dédié au thread clavier
    thread_clavier = None
    # v30 : menu de pause : touche -> [événement, action libellée]
    clavier_touches = {
        "r": (clavier_relance, "relance du passage"),
        "a": (clavier_arret, "arrêt demandé"),
        "s": (clavier_scrap, "scraping à la demande"),
        "h": (clavier_poll24, "poll 24 h"),
        "o": (clavier_once, "un seul passage puis arrêt"),
        "u": (clavier_urls, "scraping d'une liste d'URLs saisies"),
    }

    def demarrer_ecoute_clavier():
        """(Re)démarre l'écoute des touches du menu (v28-v30 : le prompt
        des touches « s »/« u » arrête temporairement l'écoute pour
        rendre la ligne de commande au terminal, puis elle reprend)."""
        arret_clavier.clear()
        t = threading.Thread(
            target=ecouter_clavier,
            args=(clavier_touches, arret_clavier),
            daemon=True, name="clavier-menu")
        t.start()
        return t

    def lire_nombre_scrap(defaut=20):
        """v28 : lit au clavier le nombre de sources à scraper (Entrée =
        défaut 20, 0 ou négatif = annuler) ; appelé après arrêt de
        l'écoute touche par touche (terminal rendu au mode ligne)."""
        try:
            reponse = input(f"  [TOUCHE s] nombre de sources à scraper "
                            f"(Entrée = {defaut}, 0 = annuler) : ")
        except EOFError:
            print()          # entrée fermée : défaut, sans bloquer
            return defaut
        reponse = reponse.strip()
        if not reponse:
            return defaut
        try:
            return int(reponse)
        except ValueError:
            log(f"  [TOUCHE s] « {reponse} » n'est pas un nombre : "
                f"{defaut} source(s) seront scrapées")
            return defaut

    def lire_urls_scrap():
        """v30 (touche « u ») : lit au clavier la liste des URLs à
        scraper (une par ligne ; ligne vide = lancer le scraping,
        « 0 » = annuler) ; Retourne [] si annulé ou EOF."""
        urls = []
        print("  [TOUCHE u] URLs à scraper, une par ligne ;")
        print("             ligne vide (Entrée) : lancer le scraping ; "
              "0 : annuler")
        while True:
            try:
                ligne = input("  URL> ").strip()
            except EOFError:
                print()          # entrée fermée : annulation sans bloquer
                return []
            if not ligne:
                return urls
            if ligne == "0":
                return []
            urls.append(ligne)

    def afficher_etat_menu():
        """v36 : retrace ce qui est EN COURS ou PLANIFIÉ puis le menu,
        systématiquement au début de l'attente ET à la fin de chaque
        action interactive (s, u) : la main est toujours rendue
        explicitement, on ne reste jamais « muet » après un scrape ou
        une erreur. Sans terminal interactif, trace de remplacement."""
        heure_fin = (debut + args.hours * 3600
                     if args.hours is not None else None)
        if fin_boucle_t is not None and (heure_fin is None
                                         or fin_boucle_t < heure_fin):
            heure_fin = fin_boucle_t   # v30 : échéance « poll 24 h »
        # trace du prochain lancement, même si le passage a échoué
        # (le délai part de la fin du passage courant)
        prochaine = datetime.fromtimestamp(time.time() + intervalle)
        infos = (f"[PROCHAIN PASSAGE] dans "
                 f"{CONFIG['intervalle_minutes']} min, à "
                 f"{prochaine.strftime('%Y-%m-%d %H:%M:%S')}")
        if heure_fin is not None:
            reste_s = max(0.0, heure_fin - time.time())
            fin = datetime.fromtimestamp(heure_fin)
            infos += (f" ; arrêt programmé dans {int(reste_s // 60)} min "
                      f"(vers {fin.strftime('%Y-%m-%d %H:%M:%S')})")
        log(infos)
        if thread_clavier is not None and thread_clavier.is_alive():
            log("  [MENU] r : passage immédiat ; a : arrêt ; "
                "s : scraper des sources non scrapées (défaut 20) ; "
                "h : poll 24 h ; o : un passage puis arrêt ; "
                "u : scraper des URLs saisies (NLP + scoring)")
        elif thread_clavier is not None:
            log("  [MENU] écoute clavier arrêtée temporairement "
                "(action en cours)")
        else:
            log("  [MENU INDISPONIBLE] terminal non interactif : "
                "attente jusqu'au prochain passage")

    def attendre_entre_passages():
        """v29/v30 : phase d'attente entre deux passages = MENU DE PAUSE
        (touches r/a/s/h/o/u ; sans terminal interactif, attente
        identique à time.sleep(intervalle)). Sert AUSSI de 1re phase
        au démarrage « en mise en attente ». Rend la main au passage
        suivant : échéance de l'intervalle ou touche « r » ; « a »
        (arrêt), « s » (scraping à la demande), « h » (v30 : poll
        24 h), « o » (v30 : un passage puis arrêt) et « u » (v30 :
        scraping d'URLs saisies, NLP + scoring inclus) y sont
        traitées."""
        nonlocal thread_clavier, fin_boucle_t, passage_unique
        afficher_etat_menu()   # v36 : état + menu, à chaque attente
        fin_attente = time.time() + intervalle
        while True:
            # v36 : SELF-HEALING : si le thread d'écoute clavier est
            # mort (crash interne, terminal), il est relancé ici : le
            # menu ne peut plus rester silencieusement indisponible
            if thread_clavier is not None and not thread_clavier.is_alive():
                log("  [MENU] écoute clavier perdue : reprise "
                    "automatique de l'écoute des touches")
                try:
                    thread_clavier = demarrer_ecoute_clavier()
                except Exception:
                    thread_clavier = None
            # v30 : sondage à 0,2 s (et non 1 s) pour fermer la fenêtre
            # pendant laquelle des caractères tapés juste après une
            # touche menu pourraient être mangés par l'écoute ; les
            # résidus sont jetés par vider_tampon_entree()
            if clavier_relance.wait(0.2):
                clavier_relance.clear()
                log("  [TOUCHE r] relance immédiate du passage")
                break
            if clavier_arret.is_set():
                break   # message au prochain sommet de boucle
            if clavier_poll24.is_set():
                clavier_poll24.clear()
                fin_boucle_t = time.time() + 24 * 3600
                fin = datetime.fromtimestamp(fin_boucle_t)
                log(f"  [POLL 24 H] boucle poursuivie jusqu'au "
                    f"{fin.strftime('%Y-%m-%d %H:%M:%S')} : passage "
                    f"immédiat, puis un passage à chaque intervalle, "
                    f"arrêt automatique à l'échéance (état sauvegardé "
                    f"à chaque passage)")
                break
            if clavier_once.is_set():
                clavier_once.clear()
                passage_unique = True
                log("  [UN SEUL PASSAGE] un passage va être exécuté "
                    "immédiatement, puis arrêt propre (état sauvegardé)")
                break
            if clavier_scrap.is_set():
                clavier_scrap.clear()
                # arrêter l'écoute touche par touche : le thread
                # restaure le terminal en sortant (mode ligne)
                arret_clavier.set()
                if thread_clavier is not None:
                    thread_clavier.join(2)
                vider_tampon_entree()   # v30 : touches tapées trop vite
                nb_scrap = lire_nombre_scrap()
                if nb_scrap > 0:
                    log(f"  [SCRAPING À LA DEMANDE] {nb_scrap} "
                        f"source(s) max, les plus récentes d'abord ; "
                        f"scraping + traitement NLP (attributs et "
                        f"score cas) + mise à jour du CSV")
                    # v36 : protégé comme la touche « u » ; une
                    # exception non prévue (lecture CSV, disque...)
                    # ne doit JAMAIS tuer la boucle et le menu
                    try:
                        rattraper_scraping_en_attente(
                            limite=nb_scrap, inclure_non_cibles=True,
                            etat=etat)
                    except Exception as exc:
                        log(f"  [ERREUR SCRAPING À LA DEMANDE] "
                            f"{type(exc).__name__}: {exc} : le menu "
                            f"reprend, le passage planifié est "
                            f"maintenu", file=sys.stderr)
                else:
                    log("  [TOUCHE s] scraping annulé")
                # v36 : jeter les touches tapées PENDANT le scrape,
                # puis reprendre l'écoute et RETRACER état + menu ;
                # l'échéance du prochain passage est RECALÉE depuis
                # la fin de l'action (la retrace reste exacte)
                vider_tampon_entree()
                try:
                    thread_clavier = demarrer_ecoute_clavier()
                except Exception:
                    thread_clavier = None
                fin_attente = time.time() + intervalle
                afficher_etat_menu()
                continue
            if clavier_urls.is_set():
                clavier_urls.clear()
                # arrêter l'écoute touche par touche : le thread
                # restaure le terminal en sortant (mode ligne)
                arret_clavier.set()
                if thread_clavier is not None:
                    thread_clavier.join(2)
                vider_tampon_entree()   # v30 : touches tapées trop vite
                urls_saisies = lire_urls_scrap()
                if urls_saisies:
                    log(f"  [URLS À SCRAPPER] {len(urls_saisies)} URL(s) : "
                        f"scraping + traitement NLP complet (commune(s), "
                        f"acteur(s), action, événement) + scoring cas "
                        f"(comme le mode --urls)")
                    try:
                        parser_urls(urls_saisies)
                    except Exception as exc:
                        log(f"  [ERREUR URLS] {type(exc).__name__}: "
                            f"{exc}", file=sys.stderr)
                else:
                    log("  [TOUCHE u] scraping d'URLs annulé (liste vide)")
                # v36 : jeter les touches tapées PENDANT le scrape,
                # puis reprendre l'écoute et RETRACER état + menu ;
                # l'échéance du prochain passage est RECALÉE depuis
                # la fin de l'action (la retrace reste exacte)
                vider_tampon_entree()
                try:
                    thread_clavier = demarrer_ecoute_clavier()
                except Exception:
                    thread_clavier = None
                fin_attente = time.time() + intervalle
                afficher_etat_menu()
                continue
            if time.time() >= fin_attente:
                break

    if not args.once and sys.stdin is not None and sys.stdin.isatty():
        try:
            thread_clavier = demarrer_ecoute_clavier()
        except Exception as exc:
            log(f"  [CLAVIER INDISPONIBLE] menu de pause désactivé : "
                f"{type(exc).__name__}: {exc}", file=sys.stderr)
            thread_clavier = None

    # v29 : démarrage en mise en attente (défaut sans aucun paramètre) :
    # aucun passage au lancement, la phase d'attente démarre directement
    # (menu r/a/s/h/o/u actif) ; le 1er passage part à l'échéance de
    # l'intervalle, ou tout de suite par « r » ; --immediat restaure le
    # démarrage par un passage immédiat
    # v30 : variables du menu : échéance « poll 24 h » (touche h) et
    # « un seul passage puis arrêt » (touche o)
    fin_boucle_t = None
    passage_unique = False
    premier_passage_differe = (args.mise_en_attente
                               or not (args.immediat or args.once))
    if args.mise_en_attente and args.once:
        log("  [--mise-en-attente ignoré avec --once : un seul passage "
            "immédiat est lancé]", file=sys.stderr)
        premier_passage_differe = False
    if premier_passage_differe:
        log(f"[MISE EN ATTENTE] démarrage SANS passage ; le 1er passage "
            f"partira dans {CONFIG['intervalle_minutes']} min, ou tout "
            f"de suite par la touche « r » [menu : r passage, a arrêt, "
            f"s scraping, h poll 24 h, o un passage, u URLs]")

    try:
        while True:
            # v27 : « a » pressée pendant l'attente ou un passage ->
            # arrêt propre (l'état a été sauvegardé après le dernier
            # passage ; le log final rappelle comment reprendre)
            if clavier_arret.is_set():
                log("[TOUCHE a] arrêt demandé : fin de la boucle. "
                    "Relancez le script pour reprendre (états et cache "
                    "conservés dans monitoring/).")
                break
            # v29 : démarrage en mise en attente -> le 1er passage
            # attend l'échéance de l'intervalle (ou la touche « r ») ;
            # au sommet suivant de la boucle, déroulement normal
            if premier_passage_differe:
                premier_passage_differe = False
                attendre_entre_passages()
                continue
            # v13 : réseau KO au moment de lancer -> passage différé
            # (re-décalé jusqu'au rétablissement), pas de retries brûlés
            attendre_reseau()
            log("passage...")
            try:
                passage(etat, scraping_actif=args.once)
            except Exception as exc:
                # le passage a déjà roulé back ses articles non écrits ;
                # on continue : les erreurs par flux sont déjà journalisées
                log(f"  [ERREUR PASSAGE] {type(exc).__name__}: {exc} : "
                      f"reprise au prochain passage", file=sys.stderr)
            try:
                sauver_etat(CONFIG["fichier_etat"], etat)
            except OSError as exc:
                # disque indisponible : ne pas tuer la boucle, l'état
                # sera sauvegardé au prochain passage réussi (v06)
                log(f"  [ÉTAT NON SAUVÉ] impossible d'écrire "
                      f"{CONFIG['fichier_etat']} : disque ou dossier "
                      f"inaccessible, ou fichier ouvert ? Vérifiez le "
                      f"disque ; les articles déjà vus seront retraités "
                      f"au redémarrage (doublons possibles).",
                      file=sys.stderr)
                log(f"    détail technique : {type(exc).__name__}: {exc}",
                      file=sys.stderr)
            # v27 : « a » pressée pendant le passage -> arrêt propre,
            # l'état vient d'être sauvegardé ; « r » pressée pendant le
            # passage -> le relais est pris par l'attente ci-dessous
            if clavier_arret.is_set():
                log("[TOUCHE a] arrêt demandé : fin de la boucle (état "
                    "sauvegardé). Relancez le script pour reprendre.")
                break
            if args.once or passage_unique:
                if passage_unique and not args.once:
                    log("[PASSAGE UNIQUE] passage terminé : arrêt propre "
                        "(état sauvegardé). Relancez le script pour "
                        "reprendre.")
                break
            heure_fin = (debut + args.hours * 3600
                         if args.hours is not None else None)
            if fin_boucle_t is not None and (heure_fin is None
                                             or fin_boucle_t < heure_fin):
                heure_fin = fin_boucle_t   # v30 : « poll 24 h » (touche h)
            if heure_fin is not None and time.time() > heure_fin:
                log(f"[ARRÊT PROGRAMMÉ] échéance atteinte "
                    f"({datetime.fromtimestamp(heure_fin).strftime('%Y-%m-%d %H:%M:%S')}) "
                    f": arrêt propre (état sauvegardé).")
                break
            # v29/v30 : attente factorisée dans attendre_entre_passages()
            # (menu de pause r/a/s/h/o/u ; sert aussi au démarrage en
            # mise en attente : 1er passage à l'échéance de l'intervalle)
            attendre_entre_passages()
    except KeyboardInterrupt:
        log("\nArrêt demandé (Ctrl+C) : sauvegarde de l'état...")
        try:
            sauver_etat(CONFIG["fichier_etat"], etat)
            log(f"État sauvegardé dans {CONFIG['fichier_etat']}. Relancez le "
                  "script pour reprendre où vous vous étiez arrêté ; les articles "
                  "du passage interrompu (non écrits dans le CSV) seront "
                  "redétectés automatiquement, sans doublon.")
        except OSError as exc:
            log(f"  [ÉTAT NON SAUVÉ] impossible d'écrire "
                  f"{CONFIG['fichier_etat']} : disque ou dossier "
                  f"inaccessible, ou fichier ouvert ? Vérifiez le disque ; "
                  f"les articles déjà vus seront retraités au redémarrage "
                  f"(doublons possibles).", file=sys.stderr)
            log(f"    détail technique : {type(exc).__name__}: {exc}",
                  file=sys.stderr)
    finally:
        arret_reseau.set()   # arrête proprement la surveillance réseau
        arret_clavier.set()  # v28 : arrête proprement l'écoute clavier


if __name__ == "__main__":
    main()