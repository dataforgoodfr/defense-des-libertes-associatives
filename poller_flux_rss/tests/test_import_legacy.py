# -*- coding: utf-8 -*-
"""Tests de legacy/import_csv_vers_sqlite.py, script archivé gardé pour
relire d'anciens exports : garde-fou sur les lignes de CSV mal
alignées (URL non http/https : ni média, ni flux, ni pre_source créés)
et import des lignes valides."""

import csv
import importlib.util
import os
import sqlite3
import tempfile
import unittest

from tests import commun


def charger_module():
    chemin = os.path.join(commun.LEGACY,
                          "import_csv_vers_sqlite.py")
    spec = importlib.util.spec_from_file_location(
        "import_csv_vers_sqlite", chemin)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestImportLegacy(unittest.TestCase):

    def setUp(self):
        self.module = charger_module()
        self.dossier = tempfile.TemporaryDirectory()
        entetes = self.module.COL_ARTICLES
        lignes = [
            entetes,
            ["flux RSS", "Media Test", "https://ex.com/rss",
             "2026-11-01 10:00:00", "Titre A", "Contenu A",
             "https://ex.com/a", "", "6", "9", "412",
             "acte; theme", "", ""],
            ["flux RSS", "Media Test", "https://ex.com/rss",
             "2026-11-01 11:00:00", "Titre B", "Contenu B",
             "https://ex.com/b", "", "6", "9", "380",
             "acte", "", ""],
            # ligne mal alignée du CSV v36 : fragments (URL « 82 »)
            ["web article", "complet", "82", "82", "82", "82", "82",
             "", "", "", "", "", "", ""],
        ]
        self.csv = os.path.join(self.dossier.name, "articles.csv")
        with open(self.csv, "w", encoding="utf-8-sig",
                  newline="") as f:
            csv.writer(f, delimiter=";").writerows(lignes)
        self.conn = sqlite3.connect(":memory:")
        self.conn.executescript(self.module.SCHEMA)
        self.conn.execute("PRAGMA foreign_keys = ON")

    def tearDown(self):
        self.conn.close()
        self.dossier.cleanup()

    def test_garde_fou_lignes_illisibles(self):
        imp = self.module.Importateur(self.conn)
        imp.importer_pre_sources(self.csv)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM pre_sources").fetchone()[0], 2)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM medias").fetchone()[0], 1)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM flux").fetchone()[0], 1)
        self.assertEqual(
            imp.rapport.get("lignes_csv_illisibles", 0), 1)


if __name__ == "__main__":
    unittest.main()
