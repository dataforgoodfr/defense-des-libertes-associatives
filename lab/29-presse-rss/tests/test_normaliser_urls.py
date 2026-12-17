"""Tests nettoyage/normaliser_urls.py : repérage sans écriture,
application (url_origine, url_norm, id_editeur, URL de cas,
liaisons pre_source -> source), fusion des doublons avec
rebranchement des scores et des cas, idempotence."""

import os
import sqlite3
import tempfile
import unittest

from tests import commun

SCRIPT = "nettoyage/normaliser_urls.py"
URL_A = "https://www.lemonde.fr/culture/article/2025/01/02/t_6481234_3246.html"


class TestNormaliserUrls(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "n.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        conn = sqlite3.connect(self.db)
        conn.executescript(f"""
            INSERT INTO fournisseur_source (id, nom, type, categorie)
                VALUES (1, 'Le Monde', 'flux_rss', 'National');
            INSERT INTO flux (id, media_id, type, url)
                VALUES (1, 1, 'flux_rss', 'https://m.example/rss');
            -- deux pre_sources du même article (paramètres de suivi)
            INSERT INTO pre_sources (id, flux_id, media_id, titre, url_page,
                cas_flag_reel)
                VALUES (1, 1, 1, 'A', '{URL_A}?xtor=RSS-1', NULL);
            INSERT INTO pre_sources (id, flux_id, media_id, titre, url_page,
                cas_flag_reel, prioritaire)
                VALUES (2, 1, 1, 'A bis', '{URL_A}?utm_source=x', 1, 1);
            -- lien Google non résolu
            INSERT INTO pre_sources (id, flux_id, media_id, titre, url_page)
                VALUES (3, 1, 1, 'G',
                'https://news.google.com/rss/articles/CBMi?oc=5');
            -- source scrapée sans id_editeur, URL brute avec suivi
            INSERT INTO sources (id, url, media_id, statut, taille_contenu,
                url_canonique)
                VALUES (1, '{URL_A}?at_medium=rss', 1, 'complet', 4000,
                '{URL_A}');
            INSERT INTO scores (id, cible_type, cible_id, score,
                moteur_version, date_score_utc)
                VALUES (1, 'pre_source', 2, 400, 'v', '2025-01-01');
            INSERT INTO cas (id, titre, type_entrave, motif, consequence,
                secteur) VALUES (1, 'c', '(à préciser)', '(à préciser)',
                '(à préciser)', '(à préciser)');
            INSERT INTO cas_sources (cas_id, url, source_id, pre_source_id)
                VALUES (1, '{URL_A}?utm_source=x', NULL, 2);
            """)
        conn.commit()
        conn.close()

    def tearDown(self):
        self.dossier.cleanup()

    def _lire(self, sql, params=()):
        conn = sqlite3.connect(self.db)
        try:
            return conn.execute(sql, params).fetchall()
        finally:
            conn.close()

    def test_reperage_n_ecrit_rien(self):
        rc, sortie = commun.lancer_py(
            SCRIPT, "--db", self.db, "--sortie",
            os.path.join(self.dossier.name, "doublons_urls.csv"))
        self.assertEqual(rc, 0, sortie)
        self.assertIn("REPÉRAGE", sortie)
        self.assertIn("liens Google encore dans pre_sources.url_page : 1",
                      sortie)
        self.assertIn("doublons pre_sources par url_norm : 1 groupe(s)",
                      sortie)
        self.assertEqual(self._lire(
            "SELECT COUNT(*) FROM pre_sources WHERE url_norm IS NOT NULL"
            " OR url_origine IS NOT NULL"), [(0,)])
        self.assertTrue(os.path.exists(
            os.path.join(self.dossier.name, "doublons_urls.csv")))

    def test_appliquer(self):
        rc, sortie = commun.lancer_py(SCRIPT, "--db", self.db, "--appliquer")
        self.assertEqual(rc, 0, sortie)
        cle = "https://lemonde.fr/culture/article/2025/01/02/t_6481234_3246.html"
        self.assertEqual(self._lire(
            "SELECT id, url_origine, url_norm, source_id FROM pre_sources "
            "WHERE id IN (1, 2) ORDER BY id"),
            [(1, URL_A + "?xtor=RSS-1", cle, 1),
             (2, URL_A + "?utm_source=x", cle, 1)])
        self.assertEqual(self._lire(
            "SELECT url_norm, id_editeur FROM sources WHERE id = 1"),
            [(cle, "6481234")])
        # URL de cas : URL de référence nettoyée
        self.assertEqual(self._lire("SELECT url FROM cas_sources"), [(cle,)])
        # idempotence
        rc, sortie = commun.lancer_py(SCRIPT, "--db", self.db, "--appliquer")
        self.assertEqual(rc, 0, sortie)
        self.assertIn("url_norm à (re)calculer : 0 pre_source(s), 0 source(s)",
                      sortie)

    def test_fusion_doublons(self):
        rc, sortie = commun.lancer_py(SCRIPT, "--db", self.db, "--appliquer",
                                      "--fusionner-doublons")
        self.assertEqual(rc, 0, sortie)
        self.assertIn("1 pre_source(s), 0 source(s)", sortie)
        # la plus ancienne est gardée, avec les indicateurs les plus forts
        self.assertEqual(self._lire(
            "SELECT id, cas_flag_reel, prioritaire FROM pre_sources "
            "WHERE id IN (1, 2)"), [(1, 1, 1)])
        # score et cas rebranchés sur la ligne gardée
        self.assertEqual(self._lire("SELECT cible_id FROM scores"), [(1,)])
        self.assertEqual(self._lire(
            "SELECT pre_source_id FROM cas_sources"), [(1,)])

    def test_refus_base_v10(self):
        conn = sqlite3.connect(self.db)
        conn.execute("DROP INDEX idx_sources_url_norm")
        conn.execute("ALTER TABLE sources DROP COLUMN url_norm")
        conn.commit()
        conn.close()
        rc, sortie = commun.lancer_py(SCRIPT, "--db", self.db)
        self.assertEqual(rc, 1)
        self.assertIn("[REFUS]", sortie)


if __name__ == "__main__":
    unittest.main()
