"""Tests du rapport communes_a_verifier (rapports/communes.py) :
homonymes, prénoms pris pour un lieu, commune isolée, cas sans doute
absent du fichier."""

import csv
import os
import sqlite3
import tempfile
import unittest

from rapports import communes as C
from tests import commun


class TestAnalyse(unittest.TestCase):

    def test_signaux(self):
        h, s, i = C.analyser([("Saint-Denis", "93066"), ("Saint-Denis", "97411"),
                              ("Marie", "06080")])
        self.assertEqual((h, s, i), (["Saint-Denis"], ["Marie"], []))
        # deux communes de l'Isère, une de Paris : Paris isolée
        _, _, i = C.analyser([("Grenoble", "38185"), ("Échirolles", "38151"),
                              ("Paris", "75056")])
        self.assertEqual(i, ["Paris (75056)"])
        self.assertEqual(C.analyser([("Grenoble", "38185")]), ([], [], []))

    def test_lieu_titre_absent(self):
        communes = [("Saint-Cloud", "92064")]
        self.assertEqual(C.lieu_titre_absent(
            "Entrave financière : Rock en Seine (Londres)", communes), "Londres")
        self.assertEqual(C.lieu_titre_absent(
            "Entrave financière : Rock en Seine (Saint Cloud)", communes), "")
        self.assertEqual(C.lieu_titre_absent("Titre brut d'article", communes), "")


class TestRapport(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "c.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        conn = sqlite3.connect(self.db)
        conn.executemany("INSERT INTO communes (id, code_insee, nom) VALUES (?, ?, ?)",
                         [(1, "02142", "Castres"), (2, "81065", "Castres"),
                          (3, "38185", "Grenoble"), (4, "06080", "Marie")])
        for cid, titre, ids in ((1, "Concert annulé à Castres", (1, 2)),
                                (2, "Décision/interdiction : Expo (Grenoble)", (3,)),
                                (3, "Marie dénonce une censure à Grenoble", (3, 4))):
            conn.execute("INSERT INTO cas (id, titre, type_entrave, motif, consequence, "
                         "secteur, origine) VALUES (?, ?, '(à préciser)', '(à préciser)', "
                         "'(à préciser)', '(à préciser)', 'pre_source')", (cid, titre))
            conn.executemany("INSERT INTO cas_communes VALUES (?, ?)",
                             [(cid, i) for i in ids])
        conn.commit()
        conn.close()

    def tearDown(self):
        self.dossier.cleanup()

    def test_rapport(self):
        sortie_csv = os.path.join(self.dossier.name, "communes.csv")
        rc, sortie = commun.lancer_py("rapports/rapports_validation.py", "--db", self.db,
                                      "--rapport", "communes_a_verifier",
                                      "--sortie", sortie_csv)
        self.assertEqual(rc, 0, sortie)
        with open(sortie_csv, encoding="utf-8-sig", newline="") as f:
            lignes = {lg["cas_id"]: lg for lg in csv.DictReader(f, delimiter=";")}
        self.assertEqual({k for k, lg in lignes.items() if lg["a_verifier"] == "oui"},
                         {"1", "3"})                    # cas 2 sans doute
        self.assertEqual(lignes["2"]["a_verifier"], "non")
        self.assertIn("[OK] 2 + 1", sortie)
        self.assertEqual(lignes["1"]["homonymes"], "Castres")
        self.assertEqual(lignes["3"]["noms_suspects"], "Marie")
        self.assertIn("[COMMUNES] 3 cas sur 3 ont au moins une commune", sortie)
        self.assertIn("homonymes les plus fréquents : Castres (1)", sortie)


if __name__ == "__main__":
    unittest.main()
