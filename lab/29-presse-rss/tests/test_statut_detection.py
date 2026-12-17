"""Tests de la décision de détection : seuils uniques lus dans la
configuration (config/parametres.toml), colonnes score_detection et
cas_possible mises à jour au scoring, rapport « bilan »."""

import os
import sqlite3
import tempfile
import unittest

from commun import reglages as REGLAGES
from scoring import score_detection as SD
from tests import commun


class TestStatuts(unittest.TestCase):

    def test_decisions(self):
        self.assertEqual(SD.decision("pre_source", 60), "retenir")
        self.assertEqual(SD.decision("pre_source", 59), "écarter")
        self.assertEqual(SD.decision("source", 50), "retenir")
        self.assertEqual(SD.decision("source", 49), "écarter")

    def test_configuration_livree(self):
        self.assertEqual(REGLAGES.valeur("parametres", "detection",
                                         "seuil_pre_source"), 60)
        self.assertEqual(REGLAGES.valeur("parametres", "detection",
                                         "seuil_source"), 50)
        self.assertEqual(REGLAGES.valeur("parametres", "extraction",
                                       "confiances_retenues"), ["H", "M"])

    def test_configuration_invalide(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "x.toml"), "w", encoding="utf-8") as f:
                f.write("mode = \n")
            with self.assertRaises(REGLAGES.ConfigurationInvalide):
                REGLAGES.charger("x", dossier=d)
            with self.assertRaises(REGLAGES.ConfigurationInvalide):
                REGLAGES.charger("absent", dossier=d)


class TestColonnesEtBilan(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "b.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        conn = sqlite3.connect(self.db)
        conn.executescript("""
            INSERT INTO fournisseur_source (id, nom, type, categorie)
                VALUES (1, 'M', 'flux_rss', 'National');
            INSERT INTO flux (id, media_id, type, url)
                VALUES (1, 1, 'flux_rss', 'https://m.example/rss');
            """)
        for i, (titre, flag) in enumerate((
                ("Le maire annule le concert du rappeur sous la pression de "
                 "militants", 1),
                ("Résultats du championnat de football ce week-end", 0)), 1):
            conn.execute("INSERT INTO pre_sources (id, flux_id, media_id, titre, "
                         "url_page, cas_flag_reel, date_import_utc) VALUES "
                         "(?, 1, 1, ?, ?, ?, '2026-11-24 10:00:00')",
                         (i, titre, f"https://m.example/{i}", flag))
        conn.commit()
        conn.close()

    def tearDown(self):
        self.dossier.cleanup()

    def test_scoring_puis_bilan(self):
        rc, sortie = commun.lancer_py("scoring/nlp_scoring.py", "--db", self.db,
                                      "--modele", commun.MODELE_TEST)
        self.assertEqual(rc, 0, sortie)
        conn = sqlite3.connect(self.db)
        lignes = conn.execute(
            "SELECT id, score_detection IS NOT NULL, cas_possible, "
            "date_detection_utc IS NOT NULL FROM pre_sources ORDER BY id").fetchall()
        conn.close()
        self.assertEqual(lignes[0][1:], (1, 1, 1))
        self.assertEqual(lignes[1][2], 0)
        sortie_csv = os.path.join(self.dossier.name, "bilan.csv")
        rc, sortie = commun.lancer_py("rapports/rapports_validation.py", "--db",
                                      self.db, "--rapport", "bilan", "--sortie",
                                      sortie_csv)
        self.assertEqual(rc, 0, sortie)
        self.assertRegex(sortie, r"cas possible +1 ; validées : 1 dont 1 cas "
                                 r"réel\(s\) \(100 %\)")
        self.assertIn("seuils pre_source 60, source 50", sortie)
        self.assertIn("[CAS] 1 cas identifié(s)", sortie)
        self.assertIn("par validation : à valider 1", sortie)
        import csv
        for fichier, periode in ((sortie_csv, "2026-S47"),
                                 (sortie_csv[:-4] + "_jours.csv", "2026-11-24")):
            with open(fichier, encoding="utf-8-sig") as f:
                lignes = {ligne[0]: ligne for ligne in csv.reader(f, delimiter=";")}
            entetes = lignes.pop(("semaine" if periode.startswith("2026-S")
                                  else "jour") + " (publication)")
            ligne = dict(zip(entetes, lignes[periode], strict=True))
            self.assertEqual((ligne["pre_sources reçues"],
                              ligne["pre_sources cas possible"],
                              ligne["pre_sources écartée"]), ("2", "1", "1"))
        self.assertIn("[PÉRIODE] du 2026-11-24 au 2026-11-24", sortie)
        # cas comptés à leur date de création (aujourd'hui), par validation
        with open(sortie_csv[:-4] + "_jours.csv", encoding="utf-8-sig") as f:
            contenu = f.read()
        self.assertIn("cas à valider", contenu.splitlines()[0])


class TestBilanHistorique(unittest.TestCase):
    """Bilan sur un historique irrégulier : poller arrêté plusieurs
    jours, articles rattrapés plus tard."""

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "h.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        conn = sqlite3.connect(self.db)
        conn.executescript("""
            INSERT INTO fournisseur_source (id, nom, type, categorie)
                VALUES (1, 'M', 'flux_rss', 'National');
            INSERT INTO flux (id, media_id, type, url)
                VALUES (1, 1, 'flux_rss', 'https://m.example/rss');
            """)
        # importés les 2, 3 et 9 novembre (poller arrêté du 4 au 8) ;
        # l'article 3, publié le 5, a été rattrapé le 9
        for i, (pub, imp, possible) in enumerate((
                ("2026-11-02 08:00:00", "2026-11-02 09:00:00", 0),
                ("2026-11-03 08:00:00", "2026-11-03 09:00:00", 1),
                ("2026-11-05 08:00:00", "2026-11-09 09:00:00", 1)), 1):
            conn.execute("INSERT INTO pre_sources (id, flux_id, media_id, titre, "
                         "url_page, date_publication_utc, date_import_utc, "
                         "cas_possible) VALUES (?, 1, 1, 't', ?, ?, ?, ?)",
                         (i, f"https://m.example/{i}", pub, imp, possible))
        conn.commit()
        conn.close()

    def tearDown(self):
        self.dossier.cleanup()

    def _bilan(self, *options):
        sortie_csv = os.path.join(self.dossier.name, "bilan.csv")
        rc, sortie = commun.lancer_py("rapports/rapports_validation.py", "--db",
                                      self.db, "--rapport", "bilan", "--sortie",
                                      sortie_csv, *options)
        self.assertEqual(rc, 0, sortie)
        with open(sortie_csv[:-4] + "_jours.csv", encoding="utf-8-sig") as f:
            jours = [ligne.split(";")[:3] for ligne in f.read().splitlines()[1:]]
        return sortie, jours

    def test_nouveaux_medias(self):
        """Médias créés automatiquement, pas
        encore revus : listés avec leurs articles ; un média renommé ou
        catégorisé sort de la liste."""
        conn = sqlite3.connect(self.db)
        conn.executescript("""
            INSERT INTO fournisseur_source (id, nom, type, categorie,
                domaine_principal, date_maj_utc)
                VALUES (2, 'mesinfos.fr', 'Média', 'Autre', 'mesinfos.fr',
                        '2026-11-29 10:00:00'),
                       (3, 'Le Petit Journal', 'Média', 'Régional',
                        'lepetitjournal.net', '2026-11-29 10:00:00');
            UPDATE pre_sources SET media_id = 2 WHERE id IN (2, 3);
            """)
        conn.commit()
        conn.close()
        sortie, _ = self._bilan()
        self.assertIn("[NOUVEAUX MÉDIAS] 1 média(s) créé(s) automatiquement", sortie)
        self.assertRegex(sortie, r"mesinfos\.fr +2 article\(s\), +2 retenu\(s\)")
        with open(os.path.join(self.dossier.name, "bilan_nouveaux_medias.csv"),
                  encoding="utf-8-sig") as f:
            lignes = f.read().splitlines()
        self.assertEqual(len(lignes), 2)
        self.assertTrue(lignes[1].startswith("2;mesinfos.fr;mesinfos.fr;"))

    def test_par_publication_et_jours_sans_polling(self):
        sortie, jours = self._bilan()
        self.assertEqual([j[0] for j in jours],
                         ["2026-11-02", "2026-11-03", "2026-11-05"])
        self.assertIn("jours sans aucun article importé (poller arrêté ?) : 5 "
                      "— 2026-11-04 au 2026-11-08", sortie)

    def test_par_import(self):
        _, jours = self._bilan("--par", "import")
        self.assertEqual([j[0] for j in jours],
                         ["2026-11-02", "2026-11-03", "2026-11-09"])

    def test_periode(self):
        sortie, jours = self._bilan("--depuis", "2026-11-03", "--jusqua", "2026-11-05")
        self.assertEqual([j[0] for j in jours], ["2026-11-03", "2026-11-05"])
        self.assertIn("[pre_sources] 2 ligne(s)", sortie)

    def test_date_invalide(self):
        rc, sortie = commun.lancer_py("rapports/rapports_validation.py", "--db",
                                      self.db, "--rapport", "bilan",
                                      "--depuis", "03/11/2026")
        self.assertEqual(rc, 1)
        self.assertIn("[REFUS]", sortie)


if __name__ == "__main__":
    unittest.main()
