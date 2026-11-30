# -*- coding: utf-8 -*-
"""Tests du pipeline des cas (nlp_scoring) : un seul cas par article
(pre_source + sa source), priorité saisie manuelle > source >
pre_source, pre_source promue mise en tête de la file de scraping,
source « tri humain » qui complète sans être candidate, statuts
« validé » / « rejeté », origine « url » ; poller : file de scraping
guidée par le score v2, rattrapage, pages abandonnées, texte JSON-LD."""

import os
import sqlite3
import tempfile
import unittest

from tests import commun
from scoring import nlp_scoring as NLP
import time
from collecte import detection as DETECTION
from collecte import file_scraping as FILE_SCRAPING
from collecte import integration as INTEGRATION
from collecte import pages as PAGES
from collecte import parametres as PARAMETRES
from collecte import sources as SOURCES
from scoring import score_detection as SD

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
        """Statut de détection correspondant à la décision imposée (en
        vrai écrit par scorer_v2 avant la décision) : la candidature se
        lit dans statut_detection."""
        table = "pre_sources" if cible_type == "pre_source" else "sources"
        self.conn.execute(f"UPDATE {table} SET statut_detection = ? WHERE id = ?",
                          (SD.statut_detection(cible_type, nom), cible_id))

    def _pre_source(self, nom="promouvoir"):
        texte = TITRE + "\n" + RESUME
        self._statut("pre_source", 1, nom)
        NLP.decider_v2(self.conn, "pre_source", 1, texte, TITRE, decision(nom))

    def _source(self, nom="confirmer", provenance="polling", sid=1):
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
        self.assertEqual(self._un("SELECT origine, statut, niveau_donnees "
                                  "FROM cas"),
                         ("pre_source", "à valider", "pre_source"))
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

    def test_source_tri_humain_complete_sans_etre_candidate(self):
        self._pre_source()
        self._source("tri humain")
        self.assertNotIn(self._un("SELECT statut_detection FROM sources")[0],
                         NLP.STATUTS_CANDIDATS)
        self.assertEqual(self._un("SELECT COUNT(*), niveau_donnees FROM cas"),
                         (1, "source"))

    def test_source_ecartee_ne_supprime_pas_le_cas_de_la_pre_source(self):
        self._pre_source()
        self._source("écarter")
        self.assertEqual(self._un("SELECT COUNT(*) FROM cas"), (1,))
        # la pre_source n'est plus candidate non plus : cas retiré
        self._pre_source("scraper")
        self.assertEqual(self._un("SELECT COUNT(*) FROM cas"), (0,))

    def test_cas_valide_seulement_complete(self):
        self._pre_source()
        self.conn.execute("UPDATE cas SET statut = 'validé', "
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
        self.conn.execute("UPDATE cas SET statut = 'rejeté'")
        avant = self._un("SELECT * FROM cas")
        self._source()
        self._pre_source()
        self.assertEqual(self._un("SELECT COUNT(*) FROM cas"), (1,))
        self.assertEqual(self._un("SELECT * FROM cas"), avant)
        self._pre_source("écarter")
        self.assertEqual(self._un("SELECT statut FROM cas"), ("rejeté",))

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
        for pid, score, dec in ((1, 3, "écarter"), (2, 40, "scraper"),
                                (3, 95, "promouvoir"), (4, None, None)):
            self.conn.execute(
                "INSERT INTO pre_sources (id, flux_id, media_id, titre, url_page, "
                "date_import_utc) VALUES (?, 1, 1, 't', ?, '2026-11-24')",
                (pid, f"https://m.example/a{pid}"))
            if score is not None:
                sid = self.conn.execute(
                    "INSERT INTO scores (cible_type, cible_id, score, "
                    "moteur_version, date_score_utc) VALUES ('pre_source', ?, "
                    "?, 'score_detection v2.0 (modèle x)', '2026-11-24')",
                    (pid, score)).lastrowid
                self.conn.execute(
                    "INSERT INTO scores_criteres (score_id, cible_type, cible_id, "
                    "critere, valeurs, moteur_version, date_score_utc) VALUES "
                    "(?, 'pre_source', ?, 'décision', ?, 'x', '2026-11-24')",
                    (sid, pid, dec))
        self.conn.commit()
        self.cfg = dict(PARAMETRES.CONFIG["scraping"])

    def tearDown(self):
        PARAMETRES.CONFIG["scraping"] = self.cfg
        self.conn.close()
        self.dossier.cleanup()

    def test_ordre_par_score_et_ecartees_ignorees(self):
        a_faire, _ = FILE_SCRAPING.selection_pre_sources_a_scrap(self.conn)
        self.assertEqual([c[0] for c in a_faire], [3, 2, 4])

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
        # prioritaire (4) puis meilleur score (3) ; 2 reste en attente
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
            "https://m.example/a2": {"echecs": 1, "abandonne": False}}}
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
        self.assertEqual(vues[-1], "https://m.example/a2")
        self.assertIn("1 page(s) abandonnée(s)", sortie.getvalue())

    def test_ordre_roulement_possible(self):
        PARAMETRES.CONFIG["scraping"]["ordre"] = "roulement"
        PARAMETRES.CONFIG["scraping"]["ignorer_ecartees"] = False
        a_faire, _ = FILE_SCRAPING.selection_pre_sources_a_scrap(self.conn)
        self.assertEqual(sorted(c[0] for c in a_faire), [1, 2, 3, 4])

    def test_alternance_des_medias(self):
        file_triee = [(1, "A"), (2, "A"), (3, "A"), (4, "B"), (5, "C"), (6, "B")]
        self.assertEqual([c[0] for c in FILE_SCRAPING.alterner_medias(file_triee, lambda c: c[1])],
                         [1, 4, 2, 5, 3, 6])
        # un seul média : l'ordre est gardé
        self.assertEqual(FILE_SCRAPING.alterner_medias([(1, "A"), (2, "A")], lambda c: c[1]),
                         [(1, "A"), (2, "A")])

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
                               {"score_v2": 95, "statut_v2": "cas probable"},
                               "Concert annulé")
            DETECTION.tracer_detection(self.conn, "pre_source", 2,
                               {"score_v2": 40, "statut_v2": "à revoir"}, "B")
            DETECTION.tracer_detection(self.conn, "pre_source", 1,
                               {"score_v2": 3, "statut_v2": "écartée"}, "C")
            DETECTION.tracer_detection(self.conn, "source", 7,
                               {"score_v2": 88, "statut_v2": "cas confirmé"},
                               "Page", avant=(40, "à revoir"))
            DETECTION.tracer_detection(self.conn, "pre_source", 9, None, "rien")
            DETECTION.tracer_detection(self.conn, "pre_source", 4,
                               {"score_v2": 91, "statut_v2": "cas probable"}, "D",
                               contexte=INTEGRATION.libelle_flux("Le Monde", "Flux RSS",
                                                       "https://lemonde.fr/rss"))
        texte = sortie.getvalue()
        self.assertIn("[CAS PROBABLE] pre_source 3 score 95 : Concert annulé", texte)
        self.assertIn("[À REVOIR] pre_source 2 score 40", texte)
        self.assertNotIn("pre_source 1 ", texte)          # écartée : comptée seulement
        self.assertIn("[CAS CONFIRMÉ] source 7 score 88 (pre_source : 40, à revoir)",
                      texte)
        self.assertIn("<- Le Monde [Flux RSS] https://lemonde.fr/rss", texte)
        self.assertEqual(DETECTION.resume_detection(),
                         "[DÉTECTION] pre_sources : 2 cas probable, 1 à revoir, "
                         "1 écartée ; sources scrapées : 1 cas confirmé")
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
