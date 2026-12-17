"""Tests nettoyage/importer_avis.py : simulation sans écriture,
application, validation existante conservée (ou remplacée avec
--ecraser), doublons du fichier, avis contradictoires, articles
introuvables, lignes « à confirmer » écartées ; fichier export_cas :
cas_flag_reel des pre_sources et sources, cas_sma, contrôle du titre,
article cité par plusieurs cas."""

import csv
import os
import sqlite3
import tempfile
import unittest

from tests import commun

ENTETE = ["priorite", "raison", "table_a_valider", "id", "score", "statut",
          "media", "titre", "url", "résumé du flux",
          "texte de la page (début)", "avis (1 = cas, 0 = pas un cas)",
          "justification"]


def ligne(table, ident, avis, justification=""):
    """Ligne du fichier de relecture (colonnes non lues laissées vides)."""
    return ["1", "", table, str(ident), "", "", "", "", "", "", "",
            avis, justification]


class TestImporterAvis(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "test.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py",
                                      "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        conn = sqlite3.connect(self.db)
        # sources 1 à 4 : 1 et 2 non validées, 3 validée à 0, 4 validée à 1
        for i, flag in ((1, None), (2, None), (3, 0), (4, 1)):
            conn.execute("INSERT INTO sources (id, url, cas_flag_reel) "
                         "VALUES (?, ?, ?)", (i, f"https://s/{i}", flag))
        for i in (10, 11):
            conn.execute("INSERT INTO pre_sources (id, url_page) "
                         "VALUES (?, ?)", (i, f"https://p/{i}"))
        conn.commit()
        conn.close()
        self.fichier = os.path.join(self.dossier.name, "avis.csv")
        with open(self.fichier, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(ENTETE)
            w.writerow(ligne("sources", 1, "1"))
            w.writerow(ligne("sources", 1, "1"))        # doublon cohérent
            w.writerow(ligne("sources", 2, "0", "Motif flou. À confirmer."))
            w.writerow(ligne("sources", 3, "1"))        # déjà validé à 0
            w.writerow(ligne("sources", 4, "1"))        # déjà à 1
            w.writerow(ligne("sources", 99, "1"))       # introuvable
            w.writerow(ligne("pre_sources", 10, "1"))
            w.writerow(ligne("pre_sources", 10, "0"))   # contradictoire
            w.writerow(ligne("pre_sources", 11, "0"))
            w.writerow(ligne("pre_sources", 11, ""))    # sans avis

    def tearDown(self):
        self.dossier.cleanup()

    def flags(self):
        conn = sqlite3.connect(self.db)
        res = dict(conn.execute("SELECT 's' || id, cas_flag_reel FROM sources "
                                "UNION ALL SELECT 'p' || id, cas_flag_reel "
                                "FROM pre_sources").fetchall())
        conn.close()
        return res

    def lancer(self, *options):
        return commun.lancer_py("nettoyage/importer_avis.py", self.fichier,
                                "--db", self.db, *options)

    def test_simulation_n_ecrit_rien(self):
        avant = self.flags()
        rc, sortie = self.lancer()
        self.assertEqual(rc, 0, sortie)
        self.assertEqual(self.flags(), avant)
        self.assertIn("[SIMULATION] 3 validation(s) seraient écrites", sortie)
        self.assertIn("[INTROUVABLE] sources 99", sortie)
        self.assertIn("[DIFFÉRENT] sources 3 cas_flag_reel : base 0, fichier 1",
                      sortie)
        self.assertIn("[ANOMALIE] pre_sources 10", sortie)

    def test_application(self):
        rc, sortie = self.lancer("--appliquer")
        self.assertEqual(rc, 0, sortie)
        f = self.flags()
        self.assertEqual((f["s1"], f["s2"], f["s3"], f["s4"]), (1, 0, 0, 1))
        self.assertIsNone(f["p10"])           # avis contradictoires
        self.assertEqual(f["p11"], 0)
        self.assertIn("[ÉCRIT] 3 validation(s) écrite(s) (pre_sources."
                      "cas_flag_reel : 1, sources.cas_flag_reel : 2)", sortie)

    def test_ecraser_et_sans_a_confirmer(self):
        rc, sortie = self.lancer("--appliquer", "--ecraser",
                                 "--sans-a-confirmer")
        self.assertEqual(rc, 0, sortie)
        f = self.flags()
        self.assertIsNone(f["s2"])            # « à confirmer » écarté
        self.assertEqual(f["s3"], 1)          # remplacé avec --ecraser
        self.assertIn("à confirmer écarté", sortie)


class TestImporterExportCas(unittest.TestCase):
    """Validations reportées depuis un export_cas d'une autre base."""

    ENTETE = ("cas_id", "titre_article", "pre_source_id", "source_id",
              "cas_flag_reel_pre_source", "cas_flag_reel_source", "cas_sma")

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "test.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        conn = sqlite3.connect(self.db)
        conn.execute("INSERT INTO sources (id, url, titre) VALUES "
                     "(5, 'https://s/5', 'Concert annulé à Orange')")
        conn.execute("INSERT INTO pre_sources (id, url_page, titre, source_id) "
                     "VALUES (20, 'https://p/20', 'Concert annulé', 5)")
        conn.execute("INSERT INTO pre_sources (id, url_page, titre) VALUES "
                     "(21, 'https://p/21', 'Autre article sans rapport')")
        conn.commit()
        conn.close()
        self.fichier = os.path.join(self.dossier.name, "export_article.csv")
        with open(self.fichier, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(self.ENTETE)
            # titre de la source (export : source d'abord) : contrôle OK
            w.writerow(["1", "Concert  annulé à ORANGE", "20", "5", "1", "1", "1"])
            w.writerow(["2", "Concert annulé à Orange", "20", "5", "1", "", ""])
            # identifiant repris par un autre article : non modifié
            w.writerow(["3", "Exposition décrochée", "21", "", "0", "", ""])
            # article absent de la base restaurée
            w.writerow(["4", "Page récente", "", "99", "", "1", ""])

    def tearDown(self):
        self.dossier.cleanup()

    def test_report(self):
        rc, sortie = commun.lancer_py("nettoyage/importer_avis.py", self.fichier,
                                      "--db", self.db, "--appliquer")
        self.assertEqual(rc, 0, sortie)
        conn = sqlite3.connect(self.db)
        self.assertEqual(conn.execute(
            "SELECT cas_flag_reel, cas_sma FROM sources WHERE id = 5").fetchone(),
            (1, 1))
        self.assertEqual(dict(conn.execute(
            "SELECT id, cas_flag_reel FROM pre_sources").fetchall()),
            {20: 1, 21: None})
        conn.close()
        self.assertIn("[TITRE DIFFÉRENT] pre_sources 21", sortie)
        self.assertIn("[INTROUVABLE] sources 99", sortie)
        self.assertIn("[ÉCRIT] 3 validation(s) écrite(s) (pre_sources."
                      "cas_flag_reel : 1, sources.cas_flag_reel : 1, "
                      "sources.cas_sma : 1)", sortie)


    def test_export_une_ligne_par_cas(self):
        """Export d'une ligne par cas : valeurs d'articles séparées par
        « | » ; contrôle du titre dans la cellule qui réunit les titres ;
        ligne aux colonnes de longueurs différentes écartée."""
        conn = sqlite3.connect(self.db)
        conn.execute("INSERT INTO sources (id, url, titre) VALUES "
                     "(6, 'https://s/6', 'Exposition | décrochée')")
        conn.commit()
        conn.close()
        entete = (*self.ENTETE, "nb_articles")
        with open(self.fichier, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(entete)
            # cas à deux articles : pre_source 20 (source 5) et source 6,
            # titre de la source 6 contenant lui-même « | »
            w.writerow(["1", "Concert annulé à Orange | Exposition | décrochée",
                        "20 | ", "5 | 6", "1 | ", "1 | 0", " | 1", "2"])
            # colonnes de longueurs différentes : écartée
            w.writerow(["2", "x", "21 | 22", "", "0 | 1", "", "", "2"])
        rc, sortie = commun.lancer_py("nettoyage/importer_avis.py", self.fichier,
                                      "--db", self.db, "--appliquer")
        self.assertEqual(rc, 0, sortie)
        conn = sqlite3.connect(self.db)
        self.assertEqual({i: (f, s) for i, f, s in conn.execute(
            "SELECT id, cas_flag_reel, cas_sma FROM sources ORDER BY id")},
            {5: (1, None), 6: (0, 1)})
        self.assertEqual(conn.execute(
            "SELECT cas_flag_reel FROM pre_sources WHERE id = 20").fetchone(), (1,))
        conn.close()
        self.assertIn("ligne mal formée", sortie)
        self.assertNotIn("TITRE DIFFÉRENT", sortie)


if __name__ == "__main__":
    unittest.main()
