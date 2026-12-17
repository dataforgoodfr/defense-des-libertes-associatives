"""Tests de la fréquence de lecture par type de flux
(polling/flux/frequences.py) : type reconnu, intervalle par type et par
flux, échéance avec tolérance d'un demi-intervalle de passage, flux
jamais lu, option --tous-flux, et passage qui ne lit que les flux à
échéance (lecture simulée, sans réseau)."""

import os
import sqlite3
import tempfile
import unittest
from datetime import UTC, datetime, timedelta

from polling import parametres as PARAMETRES
from polling import passage as PASSAGE
from polling.flux import frequences as FREQUENCES
from tests import commun

GOOGLE = "https://news.google.com/rss/search?q=censure&hl=fr&gl=FR&ceid=FR:fr"
MAINTENANT = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


def il_y_a(minutes):
    return (MAINTENANT - timedelta(minutes=minutes)).strftime("%Y-%m-%d %H:%M:%S")


class TestFrequences(unittest.TestCase):

    def setUp(self):
        self.ancien = (dict(PARAMETRES.CONFIG.get("frequences", {})),
                       PARAMETRES.CONFIG.get("intervalle_minutes"))
        PARAMETRES.CONFIG["frequences"] = {"google": 240, "rss": 0,
                                           "sitemap": 30, "par_flux": {"7": 60}}
        PARAMETRES.CONFIG["intervalle_minutes"] = 15

    def tearDown(self):
        PARAMETRES.CONFIG["frequences"] = self.ancien[0]
        PARAMETRES.CONFIG["intervalle_minutes"] = self.ancien[1]

    def test_types_et_intervalles(self):
        google = {"flux_id": 1, "type": "flux_rss", "url": GOOGLE, "média": "Google"}
        rss = {"flux_id": 2, "type": "flux_rss", "url": "https://m.fr/rss", "média": "M"}
        sitemap = {"flux_id": 3, "type": "sitemap", "url": "https://m.fr/s.xml", "média": "M"}
        self.assertEqual([FREQUENCES.type_frequence(f) for f in (google, rss, sitemap)],
                         ["google", "rss", "sitemap"])
        self.assertEqual(FREQUENCES.intervalle_minutes(google), 240)
        self.assertEqual(FREQUENCES.intervalle_minutes(rss), 0)
        self.assertEqual(FREQUENCES.intervalle_minutes(dict(rss, flux_id=7)), 60)

    def test_echeance(self):
        def google(minutes):
            return {"flux_id": 1, "type": "flux_rss", "url": GOOGLE,
                    "média": "Google",
                    "dernier_passage_utc": il_y_a(minutes) if minutes is not None else None}
        rss = {"flux_id": 2, "type": "flux_rss", "url": "https://m.fr/rss",
               "média": "M", "dernier_passage_utc": il_y_a(1)}
        # lu il y a 3 h 55 : à moins d'un demi-passage de l'échéance -> lu
        a_lire, reportes = FREQUENCES.flux_a_lire(
            [google(235), google(120), google(None), rss], MAINTENANT)
        self.assertEqual(len(a_lire), 3)
        self.assertEqual(len(reportes), 1)
        self.assertAlmostEqual(reportes[0][1], 112.5)
        self.assertIn("google : 1, prochain dans 1 h 52 min",
                      FREQUENCES.resume_reportes(reportes))
        # --google / touche g : les seuls flux Google, tout de suite
        a_lire, reportes = FREQUENCES.flux_a_lire(
            [google(10), rss], MAINTENANT, types=["google"])
        self.assertEqual(([f["flux_id"] for f in a_lire], reportes), ([1], []))
        # --tous-flux
        PARAMETRES.CONFIG["frequences"]["ignorer"] = True
        a_lire, reportes = FREQUENCES.flux_a_lire([google(10)], MAINTENANT)
        self.assertEqual((len(a_lire), reportes), (1, []))


class TestPassage(unittest.TestCase):
    """Un passage ne lit que les flux à échéance."""

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        db = os.path.join(self.dossier.name, "f.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", db)
        self.assertEqual(rc, 0, sortie)
        self.conn = sqlite3.connect(db)
        recent = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
        self.conn.execute("INSERT INTO fournisseur_source (id, nom) "
                          "VALUES (1, 'Google'), (2, 'Media')")
        self.conn.execute("INSERT INTO flux (id, media_id, type, url, "
                          "dernier_passage_utc) VALUES (1, 1, 'flux_rss', ?, ?)",
                          (GOOGLE, recent))
        self.conn.execute("INSERT INTO flux (id, media_id, type, url, "
                          "dernier_passage_utc) VALUES (2, 2, 'flux_rss', "
                          "'https://media.example/rss', ?)", (recent,))
        self.conn.commit()
        self.ancien = (PASSAGE.lire_source, dict(PARAMETRES.CONFIG.get("frequences", {})),
                       dict(PARAMETRES.CONFIG["scraping"]))
        self.lus = []
        def lire(source):
            self.lus.append(source["url"])
            return {"flux": source, "entrees": [], "copyright": "",
                    "erreur": None, "avertissement": "", "type": "Flux RSS"}
        PASSAGE.lire_source = lire
        PARAMETRES.CONFIG["frequences"] = {"google": 240, "rss": 0}
        PARAMETRES.CONFIG["scraping"]["activer"] = False

    def tearDown(self):
        PASSAGE.lire_source = self.ancien[0]
        PARAMETRES.CONFIG["frequences"] = self.ancien[1]
        PARAMETRES.CONFIG["scraping"] = self.ancien[2]
        self.conn.close()
        self.dossier.cleanup()

    def test_google_reporte(self):
        PASSAGE.passage(self.conn, {})
        self.assertEqual(self.lus, ["https://media.example/rss"])


if __name__ == "__main__":
    unittest.main()
