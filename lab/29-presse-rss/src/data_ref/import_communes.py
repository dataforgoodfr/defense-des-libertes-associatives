#!/usr/bin/env python3
"""
import_communes.py v1.2 — référentiel INSEE des communes
========================================================

DFG libertés culturelles. Importe dans la table communes le
référentiel des communes (CSV INSEE, > 30 000 lignes) utilisé par
l'extraction des champs pour reconnaître les communes citées dans un
article et les relier au cas (cas_communes).

Fichier conseillé : la liste des communes du Code officiel
géographique de l'INSEE (v_commune_AAAA.csv, page « Code officiel
géographique au 1er janvier AAAA - Téléchargement des fichiers » sur
insee.fr, ou jeu « Code officiel géographique » sur data.gouv.fr).
La liste des communes de France de data.gouv.fr (colonnes code_insee,
nom_standard, typecom, population) convient aussi, et apporte en plus
la population, qui sert à départager les homonymes (Castres du Tarn
plutôt que Castres de l'Aisne) quand le texte ne cite pas le
département. Les deux fichiers peuvent être importés l'un après
l'autre : une colonne absente du fichier ne vide pas la base.

Chargement SOUPLE : les colonnes sont détectées parmi les alias
connus, dans l'ordre de préférence :
  - code INSEE : « com », « code_insee », « insee »... ;
  - nom : d'abord le libellé AVEC article (« libelle » de l'INSEE :
    « La Rochelle » ; « nom_standard »), puis les autres (« nccenr »,
    « nom », « commune »...), « ncc » (majuscules sans article :
    « ROCHELLE ») en dernier ;
  - type de commune (« typecom ») : s'il existe, seules les communes
    (COM) et les arrondissements municipaux de Paris, Lyon et
    Marseille (ARM) sont gardés. Les communes déléguées et associées
    (COMD, COMA) sont écartées : elles portent parfois le même code que
    leur commune nouvelle, dont elles écraseraient le nom. Autres
    types : option --types.
À défaut d'en-tête reconnu, il reste les positions (1re colonne =
code, 2e = nom). Séparateur « ; » ou « , » et encodage UTF-8 (BOM
toléré) puis latin-1 essayés tour à tour, pour accepter aussi bien
les fichiers INSEE que les tableurs.

Upsert par code_insee (UNIQUE) : le même CSV peut être
ré-importé ; les lignes existantes mettent le nom à jour, les
nouvelles sont insérées, rien n'est dupliqué.

Usage :
  uv run python src/data_ref/import_communes.py --csv v_commune_2026.csv
  uv run python src/data_ref/import_communes.py --csv v_commune_2026.csv --types COM

La base par défaut est lab/data/libertes_culturelles.db
(commun/chemins.py). Toute table communes absente est
refusée avec appel à init_base.py / maj_base.py.
"""

import argparse
import csv
import os
import sys
from datetime import UTC, datetime

# Lancement comme fichier (uv run python src/data_ref/import_communes.py) : le
# dossier src/ est ajouté au chemin de recherche des imports
# (« from commun import ... »). Inutile depuis src/ : uv run python -m data_ref.import_communes
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from commun import base as BASE
from commun import chemins as CHEMINS
from commun import journal as JOURNAL

VERSION = "v1.2"

# alias des colonnes, dans l'ordre de PRÉFÉRENCE (le premier présent
# dans le fichier l'emporte, quelle que soit la place de la colonne)
ALIAS_CODE = ("com", "code_insee", "codecommune", "insee", "codcomm",
              "code_commune_insee", "id")
ALIAS_NOM = ("libelle", "nom_standard", "nom_officiel", "nom_commune",
             "libelle_commune", "nccenr", "nom", "commune", "ncc")
ALIAS_TYPE = ("typecom",)
ALIAS_POPULATION = ("population", "population_municipale", "pmun", "ptot")
# types gardés par défaut (colonne typecom) : communes et arrondissements
# municipaux ; COMD (déléguées) et COMA (associées) écartées
TYPES_DEFAUT = ("COM", "ARM")


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def resoudre_chemin_base(chemin):
    """Chemin relatif résolu depuis le dossier du travail, puis depuis
    le répertoire courant (commun/chemins.py). Retourne
    (chemin_effectif, existe, essais)."""
    return CHEMINS.resoudre_chemin_base(chemin)


def trouver_colonne(entetes, alias):
    """Index de la colonne qui correspond au premier alias possible,
    dans l'ordre de préférence des alias : d'abord un nom exact, puis
    un nom qui commence par l'alias ; None sinon."""
    cles = [str(h or "").strip().lower() for h in entetes]
    for a in alias:
        if a in cles:
            return cles.index(a)
    for a in alias:
        for i, cle in enumerate(cles):
            if cle.startswith(a):
                return i
    return None


def detecter_colonnes(entetes):
    """(index code, index nom) depuis les alias connus ; sinon
    positions par défaut (0, 1). L'alias « com » de l'INSEE a
    priorité sur « id », « libelle » sur « ncc »."""
    def trouver(alias):
        return trouver_colonne(entetes, alias)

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
                    help="CSV du référentiel (code INSEE ; nom), par exemple "
                         "v_commune_2026.csv de l'INSEE")
    ap.add_argument("--types", default=",".join(TYPES_DEFAUT),
                    help="types de commune gardés si le fichier a une "
                         "colonne typecom, séparés par des virgules "
                         "(défaut : COM,ARM)")
    CHEMINS.ajouter_option_db(ap)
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

    conn = BASE.connecter(chemin)
    if not BASE.table_existe(conn, "communes"):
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
    i_type = trouver_colonne(entetes, ALIAS_TYPE)
    i_pop = trouver_colonne(entetes, ALIAS_POPULATION)
    if i_pop is not None and "population" not in BASE.colonnes(conn, "communes"):
        log("[AVERTISSEMENT] colonne communes.population absente de la base "
            "(schéma < v18 : lancer maj_base.py) ; population non importée")
        i_pop = None
    types = {t.strip().upper() for t in args.types.split(",") if t.strip()}
    log("[CSV] " + args.csv + " : " + str(len(lignes)) + " ligne(s), "
        + "colonnes code=" + str(i_code + 1) + " (" + str(entetes[i_code])
        + "), nom=" + str(i_nom + 1) + " (" + str(entetes[i_nom]) + ")"
        + (", type=" + str(i_type + 1) + " (" + str(entetes[i_type])
           + ") : gardés " + ", ".join(sorted(types))
           if i_type is not None else "")
        + (", population=" + str(i_pop + 1) + " (" + str(entetes[i_pop]) + ")"
           if i_pop is not None else ""))
    if i_type is not None:
        # types non gardés (COMD, COMA par défaut) : comptés et écartés
        ecartees = {}
        gardees = []
        for ligne in lignes:
            typ = ligne[i_type].strip().upper() if i_type < len(ligne) else ""
            if typ in types:
                gardees.append(ligne)
            else:
                ecartees[typ or "(vide)"] = ecartees.get(typ or "(vide)", 0) + 1
        if ecartees:
            log("[TYPES] écartées : " + ", ".join(
                f"{n} {t}" for t, n in sorted(ecartees.items())))
        lignes = gardees

    t0 = datetime.now(UTC)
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
        population = None
        if i_pop is not None and i_pop < len(ligne):
            brut = str(ligne[i_pop] or "").replace(" ", "").replace("\u202f", "")
            population = int(float(brut)) if brut.replace(".", "", 1).isdigit() else None
        if i_pop is None:
            curseur = conn.execute(
                "UPDATE communes SET nom = ? WHERE code_insee = ?",
                (nom, code))
        else:
            # population absente d'une ligne : la valeur en base est gardée
            curseur = conn.execute(
                "UPDATE communes SET nom = ?, population = COALESCE(?, population) "
                "WHERE code_insee = ?", (nom, population, code))
        if curseur.rowcount:
            mises_a_jour += 1
        else:
            if i_pop is None:
                conn.execute("INSERT OR IGNORE INTO communes (code_insee, nom) "
                             "VALUES (?, ?)", (code, nom))
            else:
                conn.execute("INSERT OR IGNORE INTO communes (code_insee, nom, "
                             "population) VALUES (?, ?, ?)", (code, nom, population))
            inserees += 1
    conn.commit()

    total = conn.execute("SELECT COUNT(*) FROM communes").fetchone()[0]
    duree = (datetime.now(UTC) - t0).total_seconds()
    log("[OK] " + str(inserees) + " commune(s) insérée(s), "
        + str(mises_a_jour) + " mise(s) à jour — table communes : "
        + str(total) + " ligne(s) en " + f"{duree:.1f} s.")
    conn.close()


if __name__ == "__main__":
    main()
