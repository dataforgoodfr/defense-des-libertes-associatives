"""Tests nlp_scoring.py : brouillons de cas des candidats.
Une cible candidate (décision « retenir » d'une pre_source) reçoit
un brouillon de cas dans la grille cas_entrave (champs non dérivables
= « (à préciser) ») ; plus candidate, son brouillon non affiné est
retiré, un brouillon affiné à la main est conservé ; une correction
manuelle n'est jamais écrasée ; les victimes vont dans la structure
ciblée (pas dans cas_auteurs) ; une commune au milieu d'une séquence
est reliée au référentiel. La décision est forcée (decider_v2) pour
ne pas dépendre des poids du modèle."""

import os
import sqlite3
import tempfile
import unittest

from scoring import nlp_scoring as NLP
from tests import commun

TITRE_RICHE = "Grenoble : le maire Jean Dupont annule le concert"
TEXTE_RICHE = ("L'artiste interdit de scène dénonce une censure : "
               "la représentation musicale prévue à la salle est "
               "maintenue cette fois. Infos et détails sur la suite.")
TEXTE_NEUTRE = "Un communiqué sans rapport avec le projet."
# victime suivie (victimes.VICTIMES_CONNUES) dans le corps du texte
TEXTE_VICTIME = ("L'artiste Barbara Butch dénonce une censure : la "
                 "représentation musicale prévue est annulée, "
                 "détails à suivre.")
# commune au MILIEU d'une séquence (n-grammes sur mots)
# titre sans lieu : la commune vient du corps du texte
TITRE_SANS_LIEU = "Le maire Jean Dupont annule le concert"
TEXTE_GROIX = ("L'artiste interdit de scène vit sur l'île de "
               "Groix depuis 25 ans et dénonce une censure : la "
               "représentation musicale prévue est annulée.")


class TestNlpCandidat(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "test.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py",
                                      "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        conn = sqlite3.connect(self.db)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("INSERT INTO communes (code_insee, nom) "
                     "VALUES ('38185', 'Grenoble')")
        conn.execute("INSERT INTO fournisseur_source (nom, type, "
                     "categorie) VALUES ('Media T', 'flux_rss', "
                     "'National')")
        conn.execute("INSERT INTO flux (media_id, type, url) "
                     "VALUES (1, 'flux_rss', 'https://t.example/rss')")
        conn.execute("INSERT INTO pre_sources (flux_id, media_id, "
                     "titre, contenu_rss, url_page) "
                     "VALUES (1, 1, ?, ?, 'https://t.example/a1')",
                     (TITRE_RICHE, TEXTE_RICHE))
        conn.execute("INSERT INTO pre_sources (flux_id, media_id, "
                     "titre, contenu_rss, url_page) "
                     "VALUES (1, 1, ?, ?, 'https://t.example/a2')",
                     (TEXTE_NEUTRE, TEXTE_NEUTRE))
        conn.commit()
        conn.close()

    def tearDown(self):
        self.dossier.cleanup()

    @staticmethod
    def decider(conn, pid, titre, contenu, candidat=True):
        """Décision forcée du score v2 sur une pre_source : retenir
        (cas possible) ou écarter, puis cas écrit ou retiré."""
        titre_p, _, texte, zone = NLP._texte_pre_source(titre, contenu)
        return NLP.decider_v2(conn, "pre_source", pid, texte or titre_p, zone,
                              {"decision": "retenir" if candidat else "écarter"})

    def test_candidat(self):
        """Cible candidate : brouillon complet dans les tables
        d'analyse."""
        conn = sqlite3.connect(self.db)
        try:
            self.assertTrue(self.decider(conn, 1, TITRE_RICHE, TEXTE_RICHE))
            conn.commit()
            # brouillon de cas : champs remplis par l'extraction
            # quand leur confiance est H ou M (titre de l'article et
            # « (à préciser) » sinon), niveau_donnees = pre_source
            cas = conn.execute(
                "SELECT titre, type_entrave, motif, secteur, "
                "consequence, niveau_donnees FROM cas").fetchall()
            self.assertEqual(cas, [(
                TITRE_RICHE, "Juridique et réglementaire", NLP.A_PRECISER,
                "Musique", "Annulation d'événement", "pre_source")])
            # auteur extrait avec son type
            auteurs = conn.execute(
                "SELECT nom, auteur_type FROM cas_auteurs").fetchall()
            self.assertEqual(auteurs, [("Jean Dupont", "Élu-e")])
            # valeurs automatiques notées, historique des extractions
            self.assertEqual(conn.execute(
                "SELECT valeur FROM cas_champs_auto WHERE champ = "
                "'secteur'").fetchone(), ("Musique",))
            self.assertTrue(conn.execute(
                "SELECT 1 FROM extractions_champs WHERE cible_id = 1 "
                "AND champ = 'type_entrave' AND confiance = 'H'").fetchone())
            # commune croisée avec le référentiel INSEE
            communes = conn.execute(
                "SELECT c.nom FROM cas_communes cc "
                "JOIN communes c ON c.id = cc.commune_id").fetchall()
            self.assertEqual(communes, [("Grenoble",)])
            # la cible est liée comme source du cas
            sources = conn.execute(
                "SELECT pre_source_id, source_id FROM cas_sources"
            ).fetchall()
            self.assertEqual(sources, [(1, None)])
        finally:
            conn.close()

    def test_non_candidat(self):
        """Cible écartée : aucun brouillon."""
        conn = sqlite3.connect(self.db)
        try:
            self.assertFalse(self.decider(conn, 2, TEXTE_NEUTRE, TEXTE_NEUTRE,
                                          candidat=False))
            conn.commit()
            nb_cas = conn.execute(
                "SELECT COUNT(*) FROM cas").fetchone()[0]
            self.assertEqual(nb_cas, 0)
        finally:
            conn.close()

    def test_rescoring_retire_brouillon_non_affine(self):
        """Plus candidate : le brouillon NON AFFINÉ est retiré, sans
        orphelins dans les tables filles."""
        conn = sqlite3.connect(self.db)
        try:
            self.decider(conn, 1, TITRE_RICHE, TEXTE_RICHE)
            conn.commit()
            self.assertFalse(self.decider(conn, 1, TEXTE_NEUTRE, TEXTE_NEUTRE,
                                          candidat=False))
            conn.commit()
            for table in ("cas", "cas_auteurs", "cas_communes",
                          "cas_sources"):
                nb = conn.execute(
                    f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                self.assertEqual(nb, 0, table + " : orphelins")
        finally:
            conn.close()

    def test_affine_conserve(self):
        """Brouillon AFFINÉ à la main : conservé même si la cible
        n'est plus candidate."""
        conn = sqlite3.connect(self.db)
        try:
            self.decider(conn, 1, TITRE_RICHE, TEXTE_RICHE)
            cas_id = conn.execute(
                "SELECT id FROM cas").fetchone()[0]
            # correction manuelle d'un seul champ de la grille (valeur
            # différente de la valeur automatique « Musique »)
            conn.execute("UPDATE cas SET secteur = 'Danse' "
                         "WHERE id = ?", (cas_id,))
            conn.commit()
            self.decider(conn, 1, TEXTE_NEUTRE, TEXTE_NEUTRE, candidat=False)
            conn.commit()
            reste = conn.execute(
                "SELECT COUNT(*) FROM cas").fetchone()[0]
            self.assertEqual(reste, 1)
        finally:
            conn.close()


    def test_relu_sans_correction_conserve(self):
        """Valeurs automatiques jugées justes (aucun champ changé)
        mais date_dernier_affinage_utc renseignée : conservé."""
        conn = sqlite3.connect(self.db)
        try:
            self.decider(conn, 1, TITRE_RICHE, TEXTE_RICHE)
            conn.execute("UPDATE cas SET date_dernier_affinage_utc = "
                         "'2026-11-24 10:00:00'")
            conn.commit()
            self.decider(conn, 1, TEXTE_NEUTRE, TEXTE_NEUTRE, candidat=False)
            conn.commit()
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM cas").fetchone()[0], 1)
        finally:
            conn.close()

    def test_correction_manuelle_jamais_ecrasee(self):
        """Re-scoring d'un candidat : un champ corrigé à la main et un
        auteur ajouté à la main sont gardés, les champs automatiques
        sont mis à jour."""
        conn = sqlite3.connect(self.db)
        try:
            self.decider(conn, 1, TITRE_RICHE, TEXTE_RICHE)
            cas_id = conn.execute("SELECT id FROM cas").fetchone()[0]
            conn.execute("UPDATE cas SET motif = 'Religion', "
                         "secteur = 'Théâtre' WHERE id = ?", (cas_id,))
            conn.execute("INSERT INTO cas_auteurs (cas_id, nom, "
                         "auteur_type) VALUES (?, 'Collectif X', "
                         "'Groupuscule/collectif')", (cas_id,))
            conn.commit()
            self.decider(conn, 1, TITRE_RICHE, TEXTE_RICHE)
            conn.commit()
            self.assertEqual(conn.execute(
                "SELECT motif, secteur, type_entrave FROM cas").fetchone(),
                ("Religion", "Théâtre", "Juridique et réglementaire"))
            self.assertEqual(sorted(conn.execute(
                "SELECT nom FROM cas_auteurs").fetchall()),
                [("Collectif X",), ("Jean Dupont",)])
        finally:
            conn.close()

    def test_victime_hors_cas_auteurs(self):
        """Victime (artistes suivis) -> structure_ciblee(s),
        PAS dans cas_auteurs ; l'auteur de l'entrave y reste."""
        conn = sqlite3.connect(self.db)
        try:
            conn.execute(
                "INSERT INTO pre_sources (flux_id, media_id, "
                "titre, contenu_rss, url_page) "
                "VALUES (1, 1, ?, ?, 'https://t.example/a3')",
                (TITRE_RICHE, TEXTE_VICTIME))
            conn.commit()
            self.assertTrue(self.decider(conn, 3, TITRE_RICHE, TEXTE_VICTIME))
            conn.commit()
            cas = conn.execute(
                "SELECT structure_ciblee, structure_ciblee_type "
                "FROM cas").fetchone()
            self.assertEqual(cas, ("Barbara Butch", "Artiste"))
            # cas_auteurs = acteurs HORS victimes
            noms = conn.execute(
                "SELECT nom FROM cas_auteurs").fetchall()
            self.assertEqual(noms, [("Jean Dupont",)])
        finally:
            conn.close()

    def test_ngramme_commune_dans_sequence(self):
        """Le détecteur n-grammes coupe les séquences en
        MOTS -> une commune au milieu d'une séquence (« l'île de
        Groix depuis ») est détectée et liée au cas."""
        conn = sqlite3.connect(self.db)
        try:
            conn.execute("INSERT INTO communes (code_insee, nom) "
                         "VALUES ('56076', 'Groix')")
            pid = conn.execute(
                "INSERT INTO pre_sources (flux_id, media_id, "
                "titre, contenu_rss, url_page) "
                "VALUES (1, 1, ?, ?, 'https://t.example/a4')",
                (TITRE_SANS_LIEU, TEXTE_GROIX)).lastrowid
            conn.commit()
            self.assertTrue(self.decider(conn, pid, TITRE_SANS_LIEU, TEXTE_GROIX))
            conn.commit()
            communes = conn.execute(
                "SELECT c.nom FROM cas_communes cc "
                "JOIN communes c ON c.id = cc.commune_id "
                "ORDER BY c.nom").fetchall()
            self.assertIn(("Groix",), communes)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
