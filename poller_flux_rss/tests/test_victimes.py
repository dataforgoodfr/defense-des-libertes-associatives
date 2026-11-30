# -*- coding: utf-8 -*-
"""Tests scoring/victimes.py : victimes de l'entrave (structure ciblée
du brouillon) — artistes suivis, métiers du champ culturel dans la
zone d'entêtes, lieux, prénoms, départements et sigles écartés."""

import unittest

from tests import commun  # noqa: F401  (chemins des modules)
from scoring import victimes as V


class TestVictimes(unittest.TestCase):

    def test_victime_connue_partout_dans_le_texte(self):
        self.assertEqual(V.extraire_victimes(
            "Le concert annulé. L'artiste Barbara Butch dénonce une censure.",
            "Le concert annulé"), "Barbara Butch")

    def test_metier_victime_dans_les_entetes(self):
        self.assertEqual(V.extraire_victimes(
            "Le rappeur Freeze Corleone déprogrammé à Grenoble"),
            "Freeze Corleone")
        self.assertEqual(V.extraire_victimes(
            "la metteuse en scène Ariane Mnouchkine"), "Ariane Mnouchkine")

    def test_auteur_pas_victime(self):
        # « le maire » désigne un auteur de l'entrave, pas une victime
        self.assertEqual(V.extraire_victimes(
            "Le maire Jean Dupont annule le concert de la DJ Vanessa Paradis"),
            "Vanessa Paradis")

    def test_exclusions(self):
        self.assertEqual(V.extraire_victimes("La chanteuse Lyon annule"), "")
        self.assertEqual(V.extraire_victimes("Le groupe Queen Prétextant"), "")
        self.assertEqual(V.extraire_victimes(
            "Culture : à Castres, la municipalité RN annule la pièce "
            "d'Alexis Michalik en Isère"), "")
        self.assertEqual(V.extraire_victimes(""), "")

    def test_metier_hors_entetes_ignore(self):
        texte = ("Annulation du concert. " + "x " * 200
                 + "Le rappeur Inconnu Total était programmé.")
        self.assertEqual(V.extraire_victimes(texte, "Annulation du concert."), "")


if __name__ == "__main__":
    unittest.main()
