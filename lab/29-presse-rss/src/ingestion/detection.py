"""Score de détection à l'entrée d'un article : appel de
scoring/nlp_scoring.py pour chaque nouvelle pre_source ou source,
quelle que soit l'entrée qui l'apporte (isolé : une erreur de scoring
n'arrête jamais l'alimentation de la base), traces [CAS POSSIBLE] /
[ÉCARTÉE] / [HORS PÉRIMÈTRE] et résumé des décisions (par passage pour
le poller).

Le scoring se coupe pour tout le processus par
scoring.nlp_scoring.desactiver() (option --sans-nlp du poller, réglage
nlp_scoring.activer de config/poller.toml)."""

import sqlite3
import sys

from commun.journal import log
from scoring import nlp_scoring as NLP_SCORING


def scorer_sans_bloquer(fonction, *args):
    """Score de détection d'une cible (fonction = scorer_pre_source ou
    scorer_source de nlp_scoring), isolé en try/except : jamais
    bloquant pour l'entrée qui alimente la base. Retourne le résultat
    du scoring, ou None (scoring coupé ou en erreur)."""
    if not NLP_SCORING.ACTIF:
        return None
    try:
        return fonction(*args)
    except Exception as e:  # noqa: BLE001 (une erreur de scoring n'arrête jamais l'alimentation)
        log(f"      [SCORE] erreur de scoring (cible non scorée) : {e}",
            file=sys.stderr)
        return None


# décisions de détection du passage en cours, par type de
# cible et décision (résumé en fin de passage)
COMPTEURS_DETECTION = {}
# libellés des traces par décision du score : (libellé du résumé,
# étiquette, à tracer pour une pre_source)
ETIQUETTES_DETECTION = {
    "retenir": ("cas possible", "[CAS POSSIBLE]", True),
    "écarter": ("écartée", "[ÉCARTÉE]", False),
}


def tracer_detection(conn, cible_type, cible_id, r, titre="",
                     avant=None, contexte=""):
    """Une ligne de journal par décision du score v2 :
    pre_source retenue (cas possible ; les écartées sont seulement
    comptées), et TOUTE source scrapée (y compris écartée), avec le
    score, le titre et le cas créé ou complété. avant : (score,
    décision) de la pre_source d'origine d'une source scrapée ; contexte :
    flux d'origine (média [type] URL du flux) ou URL de la page."""
    if not r or r.get("score_v2") is None:
        return
    decision = r.get("decision_v2") or "?"
    libelle, etiquette, tracer_pre = ETIQUETTES_DETECTION.get(
        decision, (decision, f"[{decision}]", True))
    hors = r.get("hors_perimetre_v2")
    # hors périmètre (autre langue, cas à l'étranger) : compté
    # à part ; tracé pour une source, et pour une pre_source seulement
    # si le contrôle a changé la décision du modèle (sinon écartée de
    # toute façon)
    cle = (cible_type, "hors périmètre" if hors else libelle)
    COMPTEURS_DETECTION[cle] = COMPTEURS_DETECTION.get(cle, 0) + 1
    if hors:
        etiquette = "[HORS PÉRIMÈTRE]"
        tracer_pre = r.get("decision_modele_v2") not in (None, "écarter")
    if cible_type == "pre_source" and not tracer_pre:
        return
    cas = ""
    try:
        ids = NLP_SCORING._cas_lies(conn, cible_type, cible_id)
        if ids:
            cas = f" -> cas #{ids[0]}"
    except sqlite3.Error:
        pass
    origine = ""
    if avant and avant[0] is not None:
        origine = f" (pre_source : {avant[0]}, {avant[1]})"
    log(f"    {etiquette} {cible_type} {cible_id} score {r['score_v2']}"
        f"{origine} : {(titre or '')[:70]}{cas}"
        + (f"\n      {hors['detail']}" if hors else "")
        + (f"\n      <- {contexte}" if contexte else ""))


def resume_detection():
    """Ligne de résumé des décisions du passage, puis remise
    à zéro des compteurs ; '' s'il n'y a rien eu."""
    if not COMPTEURS_DETECTION:
        return ""
    parties = []
    for cible_type, libelle in (("pre_source", "pre_sources"),
                                ("source", "sources scrapées")):
        detail = ", ".join(f"{n} {st}" for (t, st), n in sorted(
            COMPTEURS_DETECTION.items(), key=lambda kv: -kv[1])
            if t == cible_type)
        if detail:
            parties.append(f"{libelle} : {detail}")
    COMPTEURS_DETECTION.clear()
    return "[DÉTECTION] " + " ; ".join(parties)
