"""Tests data_ref/import_communes.py : import du référentiel INSEE
dans la table communes (détection des colonnes, upsert par code_insee,
refus si table absente ; fichier du Code officiel géographique :
libellé avec article préféré au nom en majuscules, communes déléguées
et associées écartées, arrondissements gardés, option --types)."""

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
            f.write("\n".join(separateur.join(ligne) for ligne in lignes))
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

    def test_population(self):
        """Liste data.gouv.fr : population importée ; un import sans
        colonne population (COG) ne l'efface pas."""
        csv1 = self._ecrire_csv([
            ["code_insee", "nom_standard", "typecom", "population"],
            ["81065", "Castres", "COM", "41 382"],
            ["02141", "Castres", "COM", "412"],
        ])
        rc, sortie = commun.lancer_py("data_ref/import_communes.py",
                                      "--csv", csv1, "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.assertIn("population=", sortie)
        csv2 = self._ecrire_csv([["COM", "LIBELLE", "TYPECOM"],
                                 ["81065", "Castres", "COM"]])
        rc, sortie = commun.lancer_py("data_ref/import_communes.py",
                                      "--csv", csv2, "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        conn = sqlite3.connect(self.db)
        try:
            self.assertEqual(dict(conn.execute(
                "SELECT code_insee, population FROM communes")),
                {"81065": 41382, "02141": 412})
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

    def test_fichier_cog_insee(self):
        """Fichier v_commune de l'INSEE : LIBELLE (« La Rochelle ») plutôt
        que NCC (« ROCHELLE ») ; la commune déléguée qui porte le code de
        sa commune nouvelle ne l'écrase pas ; COMA écartée, ARM gardé."""
        entete = ["TYPECOM", "COM", "REG", "DEP", "CTCD", "ARR", "TNCC",
                  "NCC", "NCCENR", "LIBELLE", "CAN", "COMPARENT"]
        csv1 = self._ecrire_csv([
            entete,
            ["COM", "17300", "75", "17", "17D", "173", "2", "ROCHELLE",
             "Rochelle", "La Rochelle", "1799", ""],
            ["COM", "01015", "84", "01", "01D", "011", "1", "ARBOYS EN BUGEY",
             "Arboys en Bugey", "Arboys en Bugey", "0108", ""],
            ["COMD", "01015", "", "", "", "", "1", "ARBIGNIEU",
             "Arbignieu", "Arbignieu", "", "01015"],
            ["COMA", "01001", "", "", "", "", "1", "ANCIENNE",
             "Ancienne", "Ancienne", "", "01002"],
            ["ARM", "75101", "11", "75", "75C", "751", "0",
             "PARIS 1ER ARRONDISSEMENT", "Paris 1er Arrondissement",
             "Paris 1er Arrondissement", "", "75056"],
        ], separateur=",")
        rc, sortie = commun.lancer_py("data_ref/import_communes.py",
                                      "--csv", csv1, "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.assertIn("nom=10 (LIBELLE)", sortie)
        self.assertIn("écartées : 1 COMA, 1 COMD", sortie)
        self.assertEqual(self._lire_table(), {
            ("17300", "La Rochelle"), ("01015", "Arboys en Bugey"),
            ("75101", "Paris 1er Arrondissement")})
        # --types COM : arrondissements écartés aussi
        rc, sortie = commun.lancer_py("data_ref/import_communes.py",
                                      "--csv", csv1, "--db", self.db,
                                      "--types", "COM")
        self.assertEqual(rc, 0, sortie)
        self.assertIn("1 ARM", sortie)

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
