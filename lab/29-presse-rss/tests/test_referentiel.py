"""Tests data_ref/exporter_referentiel.py et importer_referentiel.py :
export du référentiel (fournisseurs, flux, orientations, communes) puis
réimport dans une base vide tout juste initialisée ; idempotence, pas
d'écrasement sauf --mettre-a-jour, blocage automatique non exporté,
flux au média inconnu signalé, fichier invalide (valeur, colonne,
encodage) refusé sans rien importer, population facultative."""

import csv
import os
import sqlite3
import tempfile
import unittest

from tests import commun


class TestReferentiel(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.source = self._init("source.db")
        self.cible = self._init("cible.db")
        self.rep = os.path.join(self.dossier.name, "ref")
        conn = sqlite3.connect(self.source)
        conn.executemany(
            "INSERT INTO fournisseur_source (nom, type, domaine_principal, "
            "categorie, paywall, blocage_anti_bot) VALUES (?, ?, ?, ?, ?, ?)",
            [("Le Monde", "Média", "lemonde.fr", "National", 1, None),
             ("Ouest-France", "Média", "ouest-france.fr", "Régional", 0,
              "auto : 403 depuis le 2026-11-30"),
             ("Mediapart", "Média", "mediapart.fr", "National", 1,
              "refus du scraping (manuel)")])
        conn.executemany(
            "INSERT INTO flux (media_id, type, url, actif, nb_passages, "
            "dernier_passage_utc) VALUES "
            "((SELECT id FROM fournisseur_source WHERE nom = ?), ?, ?, ?, 12, "
            "'2026-11-30 10:00:00')",
            [("Le Monde", "flux_rss", "https://lemonde.fr/rss", 1),
             ("Le Monde", "sitemap", "https://lemonde.fr/sitemap.xml", 0),
             ("Ouest-France", "flux_rss", "https://ouest-france.fr/rss", 1)])
        conn.execute("INSERT INTO orientations (nom, famille) "
                     "VALUES ('Parti ajouté', 'Autre')")
        conn.executemany("INSERT INTO communes (code_insee, nom, population) "
                         "VALUES (?, ?, ?)",
                         [("38185", "Grenoble", 156389),
                          ("2A004", "Ajaccio", None)])
        conn.commit()
        conn.close()

    def tearDown(self):
        self.dossier.cleanup()

    def _init(self, nom):
        chemin = os.path.join(self.dossier.name, nom)
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", chemin)
        self.assertEqual(rc, 0, sortie)
        return chemin

    def _exporter(self, *options):
        rc, sortie = commun.lancer_py("data_ref/exporter_referentiel.py",
                                      "--db", self.source,
                                      "--repertoire", self.rep, *options)
        self.assertEqual(rc, 0, sortie)
        return sortie

    def _importer(self, *options, attendu=0):
        rc, sortie = commun.lancer_py("data_ref/importer_referentiel.py",
                                      "--db", self.cible,
                                      "--repertoire", self.rep, *options)
        self.assertEqual(rc, attendu, sortie)
        return sortie

    def _requete(self, db, sql):
        conn = sqlite3.connect(db)
        try:
            return conn.execute(sql).fetchall()
        finally:
            conn.close()

    def _lire_csv(self, fichier):
        with open(os.path.join(self.rep, fichier), encoding="utf-8-sig",
                  newline="") as f:
            return list(csv.DictReader(f, delimiter=";"))

    def test_export_fichiers(self):
        sortie = self._exporter()
        self.assertIn("fournisseurs.csv : 3 ligne(s)", sortie)
        self.assertIn("flux.csv : 3 ligne(s)", sortie)
        self.assertIn("communes.csv : 2 ligne(s)", sortie)
        fournisseurs = {ligne["nom"]: ligne for ligne in self._lire_csv("fournisseurs.csv")}
        # blocage posé par le poller : non exporté ; saisi à la main : gardé
        self.assertEqual(fournisseurs["Ouest-France"]["blocage_anti_bot"], "")
        self.assertEqual(fournisseurs["Mediapart"]["blocage_anti_bot"],
                         "refus du scraping (manuel)")
        flux = self._lire_csv("flux.csv")
        self.assertEqual(list(flux[0]), ["media", "type", "url", "actif",
                                         "a_retravailler", "notes_probleme"])
        self.assertIn("Le Monde", [ligne["media"] for ligne in flux])

    def test_aller_retour_base_vide(self):
        self._exporter()
        sortie = self._importer()
        self.assertIn("fournisseurs.csv : 3 insérées", sortie)
        self.assertIn("flux.csv : 3 insérées", sortie)
        # init_base crée déjà les 17 orientations : seule l'ajoutée est insérée
        self.assertIn("orientations.csv : 1 insérées", sortie)
        sql_flux = ("SELECT m.nom, f.type, f.url, f.actif FROM flux f "
                    "JOIN fournisseur_source m ON m.id = f.media_id "
                    "ORDER BY f.url")
        self.assertEqual(self._requete(self.cible, sql_flux),
                         self._requete(self.source, sql_flux))
        # statistiques du poller non reprises
        self.assertEqual(self._requete(
            self.cible, "SELECT COUNT(*) FROM flux WHERE nb_passages IS NOT NULL "
            "OR dernier_passage_utc IS NOT NULL"), [(0,)])
        for table, cle in (("orientations", "nom"),
                           ("communes", "code_insee, nom, population"),
                           ("fournisseur_source", "nom")):
            sql = "SELECT " + cle + " FROM " + table + " ORDER BY 1"
            self.assertEqual(self._requete(self.cible, sql),
                             self._requete(self.source, sql), table)

    def test_idempotent_sans_ecrasement(self):
        self._exporter()
        self._importer()
        conn = sqlite3.connect(self.cible)
        conn.execute("UPDATE fournisseur_source SET categorie = 'Autre' "
                     "WHERE nom = 'Le Monde'")
        conn.commit()
        conn.close()
        sortie = self._importer()
        self.assertIn("fournisseurs.csv : 0 insérées, 0 mises à jour, "
                      "3 déjà présentes", sortie)
        sql = "SELECT categorie FROM fournisseur_source WHERE nom = 'Le Monde'"
        self.assertEqual(self._requete(self.cible, sql), [("Autre",)])
        sortie = self._importer("--mettre-a-jour")
        self.assertIn("3 mises à jour", sortie)
        self.assertEqual(self._requete(self.cible, sql), [("National",)])
        self.assertEqual(self._requete(
            self.cible, "SELECT COUNT(*) FROM flux"), [(3,)])

    def test_flux_media_inconnu(self):
        self._exporter("--tables", "flux")
        sortie = self._importer("--tables", "flux")
        self.assertIn("3 ignorées", sortie)
        self.assertIn("média « Le Monde » inconnu", sortie)
        self.assertEqual(self._requete(
            self.cible, "SELECT COUNT(*) FROM flux"), [(0,)])

    def test_fichier_invalide_rien_importe(self):
        self._exporter()
        # type de flux hors liste : refusé par le CHECK du schéma
        chemin = os.path.join(self.rep, "flux.csv")
        with open(chemin, "a", encoding="utf-8", newline="") as f:
            f.write("Le Monde;podcast;https://lemonde.fr/podcast;1;0;\r\n")
        sortie = self._importer(attendu=1)
        self.assertIn("refusée par la base", sortie)
        self.assertIn("rien n'a été importé", sortie)
        self.assertEqual(self._requete(
            self.cible, "SELECT COUNT(*) FROM fournisseur_source"), [(0,)])

    def test_colonne_absente_et_fichier_absent(self):
        os.makedirs(self.rep)
        with open(os.path.join(self.rep, "communes.csv"), "w",
                  encoding="utf-8") as f:
            f.write("code;nom\n38185;Grenoble\n")
        sortie = self._importer(attendu=1)
        self.assertIn("colonne(s) absente(s) : code_insee", sortie)
        os.remove(os.path.join(self.rep, "communes.csv"))
        sortie = self._importer()
        self.assertIn("fournisseurs.csv absent", sortie)

    def _ecrire(self, fichier, texte, encodage="utf-8"):
        os.makedirs(self.rep, exist_ok=True)
        with open(os.path.join(self.rep, fichier), "w", encoding=encodage,
                  newline="") as f:
            f.write(texte)

    def test_population_facultative(self):
        """Un fichier sans la colonne population est accepté, et une mise à
        jour garde alors la population déjà en base."""
        self._exporter("--tables", "communes")
        self._importer()
        self._ecrire("communes.csv", "nom;code_insee\nGRENOBLE;38185\n")
        self._importer("--mettre-a-jour")
        self.assertEqual(self._requete(
            self.cible, "SELECT nom, population FROM communes "
            "WHERE code_insee = '38185'"), [("GRENOBLE", 156389)])

    def test_fichier_pas_en_utf8_refuse(self):
        self._ecrire("orientations.csv", "nom;famille\nÉcologie;Autre\n",
                     encodage="cp1252")
        sortie = self._importer(attendu=1)
        self.assertIn("à enregistrer en UTF-8", sortie)


if __name__ == "__main__":
    unittest.main()
