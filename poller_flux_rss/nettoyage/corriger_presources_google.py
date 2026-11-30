# -*- coding: utf-8 -*-
"""
corriger_presources_google.py v1.2 — liens Google actualités restés en base
==========================================================================

DFG libertés culturelles. Rattrapage des articles venus de Google
actualités dont le lien n'a pas été résolu à la collecte (anciennes
lignes, résolution désactivée : google_news.activer = false, échecs
répétés). Le poller résout lui-même les liens avant de scraper ; ce
script traite le stock d'un coup. Trois étapes, dans cet ordre :

  1. pages « Google Actualités » : les SOURCES dont l'URL est un lien
     de redirection Google (page de Google scrapée à la place de
     l'article) sont supprimées avec leurs scores ; leurs pre_sources
     et cas_sources sont détachés, la pre_source sera re-scrapée sur
     l'URL de l'article une fois son lien résolu ;
  2. résolution des liens des pre_sources (news.google.com et domaines
     nationaux news.google.fr...) :
       url_origine = le lien Google (gardé s'il était déjà rempli) ;
       url_page    = l'URL de l'article ; url_norm recalculée ;
       fournisseur = celui du domaine, créé au besoin
                     (collecte.base.media_pour_url) ;
  3. rattachement : les pre_sources et sources dont l'URL est déjà
     celle de l'article mais qui restent rangées sous le fournisseur
     « Google » sont rattachées au fournisseur de leur domaine.

Résolution par collecte/google_news.py (décodage hors ligne des anciens
liens CBMi, sinon signature + requête batchexecute). Les liens non
résolus restent inchangés : RELANCEZ le script, ils seront retentés
(plafond --max par exécution pour ménager Google).

Doublons (même URL nettoyée déjà présente dans une autre pre_source ou
une source) : par défaut seulement listés ; avec --supprimer-doublons
supprimés, sauf si un cas les référence (cas_sources : gardés et
listés).

--reperage compte tout sans rien modifier ni accéder au réseau.
Historique des versions : docs/historique-versions.md.

Usage :
  uv run python nettoyage/corriger_presources_google.py --reperage
  uv run python nettoyage/corriger_presources_google.py [--max 100] [--delai 0.5] [--supprimer-doublons]
"""

import argparse
import os
import sqlite3
import sys
import time
from urllib.parse import urlsplit

# Lancement comme fichier (uv run python nettoyage/corriger_presources_google.py) : la
# racine du dépôt est ajoutée au chemin de recherche des imports
# (« from commun import ... »). Inutile avec : uv run python -m nettoyage.corriger_presources_google
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from collecte import base as BASE
from collecte import google_news as GOOGLE_NEWS
from commun import chemins as CHEMINS
from commun import journal as JOURNAL

VERSION = "v1.2"
from commun import urls as URLS


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def resoudre_chemin_base(chemin):
    """Chemin relatif résolu depuis la racine du dépôt, puis depuis
    le répertoire courant (commun/chemins.py). Retourne
    (chemin_effectif, existe, essais)."""
    return CHEMINS.resoudre_chemin_base(chemin)


def verifier_base(conn, chemin):
    """Refuse (sortie du programme) une base sans pre_sources ou sans
    les colonnes d'URL url_origine / url_norm."""
    tables = {t for (t,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    if "pre_sources" not in tables:
        log(f"[REFUS] {chemin} : pas de table pre_sources "
            f"(schéma trop ancien). Lancez d'abord : "
            f"uv run python data_ref/maj_base.py --db \"{chemin}\"")
        sys.exit(1)
    colonnes = {r[1] for r in conn.execute(
        "PRAGMA table_info(pre_sources)")}
    manquantes = {"url_origine", "url_norm"} - colonnes
    if manquantes:
        log(f"[REFUS] {chemin} : pre_sources."
            f"{', '.join(sorted(manquantes))} absent(s) (schéma < v11). "
            f"Lancez d'abord : uv run python data_ref/maj_base.py "
            f"--db \"{chemin}\"")
        sys.exit(1)


def maj(conn, pid, url_finale, url_google):
    """Url_page = cible finale, url_norm = cible nettoyée,
    url_origine = lien google si vide, fournisseur = celui du domaine
    de la cible (créé au besoin)."""
    media = BASE.media_pour_url(conn, url_finale, None)
    conn.execute(
        "UPDATE pre_sources SET url_page = ?, url_norm = ?, "
        "url_origine = COALESCE(url_origine, ?), "
        "media_id = COALESCE(?, media_id) WHERE id = ?",
        (url_finale, URLS.normaliser_url(url_finale), url_google, media, pid))


def sources_google(conn):
    """Sources dont l'URL est un lien de redirection Google (page
    « Google Actualités » scrapée à la place de l'article)."""
    return [(sid, url) for sid, url in conn.execute(
        "SELECT id, url FROM sources WHERE url LIKE 'https://news.google.%' "
        "ORDER BY id") if GOOGLE_NEWS.est_lien_google(url)]


def purger_sources_google(conn, lignes):
    """Supprime ces sources : pre_sources et cas_sources détachés
    (le cas reste, relié à sa pre_source), scores (et leurs critères
    par cascade) et champs extraits (extractions_champs) supprimés ;
    journal_scrapings garde la tentative (lien remis à NULL par la
    clé étrangère). Retourne le nombre de sources supprimées."""
    for sid, _url in lignes:
        conn.execute("UPDATE pre_sources SET source_id = NULL WHERE source_id = ?",
                     (sid,))
        conn.execute("UPDATE cas_sources SET source_id = NULL WHERE source_id = ?",
                     (sid,))
        for table in ("scores_criteres", "scores",
                      "extractions_champs"):
            conn.execute(f"DELETE FROM {table} WHERE cible_type = 'source' "
                         "AND cible_id = ?", (sid,))
        conn.execute("UPDATE cas_champs_auto SET cible_type = NULL, cible_id = NULL "
                     "WHERE cible_type = 'source' AND cible_id = ?", (sid,))
        conn.execute("DELETE FROM sources WHERE id = ?", (sid,))
    return len(lignes)


def a_rattacher(conn):
    """(table, id, url) des pre_sources et sources rangées sous le
    fournisseur « Google » alors que leur URL est l'URL finale."""
    google = conn.execute(
        "SELECT id FROM fournisseur_source WHERE nom = 'Google'").fetchone()
    if not google:
        return []
    lignes = []
    for table, colonne in (("pre_sources", "url_page"), ("sources", "url")):
        for i, url in conn.execute(
                f"SELECT id, {colonne} FROM {table} WHERE media_id = ? "
                f"AND {colonne} IS NOT NULL AND {colonne} != ''", (google[0],)):
            if not GOOGLE_NEWS.est_lien_google(url):
                lignes.append((table, i, url))
    return lignes


def rattacher_medias(conn, lignes):
    """Rattache chaque ligne au fournisseur de son domaine (créé au
    besoin). Retourne le nombre de lignes rattachées."""
    nb = 0
    for table, i, url in lignes:
        media = BASE.media_pour_url(conn, url, None, creer=True)
        if media:
            conn.execute(f"UPDATE {table} SET media_id = ? WHERE id = ?", (media, i))
            nb += 1
    return nb


def appliquer(conn, lignes, resolutions, supprimer_doublons=False):
    """Écrit les résolutions {pid: url_finale} des lignes
    [(pid, lien_google)]. Une URL finale déjà connue (même url_norm
    dans une autre pre-source ou une source) est un doublon : listé,
    ou supprimé avec l'option (sauf si un cas le référence).
    Retourne (nb corrigées, nb doublons, nb supprimées)."""
    cas_pre = {r[0] for r in conn.execute(
        "SELECT DISTINCT pre_source_id FROM cas_sources "
        "WHERE pre_source_id IS NOT NULL")}
    nb_maj = nb_doublons = nb_suppr = 0
    for pid, url_google in lignes:
        finale = resolutions.get(pid)
        if not finale:
            continue
        cle = URLS.normaliser_url(finale)
        # même flux et même url_page compte aussi (contrainte
        # UNIQUE (flux_id, url_page) ; url_norm parfois vide)
        existante = conn.execute(
            "SELECT 1 FROM pre_sources WHERE id != ? AND (url_norm = ? OR "
            "(url_page = ? AND flux_id = (SELECT flux_id FROM pre_sources "
            "WHERE id = ?))) LIMIT 1", (pid, cle, finale, pid)).fetchone() is not None
        existante = existante or conn.execute(
            "SELECT 1 FROM sources WHERE url_norm = ? LIMIT 1",
            (cle,)).fetchone() is not None
        if existante:
            nb_doublons += 1
            if supprimer_doublons and pid not in cas_pre:
                conn.execute("DELETE FROM pre_sources WHERE id = ?",
                             (pid,))
                nb_suppr += 1
            else:
                log(f"  doublon conservé, id={pid} : "
                    f"URL finale déjà en base -> {finale}")
            continue
        maj(conn, pid, finale, url_google)
        nb_maj += 1
    return nb_maj, nb_doublons, nb_suppr


def parser_arguments():
    """Options de la ligne de commande (voir --help)."""
    ap = argparse.ArgumentParser(
        description="Résoudre les liens de redirection Google des "
                    "pre-sources existantes : url_origine = lien "
                    "google, url_page = URL finale.")
    ap.add_argument("--version", action="version",
                    version=f"corriger_presources_google.py {VERSION}")
    ap.add_argument("--db",
                    default=CHEMINS.BASE_DEFAUT,
                    help="base SQLite (défaut : "
                         "output/libertes_culturelles.db)")
    ap.add_argument("--max", type=int, default=100,
                    help="corrections par exécution (défaut 100 ; "
                         "relancez pour traiter la suite)")
    ap.add_argument("--delai", type=float, default=0.5,
                    help="délai en s entre deux signatures (0.5)")
    ap.add_argument("--supprimer-doublons", action="store_true",
                    help="supprimer les pre-sources dont l'URL "
                         "finale existe déjà ailleurs (sinon : "
                         "listées seulement)")
    ap.add_argument("--reperage", action="store_true",
                    help="compter les liens google sans rien "
                         "modifier ni accéder au réseau")
    return ap.parse_args()


def ouvrir_base(chemin_demande):
    """Connexion à la base (clés étrangères actives), après contrôle de
    ses colonnes ; sortie du programme si elle est introuvable."""
    chemin, existe, essais = resoudre_chemin_base(chemin_demande)
    if not existe:
        log("[REFUS] base introuvable. Emplacements essayés : "
            + " ; ".join(os.path.abspath(c) for c in essais))
        sys.exit(1)
    if os.path.abspath(chemin) != os.path.abspath(chemin_demande):
        log(f"[INFO] base résolue : {os.path.abspath(chemin)}")

    conn = sqlite3.connect(chemin, timeout=30)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    verifier_base(conn, chemin)
    return conn, chemin


def resoudre_liens(lignes, delai):
    """URL de l'article de chaque lien Google [(pre_source id, lien)] :
    décodage hors ligne des anciens liens CBMi, sinon signature lue page
    par page (pause de `delai` secondes entre deux lectures) puis UNE
    requête batchexecute pour tous. Retourne {pre_source id: URL} ; les
    liens non résolus sont absents."""
    resous_hors_ligne, a_signer = [], []
    for pid, url in lignes:
        u = GOOGLE_NEWS.decoder_url_google(url)     # vieux liens CBMi : base64
        if u and not GOOGLE_NEWS.est_hote_google_news(urlsplit(u).hostname):
            resous_hors_ligne.append((pid, u, url))
        else:
            art_id = GOOGLE_NEWS.identifiant_article_google(url)
            if art_id:
                a_signer.append((pid, art_id, url))

    resolutions = {pid: u for pid, u, _ in resous_hors_ligne}

    # signatures : GET un par un, puis UN seul POST batchexecute
    if a_signer:
        log(f"  résolution de {len(a_signer)} lien(s) chiffré(s) "
            f"(signature + batchexecute, délai {delai}s)...")
    items = []
    suivi = JOURNAL.Progression("signatures google", len(a_signer),
                                intervalle_s=20)
    for k, (pid, art_id, url) in enumerate(a_signer):
        suivi.avancer()
        if items:
            time.sleep(max(0.0, delai))
        params = GOOGLE_NEWS.signature_google(art_id, url)
        if params:
            items.append((k, art_id, params[1], params[0]))
    suivi.terminer()
    paires = GOOGLE_NEWS.requete_batchexecute(items) if items else {}
    for k, (pid, art_id, url) in enumerate(a_signer):
        u = (paires.get(str(k)) or "").strip()
        if u.startswith("http") and not GOOGLE_NEWS.est_hote_google_news(
                urlsplit(u).hostname):
            resolutions[pid] = u
    return resolutions


def main():
    """Ligne de commande : options dans --help, usage dans l'en-tête du module."""
    for flux_sortie in (sys.stdout, sys.stderr):   # Windows : accents
        try:
            flux_sortie.reconfigure(encoding="utf-8",
                                     errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    args = parser_arguments()
    JOURNAL.configurer("nettoyage")

    conn, chemin = ouvrir_base(args.db)

    # étape 1 : pages « Google Actualités » scrapées à tort
    sources_g = sources_google(conn)
    log(f"[GOOGLE SOURCES] {len(sources_g)} source(s) scrapée(s) sur un lien "
        "de redirection Google (page « Google Actualités »)")
    if sources_g and not args.reperage:
        nb = purger_sources_google(conn, sources_g)
        conn.commit()
        log(f"  [OK] {nb} source(s) supprimée(s) ; leurs pre_sources seront "
            "re-scrapées sur l'URL de l'article")

    lignes = [(pid, u) for pid, u in conn.execute(
        "SELECT id, url_page FROM pre_sources WHERE url_page LIKE "
        "'https://news.google.%' ORDER BY id") if GOOGLE_NEWS.est_lien_google(u)]
    log(f"[GOOGLE PRE-SOURCES] {len(lignes)} lien(s) de redirection "
        f"google encore en url_page sur {chemin}")
    if args.reperage:
        for u in [u for _, u in lignes[:3]]:
            log(f"    ex. : {u}")
        log(f"[GOOGLE MÉDIAS] {len(a_rattacher(conn))} article(s) rangé(s) "
            "sous « Google » à rattacher au média de leur domaine")
        log("[REPÉRAGE] rien n'a été modifié.")
        conn.close()
        return
    if not lignes:
        rattacher_et_fermer(conn)
        return

    lignes = lignes[:max(1, args.max)]
    resolutions = resoudre_liens(lignes, args.delai)
    nb_non_resolus = len(lignes) - len(resolutions)

    nb_maj, nb_doublons, nb_suppr = appliquer(
        conn, lignes, resolutions, args.supprimer_doublons)
    conn.commit()
    log(f"[OK] {nb_maj} pre-source(s) corrigée(s) "
        f"(url_page = cible, url_origine = lien google), "
        f"{nb_doublons} doublon(s) dont {nb_suppr} supprimé(s) "
        f"(option), {nb_non_resolus} non résolu(s) ce passage.")
    restant = conn.execute(
        "SELECT COUNT(*) FROM pre_sources WHERE url_page LIKE "
        "'https://news.google.%'").fetchone()[0]
    if restant:
        log(f"  il reste {restant} lien(s) google en url_page : "
            f"relancez ce script (plafond --max par exécution).")
    rattacher_et_fermer(conn)


def rattacher_et_fermer(conn):
    """Étape 3 : rattachement au média du domaine, puis
    fermeture de la base."""
    lignes = a_rattacher(conn)
    nb = rattacher_medias(conn, lignes)
    conn.commit()
    log(f"[GOOGLE MÉDIAS] {nb} article(s) rattaché(s) au média de leur "
        "domaine (au lieu de « Google »)")
    conn.close()


if __name__ == "__main__":
    main()
