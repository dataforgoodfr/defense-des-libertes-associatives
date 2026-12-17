"""
journal.py — traces de tous les scripts (console + fichier) et
progression des traitements longs
==================================================================

Chaque ligne est horodatée (heure locale), affichée dans la console ET
ajoutée au fichier de l'opération en cours, un fichier par opération
et par mois dans <dépôt>/monitoring/ :

  poller_AAAA-MM.log       polling, scraping (polling/poller.py)
  scoring_AAAA-MM.log      scoring, extraction (nlp_scoring.py),
                           apprentissage (entrainer_score.py)
  migration_AAAA-MM.log    création / migration de la base
                           (init_base.py, maj_base.py)
  referentiels_AAAA-MM.log communes, fournisseurs, Google actualités
  nettoyage_AAAA-MM.log    scripts de nettoyage/
  rapports_AAAA-MM.log     rapports_validation.py

Usage dans un script :
    from commun import journal as JOURNAL
    JOURNAL.configurer("scoring")        # en début de main()
    JOURNAL.log("message")
    suivi = JOURNAL.Progression("pre_sources", total=10399)
    for ...:
        suivi.avancer()
    suivi.terminer()
    JOURNAL.fin_etape("scraping")        # séparateur après une synthèse

Séparateurs : fin_etape() trace une ligne bien visible après la
synthèse d'une étape, pour retrouver la fin d'une étape quand on
remonte un long journal :
  niveau 1 (fin d'un passage du poller, fin d'un script) :
    ==================== FIN : passage n°12 ====================
  niveau 2 (fin d'une étape : lecture des flux, scraping...) :
    -------------------- fin : scraping --------------------
Chaque script configuré se termine par un séparateur de niveau 1
avec sa durée (enregistré par configurer()).

Un module utilisé comme bibliothèque (nlp_scoring appelé par le poller)
écrit dans le fichier de l'opération qui l'a appelé : c'est le main()
lancé qui choisit l'opération. Sans configurer(), les traces vont
seulement à la console.

Une erreur d'écriture du fichier (dossier verrouillé, disque plein)
n'interrompt jamais le traitement : elle est signalée une seule fois.
"""

import atexit
import os
import sys
import time
from datetime import datetime

# dossier du travail (lab/29-presse-rss/) : src/commun/<ce fichier>
# -> trois niveaux au-dessus
RACINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# variable d'environnement DFG_DOSSIER_JOURNAUX : autre dossier (les
# tests l'utilisent pour ne pas écrire dans le monitoring réel)
VARIABLE_DOSSIER = "DFG_DOSSIER_JOURNAUX"
DOSSIER = os.environ.get(VARIABLE_DOSSIER) or os.path.join(RACINE, "monitoring")

_OPERATION = None
_ECHEC_SIGNALE = False
_FIN_ENREGISTREE = False
LARGEUR_SEPARATEUR = 20       # caractères de chaque côté du titre


def configurer(operation, dossier=None):
    """Choisit le fichier de l'opération (monitoring/<operation>_AAAA-MM.log)
    et y note le lancement (script, options)."""
    global _OPERATION, DOSSIER
    _OPERATION = operation
    if dossier and not os.environ.get(VARIABLE_DOSSIER):
        DOSSIER = dossier
    global _FIN_ENREGISTREE
    script = os.path.basename(sys.argv[0]) if sys.argv else "?"
    log(f"[DÉBUT] {script} {' '.join(sys.argv[1:])}".rstrip())
    if not _FIN_ENREGISTREE:
        # séparateur de fin du script, écrit à la sortie (normale,
        # sys.exit ou erreur) ; une seule fois par processus
        _FIN_ENREGISTREE = True
        debut = time.monotonic()
        atexit.register(lambda: fin_etape(
            f"{script} ({duree_lisible(time.monotonic() - debut)})", niveau=1))


def fin_etape(titre, niveau=2):
    """Ligne de séparation après la synthèse d'une étape : niveau 1
    (« ==== FIN : … ==== », fin d'un passage ou d'un script) ou 2
    (« ---- fin : … ---- », fin d'une étape)."""
    if niveau == 1:
        trait, libelle = "=", f" FIN : {titre} "
    else:
        trait, libelle = "-", f" fin : {titre} "
    log(trait * LARGEUR_SEPARATEUR + libelle + trait * LARGEUR_SEPARATEUR)


def fichier_courant():
    """Chemin du fichier de l'opération en cours (None sans opération)."""
    if not _OPERATION:
        return None
    return os.path.join(DOSSIER,
                        datetime.now().astimezone().strftime(f"{_OPERATION}_%Y-%m.log"))


def log(*args, **kwargs):
    """Trace horodatée : console (sortie standard, ou file=sys.stderr)
    + copie dans le fichier de l'opération en cours."""
    global _ECHEC_SIGNALE
    horodatage = f"[{datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S')}]"
    kwargs.setdefault("flush", True)
    print(horodatage, *args, **kwargs)
    chemin = fichier_courant()
    if not chemin:
        return
    kw = {k: v for k, v in kwargs.items() if k not in ("file", "flush")}
    try:
        os.makedirs(DOSSIER, exist_ok=True)
        with open(chemin, "a", encoding="utf-8") as f:
            print(horodatage, *args, file=f, **kw)
    except Exception as exc:  # noqa: BLE001 (un journal illisible n'arrête jamais un script)
        if not _ECHEC_SIGNALE:
            _ECHEC_SIGNALE = True
            print(f"{horodatage} [JOURNAL INACCESSIBLE] les traces ne sont "
                  f"PAS recopiées dans {chemin} (dossier ou fichier "
                  f"verrouillé ?) : {type(exc).__name__}: {exc}",
                  file=sys.stderr, flush=True)


def duree_lisible(secondes):
    """12 -> « 12 s », 135 -> « 2 min 15 s », 4000 -> « 1 h 06 min »."""
    secondes = round(secondes)
    if secondes < 60:
        return f"{secondes} s"
    if secondes < 3600:
        return f"{secondes // 60} min {secondes % 60:02d} s"
    return f"{secondes // 3600} h {(secondes % 3600) // 60:02d} min"


def nombre(n):
    """10399 -> « 10 399 » (séparateur des milliers)."""
    return f"{n:,}".replace(",", " ")


class Progression:
    """Avancement d'un traitement de `total` éléments : une ligne
    [PROGRESSION] tous les `pas_pct` % ET au plus tard toutes les
    `intervalle_s` secondes (jamais plus d'une par seconde), avec le
    temps écoulé et une estimation du temps restant (moyenne depuis
    le début)."""

    def __init__(self, libelle, total, pas_pct=10, intervalle_s=30):
        self.libelle = libelle
        self.total = max(0, int(total or 0))
        self.pas_pct = pas_pct
        self.intervalle_s = intervalle_s
        self.fait = 0
        self.debut = time.monotonic()
        self._dernier_pct = 0
        self._derniere_trace = self.debut

    def avancer(self, n=1):
        self.fait += n
        if not self.total:
            return
        maintenant = time.monotonic()
        pct = 100 * self.fait // self.total
        if maintenant - self._derniere_trace < 1 and self.fait < self.total:
            return
        if (pct >= self._dernier_pct + self.pas_pct
                or maintenant - self._derniere_trace >= self.intervalle_s):
            self._dernier_pct = pct - pct % self.pas_pct
            self._derniere_trace = maintenant
            if self.fait < self.total:
                self._tracer(maintenant)

    def _tracer(self, maintenant):
        ecoule = maintenant - self.debut
        reste = ""
        if self.fait:
            restant = ecoule / self.fait * (self.total - self.fait)
            reste = f", reste ~{duree_lisible(restant)}"
        log(f"  [PROGRESSION] {self.libelle} : {nombre(self.fait)} / "
            f"{nombre(self.total)} ({100 * self.fait // self.total} %) — "
            f"{duree_lisible(ecoule)} écoulées{reste}")

    def terminer(self, message=""):
        """Ligne de fin (durée totale) ; rien si aucun élément."""
        if not self.total:
            return
        log(f"  [PROGRESSION] {self.libelle} : {nombre(self.fait)} / "
            f"{nombre(self.total)} terminé(s) en "
            f"{duree_lisible(time.monotonic() - self.debut)}"
            + (f" — {message}" if message else ""))
