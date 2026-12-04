#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
importer_referentiel.py v1.0 — import des données de référence
==============================================================

DFG libertés culturelles. Recharge dans une base (en général vide,
tout juste créée par init_base.py) les CSV écrits par
exporter_referentiel.py : fournisseurs, puis flux (rattachés à leur
média par son nom), orientations, communes.

Idempotent : une ligne déjà présente (même nom, même URL de flux, même
code INSEE) est laissée telle quelle ; --mettre-a-jour la remplace par
les valeurs du fichier. Un fichier absent du répertoire est sauté. Tout
ou rien : un fichier mal formé annule l'import entier. Règles détaillées :
data_ref/referentiel.py.

Usage (base neuve) :
  uv run python data_ref/init_base.py
  uv run python data_ref/importer_referentiel.py
  uv run python data_ref/importer_referentiel.py --repertoire sauvegarde/ref --db autre.db

Défauts : base output/libertes_culturelles.db, répertoire
output/referentiel/.
"""

import argparse
import os
import sqlite3
import sys
# Lancement comme fichier (uv run python data_ref/importer_referentiel.py) :
# la racine du dépôt est ajoutée au chemin de recherche des imports.
# Inutile avec : uv run python -m data_ref.importer_referentiel
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from commun import chemins as CHEMINS
from commun import journal as JOURNAL
from data_ref import referentiel as REF
from data_ref.exporter_referentiel import REPERTOIRE_DEFAUT

VERSION = "v1.0"


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def parser_arguments():
    """Options de la ligne de commande (voir --help)."""
    ap = argparse.ArgumentParser(
        description="Import du référentiel (CSV de exporter_referentiel.py) "
                    "dans une base initialisée. Idempotent.")
    ap.add_argument("--version", action="version",
                    version="importer_referentiel.py " + VERSION)
    ap.add_argument("--db", default=CHEMINS.BASE_DEFAUT,
                    help="base SQLite (défaut : output/libertes_culturelles.db)")
    ap.add_argument("--repertoire", default=REPERTOIRE_DEFAUT,
                    help="répertoire des CSV (défaut : output/referentiel)")
    ap.add_argument("--tables", nargs="+", choices=list(REF.TABLES),
                    default=list(REF.TABLES),
                    help="tables à importer (défaut : toutes)")
    ap.add_argument("--mettre-a-jour", action="store_true",
                    help="remplacer les lignes déjà présentes par celles "
                         "du fichier (défaut : laissées telles quelles)")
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

    if not os.path.isdir(args.repertoire):
        log("[REFUS] répertoire introuvable : " + os.path.abspath(args.repertoire))
        sys.exit(1)
    chemin, existe, essais = CHEMINS.resoudre_chemin_base(args.db)
    if not existe:
        log("[REFUS] base introuvable (créez-la avec init_base.py). "
            "Emplacements essayés : "
            + " ; ".join(os.path.abspath(c) for c in essais))
        sys.exit(1)
    conn = sqlite3.connect(chemin, timeout=30)
    conn.execute("PRAGMA busy_timeout = 30000")
    try:
        resultats = REF.importer(conn, args.repertoire, args.tables,
                                 args.mettre_a_jour)
    except (REF.ErreurReferentiel, sqlite3.Error) as e:
        log("[REFUS] " + str(e) + " — rien n'a été importé.")
        sys.exit(1)
    finally:
        conn.close()

    for nom, (bilan, messages) in resultats.items():
        fichier = REF.TABLES[nom]["fichier"]
        if bilan is None:
            log("[INFO] " + fichier + " absent : table " + nom + " non importée")
            continue
        log("[OK] " + fichier + " : "
            + ", ".join(str(n) + " " + k for k, n in bilan.items()))
        for m in messages:
            log("[ATTENTION] " + m)
    log("[OK] import terminé dans " + chemin)


if __name__ == "__main__":
    main()
