# -*- coding: utf-8 -*-
"""
normaliser_dates.py v1.0 — uniformiser TOUS les formats de date
===============================================================

DFG libertés culturelles. Historiquement, trois familles de
formats cohabitent dans la base :
  * "2013-11-29 08:00:00"                (canonique du poller,
    date_sql : pré-sources, journaux, dates d'exécution) ;
  * "2026-11-18T08:00:00" (éventuellement
    "+00:00" ou ".123456" en plus)       (iso() : colonnes
    sources.date_scraping_utc, dates scrapées avant correction) ;
  * "20/10/2026 22:04", "07/11/2026"     (colonne « date heure
    publication » des anciens CSV, copiée TELLE QUELLE dans
    pre_sources par le script d'import archivé dans legacy/).

Format CANONIQUE : "AAAA-MM-JJ HH:MM:SS" en UTC. Dans les
colonnes date-HEURE (*_utc), une date seule est complétée à
"AAAA-MM-JJ 00:00:00". Les colonnes au format date
(cas.date_cas, sources.date_publication_page / date_modification_
page) conservent "AAAA-MM-JJ" ; "JJ/MM/AAAA" seul devient
"AAAA-MM-JJ".

Colonnes traitées : toutes les colonnes *_utc de toutes les
tables, PLUS sources.date_publication_page / sources.
date_modification_page (brutes de la page web) et cas.date_cas.

Modes :
  défaut     : REPÉRAGE, rien n'est modifié (formats détectés,
               compteurs + 2 exemples par format) ;
  --appliquer: réécrit chaque valeur reconnue au format canonique.

Les dates à la française "JJ/MM/AAAA HH:MM[:SS]" sont lues
jour/mois par défaut (exports Google Alerts et tableurs FR) ;
--mois-jour inverse la lecture. Les valeurs « ambiguës » (jour
ET mois <= 12, différents : 07/11/2026) sont comptées dans le
repérage — vérifiez-les avant --appliquer.

Les valeurs non reconnues (ex. "novembre 2026", "ce matin") ne
sont JAMAIS modifiées : elles sont seulement listées.

Usage :
  uv run python nettoyage/normaliser_dates.py --db output/libertes_culturelles.db
  uv run python nettoyage/normaliser_dates.py --db ... --appliquer
"""

import argparse
import os
import re
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
# Lancement comme fichier (uv run python nettoyage/normaliser_dates.py) : la
# racine du dépôt est ajoutée au chemin de recherche des imports
# (« from commun import ... »). Inutile avec : uv run python -m nettoyage.normaliser_dates
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from commun import chemins as CHEMINS
from commun import journal as JOURNAL

VERSION = "v1.0"

COLONNES_EXTRA = ("date_publication_page", "date_modification_page",
                  "date_cas")

# --- reconnaissance ------------------------------------------------
# ISO "2026-11-18", "2026-11-18 08:00", "2026-11-18T08:00:00",
# "2026-11-18T08:00:00.123456", "...+01:00", "...Z", "… +0100"
RE_ISO_DT = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{1,2}):(\d{2})"
    r"(?::(\d{2}))?(?:\.\d+)?"
    r"(Z|[+-]\d{2}:?\d{2})?$")
RE_ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
# FR "20/10/2026 22:04", "20/10/2026 22:04:05", "7/11/2026 à 9:15"
RE_FR_DT = re.compile(
    r"^(\d{1,2})/(\d{1,2})/(\d{4})"
    r"(?:[ T]+| à )(\d{1,2}):(\d{2})(?::(\d{2}))?$")
RE_FR_DATE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")

E_CANONIQUE = "AAAA-MM-JJ HH:MM:SS (canonique)"
E_ISO_T = "ISO avec T/offset (ex. 2026-11-18T08:00:00+00:00)"
E_ISO_DATE = "date ISO seule (conservée : colonne au format date)"
E_ISO_DATE_DT = "date ISO seule -> complétée 00:00:00"
E_FR_DT = "FR JJ/MM/AAAA HH:MM[:SS] (ex. 20/10/2026 22:04)"
E_FR_DATE = "FR JJ/MM/AAAA seule (conservée : colonne au format date)"
E_FR_DATE_DT = "FR JJ/MM/AAAA seule -> complétée 00:00:00"
E_INCONNU = "non reconnu (non modifié)"


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def resoudre_chemin_base(chemin):
    """Chemin relatif résolu depuis la racine du dépôt, puis depuis
    le répertoire courant (commun/chemins.py). Retourne
    (chemin_effectif, existe, essais)."""
    return CHEMINS.resoudre_chemin_base(chemin)


def analyser(valeur, mois_jour=False, garde_date_seule=False):
    """Retourne (etiquette, convertie_en_None_si_deja_ok, ambigue).

    convertie : nouvelle valeur au format canonique, ou None si
    pas de changement nécessaire (déjà canonique) ; etiquette
    E_INCONNU si non reconnu. garde_date_seule : colonne au
    format date (cas.date_cas, *_page) — les dates seules
    restent "AAAA-MM-JJ", sinon elles sont complétées 00:00:00
    (datetime complet : dates seules -> AAAA-MM-JJ 00:00:00).
    """
    v = (valeur or "").strip()
    if not v:
        return None, None, False
    DATE_SEULE = (E_ISO_DATE if garde_date_seule else E_ISO_DATE_DT)
    suffixe = "" if garde_date_seule else " 00:00:00"

    m = RE_ISO_DT.match(v)
    if m:
        an, mo, jo, h, mi, s, off = m.groups()
        if v[10] == " " and off in (None, "Z", "+00:00", "+0000") \
                and s is not None:
            return E_CANONIQUE, None, False
        h, mi, s = int(h), int(mi), int(s or 0)
        try:
            dt = datetime(int(an), int(mo), int(jo), h, mi, s,
                          tzinfo=timezone.utc)
        except ValueError:
            return E_INCONNU, None, False
        if off and off not in ("Z", "+00:00", "+0000"):
            dec = off.replace("Z", "+00:00")
            if ":" not in dec:
                dec = dec[:-2] + ":" + dec[-2:]
            try:
                signe = 1 if dec[0] == "+" else -1
                oh, om = int(dec[1:3]), int(dec[4:6])
                # heure LOCALE + offset -> UTC : on RETIRE l'offset
                dt = dt.astimezone(timezone.utc) - \
                    signe * timedelta(hours=oh, minutes=om)
            except ValueError:
                return E_INCONNU, None, False
        return E_ISO_T, dt.strftime("%Y-%m-%d %H:%M:%S"), False

    if RE_ISO_DATE.match(v):
        try:
            datetime.strptime(v, "%Y-%m-%d")
            return (DATE_SEULE,
                    None if garde_date_seule else v + " 00:00:00",
                    False)
        except ValueError:
            return E_INCONNU, None, False

    m = RE_FR_DT.match(v)
    if m:
        a, b, an, h, mi, s = m.groups()
        jo, mo = (b, a) if mois_jour else (a, b)
        ambigue = (int(a) <= 12 and int(b) <= 12 and a != b)
        try:
            dt = datetime(int(an), int(mo), int(jo),
                          int(h), int(mi), int(s or 0),
                          tzinfo=timezone.utc)
        except ValueError:
            return E_INCONNU, None, ambigue
        return (E_FR_DT, dt.strftime("%Y-%m-%d %H:%M:%S"),
                ambigue)

    m = RE_FR_DATE.match(v)
    if m:
        a, b, an = m.groups()
        jo, mo = (b, a) if mois_jour else (a, b)
        ambigue = (int(a) <= 12 and int(b) <= 12 and a != b)
        try:
            dt = datetime(int(an), int(mo), int(jo),
                          tzinfo=timezone.utc)
        except ValueError:
            return E_INCONNU, None, ambigue
        return ((E_FR_DATE if garde_date_seule else E_FR_DATE_DT),
                dt.strftime("%Y-%m-%d") + suffixe, ambigue)

    return E_INCONNU, None, False


def colonnes_cibles(conn):
    cibles = []
    for (table,) in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name"):
        for col in conn.execute(
                f"PRAGMA table_info({table})"):
            nom = col[1]
            if nom.endswith("_utc") or nom in COLONNES_EXTRA:
                cibles.append((table, nom))
    return cibles


def parser_arguments():
    """Options de la ligne de commande (voir --help)."""
    ap = argparse.ArgumentParser(
        description="Uniformiser tous les formats de date de la "
                    "base au format canonique AAAA-MM-JJ HH:MM:SS "
                    "(UTC). Défaut : repérage sans modification.")
    ap.add_argument("--version", action="version",
                    version=f"normaliser_dates.py {VERSION}")
    ap.add_argument("--db",
                    default=CHEMINS.BASE_DEFAUT,
                    help="base SQLite (défaut : "
                         "output/libertes_culturelles.db)")
    ap.add_argument("--appliquer", action="store_true",
                    help="réécrire au format canonique (sinon "
                         "seul le repérage est fait)")
    ap.add_argument("--mois-jour", action="store_true",
                    help="lire les dates JJ/MM/AAAA comme "
                         "MM/JJ/AAAA (défaut : JJ/MM)")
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
    JOURNAL.configurer("nettoyage")

    chemin, existe, essais = resoudre_chemin_base(args.db)
    if not existe:
        log("[REFUS] base introuvable. Emplacements essayés : "
            + " ; ".join(os.path.abspath(c) for c in essais))
        sys.exit(1)
    if os.path.abspath(chemin) != os.path.abspath(args.db):
        log(f"[INFO] base résolue : {os.path.abspath(chemin)}")

    conn = sqlite3.connect(chemin, timeout=30)
    conn.execute("PRAGMA busy_timeout = 30000")
    cibles = colonnes_cibles(conn)
    log(f"[{'APPLICATION' if args.appliquer else 'REPÉRAGE'}] "
        f"{len(cibles)} colonne(s) de date "
        f"sur {chemin}")

    total_modifs = total_ambigues = total_inconnues = 0
    for table, col in cibles:
        stats = {}
        exemples = {}
        modifs = 0
        ambigues = 0
        for rowid, val in conn.execute(
                f"SELECT rowid, {col} FROM {table} "
                f"WHERE {col} IS NOT NULL AND TRIM({col}) != ''"):
            garde = col in COLONNES_EXTRA and not col.endswith("_utc")
            etiq, nouveau, amb = analyser(val, args.mois_jour, garde)
            if etiq is None:
                continue
            if amb:
                ambigues += 1
            stats[etiq] = stats.get(etiq, 0) + 1
            if etiq not in exemples or stats[etiq] <= 2:
                exemples.setdefault(etiq, []).append(val)
            if nouveau is not None and args.appliquer:
                conn.execute(
                    f"UPDATE {table} SET {col} = ? "
                    f"WHERE rowid = ?", (nouveau, rowid))
                modifs += 1
        if not stats:
            continue
        nb = sum(stats.values())
        if modifs or args.appliquer is False or nb:
            log(f"  {table}.{col} : {nb} valeur(s)")
        for etiq, n in sorted(stats.items(),
                              key=lambda x: -x[1]):
            ex = ""
            if etiq in (E_INCONNU, E_FR_DT, E_FR_DATE, E_ISO_T):
                ex = "  ex. " + " | ".join(
                    v[:40] for v in exemples.get(etiq, [])[:2])
            log(f"      {etiq} : {n}{ex}")
        if ambigues:
            log(f"      dont {ambigues} date(s) ambiguë(s) "
                f"JJ/MM (jour ET mois <= 12) "
                f"{'inversée(s)' if args.mois_jour else ''}"
                .rstrip() + ("" if args.mois_jour else
                             " -> vérifiez avant --appliquer"))
        total_modifs += modifs
        total_ambigues += ambigues
        total_inconnues += stats.get(E_INCONNU, 0)

    if args.appliquer:
        conn.commit()
        log(f"[OK] {total_modifs} valeur(s) réécrite(s) au format "
            f"canonique AAAA-MM-JJ HH:MM:SS ; "
            f"{total_inconnues} non reconnue(s) (inchangée(s)) ; "
            f"{total_ambigues} ambiguë(s) JJ/MM.")
    else:
        log(f"[REPÉRAGE] rien n'a été modifié. "
            f"{total_inconnues} valeur(s) non reconnue(s), "
            f"{total_ambigues} ambiguë(s) JJ/MM. "
            f"Relancez avec --appliquer pour uniformiser.")
    conn.close()


if __name__ == "__main__":
    main()
