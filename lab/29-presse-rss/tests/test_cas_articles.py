"""Tests : un seul cas par article (fusion), une ligne par article dans
un cas (lien Google remplacé), description sans copie du titre, export
des cas (URL de référence recalculée, résumé du flux), indice « même
article » des doublons, script regrouper_cas_articles."""

import csv
import datetime as dt
import os
import tempfile
import unittest

from commun import base as BASE
from commun import urls as URLS
from rapports import doublons as D
from scoring import extraction_grille as EXT
from scoring import nlp_scoring as NLP
from tests import commun

GOOGLE = "https://news.google.com/rss/articles/CBMiABC?oc=5"
PAGE = "https://www.lefigaro.fr/musique/article-20260115"
# URL de référence de la page (commun/urls.py : nettoyée, sans « www. »)
REF = URLS.url_reference(url_page=PAGE)


class TestDescription(unittest.TestCase):

    def test_titre_repete_ecarte(self):
        titre = "Un député RN veut supprimer les subventions des Trans Musicales"
        self.assertTrue(EXT.meme_que_titre(titre + " - Le Figaro", titre))
        self.assertTrue(EXT.meme_que_titre(titre + " Le Figaro", titre))  # résumé Google
        self.assertTrue(EXT.meme_que_titre(titre.upper() + " !", titre))
        self.assertFalse(EXT.meme_que_titre(
            "Le député a déposé un amendement dans le cadre du budget 2026.", titre))

    def test_description_jamais_copie_du_titre(self):
        titre = "Concert annulé à Orange"
        # premier passage = le titre : la phrase suivante est prise
        desc, conf = EXT.construire_description(
            titre, "Concert annulé à Orange. La mairie invoque le budget.", [])
        self.assertEqual((desc, conf), ("La mairie invoque le budget.", "F"))
        # rien d'autre que le titre : description vide
        self.assertEqual(EXT.construire_description(
            titre, "Concert annulé à Orange - La Provence", []), ("", ""))
        # phrase d'action identique au titre (casse, média en fin) : écartée
        desc, _ = EXT.construire_description(
            titre, "", ["Concert annulé à Orange - La Provence",
                        "Le maire a annulé le concert hommage."])
        self.assertEqual(desc, "Le maire a annulé le concert hommage.")


class TestTitreEnTete(unittest.TestCase):
    """Description qui commence par le titre puis continue (cas 290,
    454, 478, 672 de l'export du 08/12/2026) : le titre est retiré."""

    def test_titre_retire_du_debut(self):
        titre = "La Région retire sa subvention au Sakifo"
        self.assertEqual(EXT.retirer_titre_en_tete(
            "La Région retire sa subvention au Sakifo. Ce mardi, à l'unanimité, "
            "les élus ont voté.", titre),
            "Ce mardi, à l'unanimité, les élus ont voté.")
        # titre collé à la suite, sans fin de phrase ; guillemets en tête
        titre = '"Ce sont des clandestins !" Spectacle annulé'
        self.assertEqual(EXT.retirer_titre_en_tete(
            '"Ce sont des clandestins !" Spectacle annulé... La polémique enfle',
            titre), "La polémique enfle")
        # ne commence pas par le titre : inchangée
        self.assertEqual(EXT.retirer_titre_en_tete("Le maire annule.", "Concert annulé"),
                         "Le maire annule.")

    def test_description(self):
        titre = "La Région retire sa subvention au Sakifo"
        desc, _ = EXT.construire_description(
            titre, titre + ". Les élus ont voté à l'unanimité.", [])
        self.assertEqual(desc, "Les élus ont voté à l'unanimité.")


class TestTexteDesSources(unittest.TestCase):
    """Cas 454 et 478 de l'export du 08/12/2026 après rescorage."""

    TITRE = ('"Ce sont des clandestins !" Spectacle annulé, maire RN accusé de '
             'censure... La polémique enfle à Castres suite à l\'annulation '
             'd\'une pièce sur le parcours d\'un migrant')

    def test_source_qui_repete_le_titre_garde_son_texte(self):
        """Sous-titre égal au titre : seul le titre est retiré, le texte
        de la page reste (auparavant tout le texte était ignoré et la
        description tirée des mots de l'URL)."""
        r = EXT.extraire("source", self.TITRE,
                         self.TITRE + "\nLa pièce devait être jouée samedi. "
                         "Le maire a annulé la date.")
        self.assertEqual(r["texte"], "titre + texte")
        self.assertEqual(r["champs"]["description"][0], "Le maire a annulé la date.")

    def test_titre_coupe_en_plusieurs_phrases(self):
        """Titre coupé par des points de suspension : aucun morceau du
        titre dans la description."""
        desc, _ = EXT.construire_description(self.TITRE, "", [
            '"Ce sont des clandestins !" Spectacle annulé, maire RN accusé de censure...',
            "La polémique enfle à Castres suite à l'annulation d'une pièce sur "
            "le parcours d'un migrant",
            "La mairie a annulé la représentation prévue samedi."])
        self.assertEqual(desc, "La mairie a annulé la représentation prévue samedi.")

    def test_source_sans_texte(self):
        """Texte tiré de l'URL : caractères décodés, pas de description."""
        url = ("https://www.lereveildumidi.fr/expert/justice/une-mairie-annule-"
               "un-concert-hommage-%C3%A0-queen,-l-affaire-devant-le-tribunal")
        self.assertIn("hommage à queen", EXT.texte_de_l_url(url))
        r = EXT.extraire("source", "Une mairie annule un concert", "", url=url)
        self.assertEqual(r["champs"]["description"][0], "")


class TestTextesParasites(unittest.TestCase):
    """Bandeau de page, lecteur audio et cookies restés dans le contenu
    (cas 4, 119, 454, 562, 632, 714 de l'export du 08/12/2026)."""

    def test_bandeau_credit_signature_et_lecteur_audio(self):
        t = ("Le concert a été déprogrammé. Photo DDM illustration - archives - "
             "Morad Cherchari Ajouter aux sources préférées sur Google Fêtes et "
             "festivals , Gers , Concerts Publié le 21/04/2026 à 18:08 L.L. "
             "import { initETXPlayer } from 'https://player.exemple.com/p.js'; "
             "let config = { audioUrl: 'https://x/a.mp3', title: 'x' }; "
             "initETXPlayer(config); Le maire a annulé la date.")
        self.assertEqual(EXT.retirer_textes_parasites(t),
                         "Le concert a été déprogrammé. Le maire a annulé la date.")

    def test_auteur_et_l_essentiel(self):
        """« Article rédigé par » : deux mots retirés, pas le début du texte."""
        t = ("Chapô de l'article. Ajouter aux sources préférées sur Google "
             "Politique , Gard Publié le 26/06/2026 à 19:46 , mis à jour à 19:47 "
             "Article rédigé par Cécile Bodarwé Les élus ont voté la suppression.")
        self.assertEqual(EXT.retirer_textes_parasites(t),
                         "Chapô de l'article. Les élus ont voté la suppression.")
        t = ("Réfugiés et censure. Ajouter aux sources préférées sur Google "
             "Théâtre Publié le 10/06/2026 à 11:01 , mis à jour le 16/06/2026 à "
             "18:48 Article rédigé par Pauline Brassart l'essentiel Réfugiés et censure.")
        self.assertEqual(EXT.retirer_textes_parasites(t),
                         "Réfugiés et censure. Réfugiés et censure.")

    def test_credit_tiret_et_cookies(self):
        t = ("Le trio est toujours là. - Anoli_lens Ajouter aux sources "
             "préférées sur Google Musique Publié le 03/08/2026 à 06:46 "
             "Le concert a été annulé. Vous pouvez retirer votre consentement en "
             "cliquant sur « Paramétrage des cookies » en bas de page.")
        self.assertEqual(EXT.retirer_textes_parasites(t),
                         "Le trio est toujours là. Le concert a été annulé.")

    def test_franceinfo_et_legende_signee(self):
        """La légende de photo et sa date (11 mars 2023) partent avec la
        signature « (PRÉNOM NOM / AGENCE) »."""
        t = ("Pour sauvegarder cet article, connectez-vous ou créez un compte "
             "franceinfo Article rédigé par franceinfo - avec France Bleu Occitanie "
             "Radio France Publié le 19/09/2023 22:44 Temps de lecture : 1min Le "
             "rappeur Médine en concert au Havre, le 11 mars 2023. (JULIE DESBOIS / "
             "MAXPPP) La ville de Toulouse annule un concert.")
        self.assertEqual(EXT.retirer_textes_parasites(t),
                         "La ville de Toulouse annule un concert.")

    def test_france3_credits_et_partage(self):
        t = ("Le spectacle est annulé. Télévision Radio Choisir votre région Menu "
             "Choisir votre région Théâtre antique d'Orange. © Radio France - Cédric "
             "Hermel Anouk Caron Publié le vendredi 17 juillet 2026 à 14h57 Le maire "
             "s'explique. copier le lien Twitter Facebook LinkedIn Whatsapp Le groupe. "
             "© Maxppp Le préfet a interdit le concert.")
        self.assertEqual(EXT.retirer_textes_parasites(t),
                         "Le spectacle est annulé. Théâtre antique d'Orange. Le maire "
                         "s'explique. Le groupe. Le préfet a interdit le concert.")

    def test_figaro_et_fin_d_article(self):
        """Cas 150 : en-tête du Figaro retiré ; texte coupé aux
        commentaires (un article voisin donnait la date du cas)."""
        t = ("Google (ouvre un nouvel onglet) Google News (ouvre un nouvel onglet) "
             "Sujets extrême gauche Interdiction Lire dans l'app Sauvegarder Fermer "
             "Sauvegarder un article Pour sauvegarder un article vous devez être "
             "connecté, vous pourrez ainsi les consulter sur tous vos appareils. "
             "Copier le lien Lien copié Mail Facebook X Linkedin Messenger WhatsApp "
             "La préfecture a interdit la tenue ce week-end du festival antifasciste "
             "pour des risques de troubles à l'ordre public, après plusieurs semaines "
             "de polémique autour des groupes programmés par les organisateurs. "
             "16 commentaires Plus d'options La première manifestation est prévue à "
             "Nantes, le samedi 10 octobre.")
        self.assertEqual(EXT.retirer_textes_parasites(t)[:45],
                         "La préfecture a interdit la tenue ce week-end")
        self.assertNotIn("Nantes", EXT.retirer_textes_parasites(t))
        r = EXT.extraire("source", "Festival interdit à Lyon", t,
                         date_publication="2025-12-11 09:54:53")
        self.assertEqual(r["champs"]["date_cas"][0], "2025-12-13")

    def test_publie_le_sans_heure_reste(self):
        t = "Le concert est interdit, stipule l'arrêté publié le 20 septembre."
        self.assertEqual(EXT.retirer_textes_parasites(t), t)

    def test_texte_ordinaire_inchange(self):
        t = "La mairie a annulé le concert - une décision contestée. Photo du maire."
        self.assertEqual(EXT.retirer_textes_parasites(t), t)

    def test_description_sans_doublon_du_chapo(self):
        r = EXT.extraire("source", "Spectacle déprogrammé à Castres",
                         "La mairie a déprogrammé la pièce. Ajouter aux sources "
                         "préférées sur Google Théâtre Publié le 10/06/2026 à 11:01 "
                         "l'essentiel La mairie a déprogrammé la pièce.")
        self.assertEqual(r["champs"]["description"][0], "La mairie a déprogrammé la pièce.")


class TestDateDeLEvenement(unittest.TestCase):
    """Date du cas = date de l'événement visé, pas celle de la décision."""

    PUB = dt.date(2026, 7, 20)

    def date(self, texte):
        actions = [s for s in EXT.phrases(texte) if EXT.DECLENCHEUR.search(s)]
        return EXT.extraire_date(texte, actions, self.PUB)

    def test_evenement_annonce_prefere_a_la_decision(self):
        self.assertEqual(self.date("Le maire a annulé le 18 juillet le concert "
                                   "prévu le 4 septembre au Théâtre antique."),
                         ("2026-09-04", "H", "date de l'événement"))

    def test_debut_de_periode(self):
        self.assertEqual(self.date("Le festival qui devait se tenir du 4 au 6 "
                                   "septembre a été annulé.")[0], "2026-09-04")

    def test_annee_d_un_evenement_a_venir(self):
        """« prévue le 27 février » dans un article de juin : février suivant."""
        self.assertEqual(EXT.extraire_date("La pièce prévue le 27 février est "
                                           "déprogrammée.", [], dt.date(2026, 6, 11))[0],
                         "2027-02-27")

    def test_evenement_au_mois(self):
        """« prévu en février 2027 » : le 1er du mois (cas Passeport)."""
        self.assertEqual(self.date("Prévu en février 2027, le spectacle a été "
                                   "retiré de la programmation par la municipalité."),
                         ("2027-02-01", "H", "mois de l'événement"))
        self.assertEqual(self.date("La pièce qui devait avoir lieu en février a été "
                                   "déprogrammée.")[0], "2027-02-01")

    def test_ce_week_end(self):
        """Samedi de ce week-end : à venir en semaine, passé le lundi."""
        t = "Le concert est interdit ce week-end."
        self.assertEqual(EXT.extraire_date(t, [], dt.date(2025, 12, 11))[0], "2025-12-13")
        self.assertEqual(EXT.extraire_date(t, [], dt.date(2025, 12, 15))[0], "2025-12-13")

    def test_sans_annonce_date_de_la_phrase_d_action(self):
        self.assertEqual(self.date("Le maire a annulé le concert le 18 juillet."),
                         ("2026-07-18", "H", "date explicite"))


class BaseDeCas(unittest.TestCase):
    """Base au dernier schéma : une page (source 1), deux pre_sources
    de cette page (1 : lien Google résolu, 2 : flux du média)."""

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "c.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        conn = BASE.connecter(self.db)
        conn.execute("INSERT INTO fournisseur_source (id, nom) VALUES (1, 'Le Figaro')")
        conn.execute("INSERT INTO sources (id, url, url_finale, titre, contenu, media_id) "
                     "VALUES (1, ?, ?, 'Trans Musicales', 'Texte de la page.', 1)",
                     (PAGE, PAGE))
        conn.execute("INSERT INTO pre_sources (id, url_page, url_origine, titre, "
                     "contenu_rss, source_id, media_id) VALUES "
                     "(1, ?, ?, 'Trans Musicales - Le Figaro', "
                     "'Trans Musicales  Le Figaro', 1, 1)", (PAGE, GOOGLE))
        conn.execute("INSERT INTO pre_sources (id, url_page, titre, contenu_rss, "
                     "source_id, media_id) VALUES (2, ?, 'Trans Musicales', "
                     "'Résumé du flux du média.', 1, 1)", (PAGE + "?xtor=RSS",))
        conn.commit()
        self.conn = conn

    def tearDown(self):
        self.conn.close()
        self.dossier.cleanup()

    def cas(self, cas_id, *, avere=None, affine=None, lignes=()):
        self.conn.execute(
            "INSERT INTO cas (id, titre, cas_avere, origine, date_creation_utc, "
            "date_dernier_affinage_utc, type_entrave, motif, consequence, secteur) "
            "VALUES (?, ?, ?, 'pre_source', ?, ?, '(à préciser)', '(à préciser)', "
            "'(à préciser)', '(à préciser)')",
            (cas_id, f"cas {cas_id}", avere, f"2026-12-0{cas_id} 10:00:00", affine))
        for url, pid, sid in lignes:
            self.conn.execute("INSERT INTO cas_sources (cas_id, url, media_id, "
                              "source_id, pre_source_id) VALUES (?, ?, 1, ?, ?)",
                              (cas_id, url, sid, pid))
        self.conn.commit()

    def lignes(self, cas_id):
        return self.conn.execute(
            "SELECT url, pre_source_id, source_id FROM cas_sources WHERE cas_id = ? "
            "ORDER BY url", (cas_id,)).fetchall()


class TestUneLigneParArticle(BaseDeCas):

    def test_lien_google_et_page_reunis(self):
        """Ligne Google de la pre_source + ligne de la page : une seule
        ligne, URL de la page, pre_source et source gardées."""
        self.cas(1, lignes=[(GOOGLE, 1, None), (PAGE, None, 1)])
        NLP.regrouper_lignes_cas(self.conn, 1)
        self.assertEqual(self.lignes(1), [(REF, 1, 1)])

    def test_ligne_google_seule_corrigee(self):
        self.cas(1, lignes=[(GOOGLE, 1, None)])
        self.assertEqual(NLP.regrouper_lignes_cas(self.conn, 1), 1)
        # URL de la page, et la page complète la ligne
        self.assertEqual(self.lignes(1), [(REF, 1, 1)])
        self.assertEqual(NLP.regrouper_lignes_cas(self.conn, 1), 0)   # stable


class TestUnSeulCasParArticle(BaseDeCas):

    def test_cas_non_touches_fusionnes_dans_le_plus_ancien(self):
        self.cas(1, lignes=[(GOOGLE, 1, None)])
        self.cas(2, lignes=[(PAGE, 2, None)])
        self.conn.execute("INSERT INTO cas_auteurs (cas_id, nom, auteur_type) "
                          "VALUES (2, 'X', 'Élu-e')")
        self.assertEqual(NLP.fusionner_cas_article(self.conn, [1, 2]), 1)
        self.assertEqual([r[0] for r in self.conn.execute("SELECT id FROM cas")], [1])
        self.assertEqual(self.lignes(1), [(REF, 1, 1)])
        self.assertIsNone(self.conn.execute(
            "SELECT 1 FROM cas_auteurs WHERE cas_id = 2").fetchone())

    def test_cas_valide_devient_principal(self):
        self.cas(1, lignes=[(GOOGLE, 1, None)])
        self.cas(2, avere=1, lignes=[(PAGE, None, 1)])
        self.assertEqual(NLP.fusionner_cas_article(self.conn, [1, 2]), 2)
        self.assertEqual([r[0] for r in self.conn.execute("SELECT id FROM cas")], [2])

    def test_plusieurs_decisions_humaines_pas_de_fusion(self):
        self.cas(1, avere=1, lignes=[(GOOGLE, 1, None)])
        self.cas(2, affine="2026-12-05 10:00:00", lignes=[(PAGE, None, 1)])
        self.assertIsNone(NLP.fusionner_cas_article(self.conn, [1, 2]))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM cas").fetchone()[0], 2)

    def test_indice_meme_article_des_doublons(self):
        self.cas(1, lignes=[(GOOGLE, 1, None)])
        self.cas(2, lignes=[(PAGE, None, 1)])
        cas = D.charger_cas(self.conn)
        score, indices, _ = D.scorer_paire(cas[1], cas[2], set(), D._idf(cas))
        self.assertIn(("même article", 100), indices)
        self.assertEqual(score, 100)
        self.assertIn((1, 2), D.paires_candidates(cas)[0])

    def test_url_sans_article_jamais_meme_article(self):
        """Deux cas saisis avec une URL sans article en base : pas
        d'indice « même article »."""
        self.cas(1, lignes=[("https://autre.example/b", None, None)])
        self.cas(2, lignes=[("https://autre.example/c", None, None)])
        cas = D.charger_cas(self.conn)
        _, indices, _ = D.scorer_paire(cas[1], cas[2], set(), D._idf(cas))
        self.assertNotIn("même article", [i for i, _ in indices])

    def test_script_regroupement(self):
        """Repérage : rien ne change ; --appliquer : cas fusionnés,
        lignes réunies, copie de sauvegarde « _avant-regroupement »."""
        self.cas(1, lignes=[(GOOGLE, 1, None)])
        self.cas(2, lignes=[(PAGE, 2, None)])
        self.cas(3, avere=1, lignes=[("https://autre.example/a", None, None)])
        self.cas(4, avere=1, lignes=[("https://autre.example/a", None, None)])
        rc, sortie = commun.lancer_py("nettoyage/regrouper_cas_articles.py", "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        self.assertIn("1 cas fusionné", sortie)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM cas").fetchone()[0], 4)
        rc, sortie = commun.lancer_py("nettoyage/regrouper_cas_articles.py", "--db",
                                      self.db, "--appliquer")
        self.assertEqual(rc, 0, sortie)
        self.assertEqual([r[0] for r in self.conn.execute("SELECT id FROM cas ORDER BY id")],
                         [1, 3, 4])
        self.assertEqual(self.lignes(1), [(REF, 1, 1)])
        copies = os.listdir(os.path.join(self.dossier.name, "sauvegardes"))
        self.assertTrue(any(c.endswith("_avant-regroupement.db") for c in copies))


class TestExportCas(BaseDeCas):

    def test_url_reference_recalculee_et_resume(self):
        """L'export ne reprend pas le lien Google enregistré : URL de
        la page ; résumé brut du flux dans resume_rss."""
        self.cas(1, lignes=[(GOOGLE, 2, None)])
        sortie_csv = os.path.join(self.dossier.name, "export_article.csv")
        rc, sortie = commun.lancer_py("rapports/rapports_validation.py", "--db", self.db,
                                      "--rapport", "export_cas", "--sortie", sortie_csv)
        self.assertEqual(rc, 0, sortie)
        with open(os.path.join(self.dossier.name, "export_article_detail.csv"),
                  encoding="utf-8-sig", newline="") as f:
            lignes = list(csv.DictReader(f, delimiter=";"))
        self.assertEqual(lignes[0]["url_reference"], REF)
        self.assertEqual(lignes[0]["resume_rss"], "Résumé du flux du média.")
        self.assertEqual(lignes[0]["titre_article"], "Trans Musicales")
        self.assertEqual(lignes[0]["source_id"], "1")


class TestExportCasUneLigneParCas(BaseDeCas):

    def test_une_ligne_par_cas_et_doublons(self):
        """Un cas à deux articles : une ligne, valeurs des articles
        séparées par « | » ; doublons recalculés avant l'export (avis
        gardé) ; colonnes de doublons d'après cas_doublons ; détail des
        paires dans export_article_doublons.csv."""
        self.cas(1, lignes=[(GOOGLE, 2, None), ("https://autre.example/b", None, None)])
        self.cas(2, lignes=[("https://autre.example/c", None, None)])
        self.cas(3)
        self.conn.execute(
            "INSERT INTO cas_doublons (cas_id_1, cas_id_2, groupe, "
            "cas_principal_propose, score, indices, date_calcul_utc, au_seuil, avis) "
            "VALUES (1, 2, 1, 1, 82, 'même commune +25', '2026-12-08 10:00:00', 1, "
            "'doublon')")
        self.conn.commit()
        sortie_csv = os.path.join(self.dossier.name, "export_article.csv")
        rc, sortie = commun.lancer_py("rapports/rapports_validation.py", "--db", self.db,
                                      "--rapport", "export_cas", "--sortie", sortie_csv)
        self.assertEqual(rc, 0, sortie)
        with open(os.path.join(self.dossier.name, "export_article_detail.csv"),
                  encoding="utf-8-sig", newline="") as f:
            lignes = {lg["cas_id"]: lg for lg in csv.DictReader(f, delimiter=";")}
        self.assertEqual(sorted(lignes), ["1", "2", "3"])
        un = lignes["1"]
        self.assertEqual(un["nb_articles"], "2")
        self.assertEqual(un["url_reference"].split(" | "),
                         ["https://autre.example/b", REF])
        # score recalculé par doublons_probables, lancé avant l'export
        score, avis = self.conn.execute(
            "SELECT score, avis FROM cas_doublons WHERE cas_id_1 = 1 "
            "AND cas_id_2 = 2").fetchone()
        self.assertEqual(avis, "doublon")
        # table mise à jour, sans doublons_probables.csv (le détail est
        # export_article_doublons.csv)
        self.assertFalse(os.path.exists(os.path.join(self.dossier.name,
                                                     "doublons_probables.csv")))
        self.assertEqual((un["nb_doublons"], un["score_doublon_max"],
                          un["doublons_possibles"], un["avis_doublons"]),
                         ("1", str(score), f"2 ({score})", "1 doublon"))
        self.assertEqual(un["cas_principal_propose"], "1")
        self.assertEqual(lignes["2"]["doublons_possibles"], f"1 ({score})")
        self.assertEqual((lignes["3"]["nb_doublons"], lignes["3"]["nb_articles"]), ("0", "0"))
        with open(os.path.join(self.dossier.name, "export_article_doublons.csv"),
                  encoding="utf-8-sig", newline="") as f:
            paires = list(csv.DictReader(f, delimiter=";"))
        self.assertEqual([(p["cas_id_1"], p["cas_id_2"], p["score"]) for p in paires],
                         [("1", "2", str(score))])
        self.assertIn("2 cas avec des doublons possibles", sortie)
        # export simple : doublon possible et provenance
        with open(sortie_csv, encoding="utf-8-sig", newline="") as f:
            simple = {lg["cas_id"]: lg for lg in csv.DictReader(f, delimiter=";")}
        self.assertEqual((simple["1"]["doublon_possible"], simple["1"]["doublons_possibles"],
                          simple["1"]["nb_articles"], simple["3"]["doublon_possible"]),
                         ("oui", f"2 ({score})", "2", "non"))


class TestFusionDesLiensGoogle(BaseDeCas):

    def test_fusion_pre_sources_fusionne_les_cas(self):
        """Une pre_source Google fusionnée dans celle du média : leurs
        deux cas n'en font plus qu'un."""
        from polling.flux import liens_google
        self.conn.execute("UPDATE pre_sources SET source_id = NULL WHERE id = 1")
        self.cas(1, lignes=[(GOOGLE, 1, None)])
        self.cas(2, lignes=[(PAGE, 2, None)])
        liens_google.fusionner_pre_source(self.conn, 1, 2, PAGE)
        self.assertEqual([r[0] for r in self.conn.execute("SELECT id FROM cas")], [1])
        self.assertEqual(self.lignes(1), [(REF, 2, 1)])


if __name__ == "__main__":
    unittest.main()
