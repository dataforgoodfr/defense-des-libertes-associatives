"""Tests du pipeline des cas (nlp_scoring) : un seul cas par article
(pre_source + sa source), priorité saisie manuelle > source >
pre_source, pre_source retenue mise en tête de la file de scraping,
source sous le seuil qui complète le cas de son article, cas validés
avérés (cas_avere = 1) ou non (0), origine « url » ; poller : file de
scraping (cas possibles, articles écartés ignorés), rattrapage, pages
abandonnées, texte JSON-LD."""

import os
import sqlite3
import tempfile
import time
import unittest

from ingestion import detection as DETECTION
from polling import parametres as PARAMETRES
from polling.flux import integration as INTEGRATION
from polling.scraping import file as FILE_SCRAPING
from polling.scraping import pages as PAGES
from polling.scraping import scraper as SOURCES
from scoring import nlp_scoring as NLP
from scoring import score_detection as SD
from tests import commun

TITRE = "Grenoble : le maire Jean Dupont annule le concert du rappeur"
RESUME = "La municipalité a déprogrammé le concert prévu le 14 juin."
CONTENU = ("Le maire de Grenoble a annulé le concert du rappeur Médine "
           "prévu le 14 juin au festival. Sous la pression de militants, "
           "la municipalité invoque des risques de troubles à l'ordre "
           "public. L'artiste dénonce une censure.")
URL = "https://m.example/culture/concert-annule"


def decision(nom, score=50):
    """Résultat v2 imposé (indépendant des poids du modèle)."""
    return {"decision": nom, "score": score, "contributions": []}


class TestPipelineCas(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "p.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.conn = sqlite3.connect(self.db)
        self.conn.executescript(f"""
            INSERT INTO communes (id, code_insee, nom) VALUES (1, '38185', 'Grenoble');
            INSERT INTO fournisseur_source (id, nom, type, categorie)
                VALUES (1, 'M', 'flux_rss', 'National');
            INSERT INTO flux (id, media_id, type, url)
                VALUES (1, 1, 'flux_rss', 'https://m.example/rss');
            INSERT INTO pre_sources (id, flux_id, media_id, titre, contenu_rss,
                url_page, url_norm, date_publication_utc)
                VALUES (1, 1, 1, '{TITRE}', '{RESUME}', '{URL}',
                        'https://m.example/culture/concert-annule',
                        '2026-06-10 08:00:00');
            """)
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        self.dossier.cleanup()

    def _statut(self, cible_type, cible_id, nom):
        """Décision imposée recopiée sur la cible (en vrai écrite par
        scorer_v2 avant la décision) : cas_possible = 1 si « retenir »."""
        table = "pre_sources" if cible_type == "pre_source" else "sources"
        self.conn.execute(f"UPDATE {table} SET cas_possible = ? WHERE id = ?",
                          (1 if nom == SD.DECISION_CAS else 0, cible_id))

    def _pre_source(self, nom="retenir"):
        texte = TITRE + "\n" + RESUME
        self._statut("pre_source", 1, nom)
        NLP.decider_v2(self.conn, "pre_source", 1, texte, TITRE, decision(nom))

    def _source(self, nom="retenir", provenance="polling", sid=1):
        self.conn.execute(
            "INSERT OR IGNORE INTO sources (id, url, url_norm, titre, contenu, "
            "provenance, media_id) VALUES (?, ?, ?, ?, ?, ?, 1)",
            (sid, URL, "https://m.example/culture/concert-annule", TITRE,
             CONTENU, provenance))
        if provenance != "urls_manuels":
            self.conn.execute("UPDATE pre_sources SET source_id = ? WHERE id = 1",
                              (sid,))
        texte = TITRE + "\n\n" + CONTENU
        self._statut("source", sid, nom)
        NLP.decider_v2(self.conn, "source", sid, texte, TITRE, decision(nom))

    def _un(self, sql, params=()):
        return self.conn.execute(sql, params).fetchone()

    def test_un_seul_cas_par_article(self):
        self._pre_source()
        self.assertEqual(self._un("SELECT prioritaire FROM pre_sources"), (1,))
        self.assertEqual(self._un("SELECT origine, cas_avere, niveau_donnees "
                                  "FROM cas"),
                         ("pre_source", None, "pre_source"))
        self._source()
        self.assertEqual(self._un("SELECT COUNT(*) FROM cas"), (1,))
        self.assertEqual(self._un("SELECT origine, niveau_donnees FROM cas"),
                         ("pre_source", "source"))
        self.assertEqual(self.conn.execute(
            "SELECT pre_source_id, source_id FROM cas_sources").fetchall(),
            [(1, 1)])

    def test_priorite_source_puis_manuel(self):
        self._pre_source()
        motif_pre = self._un("SELECT motif FROM cas")[0]
        self._source()
        # la source (texte complet) trouve le motif « ordre public »
        motif_src = self._un("SELECT motif FROM cas")[0]
        self.assertNotEqual(motif_src, motif_pre)
        self.assertEqual(self._un(
            "SELECT cible_type FROM cas_champs_auto WHERE champ = 'motif'"),
            ("source",))
        # rescoring de la pre_source : la valeur de la source reste
        self._pre_source()
        self.assertEqual(self._un("SELECT motif FROM cas")[0], motif_src)
        # correction manuelle : ni la source ni la pre_source ne l'écrasent
        self.conn.execute("UPDATE cas SET motif = 'Religion'")
        self._source()
        self._pre_source()
        self.assertEqual(self._un("SELECT motif FROM cas"), ("Religion",))

    def test_source_sous_le_seuil_complete_le_cas(self):
        """Article retenu sur sa pre_source : sa source, même sous le
        seuil, complète le cas (niveau de données « source »)."""
        self._pre_source()
        self._source("écarter")
        self.assertEqual(self._un("SELECT cas_possible FROM sources"), (0,))
        self.assertEqual(self._un("SELECT COUNT(*), niveau_donnees FROM cas"),
                         (1, "source"))

    def test_source_ecartee_ne_supprime_pas_le_cas_de_la_pre_source(self):
        self._pre_source()
        self._source("écarter")
        self.assertEqual(self._un("SELECT COUNT(*) FROM cas"), (1,))
        # la pre_source n'est plus retenue non plus : cas retiré
        self._pre_source("écarter")
        self.assertEqual(self._un("SELECT COUNT(*) FROM cas"), (0,))

    def test_cas_valide_seulement_complete(self):
        self._pre_source()
        self.conn.execute("UPDATE cas SET cas_avere = 1, "
                          "consequence = '(à préciser)'")
        titre_valide = self._un("SELECT titre FROM cas")[0]
        self._source()
        titre, consequence = self._un("SELECT titre, consequence FROM cas")
        self.assertEqual(titre, titre_valide)
        self.assertNotEqual(consequence, "(à préciser)")
        # jamais supprimé
        self._pre_source("écarter")
        self._source("écarter")
        self.assertEqual(self._un("SELECT COUNT(*) FROM cas"), (1,))

    def test_cas_rejete_ni_modifie_ni_recree(self):
        self._pre_source()
        self.conn.execute("UPDATE cas SET cas_avere = 0")
        avant = self._un("SELECT * FROM cas")
        self._source()
        self._pre_source()
        self.assertEqual(self._un("SELECT COUNT(*) FROM cas"), (1,))
        self.assertEqual(self._un("SELECT * FROM cas"), avant)
        self._pre_source("écarter")
        self.assertEqual(self._un("SELECT cas_avere FROM cas"), (0,))

    def test_origine_url_saisie(self):
        self.conn.execute("DELETE FROM pre_sources")
        self._source(provenance="urls_manuels", sid=5)
        self.assertEqual(self._un("SELECT origine, niveau_donnees FROM cas"),
                         ("url", "source"))


class TestPollerScore(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "s.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.conn = sqlite3.connect(self.db)
        self.conn.executescript("""
            INSERT INTO fournisseur_source (id, nom, type, categorie)
                VALUES (1, 'M', 'flux_rss', 'National');
            INSERT INTO flux (id, media_id, type, url)
                VALUES (1, 1, 'flux_rss', 'https://m.example/rss');
            """)
        # décision recopiée sur l'article par le scoring : 1 et 2 écartés,
        # 3 et 5 retenus (cas possibles), 4 pas encore scoré
        for pid, score, possible in ((1, 3, 0), (2, 40, 0), (3, 95, 1),
                                     (4, None, None), (5, 70, 1)):
            self.conn.execute(
                "INSERT INTO pre_sources (id, flux_id, media_id, titre, url_page, "
                "date_import_utc, score_detection, cas_possible) "
                "VALUES (?, 1, 1, 't', ?, '2026-11-24', ?, ?)",
                (pid, f"https://m.example/a{pid}", score, possible))
        self.conn.commit()
        self.cfg = dict(PARAMETRES.CONFIG["scraping"])

    def tearDown(self):
        PARAMETRES.CONFIG["scraping"] = self.cfg
        self.conn.close()
        self.dossier.cleanup()

    def test_ordre_par_score_et_ecartees_ignorees(self):
        a_faire, _ = FILE_SCRAPING.selection_pre_sources_a_scrap(self.conn)
        self.assertEqual([c[0] for c in a_faire], [3, 5, 4])

    def test_file_de_scraping_numerotee(self):
        """Prioritaires d'abord, plafond sur l'ensemble des
        vagues, chaque page annoncée [SCRAPING i/N], bilan puis
        séparateur de fin d'étape."""
        import contextlib
        import io
        self.conn.execute("UPDATE pre_sources SET prioritaire = 1 WHERE id = 4")
        self.conn.commit()
        vues = []
        ancien = SOURCES.scraper_vers_source
        SOURCES.scraper_vers_source = lambda conn, url, **kw: vues.append(url) or True
        sortie = io.StringIO()
        try:
            with contextlib.redirect_stdout(sortie):
                ok, err = FILE_SCRAPING.rattraper_scraping(self.conn, {}, limite=2,
                                               enrichissement=False)
        finally:
            SOURCES.scraper_vers_source = ancien
        texte = sortie.getvalue()
        # prioritaire (4) puis meilleur score (3) ; 5 reste en attente
        self.assertEqual(vues, ["https://m.example/a4", "https://m.example/a3"])
        self.assertEqual((ok, err), (2, 0))
        self.assertIn("[SCRAPING] 2 page(s) à scraper sur 3 en attente (plafond 2)",
                      texte)
        self.assertIn("[VAGUE 1/3] 1 pre_source(s) PRIORITAIRE(s)", texte)
        self.assertIn("[SCRAPING 1/2] M : https://m.example/a4", texte)
        self.assertIn("[SCRAPING 2/2] M : https://m.example/a3", texte)
        self.assertIn("1 page(s) restent en attente", texte)
        self.assertIn("-------------------- fin : scraping --------------------", texte)
        self.assertLess(texte.index("[SCRAPING] bilan"), texte.index("fin : scraping"))

    def test_file_interrompue(self):
        """Rattrapage entre deux passages : la file s'arrête
        avant la page suivante quand arreter devient vrai ; les pages
        non faites restent en attente."""
        import contextlib
        import io
        vues = []
        ancien = SOURCES.scraper_vers_source
        SOURCES.scraper_vers_source = lambda conn, url, **kw: vues.append(url) or True
        sortie = io.StringIO()
        try:
            with contextlib.redirect_stdout(sortie):
                FILE_SCRAPING.rattraper_scraping(self.conn, {}, limite=3, enrichissement=False,
                                     arreter=lambda: len(vues) >= 1)
        finally:
            SOURCES.scraper_vers_source = ancien
        self.assertEqual(len(vues), 1)
        self.assertIn("interrompu avant la page 2/3", sortie.getvalue())
        self.assertEqual(FILE_SCRAPING.DERNIER_SCRAPING, {"prevues": 3, "en_attente": 2})

    def test_pages_abandonnees_hors_file(self):
        """Page abandonnée (trop d'échecs) : hors de la file ;
        page déjà en échec : après les autres."""
        import contextlib
        import io
        etat = {"pages_en_erreur": {
            "https://m.example/a3": {"echecs": 5, "abandonne": True},
            "https://m.example/a5": {"echecs": 1, "abandonne": False}}}
        vues = []
        ancien = SOURCES.scraper_vers_source
        SOURCES.scraper_vers_source = lambda conn, url, **kw: vues.append(url) or True
        sortie = io.StringIO()
        try:
            with contextlib.redirect_stdout(sortie):
                FILE_SCRAPING.rattraper_scraping(self.conn, etat, limite=10, enrichissement=False)
        finally:
            SOURCES.scraper_vers_source = ancien
        self.assertNotIn("https://m.example/a3", vues)
        self.assertEqual(vues[-1], "https://m.example/a5")
        self.assertNotIn("https://m.example/a2", vues)      # écartée
        self.assertIn("1 page(s) abandonnée(s)", sortie.getvalue())

    def test_ordre_roulement_possible(self):
        PARAMETRES.CONFIG["scraping"]["ordre"] = "roulement"
        PARAMETRES.CONFIG["scraping"]["ignorer_ecartees"] = False
        a_faire, _ = FILE_SCRAPING.selection_pre_sources_a_scrap(self.conn)
        self.assertEqual(sorted(c[0] for c in a_faire), [1, 2, 3, 4, 5])

    def test_alternance_des_medias(self):
        file_triee = [(1, "A"), (2, "A"), (3, "A"), (4, "B"), (5, "C"), (6, "B")]
        self.assertEqual([c[0] for c in FILE_SCRAPING.alterner_medias(file_triee, lambda c: c[1])],
                         [1, 4, 2, 5, 3, 6])
        # un seul média : l'ordre est gardé
        self.assertEqual(FILE_SCRAPING.alterner_medias([(1, "A"), (2, "A")], lambda c: c[1]),
                         [(1, "A"), (2, "A")])

    def test_urls_directes_reparties_par_site(self):
        """--urls-fichier : une page par site à tour de rôle, le site le
        plus chargé en premier, URL en double retirées."""
        urls = ["https://www.a.fr/1", "https://www.a.fr/2", "https://a.fr/3",
                "https://b.fr/1", "https://c.fr/1", "https://b.fr/2"]
        self.assertEqual(FILE_SCRAPING.repartir_par_site(urls),
                         ["https://www.a.fr/1", "https://b.fr/1", "https://c.fr/1",
                          "https://www.a.fr/2", "https://b.fr/2", "https://a.fr/3"])
        vues = []
        ancien = FILE_SCRAPING.sources.scraper_vers_source
        FILE_SCRAPING.sources.scraper_vers_source = (
            lambda conn, url, **k: vues.append(url) or True)
        try:
            FILE_SCRAPING.scraper_urls_directes(self.conn, [*urls, "https://b.fr/1"])
        finally:
            FILE_SCRAPING.sources.scraper_vers_source = ancien
        self.assertEqual(vues, FILE_SCRAPING.repartir_par_site(urls))

    def test_ecart_minimum_meme_site(self):
        attentes = []
        ancien = time.sleep
        time.sleep = attentes.append
        try:
            SOURCES._DERNIER_ACCES_SITE.clear()
            SOURCES.attendre_site("https://www.site.example/a", 20)
            SOURCES.attendre_site("https://autre.example/b", 20)
            SOURCES.attendre_site("https://site.example/c", 20)
        finally:
            time.sleep = ancien
        self.assertEqual(len(attentes), 1)
        self.assertGreater(attentes[0], 19)

    def test_traces_de_detection(self):
        import contextlib
        import io
        DETECTION.COMPTEURS_DETECTION.clear()
        sortie = io.StringIO()
        with contextlib.redirect_stdout(sortie):
            DETECTION.tracer_detection(self.conn, "pre_source", 3,
                               {"score_v2": 95, "decision_v2": "retenir"},
                               "Concert annulé")
            DETECTION.tracer_detection(self.conn, "pre_source", 2,
                               {"score_v2": 40, "decision_v2": "écarter"}, "B")
            DETECTION.tracer_detection(self.conn, "source", 7,
                               {"score_v2": 30, "decision_v2": "écarter"},
                               "Page", avant=(65, "retenue"))
            DETECTION.tracer_detection(self.conn, "pre_source", 9, None, "rien")
            DETECTION.tracer_detection(self.conn, "pre_source", 4,
                               {"score_v2": 91, "decision_v2": "retenir"}, "D",
                               contexte=INTEGRATION.libelle_flux("Le Monde", "Flux RSS",
                                                       "https://lemonde.fr/rss"))
        texte = sortie.getvalue()
        self.assertIn("[CAS POSSIBLE] pre_source 3 score 95 : Concert annulé", texte)
        self.assertNotIn("pre_source 2 ", texte)          # écartée : comptée seulement
        # toute source scrapée est tracée, même sous le seuil
        self.assertIn("[ÉCARTÉE] source 7 score 30 (pre_source : 65, retenue)", texte)
        self.assertIn("<- Le Monde [Flux RSS] https://lemonde.fr/rss", texte)
        self.assertEqual(DETECTION.resume_detection(),
                         "[DÉTECTION] pre_sources : 2 cas possible, 1 écartée ; "
                         "sources scrapées : 1 écartée")
        self.assertEqual(DETECTION.resume_detection(), "")

    def test_corps_jsonld(self):
        page = ('<html><script type="application/ld+json">{"@graph": '
                '[{"@type": "NewsArticle", "articleBody": "Le maire a '
                'annul\\u00e9 le concert. <b>Texte</b> complet."}]}</script>'
                '<article><p>court</p></article></html>')
        self.assertEqual(PAGES.extraire_corps_jsonld(page),
                         "Le maire a annulé le concert. Texte complet.")
        self.assertEqual(PAGES.extraire_corps_jsonld("<html></html>"), "")


if __name__ == "__main__":
    unittest.main()
