# -*- coding: utf-8 -*-
"""Tests commun/journal.py : traces console + fichier mensuel de
l'opération (dossier surchargé par DFG_DOSSIER_JOURNAUX pendant les
tests), progression (lignes [PROGRESSION], fin), durées lisibles ;
un script lancé écrit dans le fichier de son opération."""

import contextlib
import glob
import io
import os
import tempfile
import unittest

from tests import commun

from commun import journal as JOURNAL


class TestJournal(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.ancien = (JOURNAL._OPERATION, JOURNAL.DOSSIER)
        JOURNAL.DOSSIER = self.dossier.name

    def tearDown(self):
        JOURNAL._OPERATION, JOURNAL.DOSSIER = self.ancien
        self.dossier.cleanup()

    def _capturer(self, fonction):
        sortie = io.StringIO()
        with contextlib.redirect_stdout(sortie):
            fonction()
        return sortie.getvalue()

    def test_console_et_fichier(self):
        JOURNAL._OPERATION = "essai"
        sortie = self._capturer(lambda: JOURNAL.log("bonjour"))
        self.assertIn("bonjour", sortie)
        fichiers = glob.glob(os.path.join(self.dossier.name, "essai_*.log"))
        self.assertEqual(len(fichiers), 1)
        with open(fichiers[0], encoding="utf-8") as f:
            self.assertIn("bonjour", f.read())

    def test_sans_operation_console_seule(self):
        JOURNAL._OPERATION = None
        self._capturer(lambda: JOURNAL.log("rien"))
        self.assertEqual(os.listdir(self.dossier.name), [])

    def test_progression(self):
        JOURNAL._OPERATION = None

        def boucle():
            suivi = JOURNAL.Progression("articles", 200, pas_pct=25,
                                        intervalle_s=3600)
            suivi._derniere_trace -= 10          # pas de limite « 1 s »
            for _ in range(200):
                suivi.avancer()
                suivi._derniere_trace -= 10
            suivi.terminer("ok")
        sortie = self._capturer(boucle)
        self.assertIn("[PROGRESSION] articles : 50 / 200 (25 %)", sortie)
        self.assertIn("[PROGRESSION] articles : 150 / 200 (75 %)", sortie)
        self.assertIn("reste ~", sortie)
        self.assertIn("200 / 200 terminé(s) en", sortie)
        self.assertEqual(sortie.count("[PROGRESSION]"), 4)

    def test_separateurs(self):
        JOURNAL._OPERATION = None
        sortie = self._capturer(lambda: (JOURNAL.fin_etape("scraping"),
                                         JOURNAL.fin_etape("passage n°3", niveau=1)))
        self.assertIn("-" * 20 + " fin : scraping " + "-" * 20, sortie)
        self.assertIn("=" * 20 + " FIN : passage n°3 " + "=" * 20, sortie)

    def test_durees_et_nombres(self):
        self.assertEqual(JOURNAL.duree_lisible(12), "12 s")
        self.assertEqual(JOURNAL.duree_lisible(135), "2 min 15 s")
        self.assertEqual(JOURNAL.duree_lisible(4000), "1 h 06 min")
        self.assertEqual(JOURNAL.nombre(10399), "10 399")

    def test_script_ecrit_dans_son_fichier(self):
        with tempfile.TemporaryDirectory() as d:
            rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db",
                                          os.path.join(d, "b.db"))
            self.assertEqual(rc, 0, sortie)
        fichiers = glob.glob(os.path.join(commun.DOSSIER_JOURNAUX,
                                          "migration_*.log"))
        self.assertTrue(fichiers)
        with open(fichiers[0], encoding="utf-8") as f:
            contenu = f.read()
        self.assertIn("[DÉBUT] init_base.py", contenu)
        # séparateur de fin de script, avec sa durée
        self.assertRegex(contenu, r"=+ FIN : init_base\.py \(\d+ s\) =+")


if __name__ == "__main__":
    unittest.main()
