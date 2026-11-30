# -*- coding: utf-8 -*-
"""Tests rapports_validation.py : rapport erreurs_media
(consolidation par fournisseur puis flux, codes extraits, % échec,
première/dernière occurrence, hors fournisseur), rapport etat_medias
(une ligne par média, taux de réussite, état, période), rapport
scoring_details (score actuel et précédent du score de détection,
statut, URL d'origine), rapport comparaison_scores (modèle actuel /
précédent) et refus si tables requises absentes."""

import csv
import os
import sqlite3
import tempfile
import unittest

from tests import commun


def ajouter_score_v2(conn, pid, score, decision,
                     moteur="score_detection test (modèle n°2)"):
    """Score v2 d'une pre_source + sa décision et une contribution."""
    cur = conn.execute(
        "INSERT INTO scores (cible_type, cible_id, score, criteres, "
        "moteur_version, date_score_utc) VALUES ('pre_source', ?, ?, ?, "
        "?, '2026-11-23 10:00:00')", (pid, score, decision, moteur))
    for critere, valeurs in (("décision", decision), ("mot:annul", "+1.06")):
        conn.execute(
            "INSERT INTO scores_criteres (score_id, cible_type, cible_id, "
            "critere, valeurs, moteur_version, date_score_utc) VALUES "
            "(?, 'pre_source', ?, ?, ?, ?, '2026-11-23 10:00:00')",
            (cur.lastrowid, pid, critere, valeurs, moteur))


def peupler_journal(db):
    """Fixture : fournisseur A (National) + 2 flux, fournisseur B ;
    lectures (3 échecs 403 + 2 succès + 1 échec 429 + 1 échec sans
    média/flux) et scrapings (2 échecs 401 + 1 succès + 1 échec
    timeout)."""
    conn = sqlite3.connect(db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("INSERT INTO fournisseur_source "
                "(nom, type, categorie) VALUES ('Media A', "
                "'flux_rss', 'National')")
    conn.execute("INSERT INTO fournisseur_source "
                "(nom, type, categorie) VALUES ('Media B', "
                "'sitemap', 'Régional')")
    conn.execute("INSERT INTO flux (media_id, type, url) VALUES "
                "(1, 'flux_rss', 'https://a.example/rss')")
    conn.execute("INSERT INTO flux (media_id, type, url) VALUES "
                "(1, 'sitemap', 'https://a.example/sitemap.xml')")
    for d in ("2026-11-18 01:05:00", "2026-11-18 02:05:00",
              "2026-11-19 03:05:00"):
        conn.execute(
            "INSERT INTO journal_lectures (flux_id, media_id, "
            "date_tentative_utc, statut, diagnostic) VALUES "
            "(1, 1, ?, 'échec', 'HTTP 403 - accès refusé "
            "(anti-bot / IP bloquée / headers manquants)')", (d,))
    for d in ("2026-11-18 04:05:00", "2026-11-19 05:05:00"):
        conn.execute(
            "INSERT INTO journal_lectures (flux_id, media_id, "
            "date_tentative_utc, statut, nb_items, nb_nouveaux, "
            "nb_doublons) VALUES (1, 1, ?, 'succès', 20, 3, 17)",
            (d,))
    conn.execute(
        "INSERT INTO journal_lectures (flux_id, media_id, "
        "date_tentative_utc, statut, diagnostic) VALUES "
        "(2, 1, '2026-11-20 06:05:00', 'échec', "
        "'HTTP 429 - trop de requêtes')")
    conn.execute(
        "INSERT INTO journal_lectures (date_tentative_utc, statut, "
        "diagnostic) VALUES ('2026-11-20 07:05:00', 'échec', "
        "'Échec DNS : hôte inconnu')")
    for no, d in ((1, "2026-11-19 08:05:00"),
                  (2, "2026-11-19 08:06:00")):
        conn.execute(
            "INSERT INTO journal_scrapings (url, media_id, "
            "date_tentative_utc, statut, no_tentative, diagnostic) "
            "VALUES ('https://a.example/art1', 1, ?, 'échec', ?, "
            "'HTTP 401 - authentification requête')", (d, no))
    conn.execute(
        "INSERT INTO journal_scrapings (url, media_id, "
        "date_tentative_utc, statut, no_tentative) VALUES "
        "('https://a.example/art2', 1, '2026-11-19 09:05:00', "
        "'succès', 1)")
    conn.execute(
        "INSERT INTO journal_scrapings (url, media_id, "
        "date_tentative_utc, statut, no_tentative, diagnostic) "
        "VALUES ('https://b.example/art3', 2, "
        "'2026-11-20 10:05:00', 'échec', 1, "
        "'Délai dépassé (timeout)')")
    conn.commit()
    conn.close()


def lire_csv(chemin):
    with open(chemin, encoding="utf-8-sig", newline="") as f:
        lecteur = csv.reader(f, delimiter=";")
        entetes = next(lecteur)
        return entetes, [l for l in lecteur]


class TestRapportsValidation(unittest.TestCase):

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dossier.name, "test.db")
        rc, sortie = commun.lancer_py("data_ref/init_base.py",
                                      "--db", self.db)
        self.assertEqual(rc, 0, sortie)
        peupler_journal(self.db)

    def tearDown(self):
        self.dossier.cleanup()

    def test_erreurs_media(self):
        sortie_csv = os.path.join(self.dossier.name,
                                  "erreurs_media.csv")
        rc, sortie = commun.lancer_py(
            "rapports/rapports_validation.py", "--db", self.db,
            "--rapport", "erreurs_media", "--sortie", sortie_csv)
        self.assertEqual(rc, 0, sortie)
        entetes, lignes = lire_csv(sortie_csv)
        self.assertEqual(len(entetes), 15)
        c = {e: i for i, e in enumerate(entetes)}

        def chercher(**filtres):
            for l in lignes:
                if all(l[c[k]] == v for k, v in filtres.items()):
                    return l
            self.fail("ligne introuvable : " + repr(filtres))

        # fournisseur A, lectures de flux, HTTP 403 : 6 tentatives
        # (dont 4 échecs), 3 lignes 403, % échec de l'entité 67
        l = chercher(niveau="fournisseur", cible="lectures flux",
                     **{"code erreur": "HTTP 403"})
        self.assertEqual(l[c["fournisseur"]], "Media A")
        self.assertEqual(l[c["nb tentatives"]], "6")
        self.assertEqual(l[c["nb échecs"]], "3")
        self.assertEqual(l[c["% échec"]], "67")
        self.assertEqual(l[c["première erreur (UTC)"]],
                         "2026-11-18 01:05:00")
        self.assertEqual(l[c["dernière erreur (UTC)"]],
                         "2026-11-19 03:05:00")
        self.assertIn("accès refusé", l[c["cause racine"]])

        # niveau flux : 5 tentatives (3 échecs), % 60
        l = chercher(niveau="flux", **{"flux id": "1"})
        self.assertEqual(l[c["nb tentatives"]], "5")
        self.assertEqual(l[c["nb échecs"]], "3")
        self.assertEqual(l[c["% échec"]], "60")
        self.assertEqual(l[c["type flux"]], "flux_rss")
        self.assertEqual(l[c["URL flux"]], "https://a.example/rss")

        # ligne sans média/flux -> hors fournisseur, code DNS
        l = chercher(fournisseur="(hors fournisseur / supprimé)")
        self.assertEqual(l[c["code erreur"]], "DNS")

        # scrapings : 2 échecs HTTP 401 sur 3 tentatives, % 67
        l = chercher(cible="scrapings pages",
                     **{"code erreur": "HTTP 401"})
        self.assertEqual(l[c["nb tentatives"]], "3")
        self.assertEqual(l[c["nb échecs"]], "2")
        self.assertEqual(l[c["% échec"]], "67")

        # classement non-HTTP : timeout (Délai dépassé)
        l = chercher(fournisseur="Media B",
                     **{"code erreur": "timeout"})

        # tri : toutes les lignes fournisseur avant les lignes flux
        rangs = [0 if l[c["niveau"]] == "fournisseur" else 1
                 for l in lignes]
        self.assertEqual(rangs, sorted(rangs))

    def test_scoring_details(self):
        """Score actuel et précédent du score de détection (décision,
        critères sans la décision, modèle), statut, URL d'origine."""
        conn = sqlite3.connect(self.db)
        conn.execute(
            "INSERT INTO pre_sources (flux_id, media_id, titre, url_page, "
            "url_origine, cas_flag_reel, statut_detection) VALUES "
            "(1, 1, 'Une pre-source', 'https://a.example/a1', "
            "'https://news.google.com/rss/articles/x', 1, 'cas probable')")
        ajouter_score_v2(conn, 1, 40, "scraper", "score_detection (modèle n°1)")
        ajouter_score_v2(conn, 1, 93, "promouvoir")
        conn.commit()
        conn.close()
        sortie_csv = os.path.join(self.dossier.name, "scoring_details.csv")
        rc, sortie = commun.lancer_py(
            "rapports/rapports_validation.py", "--db", self.db,
            "--rapport", "scoring_details", "--sortie", sortie_csv)
        self.assertEqual(rc, 0, sortie)
        entetes, lignes = lire_csv(sortie_csv)
        self.assertEqual(len(entetes), 22)
        self.assertNotIn("cas candidat", entetes)
        c = {e: i for i, e in enumerate(entetes)}
        self.assertEqual(len(lignes), 1)
        ligne = lignes[0]
        self.assertEqual(ligne[c["cas avéré"]], "true")
        self.assertEqual(ligne[c["statut détection"]], "cas probable")
        self.assertEqual(ligne[c["URL d'origine (Google, flux)"]],
                         "https://news.google.com/rss/articles/x")
        self.assertEqual(ligne[c["score actuel"]], "93")
        self.assertEqual(ligne[c["décision actuelle"]], "promouvoir")
        self.assertEqual(ligne[c["critères (score actuel)"]], "mot:annul (+1.06)")
        self.assertEqual(ligne[c["score précédent"]], "40")
        self.assertEqual(ligne[c["modèle score précédent"]],
                         "score_detection (modèle n°1)")

    def test_comparaison_scores(self):
        """Modèle actuel (n°2) comparé au précédent (n°1) sur les
        cibles étiquetées."""
        conn = sqlite3.connect(self.db)
        for i, (flag, ancien, nouveau, dec) in enumerate((
                (1, 30, 93, "promouvoir"), (0, 60, 2, "écarter"),
                (1, 20, 40, "scraper"), (None, 70, 12, "scraper")), 1):
            conn.execute(
                "INSERT INTO pre_sources (id, flux_id, media_id, titre, "
                "url_page, cas_flag_reel) VALUES (?, 1, 1, ?, ?, ?)",
                (i, f"P{i}", f"https://a.example/p{i}", flag))
            ajouter_score_v2(conn, i, ancien, "scraper",
                             "score_detection (modèle n°1)")
            ajouter_score_v2(conn, i, nouveau, dec)
        conn.commit()
        conn.close()
        sortie_csv = os.path.join(self.dossier.name, "comparaison.csv")
        rc, sortie = commun.lancer_py(
            "rapports/rapports_validation.py", "--db", self.db,
            "--rapport", "comparaison_scores", "--sortie", sortie_csv)
        self.assertEqual(rc, 0, sortie)
        entetes, lignes = lire_csv(sortie_csv)
        self.assertEqual(len(lignes), 4)
        c = {e: i for i, e in enumerate(entetes)}
        self.assertEqual([lg[c["décision actuelle"]] for lg in lignes],
                         ["promouvoir", "écarter", "scraper", "scraper"])
        self.assertEqual(lignes[0][c["modèle précédent"]],
                         "score_detection (modèle n°1)")
        self.assertIn("4 cible(s) scorée(s), dont 4 avec un score d'un "
                      "modèle précédent", sortie)
        self.assertRegex(sortie, r"scraper +-> promouvoir +: 1")
        # 3 étiquetées dont 2 cas : le nouveau classe parfaitement, pas
        # l'ancien (le non-cas avait 60, au-dessus des cas)
        self.assertIn("3 étiquetée(s) dont 2 cas ; AUC modèle actuel 1.0 ; sur "
                      "les 3 scorées par les deux modèles : précédent 0.0, "
                      "actuel 1.0", sortie)
        self.assertRegex(sortie, r"actuel +hors « écarter » +: 2 retenue\(s\), "
                                 r"précision 100 %, rappel 100 %")
        self.assertRegex(sortie, r"précédent +hors « écarter » +: 3 retenue\(s\), "
                                 r"précision 67 %, rappel 100 %")

    def test_comparaison_un_seul_modele(self):
        """Sans modèle précédent : seul le modèle actuel est évalué."""
        conn = sqlite3.connect(self.db)
        for i, (flag, v2) in enumerate(((1, 90), (0, 3)), 1):
            conn.execute(
                "INSERT INTO pre_sources (id, flux_id, media_id, titre, "
                "url_page, cas_flag_reel) VALUES (?, 1, 1, 't', ?, ?)",
                (i, f"https://a.example/q{i}", flag))
            ajouter_score_v2(conn, i, v2, "promouvoir" if v2 > 50 else "écarter")
        conn.commit()
        conn.close()
        rc, sortie = commun.lancer_py(
            "rapports/rapports_validation.py", "--db", self.db,
            "--rapport", "comparaison_scores", "--sortie",
            os.path.join(self.dossier.name, "c.csv"))
        self.assertEqual(rc, 0, sortie)
        self.assertIn("dont 0 avec un score d'un modèle précédent", sortie)
        self.assertIn("2 étiquetée(s) dont 1 cas ; AUC modèle actuel 1.0", sortie)
        self.assertNotIn("précédent  ", sortie)

    def test_etat_medias(self):
        conn = sqlite3.connect(self.db)
        # média C : tout réussit -> « bon », avec 1 article et 1 cas validé
        conn.execute("INSERT INTO fournisseur_source (nom, type, categorie) "
                     "VALUES ('Media C', 'flux_rss', 'Régional')")
        conn.execute("INSERT INTO flux (media_id, type, url) VALUES "
                     "(3, 'flux_rss', 'https://c.example/rss')")
        conn.execute(
            "INSERT INTO journal_lectures (flux_id, media_id, "
            "date_tentative_utc, statut, nb_nouveaux) VALUES "
            "(3, 3, '2026-11-21 10:00:00', 'succès', 4)")
        conn.execute(
            "INSERT INTO journal_scrapings (url, media_id, "
            "date_tentative_utc, statut, statut_contenu) VALUES "
            "('https://c.example/a', 3, '2026-11-21 10:05:00', 'succès', "
            "'complet')")
        pid = conn.execute(
            "INSERT INTO pre_sources (url_page, titre, media_id, statut_detection) "
            "VALUES ('https://c.example/a', 'Concert annulé', 3, "
            "'cas probable')").lastrowid
        cas_id = conn.execute(
            "INSERT INTO cas (titre, type_entrave, motif, consequence, "
            "secteur, statut) VALUES ('Concert annulé', '(à préciser)', "
            "'(à préciser)', '(à préciser)', 'Musique', 'validé')").lastrowid
        conn.execute("INSERT INTO cas_sources (cas_id, url, pre_source_id) "
                     "VALUES (?, 'https://c.example/a', ?)", (cas_id, pid))
        # média D : jamais lu -> « sans activité »
        conn.execute("INSERT INTO fournisseur_source (nom) VALUES ('Media D')")
        conn.commit()
        conn.close()

        sortie_csv = os.path.join(self.dossier.name, "etat_medias.csv")
        rc, sortie = commun.lancer_py(
            "rapports/rapports_validation.py", "--db", self.db,
            "--rapport", "etat_medias", "--sortie", sortie_csv)
        self.assertEqual(rc, 0, sortie)
        entetes, lignes = lire_csv(sortie_csv)
        c = {e: i for i, e in enumerate(entetes)}
        par_nom = {l[c["fournisseur"]]: l for l in lignes}
        self.assertEqual(set(par_nom), {"Media A", "Media B", "Media C",
                                        "Media D"})
        # A : flux 2 / 6 (33 %), pages 1 / 3 (33 %) -> mauvais
        a = par_nom["Media A"]
        self.assertEqual(a[c["état"]], "mauvais")
        self.assertEqual(a[c["lectures de flux"]], "6")
        self.assertEqual(a[c["lectures réussies"]], "2")
        self.assertEqual(a[c["% réussite flux"]], "33")
        self.assertEqual(a[c["nouveaux articles lus"]], "6")
        self.assertEqual(a[c["pages lues"]], "1")
        self.assertEqual(a[c["flux actifs"]], "2")
        # B : aucune lecture de flux, page 0 / 1 -> mauvais, taux flux vide
        self.assertEqual(par_nom["Media B"][c["% réussite flux"]], "")
        self.assertEqual(par_nom["Media B"][c["% réussite pages"]], "0")
        # C : bon, cas validé compté via l'article
        m = par_nom["Media C"]
        self.assertEqual(m[c["état"]], "bon")
        self.assertEqual(m[c["pages complètes"]], "1")
        self.assertEqual(m[c["articles retenus"]], "1")
        self.assertEqual((m[c["cas"]], m[c["cas validés"]]), ("1", "1"))
        self.assertEqual(par_nom["Media D"][c["état"]], "sans activité")
        # ordre : bon d'abord, sans activité à la fin
        self.assertEqual(lignes[0][c["fournisseur"]], "Media C")
        self.assertEqual(lignes[-1][c["fournisseur"]], "Media D")
        self.assertIn("[ÉTAT DES MÉDIAS] 1 bon, 0 partiel, 2 mauvais", sortie)

        # période : à partir du 21/11, A et B n'ont plus d'activité
        rc, sortie = commun.lancer_py(
            "rapports/rapports_validation.py", "--db", self.db,
            "--rapport", "etat_medias", "--sortie", sortie_csv,
            "--depuis", "2026-11-21")
        self.assertEqual(rc, 0, sortie)
        _, lignes = lire_csv(sortie_csv)
        etats = {l[c["fournisseur"]]: l[c["état"]] for l in lignes}
        self.assertEqual(etats["Media A"], "sans activité")
        self.assertEqual(etats["Media C"], "bon")

    def test_refus_table_absente(self):
        conn = sqlite3.connect(self.db)
        conn.execute("DROP TABLE journal_scrapings")
        conn.commit()
        conn.close()
        rc, sortie = commun.lancer_py(
            "rapports/rapports_validation.py", "--db", self.db,
            "--rapport", "erreurs_media")
        self.assertEqual(rc, 1)
        self.assertIn("[REFUS]", sortie)
        self.assertIn("journal_scrapings", sortie)


if __name__ == "__main__":
    unittest.main()
