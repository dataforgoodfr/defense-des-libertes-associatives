# -*- coding: utf-8 -*-
"""Journaux de la collecte : fichiers CSV de monitoring/ (erreurs,
scraping, passages) et tables journal_lectures / journal_scrapings."""

import csv
import os
import sqlite3
import sys

from collecte.parametres import CONFIG, JOURS_SEMAINE, SEP_CSV
from collecte.outils import date_sql, iso, log, maintenant


ENTETES_ERREURS = ["date heure (UTC)", "cible", "Média", "URL",
                   "type d'erreur", "cause racine", "détail technique"]


def journaliser_erreur(flux, erreur, cible="flux RSS"):
    """Journal CSV des erreurs (ne bloque jamais le poller)."""
    chemin = CONFIG["fichier_erreurs"]
    try:
        existe = os.path.exists(chemin)
        with open(chemin, "a", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=SEP_CSV)
            if not existe:
                w.writerow(ENTETES_ERREURS)
            w.writerow([iso(maintenant()), cible, flux["média"],
                        flux["url"], erreur.type_erreur,
                        erreur.diagnostic,
                        f"{type(erreur.cause).__name__}: {erreur.cause}"])
    except OSError as e:
        log(f"  [JOURNAL INACCESSIBLE] erreur non journalisée dans "
            f"{chemin} : disque ou fichier verrouillé ? Fermez le "
            f"fichier et vérifiez le disque.", file=sys.stderr)
        log(f"    détail technique : {type(e).__name__}: {e}",
            file=sys.stderr)


ENTETES_JOURNAL_SCRAPE = ["date heure (UTC)", "Média", "URL source",
                          "statut", "taille contenu page (caractères)"]


def journaliser_scraping(media, url, statut, taille_contenu):
    """Journal CSV des tentatives de scraping (succès et échecs)."""
    chemin = CONFIG["fichier_journal_scraping"]
    try:
        existe = os.path.exists(chemin)
        with open(chemin, "a", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=SEP_CSV)
            if not existe:
                w.writerow(ENTETES_JOURNAL_SCRAPE)
            w.writerow([iso(maintenant()), media, url, statut,
                        taille_contenu])
    except OSError as e:
        log(f"  [JOURNAL INACCESSIBLE] scraping non journalisé dans "
            f"{chemin} : disque ou fichier verrouillé ? Fermez le "
            f"fichier et vérifiez le disque.", file=sys.stderr)
        log(f"    détail technique : {type(e).__name__}: {e}",
            file=sys.stderr)


ENTETES_JOURNAL_EXECUTIONS = ["date heure passage (UTC)",
                              "jour semaine", "heure (UTC)", "Média",
                              "URL pre-source", "type pre-source",
                              "nb articles dans le flux",
                              "nb nouveaux", "statut", "diagnostic"]


def journaliser_execution(media, url, nb_articles, nb_nouveaux, statut,
                          diagnostic="", type_source="Flux RSS"):
    """1 ligne par flux et par passage, même en exécution
    partielle (monitoring/executions_presources.csv)."""
    chemin = CONFIG["fichier_journal_executions"]
    try:
        ts = maintenant()
        existe = os.path.exists(chemin)
        with open(chemin, "a", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=SEP_CSV)
            if not existe:
                w.writerow(ENTETES_JOURNAL_EXECUTIONS)
            w.writerow([iso(ts), JOURS_SEMAINE[ts.weekday()], ts.hour,
                        media, url, type_source,
                        nb_articles, nb_nouveaux, statut, diagnostic])
    except OSError as e:
        log(f"  [JOURNAL INACCESSIBLE] exécution non journalisée "
            f"dans {chemin} : disque ou fichier verrouillé ? Fermez "
            f"le fichier et vérifiez le disque.", file=sys.stderr)
        log(f"    détail technique : {type(e).__name__}: {e}",
            file=sys.stderr)


# ---- journal EN BASE des tentatives (append-only) ---------
# En plus des CSV de monitoring : une ligne PAR tentative. Plusieurs
# tentatives = plusieurs lignes ; pour un scraping, no_tentative donne
# le rang de l'essai pour cette URL (1, 2, 3... ; le dernier = id max).

def journaliser_lecture(conn, resultat, nb_nouveaux, nb_doublons,
                        nb_articles):
    """Tentative de lecture de flux -> journal_lectures."""
    flux = resultat["flux"]
    err = resultat["erreur"]
    try:
        conn.execute(
            "INSERT INTO journal_lectures (flux_id, media_id, "
            "date_tentative_utc, duree_s, statut, nb_items, "
            "nb_nouveaux, nb_doublons, diagnostic) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (flux["flux_id"], flux["media_id"],
             date_sql(maintenant()), resultat.get("duree_s"),
             "échec" if err else "succès",
             0 if err else nb_articles,
             0 if err else nb_nouveaux,
             0 if err else nb_doublons,
             err.diagnostic if err else None))
    except sqlite3.Error as e:
        log(f"  [JOURNAL DB] lecture non journalisée en base : "
            f"{type(e).__name__}: {e}", file=sys.stderr)


def journaliser_tentative_scrape(conn, url, media_id=None,
                                 statut="succès", page=None,
                                 source_id=None, pre_source_id=None,
                                 duree_s=None, diagnostic=None):
    """Tentative de scraping -> journal_scrapings (statut_contenu =
    complet / coupé (paywall) / échec extraction ; tailles récupérées).
"""
    try:
        no_tentative = conn.execute(
            "SELECT COUNT(*) FROM journal_scrapings WHERE url = ?",
            (url,)).fetchone()[0] + 1
        conn.execute(
            "INSERT INTO journal_scrapings (url, source_id, "
            "pre_source_id, media_id, date_tentative_utc, duree_s, "
            "statut, no_tentative, statut_contenu, paywall, "
            "taille_titre, taille_sous_titre, taille_contenu, "
            "diagnostic) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
            "?, ?)",
            (url, source_id, pre_source_id, media_id,
             date_sql(maintenant()), duree_s, statut, no_tentative,
             (page or {}).get("statut"), (page or {}).get("paywall"),
             (page or {}).get("taille_titre"),
             (page or {}).get("taille_sous_titre"),
             (page or {}).get("taille_contenu"), diagnostic))
    except sqlite3.Error as e:
        log(f"  [JOURNAL DB] scraping non journalisé en base : "
            f"{type(e).__name__}: {e}", file=sys.stderr)
