"""Tests du rapport doublons_probables (rapports/doublons.py) : même
événement repris par deux médias (texte quasi identique, même commune),
même artiste dans une autre ville et longtemps après (pénalisé, non
regroupé), doublon trouvé sans commune ni date extraites (structure et
noms propres rares), cas « pas un cas » exclus, cas principal proposé
(cas validé d'abord), et briques de base (noms propres, dates,
départements)."""

import csv
import json
import os
import sqlite3
import tempfile
import unittest

from rapports import doublons as D
from tests import commun

DEPECHE = (
    "Le maire de Grenoble a fait interrompre samedi soir le concert de "
    "Barbara Butch au parc Paul Mistral, invoquant des troubles à l'ordre "
    "public. La programmatrice du festival Cabaret Frappé dénonce une "
    "censure et annonce un recours devant le tribunal administratif.")


class TestBriques(unittest.TestCase):

    def test_noms_propres(self):
        noms = D.noms_propres("Le concert de Barbara Butch au Théâtre "
                              "de la Ville. Lundi, la mairie a réagi.")
        self.assertIn("barbara butch", noms)
        self.assertIn("butch", noms)
        self.assertNotIn("lundi", noms)          # mot outil en début de phrase

    def test_dates_et_departements(self):
        self.assertEqual(str(D.lire_date("2026-11-20 08:00:00")), "2026-11-20")
        self.assertEqual(str(D.lire_date("le 05/12/2026")), "2026-12-05")
        self.assertIsNone(D.lire_date("(à préciser)"))
        self.assertEqual((D.departement("38185"), D.departement("97411"),
                          D.departement("2A004")), ("38", "974", "2A"))


class TestRapportDoublons(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "d.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        conn = sqlite3.connect(self.db)
        conn.executemany("INSERT INTO communes (id, code_insee, nom) VALUES (?, ?, ?)",
                         [(1, "38185", "Grenoble"), (2, "69123", "Lyon")])
        conn.executemany("INSERT INTO fournisseur_source (id, nom) VALUES (?, ?)",
                         [(1, "Le Dauphiné"), (2, "France 3"), (3, "Le Progrès")])
        self.n = 0

        def cas(titre, resume, media, date_pub, *, commune=None, date_cas=None,
                structure=None, avere=None):
            self.n += 1
            conn.execute(
                "INSERT INTO pre_sources (id, url_page, titre, contenu_rss, "
                "date_publication_utc, media_id) VALUES (?, ?, ?, ?, ?, ?)",
                (self.n, f"https://m{media}.example/{self.n}", titre, resume,
                 date_pub, media))
            conn.execute(
                "INSERT INTO cas (id, titre, date_cas, structure_ciblee, "
                "cas_avere, origine, date_creation_utc, type_entrave, motif, "
                "consequence, secteur) VALUES (?, ?, ?, ?, ?, 'pre_source', ?, "
                "'(à préciser)', '(à préciser)', '(à préciser)', '(à préciser)')",
                (self.n, titre, date_cas, structure, avere, date_pub))
            conn.execute("INSERT INTO cas_sources (cas_id, url, media_id, "
                         "pre_source_id) VALUES (?, ?, ?, ?)",
                         (self.n, f"https://m{media}.example/{self.n}", media,
                          self.n))
            if commune:
                conn.execute("INSERT INTO cas_communes VALUES (?, ?)",
                             (self.n, commune))

        # 1 et 2 : la même dépêche reprise par deux médias, même commune
        cas("Grenoble : le concert de Barbara Butch interrompu", DEPECHE, 1,
            "2026-11-20 08:00:00", commune=1, date_cas="2026-11-19")
        cas("Concert de Barbara Butch interrompu à Grenoble, le festival "
            "dénonce une censure", DEPECHE + " Réaction attendue lundi.", 2,
            "2026-11-21 10:00:00", commune=1, avere=1)
        # 3 : même artiste, autre ville, quatre mois plus tard
        cas("Lyon : une soirée avec Barbara Butch annulée",
            "La mairie de Lyon annule une soirée prévue avec Barbara Butch "
            "au Transbordeur, faute de sécurité suffisante.", 3,
            "2026-03-10 09:00:00", commune=2, date_cas="2026-03-08")
        # 4 et 5 : ni commune ni date du cas extraites, même structure
        for media, jour in ((1, "2026-11-02"), (3, "2026-11-04")):
            cas("La compagnie Les Arpenteurs privée de subvention",
                "La région retire sa subvention à la compagnie Les Arpenteurs "
                f"après son spectacle sur Gaza ({media}).", media,
                f"{jour} 09:00:00", structure="Compagnie Les Arpenteurs")
        # 6 : même dépêche, mais le cas a été rejeté (pas un cas)
        cas("Barbara Butch : le concert de Grenoble interrompu", DEPECHE, 3,
            "2026-11-20 12:00:00", commune=1, avere=0)
        conn.commit()
        conn.close()
        self.sortie = os.path.join(self.dossier.name, "doublons.csv")

    def tearDown(self):
        self.dossier.cleanup()

    def lancer(self, *options):
        rc, sortie = commun.lancer_py(
            "rapports/rapports_validation.py", "--db", self.db,
            "--rapport", "doublons_probables", "--sortie", self.sortie, *options)
        self.assertEqual(rc, 0, sortie)
        with open(self.sortie, encoding="utf-8-sig", newline="") as f:
            lignes = list(csv.DictReader(f, delimiter=";"))
        return lignes, sortie

    def test_paires_et_groupes(self):
        lignes, sortie = self.lancer()
        paires = {(int(lg["cas_id_1"]), int(lg["cas_id_2"])): lg for lg in lignes}
        self.assertIn((1, 2), paires)
        self.assertIn((4, 5), paires)
        self.assertNotIn((1, 3), paires)          # autre ville, autre date
        self.assertFalse(any(6 in p for p in paires))   # cas rejeté exclu
        p12 = paires[(1, 2)]
        self.assertGreaterEqual(int(p12["score"]), 80)
        self.assertIn("texte quasi identique", p12["indices"])
        self.assertIn("même commune", p12["indices"])
        self.assertEqual(p12["cas_principal_propose"], "2")   # cas validé
        # doublon trouvé malgré commune et date du cas absentes
        p45 = paires[(4, 5)]
        self.assertIn("même structure ciblée", p45["indices"])
        self.assertIn("commune", p45["donnees_manquantes"])
        self.assertEqual(p45["origine_date_1"], "publication")
        self.assertNotEqual(p12["groupe"], p45["groupe"])
        self.assertIn("[DOUBLONS] 5 cas comparés", sortie)

    def test_paire_penalisee(self):
        """Même artiste, autre département, dates éloignées : la paire
        est comparée (nom propre rare) mais reste sous le seuil."""
        lignes, _ = self.lancer("--seuil-doublon", "0")
        p13 = next(lg for lg in lignes
                   if (lg["cas_id_1"], lg["cas_id_2"]) == ("1", "3"))
        self.assertIn("départements différents", p13["indices"])
        self.assertIn("dates éloignées", p13["indices"])
        self.assertLess(int(p13["score"]), 40)

    def _table(self):
        conn = sqlite3.connect(self.db)
        try:
            return {(a, b): (score, au_seuil, groupe, avis, json.loads(ind))
                    for a, b, score, au_seuil, groupe, avis, ind in conn.execute(
                        "SELECT cas_id_1, cas_id_2, score, au_seuil, groupe, "
                        "avis, indices_json FROM cas_doublons")}
        finally:
            conn.close()

    def _avis(self, a, b, avis, commentaire=None):
        conn = sqlite3.connect(self.db)
        conn.execute("UPDATE cas_doublons SET avis = ?, commentaire = ? "
                     "WHERE cas_id_1 = ? AND cas_id_2 = ?", (avis, commentaire, a, b))
        conn.commit()
        conn.close()

    def test_table_cas_doublons(self):
        """Paires au seuil écrites dans cas_doublons, indices en JSON."""
        self.lancer()
        table = self._table()
        self.assertIn((1, 2), table)
        score, au_seuil, groupe, avis, indices = table[(1, 2)]
        self.assertGreaterEqual(score, 80)
        self.assertEqual(au_seuil, 1)
        self.assertIsNotNone(groupe)
        self.assertIsNone(avis)
        self.assertIn("texte quasi identique", [i["indice"] for i in indices])

    def test_avis_conserves_et_utilises(self):
        """Un nouveau calcul garde les avis ; « différent » sépare la
        paire, « doublon » relie même sous le seuil ; une paire qui
        sort du seuil garde sa ligne (au_seuil = 0)."""
        self.lancer()
        self._avis(1, 2, "différent", "deux concerts distincts")
        lignes, sortie = self.lancer()
        table = self._table()
        self.assertEqual(table[(1, 2)][3], "différent")
        self.assertIsNone(table[(1, 2)][2])            # plus de groupe
        p12 = next(lg for lg in lignes if (lg["cas_id_1"], lg["cas_id_2"]) == ("1", "2"))
        self.assertEqual((p12["avis"], p12["commentaire"], p12["groupe"]),
                         ("différent", "deux concerts distincts", ""))
        self.assertIn("1 différent", sortie)
        # seuil hors d'atteinte : la paire 4-5 sort du seuil mais garde sa ligne
        self._avis(4, 5, "doublon")
        self.lancer("--seuil-doublon", "101")
        table = self._table()
        self.assertEqual(table[(4, 5)][1], 0)
        self.assertEqual(table[(4, 5)][3], "doublon")
        self.assertIsNotNone(table[(4, 5)][2])         # relie toujours

    def test_export_doublons(self):
        """Export : une ligne par paire de la table avec les champs des
        deux cas, dossier JSON par paire, avis humain repris."""
        self.lancer()
        self._avis(1, 2, "doublon", "même concert")
        sortie_csv = os.path.join(self.dossier.name, "export.csv")
        rc, sortie = commun.lancer_py(
            "rapports/rapports_validation.py", "--db", self.db,
            "--rapport", "export_doublons", "--sortie", sortie_csv)
        self.assertEqual(rc, 0, sortie)
        with open(sortie_csv, encoding="utf-8-sig", newline="") as f:
            lecteur = csv.DictReader(f, delimiter=";")
            lignes = {(lg["cas_id_1"], lg["cas_id_2"]): lg for lg in lecteur}
        # mêmes colonnes que la table, dans le même ordre, en tête
        conn = sqlite3.connect(self.db)
        colonnes = [r[1] for r in conn.execute("PRAGMA table_info(cas_doublons)")]
        conn.close()
        self.assertEqual(lecteur.fieldnames[:len(colonnes)], colonnes)
        p12 = lignes[("1", "2")]
        self.assertEqual((p12["avis"], p12["commentaire"]), ("doublon", "même concert"))
        self.assertEqual(p12["communes_1"], "Grenoble (38185)")
        self.assertEqual(p12["validation_2"], "avéré")
        self.assertIn("Barbara Butch", p12["extrait_1"])
        self.assertEqual(p12["communes_communes"], "Grenoble (38185)")
        self.assertEqual(p12["taille_groupe"], "2")
        self.assertEqual(p12["premiere_publication_1"], "2026-11-20")
        self.assertEqual(p12["date_cas_1"], "2026-11-19")
        self.assertEqual(p12["origine_1"], "pre_source")
        self.assertEqual(p12["tranche_score"], D.tranche(int(p12["score"])))
        with open(os.path.splitext(sortie_csv)[0] + ".jsonl", encoding="utf-8") as f:
            dossiers = [json.loads(ligne) for ligne in f]
        self.assertEqual(len(dossiers), len(lignes))
        d12 = next(d for d in dossiers if (d["cas_1"]["id"], d["cas_2"]["id"]) == (1, 2))
        self.assertEqual(d12["avis_humain"]["avis"], "doublon")
        self.assertIn("texte quasi identique",
                      [i["indice"] for i in d12["calcul"]["indices"]])
        self.assertTrue(d12["cas_1"]["textes"])
        self.assertIn("1 avec un avis humain", sortie)
        self.assertIn("1 doublon(s) (100 %)", sortie)

    def test_tranche(self):
        self.assertEqual(D.tranche(47), "40-49")
        self.assertEqual(D.tranche(100), "90-100")



class TestGroupesPairesSures(unittest.TestCase):

    def test_seules_les_paires_sures_forment_un_groupe(self):
        """A ~ B à 80 (sûre), B ~ C à 50 (à relire) : groupe {A, B}, C
        seul ; une paire jugée « doublon » forme un groupe quel que
        soit son score."""
        cas = {1: {}, 2: {}, 3: {}, 4: {}, 5: {}}
        retenues = [(1, 2, 80, [], []), (2, 3, 50, [], []), (4, 5, 45, [], [])]
        groupes = D.grouper(D.paires_du_groupage(retenues, {}, cas))
        self.assertIsNotNone(D.groupe_commun(groupes, 1, 2))
        self.assertIsNone(D.groupe_commun(groupes, 2, 3))
        self.assertIsNone(D.groupe_commun(groupes, 4, 5))
        groupes = D.grouper(D.paires_du_groupage(
            retenues, {(4, 5): ("doublon", "", "")}, cas))
        self.assertIsNotNone(D.groupe_commun(groupes, 4, 5))


if __name__ == "__main__":
    unittest.main()
