"""Tests fournisseurs/ajouter_fournisseur.py : création d'un média et de
ses flux, relance sans doublon, média retrouvé par domaine ou par nom,
aucun écrasement, flux déjà rattaché à un autre média signalé."""

import os
import sqlite3
import tempfile
import unittest

from tests import commun

FLUX = "https://www.webtheatre.fr/spip.php?page=backend"


class TestAjouterFournisseur(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.addCleanup(self.dossier.cleanup)
        self.db = os.path.join(self.dossier.name, "test.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)

    def _ajouter(self, *options, attendu=0):
        rc, sortie = commun.lancer_py("fournisseurs/ajouter_fournisseur.py",
                                      "--db", self.db, *options)
        self.assertEqual(rc, attendu, sortie)
        return sortie

    def _requete(self, sql, *valeurs):
        conn = sqlite3.connect(self.db)
        try:
            lignes = conn.execute(sql, valeurs).fetchall()
            conn.commit()
            return lignes
        finally:
            conn.close()

    def _medias(self):
        return self._requete("SELECT nom, type, domaine_principal, categorie "
                             "FROM fournisseur_source ORDER BY id")

    def test_creation_domaine_deduit_du_flux(self):
        sortie = self._ajouter("--nom", "WebThéâtre", "--categorie", "National",
                               "--flux", FLUX)
        self.assertIn("WebThéâtre : créé", sortie)
        self.assertEqual(self._medias(), [
            ("WebThéâtre", "Média", "webtheatre.fr", "National")])
        self.assertEqual(self._requete(
            "SELECT m.nom, f.type, f.url, f.actif FROM flux f "
            "JOIN fournisseur_source m ON m.id = f.media_id"),
            [("WebThéâtre", "flux_rss", FLUX, 1)])

    def test_relance_sans_doublon_ni_ecrasement(self):
        self._ajouter("--nom", "WebThéâtre", "--categorie", "National",
                      "--flux", FLUX)
        # même domaine (saisi comme une URL), autre nom, autre catégorie
        sortie = self._ajouter("--nom", "Web Theatre", "--domaine",
                               "https://www.WebTheatre.fr/", "--flux", FLUX)
        self.assertIn("WebThéâtre : déjà présent", sortie)
        self.assertIn(FLUX + " déjà présent", sortie)
        self.assertNotIn("ATTENTION", sortie)
        self.assertEqual(self._medias(), [
            ("WebThéâtre", "Média", "webtheatre.fr", "National")])
        self.assertEqual(self._requete("SELECT COUNT(*) FROM flux"), [(1,)])

    def test_retrouve_par_nom_accentue_et_complete(self):
        self._requete("INSERT INTO fournisseur_source (nom) VALUES (?)",
                      "L'Équipe")
        sortie = self._ajouter("--nom", "l'équipe", "--domaine", "lequipe.fr")
        self.assertIn("L'Équipe : complété", sortie)
        self.assertEqual(self._medias(), [
            ("L'Équipe", "Média", "lequipe.fr", "Autre")])

    def test_flux_d_un_autre_media_signale(self):
        self._ajouter("--nom", "WebThéâtre", "--flux", FLUX)
        sortie = self._ajouter("--nom", "Autre", "--domaine", "autre.fr",
                               "--flux", FLUX)
        self.assertIn("déjà rattaché à « WebThéâtre »", sortie)
        self.assertEqual(self._requete(
            "SELECT m.nom FROM flux f JOIN fournisseur_source m "
            "ON m.id = f.media_id"), [("WebThéâtre",)])

    def test_refus(self):
        sortie = self._ajouter("--nom", "Sans domaine", attendu=1)
        self.assertIn("[REFUS] --nom et --domaine requis", sortie)
        self.assertEqual(self._medias(), [])


if __name__ == "__main__":
    unittest.main()
