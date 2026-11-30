# -*- coding: utf-8 -*-
"""
ajouter_fournisseur.py v1.0 — ajouter un fournisseur de source
DFG libertés culturelles
===============================================================

Ajoute (ou complète) un fournisseur dans fournisseur_source et
optionnellement ses flux RSS. Idempotent :

- fournisseur repéré par domaine normalisé (lowercase, « www. »
  retiré), à défaut par nom ; s'il existe déjà, seuls ses champs
  VIDES sont complétés (jamais d'écrasement de vos données) et
  ses flux manquants sont ajoutés ;
- un flux n'est créé que si son URL n'existe pas déjà (flux.url
  UNIQUE) ; il est rattaché au bon fournisseur même si trouvé.

Le TYPE de flux reste 'flux_rss' (contrainte SQL inchangée) ; le
poller reconnaît seul les flux Google actualités à leur URL.

Usage :
  uv run python fournisseurs/ajouter_fournisseur.py \
      --nom "WebThéâtre" --domaine webtheatre.fr \
      --type Medias --categorie National \
      --flux "https://www.webtheatre.fr/spip.php?page=backend"
"""

import argparse
import os
import sqlite3
import sys
import urllib.parse
# Lancement comme fichier (uv run python fournisseurs/ajouter_fournisseur.py) : la
# racine du dépôt est ajoutée au chemin de recherche des imports
# (« from commun import ... »). Inutile avec : uv run python -m fournisseurs.ajouter_fournisseur
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from commun import chemins as CHEMINS
from commun import journal as JOURNAL

VERSION = "v1.0"

CATEGORIES = ("National", "Régional", "Autre")


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def resoudre_chemin_base(chemin):
    """Chemin relatif résolu depuis la racine du dépôt, puis depuis
    le répertoire courant (commun/chemins.py). Retourne
    (chemin_effectif, existe, essais)."""
    return CHEMINS.resoudre_chemin_base(chemin)


def verifier_base(conn, chemin):
    tables = {t for (t,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    if "fournisseur_source" not in tables:
        log(f"[REFUS] {chemin} : pas de table fournisseur_source "
            f"(schéma < v5). Lancez d'abord : uv run python data_ref/maj_base.py "
            f"--db \"{chemin}\"")
        sys.exit(1)


def normaliser_domaine(domaine):
    d = (domaine or "").strip().lower().rstrip(".")
    if d.startswith("www."):
        d = d[4:]
    return d


def domaine_de_url(url):
    hote = urllib.parse.urlsplit(url).hostname or ""
    return normaliser_domaine(hote)


def trouver_fournisseur(conn, nom, domaine):
    """Fournisseur existant par domaine, à défaut par nom."""
    if domaine:
        r = conn.execute(
            "SELECT id FROM fournisseur_source "
            "WHERE LOWER(REPLACE(COALESCE(domaine_principal,''),"
            "'www.','')) = ?", (domaine,)).fetchone()
        if r:
            return r[0]
    r = conn.execute(
        "SELECT id FROM fournisseur_source "
        "WHERE LOWER(nom) = ?", ((nom or "").strip().lower(),)
    ).fetchone()
    if r:
        return r[0]
    return None


def creer_ou_completer(conn, nom, domaine, type_, categorie):
    """Retourne (id, cree|complété|déjà présent)."""
    existant = trouver_fournisseur(conn, nom, domaine)
    if existant is None:
        cur = conn.execute(
            "INSERT INTO fournisseur_source "
            "(nom, type, domaine_principal, categorie, date_maj_utc) "
            "VALUES (?, ?, ?, ?, datetime('now'))",
            (nom, type_, domaine, categorie))
        conn.commit()
        return cur.lastrowid, "créé"
    champs = []
    valeurs = []
    r = conn.execute(
        "SELECT type, domaine_principal, categorie "
        "FROM fournisseur_source WHERE id = ?", (existant,)
    ).fetchone()
    if not r[0]:
        champs.append("type = ?")
        valeurs.append(type_)
    if not r[1] and domaine:
        champs.append("domaine_principal = ?")
        valeurs.append(domaine)
    if not r[2]:
        champs.append("categorie = ?")
        valeurs.append(categorie)
    if champs:
        valeurs.append(existant)
        conn.execute("UPDATE fournisseur_source SET "
                     + ", ".join(champs)
                     + ", date_maj_utc = datetime('now') "
                     "WHERE id = ?", valeurs)
        conn.commit()
        return existant, "complété"
    return existant, "présent"


def ajouter_flux(conn, media_id, url):
    """Retourne (id_flux | None, cree_bool)."""
    url = (url or "").strip()
    if not url:
        return None, False
    r = conn.execute("SELECT id, media_id FROM flux WHERE url = ?",
                     (url,)).fetchone()
    if r:
        return r[0], False
    cur = conn.execute(
        "INSERT INTO flux (media_id, type, url, actif) VALUES "
        "(?, 'flux_rss', ?, 1)", (media_id, url))
    conn.commit()
    return cur.lastrowid, True


def parser_arguments():
    """Options de la ligne de commande (voir --help)."""
    ap = argparse.ArgumentParser(
        description="Ajouter un fournisseur de source (+ ses flux "
                    "RSS) dans la base v5. Idempotent.")
    ap.add_argument("--version", action="version",
                    version=f"ajouter_fournisseur.py {VERSION}")
    ap.add_argument("--db",
                    default=CHEMINS.BASE_DEFAUT,
                    help="base SQLite (défaut : "
                         "output/libertes_culturelles.db)")
    ap.add_argument("--nom", required=True,
                    help="nom du fournisseur (ex. WebThéâtre)")
    ap.add_argument("--domaine", default=None,
                    help="domaine principal (ex. webtheatre.fr) ; "
                         "déduit du 1er --flux si absent")
    ap.add_argument("--type", default="Média",
                    help="type de fournisseur, liste OUVERTE "
                         "(défaut : Média)")
    ap.add_argument("--categorie", default="Autre",
                    choices=CATEGORIES,
                    help="catégorie National | Régional | Autre "
                         "(défaut : Autre)")
    ap.add_argument("--flux", action="append", default=[],
                    help="URL d'un flux RSS à ajouter "
                         "(répétable)")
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
    JOURNAL.configurer("referentiels")

    domaine = normaliser_domaine(args.domaine)
    if not domaine and args.flux:
        domaine = domaine_de_url(args.flux[0])
    if not domaine:
        log("[REFUS] --domaine requis (ou passez au moins un "
            "--flux pour le déduire).")
        sys.exit(1)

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

    log(f"[FOURNISSEUR] {args.nom} sur {chemin}")
    fid, statut = creer_ou_completer(
        conn, args.nom.strip(), domaine,
        args.type.strip(), args.categorie)
    r = conn.execute(
        "SELECT type, domaine_principal, categorie, nom "
        "FROM fournisseur_source WHERE id = ?", (fid,)).fetchone()
    log(f"  fournisseur {r[3]} : id={fid} ({statut}, type {r[0]}, "
        f"domaine {r[1]}, catégorie {r[2]})")

    nb_crees = nb_deja = 0
    for url in args.flux:
        flu_id, cree = ajouter_flux(conn, fid, url)
        if cree:
            nb_crees += 1
            log(f"  flux {flu_id} : {url} (créé, actif)")
        else:
            nb_deja += 1
            log(f"  flux {flu_id} : {url} (déjà présent, inchangé)")
    log(f"[OK] fournisseur {args.nom} id={fid} ; "
        f"{nb_crees} flux créé(s), {nb_deja} déjà présent(s).")
    conn.close()


if __name__ == "__main__":
    main()
