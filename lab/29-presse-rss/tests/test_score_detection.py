"""Tests scoring/score_detection.py (score v2) : critères (mots
entiers, co-occurrence, négatifs), application du modèle livré
(scores, décisions, contributions), modèle absent ; nlp_scoring : le
score v2 est écrit et décide des brouillons (statut de détection),
options de l'ancien score v1 refusées, source sans contenu notée sur
son titre et son URL ; outil d'entraînement (si numpy/scipy présents)."""

import csv
import importlib.util
import json
import os
import sqlite3
import tempfile
import unittest

from scoring import nlp_scoring as NLP
from scoring import score_detection as SD
from tests import commun

TITRE_CAS = "Le maire annule le concert de la rappeuse"
RESUME_CAS = ("Sous la pression de militants, la municipalité a "
              "déprogrammé le spectacle.")
TITRE_NEUTRE = "Les résultats du championnat de football"
RESUME_NEUTRE = "Le match s'est joué devant un stade plein."


class TestCriteres(unittest.TestCase):

    def test_mots_entiers(self):
        x, _ = SD.caracteristiques("La coopération régionale", "")
        self.assertNotIn("mot:opéra", x)
        x, _ = SD.caracteristiques("Soirée à l'opéra", "")
        self.assertIn("mot:opéra", x)

    def test_cooccurrence(self):
        x, _ = SD.caracteristiques(TITRE_CAS, RESUME_CAS)
        self.assertEqual(x["cooc:entrave+culture dans le titre"], 1.0)
        self.assertEqual(x["cooc:entrave+culture même phrase"], 1.0)
        self.assertNotIn("seul:entrave sans culture", x)
        x, _ = SD.caracteristiques("La mairie annule la réunion", "")
        self.assertIn("seul:entrave sans culture", x)

    def test_pas_de_parti_politique(self):
        x, _ = SD.caracteristiques("Le RN et LFI s'opposent", "")
        self.assertFalse([c for c in x if "RN" in c or "LFI" in c])

    def test_preparation(self):
        self.assertEqual(SD.titre_sans_media("Concert annulé - Le Monde"),
                         "Concert annulé")
        # résumé qui répète le titre : ignoré
        self.assertEqual(SD.preparer("pre_source", "Concert annulé",
                                     "Concert annulé par le maire")[1], "")
        # source sans contenu : mots de l'URL
        self.assertIn("maire annule le concert", SD.preparer(
            "source", "", "", "https://m.example/culture/"
            "le-maire-annule-le-concert_6481234_3246.html")[1])

    def test_lexique_externe(self):
        """Mots-clés lus dans config/lexique_score.toml : familles
        connues, noms uniques, {D}/{F} remplacés."""
        noms = [nom for _, nom, _ in SD.LEXIQUE]
        self.assertEqual(len(noms), len(set(noms)))
        self.assertTrue({f for f, _, _ in SD.LEXIQUE} <= set(SD.FAMILLES))
        self.assertFalse([m for _, _, m in SD.LEXIQUE if "{D}" in m or "{F}" in m])

    def test_liste_criteres_stable(self):
        criteres = SD.liste_criteres()
        self.assertEqual(len(criteres), len(set(criteres)))


class TestModeleLivre(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.modele = SD.charger_modele()

    def test_scores_et_decisions(self):
        r = SD.evaluer(self.modele, "pre_source", TITRE_CAS, RESUME_CAS)
        self.assertGreaterEqual(r["score"], SD.seuil("pre_source"))
        self.assertEqual(r["decision"], "retenir")
        self.assertTrue(all(c > 0 for _, c in r["contributions"][:3]))
        r = SD.evaluer(self.modele, "pre_source", TITRE_NEUTRE, RESUME_NEUTRE)
        self.assertEqual(r["decision"], "écarter")
        r = SD.evaluer(self.modele, "source", TITRE_CAS, RESUME_CAS * 5)
        self.assertEqual(r["decision"], "retenir")

    def test_seuil_unique(self):
        """Un seul seuil par type de cible (config/parametres.toml) :
        au seuil -> « retenir », en dessous -> « écarter »."""
        for cible in ("pre_source", "source"):
            s = SD.seuil(cible)
            self.assertEqual(SD.decision(cible, s), "retenir")
            self.assertEqual(SD.decision(cible, s - 1), "écarter")
        self.assertEqual(SD.decision("pre_source", 70, seuil_cible=80), "écarter")

    def test_seuils_coherents(self):
        for cible in ("pre_source", "source"):
            seuils = self.modele[cible]["seuils"]
            self.assertLessEqual(seuils["bas"], seuils["haut"])
            self.assertTrue(set(self.modele[cible]["poids"])
                            <= set(SD.liste_criteres()), cible)

    def test_numero_du_modele(self):
        self.assertIn("n°", SD.libelle(self.modele))

    def test_resume(self):
        r = SD.evaluer(self.modele, "pre_source", TITRE_CAS, RESUME_CAS)
        self.assertTrue(SD.resume_criteres(r).startswith("retenir ; +"))

    def test_modele_absent(self):
        with self.assertRaises(SD.ModeleAbsent):
            SD.charger_modele("/chemin/inexistant.json")


class TestIntegrationNlp(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "s.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        conn = sqlite3.connect(self.db)
        conn.executescript("""
            INSERT INTO fournisseur_source (id, nom, type, categorie)
                VALUES (1, 'M', 'flux_rss', 'National');
            INSERT INTO flux (id, media_id, type, url)
                VALUES (1, 1, 'flux_rss', 'https://m.example/rss');
            """)
        conn.execute("INSERT INTO pre_sources (id, flux_id, media_id, titre, "
                     "contenu_rss, url_page) VALUES (1, 1, 1, ?, ?, "
                     "'https://m.example/a')", (TITRE_CAS, RESUME_CAS))
        conn.execute("INSERT INTO pre_sources (id, flux_id, media_id, titre, "
                     "contenu_rss, url_page) VALUES (2, 1, 1, ?, ?, "
                     "'https://m.example/b')", (TITRE_NEUTRE, RESUME_NEUTRE))
        conn.commit()
        conn.close()

    def tearDown(self):
        self.dossier.cleanup()

    def _lire(self, sql):
        conn = sqlite3.connect(self.db)
        try:
            return conn.execute(sql).fetchall()
        finally:
            conn.close()

    def test_relance(self):
        rc, sortie = commun.lancer_py("scoring/nlp_scoring.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.assertIn("décisions : ", sortie)
        moteurs = {m for (m,) in self._lire(
            "SELECT DISTINCT moteur_version FROM scores")}
        self.assertEqual(len(moteurs), 1)
        v2 = self._lire("SELECT cible_id, score FROM scores WHERE "
                        "moteur_version LIKE 'score_detection%' ORDER BY cible_id")
        self.assertEqual(len(v2), 2)
        self.assertGreater(v2[0][1], v2[1][1])
        decisions = self._lire(
            "SELECT cible_id, valeurs FROM scores_criteres WHERE "
            "critere = 'décision' ORDER BY cible_id")
        self.assertEqual(decisions, [(1, "retenir"), (2, "écarter")])
        # contributions signées
        self.assertTrue(self._lire(
            "SELECT 1 FROM scores_criteres WHERE cible_id = 1 AND "
            "critere = 'titre:entrave' AND valeurs LIKE '+%'"))

    def test_v2_decide(self):
        """Le score v2 décide des cas ; la décision se lit dans
        cas_possible. --moteur v2 reste accepté (anciennes commandes)."""
        rc, sortie = commun.lancer_py("scoring/nlp_scoring.py", "--db", self.db,
                                      "--moteur", "v2")
        self.assertEqual(rc, 0, sortie)
        self.assertIn("[CAS POSSIBLES] 1 pre-source(s) et 0 source(s) retenue(s)", sortie)
        self.assertEqual(self._lire(
            "SELECT COUNT(*) FROM scores WHERE moteur_version "
            "NOT LIKE 'score_detection%'"), [(0,)])
        self.assertEqual(self._lire(
            "SELECT cas_possible FROM pre_sources ORDER BY id"),
            [(1,), (0,)])
        self.assertEqual(self._lire("SELECT cas_avere FROM cas"), [(None,)])
        self.assertEqual(self._lire(
            "SELECT pre_source_id FROM cas_sources"), [(1,)])
        # relance incrémentale : rien de nouveau à scorer
        rc, sortie = commun.lancer_py("scoring/nlp_scoring.py", "--db", self.db,
                                      "--moteur", "v2", "--seulement-nouvelles")
        self.assertEqual(rc, 0, sortie)
        self.assertEqual(self._lire("SELECT COUNT(*) FROM scores"), [(2,)])

    def test_score_v1_retire(self):
        """L'ancien score v1 n'existe plus : options refusées."""
        for options in (("--moteur", "v1"), ("--decision", "v1")):
            rc, _ = commun.lancer_py("scoring/nlp_scoring.py", "--db", self.db,
                                     *options)
            self.assertNotEqual(rc, 0, options)
        self.assertEqual(self._lire("SELECT COUNT(*) FROM scores"), [(0,)])

    def test_source_sans_contenu_notee_par_le_v2(self):
        conn = sqlite3.connect(self.db)
        conn.execute("INSERT INTO sources (id, url, titre) VALUES (1, "
                     "'https://m.example/culture/le-maire-censure-"
                     "l-exposition-de-l-artiste_6481234_3246.html', '')")
        conn.commit()
        conn.close()
        rc, sortie = commun.lancer_py("scoring/nlp_scoring.py", "--db", self.db,
                                      "--cible", "sources")
        self.assertEqual(rc, 0, sortie)
        self.assertEqual(self._lire(
            "SELECT moteur_version LIKE 'score_detection%' FROM scores "
            "WHERE cible_type = 'source'"), [(1,)])
        # décision écrite (les contributions dépendent des poids du
        # modèle en place : non testées ici)
        self.assertTrue(self._lire(
            "SELECT 1 FROM scores_criteres WHERE cible_type = 'source' "
            "AND critere = 'décision'"))

    def test_modele_illisible(self):
        faux = os.path.join(self.dossier.name, "faux.json")
        with open(faux, "w", encoding="utf-8") as f:
            f.write("{")
        rc, sortie = commun.lancer_py("scoring/nlp_scoring.py", "--db", self.db,
                                      "--modele", faux)
        self.assertEqual(rc, 0, sortie)
        self.assertIn("score v2 ignoré", sortie)
        self.assertEqual(self._lire(
            "SELECT COUNT(*) FROM scores WHERE moteur_version "
            "LIKE 'score_detection%'"), [(0,)])

    def test_fonction_poller(self):
        conn = sqlite3.connect(self.db)
        try:
            r = NLP.scorer_pre_source(conn, 1, TITRE_CAS, RESUME_CAS)
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM scores WHERE cible_id = 1").fetchone(),
                (1,))
            # retour utilisé par le poller pour ses logs [NLP CAS]
            self.assertTrue(r["cas_detecte"])
            self.assertEqual(r["decision_v2"], "retenir")
            self.assertEqual(r["cas_possible_v2"], 1)
        finally:
            conn.close()


@unittest.skipUnless(importlib.util.find_spec("numpy")
                     and importlib.util.find_spec("scipy"),
                     "numpy/scipy absents (dépendances de développement)")
class TestEntrainement(unittest.TestCase):

    def test_entrainement_csv(self):
        with tempfile.TemporaryDirectory() as d:
            donnees = os.path.join(d, "scoring_details.csv")
            etiquettes = os.path.join(d, "etiquettes.csv")
            modele = os.path.join(d, "modele.json")
            cas = [("Le maire annule le concert du rappeur", "Censure."),
                   ("Spectacle déprogrammé sous la pression", "Militants."),
                   ("Exposition censurée par la mairie", "Polémique."),
                   ("Pièce de théâtre interdite par le préfet", "Arrêté.")]
            non = [("Match de football ce soir", "Le stade est plein."),
                   ("Concert annulé à cause de la météo", "Orages."),
                   ("La mairie vote son budget", "Travaux de voirie."),
                   ("Le festival affiche complet", "Billetterie fermée.")]
            with open(donnees, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f, delimiter=";")
                w.writerow(["type", "id", "titre", "description (pre_source)",
                            "URL", "score actuel"])
                with open(etiquettes, "w", encoding="utf-8-sig", newline="") as g:
                    e = csv.writer(g, delimiter=";")
                    e.writerow(["type", "id", "etiquette"])
                    for i in range(60):
                        titre, resume = (cas + non)[i % 8]
                        w.writerow(["pre_source", i, f"{titre} {i}", resume,
                                    "", ""])
                        e.writerow(["pre_source", i, "1" if i % 8 < 4 else "non"])
            rc, sortie = commun.lancer_py(
                "scoring/entrainer_score.py", "--csv", donnees,
                "--etiquettes", etiquettes, "--modele", modele)
            self.assertEqual(rc, 0, sortie)
            with open(modele, encoding="utf-8") as f:
                m = json.load(f)
            self.assertGreater(m["evaluation"]["pre_source"]["auc_nouveau"], 0.9)
            r = SD.evaluer(SD.charger_modele(modele), "pre_source",
                           *cas[0])
            self.assertGreater(r["score"], 50)
            self.assertTrue(os.path.exists(os.path.join(d, "modele_poids.csv")))
            self.assertEqual(m["numero"], 1)
            # --cible source sans source étiquetée : refus, modèle intact
            rc, sortie = commun.lancer_py(
                "scoring/entrainer_score.py", "--csv", donnees,
                "--etiquettes", etiquettes, "--modele", modele,
                "--cible", "source")
            self.assertEqual(rc, 1, sortie)
            self.assertIn("[REFUS]", sortie)
            # --cible pre_source : seule cette partie change, numéro + 1
            source_avant = m["source"]
            rc, sortie = commun.lancer_py(
                "scoring/entrainer_score.py", "--csv", donnees,
                "--etiquettes", etiquettes, "--modele", modele,
                "--cible", "pre_source", "--l2", "5")
            self.assertEqual(rc, 0, sortie)
            with open(modele, encoding="utf-8") as f:
                m2 = json.load(f)
            self.assertEqual(m2["numero"], 2)
            self.assertEqual(m2["source"], source_avant)
            self.assertNotEqual(m2["pre_source"]["poids"], m["pre_source"]["poids"])
            self.assertEqual([h["cible"] for h in m2["historique"]],
                             ["toutes", "pre_source"])
            self.assertIn("n°2", SD.libelle(m2))


if __name__ == "__main__":
    unittest.main()
