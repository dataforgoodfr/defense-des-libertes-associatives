# -*- coding: utf-8 -*-
"""Score de détection pendant la collecte : appel de
scoring/nlp_scoring.py pour chaque nouvel article ou nouvelle page
(isolé : une erreur de scoring n'arrête jamais la collecte), traces
[CAS PROBABLE] / [À REVOIR]... et résumé des décisions par passage."""

import sqlite3
import sys

from scoring import nlp_scoring as NLP_SCORING
from collecte.parametres import CONFIG
from collecte.outils import log


def scorer_pendant_collecte(fonction, *args):
    """Score de détection d'une cible, isolé en try/except et
    désactivable (CONFIG nlp_scoring.activer, --sans-nlp) : jamais
    bloquant pour le poll ni le scrape. Retourne le résultat du
    scoring ou None."""
    if not NLP_SCORING.ACTIF:
        return None
    if not CONFIG.get("nlp_scoring", {}).get("activer", True):
        return None
    try:
        return fonction(*args)
    except Exception as e:
        log(f"      [SCORE] erreur de scoring (cible non scorée) : {e}",
            file=sys.stderr)
        return None


# décisions de détection du passage en cours, par type de
# cible et statut (résumé en fin de passage)
COMPTEURS_DETECTION = {}
# libellés des traces : (étiquette, à tracer pour une pre_source)
ETIQUETTES_DETECTION = {
    "cas probable": ("[CAS PROBABLE]", True),
    "cas confirmé": ("[CAS CONFIRMÉ]", True),
    "à revoir": ("[À REVOIR]", True),
    "à scraper": ("[À SCRAPER]", True),
    "écartée": ("[ÉCARTÉE]", False),
}


def tracer_detection(conn, cible_type, cible_id, r, titre="",
                     avant=None, contexte=""):
    """Une ligne de journal par décision du score v2 :
    pre_source « cas probable » / « à revoir » (les écartées sont
    seulement comptées), et TOUTE source scrapée (y compris écartée),
    avec le score, le titre et le cas créé ou complété. avant : (score,
    statut) de la pre_source d'origine d'une source scrapée ; contexte :
    flux d'origine (média [type] URL du flux) ou URL de la page."""
    if not r or r.get("score_v2") is None:
        return
    statut = r.get("statut_v2") or r.get("decision_v2") or "?"
    hors = r.get("hors_perimetre_v2")
    # hors périmètre (autre langue, cas à l'étranger) : compté
    # à part ; tracé pour une source, et pour une pre_source seulement
    # si le contrôle a changé la décision du modèle (sinon écartée de
    # toute façon)
    cle = (cible_type, "hors périmètre" if hors else statut)
    COMPTEURS_DETECTION[cle] = COMPTEURS_DETECTION.get(cle, 0) + 1
    etiquette, tracer_pre = ETIQUETTES_DETECTION.get(statut, (f"[{statut}]", True))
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
