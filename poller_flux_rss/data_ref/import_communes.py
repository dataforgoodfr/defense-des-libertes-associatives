#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
import_communes.py v1.0 — référentiel INSEE des communes
========================================================

DFG libertés culturelles. Importe dans la table communes le
référentiel des communes (CSV INSEE, > 30 000 lignes) utilisé par
l'extraction des champs pour reconnaître les communes citées dans un
article et les relier au cas (cas_communes).

Chargement SOUPLE : les colonnes sont détectées parmi les alias
connus — code INSEE (« com », « code_insee », « insee »...) et
nom (« nccenr », « ncc », « nom », « commune »...) ; à défaut il
reste les positions (1re colonne = code, 2e = nom). Séparateur
« ; » ou «,» et encodage UTF-8 (BOM toléré) puis latin-1
essais successifs, pour accepter aussi bien les exports INSEE
que les tableurs.

Upsert par code_insee (UNIQUE) : le même CSV peut être
ré-importé ; les lignes existantes mettent le nom à jour, les
nouvelles sont insérées, rien n'est dupliqué.

Usage :
  uv run python data_ref/import_communes.py --csv communes.csv
  uv run python data_ref/import_communes.py --csv ... --db output/libertes_culturelles.db

La base par défaut est output/libertes_culturelles.db à la racine du
dépôt (commun/chemins.py). Toute table communes absente est
refusée avec appel à init_base.py / maj_base.py.
"""

import argparse
import csv
import os
import sys
from datetime import datetime, timezone
# Lancement comme fichier (uv run python data_ref/import_communes.py) : la
# racine du dépôt est ajoutée au chemin de recherche des imports
# (« from commun import ... »). Inutile avec : uv run python -m data_ref.import_communes
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from commun import chemins as CHEMINS
from commun import journal as JOURNAL

VERSION = "v1.0"

ALIAS_CODE = ("com", "code_insee", "codecommune", "insee", "codcomm",
              "code_commune_insee", "id")
ALIAS_NOM = ("nccenr", "ncc", "nom", "commune", "libelle", "libelle_commune",
             "nom_commune", "nom_officiel")


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def resoudre_chemin_base(chemin):
    """Chemin relatif résolu depuis la racine du dépôt, puis depuis
    le répertoire courant (commun/chemins.py). Retourne
    (chemin_effectif, existe, essais)."""
    return CHEMINS.resoudre_chemin_base(chemin)


def detecter_colonnes(entetes):
    """(index code, index nom) depuis les alias connus ; sinon
    positions par défaut (0, 1). L'alias « com » de l'INSEE a
    priorité sur « id »."""
    entetes = [str(h or "").strip() for h in entetes]

    def trouver(alias):
        for i, h in enumerate(entetes):
            cle = h.lower().strip()
            if cle in alias:
                return i
        for i, h in enumerate(entetes):
            cle = h.lower().strip()
            if cle.startswith(alias):
                return i
        return None

    i_code = trouver(ALIAS_CODE)
    i_nom = trouver(ALIAS_NOM)
    if i_code is None and i_nom is None:
        return 0, 1
    if i_code is None:
        # nom trouvé : le code reste la 1re colonne non-nom
        i_code = 0 if i_nom != 0 else 1
    if i_nom is None:
        # code trouvé : le nom reste la colonne suivante disponible
        i_nom = 0 if i_code != 0 else 1
    return i_code, i_nom


def lire_csv(chemin_csv):
    """Lignes du CSV : séparateur et encodage détectés ; retourne
    (entetes, lignes)."""
    essais_encodage = ("utf-8-sig", "latin-1")
    for encodage in essais_encodage:
        try:
            with open(chemin_csv, encoding=encodage, newline="") as f:
                premiere = f.readline()
                separateur = (";" if premiere.count(";")
                              >= premiere.count(",") else ",")
            with open(chemin_csv, encoding=encodage, newline="") as f:
                lignes = list(csv.reader(f, delimiter=separateur))
            if lignes:
                return lignes[0], lignes[1:]
            return [], []
        except (UnicodeDecodeError, UnicodeError):
            continue
    raise ValueError("encodage non reconnu (essayés : "
                     + ", ".join(essais_encodage) + ")")


def parser_arguments():
    """Options de la ligne de commande (voir --help)."""
    ap = argparse.ArgumentParser(
        description="Import du référentiel des communes (CSV INSEE) "
                    "dans la table communes (upsert par code_insee).")
    ap.add_argument("--version", action="version",
                    version="import_communes.py " + VERSION)
    ap.add_argument("--csv", required=True,
                    help="CSV du référentiel (code INSEE ; nom)")
    ap.add_argument("--db",
                    default=CHEMINS.BASE_DEFAUT,
                    help="base SQLite (défaut : "
                         "output/libertes_culturelles.db)")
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

    if not os.path.exists(args.csv):
        log("[REFUS] CSV introuvable : " + os.path.abspath(args.csv))
        sys.exit(1)
    chemin, existe, essais = resoudre_chemin_base(args.db)
    if not existe:
        log("[REFUS] base introuvable. Emplacements essayés : "
            + " ; ".join(os.path.abspath(c) for c in essais))
        sys.exit(1)
    if os.path.abspath(chemin) != os.path.abspath(args.db):
        log("[INFO] base résolue : " + os.path.abspath(chemin))

    import sqlite3
    conn = sqlite3.connect(chemin, timeout=30)
    conn.execute("PRAGMA busy_timeout = 30000")
    if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' "
            "AND name = 'communes'").fetchone():
        log("[REFUS] " + chemin + " : table communes absente "
            + "(base non initialisée ?). Lancez init_base.py "
            + "ou maj_base.py.")
        sys.exit(1)

    try:
        entetes, lignes = lire_csv(args.csv)
    except ValueError as e:
        log("[REFUS] " + args.csv + " : " + str(e))
        sys.exit(1)
    if not lignes:
        log("[REFUS] " + args.csv + " : CSV vide.")
        sys.exit(1)
    i_code, i_nom = detecter_colonnes(entetes)
    log("[CSV] " + args.csv + " : " + str(len(lignes)) + " ligne(s), "
        + "colonnes code=" + str(i_code + 1) + " (" + str(entetes[i_code])
        + "), nom=" + str(i_nom + 1) + " (" + str(entetes[i_nom]) + ")")

    t0 = datetime.now(timezone.utc)
    inserees, mises_a_jour = 0, 0
    suivi = JOURNAL.Progression("communes", len(lignes))
    for ligne in lignes:
        suivi.avancer()
        if max(i_code, i_nom) >= len(ligne):
            continue
        code = str(ligne[i_code] or "").strip()
        nom = str(ligne[i_nom] or "").strip()
        if not code or not nom:
            continue
        if code.isdigit():
            code = code.zfill(5)     # INSEE : code sur 5 caractères
        curseur = conn.execute(
            "UPDATE communes SET nom = ? WHERE code_insee = ?",
            (nom, code))
        if curseur.rowcount:
            mises_a_jour += 1
        else:
            conn.execute(
                "INSERT OR IGNORE INTO communes (code_insee, nom) "
                "VALUES (?, ?)", (code, nom))
            inserees += 1
    conn.commit()

    total = conn.execute("SELECT COUNT(*) FROM communes").fetchone()[0]
    duree = (datetime.now(timezone.utc) - t0).total_seconds()
    log("[OK] " + str(inserees) + " commune(s) insérée(s), "
        + str(mises_a_jour) + " mise(s) à jour — table communes : "
        + str(total) + " ligne(s) en " + f"{duree:.1f} s.")
    conn.close()


if __name__ == "__main__":
    main()
