# -*- coding: utf-8 -*-
"""Tests des réglages du poller (config/poller.toml) : le fichier livré
se lit, chaque réglage utilisé par le poller est présent avec le bon
type, les chemins de travail sont ajoutés, et modifier CONFIG ne touche
pas le cache de lecture du fichier."""

import unittest

from tests import commun  # noqa: F401  (chemins de recherche du dépôt)
# le poller ajoute commun/ au chemin de recherche : import avant config
# (sinon « config » désignerait le dossier config/ de la racine)
from collecte import parametres as PARAMETRES
from commun import reglages as REGLAGES

# réglages lus par le poller : (chemin dans CONFIG, type attendu)
ATTENDUS = [
    (("intervalle_minutes",), int),
    (("timeout_http",), int),
    (("retries",), int),
    (("delai_retry_s",), (int, float)),
    (("nb_reprises_par_passage",), int),
    (("delai_reprise_s",), (int, float)),
    (("threads_max",), int),
    (("surveillance_reseau", "activer"), bool),
    (("surveillance_reseau", "url_sondes"), list),
    (("scraping", "activer"), bool),
    (("scraping", "nb_pages_par_passage"), int),
    (("scraping", "pages_par_passage_en_boucle"), int),
    (("scraping", "medias"), list),
    (("scraping", "delai_min_meme_site_s"), (int, float)),
    (("scraping", "max_echecs_avant_abandon"), int),
    (("scraping", "exclure_scrap_url_contient"), list),
    (("scraping", "nb_rescrapes_enrichissement"), int),
    (("scraping", "ordre"), str),
    (("scraping", "ignorer_ecartees"), bool),
    (("scraping", "blocage", "taux_echec_min"), float),
    (("scraping", "blocage", "essais_par_jour"), int),
    (("scraping", "rattrapage_entre_passages", "pages_par_lot"), int),
    (("scraping", "rattrapage_entre_passages", "marge_avant_passage_s"), int),
    (("google_news", "activer"), bool),
    (("google_news", "max_a_resoudre_par_passage"), int),
    (("google_news", "creer_medias"), bool),
    (("nlp_scoring", "activer"), bool),
]


class TestConfigPoller(unittest.TestCase):

    def test_reglages_presents_et_types(self):
        cfg = PARAMETRES._charger_config()
        for chemin, type_attendu in ATTENDUS:
            valeur = cfg
            for cle in chemin:
                self.assertIn(cle, valeur, f"réglage absent : {'.'.join(chemin)}")
                valeur = valeur[cle]
            self.assertIsInstance(valeur, type_attendu, ".".join(chemin))
        self.assertIn(cfg["scraping"]["ordre"], ("score", "roulement"))
        self.assertNotIn("reseau", cfg)   # remonté au premier niveau

    def test_chemins_de_travail(self):
        cfg = PARAMETRES._charger_config()
        for cle in ("db", "dossier_monitoring", "fichier_etat",
                    "fichier_erreurs", "fichier_journal_scraping",
                    "fichier_journal_executions", "fichier_csv_couverture"):
            self.assertTrue(cfg[cle], cle)

    def test_copie_independante_du_fichier(self):
        cfg = PARAMETRES._charger_config()
        cfg["scraping"]["blocage"]["activer"] = "modifié"
        brut = REGLAGES.charger("poller")
        self.assertIsNot(brut["scraping"]["blocage"]["activer"], "modifié")
        self.assertTrue(PARAMETRES._charger_config()["scraping"]["blocage"]["activer"])


if __name__ == "__main__":
    unittest.main()
