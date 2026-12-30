#!/usr/bin/env python3
"""
exporter_referentiel.py — export des données de référence
=========================================================

Écrit dans un répertoire un CSV par table du
référentiel : fournisseurs, flux, orientations, communes (détail de ce
qui est exporté et de ce qui ne l'est pas : data_ref/referentiel.py).
Ces fichiers suffisent à réalimenter une base vide créée par
init_base.py (importer_referentiel.py).

Usage :
  uv run python src/data_ref/exporter_referentiel.py
  uv run python src/data_ref/exporter_referentiel.py --repertoire sauvegarde/ref
  uv run python src/data_ref/exporter_referentiel.py --tables fournisseurs flux

Défauts : base lab/data/libertes_culturelles.db, répertoire
output/referentiel/ (fichiers existants remplacés).
"""

import argparse
import os
import sys

# Lancement comme fichier (uv run python src/data_ref/exporter_referentiel.py) :
# le dossier src/ est ajouté au chemin de recherche des imports.
# Inutile depuis src/ : uv run python -m data_ref.exporter_referentiel
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from commun import base as BASE
from commun import chemins as CHEMINS
from commun import journal as JOURNAL
from data_ref import referentiel as REF


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def parser_arguments():
    """Options de la ligne de commande (voir --help)."""
    ap = argparse.ArgumentParser(
        description="Export du référentiel (fournisseurs, flux, "
                    "orientations, communes) en CSV.")
    CHEMINS.ajouter_option_db(ap)
    ap.add_argument("--repertoire", default=REF.REPERTOIRE_DEFAUT,
                    help="répertoire des CSV (défaut : output/referentiel)")
    ap.add_argument("--tables", nargs="+", choices=list(REF.TABLES),
                    default=list(REF.TABLES),
                    help="tables à exporter (défaut : toutes)")
    return ap.parse_args()


def main():
    """Ligne de commande : options dans --help, usage dans l'en-tête du module."""
    args = parser_arguments()
    JOURNAL.configurer("referentiels")

    chemin, existe, essais = CHEMINS.resoudre_chemin_base(args.db)
    if not existe:
        log("[REFUS] base introuvable. Emplacements essayés : "
            + " ; ".join(os.path.abspath(c) for c in essais))
        sys.exit(1)
    conn = BASE.connecter(chemin)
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
