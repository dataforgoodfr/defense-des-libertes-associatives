"""Tests commun/chemins.py : la base par défaut est
lab/data/libertes_culturelles.db quel que soit le dossier de
lancement ; un chemin relatif part du dossier du travail, un chemin
absolu est gardé tel quel."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from commun import chemins as CHEMINS
from tests import commun


class TestChemins(unittest.TestCase):

    def test_base_par_defaut(self):
        self.assertEqual(CHEMINS.BASE_DEFAUT, os.path.join(
            os.path.dirname(commun.RACINE), "data", "libertes_culturelles.db"))

    def test_absente_non_remplacee(self):
        """Base demandée absente : signalée comme absente, jamais
        remplacée par une autre."""
        with tempfile.TemporaryDirectory() as d:
            autre = os.path.join(d, "autre.db")
            chemin, existe, _ = CHEMINS.resoudre_chemin_base(autre)
            self.assertEqual((chemin, existe), (autre, False))

    def test_relatif_depuis_la_racine(self):
        # chemins normalisés : sous Windows, « output/x.db » garde son « / »
        attendu = os.path.join(commun.RACINE, "output", "x.db")
        self.assertEqual(os.path.normpath(CHEMINS.chemin_a_creer("output/x.db")),
                         attendu)
        _chemin, _, essais = CHEMINS.resoudre_chemin_base("output/x.db")
        self.assertEqual(os.path.normpath(essais[0]), attendu)

    def test_absolu_inchange(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "b.db")
            self.assertEqual(CHEMINS.chemin_a_creer(p), p)
            open(p, "w").close()
            self.assertEqual(CHEMINS.resoudre_chemin_base(p), (p, True, [p]))

    def test_init_base_lance_depuis_data_ref(self):
        """Lancé depuis src/data_ref/, init_base crée la base sous
        <dossier du travail>/output (sous-dossier de test, nettoyé
        ensuite)."""
        relatif = os.path.join("output", "test_chemins_tmp", "b.db")
        attendu = os.path.join(commun.RACINE, relatif)
        try:
            proc = subprocess.run(
                [sys.executable, "-B", "init_base.py", "--db", relatif],
                cwd=os.path.join(commun.SRC, "data_ref"), env=commun.ENV,
                capture_output=True, text=True, encoding="utf-8", timeout=60)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertTrue(os.path.exists(attendu))
            self.assertFalse(os.path.exists(
                os.path.join(commun.SRC, "data_ref", relatif)))
        finally:
            shutil.rmtree(os.path.dirname(attendu), ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
