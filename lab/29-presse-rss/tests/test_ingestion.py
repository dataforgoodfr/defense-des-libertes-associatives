"""Tests des entrées communes (ingestion/) utilisées par tous les
parsers : un parser autre que le poller ajoute une pre_source (sans
flux), dédoublonnage sur l'URL nettoyée (paramètres de suivi), URL non
article, média par domaine (connu, créé, agrégateur jamais), score de
détection écrit ; une source écrite directement (sans scraping) liée à
sa pre_source, garde-fou qualité à la relecture, titre de secours,
média trouvé par son nom ; option --google et touche g du poller ;
reprise des anciens fichiers d'état."""

import argparse
import os
import sqlite3
import tempfile
import unittest

from ingestion import medias as MEDIAS
from ingestion import pre_sources as PRE_SOURCES
from ingestion import sources as SOURCES
from polling import boucle as BOUCLE
from polling import parametres as PARAMETRES
from scoring import nlp_scoring as NLP
from tests import commun

URL = "https://www.exemple.fr/culture/concert-annule.html"


class TestIngestion(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "i.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.conn = sqlite3.connect(self.db)
        self.conn.execute("INSERT INTO fournisseur_source (id, nom, "
                          "domaine_principal) VALUES (1, 'Exemple', "
                          "'exemple.fr'), (2, 'Lettre X', NULL)")
        # modèle figé des tests : un réentraînement ne change rien ici
        NLP.charger_v2(commun.MODELE_TEST, forcer=True)

    def tearDown(self):
        self.conn.close()
        self.dossier.cleanup()
        NLP.charger_v2(forcer=True)

    def test_pre_source_d_un_autre_parser(self):
        statut, pid = PRE_SOURCES.ajouter_pre_source(
            self.conn, URL, "Le maire annule le concert du rappeur",
            "Le concert prévu samedi a été annulé par arrêté municipal.",
            media_id=2, contexte="lettre d'information X")
        self.assertEqual(statut, PRE_SOURCES.NOUVELLE)
        ligne = self.conn.execute(
            "SELECT flux_id, media_id, url_origine, url_norm, "
            "score_detection, cas_possible FROM pre_sources WHERE id = ?",
            (pid,)).fetchone()
        self.assertIsNone(ligne[0])
        self.assertEqual(ligne[1:3], (2, URL))
        self.assertTrue(ligne[3])
        self.assertIsNotNone(ligne[4])          # scorée
        self.assertIn(ligne[5], (0, 1))
        # même article avec paramètres de suivi : doublon, id existant
        self.assertEqual(PRE_SOURCES.ajouter_pre_source(
            self.conn, URL + "?utm_source=lettre", "autre titre"),
            (PRE_SOURCES.DOUBLON, pid))
        self.assertEqual(PRE_SOURCES.ajouter_pre_source(
            self.conn, "https://www.exemple.fr/photo.jpg", "image"),
            (PRE_SOURCES.NON_ARTICLE, None))
        self.assertEqual(PRE_SOURCES.ajouter_pre_source(self.conn, " ", "t"),
                         (PRE_SOURCES.SANS_URL, None))

    def test_media_par_domaine(self):
        _, pid = PRE_SOURCES.ajouter_pre_source(
            self.conn, URL, "titre", media_id=2, media_par_domaine=True,
            scorer=False)
        self.assertEqual(self.conn.execute(
            "SELECT media_id FROM pre_sources WHERE id = ?", (pid,)).fetchone()[0], 1)
        _, pid = PRE_SOURCES.ajouter_pre_source(
            self.conn, "https://www.inconnu.fr/a", "titre", media_id=2,
            media_par_domaine=True, creer_media=True, scorer=False)
        nom = self.conn.execute(
            "SELECT m.nom FROM pre_sources p JOIN fournisseur_source m "
            "ON m.id = p.media_id WHERE p.id = ?", (pid,)).fetchone()[0]
        self.assertEqual(nom, "inconnu.fr")
        self.assertEqual(MEDIAS.media_pour_url(
            self.conn, "https://news.google.com/articles/x", 7, creer=True), 7)
        self.assertEqual(MEDIAS.deviner_media(
            "https://www.courrierinternational.com/article/x"),
            "Courrier international")

    def test_source_ecrite_directement(self):
        _, pid = PRE_SOURCES.ajouter_pre_source(
            self.conn, URL, "Concert annulé à Orange", media_id=1, scorer=False)
        res = SOURCES.enregistrer_source(
            self.conn, URL, {"contenu": "Le maire d'Orange a annulé le "
                             "concert du rappeur après une polémique.",
                             "statut": "complet"},
            provenance="import test", pre_source_id=pid)
        self.assertTrue(res["nouvelle"])
        self.assertEqual(res["liens"], 1)
        self.assertEqual(res["titre"], "Concert annulé à Orange")  # repris
        ligne = self.conn.execute(
            "SELECT provenance, media_id, score_detection FROM sources "
            "WHERE id = ?", (res["id"],)).fetchone()
        self.assertEqual(ligne[0], "import test")
        self.assertIsNotNone(ligne[2])
        self.assertEqual(self.conn.execute(
            "SELECT source_id FROM pre_sources WHERE id = ?", (pid,)).fetchone()[0],
            res["id"])
        # relecture de moins bonne qualité : contenu gardé
        res2 = SOURCES.enregistrer_source(
            self.conn, URL, {"titre": "x", "contenu": "", "statut":
                             "échec extraction"}, provenance="polling")
        self.assertFalse(res2["nouvelle"])
        self.assertEqual(res2["statut"], "complet")
        self.assertIn("contenu conservé", res2["notes"][0])
        self.assertEqual(self.conn.execute(
            "SELECT provenance FROM sources WHERE id = ?", (res["id"],)).fetchone()[0],
            "import test")
        # média trouvé (ou créé) par le nom de la page
        res3 = SOURCES.enregistrer_source(
            self.conn, "https://autre.example/b", {"média": "Autre média",
                                                   "titre": "t"},
            provenance="import test", scorer=False)
        self.assertEqual(self.conn.execute(
            "SELECT nom FROM fournisseur_source WHERE id = ?",
            (res3["media_id"],)).fetchone()[0], "Autre média")


class TestPollerGoogle(unittest.TestCase):
    """Option --google et touche g : passage limité aux flux Google."""

    def test_touche_g(self):
        appels = []
        ancien = (BOUCLE.passage, BOUCLE.attendre_reseau, BOUCLE.surveiller_reseau)
        BOUCLE.passage = lambda conn, etat, scraping_actif=False, types_flux=None: \
            appels.append((scraping_actif, types_flux))
        BOUCLE.attendre_reseau = lambda: None
        BOUCLE.surveiller_reseau = lambda arret: None
        dossier = tempfile.TemporaryDirectory()
        try:
            db = os.path.join(dossier.name, "b.db")
            commun.lancer_py("data_ref/init_base.py", "--db", db)
            args = argparse.Namespace(once=True, immediat=True, mise_en_attente=False,
                                      hours=None, media=None, types_flux=["google"])
            BOUCLE.BouclePolling(sqlite3.connect(db), {},
                                 os.path.join(dossier.name, "e.json"), args).executer()
            self.assertEqual(appels, [(True, ["google"])])
            # touche g : le prochain passage ne lit que Google
            b = BOUCLE.BouclePolling(sqlite3.connect(db), {}, "e.json",
                                     argparse.Namespace(once=False, hours=None))
            b.intervalle = 3600
            b.afficher_etat_menu = lambda: None
            b.google.set()
            b.attendre_entre_passages()
            self.assertEqual(b.types_prochain_passage, ["google"])
            b.conn.close()
        finally:
            BOUCLE.passage, BOUCLE.attendre_reseau, BOUCLE.surveiller_reseau = ancien
            dossier.cleanup()

    def test_option_google(self):
        rc, sortie = commun.lancer_py("polling/poller.py", "--help")
        self.assertEqual(rc, 0, sortie)
        self.assertIn("--google", sortie)

    def test_reprise_des_anciens_fichiers(self):
        dossier = tempfile.TemporaryDirectory()
        ancien = dict(PARAMETRES.CONFIG)
        try:
            for cle in PARAMETRES.ANCIENS_FICHIERS:
                PARAMETRES.CONFIG[cle] = os.path.join(dossier.name, cle + ".nouveau")
            vieux = os.path.join(dossier.name, "etat_poller_sqlite.json")
            with open(vieux, "w", encoding="utf-8") as f:
                f.write("{}")
            PARAMETRES.reprendre_anciens_fichiers()
            self.assertFalse(os.path.exists(vieux))
            self.assertTrue(os.path.exists(PARAMETRES.CONFIG["fichier_etat"]))
        finally:
            PARAMETRES.CONFIG.clear()
            PARAMETRES.CONFIG.update(ancien)
            dossier.cleanup()


if __name__ == "__main__":
    unittest.main()
