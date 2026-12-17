"""Surveillance de la connexion : test en tâche de fond (une alerte à
chaque changement d'état) et attente du retour du réseau avant un
passage."""

import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

from polling.outils import diagnostiquer, log
from polling.parametres import CONFIG, UA


def tester_reseau():
    """Sonde l'accès réseau : ("ok", "") ou ("ko", diagnostic)."""
    cfg = CONFIG["surveillance_reseau"]
    derniere = None
    for url in cfg.get("url_sondes", []):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": UA})
            with urllib.request.urlopen(
                    req, timeout=cfg.get("timeout_s", 5)) as rep:
                rep.read(2048)
            return "ok", ""
        except Exception as e:  # noqa: BLE001 (test de connexion : toute erreur = réseau indisponible)
            derniere = e
    if derniere is not None:
        racine, _, _ = diagnostiquer(derniere)
        return "ko", racine
    return "ko", "aucune sonde configurée"


def surveiller_reseau(arret):
    """Thread daemon : alerte à chaque changement d'état."""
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
            log("[RÉSEAU OK] accès réseau rétabli", file=sys.stderr)
        else:
            log("[RÉSEAU OK] accès réseau vérifié au démarrage",
                file=sys.stderr)
        precedent = etat


def attendre_reseau():
    """Diffère le passage tant que le réseau est KO."""
    cfg = CONFIG.get("surveillance_reseau", {})
    delai = max(30, cfg.get("delai_report_s", 300))
    differe = False
    while True:
        etat, diag = tester_reseau()
        if etat == "ok":
            if differe:
                log("[RÉSEAU OK] réseau rétabli : lancement du passage",
                    file=sys.stderr)
            return
        retry = datetime.fromtimestamp(time.time() + delai).astimezone()
        log(f"  [RÉSEAU KO] passage différé ({diag}) : nouvelle "
            f"tentative dans {int(delai // 60)} min, à "
            f"{retry.strftime('%Y-%m-%d %H:%M:%S')}", file=sys.stderr)
        time.sleep(delai)
        differe = True
