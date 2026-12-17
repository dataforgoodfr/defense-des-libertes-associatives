#!/usr/bin/env python3
"""maj_base.py v3.7 - mise à jour versionnée d'une base EXISTANTE.

Chaîne de migrations idempotentes (schema_version en base) :
  v3 : orientations « libellé + famille » (17 libellés), retrait des
       provisoires non référencées par des cas_auteurs ;
  v4 : journaux de tentatives (journal_lectures, journal_scrapings)
       + colonnes d'identification des sources (guid pre_sources,
       url_canonique, og_url, url_finale, id_editeur, dates page,
       est_live, disparu_utc) + index ;
  v5 : medias -> fournisseur_source (+ colonne type, défaut
       'Média', valeurs ouvertes : Association, Organisation
       publique, Syndicat...), domaine -> domaine_principal, FUSION
       des doublons (même domaine principal ou même nom, on garde le
       maximum de champs valorisés), et flags d'ordre de scraping :
       pre_sources.prioritaire / sources.a_rescaper ;
  v6 : pre_sources.url_proxy (Google actualités : lien de
       redirection conservé, url_page restant l'URL finale) ;
  v7 : scores_criteres (détail des critères NLP matchés avec les
       valeurs trouvées dans le texte, une ligne par critère et
       par score, liée à la ligne de scores) ;
  v8 : validation des cas dans pre_sources et sources :
       flag_cas_reel renommée cas_flag_reel, ajout de cas_candidat
       dans les deux tables et cas_sma dans sources (cas réels
       observés humainement, référence pour valider la pertinence
       du scoring) ;
  v9 : grilles cas élargies — les CHECK de cas.type_entrave /
       motif / consequence / secteur et cas_auteurs.auteur_type
       acceptent « (à préciser) », valeur d'attente des brouillons
       extraits automatiquement (nlp_scoring v1.5) ; index
       communes(nom) pour le référentiel INSEE ;
  v10 : booléens de validation des cas — cas_flag_reel, cas_sma et
       cas_candidat (pre_sources / sources) passent de TEXT
       ('true'/'false'/'') à INTEGER 0/1 (VRAI = 1, vide -> NULL) ;
       le TYPE d'une colonne ne se change pas en place : colonne
       temporaire convertie, ancienne supprimée, renommage
       (DROP COLUMN exige SQLite 3.35+, livré avec Python 3.12) ;
  v11 : URL des articles — colonnes url_origine (pre_sources : lien
       exact reçu dans le flux, jamais modifié) et url_norm
       (pre_sources et sources : URL nettoyée selon commun/urls.py,
       clé de dédoublonnage et de liaison) + index ; remplissage
       des lignes existantes (url_origine = url_proxy sinon
       url_page ; url_norm calculée).
  v12 : exécutions et historique des extractions — tables
        executions, extractions_champs, cas_champs_auto, colonne
        scores.execution_id (aucune donnée à convertir) ;
  v13 : statut et origine des cas — colonnes cas.statut (à valider
        / validé / rejeté, défaut « à valider ») et cas.origine
        (pre_source / source / url / manuel) ; les cas existants liés
        à une cible prennent l'origine de leur niveau_donnees, les
        autres « manuel » ;
  v14 : statut lisible de la détection — colonnes score_detection,
        statut_detection, date_detection_utc dans pre_sources et
        sources (+ index), remplies depuis le dernier score v2 de
        chaque cible et le mode de config/parametres.toml ;
  v15 : ménage — url_proxy reporté dans url_origine puis retiré ;
        ancien score v1 retiré (lignes de scores / scores_criteres
        hors score de détection, table extractions, colonnes
        cas_candidat) ; colonnes jamais utilisées retirées
        (flux.cree_utc, flux.duree_presence_moyenne_min,
        fournisseur_source.observations_blocage) ; liens vidés
        automatiquement à la suppression de la page ou de l'article
        visé (ON DELETE SET NULL : pre_sources.source_id,
        cas_sources.source_id / pre_source_id) ; 4 index. Les tables
        concernées sont RECONSTRUITES au DDL d'init_base.py (copie
        des colonnes gardées) plutôt que modifiées par DROP COLUMN,
        dont le comportement varie selon la version de SQLite.
        Option --compacter : VACUUM à la fin, pour rendre au disque
        la place libérée (long sur une grosse base).
        Validations humaines saisies hors 0/1 ('true', 'oui', '', 1.0)
        ramenées à 1 / 0 / NULL avant reconstruction ; une valeur non
        reconnue, ou toute ligne refusée par le nouveau schéma, arrête
        la migration avec les lignes à corriger (table laissée telle
        quelle, reprise à cette étape au lancement suivant).
  v16 : colonne sources.a_rescaper renommée a_rescraper (faute de
        frappe), avec son index ; valeurs conservées (ALTER TABLE
        RENAME COLUMN). À reporter dans les vues ou requêtes
        enregistrées ailleurs (NocoDB, DBeaver) qui citent l'ancien nom.
  v17 : seuil unique de détection — un article crée un cas ou est
        écarté, sans tranche intermédiaire :
        pre_sources / sources.statut_detection (écartée, à revoir, à
        scraper, cas probable / cas confirmé) remplacée par
        cas_possible (1 = cas créé, 0 = écartée, vide = pas scoré) ;
        cas.statut (à valider, validé, rejeté) remplacée par
        cas_avere (1 = validé, 0 = rejeté, vide = à valider) ; index
        adaptés. Tables reconstruites au DDL d'init_base.py, valeurs
        converties. Après la migration, relancer
        scoring/nlp_scoring.py : les anciens « à revoir » au-dessus
        du nouveau seuil deviennent des cas. À reporter dans les vues
        NocoDB et requêtes DBeaver qui citent les anciennes colonnes.
  v18 : communes.population (population municipale), vide après la
        migration ; remplie en réimportant les communes depuis un
        fichier qui la donne (import_communes.py). Sert à départager
        les homonymes que le texte ne départage pas.
  v19 : table cas_doublons (paires de cas probablement doublons, avis
        humain et avis automatique) ; remplie par le rapport
        doublons_probables.

Chaque migration peut être rejouée : ce qui existe déjà est « déjà
là ». --reperage = simulation sans écriture.

Le poller et nlp_scoring REFUSENT une base au schéma < v17 et
renvoient vers ce script. init_base.py crée directement une base au
dernier schéma :
les deux fichiers décrivent LE MÊME modèle (schema_version tracé en
base). Avant une migration : arrêter le poller (refus s'il tourne sur
la base : verrou d'exécution, --forcer pour passer outre) ; la base est
copiée automatiquement avant la première étape (sauvegardes/ à côté de
la base, copie « _avant-vN », --sans-sauvegarde pour s'en passer). La
base est passée en mode WAL (commun/base.py), une fois pour toutes.

Usage :
  uv run python src/data_ref/maj_base.py --reperage     # ce qui changerait
  uv run python src/data_ref/maj_base.py                # migration
  uv run python src/data_ref/maj_base.py --compacter    # migration puis VACUUM
  uv run python src/data_ref/maj_base.py --db AUTRE.db
"""

import argparse
import os
import sqlite3
import sys
import time
import unicodedata
from datetime import UTC

# Lancement comme fichier (uv run python src/data_ref/maj_base.py) : le
# dossier src/ est ajouté au chemin de recherche des imports
# (« from commun import ... »). Inutile depuis src/ : uv run python -m data_ref.maj_base
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from commun import base as BASE
from commun import chemins as CHEMINS
from commun import journal as JOURNAL

# règles d'URL partagées (commun/urls.py) pour le remplissage v11
from commun import urls as URLS
from data_ref import sauvegarder_base as SAUVEGARDE
from data_ref.orientations import ORIENTATIONS, ORIENTATIONS_PROVISOIRES

ICI = os.path.dirname(os.path.abspath(__file__))
SCHEMA_CIBLE = 19
VERSION = "v3.7"


def resoudre_chemin_base(chemin):
    """Chemin relatif résolu depuis le dossier du travail, puis depuis
    le répertoire courant (commun/chemins.py). Retourne
    (chemin_effectif, existe, essais)."""
    return CHEMINS.resoudre_chemin_base(chemin)


DDL_V4 = """
-- ---- journal des tentatives (v4, append-only) --------------------

CREATE TABLE IF NOT EXISTS journal_lectures (
  id INTEGER PRIMARY KEY,
  flux_id INTEGER REFERENCES flux(id) ON DELETE SET NULL,
  media_id INTEGER REFERENCES fournisseur_source(id) ON DELETE SET NULL,
  date_tentative_utc TEXT NOT NULL,
  duree_s REAL,
  statut TEXT NOT NULL CHECK (statut IN ('succès','échec')),
  nb_items INTEGER,
  nb_nouveaux INTEGER,
  nb_doublons INTEGER,
  diagnostic TEXT
);

CREATE TABLE IF NOT EXISTS journal_scrapings (
  id INTEGER PRIMARY KEY,
  url TEXT NOT NULL,
  source_id INTEGER REFERENCES sources(id) ON DELETE SET NULL,
  pre_source_id INTEGER REFERENCES pre_sources(id) ON DELETE SET NULL,
  media_id INTEGER REFERENCES fournisseur_source(id) ON DELETE SET NULL,
  date_tentative_utc TEXT NOT NULL,
  duree_s REAL,
  statut TEXT NOT NULL CHECK (statut IN ('succès','échec')),
  no_tentative INTEGER NOT NULL DEFAULT 1,
  statut_contenu TEXT,
  paywall INTEGER,
  taille_titre INTEGER,
  taille_sous_titre INTEGER,
  taille_contenu INTEGER,
  diagnostic TEXT
);

CREATE INDEX IF NOT EXISTS
   idx_journal_lectures_flux ON journal_lectures(flux_id, id);
CREATE INDEX IF NOT EXISTS
   idx_journal_scrapings_url ON journal_scrapings(url, id);
"""


def maintenant_utc():
    from datetime import datetime
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


# ==================================================================
# migration v3 : orientations libellé + famille
# ==================================================================

def migrer_v3(conn, simuler=False):
    """v3 : orientations « libellé + famille » (colonne famille, 17
    libellés) ; les orientations provisoires que plus aucun auteur ne
    référence sont retirées. Retourne la liste des actions (rien
    n'est écrit si simuler)."""
    actions = []
    colonnes = {r[1] for r in conn.execute(
        "PRAGMA table_info(orientations)")}
    if "famille" not in colonnes:
        if simuler:
            actions.append(("à créer", "orientations.famille"))
        else:
            conn.execute(
                "ALTER TABLE orientations ADD COLUMN famille TEXT")
            actions.append(("ajouté", "orientations.famille"))
    else:
        actions.append(("déjà là", "orientations.famille"))
    utilisees = {o for (o,) in conn.execute(
        "SELECT DISTINCT orientation_id FROM cas_auteurs "
        "WHERE orientation_id IS NOT NULL")}
    gardees, retirees = set(), 0
    rangs = []
    for o_id, nom in conn.execute(
            "SELECT id, nom FROM orientations").fetchall():
        if (o_id in utilisees
                or nom.lower() not in [p.lower()
                                       for p
                                       in ORIENTATIONS_PROVISOIRES]):
            gardees.add(nom)
            continue
        if simuler:
            actions.append(("à retirer", f"orientation provisoire "
                                        f"« {nom} » (id {o_id})"))
        else:
            conn.execute("DELETE FROM orientations WHERE id = ?",
                         (o_id,))
            retirees += 1
    for libelle, famille in ORIENTATIONS:
        ligne = conn.execute(
            "SELECT id FROM orientations WHERE nom = ?",
            (libelle,)).fetchone()
        if ligne:
            if not simuler:
                conn.execute(
                    "UPDATE orientations SET famille = ? "
                    "WHERE nom = ?", (famille, libelle))
        else:
            if simuler:
                actions.append(("à créer", f"orientation « {libelle} »"))
            else:
                conn.execute(
                    "INSERT INTO orientations (nom, famille) "
                    "VALUES (?, ?)", (libelle, famille))
        rangs.append(libelle)
    nb = conn.execute("SELECT COUNT(*) FROM orientations").fetchone()[0]
    actions.append(("fait",
                    f"orientations : {nb} libellés, "
                    f"{retirees} provisoire(s) retiré(s), "
                    f"{len(gardees)} conservée(s)"))
    return actions


# ==================================================================
# migration v4 : journaux + identification des sources
# ==================================================================

COLONNES_V4 = [
    ("pre_sources", "guid", "TEXT"),
    ("sources", "url_canonique", "TEXT"),
    ("sources", "og_url", "TEXT"),
    ("sources", "url_finale", "TEXT"),
    ("sources", "id_editeur", "TEXT"),
    ("sources", "date_publication_page", "TEXT"),
    ("sources", "date_modification_page", "TEXT"),
    ("sources", "est_live", "TEXT"),
    ("sources", "disparu_utc", "TEXT"),
]


def migrer_v4(conn, simuler=False):
    """Journaux + 9 colonnes d'identification (v4). Les FK vers
    medias/fournisseur_source sont écrites sans clause : la table
    doit déjà porter le nom fournisseur_source quand migrer_v4
    s'exécute APRÈS migrer_v5 sur une base v2/v3 (ordre géré par
    migrer_v5 qui renomme d'abord)."""
    actions = []
    tables = {t for (t,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    for table in ("journal_lectures", "journal_scrapings"):
        if table in tables:
            actions.append(("déjà là", f"table {table}"))
    manquantes = [t for t in ("journal_lectures", "journal_scrapings")
                  if t not in tables]
    if manquantes:
        if simuler:
            actions.append(("à créer",
                            "journaux : " + ", ".join(manquantes)))
        else:
            conn.executescript(DDL_V4)
            actions.append(("ajouté", "journaux tentatives + index "
                            f"({', '.join(manquantes)} créés)"))
    for table, colonne, type_sql in COLONNES_V4:
        colonnes = {r[1] for r in conn.execute(
            f"PRAGMA table_info({table})")}
        if colonne in colonnes:
            actions.append(("déjà là", f"{table}.{colonne}"))
        elif simuler:
            actions.append(("à créer", f"{table}.{colonne}"))
        else:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN "
                         f"{colonne} {type_sql}")
            actions.append(("ajouté", f"{table}.{colonne}"))
    return actions


# ==================================================================
# migration v5 : fournisseur_source + doublons + ordre de scraping
# ==================================================================

TABLES_AVEC_MEDIA_ID = ("flux", "pre_sources", "sources",
                        "journal_lectures", "journal_scrapings",
                        "cas_sources")


def _cle_fournisseur(domaine, nom):
    """Clé de regroupement des doublons : le domaine principal
    (normalisé, sans www.) d'abord ; sans domaine, le nom
    (minuscules, espaces resserrés, accents neutralisés)."""
    d = (domaine or "").strip().lower()
    if d.startswith("www."):
        d = d[4:]
    if d:
        return "d:" + d
    n = " ".join((nom or "").strip().lower().split())
    if not n:
        return None
    n = "".join(c for c in unicodedata.normalize("NFD", n)
                if unicodedata.category(c) != "Mn")
    return "n:" + n


def migrer_v5(conn, simuler=False):
    """medias -> fournisseur_source (type + domaine_principal) :
    RENOMMAGE d'abord (les FK de toutes les tables suivent), puis le
    reste. Fusion des doublons : même domaine principal (ou même nom
    si sans domaine), on conserve la ligne la mieux valorisée et on
    la complète avec les champs des autres ; toutes les FK sont
    repositionnées avant suppression."""
    actions = []
    tables = {t for (t,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    # ---- renommage de la table (les FK référentes suivent) ----
    if "medias" in tables:
        if simuler:
            actions.append(("à renommer",
                            "medias -> fournisseur_source"))
        else:
            conn.execute(
                "ALTER TABLE medias RENAME TO fournisseur_source")
            actions.append(("renommé", "table medias -> "
                                      "fournisseur_source"))
        tables.add("fournisseur_source")
    if "fournisseur_source" not in tables:
        raise RuntimeError("table medias/fournisseur_source absente : "
                           "base non conforme, rien écrit")
    colonnes = {r[1] for r in conn.execute(
        "PRAGMA table_info(fournisseur_source)")}
    # ---- domaine -> domaine_principal ----
    if "domaine" in colonnes:
        if simuler:
            actions.append(("à renommer",
                            "domaine -> domaine_principal"))
        else:
            conn.execute("ALTER TABLE fournisseur_source "
                         "RENAME COLUMN domaine TO domaine_principal")
            actions.append(("renommé",
                            "domaine -> domaine_principal"))
    elif "domaine_principal" in colonnes:
        actions.append(("déjà là", "domaine_principal"))
    # ---- colonne type (défaut 'Média', liste OUVERTE) ----
    if "type" not in colonnes:
        if simuler:
            actions.append(("à créer", "fournisseur_source.type "
                            "(défaut 'Média')"))
        else:
            conn.execute(
                "ALTER TABLE fournisseur_source ADD COLUMN type "
                "TEXT NOT NULL DEFAULT 'Média'")
            actions.append(("ajouté", "fournisseur_source.type "
                            "(défaut 'Média')"))
    else:
        actions.append(("déjà là", "fournisseur_source.type"))
    # ---- flags d'ordre de scraping ----
    for table, colonne in (("pre_sources", "prioritaire"),
                           ("sources", "a_rescaper")):
        cols = {r[1] for r in conn.execute(
            f"PRAGMA table_info({table})")}
        if colonne in cols:
            actions.append(("déjà là", f"{table}.{colonne}"))
        elif simuler:
            actions.append(("à créer", f"{table}.{colonne}"))
        else:
            conn.execute(
                f"ALTER TABLE {table} ADD COLUMN {colonne} "
                f"INTEGER NOT NULL DEFAULT 0")
            actions.append(("ajouté", f"{table}.{colonne}"))
    # ---- index des flags + id_editeur ----
    index_presents = {i for (i,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'index'")}
    for index, ddl in (
            ("idx_sources_id_editeur",
             "CREATE INDEX idx_sources_id_editeur "
             "ON sources(id_editeur)"),
            ("idx_pre_sources_prioritaire",
             "CREATE INDEX idx_pre_sources_prioritaire "
             "ON pre_sources(prioritaire)"),
            ("idx_sources_a_rescaper",
             "CREATE INDEX idx_sources_a_rescaper "
             "ON sources(a_rescaper)")):
        if index in index_presents:
            actions.append(("déjà là", f"index {index}"))
        elif simuler:
            actions.append(("à créer", f"index {index}"))
        else:
            conn.execute(ddl)
            actions.append(("ajouté", f"index {index}"))
    # ---- fusion des doublons ----
    if "domaine_principal" not in {r[1] for r in conn.execute(
            "PRAGMA table_info(fournisseur_source)")}:
        actions.append(("impossible",
                        "fusion des doublons : domaine_principal "
                        "absent"))
        return actions
    fusions = fusionner_doublons_fournisseurs(conn, simuler)
    if fusions:
        actions.append(("fait",
                        f"fournisseurs : {fusions} doublon(s) "
                        f"fusionné(s) (champs valorisés conservés, "
                        f"FK repositionnées)"))
    else:
        actions.append(("déjà là", "fournisseurs : aucun doublon"))
    return actions


def fusionner_doublons_fournisseurs(conn, simuler=False):
    """Fusionne les fournisseur_source en doublon (même domaine
    principal, sinon même nom) : on GARDE la ligne la mieux valorisée
    (catégorie non Autre, puis le plus de champs remplis, puis id
    le plus petit), on la COMPLÈTE avec les champs non vides des
    doublons, on repositionne toute FK media_id, puis suppression.
    Retourne le nombre de fusions (0 si rien à faire)."""
    tables = {t for (t,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    cles_champs = [(1, "nom"), (2, "domaine_principal"),
                   (3, "categorie"), (4, "copyright"),
                   (5, "paywall"), (6, "blocage_anti_bot"),
                   (7, "observations_blocage")]
    lignes = conn.execute(
        "SELECT id, nom, domaine_principal, categorie, copyright, "
        "paywall, blocage_anti_bot, observations_blocage "
        "FROM fournisseur_source").fetchall()
    groupes = {}
    for lg in lignes:
        cle = _cle_fournisseur(lg[2], lg[1])
        if cle:
            groupes.setdefault(cle, []).append(lg)

    def nb_valorises(ligne):
        return sum(1 for v in ligne[1:]
                   if v not in (None, ""))

    fusions = 0
    for membres in groupes.values():
        if len(membres) < 2:
            continue
        membres_tries = sorted(
            membres,
            key=lambda ligne: (
                0 if (ligne[3] and ligne[3] != "Autre") else 1,
                -nb_valorises(ligne),
                ligne[0]))
        garde = membres_tries[0]
        for dup in membres_tries[1:]:
            if simuler:
                fusions += 1
                continue
            # complétion du gardé par les champs valorisés du doublon
            mises, valeurs = [], []
            for idx_champ, nom_champ in cles_champs:
                if (garde[idx_champ] in (None, "")
                        and dup[idx_champ] not in (None, "")
                        and dup[idx_champ] != garde[idx_champ]):
                    mises.append(f"{nom_champ} = ?")
                    valeurs.append(dup[idx_champ])
            if mises:
                conn.execute(
                    "UPDATE fournisseur_source SET "
                    + ", ".join(mises) + " WHERE id = ?",
                    [*valeurs, garde[0]])
            # repositionnement des FK avant suppression
            for table in TABLES_AVEC_MEDIA_ID:
                if table in tables:
                    conn.execute(
                        f"UPDATE {table} SET media_id = ? "
                        f"WHERE media_id = ?",
                        (garde[0], dup[0]))
            conn.execute("DELETE FROM fournisseur_source WHERE id = ?",
                         (dup[0],))
            fusions += 1
    return fusions


def migrer_v6(conn, simuler=False):
    """v6 : pre_sources.url_proxy — le lien de redirection Google
    actualités (news.google.com/rss/articles/...) est conservé dans
    url_proxy, url_page restant l'URL FINALE (la cible). Nécessaire
    au poller v0.6 ; les anciennes pre-sources dont url_page EST un
    lien google sont corrigées par corriger_presources_google.py."""
    actions = []
    colonnes = {r[1] for r in conn.execute(
        "PRAGMA table_info(pre_sources)")}
    if "url_proxy" in colonnes:
        actions.append(("déjà là", "pre_sources.url_proxy"))
    elif simuler:
        actions.append(("à ajouter",
                        "pre_sources.url_proxy (lien de redirection "
                        "Google actualités)"))
    else:
        conn.execute("ALTER TABLE pre_sources ADD COLUMN url_proxy "
                     "TEXT")
        actions.append(("fait", "pre_sources.url_proxy ajoutée"))
    return actions


DDL_V7 = """
-- ---- détail des critères NLP d'un score (v7) ---------------------

CREATE TABLE IF NOT EXISTS scores_criteres (
  id INTEGER PRIMARY KEY,
  score_id INTEGER NOT NULL REFERENCES scores(id) ON DELETE CASCADE,
  cible_type TEXT NOT NULL CHECK (cible_type IN ('pre_source','source')),
  cible_id INTEGER NOT NULL,
  critere TEXT NOT NULL,
  valeurs TEXT NOT NULL DEFAULT '',
  moteur_version TEXT NOT NULL,
  date_score_utc TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_scores_criteres_cible
    ON scores_criteres(cible_type, cible_id);
CREATE INDEX IF NOT EXISTS idx_scores_criteres_score
    ON scores_criteres(score_id);
"""


def migrer_v7(conn, simuler=False):
    """v7 : scores_criteres — détail des critères NLP matchés avec
    les valeurs TROUVÉES dans le texte (moteur_scoring v1.1,
    nlp_scoring >= v1.4). Une ligne par critère et par score, liée
    à la ligne de scores (couche historique)."""
    actions = []
    tables = {t for (t,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    if "scores_criteres" in tables:
        actions.append(("déjà là", "table scores_criteres"))
    elif simuler:
        actions.append(("à créer",
                        "table scores_criteres (critères NLP "
                        "matchés + valeurs trouvées, liée à scores)"))
    else:
        conn.executescript(DDL_V7)
        actions.append(("créée", "table scores_criteres + 2 index"))
    return actions


def migrer_v8(conn, simuler=False):
    """v8 : validation des cas dans pre_sources et sources —
    flag_cas_reel renommée cas_flag_reel (préfixe cas_*), ajout de
    cas_candidat dans les deux tables et cas_sma dans sources (cas
    réels observés humainement, référence pour valider la
    pertinence du scoring)."""
    actions = []
    for table in ("pre_sources", "sources"):
        colonnes = {r[1] for r in conn.execute(
            f"PRAGMA table_info({table})")}
        if "cas_flag_reel" in colonnes:
            actions.append(("déjà là",
                            f"{table}.cas_flag_reel"))
        elif "flag_cas_reel" in colonnes:
            if simuler:
                actions.append(("à renommer",
                                f"{table}.flag_cas_reel -> cas_flag_reel"))
            else:
                conn.execute(
                    f"ALTER TABLE {table} RENAME COLUMN "
                    "flag_cas_reel TO cas_flag_reel")
                actions.append(("fait",
                                f"{table}.flag_cas_reel renommée "
                                "cas_flag_reel"))
        else:
            if simuler:
                actions.append(("à ajouter", f"{table}.cas_flag_reel"))
            else:
                conn.execute(
                    f"ALTER TABLE {table} ADD COLUMN "
                    "cas_flag_reel TEXT")
                actions.append(("fait",
                                f"{table}.cas_flag_reel ajoutée"))
        nouveaux = ["cas_candidat"]
        if table == "sources":
            nouveaux.append("cas_sma")
        for champ in nouveaux:
            if champ in colonnes:
                actions.append(("déjà là", f"{table}.{champ}"))
            elif simuler:
                actions.append(("à ajouter", f"{table}.{champ}"))
            else:
                conn.execute(
                    f"ALTER TABLE {table} ADD COLUMN {champ} TEXT")
                actions.append(("fait", f"{table}.{champ} ajoutée"))
    return actions


# ----------------------------------------------------------------
# v9 : grilles cas élargies (« (à préciser) ») + index communes(nom)
# ----------------------------------------------------------------
DDL_CAS_V9 = """
CREATE TABLE cas_mig_v9 (
  id INTEGER PRIMARY KEY,
  titre TEXT NOT NULL,
  description TEXT,
  date_cas TEXT,
  structure_ciblee TEXT,
  structure_ciblee_type TEXT
      CHECK (structure_ciblee_type IN ('Artiste','Organisateur/ice')),
  type_entrave TEXT NOT NULL CHECK (type_entrave IN (
    'Financière et matérielle','Juridique et réglementaire',
    'Symbolique et disqualification','Policière et physique',
    '(à préciser)')),
  motif TEXT NOT NULL CHECK (motif IN (
    'Contenu ou esthétique de l''œuvre','Engagement politique',
    'Contexte géopolitique',
    'Trouble à l''ordre public / non-respect du CER ou de la neutralité',
    'Religion','Genre et sexualités','Origines, racisme',
    'Contraintes budgétaires ou matérielles','(à préciser)')),
  consequence TEXT NOT NULL CHECK (consequence IN (
    'Annulation d''événement','Retrait de subvention ou de rémunération',
    'Sabotage/trouble de l''événement','Diffamation et menaces',
    'Déplacement d''événement (date/lieu)',
    'Déploiement de système de police renforcé','Retrait de locaux',
    '(à préciser)')),
  secteur TEXT NOT NULL CHECK (secteur IN (
    'Musique','Théâtre','Danse','Arts visuels','Cinéma','Livre',
    'Humour','Arts de la rue','Médias','(à préciser)')),
  niveau_donnees TEXT DEFAULT 'pre_source'
      CHECK (niveau_donnees IN ('pre_source','source')),
  date_creation_utc TEXT, date_modification_utc TEXT,
  date_dernier_affinage_utc TEXT
);
"""

DDL_CAS_AUTEURS_V9 = """
CREATE TABLE cas_auteurs_mig_v9 (
  id INTEGER PRIMARY KEY,
  cas_id INTEGER NOT NULL REFERENCES cas(id) ON DELETE CASCADE,
  nom TEXT,
  auteur_type TEXT NOT NULL CHECK (auteur_type IN (
    'Élu-e','Parti politique','Groupuscule/collectif','Individu isolé-e',
    'Entreprise ou association tierce','État','Autorité religieuse',
    '(à préciser)')),
  orientation_id INTEGER REFERENCES orientations(id)
);
"""

COLONNES_CAS = ("id", "titre", "description", "date_cas",
                "structure_ciblee", "structure_ciblee_type",
                "type_entrave", "motif", "consequence", "secteur",
                "niveau_donnees", "date_creation_utc",
                "date_modification_utc", "date_dernier_affinage_utc")
COLONNES_CAS_AUTEURS = ("id", "cas_id", "nom", "auteur_type",
                        "orientation_id")


class MigrationRefusee(Exception):
    """Données qui empêchent une étape de migration (valeur refusée par
    une contrainte du nouveau schéma...) : la table concernée n'est pas
    modifiée, le message dit quoi corriger avant de relancer."""


def _lignes_refusees(conn, table, table_v9, cibles, lues, maximum=5):
    """Après l'échec d'une copie groupée : copie ligne par ligne (annulée)
    pour trouver les lignes que la nouvelle table refuse.
    Retourne [(rowid, message d'erreur, {colonne: valeur})]."""
    trouvees = []
    noms = [c.strip() for c in lues.split(",")]
    for ligne in conn.execute(f"SELECT rowid, {lues} FROM {table}").fetchall():
        conn.execute("SAVEPOINT essai_ligne")
        try:
            conn.execute(f"INSERT INTO {table_v9} ({cibles}) VALUES "
                         f"({', '.join('?' * len(noms))})", ligne[1:])
        except sqlite3.IntegrityError as exc:
            valeurs = {n: v for n, v in zip(noms, ligne[1:], strict=True)
                       if n not in ("titre", "contenu", "contenu_rss",
                                    "sous_titre", "url", "url_page")}
            trouvees.append((ligne[0], str(exc), valeurs))
        conn.execute("ROLLBACK TO essai_ligne")
        conn.execute("RELEASE essai_ligne")
        if len(trouvees) >= maximum:
            break
    return trouvees


def _reconstruire_table(conn, table, table_v9, ddl, colonnes,
                        renommees=None, derivees=None):
    """Rebuild d'une table pour ÉLARGIR un CHECK (impossible en
    place) : création de table_v9 au DDL élargi, copie des
    colonnes communes, remplacement. PRAGMA foreign_keys coupé
    pour le DROP (commit préalable : un PRAGMA dans une
    transaction est un no-op). renommees : {nouveau nom: ancien nom}
    des colonnes renommées depuis (copiées de l'ancien nom) ;
    derivees : {nouveau nom: (ancienne colonne, expression SQL)} des
    colonnes calculées depuis une ancienne colonne (v17)."""
    renommees = renommees or {}
    derivees = derivees or {}
    existantes = {r[1] for r in conn.execute(
        f"PRAGMA table_info({table})")}
    copies = []   # (colonne de la nouvelle table, colonne lue)
    for c in colonnes:
        if c in existantes:
            copies.append((c, c))
        elif renommees.get(c) in existantes:
            copies.append((c, renommees[c]))
        elif c in derivees and derivees[c][0] in existantes:
            copies.append((c, derivees[c][1]))
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    # table temporaire d'un essai précédent interrompu : retirée
    conn.execute(f"DROP TABLE IF EXISTS {table_v9}")
    conn.executescript(ddl)
    cibles = ", ".join(c for c, _ in copies)
    lues = ", ".join(lu for _, lu in copies)
    try:
        conn.execute(f"INSERT INTO {table_v9} ({cibles}) "
                     f"SELECT {lues} FROM {table}")
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        refusees = _lignes_refusees(conn, table, table_v9, cibles, lues)
        conn.execute(f"DROP TABLE IF EXISTS {table_v9}")
        conn.commit()
        conn.execute("PRAGMA foreign_keys = ON")
        details = "\n".join(
            f"      {table} id {rowid} : {message} ; valeurs : "
            + ", ".join(f"{k}={v!r}" for k, v in valeurs.items()
                        if k.startswith(("cas_", "statut", "categorie",
                                         "type", "actif", "a_r", "prio")))
            for rowid, message, valeurs in refusees)
        raise MigrationRefusee(
            f"{table} : des lignes ne respectent pas le nouveau schéma "
            f"({exc}) ; table laissée telle quelle. Premières lignes "
            f"refusées :\n{details}") from exc
    conn.execute(f"DROP TABLE {table}")
    conn.execute(f"ALTER TABLE {table_v9} RENAME TO {table}")
    conn.commit()
    conn.execute("PRAGMA foreign_keys = ON")


def migrer_v9(conn, simuler=False):
    """v9 : grilles cas élargies (« (à préciser) » acceptée par
    les CHECK) + index communes(nom). Idempotente : une table déjà
    au DDL v9 est détectée dans sqlite_master et laissée telle
    quelle."""
    actions = []
    for table, table_v9, ddl, colonnes in (
            ("cas", "cas_mig_v9", DDL_CAS_V9, COLONNES_CAS),
            ("cas_auteurs", "cas_auteurs_mig_v9", DDL_CAS_AUTEURS_V9,
             COLONNES_CAS_AUTEURS)):
        sql_table = (conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' "
            "AND name = ?", (table,)).fetchone() or [""])[0]
        if sql_table and "(à préciser)" in sql_table:
            actions.append(("déjà là",
                            f"{table} : grilles v9 (à préciser)"))
            continue
        if simuler:
            actions.append(
                ("à reconstruire",
                 f"{table} : CHECK élargis (« (à préciser) »)"))
            continue
        _reconstruire_table(conn, table, table_v9, ddl, colonnes)
        actions.append(("fait",
                        f"{table} : CHECK élargis "
                        "« (à préciser) » (table reconstruite)"))
    # index communes(nom)
    if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'index' "
            "AND name = 'idx_communes_nom'").fetchone():
        if simuler:
            actions.append(("à créer", "index communes(nom)"))
        else:
            conn.execute("CREATE INDEX IF NOT EXISTS "
                         "idx_communes_nom ON communes(nom)")
            actions.append(("fait", "index communes(nom) créé"))
    else:
        actions.append(("déjà là", "index communes(nom)"))
    return actions


# ----------------------------------------------------------------
# v10 : booléens de validation des cas en INTEGER 0/1
# ----------------------------------------------------------------

BOOLEENS_V10 = (
    ("pre_sources", "cas_flag_reel"),
    ("pre_sources", "cas_candidat"),
    ("sources", "cas_flag_reel"),
    ("sources", "cas_sma"),
    ("sources", "cas_candidat"),
)


def migrer_v10(conn, simuler=False):
    """v10 : booléens de validation des cas — cas_flag_reel, cas_sma
    et cas_candidat (pre_sources / sources) passent de TEXT
    ('true'/'false'/'', écrits par le CSV puis nlp_scoring v1.5-v1.6)
    à INTEGER 0/1 : VRAI = 1, 0 = FAUX, vide/NULL -> NULL (pas
    encore tranché). Idempotente : une colonne déjà INTEGER est
    détectée et laissée telle quelle."""
    actions = []
    for table, champ in BOOLEENS_V10:
        types = {r[1]: (r[2] or "").upper()
                 for r in conn.execute(f"PRAGMA table_info({table})")}
        if champ not in types:
            actions.append(("impossible", f"{table}.{champ} absente "
                            "(créée à l'étape v8 avant celle-ci)"))
            continue
        if types[champ].startswith("INT"):
            actions.append(("déjà là",
                            f"{table}.{champ} : booléen INTEGER"))
            continue
        if simuler:
            actions.append(("à convertir",
                            f"{table}.{champ} TEXT -> INTEGER 0/1"))
            continue
        conn.execute(f"ALTER TABLE {table} "
                     "ADD COLUMN cas_mig_v10 INTEGER")
        conn.execute(
            f"UPDATE {table} SET cas_mig_v10 = CASE "
            f"WHEN lower({champ}) IN ('true', 'vrai', 'oui', '1') "
            "THEN 1 "
            f"WHEN {champ} IS NULL OR trim({champ}) = '' "
            "THEN NULL ELSE 0 END")
        conn.execute(f"ALTER TABLE {table} DROP COLUMN {champ}")
        conn.execute(f"ALTER TABLE {table} "
                     f"RENAME COLUMN cas_mig_v10 TO {champ}")
        actions.append(("fait",
                        f"{table}.{champ} converti en booléen "
                        "INTEGER 0/1"))
    return actions


# v11 : URL des articles (url_origine, url_norm)
# ----------------------------------------------------------------

COLONNES_URL_V11 = (
    ("pre_sources", "url_origine"),
    ("pre_sources", "url_norm"),
    ("sources", "url_norm"),
)
INDEX_URL_V11 = (
    ("idx_pre_sources_url_norm", "pre_sources", "url_norm"),
    ("idx_sources_url_norm", "sources", "url_norm"),
)


def migrer_v11(conn, simuler=False):
    """v11 : colonnes d'URL. url_origine (pre_sources) conserve le
    lien exact du flux : pour les lignes existantes, le lien Google
    (url_proxy) s'il existe, sinon url_page. url_norm (pre_sources,
    sources) = URL nettoyée par commun/urls.normaliser_url, calculée
    ici pour toutes les lignes où elle est vide. Idempotente."""
    actions = []
    for table, champ in COLONNES_URL_V11:
        colonnes = {r[1] for r in conn.execute(
            f"PRAGMA table_info({table})")}
        if champ in colonnes:
            actions.append(("déjà là", f"{table}.{champ}"))
        elif simuler:
            actions.append(("à ajouter", f"{table}.{champ} TEXT"))
        else:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {champ} TEXT")
            actions.append(("fait", f"{table}.{champ} ajoutée"))
    if simuler:
        for nom, _table, _champ in INDEX_URL_V11:
            actions.append(("à créer", f"index {nom}"))
        actions.append(("à remplir", "url_origine / url_norm des "
                        "lignes existantes"))
        return actions
    for nom, table, champ in INDEX_URL_V11:
        conn.execute(f"CREATE INDEX IF NOT EXISTS {nom} "
                     f"ON {table}({champ})")
    nb_origine = conn.execute(
        "UPDATE pre_sources SET url_origine = "
        "COALESCE(NULLIF(url_proxy, ''), url_page) "
        "WHERE url_origine IS NULL").rowcount
    maj = [(URLS.normaliser_url(u), i) for i, u in conn.execute(
        "SELECT id, url_page FROM pre_sources WHERE url_norm IS NULL")]
    conn.executemany("UPDATE pre_sources SET url_norm = ? WHERE id = ?",
                     maj)
    maj_src = [(URLS.normaliser_url(u), i) for i, u in conn.execute(
        "SELECT id, url FROM sources WHERE url_norm IS NULL")]
    conn.executemany("UPDATE sources SET url_norm = ? WHERE id = ?",
                     maj_src)
    actions.append(("fait", f"url_origine remplie ({nb_origine} "
                    f"pre_sources), url_norm calculée ({len(maj)} "
                    f"pre_sources, {len(maj_src)} sources), index "
                    f"url_norm créés"))
    return actions


# v12 : exécutions et historique des extractions
DDL_V12 = """-- ---- v12 : exécutions et historique des extractions ----

-- une ligne par exécution d'un traitement (relance du scoring,
-- passage du poller...) : permet de comparer deux exécutions
CREATE TABLE executions (
  id INTEGER PRIMARY KEY,
  nature TEXT NOT NULL,              -- relance, poller...
  moteurs TEXT,                      -- moteurs et versions utilisés
  parametres TEXT,                   -- options de lancement
  debut_utc TEXT NOT NULL,
  fin_utc TEXT,
  nb_cibles INTEGER,
  commentaire TEXT
);

-- champs de la grille extraits d'une cible, une ligne par champ et
-- par exécution (historique : jamais remplacé), avec la confiance
-- H / M / F et l'indice qui l'explique ; auteurs et communes : une
-- ligne par valeur
CREATE TABLE extractions_champs (
  id INTEGER PRIMARY KEY,
  execution_id INTEGER REFERENCES executions(id) ON DELETE SET NULL,
  cible_type TEXT NOT NULL CHECK (cible_type IN ('pre_source','source')),
  cible_id INTEGER NOT NULL,
  champ TEXT NOT NULL,
  valeur TEXT NOT NULL DEFAULT '',
  confiance TEXT NOT NULL DEFAULT '' CHECK (confiance IN ('H','M','F','')),
  indice TEXT,
  moteur_version TEXT NOT NULL,
  date_extraction_utc TEXT NOT NULL
);
CREATE INDEX idx_extractions_champs_cible
    ON extractions_champs(cible_type, cible_id, champ);
CREATE INDEX idx_extractions_champs_execution
    ON extractions_champs(execution_id);

-- dernière valeur AUTOMATIQUE écrite dans chaque champ d'un cas :
-- un champ dont la valeur actuelle en diffère a été modifié à la
-- main et n'est plus jamais écrasé par l'extraction
CREATE TABLE cas_champs_auto (
  cas_id INTEGER NOT NULL REFERENCES cas(id) ON DELETE CASCADE,
  champ TEXT NOT NULL,
  valeur TEXT,
  confiance TEXT,
  cible_type TEXT,
  cible_id INTEGER,
  execution_id INTEGER REFERENCES executions(id) ON DELETE SET NULL,
  date_utc TEXT,
  PRIMARY KEY (cas_id, champ)
);
"""


def migrer_v12(conn, simuler=False):
    """v12 : tables executions, extractions_champs, cas_champs_auto
    et colonne scores.execution_id. Rien à convertir. Idempotente."""
    actions = []
    tables = {t for (t,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    nouvelles = [t for t in ("executions", "extractions_champs",
                             "cas_champs_auto") if t not in tables]
    colonnes = {r[1] for r in conn.execute("PRAGMA table_info(scores)")}
    if simuler:
        for t in nouvelles:
            actions.append(("à créer", f"table {t}"))
        if "execution_id" not in colonnes:
            actions.append(("à ajouter", "scores.execution_id INTEGER"))
        return actions or [("déjà là", "tables v12")]
    if nouvelles:
        # le DDL complet est rejoué seulement si une table manque
        # (CREATE TABLE échoue sur une table existante)
        # commentaires retirés d'abord : ils peuvent contenir « ; »
        sans_commentaires = "\n".join(
            ligne.split("--")[0] for ligne in DDL_V12.splitlines())
        for instruction in sans_commentaires.split(";"):
            instr = instruction.strip()
            if not instr:
                continue
            instr = instr.replace("CREATE TABLE ",
                                  "CREATE TABLE IF NOT EXISTS ")
            instr = instr.replace("CREATE INDEX ",
                                  "CREATE INDEX IF NOT EXISTS ")
            conn.execute(instr)
        actions.append(("créé", "tables " + ", ".join(nouvelles) + " créées"))
    if "execution_id" not in colonnes:
        conn.execute("ALTER TABLE scores ADD COLUMN execution_id INTEGER")
        actions.append(("ajouté", "scores.execution_id ajoutée"))
    return actions or [("déjà là", "tables v12")]


# v13 : statut et origine des cas
def migrer_v13(conn, simuler=False):
    """v13 : cas.statut et cas.origine (ADD COLUMN avec CHECK et
    DEFAULT, accepté par SQLite) ; origine des cas existants
    déduite. Idempotente."""
    colonnes = {r[1] for r in conn.execute("PRAGMA table_info(cas)")}
    a_faire = [c for c in ("statut", "origine") if c not in colonnes]
    if simuler:
        return ([("à ajouter", f"cas.{c}") for c in a_faire]
                or [("déjà là", "cas.statut, cas.origine")])
    actions = []
    if "statut" in a_faire:
        conn.execute(
            "ALTER TABLE cas ADD COLUMN statut TEXT NOT NULL DEFAULT "
            "'à valider' CHECK (statut IN ('à valider','validé','rejeté'))")
        actions.append(("ajouté", "cas.statut ajoutée (« à valider »)"))
    if "origine" in a_faire:
        conn.execute(
            "ALTER TABLE cas ADD COLUMN origine TEXT NOT NULL DEFAULT "
            "'manuel' CHECK (origine IN "
            "('pre_source','source','url','manuel'))")
        nb = conn.execute(
            "UPDATE cas SET origine = COALESCE(niveau_donnees, "
            "'pre_source') WHERE id IN (SELECT cas_id FROM cas_sources "
            "WHERE pre_source_id IS NOT NULL OR source_id IS NOT NULL)"
        ).rowcount
        actions.append(("ajouté", f"cas.origine ajoutée ({nb} cas liés à "
                        "une cible, les autres « manuel »)"))
    return actions or [("déjà là", "cas.statut, cas.origine")]


# v14 : statut lisible de la détection
COLONNES_V14 = (
    ("score_detection", "INTEGER"),
    ("statut_detection", "TEXT CHECK (statut_detection IN ({}))"),
    ("date_detection_utc", "TEXT"),
)
STATUTS_V14 = {"pre_sources": ("écartée", "à revoir", "à scraper", "cas probable"),
               "sources": ("écartée", "à revoir", "à scraper", "cas confirmé")}
# statut v14 de chaque décision du score de l'époque (mode « mise au
# point ») ; figé ici : le score actuel n'a plus ces décisions (v17)
STATUT_DECISION_V14 = {"écarter": "écartée", "scraper": "à revoir",
                       "promouvoir": "cas probable", "tri humain": "à revoir",
                       "confirmer": "cas confirmé"}


def migrer_v14(conn, simuler=False):
    """v14 : score_detection, statut_detection, date_detection_utc
    dans pre_sources et sources, remplies depuis le dernier score v2
    (score_detection) et sa décision. Idempotente."""
    actions = []
    for table, statuts in STATUTS_V14.items():
        presentes = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        for colonne, type_sql in COLONNES_V14:
            if colonne in presentes:
                continue
            type_sql = type_sql.format(", ".join(f"'{v}'" for v in statuts))
            if simuler:
                actions.append(("à ajouter", f"{table}.{colonne}"))
                continue
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {colonne} {type_sql}")
            actions.append(("ajouté", f"{table}.{colonne}"))
        if not simuler:
            conn.execute(f"CREATE INDEX IF NOT EXISTS idx_{table}_statut_detection "
                         f"ON {table}(statut_detection)")
    if simuler:
        return actions or [("déjà là", "colonnes de détection")]
    for cible_type, table in (("pre_source", "pre_sources"), ("source", "sources")):
        lignes = conn.execute(
            "SELECT s.cible_id, s.score, c.valeurs, s.date_score_utc "
            "FROM scores s JOIN (SELECT MAX(id) AS id FROM scores "
            "WHERE cible_type = ? AND moteur_version LIKE 'score_detection%' "
            "GROUP BY cible_id) d ON d.id = s.id "
            "LEFT JOIN scores_criteres c ON c.score_id = s.id "
            "AND c.critere = 'décision'", (cible_type,)).fetchall()
        conn.executemany(
            f"UPDATE {table} SET score_detection = ?, statut_detection = ?, "
            f"date_detection_utc = ? WHERE id = ? AND statut_detection IS NULL",
            [(score, STATUT_DECISION_V14.get(dec), date, i)
             for i, score, dec, date in lignes])
        actions.append(("rempli", f"{table} : {len(lignes)} statut(s) depuis "
                        "le dernier score v2"))
    return actions


# ----------------------------------------------------------------
# v15 : ménage du schéma
# ----------------------------------------------------------------

# tables reconstruites au DDL d'init_base.py : colonnes retirées et/ou
# clés étrangères ON DELETE SET NULL ajoutées
TABLES_V15 = ("fournisseur_source", "flux", "sources", "pre_sources",
              "cas_sources")
COLONNES_RETIREES_V15 = {
    "fournisseur_source": ("observations_blocage",),
    "flux": ("cree_utc", "duree_presence_moyenne_min"),
    "sources": ("cas_candidat",),
    "pre_sources": ("cas_candidat", "url_proxy"),
}
INDEX_V15 = (
    ("idx_cas_sources_pre_source", "cas_sources(pre_source_id)"),
    ("idx_cas_sources_source", "cas_sources(source_id)"),
    ("idx_pre_sources_source", "pre_sources(source_id)"),
    ("idx_journal_scrapings_media", "journal_scrapings(media_id, id)"),
)
# un score de détection (score v2) ; tout autre moteur_version est
# l'ancien score v1
PREFIXE_SCORE_V2 = "score_detection"


def _ddl_init_base(table):
    """(DDL de création, index) de la table dans le schéma d'init_base.py
    (source unique du modèle)."""
    import re

    from data_ref import init_base
    m = re.search(r"CREATE TABLE " + table + r" \(.*?\n\);", init_base.SCHEMA, re.S)
    if not m:
        raise RuntimeError(f"table {table} absente d'init_base.SCHEMA")
    index = re.findall(r"CREATE INDEX \w+\s+ON " + table + r"\([^)]*\);",
                       init_base.SCHEMA)
    return m.group(0), index


# validations humaines (contrainte CHECK IN (0, 1) depuis v15) et
# valeurs saisies à la main reconnues : vrai -> 1, faux -> 0, vide -> NULL
VALIDATIONS_V15 = (("pre_sources", "cas_flag_reel"), ("sources", "cas_flag_reel"),
                   ("sources", "cas_sma"))
VALEURS_VRAI = {"1", "1.0", "true", "vrai", "oui", "o", "yes", "y", "x", "t"}
VALEURS_FAUX = {"0", "0.0", "false", "faux", "non", "n", "no", "f"}


def _valeur_validation(valeur):
    """Valeur 0 / 1 / None d'une validation saisie, ou ... si elle
    n'est pas reconnue."""
    if valeur is None or valeur in (0, 1):
        return valeur
    texte = str(valeur).strip().lower()
    if texte == "":
        return None
    if texte in VALEURS_VRAI:
        return 1
    if texte in VALEURS_FAUX:
        return 0
    return ...


def _normaliser_validations_v15(conn, simuler):
    """Ramène à 0 / 1 / NULL les validations humaines saisies sous une
    autre forme ('true', 'oui', '', 1.0...). Une valeur non reconnue
    (2, 'peut-être'...) n'est jamais devinée : MigrationRefusee, avec les
    lignes à corriger, avant toute reconstruction."""
    actions, inconnues = [], []
    for table, colonne in VALIDATIONS_V15:
        if colonne not in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}:
            continue
        a_corriger = []
        for ident, valeur in conn.execute(
                f"SELECT id, {colonne} FROM {table} WHERE {colonne} IS NOT NULL "
                f"AND NOT (typeof({colonne}) = 'integer' AND {colonne} IN (0, 1))"):
            nouvelle = _valeur_validation(valeur)
            if nouvelle is ...:
                inconnues.append((table, colonne, ident, valeur))
            else:
                a_corriger.append((nouvelle, ident))
        if not a_corriger:
            continue
        exemples = ", ".join(sorted({repr(v) for v, _ in conn.execute(
            f"SELECT {colonne}, id FROM {table} WHERE id IN "
            f"({','.join(str(i) for _, i in a_corriger[:200])})")})[:5])
        if simuler:
            actions.append(("à corriger", f"{table}.{colonne} : {len(a_corriger)} "
                            f"valeur(s) ramenée(s) à 0/1/vide ({exemples})"))
        else:
            conn.executemany(f"UPDATE {table} SET {colonne} = ? WHERE id = ?",
                             a_corriger)
            actions.append(("corrigé", f"{table}.{colonne} : {len(a_corriger)} "
                            f"valeur(s) ramenée(s) à 0/1/vide ({exemples})"))
    if inconnues:
        lignes = "\n".join(f"      {t} id {i} : {c} = {v!r}"
                           for t, c, i, v in inconnues[:20])
        en_plus = f"\n      ... et {len(inconnues) - 20} autre(s)" if len(inconnues) > 20 else ""
        raise MigrationRefusee(
            f"{len(inconnues)} validation(s) humaine(s) non reconnue(s) (attendu : "
            f"1 = vrai cas, 0 = non, vide = non tranché) ; rien n'a été modifié "
            f"pour ces lignes. À corriger dans NocoDB ou DBeaver, par exemple "
            f"UPDATE <table> SET <colonne> = 1 WHERE id = <id>; :\n{lignes}{en_plus}")
    if not simuler:
        conn.commit()
    return actions


def _a_reconstruire_v15(conn, table):
    """Raison de reconstruire la table (colonne à retirer, clé
    étrangère sans ON DELETE SET NULL), ou '' si elle est déjà au
    modèle v15."""
    colonnes = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
    retirees = [c for c in COLONNES_RETIREES_V15.get(table, ()) if c in colonnes]
    if retirees:
        return "colonne(s) " + ", ".join(retirees)
    attendues = {"pre_sources": {"source_id"},
                 "cas_sources": {"source_id", "pre_source_id"}}.get(table, set())
    sans_set_null = sorted(r[3] for r in conn.execute(
        f"PRAGMA foreign_key_list({table})")
        if r[3] in attendues and r[6] != "SET NULL")
    if sans_set_null:
        return "lien(s) " + ", ".join(sans_set_null) + " sans ON DELETE SET NULL"
    return ""


def _reconstruire_v15(conn, table):
    """Reconstruit la table au DDL d'init_base.py : table temporaire,
    copie des colonnes communes, remplacement, puis index. Clés
    étrangères coupées pendant l'opération (_reconstruire_table)."""
    ddl, index = _ddl_init_base(table)
    temporaire = f"{table}_mig_v15"
    ddl_tmp = ddl.replace(f"CREATE TABLE {table} (", f"CREATE TABLE {temporaire} (", 1)
    # colonnes du modèle v15 : lues sur une copie vide de la table
    essai = sqlite3.connect(":memory:")
    essai.execute(ddl)
    colonnes = [r[1] for r in essai.execute(f"PRAGMA table_info({table})")]
    essai.close()
    # le DDL d'init_base est celui du DERNIER schéma : une colonne
    # renommée par une migration postérieure à v15 est copiée depuis
    # son ancien nom
    _reconstruire_table(conn, table, temporaire, ddl_tmp, colonnes,
                        RENOMMAGES_V16.get(table), DERIVEES_V17.get(table))
    for creation in index:
        conn.execute(creation.replace("CREATE INDEX ", "CREATE INDEX IF NOT EXISTS ", 1))


def migrer_v15(conn, simuler=False):
    """v15 : ménage du schéma (voir l'en-tête du module). Idempotente :
    chaque étape est sautée si elle est déjà faite."""
    actions = []
    tables = {t for (t,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    colonnes_pre = {r[1] for r in conn.execute("PRAGMA table_info(pre_sources)")}

    # 1. url_proxy -> url_origine (lien Google gardé)
    if "url_proxy" in colonnes_pre:
        a_reporter = conn.execute(
            "SELECT COUNT(*) FROM pre_sources WHERE COALESCE(url_proxy, '') != '' "
            "AND COALESCE(url_origine, '') = ''").fetchone()[0]
        differents = conn.execute(
            "SELECT COUNT(*) FROM pre_sources WHERE COALESCE(url_proxy, '') != '' "
            "AND COALESCE(url_origine, '') NOT IN ('', url_proxy)").fetchone()[0]
        if simuler:
            actions.append(("à reporter", f"url_proxy -> url_origine : {a_reporter} "
                            "ligne(s) à url_origine vide"))
        else:
            conn.execute(
                "UPDATE pre_sources SET url_origine = url_proxy "
                "WHERE COALESCE(url_proxy, '') != '' AND COALESCE(url_origine, '') = ''")
            actions.append(("rempli", f"url_origine depuis url_proxy : {a_reporter} "
                            "ligne(s)"))
        if differents:
            actions.append(("info", f"{differents} ligne(s) dont url_origine (lien du "
                            "flux) diffère de url_proxy : url_origine gardée"))
    else:
        actions.append(("déjà là", "url_proxy déjà retiré"))

    # 2. ancien score v1 : lignes de scores et de critères
    nb_v1 = conn.execute(
        "SELECT COUNT(*) FROM scores WHERE moteur_version NOT LIKE ? || '%'",
        (PREFIXE_SCORE_V2,)).fetchone()[0]
    if nb_v1:
        nb_crit = conn.execute(
            "SELECT COUNT(*) FROM scores_criteres WHERE moteur_version NOT LIKE ? || '%'",
            (PREFIXE_SCORE_V2,)).fetchone()[0]
        if simuler:
            actions.append(("à supprimer", f"ancien score v1 : {nb_v1} ligne(s) de "
                            f"scores, {nb_crit} de scores_criteres"))
        else:
            conn.execute(
                "DELETE FROM scores_criteres WHERE moteur_version NOT LIKE ? || '%' "
                "OR score_id IN (SELECT id FROM scores WHERE moteur_version "
                "NOT LIKE ? || '%')", (PREFIXE_SCORE_V2, PREFIXE_SCORE_V2))
            conn.execute("DELETE FROM scores WHERE moteur_version NOT LIKE ? || '%'",
                         (PREFIXE_SCORE_V2,))
            actions.append(("supprimé", f"ancien score v1 : {nb_v1} ligne(s) de "
                            f"scores, {nb_crit} de scores_criteres"))
    else:
        actions.append(("déjà là", "aucune ligne de l'ancien score v1"))

    # 3. table extractions (ancienne extraction v1)
    if "extractions" in tables:
        if simuler:
            nb = conn.execute("SELECT COUNT(*) FROM extractions").fetchone()[0]
            actions.append(("à supprimer", f"table extractions ({nb} ligne(s))"))
        else:
            conn.execute("DROP TABLE extractions")
            actions.append(("supprimé", "table extractions (ancienne extraction v1)"))
    else:
        actions.append(("déjà là", "table extractions déjà retirée"))
    if not simuler:
        conn.commit()

    # 3 bis. validations humaines hors 0/1 (saisies dans NocoDB ou
    # DBeaver) : la reconstruction les refuserait (CHECK IN (0, 1))
    actions += _normaliser_validations_v15(conn, simuler)

    # 4. tables reconstruites au modèle v15
    for table in TABLES_V15:
        raison = _a_reconstruire_v15(conn, table)
        if not raison:
            actions.append(("déjà là", f"{table} au modèle v15"))
            continue
        if simuler:
            actions.append(("à reconstruire", f"{table} : {raison}"))
            continue
        t0 = time.monotonic()
        _reconstruire_v15(conn, table)
        actions.append(("reconstruit", f"{table} : {raison} "
                        f"({JOURNAL.duree_lisible(time.monotonic() - t0)})"))

    # 5. index
    for nom, cible in INDEX_V15:
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'index' "
                        "AND name = ?", (nom,)).fetchone():
            actions.append(("déjà là", f"index {cible}"))
        elif simuler:
            actions.append(("à créer", f"index {cible}"))
        else:
            conn.execute(f"CREATE INDEX IF NOT EXISTS {nom} ON {cible}")
            actions.append(("créé", f"index {cible}"))

    # 6. contrôle des liens après reconstruction
    if not simuler:
        conn.commit()
        orphelins = conn.execute("PRAGMA foreign_key_check").fetchall()
        if orphelins:
            par_table = {}
            for table, _rowid, parent, _fk in orphelins:
                par_table[(table, parent)] = par_table.get((table, parent), 0) + 1
            actions.append(("info", "liens orphelins existants (non modifiés) : "
                            + ", ".join(f"{t} -> {p} : {n}"
                                        for (t, p), n in sorted(par_table.items()))))
    return actions


# v16 : colonnes renommées {table: {nouveau nom: ancien nom}}
RENOMMAGES_V16 = {"sources": {"a_rescraper": "a_rescaper"}}
INDEX_RENOMMES_V16 = (("idx_sources_a_rescaper", "idx_sources_a_rescraper",
                       "sources(a_rescraper)"),)


def migrer_v16(conn, simuler=False):
    """v16 : sources.a_rescaper -> a_rescraper (valeurs gardées) et son
    index. Idempotente."""
    actions = []
    for table, renommages in RENOMMAGES_V16.items():
        colonnes = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        for nouveau, ancien in renommages.items():
            if nouveau in colonnes:
                actions.append(("déjà là", f"{table}.{nouveau}"))
            elif ancien not in colonnes:
                actions.append(("info", f"{table}.{ancien} absente : rien à renommer"))
            elif simuler:
                actions.append(("à renommer", f"{table}.{ancien} -> {nouveau}"))
            else:
                conn.execute(f"ALTER TABLE {table} RENAME COLUMN {ancien} TO {nouveau}")
                actions.append(("renommé", f"{table}.{ancien} -> {nouveau}"))
    def existe(index):
        return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'index' "
                            "AND name = ?", (index,)).fetchone() is not None
    for ancien, nouveau, cible in INDEX_RENOMMES_V16:
        if existe(nouveau) and not existe(ancien):
            actions.append(("déjà là", f"index {nouveau}"))
        elif simuler:
            actions.append(("à renommer", f"index {ancien} -> {nouveau}"))
        else:
            conn.execute(f"DROP INDEX IF EXISTS {ancien}")
            conn.execute(f"CREATE INDEX IF NOT EXISTS {nouveau} ON {cible}")
            actions.append(("renommé", f"index {ancien} -> {nouveau}"))
    if not simuler:
        conn.commit()
    return actions


# ----------------------------------------------------------------
# v17 : seuil unique de détection
# ----------------------------------------------------------------

# colonnes calculées depuis les anciennes : {table: {nouvelle colonne:
# (ancienne colonne, expression SQL)}} ; servent aussi à la
# reconstruction v15 d'une base plus ancienne (DDL d'init_base au
# dernier schéma)
DERIVEES_V17 = {
    "pre_sources": {"cas_possible": (
        "statut_detection",
        "CASE WHEN statut_detection IS NULL THEN NULL "
        "WHEN statut_detection = 'cas probable' THEN 1 ELSE 0 END")},
    "sources": {"cas_possible": (
        "statut_detection",
        "CASE WHEN statut_detection IS NULL THEN NULL "
        "WHEN statut_detection = 'cas confirmé' THEN 1 ELSE 0 END")},
    "cas": {"cas_avere": (
        "statut",
        "CASE statut WHEN 'validé' THEN 1 WHEN 'rejeté' THEN 0 "
        "ELSE NULL END")},
}
INDEX_RETIRES_V17 = ("idx_pre_sources_statut_detection",
                     "idx_sources_statut_detection")


def migrer_v17(conn, simuler=False):
    """v17 : statut_detection -> cas_possible (pre_sources, sources),
    cas.statut -> cas_avere ; tables reconstruites au DDL d'init_base
    (valeurs converties, voir DERIVEES_V17). Idempotente."""
    actions = []
    for table, derivees in DERIVEES_V17.items():
        colonnes = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        anciennes = sorted({ancienne for ancienne, _ in derivees.values()}
                           & colonnes)
        nouvelles = ", ".join(derivees)
        if not anciennes:
            actions.append(("déjà là", f"{table}.{nouvelles}"))
            continue
        if simuler:
            if table == "cas":
                detail = ", ".join(f"{n} {v or '(vide)'}" for v, n in conn.execute(
                    "SELECT statut, COUNT(*) FROM cas GROUP BY statut"))
            else:
                detail = ", ".join(f"{n} {v or '(vide)'}" for v, n in conn.execute(
                    f"SELECT statut_detection, COUNT(*) FROM {table} "
                    "GROUP BY statut_detection"))
            actions.append(("à convertir", f"{table}.{', '.join(anciennes)} -> "
                            f"{nouvelles} ({detail or 'table vide'})"))
            continue
        t0 = time.monotonic()
        ddl, index = _ddl_init_base(table)
        temporaire = f"{table}_mig_v17"
        ddl_tmp = ddl.replace(f"CREATE TABLE {table} (",
                              f"CREATE TABLE {temporaire} (", 1)
        essai = sqlite3.connect(":memory:")
        essai.execute(ddl)
        cibles = [r[1] for r in essai.execute(f"PRAGMA table_info({table})")]
        essai.close()
        _reconstruire_table(conn, table, temporaire, ddl_tmp, cibles,
                            RENOMMAGES_V16.get(table), derivees)
        for creation in index:
            conn.execute(creation.replace("CREATE INDEX ",
                                          "CREATE INDEX IF NOT EXISTS ", 1))
        actions.append(("converti", f"{table}.{', '.join(anciennes)} -> "
                        f"{nouvelles} ({JOURNAL.duree_lisible(time.monotonic() - t0)})"))
    for nom in INDEX_RETIRES_V17:
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'index' "
                        "AND name = ?", (nom,)).fetchone():
            if simuler:
                actions.append(("à supprimer", f"index {nom}"))
            else:
                conn.execute(f"DROP INDEX {nom}")
                actions.append(("supprimé", f"index {nom}"))
    if not simuler:
        conn.commit()
        if any(a[0] == "converti" for a in actions):
            actions.append(("info", "relancer scoring/nlp_scoring.py : la décision "
                            "suit maintenant le seuil unique de config/parametres.toml"))
    return actions


def migrer_v18(conn, simuler=False):
    """v18 : communes.population (population municipale, pour départager
    les homonymes). Colonne ajoutée, vide : remplie au prochain import
    d'un fichier qui la donne. Idempotente."""
    colonnes = {r[1] for r in conn.execute("PRAGMA table_info(communes)")}
    if "population" in colonnes:
        return [("déjà là", "communes.population")]
    if simuler:
        return [("à ajouter", "communes.population")]
    conn.execute("ALTER TABLE communes ADD COLUMN population INTEGER")
    return [("ajouté", "communes.population")]


SQL_CAS_DOUBLONS = """
CREATE TABLE IF NOT EXISTS cas_doublons (
  -- paires de cas qui décrivent sans doute le même événement (v19) :
  -- calculées par le rapport doublons_probables (rapports/doublons.py),
  -- tranchées par une relecture humaine (avis) ; avis_auto est réservé
  -- à une relecture automatique, jamais prise pour une décision
  id INTEGER PRIMARY KEY,
  cas_id_1 INTEGER NOT NULL REFERENCES cas(id) ON DELETE CASCADE,
  cas_id_2 INTEGER NOT NULL REFERENCES cas(id) ON DELETE CASCADE,
  groupe INTEGER,                    -- numéro de groupe au dernier calcul
  cas_principal_propose INTEGER REFERENCES cas(id) ON DELETE SET NULL,
  score INTEGER NOT NULL,            -- 0-100
  indices TEXT,                      -- « libellé +points ; ... »
  indices_json TEXT,                 -- [{"indice": ..., "points": ...}]
  donnees_manquantes TEXT,           -- « commune, date » : champ absent d'un des cas
  methode TEXT,                      -- version de la méthode de calcul
  date_calcul_utc TEXT NOT NULL,
  -- 0 : la paire n'est plus au seuil au dernier calcul (ligne et avis gardés)
  au_seuil INTEGER NOT NULL DEFAULT 1 CHECK (au_seuil IN (0, 1)),
  avis_auto TEXT CHECK (avis_auto IN ('doublon', 'différent', 'incertain')),
  justification_auto TEXT,
  moteur_avis_auto TEXT,
  date_avis_auto_utc TEXT,
  avis TEXT CHECK (avis IN ('doublon', 'différent', 'incertain')),
  commentaire TEXT,
  date_avis_utc TEXT,
  CHECK (cas_id_1 < cas_id_2),
  UNIQUE (cas_id_1, cas_id_2)
);
CREATE INDEX IF NOT EXISTS idx_cas_doublons_cas_2 ON cas_doublons(cas_id_2);
CREATE INDEX IF NOT EXISTS idx_cas_doublons_avis ON cas_doublons(avis, au_seuil);
"""


def migrer_v19(conn, simuler=False):
    """v19 : table cas_doublons. Idempotente."""
    existe = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' "
                          "AND name = 'cas_doublons'").fetchone()
    if existe:
        return [("déjà là", "cas_doublons")]
    if simuler:
        return [("à créer", "cas_doublons")]
    conn.executescript(SQL_CAS_DOUBLONS)
    return [("créée", "cas_doublons")]


MIGRATIONS = [
    (3, "orientations libellé + famille", migrer_v3),
    (4, "journaux + identification des sources", migrer_v4),
    (5, "fournisseur_source + doublons + ordre scraping", migrer_v5),
    (6, "pre_sources.url_proxy (Google actualités)", migrer_v6),
    (7, "scores_criteres (détail critères NLP)", migrer_v7),
    (8, "champs de validation des cas (cas_flag_reel, cas_candidat, cas_sma)",
     migrer_v8),
    (9, "grilles cas élargies ((à préciser)) + index communes(nom)",
     migrer_v9),
    (10, "booléens de validation des cas en 0/1 INTEGER", migrer_v10),
    (11, "URL des articles (url_origine, url_norm)", migrer_v11),
    (12, "exécutions et historique des extractions", migrer_v12),
    (13, "statut et origine des cas", migrer_v13),
    (14, "statut lisible de la détection", migrer_v14),
    (15, "ménage du schéma (score v1, url_proxy, colonnes inutilisées, "
         "liens, index)", migrer_v15),
    (16, "colonne sources.a_rescaper renommée a_rescraper", migrer_v16),
    (17, "seuil unique : cas_possible et cas_avere remplacent les statuts",
     migrer_v17),
    (18, "population des communes (homonymes)", migrer_v18),
    (19, "paires de cas doublons (cas_doublons)", migrer_v19),
]


# ==================================================================
# pilotage
# ==================================================================

def version_base(conn):
    try:
        v = conn.execute(
            "SELECT MAX(version) FROM schema_version").fetchone()[0]
        return v or 0
    except sqlite3.Error:
        return 0


def parser_arguments():
    """Options de la ligne de commande (--db, --reperage, --compacter)."""
    ap = argparse.ArgumentParser(
        description="Mise à jour versionnée d'une base existante "
                    f"(schema cible v{SCHEMA_CIBLE}).")
    CHEMINS.ajouter_option_db(ap, aide="base à mettre à jour")
    ap.add_argument("--reperage", action="store_true",
                    help="simuler : lister les changements SANS rien "
                         "écrire")
    ap.add_argument("--sans-sauvegarde", action="store_true",
                    help="ne pas copier la base avant de la migrer "
                         "(copie par défaut : data_ref/sauvegarder_base.py)")
    ap.add_argument("--forcer", action="store_true",
                    help="migrer même si le poller semble tourner sur "
                         "cette base (déconseillé)")
    ap.add_argument("--compacter", action="store_true",
                    help="VACUUM à la fin : rend au disque la place "
                         "libérée (long sur une grosse base, demande "
                         "autant d'espace libre que la base)")
    args = ap.parse_args()
    JOURNAL.configurer("migration")
    return args


def main():
    """Ligne de commande : options dans --help, usage dans l'en-tête du module."""
    args = parser_arguments()
    chemin_eff, existe, essais = resoudre_chemin_base(args.db)
    if not existe:
        log("[REFUS] base introuvable. Emplacements essayés : "
            + " ; ".join(os.path.abspath(c) for c in essais)
            + ". Un chemin relatif est cherché depuis la racine du "
            f"dépôt ({CHEMINS.RACINE}) puis depuis le répertoire "
            "courant ; sinon passez --db avec le chemin COMPLET. Ce "
            "script MET À JOUR une base créée par init_base.py.")
        sys.exit(1)
    if os.path.abspath(chemin_eff) != os.path.abspath(args.db):
        log(f"[INFO] base résolue : {os.path.abspath(chemin_eff)}")
    args.db = chemin_eff
    # le poller ne doit pas écrire pendant une migration
    verrou_poller = BASE.VerrouExecution(args.db, "poller")
    if not args.reperage and verrou_poller.est_tenu():
        message = ("le poller tourne sur cette base ("
                   + (verrou_poller.description() or "verrou présent") + ")")
        if not args.forcer:
            log(f"[REFUS] {message} : l'arrêter (touche a), puis relancer "
                "maj_base.py ; --forcer pour passer outre.")
            sys.exit(1)
        log(f"[AVERTISSEMENT] {message} : migration forcée (--forcer)")
    conn = BASE.connecter(args.db)
    tables = {t for (t,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    if "schema_version" not in tables:
        log("[REFUS] base sans table schema_version : ce n'est pas une "
            "base du projet, ou elle est trop ancienne pour être migrée. "
            "Créez une base neuve avec data_ref/init_base.py.")
        conn.close()
        sys.exit(1)
    v = version_base(conn)
    log(f"[MAJ] {args.db} : schema v{v or 'inconnu'} détecté, "
        f"cible v{SCHEMA_CIBLE}"
        + (" (SIMULATION, rien ne sera écrit)" if args.reperage
           else ""))
    if v > SCHEMA_CIBLE:
        log(f"[REFUS] base déjà plus récente (v{v}) que ce script "
            f"(v{SCHEMA_CIBLE}) : mettez maj_base.py à jour.")
        conn.close()
        sys.exit(1)
    # base v2/v3 : renommer medias AVANT la v4 (FK des journaux)
    tables = {t for (t,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    if ("medias" in tables and v < 4):
        if args.reperage:
            log("  [à renommer] medias -> fournisseur_source "
                "(avant v4 : FK des journaux)")
        else:
            conn.execute(
                "ALTER TABLE medias RENAME TO fournisseur_source")
            log("  [renommé] table medias -> fournisseur_source")
    nb_changements = 0
    a_jouer = [m for m in MIGRATIONS
               if not (m[0] <= v and not (m[0] == 3 and v == 0))]
    # copie de la base avant d'y toucher (gardée hors rotation)
    if a_jouer and not args.reperage and not args.sans_sauvegarde:
        conn.commit()
        if not SAUVEGARDE.sauvegarder(args.db, suffixe=f"avant-v{SCHEMA_CIBLE}",
                                      log=log):
            log("[REFUS] copie de sauvegarde impossible : migration non "
                "lancée (--sans-sauvegarde pour passer outre).")
            conn.close()
            sys.exit(1)
    t_migration = time.monotonic()
    for rang, (cible, libelle, fonction) in enumerate(a_jouer, 1):
        log(f"[ÉTAPE {rang}/{len(a_jouer)}] v{cible} : {libelle}")
        t_etape = time.monotonic()
        try:
            actions = fonction(conn, simuler=args.reperage)
        except MigrationRefusee as refus:
            log(f"[REFUS] v{cible} : {refus}")
            log("  Les étapes précédentes sont enregistrées. Corrigez ces "
                "données puis relancez maj_base.py : la migration reprend "
                "à cette étape.")
            conn.close()
            sys.exit(1)
        for etat, texte in actions:
            log(f"   [{etat}] {texte}")
            if etat not in ("déjà là", "fait", "impossible", "info"):
                nb_changements += 1
        log(f"   (étape en {JOURNAL.duree_lisible(time.monotonic() - t_etape)})")
        conn.execute(
            "INSERT OR IGNORE INTO schema_version "
            "(version, applique_utc) VALUES (?, ?)",
            (cible, maintenant_utc()))
        if not args.reperage:
            conn.commit()
    if args.reperage:
        log("[REPERAGE] aucun changement écrit.")
    else:
        log(f"[OK] {nb_changements} changement(s) appliqué(s) en "
            f"{JOURNAL.duree_lisible(time.monotonic() - t_migration)} ; "
            f"base au schema v{SCHEMA_CIBLE}.")
        if args.compacter:
            t0 = time.monotonic()
            taille = os.path.getsize(args.db)
            conn.execute("VACUUM")
            log(f"[COMPACTAGE] {taille // 1048576} Mo -> "
                f"{os.path.getsize(args.db) // 1048576} Mo en "
                f"{JOURNAL.duree_lisible(time.monotonic() - t0)}")
    conn.close()


if __name__ == "__main__":
    main()
