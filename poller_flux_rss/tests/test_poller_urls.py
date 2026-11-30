# -*- coding: utf-8 -*-
"""Tests du poller sur les URL : à l'insertion d'une pre_source,
url_origine garde le lien exact du flux et url_norm l'URL nettoyée ;
une même page revue avec d'autres paramètres de suivi (dans le même
flux ou un autre) est comptée comme doublon ; une pre_source se
rattache à la source de même URL nettoyée ; titre des pages."""

import os
import sqlite3
import tempfile
import unittest

from tests import commun
from collecte import integration as INTEGRATION
from collecte import outils as OUTILS
from collecte import pages as PAGES
from collecte import parametres as PARAMETRES
from collecte import sources as SOURCES

URL = "https://www.media.example/culture/article-123456.html"


def entree(lien, titre="Titre", lien_flux=None):
    return {"lien": lien, "lien_flux": lien_flux or lien, "id": "",
            "titre": titre, "contenu": "Résumé", "date": None}


class TestPollerUrls(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "p.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.ancien_journal = PARAMETRES.CONFIG.get("fichier_journal_executions")
        PARAMETRES.CONFIG["fichier_journal_executions"] = os.path.join(
            self.dossier.name, "journal.csv")
        self.conn = sqlite3.connect(self.db)
        self.conn.executescript("""
            INSERT INTO fournisseur_source (id, nom, type, categorie)
                VALUES (1, 'Media', 'flux_rss', 'National');
            INSERT INTO flux (id, media_id, type, url) VALUES
                (1, 1, 'flux_rss', 'https://media.example/rss'),
                (2, 1, 'flux_rss', 'https://media.example/rss2');
            """)

    def tearDown(self):
        self.conn.close()
        PARAMETRES.CONFIG["fichier_journal_executions"] = self.ancien_journal
        self.dossier.cleanup()

    def _integrer(self, flux_id, entrees):
        resultat = {"flux": {"flux_id": flux_id, "media_id": 1,
                             "média": "Media",
                             "url": f"https://media.example/rss{flux_id}"},
                    "type": "Flux RSS", "erreur": None,
                    "avertissement": None, "entrees": entrees}
        return INTEGRATION.integrer_resultat(self.conn, resultat, {})

    def test_url_origine_et_url_norm(self):
        brut = URL + "?xtor=RSS-3208&at_medium=rss"
        nb_nouveaux, nb_doublons, _, err = self._integrer(1, [entree(brut)])
        self.assertIsNone(err)
        self.assertEqual((nb_nouveaux, nb_doublons), (1, 0))
        self.assertEqual(self.conn.execute(
            "SELECT url_page, url_origine, url_norm FROM pre_sources"
        ).fetchall(), [(brut, brut,
                        "https://media.example/culture/article-123456.html")])

    def test_doublon_parametres_de_suivi(self):
        self._integrer(1, [entree(URL + "?utm_source=rss")])
        nb_nouveaux, nb_doublons, _, _ = self._integrer(
            2, [entree(URL + "?at_campaign=x"), entree(URL)])
        self.assertEqual((nb_nouveaux, nb_doublons), (0, 2))
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM pre_sources").fetchone()[0], 1)

    def test_liaison_source_par_url_norm(self):
        self._integrer(1, [entree(URL + "?utm_source=rss")])
        self.conn.execute(
            "INSERT INTO sources (id, url, url_norm) VALUES (1, ?, ?)",
            (URL, OUTILS.normaliser_url_article(URL)))
        self.assertEqual(SOURCES.lier_pre_sources(self.conn, 1, URL), 1)
        self.assertEqual(self.conn.execute(
            "SELECT source_id FROM pre_sources").fetchone(), (1,))



class TestTitrePage(unittest.TestCase):
    """titre d'article : og:title (guillemets simples,
    attributs dans le désordre), twitter:title, JSON-LD, h1, <title>
    sans le nom du site."""

    def test_replis(self):
        for html_txt, attendu in (
                ("<meta content='Le maire annule' property='og:title'>",
                 "Le maire annule"),
                ('<meta name="twitter:title" content="Titre twitter">',
                 "Titre twitter"),
                ('<script type="application/ld+json">{"@graph": [{"@type": '
                 '"NewsArticle", "headline": "Titre JSON-LD"}]}</script>',
                 "Titre JSON-LD"),
                ('<meta property="og:title" content=""><h1>Un <em>titre</em></h1>',
                 "Un titre"),
                ("<title>Spectacle déprogrammé à Lyon | Libération</title>",
                 "Spectacle déprogrammé à Lyon"),
                ("<p>rien</p>", "")):
            self.assertEqual(PAGES.extraire_titre_page(html_txt), attendu, html_txt)


if __name__ == "__main__":
    unittest.main()
