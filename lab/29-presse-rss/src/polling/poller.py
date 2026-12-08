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
  3. chaque nouvel article est scoré (scoring/nlp_scoring.py) : score
     de détection, et cas possible créé si le score atteint le seuil ;
  4. scraping d'une partie des articles en attente : la page devient
     une ligne de `sources`, scorée à son tour (elle complète le cas
     de son article).

Ordre du scraping : articles prioritaires (cas possibles), puis pages
à re-scraper, puis les articles pas encore scorés ; les articles
écartés par le score ne sont pas scrapés ; un média qui bloque le scraping est mis en pause (une page
d'essai par jour). En boucle, les pages en attente sont aussi scrapées
pendant l'attente entre deux passages (rattrapage).

Le réseau est surveillé (passage différé si la connexion tombe), les
flux en échec sont relus en fin de passage. Un menu clavier pilote la
boucle : r passage, s scraping, h polling 24 h, o un passage puis
arrêt, u URLs saisies, g recherches Google actualités tout de suite,
a arrêt.

Ce fichier ne contient que le point d'entrée (options de la ligne de
commande). Le travail est réparti ainsi :

  polling/                 la fonctionnalité « polling et scraping »
    poller.py              point d'entrée (ce fichier)
    parametres             réglages (config/poller.toml), version
    outils                 traces, téléchargement HTTP, texte
    base                   ouverture de la base, état du poller, flux actifs
    passage                un passage complet (flux puis scraping)
    boucle, clavier, reseau  boucle, menu clavier, surveillance réseau
    verification           --check et --couverture
    journaux               journaux CSV et tables journal_*
    flux/                  lecture des flux
      lecture              RSS, sitemaps, Google actualités
      google_news          liens news.google.com : reconnaissance, résolution
      liens_google         liens Google avant scraping (résolution, doublons)
      presse_etrangere     articles de médias étrangers ignorés
      frequences           fréquence de lecture par type de flux
      integration          articles lus -> entrée commune des pre_sources
    scraping/              lecture des pages des articles
      file                 choix des pages à scraper et exécution
      scraper              une page -> entrée commune des sources
      pages                téléchargement et extraction du contenu
      blocages             médias qui bloquent le scraping

  ingestion/               entrées COMMUNES à tous les parsers (poller,
                           et demain d'autres sources d'articles) :
                           pre_sources, sources, médias, score de détection

Traces : console et monitoring/poller_AAAA-MM.log (commun/journal.py).
Historique des versions : docs/historique-versions.md.

Usage :

    uv run python src/polling/poller.py                 # boucle, mise en attente
    uv run python src/polling/poller.py --immediat      # boucle, passage tout de suite
    uv run python src/polling/poller.py --once          # un passage (avec scraping)
    uv run python src/polling/poller.py --google        # Google actualités tout de suite
    uv run python src/polling/poller.py --check         # vérifier les flux et sortir
    uv run python src/polling/poller.py --scrape-en-attente   # scraper les articles en attente
    uv run python src/polling/poller.py --urls URL...   # scraper des pages données
    uv run python src/polling/poller.py --db CHEMIN     # autre base

(commandes lancées depuis lab/29-presse-rss/ ; ou, depuis src/ :
uv run python -m polling.poller ...)

Bibliothèque standard uniquement. La base doit exister, au schéma v17
(data_ref/init_base.py pour une base neuve, data_ref/maj_base.py pour
mettre à jour une base existante) : le poller ne crée ni ne migre
rien, il refuse de démarrer sinon.
"""

import argparse
import os
import sys

# Lancement comme fichier (uv run python src/polling/poller.py) : la racine
# du dépôt est ajoutée au chemin de recherche des imports (« from commun
# import ... »). Inutile depuis src/ : uv run python -m polling.poller
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from commun import base as BASE
from commun import chemins as CHEMINS
from commun import journal as JOURNAL
from polling.base import charger_etat, ouvrir_db, sauver_etat
from polling.boucle import BouclePolling
from polling.outils import log
from polling.parametres import CONFIG, VERSION, reprendre_anciens_fichiers
from polling.scraping.file import rattraper_scraping, scraper_urls_directes
from polling.verification import afficher_couverture, verifier_flux
from scoring import nlp_scoring as NLP_SCORING


def parser_arguments():
    """Options de la ligne de commande (voir --help), puis
    configuration des traces (monitoring/poller_AAAA-MM.log)."""
    ap = argparse.ArgumentParser(
        description=f"Poller SQLite libertés culturelles ({VERSION})")
    ap.add_argument("--version", action="version", version=VERSION,
                    help="afficher la version et sortir")
    CHEMINS.ajouter_option_db(ap, defaut=CONFIG["db"])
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
                         "(cas possibles d'abord, médias alternés, "
                         "« écartées » ignorées) et sortir ; "
                         "--media limite à un média, --limite borne "
                         "le nombre de pages")
    ap.add_argument("--limite", type=int, default=None,
                    help="avec --scrape-en-attente : nb max de pages")
    ap.add_argument("--google", action="store_true",
                    help="un passage limité aux recherches Google "
                         "actualités, lues tout de suite (sans attendre "
                         "leur échéance de 4 h), avec le scraping de "
                         "--once, puis arrêt")
    ap.add_argument("--tous-flux", action="store_true", dest="tous_flux",
                    help="lire tous les flux actifs à chaque passage, sans "
                         "tenir compte de leur fréquence ([frequences] de "
                         "config/poller.toml : Google actualités toutes "
                         "les 4 h...)")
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
    # scoring coupé par l'option ou par config/poller.toml
    # (nlp_scoring.activer) : pour tout le processus
    if args.sans_nlp or not CONFIG.get("nlp_scoring", {}).get("activer", True):
        NLP_SCORING.desactiver()
    # --google : un passage (comme --once), sur les seuls flux Google
    args.types_flux = ["google"] if args.google else None
    if args.google:
        args.once = True
    if args.tous_flux:
        CONFIG.setdefault("frequences", {})["ignorer"] = True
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
    (polling/boucle.py ; --once, --google : un seul passage)."""
    for flux_sortie in (sys.stdout, sys.stderr):   # Windows : accents
        try:
            flux_sortie.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    # arguments lus d'abord : --help et --version sortent sans rien
    # écrire dans le journal
    args = parser_arguments()
    os.makedirs(CONFIG.get("dossier_monitoring", "monitoring"), exist_ok=True)
    log(f"[DÉMARRAGE] poller {VERSION}")
    reprendre_anciens_fichiers()
    CONFIG["db"] = args.db
    chemin_etat = CONFIG["fichier_etat"]
    log(f"[OPÉRATION] {' '.join(sys.argv[1:]) or '(aucun paramètre : mise en attente)'}")

    # un seul poller à la fois sur une base (verrou libéré à la fin du
    # processus, même s'il est tué) ; --check et --couverture ne font
    # que lire
    if not (args.check or args.couverture):
        chemin_base, existe, _ = CHEMINS.resoudre_chemin_base(args.db)
        verrou = BASE.VerrouExecution(chemin_base, "poller")
        if existe and not verrou.prendre():
            log(f"[REFUS] un poller tourne déjà sur cette base "
                f"({verrou.description() or verrou.chemin}) : un seul à "
                "la fois. Dans le poller en cours : touche g (Google "
                "actualités), o (un passage), u (URL).", file=sys.stderr)
            sys.exit(1)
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
