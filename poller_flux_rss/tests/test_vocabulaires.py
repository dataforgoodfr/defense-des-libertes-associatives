# -*- coding: utf-8 -*-
"""Cohérence des vocabulaires de la grille des cas : chaque valeur
canonique de cas/cas_entrave.py doit être acceptée par la contrainte
CHECK correspondante du schéma (data_ref/init_base.py), et
réciproquement aucune valeur hors grille ne doit l'être."""

import os
import sqlite3
import tempfile
import unittest

from tests import commun
from cas import cas_entrave as CAS


class TestVocabulaires(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.dossier = tempfile.TemporaryDirectory()
        cls.db = os.path.join(cls.dossier.name, "v.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py",
                                      "--db", cls.db)
        assert rc == 0, sortie

    @classmethod
    def tearDownClass(cls):
        cls.dossier.cleanup()

    def _accepte(self, colonne, valeur):
        """Insère un cas dont seule `colonne` varie ; True si le
        CHECK l'accepte (transaction annulée dans tous les cas)."""
        champs = {"type_entrave": CAS.A_PRECISER, "motif": CAS.A_PRECISER,
                  "consequence": CAS.A_PRECISER, "secteur": CAS.A_PRECISER}
        champs[colonne] = valeur
        conn = sqlite3.connect(self.db)
        try:
            conn.execute(
                "INSERT INTO cas (titre, type_entrave, motif, consequence,"
                " secteur) VALUES ('t', :type_entrave, :motif, "
                ":consequence, :secteur)", champs)
            return True
        except sqlite3.IntegrityError:
            return False
        finally:
            conn.rollback()
            conn.close()

    def test_grilles_cas(self):
        for colonne, valeurs in (("type_entrave", CAS.ENTRAVES),
                                 ("motif", CAS.MOTIFS),
                                 ("consequence", CAS.CONSEQUENCES),
                                 ("secteur", CAS.SECTEURS)):
            for v in valeurs:
                self.assertTrue(self._accepte(colonne, v),
                                f"{colonne} : {v!r} refusé par le schéma")
            self.assertFalse(self._accepte(colonne, "Valeur hors grille"))

    def test_types_auteur(self):
        conn = sqlite3.connect(self.db)
        try:
            conn.execute("INSERT INTO cas (id, titre, type_entrave, motif,"
                         " consequence, secteur) VALUES (1, 't', ?, ?, ?, ?)",
                         (CAS.A_PRECISER,) * 4)
            for v in CAS.TYPES_AUTEUR:
                try:
                    conn.execute("INSERT INTO cas_auteurs (cas_id, nom, "
                                 "auteur_type) VALUES (1, 'x', ?)", (v,))
                except sqlite3.IntegrityError:
                    self.fail(f"auteur_type {v!r} refusé par le schéma")
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO cas_auteurs (cas_id, nom, "
                             "auteur_type) VALUES (1, 'x', 'Autre')")
        finally:
            conn.rollback()
            conn.close()


if __name__ == "__main__":
    unittest.main()
