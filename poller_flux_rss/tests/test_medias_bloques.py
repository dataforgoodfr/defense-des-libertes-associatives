# -*- coding: utf-8 -*-
"""Tests de la boucle de rétroaction sur les médias qui bloquent le
scraping : marquage automatique au-delà du taux
d'échec, valeur saisie à la main intouchée, pages reportées sauf
l'essai du jour, déblocage après un essai réussi, rapport bilan."""

import os
import sqlite3
import tempfile
import unittest

from tests import commun
from collecte import blocages as BLOCAGES
from collecte import journaux as JOURNAUX

CFG = {"activer": True, "fenetre_tentatives": 20, "min_tentatives": 10,
       "taux_echec_min": 0.8, "essais_par_jour": 1}


class TestMediasBloques(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "m.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.conn = sqlite3.connect(self.db)
        self.conn.executescript("""
            INSERT INTO fournisseur_source (id, nom, type, categorie,
                blocage_anti_bot) VALUES
                (1, 'Bloquant', 'flux_rss', 'National', NULL),
                (2, 'Normal', 'flux_rss', 'National', NULL),
                (3, 'Manuel', 'flux_rss', 'National', 'Cloudflare (relevé à la main)');
            """)
        for media_id, echecs, succes in ((1, 12, 0), (2, 2, 10), (3, 12, 0)):
            for i in range(echecs + succes):
                self.conn.execute(
                    "INSERT INTO journal_scrapings (url, media_id, "
                    "date_tentative_utc, statut, diagnostic) VALUES "
                    "(?, ?, '2026-11-20 10:00:00', ?, ?)",
                    (f"https://m{media_id}.example/{i}", media_id,
                     "échec" if i < echecs else "succès",
                     "HTTP Error 403: Forbidden" if i < echecs else None))
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        self.dossier.cleanup()

    def _blocage(self, media_id):
        return self.conn.execute("SELECT blocage_anti_bot FROM fournisseur_source "
                                 "WHERE id = ?", (media_id,)).fetchone()[0]

    def test_marquage_automatique(self):
        bloques = BLOCAGES.evaluer_blocages(self.conn, CFG)
        self.assertEqual(bloques, {1: "Bloquant"})
        self.assertTrue(self._blocage(1).startswith("auto : 12/12 échecs (HTTP 403)"))
        self.assertIsNone(self._blocage(2))
        # valeur saisie à la main : intouchée, et ne bloque rien
        self.assertEqual(self._blocage(3), "Cloudflare (relevé à la main)")

    def test_pages_reportees_sauf_essai_du_jour(self):
        bloques = BLOCAGES.evaluer_blocages(self.conn, CFG)
        cibles = [(1, "https://m1.example/a", 1, "Bloquant"),
                  (2, "https://m2.example/a", 2, "Normal"),
                  (3, "https://m1.example/b", 1, "Bloquant"),
                  (4, "https://m1.example/c", 1, "Bloquant")]
        gardees, reportees = BLOCAGES.filtrer_medias_bloques(self.conn, cibles, bloques, 1)
        self.assertEqual([c[0] for c in gardees], [1, 2])     # 1 essai + Normal
        self.assertEqual(reportees, {"Bloquant": 2})
        # essai du jour déjà fait : plus rien pour ce média aujourd'hui
        JOURNAUX.journaliser_tentative_scrape(self.conn, "https://m1.example/a",
                                       media_id=1, statut="échec")
        gardees, reportees = BLOCAGES.filtrer_medias_bloques(self.conn, cibles, bloques, 1)
        self.assertEqual([c[0] for c in gardees], [2])
        self.assertEqual(reportees, {"Bloquant": 3})

    def test_deblocage_apres_essai_reussi(self):
        BLOCAGES.evaluer_blocages(self.conn, CFG)
        JOURNAUX.journaliser_tentative_scrape(self.conn, "https://m1.example/z",
                                       media_id=1, statut="succès")
        self.assertEqual(BLOCAGES.evaluer_blocages(self.conn, CFG), {})
        self.assertIsNone(self._blocage(1))

    def test_desactivable(self):
        self.assertEqual(BLOCAGES.evaluer_blocages(self.conn, dict(CFG, activer=False)), {})
        self.assertIsNone(self._blocage(1))

    def test_bilan(self):
        BLOCAGES.evaluer_blocages(self.conn, CFG)
        self.conn.execute("INSERT INTO flux (id, media_id, type, url) "
                          "VALUES (1, 1, 'flux_rss', 'https://m1.example/rss')")
        self.conn.execute("INSERT INTO pre_sources (flux_id, media_id, titre, url_page, "
                          "statut_detection) VALUES (1, 1, 't', 'https://m1.example/p', "
                          "'à revoir')")
        self.conn.commit()
        rc, sortie = commun.lancer_py("rapports/rapports_validation.py", "--db",
                                      self.db, "--rapport", "bilan", "--sortie",
                                      os.path.join(self.dossier.name, "b.csv"))
        self.assertEqual(rc, 0, sortie)
        self.assertIn("[MÉDIAS BLOQUÉS] 2 média(s)", sortie)
        self.assertRegex(sortie, r"Bloquant : auto : 12/12 échecs \(HTTP 403\) "
                                 r"depuis le .* ; 1 page\(s\) non scrapée\(s\)")


if __name__ == "__main__":
    unittest.main()
