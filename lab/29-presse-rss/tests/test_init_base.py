"""Tests data_ref/init_base.py : tables créées et commentées, contraintes,
liens entre tables, référentiel des orientations, refus d'écraser une base
existante ou utilisée par le poller."""

import os
import re
import sqlite3
import tempfile
import unittest

from commun import base as BASE
from data_ref import init_base
from tests import commun

TABLES = {
    "schema_version", "fournisseur_source", "flux", "sources", "pre_sources",
    "communes", "orientations", "scores", "scores_criteres", "executions",
    "extractions_champs", "cas", "cas_auteurs", "cas_communes",
    "cas_doublons", "cas_sources", "cas_champs_auto", "journal_lectures",
    "journal_scrapings"}


class TestSchema(unittest.TestCase):
    """Schéma créé en mémoire, clés étrangères actives."""

    def setUp(self):
        self.conn = BASE.connecter(":memory:")
        self.conn.executescript(init_base.SCHEMA)

    def tearDown(self):
        self.conn.close()

    def _cas(self, **champs):
        valeurs = {"titre": "Essai", "type_entrave": "(à préciser)",
                   "motif": "(à préciser)", "consequence": "(à préciser)",
                   "secteur": "(à préciser)", **champs}
        return self.conn.execute(
            f"INSERT INTO cas ({', '.join(valeurs)}) "
            f"VALUES ({', '.join('?' * len(valeurs))}) RETURNING id",
            tuple(valeurs.values())).fetchone()[0]

    def test_tables(self):
        self.assertEqual(BASE.tables(self.conn), TABLES)

    def test_chaque_table_est_expliquee(self):
        """Un commentaire précède chaque CREATE TABLE du schéma."""
        lignes = init_base.SCHEMA.split("\n")
        for i, ligne in enumerate(lignes):
            m = re.match(r"CREATE TABLE (\w+)", ligne)
            if m:
                self.assertRegex(lignes[i - 1], r"^-- \w", m.group(1))

    def test_valeur_d_attente_acceptee(self):
        """« (à préciser) » accepté dans la grille d'un cas."""
        cas_id = self._cas()
        self.conn.execute("INSERT INTO cas_auteurs (cas_id, nom, auteur_type) "
                          "VALUES (?, 'X', '(à préciser)')", (cas_id,))

    def test_valeurs_hors_grille_refusees(self):
        for champ in ("type_entrave", "motif", "consequence", "secteur"):
            with self.subTest(champ), self.assertRaises(sqlite3.IntegrityError):
                self._cas(**{champ: "autre chose"})

    def test_validations_limitees_a_0_1(self):
        for table, champ in (("pre_sources", "cas_flag_reel"),
                             ("pre_sources", "cas_possible"),
                             ("sources", "cas_flag_reel"),
                             ("sources", "cas_sma"),
                             ("sources", "cas_possible")):
            cle = "url" if table == "sources" else "titre"
            with self.subTest(f"{table}.{champ}"), \
                    self.assertRaises(sqlite3.IntegrityError):
                self.conn.execute(
                    f"INSERT INTO {table} ({cle}, {champ}) VALUES ('x', 2)")
        with self.assertRaises(sqlite3.IntegrityError):
            self._cas(cas_avere=2)

    def test_suppression_page_garde_article_et_cas(self):
        """Page supprimée : l'article et le cas restent, liens vidés."""
        self.conn.execute("INSERT INTO sources (id, url) VALUES (1, 'u')")
        self.conn.execute("INSERT INTO pre_sources (id, source_id) VALUES (1, 1)")
        cas_id = self._cas()
        self.conn.execute("INSERT INTO cas_sources (cas_id, url, source_id, "
                          "pre_source_id) VALUES (?, 'u', 1, 1)", (cas_id,))
        self.conn.execute("DELETE FROM sources")
        self.assertEqual(self.conn.execute(
            "SELECT source_id FROM pre_sources").fetchall(), [(None,)])
        self.conn.execute("DELETE FROM pre_sources")
        self.assertEqual(self.conn.execute(
            "SELECT url, source_id, pre_source_id FROM cas_sources").fetchall(),
            [("u", None, None)])

    def test_suppression_cas_supprime_ses_lignes(self):
        un, deux = self._cas(), self._cas()
        self.conn.execute("INSERT INTO cas_auteurs (cas_id, auteur_type) "
                          "VALUES (?, 'État')", (un,))
        self.conn.execute("INSERT INTO cas_doublons (cas_id_1, cas_id_2, score, "
                          "date_calcul_utc) VALUES (?, ?, 80, '')", (un, deux))
        self.conn.execute("DELETE FROM cas WHERE id = ?", (un,))
        for table in ("cas_auteurs", "cas_doublons"):
            self.assertEqual(self.conn.execute(
                f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0, table)


class TestCommande(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "test.db")

    def tearDown(self):
        self.dossier.cleanup()

    def _lancer(self, *options):
        return commun.lancer_py("data_ref/init_base.py", "--db", self.db, *options)

    def _lire(self, requete):
        conn = sqlite3.connect(self.db)
        try:
            return conn.execute(requete).fetchall()
        finally:
            conn.close()

    def _ajouter_orientation(self):
        conn = sqlite3.connect(self.db)
        conn.execute("INSERT INTO orientations (nom) VALUES ('essai')")
        conn.commit()
        conn.close()

    def test_creation(self):
        rc, sortie = self._lancer()
        self.assertEqual(rc, 0, sortie)
        self.assertEqual(self._lire("SELECT version FROM schema_version"),
                         [(init_base.SCHEMA_CIBLE,)])
        self.assertEqual(self._lire("SELECT COUNT(*) FROM orientations"), [(17,)])

    def test_refus_ecraser_base_existante(self):
        self._lancer()
        self._ajouter_orientation()
        rc, sortie = self._lancer()
        self.assertEqual(rc, 1)
        self.assertIn("[REFUS]", sortie)
        self.assertEqual(self._lire("SELECT COUNT(*) FROM orientations"), [(18,)])

    def test_recommencer_ecrase(self):
        self._lancer()
        self._ajouter_orientation()
        rc, sortie = self._lancer("--recommencer")
        self.assertEqual(rc, 0, sortie)
        self.assertEqual(self._lire("SELECT COUNT(*) FROM orientations"), [(17,)])

    def test_recommencer_refuse_si_poller_lance(self):
        self._lancer()
        self._ajouter_orientation()
        verrou = BASE.VerrouExecution(self.db, "poller")
        self.assertTrue(verrou.prendre())
        try:
            rc, sortie = self._lancer("--recommencer")
        finally:
            verrou.liberer()
        self.assertEqual(rc, 1, sortie)
        self.assertIn("le poller tourne", sortie)
        self.assertEqual(self._lire("SELECT COUNT(*) FROM orientations"), [(18,)])


if __name__ == "__main__":
    unittest.main()
