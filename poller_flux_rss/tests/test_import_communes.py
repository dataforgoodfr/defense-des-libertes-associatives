# -*- coding: utf-8 -*-
"""Tests data_ref/import_communes.py : import du référentiel INSEE
dans la table communes (détection des colonnes, upsert par code_insee,
refus si table absente)."""

import os
import sqlite3
import tempfile
import unittest

from tests import commun


class TestImportCommunes(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "test.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py",
                                      "--db", self.db)
        self.assertEqual(rc, 0, sortie)

    def tearDown(self):
        self.dossier.cleanup()

    def _ecrire_csv(self, lignes, encodage="utf-8-sig",
                    separateur=";"):
        chemin = os.path.join(self.dossier.name, "communes.csv")
        with open(chemin, "w", encoding=encodage, newline="") as f:
            f.write("\n".join(separateur.join(l) for l in lignes))
        return chemin

    def _lire_table(self):
        conn = sqlite3.connect(self.db)
        try:
            return {(c, n) for c, n in conn.execute(
                "SELECT code_insee, nom FROM communes")}
        finally:
            conn.close()

    def test_import_insertion(self):
        csv1 = self._ecrire_csv([
            ["com", "nccenr"],
            ["38185", "Grenoble"],
            ["05124", "Peyruis"],
            ["2A004", "Ajaccio"],
        ])
        rc, sortie = commun.lancer_py("data_ref/import_communes.py",
                                      "--csv", csv1, "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.assertIn("3 commune(s) insérée(s)", sortie)
        self.assertIn("0 mise(s) à jour", sortie)
        self.assertEqual(self._lire_table(),
                         {("38185", "Grenoble"), ("05124", "Peyruis"),
                          ("2A004", "Ajaccio")})

    def test_import_mise_a_jour(self):
        """Ré-import du même référentiel : upsert, aucune ligne
        dupliquée, nom mis à jour si corrigé."""
        csv1 = self._ecrire_csv([
            ["com", "nccenr"], ["38185", "Grenoble"]])
        rc, _ = commun.lancer_py("data_ref/import_communes.py",
                                 "--csv", csv1, "--db", self.db)
        self.assertEqual(rc, 0)
        conn = sqlite3.connect(self.db)
        try:
            identifiant = conn.execute(
                "SELECT id FROM communes WHERE code_insee = '38185'"
            ).fetchone()[0]
        finally:
            conn.close()
        csv2 = self._ecrire_csv([
            ["com", "nccenr"], ["38185", "Grenoble-sur-Drac"],
            ["75056", "Paris"]])
        rc, sortie = commun.lancer_py("data_ref/import_communes.py",
                                      "--csv", csv2, "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.assertIn("1 commune(s) insérée(s)", sortie)
        self.assertIn("1 mise(s) à jour", sortie)
        conn = sqlite3.connect(self.db)
        try:
            nb = conn.execute(
                "SELECT COUNT(*) FROM communes").fetchone()[0]
            self.assertEqual(nb, 2)
            apres = conn.execute(
                "SELECT nom FROM communes "
                "WHERE code_insee = '38185'").fetchone()[0]
            self.assertEqual(apres, "Grenoble-sur-Drac")
            meme_id = conn.execute(
                "SELECT id FROM communes "
                "WHERE code_insee = '38185'").fetchone()[0]
            self.assertEqual(meme_id, identifiant)
        finally:
            conn.close()

    def test_detection_alias(self):
        """En-têtes INSEE alternatifs (ncc) détectés ; code INSEE
        numérique rembourré sur 5 caractères."""
        csv1 = self._ecrire_csv([
            ["ncc", "code_insee"],
            ["PEYRUIS", "5124"],
        ])
        rc, sortie = commun.lancer_py("data_ref/import_communes.py",
                                      "--csv", csv1, "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.assertIn("[CSV]", sortie)
        conn = sqlite3.connect(self.db)
        try:
            ligne = conn.execute(
                "SELECT code_insee, nom FROM communes").fetchone()
            self.assertEqual(ligne, ("05124", "PEYRUIS"))
        finally:
            conn.close()

    def test_fallback_index(self):
        """En-têtes inconnus : fallback sur les positions (1re
        colonne = code, 2e = nom)."""
        csv1 = self._ecrire_csv([
            ["colonneA", "colonneB"],
            ["97234", "Saint-Joseph"],
        ], separateur=",")
        rc, sortie = commun.lancer_py("data_ref/import_communes.py",
                                      "--csv", csv1, "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.assertIn("1 commune(s) insérée(s)", sortie)
        self.assertEqual(self._lire_table(),
                         {("97234", "Saint-Joseph")})

    def test_refus_table_absente(self):
        csv1 = self._ecrire_csv([["com", "nccenr"],
                                 ["38185", "Grenoble"]])
        conn = sqlite3.connect(self.db)
        conn.execute("DROP TABLE communes")
        conn.commit()
        conn.close()
        rc, sortie = commun.lancer_py("data_ref/import_communes.py",
                                      "--csv", csv1, "--db", self.db)
        self.assertEqual(rc, 1)
        self.assertIn("[REFUS]", sortie)
        self.assertIn("communes", sortie)


if __name__ == "__main__":
    unittest.main()
