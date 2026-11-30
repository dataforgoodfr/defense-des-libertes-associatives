# -*- coding: utf-8 -*-
"""Tests du contrôle du périmètre (scoring/perimetre.py) : langue des
articles, cas à l'étranger, intégration au score v2 (statut
« écartée », raison dans scores_criteres), trace du poller et bilan
(hors périmètre, ancienneté des articles à l'import)."""

import contextlib
import io
import os
import sqlite3
import tempfile
import unittest

from tests import commun
from scoring import perimetre as PERIM
from scoring import nlp_scoring as NLP
from collecte import detection as DETECTION


class TestLangue(unittest.TestCase):

    def test_langues_reconnues(self):
        self.assertEqual(PERIM.detecter_langue(
            "The mayor cancelled the show after complaints from residents "
            "and the city council said it was for safety reasons")[0], "en")
        self.assertEqual(PERIM.detecter_langue(
            "El alcalde cancela el concierto del grupo por presiones de los "
            "vecinos y la oposición de la ciudad")[0], "es")
        self.assertEqual(PERIM.detecter_langue(
            "Le maire a annulé le concert du rappeur après des pressions de "
            "militants, selon les organisateurs du festival")[0], "fr")
        self.assertEqual(PERIM.detecter_langue("مهرجان ثقافي في المدينة")[0], "ar")

    def test_texte_court_sans_decision(self):
        self.assertEqual(PERIM.detecter_langue("Drag show cancelled"), (None, 0.0))

    def test_article_francais_citant_un_titre_anglais(self):
        # titre d'œuvre en anglais dans un article français : gardé
        self.assertIsNone(PERIM.hors_perimetre(
            "« The Last Days of the War » déprogrammé à Lyon",
            "La pièce The Last Days of the War, prévue samedi au théâtre, a été "
            "annulée par la mairie après des pressions."))

    def test_article_anglais_ecarte(self):
        r = PERIM.hors_perimetre(
            "Mayor cancels drag show after complaints from local residents",
            "The city council said the event was cancelled for safety reasons "
            "and will not be rescheduled.")
        self.assertEqual(r["motif"], "langue")
        self.assertIn("langue : en", r["detail"])


class TestLieu(unittest.TestCase):

    def test_lieu_principal_etranger(self):
        for titre, ville in (("Bruxelles : la pièce déprogrammée par la commune "
                              "d'Ixelles", "Ixelles"),
                             ("Film retiré à Montréal", "Montréal"),
                             ("Censure au Québec : un spectacle annulé", "Québec")):
            r = PERIM.hors_perimetre(titre, "Le spectacle a été annulé après des "
                                     "pressions.")
            self.assertEqual(r["motif"], "étranger", titre)
            self.assertIn(ville, r["detail"])

    def test_lieu_francais_garde(self):
        self.assertIsNone(PERIM.hors_perimetre(
            "Le maire de Perpignan annule le concert du rappeur",
            "La municipalité a annulé le concert prévu au théâtre, comme en "
            "Belgique l'an dernier."))

    def test_repere_francais_garde(self):
        # ville étrangère dominante mais festival français cité
        self.assertIsNone(PERIM.hors_perimetre(
            "Quatre jours avant son passage à Rock en Seine, Kneecap au tribunal",
            "Le groupe comparaissait à Londres. À Londres, le juge a renvoyé."))
        self.assertEqual(PERIM.reperes_france("concert au Bataclan"), ["Bataclan"])

    def test_pays_de_contexte_garde(self):
        # « guerre en Ukraine » : contexte d'un cas français, pas un lieu
        self.assertIsNone(PERIM.hors_perimetre(
            "Concert annulé après des propos sur la guerre en Ukraine",
            "L'artiste devait se produire samedi, l'organisateur a renoncé."))

    def test_indices_cumules(self):
        # pays dans le titre seul : 2 points, gardé (doute)
        self.assertIsNone(PERIM.hors_perimetre(
            "Exposition annulée en Belgique", "Le musée a retiré les œuvres."))
        # pays repris dans le texte : 3 points, écarté
        r = PERIM.hors_perimetre("Exposition annulée en Belgique",
                                 "Le musée a retiré les œuvres. Une première "
                                 "en Belgique.")
        self.assertEqual(r["motif"], "étranger")
        self.assertIn("3 points", r["detail"])
        # média étranger + pays dans le titre
        r = PERIM.hors_perimetre("Exposition décrochée en Wallonie",
                                 "Les œuvres ont été retirées.",
                                 "https://www.lesoir.be/123/article")
        self.assertIn("média lesoir.be", r["detail"])
        # média étranger seul : gardé (il couvre aussi des cas français)
        self.assertIsNone(PERIM.hors_perimetre(
            "Exposition décrochée", "Les œuvres ont été retirées.",
            "https://www.lesoir.be/123/article"))

    def test_media_etranger(self):
        self.assertEqual(PERIM.media_etranger("https://www.ledevoir.com/x"),
                         "ledevoir.com")
        self.assertEqual(PERIM.media_etranger("https://www.rtbf.be/x"), "rtbf.be")
        self.assertEqual(PERIM.media_etranger("https://www.lemonde.fr/x"), "")
        self.assertEqual(PERIM.media_etranger(None), "")

    def test_reglages(self):
        regl = dict(PERIM.reglages(), activer=False)
        self.assertIsNone(PERIM.hors_perimetre("Film retiré à Montréal", "",
                                               regl=regl))
        regl = dict(PERIM.reglages(), exclure_etranger=False)
        self.assertIsNone(PERIM.hors_perimetre("Film retiré à Montréal", "",
                                               regl=regl))
        regl = dict(PERIM.reglages(), langues_acceptees=["fr", "en"])
        self.assertIsNone(PERIM.hors_perimetre(
            "Mayor cancels drag show after complaints from local residents",
            "The city council said the event was cancelled.", regl=regl))


class TestIntegration(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "p.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        conn = sqlite3.connect(self.db)
        conn.executescript("""
            INSERT INTO fournisseur_source (id, nom, type, categorie)
                VALUES (1, 'M', 'flux_rss', 'National');
            INSERT INTO flux (id, media_id, type, url)
                VALUES (1, 1, 'flux_rss', 'https://m.example/rss');
            """)
        for i, (titre, flag, pub) in enumerate((
                ("Le maire annule le concert du rappeur sous la pression de "
                 "militants", None, "2026-11-24 08:00:00"),
                ("Bruxelles : le maire annule le concert du rappeur sous la "
                 "pression de militants", 1, "2026-11-24 08:00:00"),
                # publié 4 mois avant son import (rattrapage)
                ("Résultats du championnat de football", 0, "2026-07-20 08:00:00")),
                1):
            conn.execute("INSERT INTO pre_sources (id, flux_id, media_id, titre, "
                         "url_page, cas_flag_reel, date_publication_utc, "
                         "date_import_utc) VALUES (?, 1, 1, ?, ?, ?, ?, "
                         "'2026-11-24 10:00:00')",
                         (i, titre, f"https://m.example/{i}", flag, pub))
        conn.commit()
        conn.close()

    def tearDown(self):
        self.dossier.cleanup()

    def test_scoring_bilan(self):
        rc, sortie = commun.lancer_py("scoring/nlp_scoring.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        conn = sqlite3.connect(self.db)
        statuts = dict(conn.execute("SELECT id, statut_detection FROM pre_sources"))
        self.assertEqual(statuts[1], "cas probable")
        self.assertEqual(statuts[2], "écartée")
        raison = conn.execute(
            "SELECT valeurs FROM scores_criteres WHERE cible_id = 2 "
            "AND critere = 'hors périmètre'").fetchone()[0]
        self.assertIn("Bruxelles (Belgique)", raison)
        criteres = conn.execute(
            "SELECT criteres FROM scores WHERE cible_id = 2 AND "
            "moteur_version LIKE 'score_detection%'").fetchone()[0]
        self.assertTrue(criteres.startswith("écarter ; hors périmètre : étranger"))
        # pas de brouillon de cas pour l'article écarté
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) FROM cas_sources WHERE pre_source_id = 2").fetchone()[0], 0)
        conn.close()
        sortie_csv = os.path.join(self.dossier.name, "bilan.csv")
        rc, sortie = commun.lancer_py("rapports/rapports_validation.py", "--db",
                                      self.db, "--rapport", "bilan", "--sortie",
                                      sortie_csv)
        self.assertEqual(rc, 0, sortie)
        self.assertRegex(sortie, r"pre_sources étranger +1 ; dont 1 marquée\(s\) "
                                 r"cas réel -> à vérifier")
        self.assertIn("[ANCIENNETÉ] 1 pre_source(s) sur 3", sortie)
        with open(sortie_csv, encoding="utf-8-sig") as f:
            entete = f.readline()
        self.assertIn("pre_sources anciennes (> 30 j)", entete)

    def test_score_sans_base(self):
        r = NLP.scorer_v2(None, "pre_source", 0, "Film retiré à Montréal par "
                          "la mairie", "")
        if r is not None:          # modèle v2 livré
            self.assertEqual(r["decision"], "écarter")
            self.assertIn("Montréal", r["hors_perimetre"]["detail"])


class TestTracePoller(unittest.TestCase):

    def test_trace_hors_perimetre(self):
        conn = sqlite3.connect(":memory:")
        DETECTION.COMPTEURS_DETECTION.clear()
        sortie = io.StringIO()
        hors = {"motif": "étranger", "detail": "étranger : Montréal (Canada)"}
        with contextlib.redirect_stdout(sortie):
            # pre_source qui aurait été un cas probable : tracée
            DETECTION.tracer_detection(conn, "pre_source", 1,
                               {"score_v2": 92, "statut_v2": "écartée",
                                "hors_perimetre_v2": hors,
                                "decision_modele_v2": "promouvoir"}, "A")
            # pre_source écartée de toute façon : comptée seulement
            DETECTION.tracer_detection(conn, "pre_source", 2,
                               {"score_v2": 2, "statut_v2": "écartée",
                                "hors_perimetre_v2": hors,
                                "decision_modele_v2": "écarter"}, "B")
        texte = sortie.getvalue()
        self.assertIn("[HORS PÉRIMÈTRE] pre_source 1 score 92 : A", texte)
        self.assertIn("étranger : Montréal (Canada)", texte)
        self.assertNotIn("pre_source 2 ", texte)
        self.assertEqual(DETECTION.resume_detection(),
                         "[DÉTECTION] pre_sources : 2 hors périmètre")
        conn.close()


if __name__ == "__main__":
    unittest.main()
