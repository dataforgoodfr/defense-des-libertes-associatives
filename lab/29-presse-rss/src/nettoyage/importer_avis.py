"""
importer_avis.py v1.2 — reporter des validations humaines d'un fichier
dans cas_flag_reel (et cas_sma)
======================================================================

Deux fichiers d'entrée sont reconnus (séparateur « ; », UTF-8), d'après
leurs colonnes :

1. Fichier de relecture du rapport priorites (--avec-texte), une fois
   les colonnes « avis (1 = cas, 0 = pas un cas) » et « justification »
   remplies par un relecteur :
     table_a_valider  sources ou pre_sources (table à mettre à jour)
     id               identifiant de l'article dans cette table
     avis ...         1 (cas) ou 0 (pas un cas) ; vide = ligne ignorée
     justification    lue seulement pour --sans-a-confirmer

2. Export détaillé du rapport export_cas (export_article_detail.csv ;
   l'export simple export_article.csv n'a pas les colonnes de validation),
   pour reporter dans une base les
   validations d'une autre (base restaurée depuis une sauvegarde plus
   ancienne, par exemple). Les deux formats sont lus : une ligne par
   article (exports d'avant le 08/12/2026) ou une ligne par cas, les
   colonnes des articles portant alors une valeur par article séparées
   par « | » (colonne nb_articles), dans le même ordre d'une colonne à
   l'autre :
     pre_source_id, cas_flag_reel_pre_source -> pre_sources.cas_flag_reel
     source_id, cas_flag_reel_source         -> sources.cas_flag_reel
     source_id, cas_sma                      -> sources.cas_sma
     titre_article                            contrôle (voir ci-dessous)
   Les identifiants viennent de la base exportée : chaque article est
   donc contrôlé par son titre. Si ni le titre de la pre_source ni celui
   de la source reliée ne se retrouvent dans la cellule titre_article
   de sa ligne (casse et espaces ignorés ; la cellule peut réunir les
   titres de plusieurs articles), l'article est classé « titre
   différent » et n'est pas modifié. Une ligne dont les colonnes
   d'articles n'ont pas le même nombre de valeurs est écartée
   (« ligne mal formée »). La validation
   du cas lui-même (cas_avere) n'est pas reportée : un cas recréé au
   rescorage reçoit un nouvel identifiant.

Seules les lignes du fichier sont touchées, et seulement les colonnes
ci-dessus. Un article qui revient plusieurs fois dans le fichier
(plusieurs groupes de priorité, plusieurs cas) n'est traité qu'une
fois ; si ses valeurs se contredisent, il est laissé de côté et listé.

Un article déjà validé n'est pas modifié, sauf avec --ecraser : un
avis humain déjà saisi prime sur le fichier.

Modes :
  défaut       simulation : bilan de ce qui serait fait, rien n'est
               écrit ;
  --appliquer  écrit les valeurs (une seule transaction : en cas
               d'erreur, rien n'est écrit).

Bilan affiché : modifiés, déjà à la même valeur, déjà validés
autrement (non modifiés sans --ecraser), introuvables dans la base,
titres différents, valeurs contradictoires, valeurs non reconnues,
lignes « à confirmer » écartées.

Usage :
  uv run python src/nettoyage/importer_avis.py output/priorites_avis.csv
  uv run python src/nettoyage/importer_avis.py output/priorites_avis.csv --appliquer
  uv run python src/nettoyage/importer_avis.py output/export_article_detail.csv
"""

import argparse
import csv
import os
import sys

# Lancement comme fichier (uv run python src/nettoyage/importer_avis.py) : le
# dossier src/ est ajouté au chemin de recherche des imports
# (« from commun import ... »). Inutile depuis src/ : uv run python -m nettoyage.importer_avis
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from commun import base as BASE
from commun import chemins as CHEMINS
from commun import journal as JOURNAL

VERSION = "v1.2"

# tables dont cas_flag_reel peut être renseigné depuis le fichier
TABLES = ("sources", "pre_sources")
# export_cas : colonne de l'export -> (table, colonne de l'identifiant,
# colonne de la base)
COLONNES_EXPORT = {
    "cas_flag_reel_pre_source": ("pre_sources", "pre_source_id", "cas_flag_reel"),
    "cas_flag_reel_source": ("sources", "source_id", "cas_flag_reel"),
    "cas_sma": ("sources", "source_id", "cas_sma"),
}
# repère, dans la justification, des avis que le relecteur n'a pas
# tranchés (écartés avec --sans-a-confirmer)
MARQUE_A_CONFIRMER = "à confirmer"


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def _regrouper(par_article, anomalies):
    """Un seul avis par article et par colonne ; les avis qui se
    contredisent sont listés et laissés de côté."""
    avis = {}
    for cle, valeurs in par_article.items():
        if len(valeurs) > 1:
            anomalies["avis contradictoires"].append(
                f"{cle[0]} {cle[1]} ({cle[2]})")
        else:
            avis[cle] = valeurs.pop()
    return avis


def lire_avis(chemin, sans_a_confirmer):
    """Lit le fichier (relecture du rapport priorites, ou export_cas :
    voir l'en-tête). Retourne (avis, titres, anomalies) :
    avis = {(table, id, colonne): 0 ou 1}, un seul par article et colonne ;
    titres = {(table, id): titre attendu} (export_cas seulement, pour le
    contrôle) ; anomalies = {catégorie: [description, ...]}."""
    with open(chemin, encoding="utf-8-sig", newline="") as f:
        entete = next(csv.reader(f, delimiter=";"), [])
    if "cas_flag_reel_pre_source" in entete:
        return lire_export_cas(chemin)
    avis, anomalies = _lire_relecture(chemin, sans_a_confirmer)
    return avis, {}, anomalies


def _lire_relecture(chemin, sans_a_confirmer):
    """Fichier de relecture du rapport priorites : (avis, anomalies)."""
    anomalies = {"avis non reconnu": [], "avis contradictoires": [],
                 "à confirmer écarté": [], "table inconnue": []}
    with open(chemin, encoding="utf-8-sig", newline="") as f:
        lecteur = csv.reader(f, delimiter=";")
        entete = next(lecteur)
        try:
            i_table = entete.index("table_a_valider")
            i_id = entete.index("id")
        except ValueError:
            raise SystemExit("[REFUS] colonnes table_a_valider et id "
                             "attendues (fichier du rapport priorites), "
                             "ou colonnes de l'export_cas") from None
        i_avis = next((i for i, c in enumerate(entete)
                       if c.startswith("avis")), None)
        if i_avis is None:
            raise SystemExit("[REFUS] colonne « avis » introuvable")
        i_just = entete.index("justification") \
            if "justification" in entete else None

        par_article = {}
        ecartes = set()           # articles « à confirmer » écartés
        for n, ligne in enumerate(lecteur, start=2):   # n = ligne du fichier
            if len(ligne) <= max(i_table, i_id, i_avis):
                continue
            table, ident = ligne[i_table].strip(), ligne[i_id].strip()
            valeur = ligne[i_avis].strip()
            if not valeur:
                continue                                # pas d'avis
            if table not in TABLES:
                anomalies["table inconnue"].append(f"ligne {n} : {table}")
                continue
            if valeur not in ("0", "1") or not ident.isdigit():
                anomalies["avis non reconnu"].append(
                    f"ligne {n} : {table} {ident} avis « {valeur} »")
                continue
            just = ligne[i_just] if i_just is not None else ""
            if sans_a_confirmer and MARQUE_A_CONFIRMER in just.lower():
                ecartes.add((table, int(ident), "cas_flag_reel"))
                continue
            par_article.setdefault((table, int(ident), "cas_flag_reel"),
                                   set()).add(int(valeur))

    avis = _regrouper(par_article, anomalies)
    # un article écarté « à confirmer » sur une ligne mais retenu sur
    # une autre est traité : il ne compte pas parmi les écartés
    anomalies["à confirmer écarté"] = [
        f"{t} {i}" for t, i, _ in sorted(ecartes - set(par_article))]
    return avis, anomalies


# séparateur des valeurs d'articles dans une ligne par cas (export_cas)
SEPARATEUR_ARTICLES = " | "


def _articles_de_la_ligne(ligne):
    """[{colonne: valeur}] : un dictionnaire par article de la ligne.
    Ligne par article : un seul ; ligne par cas : les colonnes
    d'identifiants et de validations sont découpées sur « | ». None si
    elles n'ont pas toutes le même nombre de valeurs."""
    colonnes = {"pre_source_id", "source_id", *COLONNES_EXPORT}
    valeurs = {c: (ligne.get(c) or "").split(SEPARATEUR_ARTICLES) for c in colonnes}
    nombre = max(len(v) for v in valeurs.values())
    if any(len(v) != nombre for v in valeurs.values()):
        return None
    return [{c: valeurs[c][k].strip() for c in colonnes} for k in range(nombre)]


def lire_export_cas(chemin):
    """Export du rapport export_cas : (avis, titres, anomalies)."""
    anomalies = {"avis non reconnu": [], "avis contradictoires": [],
                 "ligne mal formée": []}
    par_article, titres = {}, {}
    with open(chemin, encoding="utf-8-sig", newline="") as f:
        for n, ligne in enumerate(csv.DictReader(f, delimiter=";"), start=2):
            articles = _articles_de_la_ligne(ligne)
            if articles is None:
                anomalies["ligne mal formée"].append(
                    f"ligne {n} (cas {ligne.get('cas_id', '?')}) : nombre de "
                    "valeurs différent d'une colonne d'article à l'autre")
                continue
            for article in articles:
                for colonne_fichier, (table, col_id, colonne) in COLONNES_EXPORT.items():
                    valeur, ident = article[colonne_fichier], article[col_id]
                    if not valeur or not ident:
                        continue                # pas de validation, pas d'article
                    if valeur not in ("0", "1") or not ident.isdigit():
                        anomalies["avis non reconnu"].append(
                            f"ligne {n} : {colonne_fichier} « {valeur} » (id {ident})")
                        continue
                    par_article.setdefault((table, int(ident), colonne),
                                           set()).add(int(valeur))
                    # contrôle : titres de tous les articles de la ligne
                    titres[(table, int(ident))] = ligne.get("titre_article") or ""
    return _regrouper(par_article, anomalies), titres, anomalies


def _normaliser_titre(titre):
    """Titre comparable : espaces réduits, casse ignorée."""
    return " ".join((titre or "").split()).casefold()


def titres_base(conn, table, ident):
    """Titres sous lesquels un article est connu dans la base : le sien
    et celui de l'article relié (source d'une pre_source, pre_sources
    d'une source) ; l'export donne le titre de la source s'il existe,
    sinon celui de la pre_source."""
    if table == "pre_sources":
        requete = ("SELECT p.titre, s.titre FROM pre_sources p LEFT JOIN "
                   "sources s ON s.id = p.source_id WHERE p.id = ?")
    else:
        requete = ("SELECT s.titre, p.titre FROM sources s LEFT JOIN "
                   "pre_sources p ON p.source_id = s.id WHERE s.id = ?")
    return {_normaliser_titre(t) for ligne in conn.execute(requete, (ident,))
            for t in ligne if t}


def classer(conn, avis, ecraser, titres=None):
    """Compare chaque avis à la base. Retourne {catégorie: [(table, id,
    colonne, ancienne valeur, avis)]} ; seules « à modifier » et, avec
    --ecraser, « déjà validé autrement » seront écrites. titres : titre
    attendu de chaque article (export_cas : cellule titre_article de sa
    ligne, qui peut réunir plusieurs titres) ; si aucun titre de
    l'article en base n'y figure, l'article est classé « titre
    différent », jamais écrit."""
    titres = titres or {}
    classes = {"à modifier": [], "déjà à la même valeur": [],
               "déjà validé autrement": [], "introuvable": [],
               "titre différent": []}
    for (table, ident, colonne), valeur in sorted(avis.items()):
        ligne = conn.execute(
            f"SELECT {colonne} FROM {table} WHERE id = ?",
            (ident,)).fetchone()
        attendu = titres.get((table, ident))
        if ligne is None:
            classes["introuvable"].append((table, ident, colonne, None, valeur))
        elif attendu and not any(
                t in _normaliser_titre(attendu)
                for t in titres_base(conn, table, ident)):
            classes["titre différent"].append(
                (table, ident, colonne, ligne[0], valeur))
        elif ligne[0] is None:
            classes["à modifier"].append((table, ident, colonne, None, valeur))
        elif ligne[0] == valeur:
            classes["déjà à la même valeur"].append(
                (table, ident, colonne, ligne[0], valeur))
        else:
            classes["déjà validé autrement"].append(
                (table, ident, colonne, ligne[0], valeur))
    if ecraser:
        classes["à modifier"] += classes["déjà validé autrement"]
    return classes


def parser_arguments():
    """Options de la ligne de commande (voir --help)."""
    ap = argparse.ArgumentParser(
        description="Reporter dans cas_flag_reel (sources, pre_sources) "
                    "et cas_sma les validations d'un fichier de relecture "
                    "du rapport priorites ou d'un export_cas. Défaut : "
                    "simulation sans écriture.")
    ap.add_argument("fichier", help="CSV de relecture ou export_cas "
                                    "(séparateur ;)")
    ap.add_argument("--version", action="version",
                    version=f"importer_avis.py {VERSION}")
    CHEMINS.ajouter_option_db(ap)
    ap.add_argument("--appliquer", action="store_true",
                    help="écrire les avis (sinon simulation)")
    ap.add_argument("--ecraser", action="store_true",
                    help="remplacer aussi les validations déjà saisies "
                         "qui diffèrent de l'avis")
    ap.add_argument("--sans-a-confirmer", action="store_true",
                    help="ignorer les lignes dont la justification "
                         "contient « à confirmer »")
    return ap.parse_args()


def main():
    """Ligne de commande : options dans --help, usage dans l'en-tête du module."""
    for flux_sortie in (sys.stdout, sys.stderr):   # Windows : accents
        try:
            flux_sortie.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    args = parser_arguments()
    JOURNAL.configurer("nettoyage")

    if not os.path.exists(args.fichier):
        log(f"[REFUS] fichier introuvable : {args.fichier}")
        sys.exit(1)
    chemin, existe, essais = CHEMINS.resoudre_chemin_base(args.db)
    if not existe:
        log("[REFUS] base introuvable. Emplacements essayés : "
            + " ; ".join(os.path.abspath(c) for c in essais))
        sys.exit(1)

    avis, titres, anomalies = lire_avis(args.fichier, args.sans_a_confirmer)
    conn = BASE.connecter(chemin)
    classes = classer(conn, avis, args.ecraser, titres)

    mode = "APPLICATION" if args.appliquer else "SIMULATION"
    log(f"[{mode}] {len(avis)} validation(s) d'article dans "
        f"{os.path.basename(args.fichier)} ; base {chemin}")
    for nom, lignes in classes.items():
        if nom == "déjà validé autrement" and args.ecraser:
            nom += " (remplacés : --ecraser)"
        log(f"      {nom:<45} {len(lignes):>4}")
    for nom, lignes in anomalies.items():
        if lignes:
            log(f"      {nom:<45} {len(lignes):>4}")
    # détail des cas à regarder : rien n'y est écrit sans action
    for table, ident, colonne, ancien, valeur in classes["déjà validé autrement"][:30]:
        log(f"      [DIFFÉRENT] {table} {ident} {colonne} : base {ancien}, "
            f"fichier {valeur}")
    for table, ident, colonne, _, _ in classes["introuvable"][:30]:
        log(f"      [INTROUVABLE] {table} {ident} ({colonne})")
    for table, ident, colonne, _, _ in classes["titre différent"][:30]:
        log(f"      [TITRE DIFFÉRENT] {table} {ident} ({colonne}) : "
            f"« {titres.get((table, ident), '')[:70]} »")
    for desc in (anomalies["avis contradictoires"] + anomalies["avis non reconnu"]
                 + anomalies.get("ligne mal formée", [])):
        log(f"      [ANOMALIE] {desc}")

    a_ecrire = classes["à modifier"]
    if not args.appliquer:
        log(f"[SIMULATION] {len(a_ecrire)} validation(s) seraient écrites ; "
            "relancer avec --appliquer pour écrire")
        conn.close()
        return
    with conn:                      # une transaction : tout ou rien
        for table, ident, colonne, _, valeur in a_ecrire:
            conn.execute(f"UPDATE {table} SET {colonne} = ? "
                         "WHERE id = ?", (valeur, ident))
    conn.close()
    par_colonne = {}
    for table, _, colonne, _, _ in a_ecrire:
        par_colonne[f"{table}.{colonne}"] = par_colonne.get(f"{table}.{colonne}", 0) + 1
    log(f"[ÉCRIT] {len(a_ecrire)} validation(s) écrite(s) ("
        + ", ".join(f"{c} : {n}" for c, n in sorted(par_colonne.items())) + ")")


if __name__ == "__main__":
    main()
