"""Accès à la base pour la collecte : ouverture (refus d'une base absente
ou trop ancienne), état du poller, flux actifs, médias (recherche par
domaine, création d'un média pour un domaine inconnu)."""

import json
import os
import sqlite3
import sys

from commun import chemins as CHEMINS
from ingestion import medias as MEDIAS
from polling.outils import log
from polling.parametres import CONFIG, SCHEMA_MINIMAL


def resoudre_chemin_base(chemin):
    """Chemin relatif résolu depuis le dossier du travail, puis depuis
    le répertoire courant (commun/chemins.py). Retourne
    (chemin_effectif, existe, essais)."""
    return CHEMINS.resoudre_chemin_base(chemin)


def ouvrir_db(chemin):
    """Ouvre la base existante (jamais créée ni migrée ici) ;
    refuse si absente ou au schéma < SCHEMA_MINIMAL :
    lancez maj_base.py."""
    chemin_eff, existe, essais = resoudre_chemin_base(chemin)
    if not existe:
        log("[REFUS] base introuvable. Emplacements essayés : "
            + " ; ".join(os.path.abspath(c) for c in essais)
            + ". Un chemin relatif est cherché depuis la racine du "
            f"dépôt ({CHEMINS.RACINE}) puis depuis le répertoire "
            "courant ; sinon passez --db avec le chemin COMPLET, ou "
            "créez la base avec data_ref/init_base.py.",
            file=sys.stderr)
        sys.exit(1)
    if os.path.abspath(chemin_eff) != os.path.abspath(chemin):
        log(f"[INFO] base résolue : {os.path.abspath(chemin_eff)}")
    chemin = chemin_eff
    conn = sqlite3.connect(chemin, timeout=30)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    # ---- schéma exigé : le poller ne migre jamais rien (maj_base.py)
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' "
                        "AND name = 'schema_version'").fetchone():
        log("[REFUS] base sans table schema_version : ce n'est pas une "
            "base du projet, ou elle est trop ancienne pour être migrée. "
            "Créez une base neuve avec data_ref/init_base.py.",
            file=sys.stderr)
        conn.close()
        sys.exit(1)
    version = conn.execute(
        "SELECT MAX(version) FROM schema_version").fetchone()[0] or 0
    if version < SCHEMA_MINIMAL:
        log(f"[REFUS] base au schéma v{version} : v{SCHEMA_MINIMAL} requis. "
            f"Migrez-la une seule fois avec : uv run python src/data_ref/maj_base.py "
            f"--db {chemin}, puis relancez le poller.", file=sys.stderr)
        conn.close()
        sys.exit(1)
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    manquants = sorted(
        {"journal_lectures", "journal_scrapings", "fournisseur_source",
         "executions", "extractions_champs", "cas_champs_auto"}
        - tables)
    attendues = {
        "pre_sources": {"guid", "prioritaire", "url_origine", "url_norm"},
        "sources": {"url_canonique", "og_url", "url_finale", "id_editeur",
                    "date_publication_page", "date_modification_page",
                    "est_live", "disparu_utc", "a_rescraper", "url_norm"},
        "fournisseur_source": {"type", "domaine_principal"},
        "cas": {"cas_avere", "origine"},
    }
    attendues["pre_sources"] = set(attendues["pre_sources"]) | {"cas_possible"}
    if "fournisseur_source" in tables:
        for table, cols in attendues.items():
            presentes = {r[1] for r in conn.execute(
                f"PRAGMA table_info({table})")}
            manquants += [f"{table}.{c}" for c in sorted(cols - presentes)]
    if manquants:
        separation = ", ".join(manquants)
        log(f"[REFUS] base incomplète (colonnes ou tables absentes : {separation}).",
            file=sys.stderr)
        log("Migrez-la une seule fois avec : uv run python src/data_ref/maj_base.py "
            f"--db {chemin}, puis relancez le poller.",
            file=sys.stderr)
        conn.close()
        sys.exit(1)
    return conn


def charger_etat(chemin):
    """État minimal : file des pages en erreur de scraping."""
    if os.path.exists(chemin):
        try:
            with open(chemin, encoding="utf-8") as f:
                etat = json.load(f)
        except (ValueError, OSError):
            etat = {}
    else:
        etat = {}
    etat.setdefault("pages_en_erreur", {})
    return etat


def sauver_etat(chemin, etat):
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(etat, f, ensure_ascii=False, indent=1)
    os.replace(tmp, chemin)   # écriture atomique


def lire_flux_actifs(conn):
    """Flux actifs de la base (flux.actif = 1 ; pour arrêter un flux :
    flux.actif = 0)."""
    return [{"flux_id": r[0], "type": r[1], "url": r[2],
             "media_id": r[3], "média": r[4], "dernier_passage_utc": r[5]}
            for r in conn.execute(
                "SELECT f.id, f.type, f.url, f.media_id, m.nom, "
                "f.dernier_passage_utc "
                "FROM flux f "
                "JOIN fournisseur_source m ON m.id = f.media_id "
                "WHERE f.actif = 1 ORDER BY f.id").fetchall()]


def media_pour_url(conn, url, defaut=None, creer=None):
    """Média d'un article trouvé via Google actualités
    (ingestion.medias.media_pour_url) ; sans précision, la création
    d'un média pour un domaine inconnu suit le réglage
    google_news.creer_medias de config/poller.toml."""
    if creer is None:
        creer = CONFIG.get("google_news", {}).get("creer_medias", True)
    return MEDIAS.media_pour_url(conn, url, defaut, creer=creer,
                                 origine="Google actualités")
