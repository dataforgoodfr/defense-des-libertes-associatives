# -*- coding: utf-8 -*-
"""Tests scoring/extraction_grille.py : champs de la grille (règle de
taxonomie autorité / tiers, conséquence, secteur, date, communes et
homonymes, auteurs et orientation, description courte), cohérence des
lexiques avec la grille ; nlp_scoring : exécutions, historique des
extractions, relance --extraction-seule ; rapports
comparaison_extractions et corrections_manuelles."""

import os
import sqlite3
import tempfile
import unittest

from tests import commun
from cas import cas_entrave as GRILLE
from scoring import extraction_grille as EXT


def extraire(titre, corps="", date="2026-06-10 08:00:00", lignes=()):
    return EXT.extraire("pre_source", titre, corps, date, None,
                        EXT.ReferentielCommunes(lignes))


class TestChamps(unittest.TestCase):

    def test_lexiques_dans_la_grille(self):
        for lexique, valeurs in ((EXT.TYPES_ENTRAVE, GRILLE.ENTRAVES),
                                 (EXT.MOTIFS, GRILLE.MOTIFS),
                                 (EXT.SECTEURS, GRILLE.SECTEURS)):
            self.assertTrue(set(lexique) <= set(valeurs), set(lexique) - set(valeurs))
        self.assertTrue({c for c, _, _ in EXT.CONSEQUENCES} <= set(GRILLE.CONSEQUENCES))
        self.assertTrue({t for _, t, _, _ in EXT.MOTIFS_AUTEURS}
                        <= set(GRILLE.TYPES_AUTEUR))
        self.assertTrue(set(EXT.PERSONNES.values()) <= set(EXT.ORI_FAM))

    def test_lexiques_externes(self):
        """Lexiques lus dans config/lexiques_extraction.toml, motifs
        compilables, {AUTORITE} remplacé."""
        import re
        for lexique in (EXT.TYPES_ENTRAVE, EXT.MOTIFS, EXT.SECTEURS):
            for liste in lexique.values():
                for motif, poids in liste:
                    re.compile(motif)
                    self.assertNotIn("{AUTORITE}", motif)
                    self.assertIn(poids, (1, 2, 3, 4))
        for _, motif, _, _ in EXT.PARTIS:
            re.compile(motif)
        self.assertIn("Rock en Seine", EXT.FESTIVALS_CONNUS)

    def test_autorite_juridique(self):
        r = extraire("Le préfet interdit le concert du rappeur à Lyon")
        self.assertEqual(r["champs"]["type_entrave"][0],
                         "Juridique et réglementaire")
        self.assertEqual(r["champs"]["secteur"][0], "Musique")
        self.assertEqual(r["champs"]["consequence"][0], "Annulation d'événement")

    def test_tiers_symbolique(self):
        r = extraire("Des militants demandent l'interdiction de l'exposition",
                     "Une pétition et une campagne de pression visent la galerie.")
        self.assertEqual(r["champs"]["type_entrave"][0],
                         "Symbolique et disqualification")
        self.assertEqual(r["champs"]["secteur"][0], "Arts visuels")

    def test_physique(self):
        r = extraire("Le spectacle interrompu par des manifestants",
                     "La représentation a été perturbée et sabotée.")
        self.assertEqual(r["champs"]["type_entrave"][0], "Policière et physique")
        self.assertEqual(r["champs"]["consequence"][0],
                         "Sabotage/trouble de l'événement")

    def test_date(self):
        r = extraire("Concert annulé", "Le concert prévu le 14 juin est annulé.")
        self.assertEqual(r["champs"]["date_cas"][0], "2026-06-14")
        r = extraire("Concert annulé", "Aucune date.", date=None)
        self.assertEqual(r["champs"]["date_cas"][0], "")

    def test_communes_et_homonymes(self):
        lignes = [(1, "38185", "Grenoble"), (2, "84087", "Orange")]
        r = extraire("Grenoble : le maire annule le concert", lignes=lignes)
        self.assertEqual(r["communes"][0]["ids"], [1])
        self.assertEqual(r["communes"][0]["confiance"], "H")
        # deux communes « Saint-Martin » : départagées par le département
        ref = EXT.ReferentielCommunes([(10, "38123", "Saint-Martin"),
                                       (11, "56240", "Saint-Martin")])
        self.assertEqual(ref.identifiants("Saint-Martin", "Isère (38)"), ([10], ""))
        ids, note = ref.identifiants("Saint-Martin", "")
        self.assertEqual(ids, [10, 11])
        self.assertIn("homonymes", note)

    def test_auteur_et_orientation(self):
        r = extraire("Le maire RN de Perpignan déprogramme la pièce")
        auteur = r["auteurs"][0]
        self.assertEqual(auteur["auteur_type"], "Élu-e")
        self.assertEqual(auteur["orientation"], "Rassemblement national")

    def test_description_courte(self):
        long = " ".join(["Le concert a été annulé par la mairie."] * 60)
        r = extraire("Concert annulé", long)
        self.assertLessEqual(len(r["champs"]["description"][0]),
                             EXT.LONGUEUR_DESCRIPTION)

    def test_source_sans_texte(self):
        r = EXT.extraire("source", "", "", None,
                         "https://m.example/culture/le-maire-censure-"
                         "l-exposition_6481234_3246.html")
        self.assertEqual(r["texte"], "titre + mots de l'URL")
        self.assertEqual(r["champs"]["secteur"][0], "Arts visuels")


TITRE = "Grenoble : le maire Jean Dupont annule le concert du rappeur"
RESUME = ("Sous la pression de militants, la municipalité a déprogrammé le "
          "concert prévu le 14 juin.")


class TestHistoriqueEtRapports(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "x.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        conn = sqlite3.connect(self.db)
        conn.executescript("""
            INSERT INTO communes (id, code_insee, nom) VALUES (1, '38185', 'Grenoble');
            INSERT INTO fournisseur_source (id, nom, type, categorie)
                VALUES (1, 'M', 'flux_rss', 'National');
            INSERT INTO flux (id, media_id, type, url)
                VALUES (1, 1, 'flux_rss', 'https://m.example/rss');
            """)
        conn.execute("INSERT INTO pre_sources (id, flux_id, media_id, titre, "
                     "contenu_rss, url_page, date_publication_utc) VALUES "
                     "(1, 1, 1, ?, ?, 'https://m.example/a', "
                     "'2026-06-10 08:00:00')", (TITRE, RESUME))
        conn.commit()
        conn.close()

    def tearDown(self):
        self.dossier.cleanup()

    def _lire(self, sql):
        conn = sqlite3.connect(self.db)
        try:
            return conn.execute(sql).fetchall()
        finally:
            conn.close()

    def _rapport(self, nom, *options):
        sortie_csv = os.path.join(self.dossier.name, nom + ".csv")
        rc, sortie = commun.lancer_py(
            "rapports/rapports_validation.py", "--db", self.db,
            "--rapport", nom, "--sortie", sortie_csv, *options)
        self.assertEqual(rc, 0, sortie)
        return sortie

    def test_relance_puis_extraction_seule(self):
        rc, sortie = commun.lancer_py("scoring/nlp_scoring.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        # une exécution « relance », fermée, scores rattachés
        self.assertEqual(self._lire(
            "SELECT id, nature, fin_utc IS NOT NULL, nb_cibles FROM executions"),
            [(1, "relance", 1, 1)])
        self.assertEqual(self._lire(
            "SELECT DISTINCT execution_id FROM scores"), [(1,)])
        cas = self._lire("SELECT type_entrave, consequence, date_cas, "
                         "length(description) <= 450 FROM cas")
        self.assertEqual(cas, [("Juridique et réglementaire",
                                "Annulation d'événement", "2026-06-14", 1)])
        self.assertEqual(self._lire("SELECT commune_id FROM cas_communes"), [(1,)])
        # extraction seule : nouvelle exécution, rien rescoré
        rc, sortie = commun.lancer_py("scoring/nlp_scoring.py", "--db", self.db,
                                      "--extraction-seule")
        self.assertEqual(rc, 0, sortie)
        self.assertIn("extraction refaite pour 1 candidat", sortie)
        self.assertEqual(self._lire(
            "SELECT nature FROM executions ORDER BY id"),
            [("relance",), ("extraction",)])
        self.assertEqual(self._lire("SELECT COUNT(*) FROM scores"), [(1,)])
        self.assertEqual(self._lire(
            "SELECT COUNT(DISTINCT execution_id) FROM extractions_champs"), [(2,)])
        # comparaison des deux exécutions : rien n'a changé
        sortie = self._rapport("comparaison_extractions")
        self.assertIn("cibles extraites par les deux : 1", sortie)
        self.assertRegex(sortie, r"type_entrave +1 identique")

    def test_corrections_manuelles(self):
        rc, sortie = commun.lancer_py("scoring/nlp_scoring.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        conn = sqlite3.connect(self.db)
        conn.execute("UPDATE cas SET type_entrave = 'Symbolique et "
                     "disqualification', date_dernier_affinage_utc = "
                     "'2026-11-24 10:00:00'")
        conn.commit()
        conn.close()
        sortie = self._rapport("corrections_manuelles")
        self.assertRegex(sortie, r"type_entrave +1 écrites, 1 corrigées, "
                                 r"0 confirmées ; précision observée 0 %")
        self.assertRegex(sortie, r"secteur +1 écrites, 0 corrigées, "
                                 r"1 confirmées ; précision observée 100 %")
        # relancer ne réécrit pas la correction
        rc, sortie = commun.lancer_py("scoring/nlp_scoring.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.assertEqual(self._lire("SELECT type_entrave FROM cas"),
                         [("Symbolique et disqualification",)])


if __name__ == "__main__":
    unittest.main()
