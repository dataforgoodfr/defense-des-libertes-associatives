"""Liens Google avant scraping : un lien news.google.com n'est jamais
scrapé tel quel. Il est résolu vers l'URL de l'article ; si cet
article est déjà en base, la pre_source en double est supprimée, ou
fusionnée dans l'autre si elle porte un cas ou une validation."""

import sqlite3
import sys
import time

from polling.base import media_pour_url
from polling.flux import google_news
from polling.flux.google_news import est_lien_google
from polling.outils import log, normaliser_url_article
from polling.parametres import CONFIG
from scoring import nlp_scoring as NLP_SCORING


def supprimer_pre_source(conn, pre_source_id):
    """Supprime une pre_source doublon et ce qui ne vaut que
    pour elle (scores, critères, champs extraits) ; journal_scrapings garde
    la tentative (lien remis à NULL par la clé étrangère). À n'appeler
    que pour une pre_source sans cas lié ni validation humaine."""
    for table in ("scores_criteres", "scores",
                  "extractions_champs"):
        conn.execute(f"DELETE FROM {table} WHERE cible_type = 'pre_source' "
                     "AND cible_id = ?", (pre_source_id,))
    conn.execute("DELETE FROM pre_sources WHERE id = ?", (pre_source_id,))


def fusionner_pre_source(conn, de, vers, url_finale):
    """Fusionne la pre_source `de` (doublon : lien Google
    menant à l'article déjà porté par `vers`) dans `vers`, puis la
    supprime. Ce qui a une valeur est reporté :
      - validation humaine (cas_flag_reel) : recopiée si `vers` n'en a
        pas ; en cas de désaccord, un 1 l'emporte (même règle que les
        rapports) ;
      - liens de cas (cas_sources) : rattachés à `vers` (URL de
        référence = URL de l'article si c'était le lien Google) ; un
        lien déjà présent pour le même cas n'est pas dupliqué ;
      - valeurs automatiques des cas (cas_champs_auto) : rattachées ;
      - prioritaire : `vers` devient prioritaire si `de` l'était ;
      - cas : si l'article porte alors plusieurs cas, ils sont
        fusionnés (nlp_scoring.fusionner_cas_article).
    Retourne le texte du report pour la trace."""
    flag_de, prio_de = conn.execute(
        "SELECT cas_flag_reel, prioritaire FROM pre_sources WHERE id = ?",
        (de,)).fetchone()
    flag_vers = conn.execute("SELECT cas_flag_reel FROM pre_sources WHERE id = ?",
                             (vers,)).fetchone()[0]
    reports = []
    if flag_de is not None:
        nouveau = flag_de if flag_vers is None else max(flag_de, flag_vers)
        if nouveau != flag_vers:
            conn.execute("UPDATE pre_sources SET cas_flag_reel = ? WHERE id = ?",
                         (nouveau, vers))
            reports.append(f"validation {nouveau}")
    for cas_id, url in conn.execute(
            "SELECT cas_id, url FROM cas_sources WHERE pre_source_id = ?",
            (de,)).fetchall():
        url_cible = url_finale if est_lien_google(url) else url
        deja = conn.execute(
            "SELECT 1 FROM cas_sources WHERE cas_id = ? AND (pre_source_id = ? "
            "OR url = ?)", (cas_id, vers, url_cible)).fetchone()
        if deja:
            conn.execute("DELETE FROM cas_sources WHERE cas_id = ? AND url = ?",
                         (cas_id, url))
        else:
            conn.execute("UPDATE cas_sources SET pre_source_id = ?, url = ? "
                         "WHERE cas_id = ? AND url = ?", (vers, url_cible, cas_id, url))
        reports.append(f"cas {cas_id}")
    conn.execute("UPDATE cas_champs_auto SET cible_id = ? WHERE cible_type = "
                 "'pre_source' AND cible_id = ?", (vers, de))
    if prio_de:
        conn.execute("UPDATE pre_sources SET prioritaire = 1 WHERE id = ?", (vers,))
    supprimer_pre_source(conn, de)
    # un seul cas par article : les cas de `de` et de `vers` sont
    # fusionnés (sauf décisions humaines multiples : voir
    # nlp_scoring.fusionner_cas_article)
    cas_ids = NLP_SCORING.cas_de_l_article(conn, pre_source_id=vers)
    if len(cas_ids) > 1:
        principal = NLP_SCORING.fusionner_cas_article(conn, cas_ids)
        if principal:
            reports.append(f"cas fusionnés dans le cas {principal}")
    else:
        for cas_id in cas_ids:
            NLP_SCORING.regrouper_lignes_cas(conn, cas_id)
    return ", ".join(reports)


def corriger_lien_google_pre_source(conn, pre_source_id, lien):
    """Pre_source dont url_page est encore un lien de
    redirection Google : résolution, puis url_page = URL finale,
    url_origine = lien Google (s'il est vide), url_norm
    recalculée, fournisseur = celui du domaine (créé au besoin). Si
    l'URL finale est déjà scrapée, la pre_source y est liée.

    DOUBLON : si l'URL finale est déjà portée par une autre
    pre_source (même url_norm, ou même flux et même url_page : la
    contrainte UNIQUE (flux_id, url_page) refuserait la correction),
    l'article est déjà en base. La pre_source est alors SUPPRIMÉE si
    elle n'a ni cas lié ni validation humaine ; sinon elle
    est FUSIONNÉE dans l'autre (fusionner_pre_source), qui garde ses
    cas et sa validation.
    Retourne (url_finale, media_id, source_id), "doublon" (rien à
    scraper) ou None (non résolu)."""
    finale = google_news.resoudre_lien_google(lien)
    if not finale:
        return None
    cle = normaliser_url_article(finale)
    flux_id, flag = conn.execute(
        "SELECT flux_id, cas_flag_reel FROM pre_sources WHERE id = ?",
        (pre_source_id,)).fetchone()
    autre = conn.execute(
        "SELECT id, source_id FROM pre_sources WHERE id != ? AND "
        "(url_norm = ? OR (flux_id = ? AND url_page = ?)) "
        "ORDER BY source_id IS NULL, id LIMIT 1",
        (pre_source_id, cle, flux_id, finale)).fetchone()
    if autre:
        lie_a_un_cas = conn.execute(
            "SELECT 1 FROM cas_sources WHERE pre_source_id = ? LIMIT 1",
            (pre_source_id,)).fetchone() is not None
        if not lie_a_un_cas and flag is None:
            supprimer_pre_source(conn, pre_source_id)
            log(f"    [GOOGLE DOUBLON] pre_source {pre_source_id} supprimée : "
                f"article déjà en base (pre_source {autre[0]}) -> {finale[:90]}")
        else:
            # gardée telle quelle, elle resterait dans la file et
            # serait résolue à chaque lot : fusionnée dans l'autre
            reporte = fusionner_pre_source(conn, pre_source_id, autre[0], finale)
            log(f"    [GOOGLE DOUBLON] pre_source {pre_source_id} fusionnée dans "
                f"la pre_source {autre[0]} (même article) : {reporte} reporté(s)")
        conn.commit()
        return "doublon"
    media = media_pour_url(conn, finale, None)
    conn.execute(
        "UPDATE pre_sources SET url_origine = COALESCE(url_origine, ?), "
        "url_page = ?, url_norm = ?, media_id = COALESCE(?, media_id) "
        "WHERE id = ?",
        (lien, finale, cle, media, pre_source_id))
    ligne = conn.execute("SELECT id FROM sources WHERE url_norm = ? LIMIT 1",
                         (cle,)).fetchone()
    if ligne:
        conn.execute("UPDATE pre_sources SET source_id = ? WHERE id = ?",
                     (ligne[0], pre_source_id))
    conn.commit()
    media_id = conn.execute("SELECT media_id FROM pre_sources WHERE id = ?",
                            (pre_source_id,)).fetchone()[0]
    return finale, media_id, (ligne[0] if ligne else None)


def _attente_google_s(echecs):
    """Délai avant de retenter un lien Google non résolu :
    6 h, 12 h, 24 h puis 48 h selon le nombre d'échecs."""
    return min(48, 6 * 2 ** max(0, echecs - 1)) * 3600


def preparer_liens_google(conn, cibles, plafond=None, etat=None):
    """Avant scraping : les pre_sources dont l'URL est un
    lien Google sont résolues (au plus `plafond` par appel,
    CONFIG google_news.max_a_resoudre_par_passage) ; résolues -> la
    cible porte l'URL finale (ou disparaît si cette URL est déjà
    scrapée : liée sans nouveau scraping) ; non résolues -> retirées
    de la file. cibles : tuples (pre_source_id, url, media_id, nom).

    Pour que la file avance :
      - les pages ordinaires passent AVANT les liens Google résolus
        (ordre conservé dans chaque groupe) ;
      - un lien non résolu est mémorisé (etat["google_non_resolus"]) et
        n'est retenté qu'après 6 h, 12 h, 24 h puis 48 h ; il ne
        reprend donc pas tout le temps de chaque lot du rattrapage."""
    cfg_gn = CONFIG.get("google_news", {})
    plafond = (cfg_gn.get("max_a_resoudre_par_passage", 60)
               if plafond is None else plafond)
    memoire = (etat if etat is not None else {}).setdefault("google_non_resolus", {})
    maintenant_s = time.time()
    ordinaires, resolues_l = [], []
    essais = resolues = liees = reportees = doublons = en_pause = 0
    for cible in cibles:
        p_id, url, media_id, nom = cible
        if not est_lien_google(url):
            ordinaires.append(cible)
            continue
        info = memoire.get(str(p_id))
        if info and maintenant_s - info.get("dernier", 0) < _attente_google_s(
                info.get("echecs", 1)):
            en_pause += 1
            continue
        if essais >= plafond:
            reportees += 1
            continue
        essais += 1
        if essais > 1:
            time.sleep(max(0.0, cfg_gn.get("delai_resolution_s", 0.5)))
        try:
            res = corriger_lien_google_pre_source(conn, p_id, url)
        except sqlite3.Error as exc:
            # une erreur sur un article n'arrête pas la file
            conn.rollback()
            log(f"    [GOOGLE ERREUR] pre_source {p_id} : {type(exc).__name__}: "
                f"{exc} ; article laissé de côté", file=sys.stderr)
            res = None
        if res is None:
            reportees += 1
            memoire[str(p_id)] = {
                "echecs": (info or {}).get("echecs", 0) + 1, "dernier": maintenant_s}
            continue
        memoire.pop(str(p_id), None)
        if res == "doublon":
            doublons += 1
            continue
        finale, media_id, source_id = res
        if source_id is not None:
            liees += 1
            continue
        resolues += 1
        ligne = conn.execute("SELECT nom FROM fournisseur_source WHERE id = ?",
                             (media_id,)).fetchone()
        resolues_l.append((p_id, finale, media_id, ligne[0] if ligne else nom))
    if essais or reportees or en_pause:
        log(f"  [GOOGLE] liens de redirection avant scraping : {resolues} "
            f"résolu(s), {liees} lié(s) à une page déjà scrapée, "
            f"{doublons} doublon(s) d'un article déjà en base, "
            f"{reportees} non résolu(s) ou au-delà du plafond, {en_pause} en "
            "pause après un échec (retentés plus tard)")
    return ordinaires + resolues_l
