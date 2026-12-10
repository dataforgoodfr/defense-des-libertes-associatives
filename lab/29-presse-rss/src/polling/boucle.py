"""Boucle du poller : un passage toutes les intervalle_minutes, menu
clavier pendant l'attente, rattrapage du scraping entre deux passages,
arrêt propre.

Touches du menu (lues par un thread d'écoute, polling.clavier) :
  r  passage immédiat        a  arrêt
  s  scraper N pages         h  poll 24 h (boucle jusqu'à H+24)
  o  un passage puis arrêt   u  scraper des URLs saisies
  g  recherches Google actualités tout de suite (sans attendre leur
     échéance de 4 h), puis la boucle reprend

Chaque touche lève un threading.Event ; la boucle les lit pendant
l'attente (attendre_entre_passages). Les touches s et u demandent une
saisie : l'écoute clavier est arrêtée le temps de la saisie, puis
relancée."""

import os
import sys
import threading
import time
from datetime import datetime

from commun import base as BASE
from commun import chemins as CHEMINS
from data_ref import sauvegarder_base as SAUVEGARDE
from polling.base import sauver_etat
from polling.clavier import ecouter_clavier, vider_tampon_entree
from polling.outils import log
from polling.parametres import CONFIG
from polling.passage import passage
from polling.reseau import attendre_reseau, surveiller_reseau
from polling.scraping.file import (
    DERNIER_SCRAPING,
    rattraper_scraping,
    scraper_urls_directes,
)

LIGNE_MENU = ("  [MENU] r : passage immédiat ; a : arrêt ; "
              "s : scraper des pages non scrapées (défaut 20) ; "
              "h : poll 24 h ; o : un passage puis arrêt ; "
              "u : scraper des URLs saisies ; g : Google actualités maintenant")


def lire_nombre_scrap(defaut=20):
    """Touche « s » : nombre de pages à scraper saisi au clavier."""
    try:
        reponse = input(f"  [TOUCHE s] nombre de pages à scraper "
                        f"(Entrée = {defaut}, 0 = annuler) : ")
    except EOFError:
        print()
        return defaut
    reponse = reponse.strip()
    if not reponse:
        return defaut
    try:
        return int(reponse)
    except ValueError:
        log(f"  [TOUCHE s] « {reponse} » n'est pas un nombre : "
            f"{defaut} page(s) seront scrapées")
        return defaut


def lire_urls_scrap():
    """Touche « u » : URLs saisies une par ligne, jusqu'à une ligne vide
    (0 = annuler)."""
    urls = []
    print("  [TOUCHE u] URLs à scraper, une par ligne ;")
    print("             ligne vide (Entrée) : lancer le scraping ; "
          "0 : annuler")
    while True:
        try:
            ligne = input("  URL> ").strip()
        except EOFError:
            print()
            return []
        if not ligne:
            return urls
        if ligne == "0":
            return []
        urls.append(ligne)


class BouclePolling:
    """État partagé de la boucle : connexion, état du poller, options,
    événements du clavier, échéances (--hours, touche h), rattrapage."""

    def __init__(self, conn, etat, chemin_etat, args):
        self.conn = conn
        self.etat = etat
        self.chemin_etat = chemin_etat
        self.args = args
        self.intervalle = CONFIG["intervalle_minutes"] * 60
        self.debut = time.time()
        # un événement par touche du menu
        self.relance = threading.Event()
        self.arret = threading.Event()
        self.scrap = threading.Event()
        self.poll24 = threading.Event()
        self.once = threading.Event()
        self.urls = threading.Event()
        self.google = threading.Event()
        self.touches = {
            "r": (self.relance, "relance du passage"),
            "a": (self.arret, "arrêt demandé"),
            "s": (self.scrap, "scraping à la demande"),
            "h": (self.poll24, "poll 24 h"),
            "o": (self.once, "un passage puis arrêt"),
            "u": (self.urls, "scraping d'URLs saisies"),
            "g": (self.google, "Google actualités maintenant"),
        }
        self.arret_clavier = threading.Event()   # arrête le thread d'écoute
        self.arret_reseau = threading.Event()    # arrête la surveillance
        self.thread_clavier = None
        self.fin_boucle_t = None       # échéance de la touche h
        self.passage_unique = False    # touche o
        # types de flux du prochain passage (touche g : ["google"]) ;
        # None = flux à échéance, comme d'habitude
        self.types_prochain_passage = None
        self.cfg_rattrapage = CONFIG["scraping"].get("rattrapage_entre_passages", {})
        # file trouvée vide depuis le dernier passage : plus de rattrapage
        # jusqu'au passage suivant
        self.file_vide = False

    # ---- threads de fond ------------------------------------------

    def demarrer_surveillance_reseau(self):
        if CONFIG.get("surveillance_reseau", {}).get("activer", True):
            threading.Thread(target=surveiller_reseau, args=(self.arret_reseau,),
                             daemon=True, name="surveillance-reseau").start()

    def demarrer_ecoute_clavier(self):
        """Thread d'écoute des touches du menu (relancé s'il meurt)."""
        self.arret_clavier.clear()
        t = threading.Thread(target=ecouter_clavier,
                             args=(self.touches, self.arret_clavier),
                             daemon=True, name="clavier-menu")
        t.start()
        return t

    def relancer_ecoute_clavier(self):
        try:
            self.thread_clavier = self.demarrer_ecoute_clavier()
        except Exception:  # noqa: BLE001 (erreur tracée, la boucle du poller continue)
            self.thread_clavier = None

    def suspendre_ecoute_clavier(self):
        """Avant une saisie (touches s, u) : l'écoute ne doit pas lire
        les caractères tapés."""
        self.arret_clavier.set()
        if self.thread_clavier is not None:
            self.thread_clavier.join(2)
        vider_tampon_entree()

    # ---- échéances et affichage -----------------------------------

    def heure_fin(self):
        """Échéance la plus proche entre --hours et la touche h (timestamp),
        ou None."""
        fin = (self.debut + self.args.hours * 3600
               if self.args.hours is not None else None)
        if self.fin_boucle_t is not None and (fin is None or self.fin_boucle_t < fin):
            fin = self.fin_boucle_t
        return fin

    def afficher_etat_menu(self):
        """Rappel du menu, de l'heure du prochain passage et de l'heure de
        fin (--hours, touche « h »)."""
        heure_fin = self.heure_fin()
        prochaine = datetime.fromtimestamp(time.time() + self.intervalle).astimezone()
        infos = (f"[PROCHAIN PASSAGE] dans {CONFIG['intervalle_minutes']} min, à "
                 f"{prochaine.strftime('%Y-%m-%d %H:%M:%S')}")
        if heure_fin is not None:
            reste_s = max(0.0, heure_fin - time.time())
            fin = datetime.fromtimestamp(heure_fin).astimezone()
            infos += (f" ; arrêt programmé dans {int(reste_s // 60)} min (vers "
                      f"{fin.strftime('%Y-%m-%d %H:%M:%S')})")
        log(infos)
        if self.thread_clavier is not None and self.thread_clavier.is_alive():
            log(LIGNE_MENU)
        elif self.thread_clavier is not None:
            log("  [MENU] écoute clavier arrêtée temporairement "
                "(action en cours)")
        else:
            log("  [MENU INDISPONIBLE] terminal non interactif : "
                "attente jusqu'au prochain passage")

    # ---- touches demandant une saisie -----------------------------

    def scraper_a_la_demande(self):
        """Touche s : N pages (prioritaires, à re-scraper, meilleurs scores)."""
        self.suspendre_ecoute_clavier()
        nb_scrap = lire_nombre_scrap()
        if nb_scrap > 0:
            log(f"  [SCRAPING À LA DEMANDE] {nb_scrap} page(s) max : "
                f"prioritaires, puis à re-scraper, puis meilleurs scores...")
            try:
                nb_ok, nb_err = rattraper_scraping(self.conn, self.etat,
                                                   limite=nb_scrap,
                                                   media_filtre=self.args.media)
                BASE.valider(self.conn)
                log(f"  [SCRAPING À LA DEMANDE] {nb_ok} page(s) scrapée(s), "
                    f"{nb_err} en erreur")
            except Exception as exc:  # noqa: BLE001 (erreur tracée, la boucle du poller continue)
                log(f"  [ERREUR SCRAPING À LA DEMANDE] {type(exc).__name__}: "
                    f"{exc} : le menu reprend, le passage planifié est "
                    f"maintenu", file=sys.stderr)
        else:
            log("  [TOUCHE s] scraping annulé")
        vider_tampon_entree()
        self.relancer_ecoute_clavier()

    def scraper_urls_saisies(self):
        """Touche u : URLs saisies, écrites directement dans sources."""
        self.suspendre_ecoute_clavier()
        urls_saisies = lire_urls_scrap()
        if urls_saisies:
            log(f"  [URLS À SCRAPPER] {len(urls_saisies)} URL(s) : écriture "
                f"directe dans sources (provenance urls_manuels)")
            try:
                scraper_urls_directes(self.conn, urls_saisies,
                                      media=self.args.media, etat=self.etat)
                BASE.valider(self.conn)
            except Exception as exc:  # noqa: BLE001 (erreur tracée, la boucle du poller continue)
                log(f"  [ERREUR URLS] {type(exc).__name__}: {exc}",
                    file=sys.stderr)
        else:
            log("  [TOUCHE u] scraping d'URLs annulé (liste vide)")
        vider_tampon_entree()
        self.relancer_ecoute_clavier()

    # ---- attente entre deux passages ------------------------------

    def touche_en_attente(self):
        """True si une touche du menu attend d'être traitée (interrompt
        un lot de rattrapage)."""
        return any(ev.is_set() for ev in (
            self.relance, self.arret, self.scrap, self.poll24,
            self.once, self.urls))

    def rattraper_entre_passages(self, fin_attente):
        """Scrape un lot de pages en attente si le rattrapage est
        activé, que la file n'a pas été trouvée vide depuis le dernier
        passage et qu'il reste plus de la marge avant le passage
        suivant. Retourne True si un lot a été lancé."""
        if not self.cfg_rattrapage.get("activer", True) or self.file_vide:
            return False
        echeance = fin_attente - self.cfg_rattrapage.get("marge_avant_passage_s", 120)
        if time.time() >= echeance:
            return False
        prochain = datetime.fromtimestamp(fin_attente).astimezone().strftime("%H:%M:%S")
        log(f"[RATTRAPAGE] pages en attente scrapées avant le prochain "
            f"passage (à {prochain})")
        try:
            rattraper_scraping(self.conn, self.etat,
                               limite=self.cfg_rattrapage.get("pages_par_lot", 10),
                               media_filtre=self.args.media, enrichissement=False,
                               echeance=echeance, arreter=self.touche_en_attente)
            BASE.valider(self.conn)
            sauver_etat(self.chemin_etat, self.etat)
        except Exception as exc:  # noqa: BLE001 (erreur tracée, la boucle du poller continue)
            log(f"  [ERREUR RATTRAPAGE] {type(exc).__name__}: {exc} : "
                "rattrapage suspendu jusqu'au prochain passage",
                file=sys.stderr)
            self.file_vide = True
            return False
        if DERNIER_SCRAPING["prevues"] == 0 or DERNIER_SCRAPING["en_attente"] == 0:
            self.file_vide = True
            log(f"[RATTRAPAGE] plus de page en attente ; prochain passage à "
                f"{prochain}")
        return True

    def attendre_entre_passages(self):
        """Attente jusqu'au passage suivant : traite les touches du menu,
        relance l'écoute clavier si elle s'est arrêtée, lance des lots
        de rattrapage du scraping. Retourne quand un passage doit
        partir ; une demande d'arrêt reste dans self.arret, lu par
        executer()."""
        self.afficher_etat_menu()
        fin_attente = time.time() + self.intervalle
        while True:
            # écoute clavier perdue : relance du thread s'il est mort
            if self.thread_clavier is not None and not self.thread_clavier.is_alive():
                log("  [MENU] écoute clavier perdue : reprise "
                    "automatique de l'écoute des touches")
                self.relancer_ecoute_clavier()
            if self.relance.wait(0.2):
                self.relance.clear()
                log("  [TOUCHE r] relance immédiate du passage")
                return
            if self.arret.is_set():
                return
            if self.poll24.is_set():
                self.poll24.clear()
                self.fin_boucle_t = time.time() + 24 * 3600
                fin = datetime.fromtimestamp(self.fin_boucle_t).astimezone()
                log(f"  [POLL 24 H] boucle poursuivie jusqu'au "
                    f"{fin.strftime('%Y-%m-%d %H:%M:%S')} : passage "
                    f"immédiat, puis un passage à chaque intervalle, "
                    f"arrêt automatique à l'échéance")
                return
            if self.google.is_set():
                self.google.clear()
                self.types_prochain_passage = ["google"]
                log("  [TOUCHE g] passage immédiat limité aux recherches "
                    "Google actualités, puis la boucle reprend")
                return
            if self.once.is_set():
                self.once.clear()
                self.passage_unique = True
                log("  [UN SEUL PASSAGE] un passage va être exécuté "
                    "immédiatement, puis arrêt propre")
                return
            if self.scrap.is_set() or self.urls.is_set():
                if self.scrap.is_set():
                    self.scrap.clear()
                    self.scraper_a_la_demande()
                else:
                    self.urls.clear()
                    self.scraper_urls_saisies()
                # l'attente repart pour un intervalle complet
                fin_attente = time.time() + self.intervalle
                self.afficher_etat_menu()
                continue
            if time.time() >= fin_attente:
                return
            # rattrapage entre deux passages : un lot de pages en
            # attente tant qu'il reste du temps et des pages
            self.rattraper_entre_passages(fin_attente)

    # ---- boucle ----------------------------------------------------

    def annoncer_mise_en_attente(self):
        nb_actifs = self.conn.execute(
            "SELECT COUNT(*) FROM flux WHERE actif = 1").fetchone()[0]
        log(f"[MISE EN ATTENTE] démarrage SANS passage ; le 1er passage "
            f"partira dans {CONFIG['intervalle_minutes']} min (ou tout de "
            f"suite par la touche « r ») ; au menu : r passage, a arrêt, "
            f"s scraping, h poll 24 h, o un passage, u URLs ; {nb_actifs} "
            f"flux actif(s) dans la base")

    def doit_s_arreter_apres_passage(self):
        """Fin de boucle après un passage : touche a, --once ou touche o,
        échéance --hours / touche h. Trace la raison."""
        if self.arret.is_set():
            log("[TOUCHE a] arrêt demandé : fin de la boucle "
                "(base à jour). Relancez le script pour reprendre.")
            return True
        if self.args.once or self.passage_unique:
            if self.passage_unique and not self.args.once:
                log("[PASSAGE UNIQUE] passage terminé : arrêt "
                    "propre. Relancez le script pour reprendre.")
            return True
        heure_fin = self.heure_fin()
        if heure_fin is not None and time.time() > heure_fin:
            fin_h = datetime.fromtimestamp(heure_fin).astimezone()
            log(f"[ARRÊT PROGRAMMÉ] échéance atteinte "
                f"({fin_h.strftime('%Y-%m-%d %H:%M:%S')}) : "
                f"arrêt propre (base à jour).")
            return True
        return False

    def sauvegarde_quotidienne(self):
        """Copie de la base si la dernière a plus de
        [sauvegarde].intervalle_heures (config/poller.toml ;
        data_ref/sauvegarder_base.py). Un échec est tracé et n'arrête
        pas le poller."""
        reglage = CONFIG.get("sauvegarde", {})
        if not reglage.get("activer", True):
            return
        chemin, existe, _ = CHEMINS.resoudre_chemin_base(CONFIG.get("db"))
        dossier = reglage.get("dossier") or None
        if dossier and not os.path.isabs(dossier):
            dossier = os.path.join(CHEMINS.RACINE, dossier)
        try:
            if existe and SAUVEGARDE.sauvegarde_due(
                    chemin, dossier, reglage.get("intervalle_heures", 24)):
                BASE.valider(self.conn)
                SAUVEGARDE.sauvegarder(
                    chemin, dossier,
                    garder_jours=reglage.get("garder_jours", SAUVEGARDE.GARDER_JOURS),
                    garder_semaines=reglage.get("garder_semaines",
                                                SAUVEGARDE.GARDER_SEMAINES),
                    retention_max_jours=reglage.get("retention_max_jours",
                                                    SAUVEGARDE.RETENTION_MAX_JOURS),
                    log=log)
        except Exception as exc:  # noqa: BLE001 (sauvegarde en échec tracée, le poller continue)
            log(f"  [ERREUR SAUVEGARDE] {type(exc).__name__}: {exc}",
                file=sys.stderr)

    def executer(self):
        """Boucle principale, jusqu'à l'arrêt ; ferme la connexion."""
        args = self.args
        self.demarrer_surveillance_reseau()
        if not args.once and sys.stdin is not None and sys.stdin.isatty():
            try:
                self.thread_clavier = self.demarrer_ecoute_clavier()
            except Exception as exc:  # noqa: BLE001 (erreur tracée, la boucle du poller continue)
                log(f"  [CLAVIER INDISPONIBLE] menu de pause désactivé : "
                    f"{type(exc).__name__}: {exc}", file=sys.stderr)
                self.thread_clavier = None
        premier_passage_differe = (args.mise_en_attente
                                   or not (args.immediat or args.once))
        if args.mise_en_attente and args.once:
            log("  [--mise-en-attente ignoré avec --once : un seul "
                "passage immédiat est lancé]", file=sys.stderr)
            premier_passage_differe = False
        if premier_passage_differe:
            self.annoncer_mise_en_attente()
        try:
            while True:
                if self.arret.is_set():
                    log("[TOUCHE a] arrêt demandé : fin de la boucle. "
                        "Relancez le script pour reprendre (la base et "
                        "l'état sont sauvegardés).")
                    break
                if premier_passage_differe:
                    premier_passage_differe = False
                    self.attendre_entre_passages()
                    continue
                attendre_reseau()
                try:
                    # --google ou touche g : seuls les flux Google
                    types = (self.types_prochain_passage
                             or getattr(args, "types_flux", None))
                    self.types_prochain_passage = None
                    if types:
                        passage(self.conn, self.etat,
                                scraping_actif=args.once, types_flux=types)
                    else:
                        passage(self.conn, self.etat,
                                scraping_actif=args.once)
                except Exception:  # noqa: BLE001 (erreur tracée, la boucle du poller continue)
                    pass   # le passage a tracé l'erreur et annulé
                sauver_etat(self.chemin_etat, self.etat)
                self.sauvegarde_quotidienne()
                # nouvelles pages possibles : le rattrapage reprend
                # pendant l'attente qui suit
                self.file_vide = False
                if self.doit_s_arreter_apres_passage():
                    break
                self.attendre_entre_passages()
        except KeyboardInterrupt:
            log("\nArrêt demandé (Ctrl+C) : commit de ce qui est fait...")
            try:
                BASE.valider(self.conn)
                sauver_etat(self.chemin_etat, self.etat)
                log("Base et état sauvegardés. Les pre_sources du "
                    "passage interrompu, s'il y en a, seront redétectées "
                    "sans doublon au prochain passage.")
            except Exception as exc:  # noqa: BLE001 (erreur tracée, la boucle du poller continue)
                log(f"  [ERREUR SAUVEGARDE] {type(exc).__name__}: {exc}",
                    file=sys.stderr)
        finally:
            self.arret_reseau.set()
            self.arret_clavier.set()
            try:
                BASE.valider(self.conn)
            except Exception:  # noqa: BLE001 (erreur tracée, la boucle du poller continue)
                pass
            self.conn.close()
