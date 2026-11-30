# -*- coding: utf-8 -*-
"""Accès à la base pour la collecte : ouverture (refus d'une base absente
ou trop ancienne), état du poller, flux actifs, médias (recherche par
domaine, création d'un média pour un domaine inconnu)."""

import json
import os
import sqlite3
import sys
import urllib.error
import urllib.parse
import urllib.request

from commun import urls as URLS
from commun import chemins as CHEMINS
from collecte.parametres import CONFIG, SCHEMA_MINIMAL
from collecte.outils import date_sql, log, maintenant
from collecte.google_news import est_hote_google_news


def resoudre_chemin_base(chemin):
    """Chemin relatif résolu depuis la racine du dépôt, puis depuis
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
            f"Migrez-la une seule fois avec : uv run python data_ref/maj_base.py "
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
        "cas": {"statut", "origine"},
    }
    attendues["pre_sources"] = set(attendues["pre_sources"]) | {"statut_detection"}
    if "fournisseur_source" in tables:
        for table, cols in attendues.items():
            presentes = {r[1] for r in conn.execute(
                f"PRAGMA table_info({table})")}
            manquants += [f"{table}.{c}" for c in sorted(cols - presentes)]
    if manquants:
        separation = ", ".join(manquants)
        log(f"[REFUS] base incomplète (colonnes ou tables absentes : {separation}).",
            file=sys.stderr)
        log("Migrez-la une seule fois avec : uv run python data_ref/maj_base.py "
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
             "media_id": r[3], "média": r[4]}
            for r in conn.execute(
                "SELECT f.id, f.type, f.url, f.media_id, m.nom "
                "FROM flux f "
                "JOIN fournisseur_source m ON m.id = f.media_id "
                "WHERE f.actif = 1 ORDER BY f.id").fetchall()]


def trouver_media_par_domaine(conn, url):
    """Fournisseur_source dont domaine_principal correspond
    au domaine de l'URL (www. retiré, casse ignorée) ; None sinon.
    Sert à rattacher les résultats Google actualités au vrai
    éditeur dès l'intégration (sinon la pre-source reste sur le
    fournisseur Google)."""
    hote = (urllib.parse.urlsplit(url or "").hostname or "").lower()
    if hote.startswith("www."):
        hote = hote[4:]
    if not hote:
        return None
    # sous-domaines : fr.news.yahoo.com -> news.yahoo.com ->
    # yahoo.com (on s'arrête à deux niveaux)
    morceaux = hote.split(".")
    for k in range(len(morceaux) - 1):
        candidat = ".".join(morceaux[k:])
        r = conn.execute(
            "SELECT id FROM fournisseur_source WHERE LOWER(REPLACE("
            "COALESCE(domaine_principal, ''), 'www.', '')) = ? "
            "LIMIT 1", (candidat,)).fetchone()
        if r:
            return r[0]
    return None


def media_pour_url(conn, url, defaut=None, creer=None):
    """Fournisseur d'un article trouvé via Google
    actualités : celui du domaine de l'URL s'il est connu ; sinon,
    si CONFIG["google_news"]["creer_medias"], un fournisseur est créé
    pour ce domaine (nom = domaine, catégorie « Autre ») : l'article
    n'est pas rangé sous « Google », l'alternance des médias et le
    repérage des médias bloquants valent pour le vrai site. À défaut,
    `defaut` (fournisseur Google)."""
    media = trouver_media_par_domaine(conn, url)
    if media:
        return media
    if creer is None:
        creer = CONFIG.get("google_news", {}).get("creer_medias", True)
    dom = URLS.domaine(url or "")
    if not creer or not dom or est_hote_google_news(dom):
        return defaut
    ligne = conn.execute("SELECT id FROM fournisseur_source WHERE nom = ?",
                         (dom,)).fetchone()
    if ligne:
        return ligne[0]
    cur = conn.execute(
        "INSERT INTO fournisseur_source (nom, type, domaine_principal, "
        "categorie, date_maj_utc) VALUES (?, 'Média', ?, 'Autre', ?)",
        (dom, dom, date_sql(maintenant())))
    log(f"    [NOUVEAU MÉDIA] {dom} (article trouvé via Google "
        "actualités, catégorie Autre)")
    return cur.lastrowid


def trouver_media(conn, nom, url=None):
    """Id du média par nom (créé au besoin, catégorie Autre) ; utilisé pour --urls quand le média est inconnu."""
    nom_propre = (nom or "").strip()
    if not nom_propre:
        return None
    ligne = conn.execute(
        "SELECT id FROM fournisseur_source WHERE nom = ?",
        (nom_propre,)).fetchone()
    if ligne:
        return ligne[0]
    domaine = None
    try:
        domaine = urllib.parse.urlsplit(url).netloc.lower() or None
    except ValueError:
        pass
    cur = conn.execute(
        "INSERT INTO fournisseur_source "
        "(nom, domaine_principal, categorie, date_maj_utc) "
        "VALUES (?, ?, 'Autre', ?)",
        (nom_propre, domaine, date_sql(maintenant())))
    return cur.lastrowid
