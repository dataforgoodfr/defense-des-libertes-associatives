# -*- coding: utf-8 -*-
"""
Poller « libertés culturelles » : collecte des articles et des pages.

Point d'entrée de la collecte. À chaque passage (toutes les 15 minutes
en boucle) :

  1. lecture des flux actifs de la table `flux` (RSS, sitemap
     d'actualités, recherche Google actualités), en parallèle ;
  2. chaque nouvel article devient une ligne de `pre_sources` (titre,
     résumé, lien), dédoublonnée sur l'URL nettoyée (`url_norm`,
     règles de commun/urls.py) ; les liens Google sont résolus vers
     l'URL de l'article ;
  3. chaque nouvel article est scoré (scoring/nlp_scoring.py) : statut
     de détection, et brouillon de cas pour un cas probable ;
  4. scraping d'une partie des articles en attente : la page devient
     une ligne de `sources`, scorée à son tour (cas confirmé ou non).

Ordre du scraping : articles prioritaires (cas probables), puis pages
à re-scraper, puis les autres des meilleurs scores aux moins bons, en
alternant les médias ; les articles écartés par le score ne sont pas
scrapés ; un média qui bloque le scraping est mis en pause (une page
d'essai par jour). En boucle, les pages en attente sont aussi scrapées
pendant l'attente entre deux passages (rattrapage).

Le réseau est surveillé (passage différé si la connexion tombe), les
flux en échec sont relus en fin de passage. Un menu clavier pilote la
boucle : r passage, s scraping, h polling 24 h, o un passage puis
arrêt, u URLs saisies, a arrêt.

Ce fichier ne contient que le point d'entrée (options de la ligne de
commande, boucle et menu). Le travail est fait par le paquet collecte/,
un module par sujet :

  parametres     réglages (config/poller.toml), version
  outils         dates, traces, téléchargement HTTP, texte, URL d'article
  flux           lecture des flux RSS, sitemaps, Google actualités
  google_news    liens news.google.com : reconnaissance, résolution
  integration    nouveaux articles -> pre_sources
  detection      score de détection pendant la collecte, traces
  pages          lecture d'une page d'article (extraction du contenu)
  sources        scraping d'un article -> sources
  file_scraping  choix des pages à scraper et exécution
  liens_google   liens Google avant scraping (résolution, doublons)
  blocages       médias qui bloquent le scraping
  base           ouverture de la base, état, flux actifs, médias
  journaux       journaux CSV et tables journal_*
  passage        un passage complet
  verification   --check et --couverture
  boucle         boucle de polling, menu clavier, rattrapage
  reseau, clavier  surveillance de la connexion, touches du menu

Traces : console et monitoring/poller_AAAA-MM.log (commun/journal.py).
Historique des versions : docs/historique-versions.md.

Usage :

    uv run python poller_sqlite.py                 # boucle, mise en attente
    uv run python poller_sqlite.py --immediat      # boucle, passage tout de suite
    uv run python poller_sqlite.py --once          # un passage (avec scraping)
    uv run python poller_sqlite.py --check         # vérifier les flux et sortir
    uv run python poller_sqlite.py --scrape-en-attente   # scraper les articles en attente
    uv run python poller_sqlite.py --urls URL...   # scraper des pages données
    uv run python poller_sqlite.py --db CHEMIN     # autre base

Bibliothèque standard uniquement. La base doit exister, au schéma v16
(data_ref/init_base.py pour une base neuve, data_ref/maj_base.py pour
mettre à jour une base existante) : le poller ne crée ni ne migre
rien, il refuse de démarrer sinon.
"""

import argparse
import os
import sys

from scoring import nlp_scoring as NLP_SCORING
from commun import journal as JOURNAL
from collecte.parametres import CONFIG, VERSION
from collecte.outils import log
from collecte.base import charger_etat, ouvrir_db, sauver_etat
from collecte.file_scraping import rattraper_scraping, scraper_urls_directes
from collecte.verification import afficher_couverture, verifier_flux
from collecte.boucle import BouclePolling


def parser_arguments():
    """Options de la ligne de commande (voir --help), puis
    configuration des traces (monitoring/poller_AAAA-MM.log)."""
    ap = argparse.ArgumentParser(
        description=f"Poller SQLite libertés culturelles ({VERSION})")
    ap.add_argument("--version", action="version", version=VERSION,
                    help="afficher la version et sortir")
    ap.add_argument("--db", default=CONFIG["db"],
                    help="base SQLite (défaut : "
                         "output/libertes_culturelles.db)")
    ap.add_argument("--once", action="store_true",
                    help="un seul passage (avec scraping), puis arrêt")
    ap.add_argument("--immediat", action="store_true",
                    help="boucle, 1er passage immédiat (le défaut "
                         "sans paramètre = mise en attente)")
    ap.add_argument("--mise-en-attente", action="store_true",
                    dest="mise_en_attente",
                    help="démarrer SANS passage : le 1er part à "
                         "l'échéance de l'intervalle ou par « r »")
    ap.add_argument("--hours", type=float, default=None,
                    help="durée max d'exécution en heures")
    ap.add_argument("--check", action="store_true",
                    help="vérifier tous les flux actifs et sortir")
    ap.add_argument("--couverture", action="store_true",
                    help="analyser la couverture du polling d'après "
                         "journal_lectures (jours/tranches couverts "
                         "par fournisseur, conseils, CSV de détail) "
                         "et sortir")
    ap.add_argument("--scrape-en-attente", action="store_true",
                    dest="scrape_en_attente",
                    help="scraper des pre_sources non scrapées "
                         "(meilleurs scores d'abord, médias alternés, "
                         "« écartées » ignorées) et sortir ; "
                         "--media limite à un média, --limite borne "
                         "le nombre de pages")
    ap.add_argument("--limite", type=int, default=None,
                    help="avec --scrape-en-attente : nb max de pages")
    ap.add_argument("--sans-nlp", action="store_true",
                    help="ne pas scorer les articles et les pages "
                         "pendant la collecte")
    ap.add_argument("--urls", nargs="+", metavar="URL",
                    help="scraper directement des pages en sources "
                         "(provenance urls_manuels), sans polling")
    ap.add_argument("--urls-fichier", default=None, metavar="FICHIER",
                    help="lire les URLs depuis un fichier texte "
                         "(une par ligne, # pour commenter)")
    ap.add_argument("--media", default=None,
                    help="média à forcer pour --urls, ou filtre de "
                         "--scrape-en-attente")
    args = ap.parse_args()
    JOURNAL.configurer("poller", dossier=CONFIG.get("dossier_monitoring"))
    if args.sans_nlp:
        NLP_SCORING.desactiver()
    return args


def lire_fichier_urls(chemin):
    """URLs d'un fichier texte, une par ligne (# : commentaire)."""
    urls = []
    with open(chemin, encoding="utf-8") as f:
        for ligne in f:
            ligne = ligne.strip()
            if ligne and not ligne.startswith("#"):
                urls.append(ligne)
    return urls


def executer_mode_ponctuel(args, conn, etat, chemin_etat):
    """Modes sans boucle (--urls, --urls-fichier, --couverture, --check,
    --scrape-en-attente) : une opération, puis sortie avec un code de
    retour (0 = succès). Retourne None si aucun de ces modes n'est
    demandé (boucle de polling, ou --once)."""
    if args.urls_fichier or args.urls:
        urls = lire_fichier_urls(args.urls_fichier) if args.urls_fichier else args.urls
        scraper_urls_directes(conn, urls, media=args.media, etat=etat)
        sauver_etat(chemin_etat, etat)
        return 0
    if args.couverture:
        return afficher_couverture(conn)
    if args.check:
        return verifier_flux(conn)
    if args.scrape_en_attente:
        nb_ok, nb_err = rattraper_scraping(conn, etat, limite=args.limite,
                                           media_filtre=args.media)
        conn.commit()
        sauver_etat(chemin_etat, etat)
        return 1 if nb_err and not nb_ok else 0
    return None


def main():
    """Point d'entrée : options, ouverture de la base (refus si absente
    ou trop ancienne), une ligne d'executions pour ce lancement, puis
    un mode ponctuel (--check, --urls...) ou la boucle de polling
    (collecte/boucle.py ; --once : un seul passage)."""
    for flux_sortie in (sys.stdout, sys.stderr):   # Windows : accents
        try:
            flux_sortie.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    # arguments lus d'abord : --help et --version sortent sans rien
    # écrire dans le journal
    args = parser_arguments()
    os.makedirs(CONFIG.get("dossier_monitoring", "monitoring"), exist_ok=True)
    log(f"[DÉMARRAGE] poller_sqlite.py {VERSION}")
    CONFIG["db"] = args.db
    chemin_etat = CONFIG["fichier_etat"]
    log(f"[OPÉRATION] {' '.join(sys.argv[1:]) or '(aucun paramètre : mise en attente)'}")

    conn = ouvrir_db(args.db)
    # une exécution par lancement du poller : les scores et champs
    # extraits écrits pendant ce lancement y sont rattachés
    if NLP_SCORING.ACTIF:
        NLP_SCORING.demarrer_execution(conn, "poller", " ".join(sys.argv[1:]))
        conn.commit()
    etat = charger_etat(chemin_etat)

    code = executer_mode_ponctuel(args, conn, etat, chemin_etat)
    if code is not None:
        conn.close()
        sys.exit(code)
    BouclePolling(conn, etat, chemin_etat, args).executer()


if __name__ == "__main__":
    main()
