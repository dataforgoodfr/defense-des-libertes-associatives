# -*- coding: utf-8 -*-
"""Tests data_ref/init_base.py / data_ref/maj_base.py : création à neuf
au schéma v16 (colonnes, contraintes CHECK, liens ON DELETE SET NULL,
index), migration d'une ancienne base jusqu'à v16 (grilles élargies,
booléens TEXT -> 0/1, colonnes d'URL, ménage v15, colonne a_rescraper
renommée), rejeu sans changement et refus d'écraser une base existante."""

import os
import re
import sqlite3
import tempfile
import unittest

from tests import commun


def retirer_commentaires_schema(chemin_db, tables):
    """Retire les commentaires « -- … » du CREATE TABLE stocké dans
    sqlite_master pour les tables données.

    Pourquoi : pour supprimer la DERNIÈRE colonne d'une table, ALTER
    TABLE … DROP COLUMN recule dans le texte du CREATE TABLE jusqu'à
    la virgule qui précède. Selon la version de SQLite (celle d'Ubuntu
    en intégration continue par exemple), ce recul ne saute pas les
    commentaires : une virgule écrite dans un commentaire (« (v11,
    commun/urls.py) ») est prise pour le séparateur de colonnes et le
    schéma réécrit devient illisible (« incomplete input »).
    Les tests de migration simulent une base ancienne en supprimant
    des colonnes : on travaille donc sur un schéma sans commentaires,
    ce qui ne change ni les colonnes ni les contraintes.

    Technique : PRAGMA writable_schema permet de modifier le texte du
    schéma ; la connexion est ensuite fermée pour que la suivante
    relise le schéma modifié. Les littéraux des CHECK ne contiennent
    jamais « -- », la suppression par expression régulière est sûre."""
    conn = sqlite3.connect(chemin_db)
    try:
        conn.execute("PRAGMA writable_schema = ON")
        for table in tables:
            (sql,) = conn.execute(
                "SELECT sql FROM sqlite_master "
                "WHERE type = 'table' AND name = ?", (table,)).fetchone()
            conn.execute(
                "UPDATE sqlite_master SET sql = ? "
                "WHERE type = 'table' AND name = ?",
                (re.sub(r"--[^\n]*", "", sql), table))
        conn.execute("PRAGMA writable_schema = OFF")
        conn.commit()
    finally:
        conn.close()


class TestInitBase(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "test.db")

    def tearDown(self):
        self.dossier.cleanup()

    def test_creation_neuve_schema_v16(self):
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.assertIn("schema_version = 16", sortie)
        conn = sqlite3.connect(self.db)
        try:
            tables = {t for (t,) in conn.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table'")}
            for table in ("scores", "scores_criteres",
                          "journal_lectures", "journal_scrapings",
                          "pre_sources", "sources", "flux",
                          "fournisseur_source", "orientations"):
                self.assertIn(table, tables)
            v = conn.execute(
                "SELECT MAX(version) FROM schema_version").fetchone()
            self.assertEqual(v[0], 16)
            # v16 : colonne renommée
            colonnes_src = {r[1] for r in conn.execute("PRAGMA table_info(sources)")}
            self.assertIn("a_rescraper", colonnes_src)
            self.assertNotIn("a_rescaper", colonnes_src)
            # v15 : ménage (score v1, url_proxy, colonnes inutilisées)
            self.assertNotIn("extractions", tables)
            for table, absentes in (
                    ("pre_sources", {"cas_candidat", "url_proxy"}),
                    ("sources", {"cas_candidat"}),
                    ("flux", {"cree_utc", "duree_presence_moyenne_min"}),
                    ("fournisseur_source", {"observations_blocage"})):
                self.assertFalse(absentes & {r[1] for r in conn.execute(
                    f"PRAGMA table_info({table})")}, table)
            # v15 : liens vidés à la suppression de la page / l'article
            regles = {(t, r[3]): r[6] for t in ("pre_sources", "cas_sources")
                      for r in conn.execute(f"PRAGMA foreign_key_list({t})")}
            for cle in (("pre_sources", "source_id"), ("cas_sources", "source_id"),
                        ("cas_sources", "pre_source_id")):
                self.assertEqual(regles[cle], "SET NULL", cle)
            for nom in ("idx_cas_sources_pre_source", "idx_cas_sources_source",
                        "idx_pre_sources_source", "idx_journal_scrapings_media"):
                self.assertTrue(conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'index' "
                    "AND name = ?", (nom,)).fetchone(), nom)
            # v14 : statut lisible de la détection
            for table in ("pre_sources", "sources"):
                self.assertTrue({"score_detection", "statut_detection",
                                 "date_detection_utc"} <= {
                    r[1] for r in conn.execute(f"PRAGMA table_info({table})")})
            # v13 : statut et origine des cas
            cols_cas = {r[1] for r in conn.execute("PRAGMA table_info(cas)")}
            self.assertTrue({"statut", "origine"} <= cols_cas)
            # v12 : exécutions et historique des extractions
            for table in ("executions", "extractions_champs",
                          "cas_champs_auto"):
                self.assertIn(table, tables)
            self.assertIn("execution_id", {r[1] for r in conn.execute(
                "PRAGMA table_info(scores)")})
            # colonnes d'URL (v11) + index
            cols_pre = {r[1] for r in conn.execute(
                "PRAGMA table_info(pre_sources)")}
            self.assertTrue({"url_origine", "url_norm"} <= cols_pre)
            self.assertIn("url_norm", {r[1] for r in conn.execute(
                "PRAGMA table_info(sources)")})
            for nom in ("idx_pre_sources_url_norm", "idx_sources_url_norm"):
                self.assertTrue(conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'index' "
                    "AND name = ?", (nom,)).fetchone(), nom)
            # grilles cas élargies (v9) : « (à préciser) » accepté
            # dans les CHECK + index communes(nom)
            conn.execute(
                "INSERT INTO cas (titre, type_entrave, motif, "
                "consequence, secteur, niveau_donnees) VALUES "
                "('Essai', '(à préciser)', '(à préciser)', "
                "'(à préciser)', '(à préciser)', 'pre_source')")
            conn.execute(
                "INSERT INTO cas_auteurs (cas_id, nom, auteur_type) "
                "VALUES (1, 'X', '(à préciser)')")
            conn.commit()
            self.assertIn(
                "(à préciser)",
                (conn.execute("SELECT sql FROM sqlite_master "
                              "WHERE type = 'table' "
                              "AND name = 'cas'").fetchone()
                 or ("",))[0] or "")
            index = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'index' "
                "AND name = 'idx_communes_nom'").fetchone()
            self.assertTrue(index)
            # champs de validation des cas (v8)
            cols_pre = {r[1] for r in conn.execute(
                "PRAGMA table_info(pre_sources)")}
            cols_src = {r[1] for r in conn.execute(
                "PRAGMA table_info(sources)")}
            self.assertIn("cas_flag_reel", cols_pre)
            self.assertNotIn("flag_cas_reel", cols_pre)
            self.assertIn("cas_flag_reel", cols_src)
            self.assertIn("cas_sma", cols_src)
            self.assertNotIn("flag_cas_reel", cols_src)
            # booléens de validation (v10) : INTEGER 0/1, CHECK
            for table, champ in (
                    ("pre_sources", "cas_flag_reel"),
                    ("sources", "cas_flag_reel"),
                    ("sources", "cas_sma")):
                ty = [r for r in conn.execute(
                    f"PRAGMA table_info({table})") if r[1] == champ]
                self.assertEqual((ty[0][2] or "").upper(), "INTEGER",
                                 f"{table}.{champ}")
            try:
                conn.execute(
                    "INSERT INTO pre_sources (titre, cas_flag_reel) "
                    "VALUES ('essai', 2)")
                self.fail("cas_flag_reel = 2 accepté (CHECK absent)")
            except sqlite3.IntegrityError:
                conn.rollback()
            nb = conn.execute(
                "SELECT COUNT(*) FROM orientations").fetchone()[0]
            self.assertEqual(nb, 17)
        finally:
            conn.close()

    def test_maj_base_migration_v8_v16(self):
        """Base au schéma v8 (grilles cas d'origine, booléens des cas
        en TEXT, sans colonnes d'URL, url_proxy, cas_candidat, table
        extractions, ancien score v1, sources.a_rescaper) migrée en v16 :
        CHECK des grilles
        cas et cas_auteurs élargis avec « (à préciser) », index
        communes(nom), conversion des booléens TEXT en INTEGER 0/1,
        url_origine / url_norm remplies (lien Google gardé), puis
        ménage v15 (score v1, cas_candidat, url_proxy, extractions) et
        renommage v16 (valeur de a_rescaper gardée à travers la
        reconstruction v15)."""
        commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        # schéma sans commentaires avant les DROP COLUMN (voir la
        # fonction : comportement variable selon la version de SQLite)
        retirer_commentaires_schema(
            self.db, ("pre_sources", "sources", "scores"))
        conn = sqlite3.connect(self.db)
        try:
            # downgrade v9 -> v8 : grilles cas sans « (à préciser) »
            conn.executescript("""
                CREATE TABLE cas_v8 (
                  id INTEGER PRIMARY KEY,
                  titre TEXT NOT NULL,
                  description TEXT,
                  date_cas TEXT,
                  structure_ciblee TEXT,
                  structure_ciblee_type TEXT
                      CHECK (structure_ciblee_type IN
                             ('Artiste','Organisateur/ice')),
                  type_entrave TEXT NOT NULL CHECK (type_entrave IN (
                    'Financière et matérielle',
                    'Juridique et réglementaire',
                    'Symbolique et disqualification',
                    'Policière et physique')),
                  motif TEXT NOT NULL CHECK (motif IN (
                    'Contenu ou esthétique de l''œuvre',
                    'Engagement politique',
                    'Contexte géopolitique',
                    'Trouble à l''ordre public / non-respect du CER ou de la neutralité',
                    'Religion','Genre et sexualités',
                    'Origines, racisme',
                    'Contraintes budgétaires ou matérielles')),
                  consequence TEXT NOT NULL CHECK (consequence IN (
                    'Annulation d''événement',
                    'Retrait de subvention ou de rémunération',
                    'Sabotage/trouble de l''événement',
                    'Diffamation et menaces',
                    'Déplacement d''événement (date/lieu)',
                    'Déploiement de système de police renforcé',
                    'Retrait de locaux')),
                  secteur TEXT NOT NULL CHECK (secteur IN (
                    'Musique','Théâtre','Danse','Arts visuels','Cinéma',
                    'Livre','Humour','Arts de la rue','Médias')),
                  niveau_donnees TEXT DEFAULT 'pre_source'
                      CHECK (niveau_donnees IN ('pre_source','source')),
                  date_creation_utc TEXT, date_modification_utc TEXT,
                  date_dernier_affinage_utc TEXT
                );
                INSERT INTO cas_v8 SELECT id, titre, description,
                    date_cas, structure_ciblee, structure_ciblee_type,
                    type_entrave, motif, consequence, secteur,
                    niveau_donnees, date_creation_utc,
                    date_modification_utc, date_dernier_affinage_utc
                  FROM cas;
                DROP TABLE cas;
                ALTER TABLE cas_v8 RENAME TO cas;
                CREATE TABLE cas_auteurs_v8 (
                  id INTEGER PRIMARY KEY,
                  cas_id INTEGER NOT NULL REFERENCES cas(id)
                      ON DELETE CASCADE,
                  nom TEXT,
                  auteur_type TEXT NOT NULL CHECK (auteur_type IN (
                    'Élu-e','Parti politique','Groupuscule/collectif',
                    'Individu isolé-e',
                    'Entreprise ou association tierce','État',
                    'Autorité religieuse')),
                  orientation_id INTEGER REFERENCES orientations(id)
                );
                INSERT INTO cas_auteurs_v8 SELECT id, cas_id, nom,
                    auteur_type, orientation_id FROM cas_auteurs;
                DROP TABLE cas_auteurs;
                ALTER TABLE cas_auteurs_v8 RENAME TO cas_auteurs;
                DROP INDEX IF EXISTS idx_communes_nom;
                DROP INDEX IF EXISTS idx_pre_sources_url_norm;
                DROP INDEX IF EXISTS idx_sources_url_norm;
                ALTER TABLE pre_sources DROP COLUMN url_origine;
                ALTER TABLE pre_sources DROP COLUMN url_norm;
                ALTER TABLE sources DROP COLUMN url_norm;
                DROP TABLE cas_champs_auto;
                DROP TABLE extractions_champs;
                DROP TABLE executions;
                ALTER TABLE scores DROP COLUMN execution_id;
                DROP INDEX idx_pre_sources_statut_detection;
                DROP INDEX idx_sources_statut_detection;
                ALTER TABLE pre_sources DROP COLUMN score_detection;
                ALTER TABLE pre_sources DROP COLUMN statut_detection;
                ALTER TABLE pre_sources DROP COLUMN date_detection_utc;
                ALTER TABLE sources DROP COLUMN score_detection;
                ALTER TABLE sources DROP COLUMN statut_detection;
                ALTER TABLE sources DROP COLUMN date_detection_utc;
                DELETE FROM schema_version
                    WHERE version IN (9, 10, 11, 12, 13, 14, 15, 16);
                -- avant v16 : ancien nom de la colonne et de son index
                ALTER TABLE sources RENAME COLUMN a_rescraper TO a_rescaper;
                DROP INDEX idx_sources_a_rescraper;
                CREATE INDEX idx_sources_a_rescaper ON sources(a_rescaper);
                -- avant v15 : url_proxy, table extractions, score v1
                ALTER TABLE pre_sources ADD COLUMN url_proxy TEXT;
                CREATE TABLE extractions (
                  id INTEGER PRIMARY KEY, cible_type TEXT NOT NULL,
                  cible_id INTEGER NOT NULL, champ TEXT NOT NULL,
                  valeur TEXT NOT NULL, moteur_version TEXT NOT NULL,
                  date_extraction_utc TEXT NOT NULL);
                INSERT INTO scores (cible_type, cible_id, score,
                    moteur_version, date_score_utc)
                    VALUES ('pre_source', 1, 300, 'nlp_scoring v2.4', 'x');
                """)
            # downgrade complémentaire v10 -> v8 : les booléens des
            # cas reviennent à TEXT (une base v8 de l'époque v8-)
            conn.executescript("""
                ALTER TABLE pre_sources DROP COLUMN cas_flag_reel;
                ALTER TABLE pre_sources ADD COLUMN cas_flag_reel TEXT;
                ALTER TABLE pre_sources ADD COLUMN cas_candidat TEXT;
                ALTER TABLE sources DROP COLUMN cas_flag_reel;
                ALTER TABLE sources ADD COLUMN cas_flag_reel TEXT;
                ALTER TABLE sources DROP COLUMN cas_sma;
                ALTER TABLE sources ADD COLUMN cas_sma TEXT;
                ALTER TABLE sources ADD COLUMN cas_candidat TEXT;
                """)
            # des valeurs TEXT à convertir : 'true'/'false'/''
            conn.executescript("""
                INSERT INTO pre_sources (id, titre, cas_flag_reel,
                    cas_candidat) VALUES (1, 'Premier', 'true', 'false');
                INSERT INTO pre_sources (id, titre, cas_flag_reel,
                    cas_candidat) VALUES (2, 'Second', '', '');
                INSERT INTO pre_sources (id, titre, url_page, url_proxy)
                    VALUES (3, 'Avec URL',
                    'http://www.media.example/art/12345678.html?xtor=RSS-1&at_medium=x',
                    'https://news.google.com/rss/articles/CBMiXYZ');
                INSERT INTO pre_sources (id, titre, url_page)
                    VALUES (4, 'Sans proxy',
                    'https://www.media.example/b/?utm_source=rss');
                INSERT INTO sources (id, url, cas_flag_reel, cas_sma,
                    cas_candidat, a_rescaper) VALUES (1, 'https://a.example/a',
                    'true', 'true', 'false', 1);
                """)
            conn.commit()
        finally:
            conn.close()
        rc, sortie = commun.lancer_py("data_ref/maj_base.py",
                                      "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.assertIn("base au schema v16", sortie)
        conn = sqlite3.connect(self.db)
        try:
            # grilles élargies : « (à préciser) » désormais accepté
            conn.execute(
                "INSERT INTO cas (titre, type_entrave, motif, "
                "consequence, secteur, niveau_donnees) VALUES "
                "('Après', '(à préciser)', '(à préciser)', "
                "'(à préciser)', '(à préciser)', 'pre_source')")
            conn.commit()
            self.assertIn(
                "(à préciser)",
                (conn.execute("SELECT sql FROM sqlite_master "
                              "WHERE type = 'table' "
                              "AND name = 'cas'").fetchone()
                 or ("",))[0] or "")
            index = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'index' "
                "AND name = 'idx_communes_nom'").fetchone()
            self.assertTrue(index)
            # booléens convertis (v10) : 'true' -> 1, 'false' -> 0,
            # '' -> NULL ; type INTEGER
            vals = conn.execute(
                "SELECT id, cas_flag_reel "
                "FROM pre_sources WHERE id <= 2 ORDER BY id").fetchall()
            self.assertEqual(vals, [(1, 1), (2, None)])
            # v11 : lien exact du flux conservé (le lien Google s'il
            # existe, sinon url_page), URL nettoyée calculée
            urls = conn.execute(
                "SELECT id, url_origine, url_norm FROM pre_sources "
                "WHERE id IN (3, 4) ORDER BY id").fetchall()
            self.assertEqual(urls, [
                (3, "https://news.google.com/rss/articles/CBMiXYZ",
                 "https://media.example/art/12345678.html"),
                (4, "https://www.media.example/b/?utm_source=rss",
                 "https://media.example/b")])
            self.assertEqual(conn.execute(
                "SELECT url_norm FROM sources WHERE id = 1").fetchone(),
                ("https://a.example/a",))
            # v12 : tables recréées, colonne ajoutée
            tables = {t for (t,) in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'")}
            self.assertTrue({"executions", "extractions_champs",
                             "cas_champs_auto"} <= tables)
            self.assertIn("execution_id", {r[1] for r in conn.execute(
                "PRAGMA table_info(scores)")})
            src = conn.execute(
                "SELECT cas_flag_reel, cas_sma "
                "FROM sources WHERE id = 1").fetchone()
            self.assertEqual(src, (1, 1))
            # v15 : ménage
            self.assertNotIn("extractions", tables)
            self.assertFalse({"cas_candidat", "url_proxy"} & {r[1] for r in
                             conn.execute("PRAGMA table_info(pre_sources)")})
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM scores WHERE moteur_version "
                "NOT LIKE 'score_detection%'").fetchone(), (0,))
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone(),
                             ("ok",))
            # v16 : valeur gardée sous le nouveau nom, index renommé
            self.assertEqual(conn.execute(
                "SELECT a_rescraper FROM sources WHERE id = 1").fetchone(), (1,))
            noms_index = {n for (n,) in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index'")}
            self.assertIn("idx_sources_a_rescraper", noms_index)
            self.assertNotIn("idx_sources_a_rescaper", noms_index)
            for table, champ in (
                    ("pre_sources", "cas_flag_reel"),
                    ("sources", "cas_flag_reel"),
                    ("sources", "cas_sma")):
                ty = [r for r in conn.execute(
                    f"PRAGMA table_info({table})") if r[1] == champ]
                self.assertEqual((ty[0][2] or "").upper(), "INTEGER",
                                 f"{table}.{champ}")
        finally:
            conn.close()
        # idempotence : rejouer ne casse rien
        rc, sortie = commun.lancer_py("data_ref/maj_base.py",
                                      "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.assertIn("base au schema v16", sortie)

    def test_maj_base_v15_vers_v16(self):
        """Base au schéma v15 (colonne a_rescaper) : renommée en
        a_rescraper par ALTER TABLE, valeurs gardées, index renommé ;
        --reperage ne modifie rien ; rejeu sans changement."""
        commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        conn = sqlite3.connect(self.db)
        conn.executescript("""
            ALTER TABLE sources RENAME COLUMN a_rescraper TO a_rescaper;
            DROP INDEX idx_sources_a_rescraper;
            CREATE INDEX idx_sources_a_rescaper ON sources(a_rescaper);
            DELETE FROM schema_version WHERE version = 16;
            INSERT INTO sources (id, url, a_rescaper) VALUES
                (1, 'https://a.example/1', 1), (2, 'https://a.example/2', 0);
            """)
        conn.commit()
        conn.close()
        rc, sortie = commun.lancer_py("data_ref/maj_base.py", "--db", self.db,
                                      "--reperage")
        self.assertEqual(rc, 0, sortie)
        self.assertIn("sources.a_rescaper -> a_rescraper", sortie)
        conn = sqlite3.connect(self.db)
        self.assertIn("a_rescaper", {r[1] for r in conn.execute(
            "PRAGMA table_info(sources)")})
        conn.close()
        rc, sortie = commun.lancer_py("data_ref/maj_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.assertIn("base au schema v16", sortie)
        conn = sqlite3.connect(self.db)
        try:
            self.assertEqual(conn.execute(
                "SELECT id, a_rescraper FROM sources ORDER BY id").fetchall(),
                [(1, 1), (2, 0)])
            noms_index = {n for (n,) in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index'")}
            self.assertIn("idx_sources_a_rescraper", noms_index)
            self.assertNotIn("idx_sources_a_rescaper", noms_index)
        finally:
            conn.close()
        rc, sortie = commun.lancer_py("data_ref/maj_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.assertNotIn("renommé", sortie)

    def _base_v14_avec_validations(self, valeurs):
        """Base ramenée avant v15 (colonne cas_candidat, ancien nom
        a_rescaper), avec des validations saisies hors 0/1 (contrainte
        désactivée le temps de l'insertion, comme dans une base dont la
        colonne n'avait pas de CHECK)."""
        commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        conn = sqlite3.connect(self.db)
        conn.executescript("""
            ALTER TABLE sources RENAME COLUMN a_rescraper TO a_rescaper;
            DROP INDEX idx_sources_a_rescraper;
            CREATE INDEX idx_sources_a_rescaper ON sources(a_rescaper);
            ALTER TABLE sources ADD COLUMN cas_candidat INTEGER;
            ALTER TABLE pre_sources ADD COLUMN cas_candidat INTEGER;
            DELETE FROM schema_version WHERE version IN (15, 16);
            PRAGMA ignore_check_constraints = ON;
            """)
        for i, (flag, sma) in enumerate(valeurs, 1):
            conn.execute("INSERT INTO sources (id, url, cas_flag_reel, cas_sma) "
                         "VALUES (?, ?, ?, ?)", (i, f"https://a.example/{i}", flag, sma))
        conn.commit()
        conn.close()

    def test_migration_v15_validations_saisies_hors_0_1(self):
        """'true', 'non', '' et 1.0 sont ramenés à 1 / 0 / NULL avant la
        reconstruction ; une valeur non reconnue (2) arrête la migration
        avec la ligne à corriger, sans trace d'erreur Python ni table
        temporaire laissée ; une fois corrigée, la migration reprend."""
        self._base_v14_avec_validations(
            [("true", "non"), ("", 1.0), (2, None)])
        rc, sortie = commun.lancer_py("data_ref/maj_base.py", "--db", self.db)
        self.assertEqual(rc, 1, sortie)
        self.assertIn("[REFUS] v15", sortie)
        self.assertIn("sources id 3 : cas_flag_reel = 2", sortie)
        self.assertNotIn("Traceback", sortie)
        conn = sqlite3.connect(self.db)
        try:
            self.assertFalse(conn.execute(
                "SELECT name FROM sqlite_master WHERE name LIKE '%_mig_v15'").fetchall())
            self.assertIn("cas_candidat", {r[1] for r in conn.execute(
                "PRAGMA table_info(sources)")})            # pas encore reconstruite
            conn.execute("UPDATE sources SET cas_flag_reel = 1 WHERE id = 3")
            conn.commit()
        finally:
            conn.close()
        rc, sortie = commun.lancer_py("data_ref/maj_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.assertIn("base au schema v16", sortie)
        conn = sqlite3.connect(self.db)
        try:
            self.assertEqual(conn.execute(
                "SELECT id, cas_flag_reel, cas_sma FROM sources ORDER BY id").fetchall(),
                [(1, 1, 0), (2, None, 1), (3, 1, None)])
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone(), ("ok",))
        finally:
            conn.close()

    def test_migration_v15_reprend_apres_table_temporaire(self):
        """Une table temporaire laissée par un essai interrompu
        (sources_mig_v15) ne bloque pas la reprise."""
        self._base_v14_avec_validations([(1, 0)])
        conn = sqlite3.connect(self.db)
        conn.execute("CREATE TABLE sources_mig_v15 (id INTEGER PRIMARY KEY)")
        conn.commit()
        conn.close()
        rc, sortie = commun.lancer_py("data_ref/maj_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        conn = sqlite3.connect(self.db)
        try:
            self.assertFalse(conn.execute(
                "SELECT name FROM sqlite_master WHERE name LIKE '%_mig_v15'").fetchall())
            self.assertEqual(conn.execute(
                "SELECT cas_flag_reel, cas_sma FROM sources").fetchall(), [(1, 0)])
        finally:
            conn.close()

    def test_refus_ecraser_base_existante(self):
        rc, _ = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0)
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 1)
        self.assertIn("[REFUS]", sortie)

    def test_recommencer_ecrase(self):
        commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        conn = sqlite3.connect(self.db)
        try:
            conn.execute("INSERT INTO orientations (nom) "
                         "VALUES ('essai')")
            conn.commit()
        finally:
            conn.close()
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db,
                                      "--recommencer")
        self.assertEqual(rc, 0, sortie)
        conn = sqlite3.connect(self.db)
        try:
            nb = conn.execute("SELECT COUNT(*) FROM orientations"
                              ).fetchone()[0]
            self.assertEqual(nb, 17)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
