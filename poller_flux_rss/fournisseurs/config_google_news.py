# -*- coding: utf-8 -*-
"""
config_google_news.py v1.0 — flux « Google actualités » du projet
DFG libertés culturelles
===============================================================

Ajoute au poller des flux de RECHERCHE Google actualités (RSS) :
chaque recherche = une URL https://news.google.com/rss/search?q=...
adossée au fournisseur de source « Google » (type Agrégateur).

Le TYPE dans la table flux reste 'flux_rss' (contrainte SQL) : le
poller reconnaît un flux Google actualités à
son URL news.google.com/rss et résout chaque lien vers l'URL
FINALE de l'article, en vérifiant que celle-ci n'existe pas déjà
(pre_sources.url_page / sources.url) avant d'insérer la pre-source.

Recherches par défaut : la liste GOOGLE_REQUETES ci-dessous, à
modifier librement. Ajouts ponctuels : --requete "nouvelle
recherche". Idempotent : relancer ne crée rien de plus.

Usage :
  uv run python fournisseurs/config_google_news.py
  uv run python fournisseurs/config_google_news.py --requete "spectacle interdit"
  uv run python fournisseurs/config_google_news.py --lister
"""

import argparse
import os
import sqlite3
import sys
import urllib.parse
# Lancement comme fichier (uv run python fournisseurs/config_google_news.py) : la
# racine du dépôt est ajoutée au chemin de recherche des imports
# (« from commun import ... »). Inutile avec : uv run python -m fournisseurs.config_google_news
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from commun import chemins as CHEMINS
from commun import journal as JOURNAL

VERSION = "v1.0"

# URL de recherche Google actualités (hl/gl/ceid = résultats France
# en français ; q = la recherche, encodée automatiquement)
MODELE_URL = ("https://news.google.com/rss/search?q={q}"
              "&hl=fr&gl=FR&ceid=FR:fr")

# Recherches à créer (libellé libre ; modifier cette liste au
# besoin). "site:" fonctionne aussi : ex. 'censure site:lemonde.fr'
GOOGLE_REQUETES = [
    "liberté de création",
    "liberté de programmation"
]


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def resoudre_chemin_base(chemin):
    """Chemin relatif résolu depuis la racine du dépôt, puis depuis
    le répertoire courant (commun/chemins.py). Retourne
    (chemin_effectif, existe, essais)."""
    return CHEMINS.resoudre_chemin_base(chemin)


def url_pour(requete):
    q = urllib.parse.quote_plus(requete.strip())
    return MODELE_URL.format(q=q)


def verifier_base(conn, chemin):
    tables = {t for (t,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    if "fournisseur_source" not in tables:
        log(f"[REFUS] {chemin} : pas de table fournisseur_source "
            f"(schéma < v5). Lancez d'abord : uv run python data_ref/maj_base.py "
            f"--db \"{chemin}\"")
        sys.exit(1)


def ajouter_fournisseur_google(conn):
    """Fournisseur 'Google' (Agrégateur) ; laissé tel quel s'il
    existe déjà (jamais d'écrasement de vos modifications)."""
    r = conn.execute(
        "SELECT id FROM fournisseur_source WHERE nom = 'Google'"
    ).fetchone()
    if r:
        conn.execute(
            "UPDATE fournisseur_source SET domaine_principal = "
            "COALESCE(NULLIF(domaine_principal, ''), 'news.google.com') "
            "WHERE id = ?", (r[0],))
        conn.commit()
        return r[0], False
    cur = conn.execute(
        "INSERT INTO fournisseur_source "
        "(nom, type, domaine_principal, categorie, date_maj_utc) "
        "VALUES ('Google', 'Agrégateur', 'news.google.com', "
        "'Autre', datetime('now'))")
    conn.commit()
    return cur.lastrowid, True


def ajouter_flux(conn, media_id, requete):
    """1 recherche = 1 ligne flux ; retourne (id, cree_ou_deja_la)."""
    url = url_pour(requete)
    r = conn.execute("SELECT id FROM flux WHERE url = ?",
                     (url,)).fetchone()
    if r:
        return r[0], False
    cur = conn.execute(
        "INSERT INTO flux (media_id, type, url, actif) VALUES "
        "(?, 'flux_rss', ?, 1)", (media_id, url))
    return cur.lastrowid, True


def lister(conn):
    log("Flux Google actualités en base :")
    rows = conn.execute(
        "SELECT f.id, f.actif, f.nb_passages, f.url FROM flux f "
        "JOIN fournisseur_source m ON m.id = f.media_id "
        "WHERE m.nom = 'Google' AND f.url LIKE "
        "'https://news.google.com/rss/search%' ORDER BY f.id"
    ).fetchall()
    if not rows:
        log("  (aucun : lancez sans --lister pour les créer)")
    for fid, actif, passages, url in rows:
        q = urllib.parse.parse_qs(
            urllib.parse.urlsplit(url).query).get("q", [""])[0]
        log(f"  flux {fid} : « {q} » actif={actif} "
            f"passages={passages or 0}")


def parser_arguments():
    """Options de la ligne de commande (voir --help)."""
    ap = argparse.ArgumentParser(
        description="Configurer les flux Google actualités "
                    "(fournisseur Google + recherches RSS).")
    ap.add_argument("--version", action="version",
                    version=f"config_google_news.py {VERSION}")
    ap.add_argument("--db",
                    default=CHEMINS.BASE_DEFAUT,
                    help="base SQLite (défaut : "
                         "output/libertes_culturelles.db)")
    ap.add_argument("--requete", default=None,
                    help="recherche Google À AJOUTER en plus des "
                         "recherches par défaut")
    ap.add_argument("--lister", action="store_true",
                    help="afficher les flux Google configurés et "
                         "sortir")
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

    if args.lister:
        lister(conn)
        conn.close()
        return

    log(f"[GOOGLE NEWS] configuration sur {chemin}")
    gid, cree = ajouter_fournisseur_google(conn)
    log(f"  fournisseur Google : id={gid}"
        + (" (créé, type Agrégateur)" if cree else " (déjà présent)"))

    requetes = list(GOOGLE_REQUETES)
    if args.requete:
        requetes.append(args.requete)
    nb_crees = nb_deja = 0
    for r in requetes:
        fid, ok = ajouter_flux(conn, gid, r)
        if ok:
            nb_crees += 1
            log(f"  flux {fid} : « {r} » (créé)")
        else:
            nb_deja += 1
    conn.commit()
    log(f"[OK] {nb_crees} flux créé(s), {nb_deja} déjà présent(s). "
        "Le poller les lira comme des flux « Google actualités ».")
    conn.close()


if __name__ == "__main__":
    main()
