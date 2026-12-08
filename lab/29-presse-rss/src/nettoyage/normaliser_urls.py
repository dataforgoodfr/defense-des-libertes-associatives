"""
normaliser_urls.py v1.0 — remise à niveau des URL de la base existante
=====================================================================

DFG libertés culturelles. Applique aux lignes DÉJÀ en base les règles
d'URL communes (commun/urls.py) que le poller applique à l'insertion :
à relancer après une évolution de ces règles. Base au schéma v11 au
moins (data_ref/maj_base.py).

Étapes, dans l'ordre :
  1. url_origine (pre_sources) : remplie si vide avec le lien exact
     reçu du flux (url_page à défaut), jamais modifiée ensuite ;
  2. url_norm (pre_sources, sources) : recalculée pour TOUTES les
     lignes (les règles de nettoyage peuvent avoir évolué) ;
  3. sources.id_editeur : recalculé depuis l'URL canonique, sinon
     l'URL finale, sinon l'URL scrapée (motifs par groupe de
     presse ; une date n'est jamais prise pour un identifiant) ;
  4. cas_sources.url : remplacée par l'URL de référence (URL
     canonique > og:url > URL finale > URL de l'article ; nettoyée,
     jamais un lien Google) ;
  5. liaisons pre_sources.source_id manquantes, par url_norm ;
  6. constats sans modification : liens Google encore présents dans
     pre_sources.url_page (à résoudre avec
     nettoyage/corriger_presources_google.py), doublons révélés par
     url_norm ou par le couple (média, identifiant éditeur) ; le
     détail des doublons est écrit dans output/doublons_urls.csv (hors de
     data/).

Par défaut : REPÉRAGE (compteurs + exemples, rien n'est écrit).
--appliquer : écrit les étapes 1 à 5.
--fusionner-doublons (avec --appliquer) : fusionne chaque groupe de
doublons de même url_norm en gardant une ligne (pre_sources : la plus
ancienne ; sources : le meilleur contenu, puis la plus ancienne) ;
scores, champs extraits, cas et journaux des lignes supprimées sont
rebranchés sur la ligne gardée, les indicateurs de validation
(cas_flag_reel, cas_sma, prioritaire) gardent la valeur
la plus forte. Idempotent : relancer ne trouve plus rien à faire.

Usage :
  uv run python src/nettoyage/normaliser_urls.py
  uv run python src/nettoyage/normaliser_urls.py --appliquer
  uv run python src/nettoyage/normaliser_urls.py --appliquer --fusionner-doublons
"""

import argparse
import csv
import os
import sqlite3
import sys
from collections import defaultdict

# Lancement comme fichier (uv run python src/nettoyage/normaliser_urls.py) : le
# dossier src/ est ajouté au chemin de recherche des imports
# (« from commun import ... »). Inutile depuis src/ : uv run python -m nettoyage.normaliser_urls
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from commun import chemins as CHEMINS
from commun import journal as JOURNAL
from commun import urls as URLS

VERSION = "v1.0"

# rang de qualité du contenu d'une source (même hiérarchie que le
# garde-fou du poller : complet > coupé/paywall > échec)
RANG_STATUT = {"complet": 2, "coupé (paywall)": 1}


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def resoudre_chemin_base(chemin):
    """Chemin relatif résolu depuis le dossier du travail, puis depuis
    le répertoire courant (commun/chemins.py). Retourne
    (chemin_effectif, existe, essais)."""
    return CHEMINS.resoudre_chemin_base(chemin)


def verifier_base(conn):
    """Colonnes d'URL nécessaires (url_origine, url_norm, schéma v11)
    absentes de la base ; liste vide si tout est là."""
    manquants = []
    for table, champ in (("pre_sources", "url_origine"),
                         ("pre_sources", "url_norm"),
                         ("sources", "url_norm")):
        colonnes = {r[1] for r in conn.execute(
            f"PRAGMA table_info({table})")}
        if champ not in colonnes:
            manquants.append(f"{table}.{champ}")
    return manquants


# ------------------------------------------------------------------
# étapes 1 à 5 : calcul des changements (aucune écriture ici)
# ------------------------------------------------------------------

def changements_url_origine(conn):
    return [(o, i) for i, o in conn.execute(
        "SELECT id, url_page FROM pre_sources WHERE url_origine IS NULL")]


def changements_url_norm(conn, table, colonne_url):
    changes = []
    for i, url, actuelle in conn.execute(
            f"SELECT id, {colonne_url}, url_norm FROM {table}"):
        nouvelle = URLS.normaliser_url(url)
        if nouvelle != (actuelle or ""):
            changes.append((nouvelle or None, i))
    return changes


def changements_id_editeur(conn):
    changes = []
    for i, canon, finale, url, actuel in conn.execute(
            "SELECT id, url_canonique, url_finale, url, id_editeur "
            "FROM sources"):
        nouveau = URLS.extraire_id_editeur(canon or finale or url)
        if (nouveau or None) != (actuel or None):
            changes.append((nouveau or None, i, actuel))
    return changes


def changements_cas_sources(conn):
    """(cas_id, ancienne url, nouvelle url) pour les liaisons de cas
    dont l'URL de référence diffère de l'URL stockée."""
    changes = []
    for cas_id, url, sid, pid in conn.execute(
            "SELECT cas_id, url, source_id, pre_source_id "
            "FROM cas_sources"):
        nouvelle = ""
        if sid:
            r = conn.execute(
                "SELECT url_canonique, og_url, url_finale, url "
                "FROM sources WHERE id = ?", (sid,)).fetchone()
            if r:
                nouvelle = URLS.url_reference(*r)
        if not nouvelle and pid:
            r = conn.execute("SELECT url_page FROM pre_sources "
                             "WHERE id = ?", (pid,)).fetchone()
            if r:
                nouvelle = URLS.url_reference(url_page=r[0])
        if nouvelle and nouvelle != url:
            changes.append((cas_id, url, nouvelle))
    return changes


def liaisons_manquantes(conn):
    """(pre_source_id, source_id) : pre_sources non liées dont
    l'URL nettoyée correspond à une source. Calculé sur les valeurs
    url_norm RECALCULÉES (pas celles en base) pour être juste aussi
    en repérage."""
    src = {}
    for i, url in conn.execute("SELECT id, url FROM sources ORDER BY id"):
        src.setdefault(URLS.normaliser_url(url), i)
    liens = []
    for pid, url in conn.execute(
            "SELECT id, url_page FROM pre_sources "
            "WHERE source_id IS NULL"):
        cle = URLS.normaliser_url(url)
        if cle and cle in src:
            liens.append((src[cle], pid))
    return liens


# ------------------------------------------------------------------
# constats : liens Google, doublons
# ------------------------------------------------------------------

def liens_google(conn):
    return [(i, u) for i, u in conn.execute(
        "SELECT id, url_page FROM pre_sources") if URLS.est_lien_google(u)]


def doublons(conn):
    """Groupes de doublons : {(table, critère, clé): [ids]} calculés
    sur les URL nettoyées recalculées."""
    groupes = defaultdict(list)
    for i, url in conn.execute("SELECT id, url_page FROM pre_sources"):
        cle = URLS.normaliser_url(url)
        if cle and not URLS.est_lien_google(cle):
            groupes[("pre_sources", "url_norm", cle)].append(i)
    for i, url in conn.execute("SELECT id, url FROM sources"):
        cle = URLS.normaliser_url(url)
        if cle:
            groupes[("sources", "url_norm", cle)].append(i)
    for i, media, canon, finale, url in conn.execute(
            "SELECT id, media_id, url_canonique, url_finale, url "
            "FROM sources"):
        ident = URLS.extraire_id_editeur(canon or finale or url)
        if ident and media:
            groupes[("sources", "media+id_editeur",
                     f"{media}:{ident}")].append(i)
    return {k: sorted(v) for k, v in groupes.items() if len(v) > 1}


def ecrire_csv_doublons(chemin, groupes):
    # par défaut dans output/ (hors de data/), comme les rapports
    os.makedirs(os.path.dirname(os.path.abspath(chemin)), exist_ok=True)
    with open(chemin, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["table", "critère", "clé", "nb", "ids"])
        for (table, critere, cle), ids in sorted(groupes.items()):
            w.writerow([table, critere, cle, len(ids),
                        " ".join(str(i) for i in ids)])
    return chemin


# ------------------------------------------------------------------
# fusion des doublons (url_norm) — appelée seulement avec
# --appliquer --fusionner-doublons
# ------------------------------------------------------------------

def _rebrancher_cible(conn, cible_type, garde, retire):
    """Scores, détails de scores et champs extraits de la ligne retirée
    passent à la ligne gardée (l'historique est conservé)."""
    for table in ("scores", "scores_criteres", "extractions_champs"):
        conn.execute(f"UPDATE {table} SET cible_id = ? "
                     f"WHERE cible_type = ? AND cible_id = ?",
                     (garde, cible_type, retire))


def _max_indicateurs(conn, table, champs, garde, retire):
    """Reporte sur la ligne gardée la valeur la plus forte de chaque
    indicateur 0/1 (NULL = non tranché, plus faible que 0)."""
    lignes = {i: r for i, *r in conn.execute(
        f"SELECT id, {', '.join(champs)} FROM {table} WHERE id IN (?, ?)",
        (garde, retire))}
    valeurs = [max((v for v in (a, b) if v is not None), default=None)
               for a, b in zip(lignes[garde], lignes[retire], strict=True)]
    conn.execute(f"UPDATE {table} SET "
                 + ", ".join(f"{c} = ?" for c in champs)
                 + " WHERE id = ?", [*valeurs, garde])


def fusionner_pre_sources(conn, ids):
    """Garde la plus ancienne (plus petit id), y reporte les liens
    et indicateurs des autres, puis supprime les autres."""
    garde, *autres = sorted(ids)
    for retire in autres:
        _max_indicateurs(conn, "pre_sources",
                         ("cas_flag_reel", "prioritaire"),
                         garde, retire)
        conn.execute(
            "UPDATE pre_sources SET source_id = COALESCE(source_id, "
            "(SELECT source_id FROM pre_sources WHERE id = ?)) "
            "WHERE id = ?", (retire, garde))
        conn.execute("UPDATE cas_sources SET pre_source_id = ? "
                     "WHERE pre_source_id = ?", (garde, retire))
        conn.execute("UPDATE journal_scrapings SET pre_source_id = ? "
                     "WHERE pre_source_id = ?", (garde, retire))
        _rebrancher_cible(conn, "pre_source", garde, retire)
        conn.execute("DELETE FROM pre_sources WHERE id = ?", (retire,))
    return garde, autres


def fusionner_sources(conn, ids):
    """Garde la source au meilleur contenu (rang de statut, puis
    taille), à défaut la plus ancienne ; rebranche le reste."""
    lignes = conn.execute(
        "SELECT id, statut, COALESCE(taille_contenu, 0) FROM sources "
        "WHERE id IN ({})".format(",".join("?" * len(ids))),
        ids).fetchall()
    lignes.sort(key=lambda r: (-RANG_STATUT.get(r[1] or "", 0),
                               -r[2], r[0]))
    garde = lignes[0][0]
    autres = [r[0] for r in lignes[1:]]
    for retire in autres:
        _max_indicateurs(conn, "sources",
                         ("cas_flag_reel", "cas_sma"),
                         garde, retire)
        conn.execute("UPDATE pre_sources SET source_id = ? "
                     "WHERE source_id = ?", (garde, retire))
        conn.execute("UPDATE cas_sources SET source_id = ? "
                     "WHERE source_id = ?", (garde, retire))
        conn.execute("UPDATE journal_scrapings SET source_id = ? "
                     "WHERE source_id = ?", (garde, retire))
        _rebrancher_cible(conn, "source", garde, retire)
        conn.execute("DELETE FROM sources WHERE id = ?", (retire,))
    return garde, autres


# ------------------------------------------------------------------

def parser_arguments():
    """Options de la ligne de commande (voir --help)."""
    ap = argparse.ArgumentParser(
        description="Remise à niveau des URL de la base existante "
                    "(règles communes commun/urls.py).")
    ap.add_argument("--version", action="version",
                    version=f"normaliser_urls.py {VERSION}")
    CHEMINS.ajouter_option_db(ap)
    ap.add_argument("--sortie",
                    default=os.path.join(CHEMINS.SORTIES, "doublons_urls.csv"),
                    help="CSV du détail des doublons (défaut : "
                         "output/doublons_urls.csv)")
    ap.add_argument("--appliquer", action="store_true",
                    help="écrire les changements (sinon repérage)")
    ap.add_argument("--fusionner-doublons", action="store_true",
                    help="avec --appliquer : fusionner les doublons "
                         "de même URL nettoyée")
    return ap.parse_args()


def reperer(conn):
    """Changements à faire, étape par étape (rien n'est écrit)."""
    origine = changements_url_origine(conn)
    norm_pre = changements_url_norm(conn, "pre_sources", "url_page")
    norm_src = changements_url_norm(conn, "sources", "url")
    ids_ed = changements_id_editeur(conn)
    cas_src = changements_cas_sources(conn)
    liens = liaisons_manquantes(conn)
    google = liens_google(conn)
    groupes = doublons(conn)

    return {"origine": origine, "norm_pre": norm_pre, "norm_src": norm_src,
                "ids_ed": ids_ed, "cas_src": cas_src, "liens": liens, "google": google,
                "groupes": groupes}


def afficher_reperage(chemin, ch, sortie_doublons):
    """Synthèse des changements dans le journal ; détail des doublons
    dans output/doublons_urls.csv."""
    origine, norm_pre, norm_src, ids_ed, cas_src, liens, google, groupes = (
        ch[n] for n in ("origine", "norm_pre", "norm_src", "ids_ed", "cas_src",
                        "liens", "google", "groupes"))
    log(f"  1. url_origine à remplir : {len(origine)} pre_source(s)")
    log(f"  2. url_norm à (re)calculer : {len(norm_pre)} pre_source(s), "
        f"{len(norm_src)} source(s)")
    for nouvelle, i in norm_pre[:3]:
        log(f"       ex. pre_source {i} -> {nouvelle}")
    log(f"  3. id_editeur à corriger : {len(ids_ed)} source(s)")
    for nouveau, i, ancien in ids_ed[:3]:
        log(f"       ex. source {i} : {ancien!r} -> {nouveau!r}")
    log(f"  4. URL de cas à remplacer par l'URL de référence : "
        f"{len(cas_src)}")
    log(f"  5. liaisons pre_source -> source à créer : {len(liens)}")
    log(f"  liens Google encore dans pre_sources.url_page : "
        f"{len(google)} (à résoudre avec "
        f"nettoyage/corriger_presources_google.py)")
    par_critere = defaultdict(lambda: [0, 0])
    for (table, critere, _), ids in groupes.items():
        par_critere[(table, critere)][0] += 1
        par_critere[(table, critere)][1] += len(ids) - 1
    for (table, critere), (nb_g, nb_l) in sorted(par_critere.items()):
        log(f"  doublons {table} par {critere} : {nb_g} groupe(s), "
            f"{nb_l} ligne(s) en trop")
    if groupes:
        log(f"  détail des doublons : {ecrire_csv_doublons(sortie_doublons, groupes)}")


def appliquer_changements(conn, ch):
    """Étapes 1 à 5 écrites en base ; retourne le nombre d'URL de cas
    remplacées."""
    origine, norm_pre, norm_src, ids_ed, cas_src, liens = (
        ch[n] for n in ("origine", "norm_pre", "norm_src", "ids_ed", "cas_src",
                        "liens"))
    conn.executemany("UPDATE pre_sources SET url_origine = ? WHERE id = ?",
                     origine)
    conn.executemany("UPDATE pre_sources SET url_norm = ? WHERE id = ?",
                     norm_pre)
    conn.executemany("UPDATE sources SET url_norm = ? WHERE id = ?",
                     norm_src)
    conn.executemany("UPDATE sources SET id_editeur = ? WHERE id = ?",
                     [(n, i) for n, i, _ in ids_ed])
    nb_cas = 0
    for cas_id, ancienne, nouvelle in cas_src:
        # UPDATE OR IGNORE : si le cas a déjà une ligne à cette URL,
        # l'ancienne est simplement laissée (pas de doublon créé)
        nb_cas += conn.execute(
            "UPDATE OR IGNORE cas_sources SET url = ? "
            "WHERE cas_id = ? AND url = ?",
            (nouvelle, cas_id, ancienne)).rowcount
    conn.executemany("UPDATE pre_sources SET source_id = ? "
                     "WHERE id = ? AND source_id IS NULL", liens)
    conn.commit()

    return nb_cas


def fusionner_groupes(conn, groupes):
    """--fusionner-doublons : chaque groupe de doublons d'URL nettoyée
    est fusionné dans sa première ligne (rebranchement des liens puis
    suppression) ; les doublons (média, identifiant) sont seulement
    signalés."""
    nb_pre = nb_src = 0
    suivi = JOURNAL.Progression("groupes de doublons", len(groupes))
    for (table, critere, _), ids in sorted(groupes.items()):
        suivi.avancer()
        if critere != "url_norm":
            continue          # (média, identifiant) : constat seul
        presents = [i for (i,) in conn.execute(
            f"SELECT id FROM {table} WHERE id IN "
            f"({','.join('?' * len(ids))})", ids)]
        if len(presents) < 2:
            continue
        if table == "pre_sources":
            _, autres = fusionner_pre_sources(conn, presents)
            nb_pre += len(autres)
        else:
            _, autres = fusionner_sources(conn, presents)
            nb_src += len(autres)
    conn.commit()
    log(f"[OK] doublons fusionnés : {nb_pre} pre_source(s), "
        f"{nb_src} source(s) supprimée(s) après rebranchement")


def main():
    """Ligne de commande : options dans --help, usage dans l'en-tête du module."""
    for flux_sortie in (sys.stdout, sys.stderr):   # Windows : accents
        try:
            flux_sortie.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    args = parser_arguments()
    JOURNAL.configurer("nettoyage")
    chemin, existe, essais = resoudre_chemin_base(args.db)
    if not existe:
        log("[REFUS] base introuvable. Emplacements essayés : "
            + " ; ".join(os.path.abspath(c) for c in essais))
        sys.exit(1)
    conn = sqlite3.connect(chemin, timeout=30)
    conn.execute("PRAGMA foreign_keys = ON")
    manquants = verifier_base(conn)
    if manquants:
        log(f"[REFUS] {chemin} : colonnes absentes ({', '.join(manquants)})"
            f" : base < v11. Lancez d'abord data_ref/maj_base.py.")
        sys.exit(1)
    mode = "APPLICATION" if args.appliquer else "REPÉRAGE (rien n'est écrit)"
    log(f"[URL] {chemin} : {mode}")
    changements = reperer(conn)
    afficher_reperage(chemin, changements, args.sortie)
    if not args.appliquer:
        log("[REPÉRAGE] aucun changement écrit ; relancez avec "
            "--appliquer.")
        conn.close()
        return
    nb_cas = appliquer_changements(conn, changements)
    log(f"[OK] étapes 1-5 écrites ({nb_cas} URL de cas remplacée(s))")
    if args.fusionner_doublons:
        fusionner_groupes(conn, changements["groupes"])
    conn.close()


if __name__ == "__main__":
    main()
