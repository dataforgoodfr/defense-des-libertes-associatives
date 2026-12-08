"""Tests cas_entrave.py : le module modèle de données des cas DFG doit
s'importer et sa démo doit tourner sans erreur (validations,
exports, gabarit)."""

import unittest

from cas.cas_entrave import Auteur, Cas, Source, StructureCiblee
from tests import commun


class TestCasDfg(unittest.TestCase):

    def test_demo(self):
        rc, sortie = commun.lancer_py("cas/cas_entrave.py", "--demo")
        self.assertEqual(rc, 0, sortie)
        self.assertIn("Exemple complet", sortie)
        self.assertIn("Gabarit", sortie)

    def test_classes_importables(self):
        for classe in (Cas, Auteur, Source, StructureCiblee):
            self.assertTrue(callable(classe))


if __name__ == "__main__":
    unittest.main()
