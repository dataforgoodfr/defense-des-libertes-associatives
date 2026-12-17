"""Tests de l'accès commun à la base (commun/base.py), de la sauvegarde
(data_ref/sauvegarder_base.py) et des verrous d'exécution (poller,
maj_base)."""

import os
import sqlite3
import tempfile
import unittest
from datetime import date
from unittest import mock

from commun import base as BASE
from data_ref import sauvegarder_base as S
from tests import commun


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
        self.assertEqual(conn.execute(f"SELECT {BASE.expr_mois(d)}").fetchone()[0], "2026-12")
        self.assertEqual(conn.execute(f"SELECT {BASE.expr_semaine(d)}").fetchone()[0], "2026-49")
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

    def _base(self):
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)

    def test_poller_refuse_si_deja_lance(self):
        self._base()
        verrou = BASE.VerrouExecution(self.db, "poller")
        self.assertTrue(verrou.prendre())
        try:
            rc, sortie = commun.lancer_py("polling/poller.py", "--db", self.db,
                                          "--scrape-en-attente", "--limite", "0")
        finally:
            verrou.liberer()
        self.assertEqual(rc, 1, sortie)
        self.assertIn("un poller tourne déjà", sortie)

    def test_migration_refusee_si_poller_lance_puis_copie_avant(self):
        """maj_base : refus si le poller tient le verrou ; sinon copie
        « _avant-v19 » de la base avant de migrer."""
        self._base()
        conn = sqlite3.connect(self.db)
        conn.execute("DELETE FROM schema_version WHERE version = 19")
        conn.commit()
        conn.close()
        verrou = BASE.VerrouExecution(self.db, "poller")
        self.assertTrue(verrou.prendre())
        try:
            rc, sortie = commun.lancer_py("data_ref/maj_base.py", "--db", self.db)
        finally:
            verrou.liberer()
        self.assertEqual(rc, 1, sortie)
        self.assertIn("le poller tourne sur cette base", sortie)
        rc, sortie = commun.lancer_py("data_ref/maj_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        copies = os.listdir(os.path.join(self.dossier.name, "sauvegardes"))
        self.assertEqual(len(copies), 1)
        self.assertRegex(copies[0], r"^b_\d{4}-\d\d-\d\d_\d{6}_avant-v19\.db$")


class TestSauvegarde(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "b.db")
        conn = BASE.connecter(self.db)
        conn.execute("CREATE TABLE t (x)")
        conn.execute("INSERT INTO t VALUES (42)")
        conn.commit()
        self.conn = conn                     # reste ouverte : base en usage

    def tearDown(self):
        self.conn.close()
        self.dossier.cleanup()

    def test_copie_controlee_fichier_unique(self):
        self.assertTrue(S.sauvegarde_due(self.db))
        cible = S.sauvegarder(self.db, log=lambda *a, **k: None)
        self.assertTrue(os.path.exists(cible))
        self.assertFalse(os.path.exists(cible + "-wal"))
        copie = sqlite3.connect(cible)
        self.assertEqual(copie.execute("PRAGMA journal_mode").fetchone()[0], "delete")
        self.assertEqual(copie.execute("SELECT x FROM t").fetchall(), [(42,)])
        copie.close()
        self.assertFalse(S.sauvegarde_due(self.db))
        self.assertEqual(len(S.copies(self.db, S.dossier_par_defaut(self.db))), 1)

    def test_donnee_hors_contrainte_copie_gardee(self):
        self.conn.execute("CREATE TABLE c (v INTEGER CHECK (v IN (0, 1)))")
        self.conn.execute("PRAGMA ignore_check_constraints = ON")
        self.conn.execute("INSERT INTO c VALUES (5)")
        self.conn.commit()
        messages = []
        cible = S.sauvegarder(self.db, log=lambda m, **k: messages.append(m))
        self.assertTrue(cible and os.path.exists(cible))
        self.assertTrue(any("hors contrainte" in m for m in messages))

    def test_liens_casses_signales(self):
        """Un lien cassé (écrit sans contrôle des clés étrangères, comme
        par un autre programme) est signalé ; la copie est gardée."""
        self.conn.execute("CREATE TABLE parent (id INTEGER PRIMARY KEY)")
        self.conn.execute("CREATE TABLE enfant (id INTEGER PRIMARY KEY, "
                          "parent_id INTEGER REFERENCES parent(id))")
        self.conn.commit()
        autre = sqlite3.connect(self.db)            # clés étrangères non actives
        autre.execute("INSERT INTO enfant (parent_id) VALUES (99)")
        autre.commit()
        autre.close()
        messages = []
        cible = S.sauvegarder(self.db, log=lambda m, **k: messages.append(m))
        self.assertTrue(cible and os.path.exists(cible))
        self.assertTrue(any("liens cassés" in m and "enfant -> parent : 1" in m
                            for m in messages), messages)

    def test_rotation(self):
        """7 derniers jours (dernière copie du jour), puis une par
        semaine sur 4 semaines ; copies d'avant migration gardées."""
        liste = []
        for jour in range(60, 0, -1):          # 60 jours, 2 copies par jour
            d = date.fromordinal(date(2026, 12, 6).toordinal() - 60 + jour)
            for heure in ("080000", "200000"):
                liste.append((f"{d}_{heure}", d, f"{d}_{heure}", False))
        liste.append(("avant", date(2026, 9, 1), "2026-09-01_000000", True))
        liste.sort(key=lambda c: c[2], reverse=True)
        aujourd_hui = liste[0][1]
        supprimees = set(S.a_supprimer(liste, 7, 4, retention_max_jours=60,
                                       aujourd_hui=aujourd_hui))
        gardees = [c for c in liste if c[0] not in supprimees]
        self.assertIn("avant", [c[0] for c in gardees])
        quotidiennes = [c for c in gardees if not c[3]][:7]
        self.assertEqual(len({c[1] for c in quotidiennes}), 7)
        self.assertTrue(all(c[2].endswith("200000") for c in quotidiennes))
        self.assertEqual(len(gardees), 7 + 4 + 1)
        # plafond par défaut (7 jours) : plus de copie hebdomadaire ;
        # la copie d'avant migration reste
        supprimees = set(S.a_supprimer(liste, 7, 4, aujourd_hui=aujourd_hui))
        gardees = [c for c in liste if c[0] not in supprimees]
        self.assertEqual(len(gardees), 7 + 1)
        self.assertIn("avant", [c[0] for c in gardees])
        self.assertTrue(all(c[3] or (aujourd_hui - c[1]).days < 7 for c in gardees))


if __name__ == "__main__":
    unittest.main()
