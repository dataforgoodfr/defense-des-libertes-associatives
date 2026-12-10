"""Tests du filtre de la presse étrangère à la lecture des flux
(polling/flux/presse_etrangere.py) : média annoncé par Google (<source>)
lu dans le RSS, articles étrangers retirés AVANT la résolution des
liens Google puis sur l'URL finale, flux RSS non filtrés par défaut,
réglages et résumé pour le journal. Sans réseau : lecture et
résolution sont simulées."""

import unittest
import xml.etree.ElementTree as ET

from polling import parametres as PARAMETRES
from polling.flux import lecture as FLUX
from polling.flux import presse_etrangere as PRESSE

GOOGLE_1 = "https://news.google.com/rss/articles/CBMiAAA?oc=5"
GOOGLE_2 = "https://news.google.com/rss/articles/CBMiBBB?oc=5"
GOOGLE_3 = "https://news.google.com/rss/articles/CBMiCCC?oc=5"

RSS_GOOGLE = f"""<rss><channel>
<item><title>Exposition décrochée - Le Soir</title><link>{GOOGLE_1}</link>
<guid>g1</guid><source url="https://www.lesoir.be">Le Soir</source></item>
<item><title>Concert annulé - Le Monde</title><link>{GOOGLE_2}</link>
<guid>g2</guid><source url="https://www.lemonde.fr">Le Monde</source></item>
<item><title>Spectacle déprogrammé</title><link>{GOOGLE_3}</link>
<guid>g3</guid></item>
</channel></rss>"""


class TestPresseEtrangere(unittest.TestCase):

    def setUp(self):
        self.ancien_cfg = dict(PARAMETRES.CONFIG.get("presse_etrangere", {}))
        self.ancien_lire = FLUX.lire_flux
        self.ancien_resoudre = FLUX.resoudre_liens_google
        PARAMETRES.CONFIG["presse_etrangere"] = {"activer": True,
                                                 "types_flux": ["google"]}

    def tearDown(self):
        PARAMETRES.CONFIG["presse_etrangere"] = self.ancien_cfg
        FLUX.lire_flux = self.ancien_lire
        FLUX.resoudre_liens_google = self.ancien_resoudre

    def test_source_google_lue(self):
        entrees = FLUX.extraire_entrees(ET.fromstring(RSS_GOOGLE))
        self.assertEqual((entrees[0]["source_url"], entrees[0]["source_nom"]),
                         ("https://www.lesoir.be", "Le Soir"))
        self.assertEqual(entrees[2]["source_url"], "")

    def _simuler_google(self):
        """Lecture du RSS ci-dessus ; résolution simulée (GOOGLE_2 ->
        lemonde.fr, GOOGLE_3 -> rtbf.be) qui note les liens reçus."""
        recus = []
        def lire(flux):
            return {"flux": flux, "copyright": "", "erreur": None,
                    "avertissement": "", "type": "Flux RSS",
                    "entrees": FLUX.extraire_entrees(ET.fromstring(RSS_GOOGLE))}
        def resoudre(resultat):
            finales = {GOOGLE_1: "https://www.lesoir.be/1/article",
                       GOOGLE_2: "https://www.lemonde.fr/culture/a.html",
                       GOOGLE_3: "https://www.rtbf.be/article/b"}
            for e in resultat["entrees"]:
                recus.append(e["lien"])
                e["lien_google"], e["lien"] = e["lien"], finales[e["lien"]]
            return resultat
        FLUX.lire_flux, FLUX.resoudre_liens_google = lire, resoudre
        return recus

    def test_google_filtre_avant_et_apres_resolution(self):
        recus = self._simuler_google()
        r = FLUX.lire_source({"média": "Google", "type": "flux_rss",
                              "url": "https://news.google.com/rss/search?q=x"})
        # Le Soir écarté avant la résolution : son lien n'est pas résolu
        self.assertEqual(recus, [GOOGLE_2, GOOGLE_3])
        # rtbf.be écarté sur l'URL finale
        self.assertEqual([e["lien"] for e in r["entrees"]],
                         ["https://www.lemonde.fr/culture/a.html"])
        self.assertEqual(len(r["presse_etrangere"]), 2)
        texte = PRESSE.resume(r)
        self.assertTrue(texte.startswith("2 article(s) ignoré(s)"), texte)
        self.assertIn("lesoir.be", texte)
        self.assertIn("rtbf.be", texte)

    def test_filtre_desactive(self):
        PARAMETRES.CONFIG["presse_etrangere"]["activer"] = False
        self._simuler_google()
        r = FLUX.lire_source({"média": "Google", "type": "flux_rss",
                              "url": "https://news.google.com/rss/search?q=x"})
        self.assertEqual(len(r["entrees"]), 3)
        self.assertEqual(PRESSE.resume(r), "")

    def test_flux_rss_non_filtre_par_defaut(self):
        entrees = [{"lien": "https://www.rtbf.be/article/x", "titre": "t"},
                   {"lien": "https://www.lemonde.fr/a.html", "titre": "u"}]
        FLUX.lire_flux = lambda flux: {
            "flux": flux, "entrees": list(entrees), "copyright": "",
            "erreur": None, "avertissement": "", "type": "Flux RSS"}
        source = {"média": "Media", "type": "flux_rss",
                  "url": "https://media.example/rss"}
        self.assertEqual(len(FLUX.lire_source(source)["entrees"]), 2)
        PARAMETRES.CONFIG["presse_etrangere"]["types_flux"] = ["google", "rss"]
        r = FLUX.lire_source(source)
        self.assertEqual([e["lien"] for e in r["entrees"]],
                         ["https://www.lemonde.fr/a.html"])

    def test_edition_francaise(self):
        from polling.flux.google_news import edition_francaise
        self.assertTrue(edition_francaise(
            "https://news.google.com/rss/search?q=censure&hl=fr&gl=FR&ceid=FR:fr"))
        self.assertFalse(edition_francaise(
            "https://news.google.com/rss/search?q=censure"))
        self.assertFalse(edition_francaise(
            "https://news.google.com/rss/search?q=x&hl=fr&gl=BE&ceid=BE:fr"))


if __name__ == "__main__":
    unittest.main()
