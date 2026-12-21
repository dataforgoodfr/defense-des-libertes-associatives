"""Tests de l'accès commun à la base (commun/base.py) : connexion,
reprise sur verrou, outils portables, verrou d'exécution."""

import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from commun import base as BASE


class TestConnexion(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "b.db")

    def tearDown(self):
        self.dossier.cleanup()

    def test_reglages(self):
        """Clés étrangères actives, délai d'attente, mode WAL posé et
        enregistré dans le fichier."""
        conn = BASE.connecter(self.db)
        self.assertEqual(conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        self.assertEqual(conn.execute("PRAGMA busy_timeout").fetchone()[0],
                         BASE.DELAI_VERROU_S * 1000)
        self.assertEqual(conn.execute("PRAGMA journal_mode").fetchone()[0], "wal")
        conn.close()
        autre = sqlite3.connect(self.db)      # sans la fonction commune
        self.assertEqual(autre.execute("PRAGMA journal_mode").fetchone()[0], "wal")
        autre.close()

    def test_lecteur_ne_bloque_pas_l_ecrivain(self):
        """WAL : une transaction de lecture ouverte (DBeaver en mode
        manuel) n'empêche pas une autre connexion de valider."""
        conn = BASE.connecter(self.db)
        conn.execute("CREATE TABLE t (x)")
        conn.commit()
        lecteur = sqlite3.connect(self.db, timeout=0.1)
        lecteur.execute("BEGIN")
        lecteur.execute("SELECT * FROM t").fetchall()
        conn.execute("INSERT INTO t VALUES (1)")
        conn.commit()                          # ne lève pas
        lecteur.rollback()
        lecteur.close()
        conn.close()

    def test_reprise_sur_verrou(self):
        """Base verrouillée par un autre écrivain : travail annulé,
        attente, rejoué ; le verrou se libère pendant l'attente."""
        conn = BASE.connecter(self.db)
        conn.execute("CREATE TABLE t (x)")
        conn.commit()
        conn.close()
        bloquant = sqlite3.connect(self.db)
        bloquant.execute("BEGIN IMMEDIATE")    # tient le verrou d'écriture
        ecrivain = sqlite3.connect(self.db, timeout=0.05)
        essais = []

        def travail():
            essais.append(1)
            ecrivain.execute("INSERT INTO t VALUES (?)", (len(essais),))
            return "fait"

        # l'attente entre deux essais libère le verrou
        with mock.patch.object(BASE.time, "sleep", lambda _s: bloquant.rollback()):
            self.assertEqual(BASE.reessayer_si_verrou(ecrivain, travail, "test"), "fait")
        self.assertEqual(len(essais), 2)
        self.assertEqual(ecrivain.execute("SELECT x FROM t").fetchall(), [(2,)])
        ecrivain.close()
        bloquant.close()

    def test_autre_erreur_non_rejouee(self):
        conn = sqlite3.connect(":memory:")
        with self.assertRaises(sqlite3.OperationalError):
            BASE.reessayer_si_verrou(conn, lambda: conn.execute("SELECT * FROM absente"), "x")
        self.assertFalse(BASE.est_verrou(sqlite3.OperationalError("no such table: t")))
        self.assertTrue(BASE.est_verrou(sqlite3.OperationalError("database is locked")))


class TestOutilsPortables(unittest.TestCase):
    """Structure de la base et expressions de date rassemblées dans
    commun/base.py (seul endroit à adapter pour un autre moteur)."""

    def test_structure(self):
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE t (a, b, c)")
        conn.execute("CREATE INDEX i ON t(a)")
        self.assertEqual(BASE.tables(conn), {"t"})
        self.assertTrue(BASE.table_existe(conn, "t"))
        self.assertFalse(BASE.table_existe(conn, "absente"))
        self.assertEqual(BASE.colonnes(conn, "t"), ["a", "b", "c"])
        self.assertEqual(BASE.colonnes(conn, "absente"), [])
        conn.close()

    def test_expressions_de_date(self):
        conn = sqlite3.connect(":memory:")
        d = "'2026-12-07 10:30:00'"
        self.assertEqual(conn.execute(f"SELECT {BASE.expr_jour(d)}").fetchone()[0], "2026-12-07")
        self.assertEqual(conn.execute(
            f"SELECT {BASE.expr_ecart_jours(d, repr('2026-12-05 10:30:00'))}").fetchone()[0], 2.0)
        conn.close()


class TestVerrouExecution(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "b.db")

    def tearDown(self):
        self.dossier.cleanup()

    def test_un_seul_detenteur(self):
        premier = BASE.VerrouExecution(self.db, "poller")
        second = BASE.VerrouExecution(self.db, "poller")
        self.assertFalse(second.est_tenu())
        self.assertTrue(premier.prendre())
        self.assertTrue(second.est_tenu())
        self.assertFalse(second.prendre())
        self.assertIn(f"pid {os.getpid()}", second.description())
        premier.liberer()
        self.assertFalse(second.est_tenu())
        self.assertTrue(second.prendre())
        second.liberer()


if __name__ == "__main__":
    unittest.main()
