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

from cas import cas_entrave as GRILLE
from scoring import extraction_grille as EXT
from tests import commun


def extraire(titre, corps="", date="2026-06-10 08:00:00", lignes=(), url=None):
    return EXT.extraire("pre_source", titre, corps, date, url,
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

    def test_date_de_proces_ignoree(self):
        """Cas 445 : le 15 février est la date du procès."""
        for texte in (
                "Allan Brunon sera jugé le 15 février pour entrave.",
                "L'élu devra répondre, le 15 février prochain, de complicité.",
                "Il est convoqué devant le tribunal correctionnel le 15 février 2027."):
            r = extraire("Concert interrompu", texte, date="2026-11-20 08:00:00")
            self.assertEqual(r["champs"]["date_cas"][0], "2026-11-20", texte)
        r = extraire("Concert interrompu", "Le concert du 18 juillet a été "
                     "interrompu. L'élu sera jugé le 15 février 2027.",
                     date="2026-11-20 08:00:00")
        self.assertEqual(r["champs"]["date_cas"][0], "2026-07-18")
        # décision de justice sur un concert : la date du concert est gardée
        r = extraire("Concert interdit", "Le tribunal a suspendu l'arrêté "
                     "interdisant le concert du 14 juin.")
        self.assertEqual(r["champs"]["date_cas"][0], "2026-06-14")

    def test_date_audience_et_lieu_long(self):
        """Cas 350 : le lieu sépare « prévu » de la date, et la date de
        l'audience n'est pas celle du concert."""
        r = extraire("Queen Forever annulé", "Le spectacle, prévu au théâtre "
                     "antique d'Orange (Vaucluse) le 4 septembre, est annulé. "
                     "L'audience devant le tribunal administratif de Nîmes "
                     "est prévue le 27 juillet.", date="2026-07-17 12:57:50")
        self.assertEqual(r["champs"]["date_cas"][0], "2026-09-04")

    def test_date_evenement_passe_reporte(self):
        """Cas 82 : édition d'avril reportée, article de juillet."""
        r = extraire("Festival annulé", "Le festival devait initialement se "
                     "tenir du 28 avril au 2 mai avant d'être reporté.",
                     date="2026-07-03 17:53:49")
        self.assertEqual(r["champs"]["date_cas"][0], "2026-04-28")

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

    def test_homonymes_departement_du_cas(self):
        """Castres (Tarn / Aisne) avec Albi (Tarn) : celle du Tarn."""
        lignes = [(1, "81004", "Albi"), (2, "81065", "Castres"),
                  (3, "02141", "Castres")]
        r = extraire("Albi : le maire annule le concert",
                     "Le festival prévu à Castres est aussi annulé.",
                     lignes=lignes)
        noms = {c["nom"]: c for c in r["communes"]}
        self.assertEqual(noms["Albi"]["ids"], [1])
        self.assertEqual(noms["Castres"]["ids"], [2])
        self.assertIn("autres lieux du cas", noms["Castres"]["note"])

    def test_homonymes_population(self):
        """Sans autre indice, la plus peuplée si l'écart est net."""
        ref = EXT.ReferentielCommunes([(1, "81065", "Castres", 41000),
                                       (2, "02141", "Castres", 400)])
        ids, note = ref.identifiants("Castres")
        self.assertEqual(ids, [1])
        self.assertIn("plus peuplée", note)
        # écart trop faible : les deux gardées
        ref = EXT.ReferentielCommunes([(1, "38123", "Saint-Martin", 900),
                                       (2, "56240", "Saint-Martin", 600)])
        self.assertEqual(ref.identifiants("Saint-Martin")[0], [1, 2])

    def test_commune_secondaire_simple_mention_ecartee(self):
        """Une commune juste citée (« de Lyon ») n'est pas un lieu du cas ;
        « à Lyon » l'est."""
        lignes = [(1, "38185", "Grenoble"), (2, "69123", "Lyon")]
        r = extraire("Grenoble : le maire annule le concert",
                     "L'artiste, originaire de Lyon, dénonce une censure.",
                     lignes=lignes)
        self.assertEqual([c["nom"] for c in r["communes"]], ["Grenoble"])
        lignes.append((3, "38151", "Échirolles"))
        r = extraire("Grenoble : le maire annule le concert",
                     "Le concert prévu à Échirolles est maintenu.", lignes=lignes)
        self.assertEqual([c["nom"] for c in r["communes"]], ["Grenoble", "Échirolles"])

    def test_commune_secondaire_autre_departement(self):
        """Hors du département de la principale : gardée seulement si
        elle est dans le titre ou l'URL."""
        lignes = [(1, "38185", "Grenoble"), (2, "69123", "Lyon")]
        texte = "Le concert prévu à Lyon est maintenu."
        r = extraire("Grenoble : le maire annule le concert", texte,
                     lignes=lignes)
        self.assertEqual([c["nom"] for c in r["communes"]], ["Grenoble"])
        r = extraire("Grenoble : le maire annule le concert", texte,
                     lignes=lignes, url="https://ex.fr/grenoble-et-lyon-concerts")
        self.assertEqual([c["nom"] for c in r["communes"]], ["Grenoble", "Lyon"])

    def test_autre_departement_principale_homonyme(self):
        """Principale à homonymes départagée par la population (Castres
        du Tarn) : Paris, cité ailleurs, est écarté."""
        r = extraire("Castres : le maire annule la pièce",
                     "La pièce, jouée à Paris l'an dernier, est déprogrammée.",
                     lignes=[(1, "81065", "Castres", 41000),
                             (2, "02142", "Castres", 400),
                             (3, "75056", "Paris", 2100000)])
        self.assertEqual([c["nom"] for c in r["communes"]], ["Castres"])
        self.assertEqual(r["communes"][0]["ids"], [1])

    def test_debut_de_nom_seulement_apres_tournure_forte(self):
        """« Kanye West » n'est pas West-Cappel ; « à Sablé » est
        Sablé-sur-Sarthe."""
        lignes = [(1, "59657", "West-Cappel"), (2, "72264", "Sablé-sur-Sarthe")]
        r = extraire("Les concerts de Kanye West annulés",
                     "Le rappeur Kanye West ne chantera pas.", lignes=lignes)
        self.assertEqual(r["communes"], [])
        r = extraire("Subvention retirée à Sablé", lignes=lignes)
        self.assertEqual([c["nom"] for c in r["communes"]], ["Sablé-sur-Sarthe"])

    def test_nom_court_rattache_au_nom_long(self):
        """« Bagnols » est Bagnols-sur-Cèze, pas les communes Bagnols."""
        lignes = [(1, "30028", "Bagnols-sur-Cèze"), (2, "63028", "Bagnols"),
                  (3, "69017", "Bagnols")]
        r = extraire("La mairie de Bagnols-sur-Cèze supprime une subvention",
                     "Le maire de Bagnols assume. La mairie de Bagnols "
                     "parle de budget.", lignes=lignes)
        self.assertEqual([c["nom"] for c in r["communes"]], ["Bagnols-sur-Cèze"])

    def test_lieu_d_institution_ignore(self):
        """« tribunal administratif de Nîmes » n'est pas le lieu du cas."""
        lignes = [(1, "84087", "Orange"), (2, "30189", "Nîmes")]
        r = extraire("Le maire RN annule un concert",
                     "Le concert prévu à Orange est annulé. Le producteur saisit "
                     "le tribunal administratif de Nîmes. Audience au tribunal "
                     "administratif de Nîmes le 3 août ; le tribunal "
                     "administratif de Nîmes tranchera.", lignes=lignes)
        self.assertEqual([c["nom"] for c in r["communes"]], ["Orange"])

    def test_institution_dans_un_titre_seul(self):
        """Titre seul (résumé Google) : la ville du tribunal n'est pas
        retenue, même en repli."""
        r = extraire("Une mairie RN annule un concert, l'affaire bientôt devant "
                     "le tribunal administratif de Nîmes")
        self.assertEqual(r["communes"], [])

    def test_lieu_de_la_structure(self):
        """« l'association Trans Musicales de Rennes » l'emporte sur un
        « à Paris » cité au passage."""
        lignes = [(1, "35238", "Rennes"), (2, "75056", "Paris")]
        r = extraire("Un député veut supprimer les subventions des Trans Musicales",
                     "Le député vise l'association Trans Musicales de Rennes. "
                     "Le nom vient du disque Trans-Musiques, Concert à Paris.",
                     lignes=lignes)
        self.assertEqual(r["communes"][0]["nom"], "Rennes")

    def test_enumeration(self):
        """« les maires de Chartres, Caen et Tours » : les trois."""
        lignes = [(1, "28085", "Chartres"), (2, "14118", "Caen"),
                  (3, "37261", "Tours")]
        r = extraire("Les maires de Chartres, Caen et Tours demandent "
                     "l'annulation des concerts", lignes=lignes)
        self.assertEqual(sorted(c["nom"] for c in r["communes"]),
                         ["Caen", "Chartres", "Tours"])

    def test_bonus_url(self):
        """À indices égaux, la commune de l'URL l'emporte."""
        lignes = [(1, "54395", "Nancy"), (2, "86194", "Poitiers")]
        r = extraire("Un festival perd sa subvention",
                     "Le festival, à Poitiers l'an dernier, se tient à Nancy.",
                     lignes=lignes,
                     url="https://ex.fr/nancy/la-region-suspend-le-festival")
        self.assertEqual(r["communes"][0]["nom"], "Nancy")

    def test_nom_ambigu_sans_tournure_forte(self):
        """« la Saône », « de Dieudonné » ne sont pas des lieux ;
        « à Dieudonné » l'est."""
        lignes = [(1, "60196", "Dieudonné"), (2, "70000", "Saône")]
        r = extraire("Le spectacle de Dieudonné annulé",
                     "La salle au bord de la Saône refuse la date.",
                     lignes=lignes)
        self.assertEqual(r["communes"], [])
        r = extraire("Concert annulé à Dieudonné", lignes=lignes)
        self.assertEqual([c["nom"] for c in r["communes"]], ["Dieudonné"])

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
