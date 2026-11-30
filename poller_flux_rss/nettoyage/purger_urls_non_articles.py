# -*- coding: utf-8 -*-
"""
purger_urls_non_articles.py v1.0 — supprimer les pre-sources/sources
pointant sur des URL non articles (images...)
===============================================================

DFG libertés culturelles. Certains flux (Le Monde, BFMTV,
franceinfo...) publient des items d'image (img.lemde.fr,
images.bfmtv.com...) : ces URL ne peuvent pas être des articles.
Le poller les ignore à l'insertion ; ce script NETTOIE les lignes
entrées avant ce contrôle. Lancer d'abord recuperer_urls_non_articles.py,
qui retrouve l'article caché derrière une partie de ces lignes.

Supprime, si rien d'autre ne s'y attache :
- les pre_sources dont url_page est une URL non article ;
- les sources dont url est une URL non article, une fois que plus
  aucune pre_source ne pointe dessus ;
- les scores (cible_type pre_source/source) des lignes supprimées.

Ne touche JAMAIS : les lignes liées à un cas (cas_sources bloque,
elles sont listées pour décision manuelle), les journaux
(journal_scrapings reste l'historique, FK remises à NULL), les
fournisseurs et flux.

Par défaut : REPÉRAGE uniquement (rien n'est modifié). Ajoutez
--appliquer pour supprimer. Idempotent : relancer trouve 0.

Usage :
  uv run python nettoyage/purger_urls_non_articles.py --db output/libertes_culturelles.db
  uv run python nettoyage/purger_urls_non_articles.py --db ... --appliquer
"""

import argparse
import os
import sqlite3
import sys
import urllib.parse
# Lancement comme fichier (uv run python nettoyage/purger_urls_non_articles.py) : la
# racine du dépôt est ajoutée au chemin de recherche des imports
# (« from commun import ... »). Inutile avec : uv run python -m nettoyage.purger_urls_non_articles
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from commun import chemins as CHEMINS
from commun import journal as JOURNAL

VERSION = "v1.0"

# Mêmes extensions que le poller (collecte/outils.py, _EXT_NON_ARTICLE,
# est_url_article) : à garder identiques
EXT_NON_ARTICLE = (".jpg", ".jpeg", ".png", ".gif", ".webp",
                   ".bmp", ".svg", ".avif", ".tif", ".tiff",
                   ".ico", ".mp3", ".mp4", ".webm", ".mov", ".pdf")


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def est_url_article(url):
    """Même règle que collecte.outils.est_url_article : extension du
    chemin (casse ignorée) ; pas d'extension = considérée article."""
    u = (url or "").strip().lower()
    if not u.startswith("http"):
        return True
    chemin = urllib.parse.urlsplit(u).path
    fin = chemin[chemin.rfind("/"):]
    return not any(fin.endswith(ext) for ext in EXT_NON_ARTICLE)


def resoudre_chemin_base(chemin):
    """Chemin relatif résolu depuis la racine du dépôt, puis depuis
    le répertoire courant (commun/chemins.py). Retourne
    (chemin_effectif, existe, essais)."""
    return CHEMINS.resoudre_chemin_base(chemin)


def verifier_base(conn, chemin):
    tables = {t for (t,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    if "pre_sources" not in tables:
        log(f"[REFUS] {chemin} : pas de table pre_sources "
            f"(schéma trop ancien). Lancez d'abord : "
            f"uv run python data_ref/maj_base.py --db \"{chemin}\"")
        sys.exit(1)


def collecter(conn):
    """Retourne (ids_pre, ids_src, pre_bloquees, src_bloquees,
    exemples, par_flux). Analyse complète, aucune écriture."""
    cas_pre = {r[0] for r in conn.execute(
        "SELECT DISTINCT pre_source_id FROM cas_sources "
        "WHERE pre_source_id IS NOT NULL")}
    ids_pre, pre_bloquees, exemples = [], [], []
    for pid, url in conn.execute(
            "SELECT id, url_page FROM pre_sources "
            "WHERE url_page IS NOT NULL"):
        if est_url_article(url):
            continue
        if pid in cas_pre:
            pre_bloquees.append((pid, url))
        else:
            ids_pre.append(pid)
            if len(exemples) < 3:
                exemples.append(url)
    a_suppr = set(ids_pre)
    cas_src = {r[0] for r in conn.execute(
        "SELECT DISTINCT source_id FROM cas_sources "
        "WHERE source_id IS NOT NULL")}
    # pre_sources qui survivront et pointent vers une source
    if a_suppr:
        marqueurs = ",".join(str(i) for i in a_suppr)
        survivantes = dict(conn.execute(
            "SELECT source_id, COUNT(*) FROM pre_sources "
            "WHERE source_id IS NOT NULL AND id NOT IN ({0}) "
            "GROUP BY source_id".format(marqueurs)).fetchall())
    else:
        survivantes = dict(conn.execute(
            "SELECT source_id, COUNT(*) FROM pre_sources "
            "WHERE source_id IS NOT NULL "
            "GROUP BY source_id").fetchall())
    ids_src, src_bloquees = [], []
    for sid, url in conn.execute(
            "SELECT id, url FROM sources"):
        if est_url_article(url):
            continue
        surviantes = survivantes.get(sid, 0)
        lie_cas = sid in cas_src
        if surviantes > 0 or lie_cas:
            src_bloquees.append((sid, url, surviantes, lie_cas))
        else:
            ids_src.append(sid)
    par_flux = conn.execute(
        "SELECT f.id, COALESCE(m.nom,'?'), COUNT(*) "
        "FROM pre_sources p JOIN flux f ON f.id = p.flux_id "
        "LEFT JOIN fournisseur_source m ON m.id = p.media_id "
        "WHERE p.id IN ({0}) GROUP BY f.id, m.nom "
        "ORDER BY COUNT(*) DESC".format(
            ",".join(str(i) for i in a_suppr) or "-1")).fetchall()
    return ids_pre, ids_src, pre_bloquees, src_bloquees, exemples, par_flux


def parser_arguments():
    """Options de la ligne de commande (voir --help)."""
    ap = argparse.ArgumentParser(
        description="Repérer (par défaut) ou supprimer "
                    "(--appliquer) les pre-sources et sources "
                    "pointant sur des URL non articles.")
    ap.add_argument("--version", action="version",
                    version=f"purger_urls_non_articles.py {VERSION}")
    ap.add_argument("--db",
                    default=CHEMINS.BASE_DEFAUT,
                    help="base SQLite (défaut : "
                         "output/libertes_culturelles.db)")
    ap.add_argument("--appliquer", action="store_true",
                    help="supprimer réellement (par défaut : "
                         "repérage seul, rien n'est modifié)")
    return ap.parse_args()


def main():
    """Ligne de commande : options dans --help, usage dans l'en-tête du module."""
    for flux_sortie in (sys.stdout, sys.stderr):   # Windows : accents
        try:
            flux_sortie.reconfigure(encoding="utf-8",
                                     errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    args = parser_arguments()
    JOURNAL.configurer("nettoyage")

    chemin, existe, essais = resoudre_chemin_base(args.db)
    if not existe:
        log("[REFUS] base introuvable. Emplacements essayés : "
            + " ; ".join(os.path.abspath(c) for c in essais))
        sys.exit(1)
    if os.path.abspath(chemin) != os.path.abspath(args.db):
        log(f"[INFO] base résolue : {os.path.abspath(chemin)}")

    conn = sqlite3.connect(chemin, timeout=30)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    verifier_base(conn, chemin)

    (ids_pre, ids_src, pre_bloquees, src_bloquees,
     exemples, par_flux) = collecter(conn)
    mode = "PURGE" if args.appliquer else "REPÉRAGE"
    log(f"[{mode}] URL non articles sur {chemin}")

    log(f"  pre_sources non article : {len(ids_pre)} supprimable(s), "
        f"{len(pre_bloquees)} liée(s) à un cas (conservée(s))")
    for pid, url in pre_bloquees[:3]:
        log(f"    ex. cas, non supprimable : {url}")
    log(f"  sources non article : {len(ids_src)} supprimable(s), "
        f"{len(src_bloquees)} bloquée(s) (pre_source ou cas)")
    for sid, url, surviantes, lie in src_bloquees[:3]:
        log(f"    ex. bloquée ({surviantes} pre_source(s), "
            f"cas={lie}) : {url}")
    if exemples:
        log("  exemples d'URL :")
        for u in exemples:
            log(f"    {u}")
    if par_flux:
        log("  par flux d'origine :")
        for fid, nom, nb in par_flux[:10]:
            log(f"    flux {fid} ({nom}) : {nb} pre-source(s)")

    if not args.appliquer:
        log("[REPÉRAGE] rien n'a été modifié. Relancez avec "
            "--appliquer pour supprimer.")
        conn.close()
        return

    nb_scores = 0
    with conn:                      # une seule transaction
        if ids_pre:
            marques = ",".join("?" * len(ids_pre))
            nb_scores += conn.execute(
                f"DELETE FROM scores WHERE cible_type = 'pre_source' "
                f"AND cible_id IN ({marques})", ids_pre).rowcount
            marques = ",".join("?" * len(ids_pre))
            conn.execute(f"DELETE FROM pre_sources WHERE id IN "
                          f"({marques})", ids_pre)
        if ids_src:
            marques = ",".join("?" * len(ids_src))
            nb_scores += conn.execute(
                f"DELETE FROM scores WHERE cible_type = 'source' "
                f"AND cible_id IN ({marques})", ids_src).rowcount
            marques = ",".join("?" * len(ids_src))
            conn.execute(f"DELETE FROM sources WHERE id IN "
                          f"({marques})", ids_src)
    log(f"[OK] {len(ids_pre)} pre_source(s) et {len(ids_src)} "
        f"source(s) supprimée(s), {nb_scores} score(s) associé(s). "
        f"{len(pre_bloquees) + len(src_bloquees)} ligne(s) bloquée(s) "
        f"conservée(s). Les journaux gardent l'historique.")
    conn.close()


if __name__ == "__main__":
    main()
