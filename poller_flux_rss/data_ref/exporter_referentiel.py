#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
exporter_referentiel.py v1.0 — export des données de référence
==============================================================

DFG libertés culturelles. Écrit dans un répertoire un CSV par table du
référentiel : fournisseurs, flux, orientations, communes (détail de ce
qui est exporté et de ce qui ne l'est pas : data_ref/referentiel.py).
Ces fichiers suffisent à réalimenter une base vide créée par
init_base.py (importer_referentiel.py).

Usage :
  uv run python data_ref/exporter_referentiel.py
  uv run python data_ref/exporter_referentiel.py --repertoire sauvegarde/ref
  uv run python data_ref/exporter_referentiel.py --tables fournisseurs flux

Défauts : base output/libertes_culturelles.db, répertoire
output/referentiel/ (fichiers existants remplacés).
"""

import argparse
import os
import sqlite3
import sys
# Lancement comme fichier (uv run python data_ref/exporter_referentiel.py) :
# la racine du dépôt est ajoutée au chemin de recherche des imports.
# Inutile avec : uv run python -m data_ref.exporter_referentiel
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from commun import chemins as CHEMINS
from commun import journal as JOURNAL
from data_ref import referentiel as REF

VERSION = "v1.0"
REPERTOIRE_DEFAUT = os.path.join(CHEMINS.RACINE, "output", "referentiel")


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def parser_arguments():
    """Options de la ligne de commande (voir --help)."""
    ap = argparse.ArgumentParser(
        description="Export du référentiel (fournisseurs, flux, "
                    "orientations, communes) en CSV.")
    ap.add_argument("--version", action="version",
                    version="exporter_referentiel.py " + VERSION)
    ap.add_argument("--db", default=CHEMINS.BASE_DEFAUT,
                    help="base SQLite (défaut : output/libertes_culturelles.db)")
    ap.add_argument("--repertoire", default=REPERTOIRE_DEFAUT,
                    help="répertoire des CSV (défaut : output/referentiel)")
    ap.add_argument("--tables", nargs="+", choices=list(REF.TABLES),
                    default=list(REF.TABLES),
                    help="tables à exporter (défaut : toutes)")
    return ap.parse_args()


def main():
    """Ligne de commande : options dans --help, usage dans l'en-tête du module."""
    for flux_sortie in (sys.stdout, sys.stderr):   # Windows : accents
        try:
            flux_sortie.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    args = parser_arguments()
    JOURNAL.configurer("referentiels")

    chemin, existe, essais = CHEMINS.resoudre_chemin_base(args.db)
    if not existe:
        log("[REFUS] base introuvable. Emplacements essayés : "
            + " ; ".join(os.path.abspath(c) for c in essais))
        sys.exit(1)
    conn = sqlite3.connect(chemin, timeout=30)
    try:
        comptes = REF.exporter(conn, args.repertoire, args.tables)
    except REF.ErreurReferentiel as e:
        log("[REFUS] " + chemin + " : " + str(e))
        sys.exit(1)
    finally:
        conn.close()
    for nom, nb in comptes.items():
        log("[OK] " + REF.TABLES[nom]["fichier"] + " : " + str(nb)
            + " ligne(s)")
    log("[OK] référentiel exporté dans " + os.path.abspath(args.repertoire))


if __name__ == "__main__":
    main()
