"""
regrouper_cas_articles.py v1.0 — un seul cas par article, une ligne par article
=============================================================================

DFG libertés culturelles. Remet en ordre les cas existants selon deux
règles que le scoring applique désormais au fil de l'eau
(scoring/nlp_scoring.py) :

  1. Un seul cas par article. Plusieurs entrées d'un même article
     (flux RSS, recherche Google...) ont pu créer chacune un cas avant
     que le lien Google soit résolu ou la page scrapée. Les cas qui
     partagent un article (même pre_source, ou même page) sont
     fusionnés dans le cas principal (fusionner_cas_article : celui
     qui porte une décision humaine, sinon le plus ancien). Si
     plusieurs de ces cas ont été validés ou corrigés à la main, rien
     n'est fusionné : ils sont listés, à trancher (le rapport
     doublons_probables les remonte avec l'indice « même article »).
  2. Une ligne par article dans un cas (regrouper_lignes_cas) : la
     ligne créée quand l'article n'était connu que par son lien Google
     et celle de la page scrapée sont réunies ; l'URL de référence est
     celle de la page (jamais un lien Google si la page est connue).

Modes :
  défaut      : REPÉRAGE, tout est calculé puis annulé (rien n'est
                modifié) ;
  --appliquer : copie de sauvegarde de la base (data_ref/
                sauvegarder_base.py), puis écriture.

Les descriptions qui répètent le titre (autre correction du
08/12/2026) se corrigent par un rescorage : nlp_scoring.py.

Usage :
  uv run python src/nettoyage/regrouper_cas_articles.py
  uv run python src/nettoyage/regrouper_cas_articles.py --appliquer
"""

import argparse
import os
import sys

# Lancement comme fichier (uv run python src/nettoyage/regrouper_cas_articles.py) : le
# dossier src/ est ajouté au chemin de recherche des imports
# (« from commun import ... »). Inutile depuis src/ : uv run python -m nettoyage.regrouper_cas_articles
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from commun import base as BASE
from commun import chemins as CHEMINS
from commun import journal as JOURNAL
from data_ref import sauvegarder_base as SAUVEGARDE
from scoring import nlp_scoring as NLP

VERSION = "v1.0"


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def articles_a_plusieurs_cas(conn):
    """[(article, [cas_id, ...])] : articles portés par deux cas ou plus.
    Article : la page si elle est connue (directement ou par la
    pre_source), sinon la pre_source. Seuls des cas qui partagent
    DIRECTEMENT un article sont réunis (jamais de proche en proche)."""
    par_article = {}
    for cas_id, pid, sid in conn.execute(
            "SELECT cs.cas_id, cs.pre_source_id, "
            "COALESCE(cs.source_id, p.source_id) FROM cas_sources cs "
            "LEFT JOIN pre_sources p ON p.id = cs.pre_source_id"):
        if sid:
            cle = ("source", sid)
        elif pid:
            cle = ("pre_source", pid)
        else:
            continue
        par_article.setdefault(cle, set()).add(cas_id)
    return sorted((cle, sorted(ids)) for cle, ids in par_article.items()
                  if len(ids) > 1)


def regrouper(conn):
    """Applique les deux règles (dans la transaction en cours).
    Retourne (cas fusionnés, groupes non fusionnés, lignes corrigées)."""
    fusionnes, non_fusionnes = 0, []
    for (genre, ident), _ in articles_a_plusieurs_cas(conn):
        # cas de l'article relus après les fusions précédentes
        cas_ids = (NLP.cas_de_l_article(conn, source_id=ident) if genre == "source"
                   else NLP.cas_de_l_article(conn, pre_source_id=ident))
        if len(cas_ids) < 2:
            continue
        if NLP.fusionner_cas_article(conn, cas_ids):
            fusionnes += len(cas_ids) - 1
        else:
            non_fusionnes.append(cas_ids)
    lignes = 0
    for (cas_id,) in conn.execute("SELECT id FROM cas ORDER BY id").fetchall():
        lignes += NLP.regrouper_lignes_cas(conn, cas_id)
    return fusionnes, non_fusionnes, lignes


def main():
    """Ligne de commande : options dans --help, usage dans l'en-tête du module."""
    ap = argparse.ArgumentParser(
        description="Un seul cas par article, une ligne par article dans "
                    "un cas. Défaut : repérage sans modification.")
    ap.add_argument("--version", action="version",
                    version=f"regrouper_cas_articles.py {VERSION}")
    CHEMINS.ajouter_option_db(ap)
    ap.add_argument("--appliquer", action="store_true",
                    help="écrire (après une copie de sauvegarde) ; sinon "
                         "repérage seul")
    args = ap.parse_args()
    JOURNAL.configurer("nettoyage")
    chemin, existe, essais = CHEMINS.resoudre_chemin_base(args.db)
    if not existe:
        log("[REFUS] base introuvable. Emplacements essayés : "
            + " ; ".join(os.path.abspath(c) for c in essais))
        sys.exit(1)
    log(f"[{'APPLICATION' if args.appliquer else 'REPÉRAGE'}] "
        f"regrouper_cas_articles.py {VERSION} : {chemin}")
    if args.appliquer and not SAUVEGARDE.sauvegarder(chemin, suffixe="avant-regroupement",
                                                     log=log):
        log("[REFUS] copie de sauvegarde impossible : rien n'est modifié.")
        sys.exit(1)
    conn = BASE.connecter(chemin)
    try:
        fusionnes, non_fusionnes, lignes = regrouper(conn)
        if args.appliquer:
            BASE.valider(conn)
        else:
            conn.rollback()
    finally:
        conn.close()
    log(f"[BILAN] {fusionnes} cas fusionné(s) dans le cas principal de leur "
        f"article ; {lignes} ligne(s) d'article réunie(s) ou corrigée(s) "
        "(lien Google remplacé par l'URL de la page)")
    for groupe in non_fusionnes:
        log(f"[À TRANCHER] cas {', '.join(map(str, groupe))} : même article, "
            "plusieurs cas validés ou corrigés à la main")
    if not args.appliquer:
        log("Repérage seul : rien n'a été modifié (--appliquer pour écrire).")


if __name__ == "__main__":
    main()
