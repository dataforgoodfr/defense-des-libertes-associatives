# -*- coding: utf-8 -*-
"""Tests du rapport « revue_cas » (rapports_validation) : cas
identifiés sur une période récente croisés avec la validation humaine,
cas avérés manqués et leur raison, cas saisis à la main retrouvés (ou
non) parmi les articles collectés, articles récents / anciens."""

import csv
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta

from tests import commun

A_PRECISER = "'(à préciser)', '(à préciser)', '(à préciser)', '(à préciser)'"


class TestRevueCas(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "r.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        recent = (datetime.now() - timedelta(days=3)).strftime("%Y-%m-%d 10:00:00")
        ancien = (datetime.now() - timedelta(days=60)).strftime("%Y-%m-%d 10:00:00")
        conn = sqlite3.connect(self.db)
        conn.executescript("""
            INSERT INTO fournisseur_source (id, nom, type, categorie)
                VALUES (1, 'M', 'flux_rss', 'National');
            INSERT INTO flux (id, media_id, type, url)
                VALUES (1, 1, 'flux_rss', 'https://media.example/rss');
            INSERT INTO sources (id, url, url_norm, media_id, titre,
                date_scraping_utc, score_detection, statut_detection, cas_sma)
                VALUES (10, 'https://media.example/a8', 'https://media.example/a8', 1,
                        'Page huit', '%s', 40, 'à revoir', 1);
        """ % recent)
        # (id, score, statut, cas_flag_reel, date d'import)
        for pid, score, statut, flag, date in (
                (1, 95, "cas probable", None, recent),
                (2, 90, "cas probable", 0, recent),
                (3, 88, "cas probable", None, recent),
                (4, 3, "écartée", 1, recent),
                (5, 92, "écartée", 1, recent),
                (6, 2, "écartée", 0, recent),
                (7, 97, "cas probable", None, ancien),
                (8, 30, "à revoir", None, recent)):
            conn.execute(
                "INSERT INTO pre_sources (id, flux_id, media_id, titre, url_page, "
                "url_norm, score_detection, statut_detection, cas_flag_reel, "
                "date_import_utc, source_id) VALUES (?, 1, 1, ?, ?, ?, ?, ?, ?, ?, ?)",
                (pid, f"Article {pid}", f"https://media.example/a{pid}",
                 f"https://media.example/a{pid}", score, statut, flag, date,
                 10 if pid == 8 else None))
        # pre_source 5 : écartée hors périmètre malgré son score
        sid = conn.execute(
            "INSERT INTO scores (cible_type, cible_id, score, moteur_version, "
            "date_score_utc) VALUES ('pre_source', 5, 92, "
            "'score_detection v2.0 (modèle x)', ?)", (recent,)).lastrowid
        conn.execute(
            "INSERT INTO scores_criteres (score_id, cible_type, cible_id, critere, "
            "valeurs, moteur_version, date_score_utc) VALUES (?, 'pre_source', 5, "
            "'hors périmètre', 'étranger : Bruxelles (Belgique), lieu principal', "
            "'x', ?)", (sid, recent))
        # cas automatiques : 1 validé, 2 à valider, 3 à valider ; cas
        # saisis à la main : 20 (URL de la pre_source 4, avec un
        # paramètre de suivi), 21 (article jamais collecté)
        for cas_id, statut, origine, pre_id, url in (
                (1, "validé", "pre_source", 1, "https://media.example/a1"),
                (2, "à valider", "pre_source", 2, "https://media.example/a2"),
                (3, "à valider", "pre_source", 3, "https://media.example/a3"),
                (20, "validé", "manuel", None, "https://media.example/a4?utm_source=x"),
                (21, "validé", "manuel", None, "https://autre.example/b")):
            conn.execute(
                "INSERT INTO cas (id, titre, type_entrave, motif, consequence, "
                f"secteur, statut, origine, date_creation_utc) VALUES (?, ?, "
                f"{A_PRECISER}, ?, ?, ?)", (cas_id, f"Cas {cas_id}", statut,
                                            origine, recent))
            conn.execute("INSERT INTO cas_sources (cas_id, url, pre_source_id) "
                         "VALUES (?, ?, ?)", (cas_id, url, pre_id))
        conn.commit()
        conn.close()

    def tearDown(self):
        self.dossier.cleanup()

    def test_revue(self):
        sortie_csv = os.path.join(self.dossier.name, "revue.csv")
        rc, sortie = commun.lancer_py("rapports/rapports_validation.py", "--db",
                                      self.db, "--rapport", "revue_cas",
                                      "--sortie", sortie_csv)
        self.assertEqual(rc, 0, sortie)
        # 7 articles récents (pre_source 7 hors période)
        self.assertIn("[ARTICLES] 7 article(s)", sortie)
        self.assertIn("[CAS IDENTIFIÉS] 3 : 1 avéré(s), 1 non avéré(s), "
                      "1 à valider ; précision sur les validés 50 %", sortie)
        self.assertIn("[CAS AVÉRÉS] 4 article(s) validé(s) cas réel : 1 identifié(s), "
                      "3 manqué(s) ; rappel 25 % ; 1 non-cas validé(s) bien écarté(s)",
                      sortie)
        self.assertIn("pre_source 4 « Article 4 » : écartée sur le résumé (score 3)",
                      sortie)
        self.assertIn("hors périmètre : étranger : Bruxelles (Belgique)", sortie)
        self.assertIn("source 10 « Page huit » : page à revoir (score 40", sortie)
        self.assertIn("[CAS SAISIS À LA MAIN] 2 : 1 article absent de la base, "
                      "1 manqué", sortie)
        with open(sortie_csv, encoding="utf-8-sig") as f:
            lignes = list(csv.DictReader(f, delimiter=";"))
        categories = [lg["catégorie"] for lg in lignes]
        # manqués d'abord
        self.assertEqual(categories[:3], ["avéré MANQUÉ"] * 3)
        self.assertIn("identifié, NON avéré (faux positif)", categories)
        manuel = next(lg for lg in lignes if lg["cas_id"] == "20")
        self.assertEqual(manuel["pre_source_id"], "4")   # URL nettoyée retrouvée
        self.assertTrue(manuel["raison"].startswith("manqué : écartée"))
        self.assertNotIn("7", [lg["pre_source_id"] for lg in lignes])

    def test_recents_anciens(self):
        """Synthèse séparée : articles récents / anciens (publiés
        plus de 30 jours avant d'être traités)."""
        conn = sqlite3.connect(self.db)
        recent = (datetime.now() - timedelta(days=4)).strftime("%Y-%m-%d 08:00:00")
        ancien = (datetime.now() - timedelta(days=400)).strftime("%Y-%m-%d 08:00:00")
        conn.execute("UPDATE pre_sources SET date_publication_utc = ? WHERE id IN (1, 2)",
                     (recent,))
        conn.execute("UPDATE pre_sources SET date_publication_utc = ? "
                     "WHERE id IN (3, 4, 5, 6)", (ancien,))
        conn.commit()
        conn.close()
        sortie_csv = os.path.join(self.dossier.name, "r3.csv")
        rc, sortie = commun.lancer_py("rapports/rapports_validation.py", "--db",
                                      self.db, "--rapport", "revue_cas",
                                      "--sortie", sortie_csv)
        self.assertEqual(rc, 0, sortie)
        self.assertIn("7 article(s) traité(s) sur la période : 2 récent(s), "
                      "4 ancien(s)", sortie)
        self.assertIn("1 sans date de publication", sortie)
        self.assertIn("[CAS IDENTIFIÉS RÉCENTS] 2 : 1 avéré(s), 1 non avéré(s)", sortie)
        self.assertIn("[CAS AVÉRÉS ANCIENS] 2 article(s) validé(s) cas réel : "
                      "0 identifié(s), 2 manqué(s)", sortie)
        with open(sortie_csv, encoding="utf-8-sig") as f:
            lignes = list(csv.DictReader(f, delimiter=";"))
        ages = {lg["pre_source_id"]: lg["ancienneté"] for lg in lignes
                if lg["catégorie"] != "cas saisi à la main"}
        self.assertEqual(ages["1"], "récent")
        self.assertEqual(ages["4"], "ancien")

    def test_definitions_et_criteres(self):
        """Fichier de définitions écrit à côté du rapport ; critères pour /
        contre du dernier score ; causes récurrentes des faux positifs et
        des manqués dans la console."""
        conn = sqlite3.connect(self.db)
        recent = (datetime.now() - timedelta(days=3)).strftime("%Y-%m-%d 10:00:00")
        for pid, criteres in ((2, (("mot:annul", "+1.50"), ("mot:mairie", "+0.70"),
                                   ("mot:météo", "-0.40"))),
                              (4, (("mot:sport", "-1.20"), ("mot:annul", "+0.30")))):
            sid = conn.execute(
                "INSERT INTO scores (cible_type, cible_id, score, moteur_version, "
                "date_score_utc) VALUES ('pre_source', ?, 50, "
                "'score_detection v2.0 (modèle x)', ?)", (pid, recent)).lastrowid
            for critere, valeur in (("décision", "promouvoir"),) + criteres:
                conn.execute(
                    "INSERT INTO scores_criteres (score_id, cible_type, cible_id, "
                    "critere, valeurs, moteur_version, date_score_utc) VALUES "
                    "(?, 'pre_source', ?, ?, ?, 'x', ?)",
                    (sid, pid, critere, valeur, recent))
        conn.commit()
        conn.close()
        sortie_csv = os.path.join(self.dossier.name, "r5.csv")
        rc, sortie = commun.lancer_py("rapports/rapports_validation.py", "--db",
                                      self.db, "--rapport", "revue_cas",
                                      "--sortie", sortie_csv)
        self.assertEqual(rc, 0, sortie)
        self.assertIn("[CAUSES FAUX POSITIFS] critères qui ont le plus souvent fait "
                      "monter le score : mot:annul (1), mot:mairie (1)", sortie)
        self.assertIn("[CAUSES MANQUÉS] critères qui ont le plus souvent fait baisser "
                      "le score (hors périmètre exclus) : mot:sport (1)", sortie)
        with open(sortie_csv, encoding="utf-8-sig") as f:
            lignes = {lg["pre_source_id"]: lg for lg in csv.DictReader(f, delimiter=";")}
        self.assertEqual(lignes["2"]["critères pour (score)"],
                         "mot:annul +1.50 ; mot:mairie +0.70")
        self.assertEqual(lignes["2"]["critères contre (score)"], "mot:météo -0.40")
        self.assertEqual(lignes["4"]["critères contre (score)"], "mot:sport -1.20")
        self.assertEqual(lignes["2"]["parcours"], "résumé seul : cas probable "
                                                  "(page pas encore lue)")
        self.assertEqual(lignes["8"]["parcours"], "résumé : à revoir -> page : à revoir")
        chemin_def = os.path.join(self.dossier.name, "r5_definitions.csv")
        with open(chemin_def, encoding="utf-8-sig") as f:
            termes = [lg["terme"] for lg in csv.DictReader(f, delimiter=";")]
        self.assertIn("avéré MANQUÉ", termes)
        self.assertIn("précision", termes)

    def test_par_niveau_et_type_de_flux(self):
        """Synthèses par niveau (résumé / page) et par type de flux
        (RSS, sitemap, Google actualités) ; cas avéré apporté par un
        seul type de flux."""
        conn = sqlite3.connect(self.db)
        recent = (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d 10:00:00")
        conn.executescript("""
            INSERT INTO flux (id, media_id, type, url) VALUES
                (2, 1, 'flux_rss', 'https://news.google.com/rss/search?q=concert'),
                (3, 1, 'sitemap', 'https://media.example/sitemap.xml');
            -- la pre_source 1 (avérée, RSS) est aussi venue par Google
            INSERT INTO pre_sources (id, flux_id, media_id, titre, url_page, url_norm,
                statut_detection, date_import_utc)
                VALUES (30, 2, 1, 'Article 1 bis', 'https://media.example/a1',
                        'https://media.example/a1', 'cas probable', '%s');
            -- cas avéré trouvé seulement par Google
            INSERT INTO pre_sources (id, flux_id, media_id, titre, url_page, url_norm,
                statut_detection, cas_flag_reel, date_import_utc)
                VALUES (31, 2, 1, 'Article G', 'https://media.example/g',
                        'https://media.example/g', 'cas probable', 1, '%s');
            -- page confirmée (sitemap)
            INSERT INTO sources (id, url, url_norm, media_id, titre, statut_detection,
                cas_flag_reel) VALUES (40, 'https://media.example/s', 'https://media.example/s',
                1, 'Page S', 'cas confirmé', 1);
            INSERT INTO pre_sources (id, flux_id, media_id, titre, url_page, url_norm,
                statut_detection, date_import_utc, source_id)
                VALUES (32, 3, 1, 'Article S', 'https://media.example/s',
                        'https://media.example/s', 'cas probable', '%s', 40);
        """ % (recent, recent, recent))
        conn.commit()
        conn.close()
        sortie_csv = os.path.join(self.dossier.name, "r4.csv")
        rc, sortie = commun.lancer_py("rapports/rapports_validation.py", "--db",
                                      self.db, "--rapport", "revue_cas",
                                      "--sortie", sortie_csv)
        self.assertEqual(rc, 0, sortie)
        self.assertIn("[CAS IDENTIFIÉS PAGE] 1 : 1 avéré(s)", sortie)
        self.assertIn("[CAS IDENTIFIÉS RÉSUMÉ] 5 :", sortie)
        self.assertIn("[GOOGLE ACTUALITÉS] 2 article(s), dont 0 hors périmètre (0 %) ; "
                      "1 cas avéré(s) trouvé(s) seulement par ce type de flux", sortie)
        self.assertIn("[SITEMAP] 1 article(s)", sortie)
        self.assertIn("[CAS IDENTIFIÉS GOOGLE ACTUALITÉS] 2 : 1 avéré(s)", sortie)
        # la pre_source 1 (RSS) avérée n'est pas « seule » : Google l'a aussi
        self.assertIn("[RSS] 7 article(s), dont 1 hors périmètre (14 %) ; "
                      "3 cas avéré(s) trouvé(s) seulement", sortie)
        with open(sortie_csv, encoding="utf-8-sig") as f:
            lignes = list(csv.DictReader(f, delimiter=";"))
        self.assertIn("[PAR FOURNISSEUR DE FLUX]", sortie)
        self.assertIn("M (RSS) : 7 ; 1 hors périmètre ;", sortie)
        ligne = next(lg for lg in lignes if lg["pre_source_id"] == "32")
        self.assertEqual(ligne["fournisseur du flux"], "M")
        self.assertEqual((ligne["type de flux"], ligne["niveau"]), ("sitemap", "page"))

    def test_periode_choisie(self):
        ancien = (datetime.now() - timedelta(days=70)).strftime("%Y-%m-%d")
        rc, sortie = commun.lancer_py(
            "rapports/rapports_validation.py", "--db", self.db, "--rapport",
            "revue_cas", "--depuis", ancien, "--sortie",
            os.path.join(self.dossier.name, "r2.csv"))
        self.assertEqual(rc, 0, sortie)
        self.assertIn("[ARTICLES] 8 article(s)", sortie)
        self.assertIn("[CAS IDENTIFIÉS] 4 :", sortie)



class TestPriorites(TestRevueCas):
    """Rapport « priorites » : exécute
    rapports/priorites_validation.sql et l'écrit en CSV."""

    def test_revue(self):            # hérité : non rejoué ici
        pass

    def test_recents_anciens(self):  # hérité : non rejoué ici
        pass

    def test_par_niveau_et_type_de_flux(self):  # hérité : non rejoué ici
        pass

    def test_definitions_et_criteres(self):  # hérité : non rejoué ici
        pass

    def test_periode_choisie(self):  # hérité : non rejoué ici
        pass

    def test_priorites(self):
        recent = (datetime.now() - timedelta(days=3)).strftime("%Y-%m-%d 10:00:00")
        conn = sqlite3.connect(self.db)
        conn.executescript("""
            INSERT INTO sources (id, url, url_norm, media_id, titre,
                score_detection, statut_detection)
                VALUES (12, 'https://media.example/p12', 'p12', 1, 'Page douze',
                        50, 'à revoir');
            INSERT INTO pre_sources (id, flux_id, media_id, titre, url_page,
                score_detection, statut_detection)
                VALUES (9, 1, 1, 'Concert annulé par la mairie',
                        'https://media.example/a9', 2, 'écartée'),
                       (11, 1, 1, 'Spectacle déprogrammé à Bruxelles',
                        'https://media.example/a11', 80, 'écartée');
        """)
        sid = conn.execute(
            "INSERT INTO scores (cible_type, cible_id, score, moteur_version, "
            "date_score_utc) VALUES ('pre_source', 11, 80, "
            "'score_detection v2.0 (modèle x)', ?)", (recent,)).lastrowid
        conn.execute(
            "INSERT INTO scores_criteres (score_id, cible_type, cible_id, critere, "
            "valeurs, moteur_version, date_score_utc) VALUES (?, 'pre_source', 11, "
            "'hors périmètre', 'étranger : Bruxelles (Belgique)', 'x', ?)",
            (sid, recent))
        conn.commit()
        conn.close()
        sortie_csv = os.path.join(self.dossier.name, "prio.csv")
        rc, sortie = commun.lancer_py("rapports/rapports_validation.py", "--db",
                                      self.db, "--rapport", "priorites",
                                      "--sortie", sortie_csv)
        self.assertEqual(rc, 0, sortie)
        with open(sortie_csv, encoding="utf-8-sig") as f:
            lignes = list(csv.DictReader(f, delimiter=";"))
        groupes = [(lg["priorite"], lg["table_a_valider"], lg["id"]) for lg in lignes]
        # 1 : page 12 (la 10 a déjà une revue métier, cas_sma) ; 3 : cas 3
        # à valider (le cas 2 a une validation) ; 5 : titre « annulé » ;
        # 6 : hors périmètre score 80 (la 5 est validée)
        self.assertIn(("1", "sources", "12"), groupes)
        self.assertNotIn(("1", "sources", "10"), groupes)
        self.assertIn(("3", "pre_sources", "3"), groupes)
        self.assertNotIn(("3", "pre_sources", "2"), groupes)
        self.assertIn(("5", "pre_sources", "9"), groupes)
        self.assertIn(("6", "pre_sources", "11"), groupes)
        self.assertNotIn(("6", "pre_sources", "5"), groupes)
        self.assertEqual([g[0] for g in groupes], sorted(g[0] for g in groupes))
        self.assertIn("[PRIORITÉS]", sortie)
        self.assertRegex(sortie, r"1\. pages où le modèle hésite +1")


if __name__ == "__main__":
    unittest.main()
