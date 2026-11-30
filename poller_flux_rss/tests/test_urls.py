# -*- coding: utf-8 -*-
"""Tests commun/urls.py : nettoyage des URL d'articles (paramètres de
suivi, AMP, fragment, www), URL de référence (jamais un lien Google)
et identifiant éditeur (motifs par groupe de presse, une date n'est
pas un identifiant)."""

import unittest

from tests import commun  # noqa: F401  (racine du dépôt dans le chemin de recherche)
from commun import urls as URLS


class TestNormaliserUrl(unittest.TestCase):

    def test_parametres_de_suivi_retires(self):
        url = ("http://www.lemonde.fr/culture/article/2025/01/02/"
               "titre_6481234_3246.html?utm_source=rss&at_medium=x"
               "&at_campaign=y&xtor=RSS-3208&oc=5&fbclid=abc#xtor=AL")
        self.assertEqual(
            URLS.normaliser_url(url),
            "https://lemonde.fr/culture/article/2025/01/02/"
            "titre_6481234_3246.html")

    def test_parametres_utiles_gardes_et_tries(self):
        self.assertEqual(
            URLS.normaliser_url("https://site.example/a?page=2&id=7"
                                "&utm_medium=x"),
            "https://site.example/a?id=7&page=2")

    def test_amp_et_mobile(self):
        for brut in ("https://amp.site.example/art/titre",
                     "https://m.site.example/art/titre/amp",
                     "https://site.example/art/titre/"):
            self.assertEqual(URLS.normaliser_url(brut),
                             "https://site.example/art/titre", brut)
        # page AMP « .amp.html » -> page HTML ordinaire
        self.assertEqual(URLS.normaliser_url(
            "https://www.site.example/art/titre.amp.html"),
            "https://site.example/art/titre.html")

    def test_chemin_amp_non_final_garde(self):
        # « amp » au milieu d'un chemin n'est pas un marqueur AMP
        self.assertEqual(
            URLS.normaliser_url("https://site.example/camp/ampoule"),
            "https://site.example/camp/ampoule")

    def test_valeurs_non_http(self):
        self.assertEqual(URLS.normaliser_url(""), "")
        self.assertEqual(URLS.normaliser_url(None), "")
        self.assertEqual(URLS.normaliser_url("mailto:a@b.fr"),
                         "mailto:a@b.fr")

    def test_idempotent(self):
        url = "http://www.site.example/x/?utm_source=a&b=1"
        une = URLS.normaliser_url(url)
        self.assertEqual(URLS.normaliser_url(une), une)


class TestUrlReference(unittest.TestCase):

    def test_ordre_de_priorite(self):
        self.assertEqual(URLS.url_reference(
            url_canonique="https://www.a.example/canon",
            og_url="https://a.example/og",
            url_page="https://a.example/page"),
            "https://a.example/canon")
        self.assertEqual(URLS.url_reference(
            og_url="https://a.example/og?utm_source=x",
            url_page="https://a.example/page"),
            "https://a.example/og")

    def test_jamais_google(self):
        self.assertEqual(URLS.url_reference(
            url_canonique="https://news.google.com/rss/articles/CBM",
            url_page="https://a.example/page"),
            "https://a.example/page")
        self.assertEqual(URLS.url_reference(
            url_page="https://news.google.com/rss/articles/CBM?oc=5"),
            "")

    def test_est_lien_google(self):
        self.assertTrue(URLS.est_lien_google(
            "https://news.google.com/rss/articles/X"))
        self.assertFalse(URLS.est_lien_google("https://a.example/google"))


class TestIdEditeur(unittest.TestCase):

    def test_motifs_par_domaine(self):
        cas = [
            ("https://www.lemonde.fr/culture/article/2025/01/02/"
             "titre_6481234_3246.html", "6481234"),
            ("https://actualitte.com/article/119876/edition/titre",
             "119876"),
            ("https://www.leparisien.fr/culture-loisirs/titre-"
             "02-01-2025-ABCDEF1234.php", "ABCDEF1234"),
            ("https://www.ouest-france.fr/bretagne/titre-"
             "0a1b2c3d-4e5f-6a7b-8c9d-0e1f2a3b4c5d",
             "0a1b2c3d-4e5f-6a7b-8c9d-0e1f2a3b4c5d"),
            ("https://www.liberation.fr/culture/titre_"
             "ABCDEFGHIJ1234567/", "ABCDEFGHIJ1234567"),
        ]
        for url, attendu in cas:
            self.assertEqual(URLS.extraire_id_editeur(url), attendu, url)

    def test_domaine_sans_identifiant(self):
        # Le Figaro : les nombres de l'URL sont des dates
        self.assertEqual(URLS.extraire_id_editeur(
            "https://www.lefigaro.fr/culture/titre-20250102"), "")

    def test_date_rejetee_en_generique(self):
        self.assertEqual(URLS.extraire_id_editeur(
            "https://autre.example/culture/titre-20250102"), "")
        self.assertEqual(URLS.extraire_id_editeur(
            "https://autre.example/culture/titre-987654.html"), "987654")

    def test_parametres_ignores(self):
        # l'identifiant ne vient que du chemin
        self.assertEqual(URLS.extraire_id_editeur(
            "https://autre.example/titre?id=12345678"), "")


if __name__ == "__main__":
    unittest.main()
