# -*- coding: utf-8 -*-
"""Tests commun/chemins.py : la base par défaut est
<dépôt>/output/libertes_culturelles.db quel que soit le dossier de
lancement ; init_base.py lancé depuis data_ref/ crée la base dans
output/ à la racine, pas dans data_ref/."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from tests import commun

from commun import chemins as CHEMINS


class TestChemins(unittest.TestCase):

    def test_base_par_defaut(self):
        self.assertEqual(CHEMINS.BASE_DEFAUT, os.path.join(
            commun.RACINE, "output", "libertes_culturelles.db"))

    def test_relatif_depuis_la_racine(self):
        self.assertEqual(CHEMINS.chemin_a_creer("output/x.db"),
                         os.path.join(commun.RACINE, "output", "x.db"))
        chemin, _, essais = CHEMINS.resoudre_chemin_base("output/x.db")
        self.assertEqual(essais[0], os.path.join(commun.RACINE, "output", "x.db"))

    def test_absolu_inchange(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "b.db")
            self.assertEqual(CHEMINS.chemin_a_creer(p), p)
            open(p, "w").close()
            self.assertEqual(CHEMINS.resoudre_chemin_base(p), (p, True, [p]))

    def test_init_base_lance_depuis_data_ref(self):
        """Lancé depuis data_ref/, init_base crée la base sous
        <racine>/output (sous-dossier de test, nettoyé ensuite)."""
        relatif = os.path.join("output", "test_chemins_tmp", "b.db")
        attendu = os.path.join(commun.RACINE, relatif)
        try:
            proc = subprocess.run(
                [sys.executable, "-B", "init_base.py", "--db", relatif],
                cwd=os.path.join(commun.RACINE, "data_ref"), env=commun.ENV,
                capture_output=True, text=True, encoding="utf-8", timeout=60)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertTrue(os.path.exists(attendu))
            self.assertFalse(os.path.exists(
                os.path.join(commun.RACINE, "data_ref", relatif)))
        finally:
            shutil.rmtree(os.path.dirname(attendu), ignore_errors=True)
            shutil.rmtree(os.path.join(commun.RACINE, "data_ref", "output"),
                          ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
