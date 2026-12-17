"""Tests nettoyage/corriger_presources_google.py (sans réseau : les
résolutions sont fournies) : url_page = URL de l'article, url_origine =
lien google, url_norm recalculée, rattachement au vrai fournisseur ;
doublon détecté sur l'URL nettoyée, fusionné ou supprimé ; pages
« Google Actualités » retirées ; poller avec résolution désactivée ;
file de scraping et liens Google (pause des liens non résolus)."""

import os
import sqlite3
import tempfile
import unittest

from nettoyage import corriger_presources_google as CG
from polling import base as BASE
from polling import parametres as PARAMETRES
from polling.flux import google_news as GOOGLE_NEWS
from polling.flux import lecture as FLUX
from polling.flux import liens_google as LIENS_GOOGLE
from polling.scraping import blocages as BLOCAGES
from polling.scraping import pages as PAGES
from polling.scraping import scraper as SOURCES
from tests import commun

GOOGLE = "https://news.google.com/rss/articles/CBMimgJBVV95cUxNWE9OcER4?oc=5"
GOOGLE_2 = "https://news.google.com/rss/articles/CBMi2AFBVV95cUxOdUhY?oc=5"
FINALE = "https://www.lemonde.fr/culture/article/2026/11/20/t_6481234_3246.html"


class TestCorrigerGoogle(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "g.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.conn = sqlite3.connect(self.db)
        self.conn.executescript(f"""
            INSERT INTO fournisseur_source (id, nom, type, categorie,
                domaine_principal)
                VALUES (1, 'Google', 'Agrégateur', 'National', 'news.google.com'),
                       (2, 'Le Monde', 'flux_rss', 'National', 'lemonde.fr');
            INSERT INTO flux (id, media_id, type, url)
                VALUES (1, 1, 'flux_rss', 'https://news.google.com/rss/search?q=x');
            INSERT INTO pre_sources (id, flux_id, media_id, titre, url_page,
                url_origine, url_norm)
                VALUES (1, 1, 1, 'A', '{GOOGLE}', '{GOOGLE}', '{GOOGLE}'),
                       (2, 1, 1, 'B', '{GOOGLE_2}', '{GOOGLE_2}', '{GOOGLE_2}');
            """)
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        self.dossier.cleanup()

    def test_correction(self):
        lignes = [(1, GOOGLE)]
        nb = CG.appliquer(self.conn, lignes, {1: FINALE})
        self.assertEqual(nb, (1, 0, 0))
        self.assertEqual(self.conn.execute(
            "SELECT url_page, url_origine, url_norm, media_id "
            "FROM pre_sources WHERE id = 1").fetchone(),
            (FINALE, GOOGLE,
             "https://lemonde.fr/culture/article/2026/11/20/t_6481234_3246.html",
             2))

    def test_doublon_sur_url_nettoyee(self):
        CG.appliquer(self.conn, [(1, GOOGLE)], {1: FINALE})
        # même article avec un paramètre de suivi : doublon
        nb = CG.appliquer(self.conn, [(2, GOOGLE_2)],
                          {2: FINALE + "?utm_source=google"},
                          supprimer_doublons=True)
        self.assertEqual(nb, (0, 1, 1))
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM pre_sources").fetchone(), (1,))

    def test_reperage(self):
        rc, sortie = commun.lancer_py(
            "nettoyage/corriger_presources_google.py", "--db", self.db,
            "--reperage")
        self.assertEqual(rc, 0, sortie)
        self.assertIn("2 lien(s) de redirection", sortie)

    def test_poller_resolution_desactivee(self):
        ancien_cfg = dict(PARAMETRES.CONFIG["google_news"])
        ancien_lire = FLUX.lire_flux
        PARAMETRES.CONFIG["google_news"]["activer"] = False
        FLUX.lire_flux = lambda flux: {
            "flux": flux, "entrees": [{"lien": GOOGLE, "titre": "t"}],
            "copyright": "", "erreur": None, "avertissement": "",
            "type": "Flux RSS"}
        try:
            r = FLUX.lire_google_news({"média": "Google", "url": "u"})
            self.assertEqual(r["entrees"][0]["lien_google"], GOOGLE)
        finally:
            PARAMETRES.CONFIG["google_news"] = ancien_cfg
            FLUX.lire_flux = ancien_lire



class TestLiensGoogleV0103(unittest.TestCase):
    """Un lien de
    redirection Google n'est jamais scrapé tel quel ; médias créés
    pour les domaines inconnus ; nettoyage des pages « Google
    Actualités » et rattachement au média du domaine."""

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "g.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.conn = sqlite3.connect(self.db)
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(f"""
            INSERT INTO fournisseur_source (id, nom, type, categorie,
                domaine_principal)
                VALUES (1, 'Google', 'Agrégateur', 'National', 'news.google.com'),
                       (2, 'Le Monde', 'flux_rss', 'National', 'lemonde.fr'),
                       (3, 'Yahoo', 'Média', 'Autre', 'yahoo.com');
            INSERT INTO flux (id, media_id, type, url)
                VALUES (1, 1, 'flux_rss', 'https://news.google.com/rss/search?q=x');
            INSERT INTO sources (id, url, url_norm, media_id, titre)
                VALUES (7, '{GOOGLE}', '{GOOGLE}', 1, 'Google Actualités'),
                       (8, '{FINALE}', 'x', 2, 'Article');
            INSERT INTO pre_sources (id, flux_id, media_id, titre, url_page,
                url_norm, source_id)
                VALUES (1, 1, 1, 'A', '{GOOGLE}', '{GOOGLE}', 7),
                       (2, 1, 1, 'B', 'https://mesinfos.fr/a/1.html',
                        'https://mesinfos.fr/a/1.html', NULL);
            INSERT INTO scores (id, cible_type, cible_id, score, moteur_version,
                date_score_utc) VALUES (1, 'source', 7, 3, 'v', '2026-11-20');
            INSERT INTO scores_criteres (score_id, cible_type, cible_id, critere,
                moteur_version, date_score_utc)
                VALUES (1, 'source', 7, 'décision', 'v', '2026-11-20');
            INSERT INTO cas (id, titre, type_entrave, motif, consequence, secteur)
                VALUES (1, 'C', '(à préciser)', '(à préciser)', '(à préciser)',
                        '(à préciser)');
            INSERT INTO cas_sources (cas_id, url, pre_source_id, source_id)
                VALUES (1, '{GOOGLE}', 1, 7);
            """)
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        self.dossier.cleanup()

    def test_reconnaissance(self):
        self.assertTrue(GOOGLE_NEWS.est_lien_google(GOOGLE))
        self.assertTrue(GOOGLE_NEWS.est_lien_google(GOOGLE.replace(".com", ".fr")))
        self.assertFalse(GOOGLE_NEWS.est_lien_google(FINALE))
        self.assertFalse(GOOGLE_NEWS.est_lien_google("https://news.google.com/rss/search?q=x"))
        self.assertTrue(GOOGLE_NEWS.est_flux_google_news("https://news.google.fr/rss/search?q=x"))
        self.assertTrue(GOOGLE_NEWS.est_flux_google_news("https://news.google.com/news/rss/x"))

    def test_media_pour_url(self):
        # domaine connu, sous-domaine, domaine inconnu (créé une fois)
        self.assertEqual(BASE.media_pour_url(self.conn, FINALE, 1), 2)
        self.assertEqual(BASE.media_pour_url(
            self.conn, "https://fr.news.yahoo.com/x.html", 1), 3)
        nouveau = BASE.media_pour_url(self.conn, "https://www.mesinfos.fr/a.html", 1)
        self.assertEqual(self.conn.execute(
            "SELECT nom, domaine_principal, categorie FROM fournisseur_source "
            "WHERE id = ?", (nouveau,)).fetchone(),
            ("mesinfos.fr", "mesinfos.fr", "Autre"))
        self.assertEqual(BASE.media_pour_url(self.conn, "https://mesinfos.fr/b", 1),
                         nouveau)
        self.assertEqual(BASE.media_pour_url(self.conn, "https://inconnu.example/x", 1,
                                          creer=False), 1)

    def test_scraping_refuse_lien_non_resolu(self):
        ancien = GOOGLE_NEWS.resoudre_lien_google
        GOOGLE_NEWS.resoudre_lien_google = lambda lien: ""
        appels = []
        ancien_parser = PAGES.parser_page
        PAGES.parser_page = lambda *a, **k: appels.append(a)
        try:
            self.assertFalse(SOURCES.scraper_vers_source(self.conn, GOOGLE, 1, "Google"))
        finally:
            GOOGLE_NEWS.resoudre_lien_google = ancien
            PAGES.parser_page = ancien_parser
        self.assertEqual(appels, [])          # aucune page demandée

    def test_preparer_liens_google(self):
        ancien = GOOGLE_NEWS.resoudre_lien_google
        resolutions = {GOOGLE: "https://www.mesinfos.fr/article-9.html",
                       GOOGLE_2: ""}
        self.conn.execute("UPDATE pre_sources SET source_id = NULL WHERE id = 1")
        self.conn.execute(
            "INSERT INTO pre_sources (id, flux_id, media_id, titre, url_page) "
            f"VALUES (3, 1, 1, 'C', '{GOOGLE_2}')")
        etat = {}
        appels = []
        GOOGLE_NEWS.resoudre_lien_google = lambda lien: appels.append(lien) or resolutions[lien]
        try:
            cibles = LIENS_GOOGLE.preparer_liens_google(self.conn, [
                (1, GOOGLE, 1, "Google"), (3, GOOGLE_2, 1, "Google"),
                (2, "https://mesinfos.fr/a/1.html", 1, "Google")], plafond=5,
                etat=etat)
            # lien non résolu en pause : pas retenté tout de suite
            LIENS_GOOGLE.preparer_liens_google(self.conn, [(3, GOOGLE_2, 1, "Google")],
                                    plafond=5, etat=etat)
        finally:
            GOOGLE_NEWS.resoudre_lien_google = ancien
        self.assertEqual(appels.count(GOOGLE_2), 1)
        self.assertEqual(etat["google_non_resolus"]["3"]["echecs"], 1)
        # pages ordinaires d'abord, puis liens résolus (URL
        # finale, média du domaine) ; non résolue : retirée
        self.assertEqual([c[0] for c in cibles], [2, 1])
        self.assertEqual(cibles[1][1], "https://www.mesinfos.fr/article-9.html")
        self.assertEqual(cibles[1][3], "mesinfos.fr")
        self.assertEqual(self.conn.execute(
            "SELECT url_page, url_origine FROM pre_sources WHERE id = 1").fetchone(),
            ("https://www.mesinfos.fr/article-9.html", GOOGLE))

    def test_doublon_google(self):
        """Lien Google dont l'article est déjà en base dans le
        même flux : supprimé sans cas ni validation, gardé sinon ; plus
        d'erreur de contrainte UNIQUE (flux_id, url_page)."""
        deja = "https://mesinfos.fr/a/1.html"
        self.conn.execute(
            "INSERT INTO pre_sources (id, flux_id, media_id, titre, url_page) "
            f"VALUES (4, 1, 1, 'D', '{GOOGLE_2}')")
        self.conn.commit()
        ancien = GOOGLE_NEWS.resoudre_lien_google
        GOOGLE_NEWS.resoudre_lien_google = lambda lien: deja
        try:
            cibles = LIENS_GOOGLE.preparer_liens_google(self.conn, [
                (4, GOOGLE_2, 1, "Google"), (1, GOOGLE, 1, "Google")], plafond=5)
        finally:
            GOOGLE_NEWS.resoudre_lien_google = ancien
        self.assertEqual(cibles, [])
        # 4 : sans cas ni validation -> supprimée ; 1 : liée à un cas ->
        # fusionnée dans la 2, qui reprend le cas et la priorité
        c = self.conn
        for pid in (4, 1):
            self.assertIsNone(c.execute("SELECT id FROM pre_sources WHERE id = ?",
                                        (pid,)).fetchone())
        self.assertEqual(c.execute("SELECT cas_id, pre_source_id, url FROM cas_sources"
                                   ).fetchall(), [(1, 2, deja)])

    def test_fusion_validation(self):
        """La validation du doublon est reportée ; un 1
        l'emporte sur un 0."""
        c = self.conn
        c.execute("UPDATE pre_sources SET cas_flag_reel = 1, prioritaire = 1 WHERE id = 1")
        c.execute("UPDATE pre_sources SET cas_flag_reel = 0 WHERE id = 2")
        texte = LIENS_GOOGLE.fusionner_pre_source(c, 1, 2, "https://mesinfos.fr/a/1.html")
        self.assertIn("validation 1", texte)
        self.assertIn("cas 1", texte)
        self.assertEqual(c.execute("SELECT cas_flag_reel, prioritaire FROM pre_sources "
                                   "WHERE id = 2").fetchone(), (1, 1))
        # second passage : plus de doublon, rien à refaire
        self.assertIsNone(c.execute("SELECT id FROM pre_sources WHERE id = 1").fetchone())

    def test_google_jamais_bloque(self):
        self.conn.execute("UPDATE fournisseur_source SET blocage_anti_bot = "
                          "'auto : 19/20 échecs' WHERE id = 1")
        for _ in range(20):
            self.conn.execute(
                "INSERT INTO journal_scrapings (url, media_id, date_tentative_utc, "
                "statut, no_tentative, diagnostic) VALUES (?, 1, '2026-11-29 10:00:00', "
                "'échec', 1, 'HTTP 403')", (GOOGLE,))
        self.conn.commit()
        bloques = BLOCAGES.evaluer_blocages(self.conn)
        self.assertNotIn(1, bloques)
        self.assertIsNone(self.conn.execute(
            "SELECT blocage_anti_bot FROM fournisseur_source WHERE id = 1").fetchone()[0])

    def test_nettoyage(self):
        ancien = GOOGLE_NEWS.resoudre_lien_google
        try:
            rc, sortie = commun.lancer_py(
                "nettoyage/corriger_presources_google.py", "--db", self.db,
                "--reperage")
            self.assertEqual(rc, 0, sortie)
            self.assertIn("[GOOGLE SOURCES] 1 source(s)", sortie)
            self.assertIn("[GOOGLE MÉDIAS] 1 article(s)", sortie)
            # purge et rattachement (sans réseau : étapes 1 et 3)
            nb = CG.purger_sources_google(self.conn, CG.sources_google(self.conn))
            self.assertEqual(nb, 1)
            self.assertEqual(CG.rattacher_medias(self.conn, CG.a_rattacher(self.conn)), 1)
            self.conn.commit()
        finally:
            GOOGLE_NEWS.resoudre_lien_google = ancien
        c = self.conn
        self.assertIsNone(c.execute("SELECT id FROM sources WHERE id = 7").fetchone())
        self.assertEqual(c.execute("SELECT source_id FROM pre_sources WHERE id = 1"
                                   ).fetchone(), (None,))
        self.assertEqual(c.execute("SELECT source_id, pre_source_id FROM cas_sources"
                                   ).fetchone(), (None, 1))
        self.assertEqual(c.execute("SELECT COUNT(*) FROM scores_criteres").fetchone(),
                         (0,))
        self.assertEqual(c.execute(
            "SELECT m.nom FROM pre_sources p JOIN fournisseur_source m "
            "ON m.id = p.media_id WHERE p.id = 2").fetchone(), ("mesinfos.fr",))


if __name__ == "__main__":
    unittest.main()
