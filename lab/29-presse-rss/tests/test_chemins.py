"""Tests commun/chemins.py : la base par défaut est
<dépôt>/data/libertes_culturelles.db quel que soit le dossier de
lancement ; une base restée à l'ancien emplacement (output/) est encore
trouvée, avec un avertissement ; init_base.py lancé depuis data_ref/
crée une base relative depuis la racine, pas dans data_ref/."""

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

    def test_ancien_emplacement_en_secours(self):
        """Base absente de data/ mais présente à un ancien emplacement
        (data/ à la racine du dépôt, output/) : la plus récente est
        utilisée (avertissement sur la sortie d'erreur) ; un autre
        chemin demandé explicitement n'est jamais remplacé."""
        defaut, anciennes = CHEMINS.BASE_DEFAUT, CHEMINS.ANCIENNES_BASES
        with tempfile.TemporaryDirectory() as d:
            try:
                CHEMINS.BASE_DEFAUT = os.path.join(d, "lab", "data", "b.db")
                CHEMINS.ANCIENNES_BASES = (os.path.join(d, "data", "b.db"),
                                           os.path.join(d, "output", "b.db"))
                for ancienne in CHEMINS.ANCIENNES_BASES:
                    os.makedirs(os.path.dirname(ancienne))
                    open(ancienne, "w").close()
                chemin, existe, _ = CHEMINS.resoudre_chemin_base(None)
                self.assertEqual((chemin, existe),
                                 (CHEMINS.ANCIENNES_BASES[0], True))
                os.remove(CHEMINS.ANCIENNES_BASES[0])
                chemin, existe, _ = CHEMINS.resoudre_chemin_base(None)
                self.assertEqual(chemin, CHEMINS.ANCIENNES_BASES[1])
                autre = os.path.join(d, "autre.db")
                chemin, existe, _ = CHEMINS.resoudre_chemin_base(autre)
                self.assertEqual((chemin, existe), (autre, False))
            finally:
                CHEMINS.BASE_DEFAUT, CHEMINS.ANCIENNES_BASES = defaut, anciennes

    def test_relatif_depuis_la_racine(self):
        self.assertEqual(CHEMINS.chemin_a_creer("output/x.db"),
                         os.path.join(commun.RACINE, "output", "x.db"))
        _chemin, _, essais = CHEMINS.resoudre_chemin_base("output/x.db")
        self.assertEqual(essais[0], os.path.join(commun.RACINE, "output", "x.db"))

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
            shutil.rmtree(os.path.join(commun.SRC, "data_ref", "output"),
                          ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
