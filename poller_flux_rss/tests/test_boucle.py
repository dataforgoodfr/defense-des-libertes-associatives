# -*- coding: utf-8 -*-
"""Tests de la boucle du poller (collecte/boucle.py) et des modes sans
boucle de poller_sqlite.py : un passage avec --once puis arrêt propre
(connexion fermée), arrêt demandé par la touche a, échéance --hours,
touche o (un passage puis arrêt), lecture d'un fichier d'URLs."""

import argparse
import os
import sqlite3
import tempfile
import unittest

from tests import commun
from collecte import boucle as BOUCLE
import poller_sqlite as P


def options(**valeurs):
    base = dict(once=False, immediat=False, mise_en_attente=False,
                hours=None, media=None)
    base.update(valeurs)
    return argparse.Namespace(**base)


class TestBouclePolling(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "b.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.etat = os.path.join(self.dossier.name, "etat.json")
        # passages simulés, sans réseau
        self.passages = []
        self.anciens = (BOUCLE.passage, BOUCLE.attendre_reseau,
                        BOUCLE.surveiller_reseau)
        BOUCLE.passage = lambda conn, etat, scraping_actif=False: \
            self.passages.append(scraping_actif)
        BOUCLE.attendre_reseau = lambda: None
        BOUCLE.surveiller_reseau = lambda arret: None

    def tearDown(self):
        BOUCLE.passage, BOUCLE.attendre_reseau, BOUCLE.surveiller_reseau = \
            self.anciens
        self.dossier.cleanup()

    def boucle(self, **valeurs):
        conn = sqlite3.connect(self.db)
        return BOUCLE.BouclePolling(conn, {}, self.etat, options(**valeurs)), conn

    def test_once_un_passage_puis_fermeture(self):
        b, conn = self.boucle(once=True)
        b.executer()
        self.assertEqual(self.passages, [True])   # --once : avec scraping
        with self.assertRaises(sqlite3.ProgrammingError):
            conn.execute("SELECT 1")               # connexion fermée
        self.assertTrue(b.arret_reseau.is_set())

    def test_touche_a_avant_le_premier_passage(self):
        b, _ = self.boucle(immediat=True)
        b.arret.set()
        b.executer()
        self.assertEqual(self.passages, [])

    def test_raisons_d_arret_apres_un_passage(self):
        b, conn = self.boucle(immediat=True)
        self.assertFalse(b.doit_s_arreter_apres_passage())
        b.passage_unique = True                    # touche o
        self.assertTrue(b.doit_s_arreter_apres_passage())
        b.passage_unique = False
        b.args.hours = 0                           # échéance dépassée
        b.debut -= 10
        self.assertTrue(b.doit_s_arreter_apres_passage())
        b.args.hours = None
        b.fin_boucle_t = b.debut + 3600            # touche h
        self.assertEqual(b.heure_fin(), b.debut + 3600)
        conn.close()

    def test_lire_fichier_urls(self):
        chemin = os.path.join(self.dossier.name, "urls.txt")
        with open(chemin, "w", encoding="utf-8") as f:
            f.write("# commentaire\nhttps://a.example/1\n\n  https://b.example/2  \n")
        self.assertEqual(P.lire_fichier_urls(chemin),
                         ["https://a.example/1", "https://b.example/2"])


if __name__ == "__main__":
    unittest.main()
