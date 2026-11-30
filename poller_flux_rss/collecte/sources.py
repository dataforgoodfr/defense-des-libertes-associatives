# -*- coding: utf-8 -*-
"""Scraping d'un article vers la table sources : lecture de la page,
insertion ou mise à jour de la source, liaison des pre_sources de
même URL, score de détection, journaux ; politesse envers les sites
(délai minimum entre deux pages d'un même site)."""

import sys
import time

from scoring import nlp_scoring as NLP_SCORING
from commun import urls as URLS
from collecte import google_news, pages
from collecte.parametres import CONFIG
from collecte.outils import (ErreurFlux, date_sql, log, maintenant,
    normaliser_url_article, texte_propre)
from collecte.google_news import est_lien_google
from collecte.pages import temporisation_aleatoire
from collecte.base import trouver_media
from collecte.journaux import (journaliser_erreur, journaliser_scraping,
    journaliser_tentative_scrape)
from collecte.detection import scorer_pendant_collecte, tracer_detection


def lier_pre_sources(conn, s_id, url):
    """Complète pre_sources.source_id pour toutes les pre_sources de
    cette URL (clé url_norm indexée). Retourne le nombre de liens."""
    cle = normaliser_url_article(url)
    if not cle:
        return 0
    return conn.execute(
        "UPDATE pre_sources SET source_id = ? "
        "WHERE source_id IS NULL AND url_norm = ?",
        (s_id, cle)).rowcount


def _rang_statut(statut):
    """Hiérarchie de qualité d'un contenu scrapé (garde-fou) :
    complet (2) > coupé paywall (1) > échec extraction (0)."""
    if statut == "complet":
        return 2
    if statut and "paywall" in statut:
        return 1
    return 0


def marquer_disparue(conn, url):
    """404/410 sur une source déjà en base : marque disparu_utc
    (la source n'est PAS supprimée ; disparition réversible)."""
    cle = normaliser_url_article(url)
    if not cle:
        return
    for (identifiant,) in conn.execute(
            "SELECT id FROM sources WHERE url_norm = ?",
            (cle,)).fetchall():
        if identifiant:
            conn.execute(
                "UPDATE sources SET disparu_utc = COALESCE("
                "disparu_utc, ?) WHERE id = ?",
                (date_sql(maintenant()), identifiant))
            conn.commit()   # échec de scraping : rien d'autre ne
            # committera ce passage pour cette URL
            log(f"    [DISPARUE ?] page en 404/410, source "
                f"marquée : {url[:80]}", file=sys.stderr)
            return


# heure du dernier accès à chaque site (domaine de l'URL)
_DERNIER_ACCES_SITE = {}


def attendre_site(url, delai_min_s):
    """Attend, si besoin, que delai_min_s secondes se soient écoulées
    depuis la dernière page demandée au même site, puis note l'accès."""
    site = URLS.domaine(url) or url
    ecoule = time.time() - _DERNIER_ACCES_SITE.get(site, 0)
    if delai_min_s and ecoule < delai_min_s:
        attente = delai_min_s - ecoule
        log(f"    [TEMPO] même site ({site}) : pause de {attente:.1f} s")
        time.sleep(attente)
    _DERNIER_ACCES_SITE[site] = time.time()


def scraper_vers_source(conn, url, media_id=None, media_nom="",
                        provenance="polling", etat=None,
                        pre_source_id=None):
    """Scrape une page et l'écrit dans sources (INSERT ou re-scrape :
    le plus récent gagne), lie les pre_sources de même URL, journalise
    (CSV + journal_scrapings en base, une ligne PAR tentative avec
    no_tentative). Erreur -> file etat['pages_en_erreur'] (retentée,
    abandon après max_echecs_avant_abandon). Retourne True si une
    source existe maintenant pour cette URL."""
    cfg = CONFIG["scraping"]
    if est_lien_google(url):
        # jamais de scraping d'un lien de redirection Google
        # (on obtiendrait la page « Google Actualités ») : résolu
        # d'abord, sinon refusé (retenté plus tard)
        finale = google_news.resoudre_lien_google(url)
        if not finale:
            log(f"    [GOOGLE NON RÉSOLU] {media_nom} : lien de redirection "
                f"Google, page non scrapée (retentée plus tard) : {url[:90]}")
            return False
        log(f"    [GOOGLE] lien résolu -> {finale}")
        url = finale
    file_err = (etat or {}).setdefault("pages_en_erreur", {})
    info = file_err.get(url, {})
    if info.get("abandonne"):
        log(f"    [ABANDONNÉE] {url[:80]}", file=sys.stderr)
        return False
    temporisation_aleatoire(cfg.get("delai_avant_scrape_s_min", 1.0),
                            cfg.get("delai_avant_scrape_s_max", 3.0),
                            raison="avant scrape de page")
    attendre_site(url, cfg.get("delai_min_meme_site_s", 20))
    t0_scrape = time.time()
    try:
        page = pages.parser_page(url, media_nom or None)
    except ErreurFlux as e:
        journaliser_tentative_scrape(conn, url, media_id=media_id,
                                     statut="échec",
                                     pre_source_id=pre_source_id,
                                     duree_s=round(
                                         time.time() - t0_scrape, 2),
                                     diagnostic=e.diagnostic)
        if e.code_http in (404, 410):
            marquer_disparue(conn, url)
        echecs = info.get("echecs", 0) + 1
        abandon = echecs >= cfg.get("max_echecs_avant_abandon", 5)
        file_err[url] = {"média": media_nom, "echecs": echecs,
                         "derniere_erreur": e.diagnostic,
                         "abandonne": abandon}
        log(f"    [ERREUR SCRAPING PAGE] {media_nom} : "
            f"{e.diagnostic}", file=sys.stderr)
        log(f"      URL : {url} (tentative {echecs}"
            f"{' ABANDON' if abandon else ', sera retentée'})",
            file=sys.stderr)
        journaliser_erreur({"média": media_nom, "url": url}, e,
                           cible="page détail")
        journaliser_scraping(media_nom, url,
                             f"erreur : {e.diagnostic}", 0)
        return False
    if not page["titre"]:
        # titre introuvable dans la page : celui du flux
        # (pre_source de même URL), pour que le score et la revue
        # disposent au moins du titre
        ligne = conn.execute(
            "SELECT titre FROM pre_sources WHERE (id = ? OR url_norm = ?) "
            "AND COALESCE(titre, '') != '' ORDER BY id LIMIT 1",
            (pre_source_id, normaliser_url_article(url))).fetchone()
        if ligne:
            page["titre"] = texte_propre(ligne[0])
            page["taille_titre"] = len(page["titre"])
    # média : celui de la pre_source, sinon déduit du domaine
    if media_id is None:
        media_id = trouver_media(conn, page["média"], url)
    # une source existe-t-elle déjà pour cette URL (clé normalisée) ?
    s_id = None
    notes = []
    liens = 0
    cle = normaliser_url_article(url)
    ligne = conn.execute("SELECT id FROM sources WHERE url_norm = ? "
                         "ORDER BY id LIMIT 1", (cle,)).fetchone()
    if ligne:
        s_id = ligne[0]
    if s_id is not None:
        # ---- re-scrape : garde-fou qualité ----
        ancien = conn.execute(
            "SELECT statut, titre, sous_titre, contenu, taille_titre, "
            "taille_sous_titre, taille_contenu, a_rescraper "
            "FROM sources WHERE id = ?", (s_id,)).fetchone()
        ancien_statut = (ancien[0] or "") if ancien else ""
        if (_rang_statut(page["statut"])
                < _rang_statut(ancien_statut)):
            # la nouvelle extraction est MOINS bonne (durcissement
            # d'accès, page cassée/vide) : on ne remplace PAS le
            # contenu de qualité déjà en base ; la dégradation est
            # tracée dans journal_scrapings.diagnostic
            notes.append(
                f"contenu conservé : ancien « {ancien_statut} » "
                f"gardé, nouveau « {page['statut']} » écarté")
            titre, sous_titre = ancien[1], ancien[2]
            contenu, statut = ancien[3], ancien_statut
            taille_titre = ancien[4] or 0
            taille_sous_titre = ancien[5] or 0
            taille_contenu = ancien[6] or 0
        else:
            titre = page["titre"]
            sous_titre = page["sous_titre"]
            contenu = page["contenu"]
            statut = page["statut"]
            taille_titre = page["taille_titre"]
            taille_sous_titre = page["taille_sous_titre"]
            taille_contenu = page["taille_contenu"]
        paywall = 1 if statut == "coupé (paywall)" else 0
        if ancien and ancien[7]:
            # demandé explicitement (a_rescraper) : c'est fait
            notes.append("re-scrape demandé (a_rescraper) : effectué")
        conn.execute(
            "UPDATE sources SET media_id = ?, "
            "date_scraping_utc = ?, titre = ?, sous_titre = ?, "
            "contenu = ?, statut = ?, taille_titre = ?, "
            "taille_sous_titre = ?, taille_contenu = ?, "
            "paywall = ?, "
            # provenance : jamais écrasée (--urls manuel vs poller)
            "provenance = COALESCE(NULLIF(provenance, ''), ?), "
            # ---- identification : mises à jour à CHAQUE
            # scrape réussi, sans écraser une valeur acquise par
            # une tentative vide (NULLIF/COALESCE) ----
            "url_finale = COALESCE(NULLIF(url_finale, ''), "
            "NULLIF(?, '')), "
            "url_canonique = COALESCE(NULLIF(url_canonique, ''), "
            "NULLIF(?, '')), "
            "og_url = COALESCE(NULLIF(og_url, ''), NULLIF(?, '')), "
            "id_editeur = COALESCE(NULLIF(id_editeur, ''), "
            "NULLIF(?, '')), "
            "date_publication_page = COALESCE("
            "date_publication_page, NULLIF(?, '')), "
            "date_modification_page = COALESCE("
            "date_modification_page, NULLIF(?, '')), "
            "est_live = COALESCE(NULLIF(est_live, ''), "
            "NULLIF(?, '')), "
            # la page a répondu : plus disparue ; re-scrape demandé :
            # demandé soldé
            "disparu_utc = NULL, a_rescraper = 0 "
            "WHERE id = ?",
            (media_id, page["date_scraping"][:19],
             titre, sous_titre, contenu, statut,
             taille_titre, taille_sous_titre, taille_contenu,
             paywall, provenance,
             page["url_finale"], page["url_canonique"],
             page["og_url"], page["id_editeur"],
             page["date_publication_page"],
             page["date_modification_page"], page["est_live"],
             s_id))
        # re-scrape -> nouveau score SEULEMENT si le
        # contenu a changé (sinon l'historique scores se remplirait
        # d'identiques à chaque re-scrape)
        if (titre, sous_titre, contenu) != (ancien[1], ancien[2],
                                            ancien[3]):
            r = scorer_pendant_collecte(
                NLP_SCORING.scorer_source, conn, s_id,
                titre, sous_titre, contenu, page.get("url_finale") or url)
            tracer_detection(conn, "source", s_id, r,
                             f"(re-scrape modifié) {titre}")
    if s_id is None:
        statut = page["statut"]
        horodatage = date_sql(maintenant())
        cur = conn.execute(
            "INSERT INTO sources (url, url_norm, type_source, "
            "media_id, "
            "date_scraping_utc, titre, sous_titre, contenu, statut, "
            "taille_titre, taille_sous_titre, taille_contenu, "
            "paywall, provenance, date_import_utc, "
            "url_finale, url_canonique, og_url, id_editeur, "
            "date_publication_page, date_modification_page, est_live) "
            "VALUES (?, ?, 'web article', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
            "?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (url, cle, media_id, page["date_scraping"][:19],
             page["titre"], page["sous_titre"], page["contenu"],
             page["statut"], page["taille_titre"],
             page["taille_sous_titre"], page["taille_contenu"],
             page["paywall"], provenance, horodatage,
             page["url_finale"] or None,
             page["url_canonique"] or None,
             page["og_url"] or None,
             page["id_editeur"] or None,
             page["date_publication_page"] or None,
             page["date_modification_page"] or None,
             page["est_live"] or None))
        s_id = cur.lastrowid
        # pre_sources de cette URL liées AVANT le scoring : la
        # source complète ainsi le cas de sa pre_source au lieu d'en
        # créer un second
        liens = lier_pre_sources(conn, s_id, url)
        # score de détection de chaque NOUVELLE source scrapée
        r = scorer_pendant_collecte(
            NLP_SCORING.scorer_source, conn, s_id,
            page["titre"], page["sous_titre"], page["contenu"],
            page.get("url_finale") or url)
        avant = None
        if pre_source_id:
            avant = conn.execute(
                "SELECT score_detection, statut_detection FROM pre_sources "
                "WHERE id = ?", (pre_source_id,)).fetchone()
        tracer_detection(conn, "source", s_id, r, page["titre"], avant,
                         contexte=f"{media_nom} : {page.get('url_finale') or url}")
    liens += lier_pre_sources(conn, s_id, url)
    file_err.pop(url, None)   # succès : sortie de la file d'erreurs
    log(f"    [SCRAPE OK] {media_nom} [{statut}] : "
        f"{page['titre'][:60]}"
        + (f" ({liens} pre-source(s) liée(s))" if liens else ""))
    if notes:
        log(f"      [GARDE-FOU] {' ; '.join(notes)}")
    journaliser_scraping(media_nom, url, statut,
                         page["taille_contenu"])
    journaliser_tentative_scrape(conn, url, media_id=media_id,
                                 statut="succès", page=page,
                                 source_id=s_id,
                                 pre_source_id=pre_source_id,
                                 duree_s=round(
                                     time.time() - t0_scrape, 2),
                                 diagnostic=" ; ".join(notes) or None)
    return True


def lier_sources_existantes(conn):
    """Complète les liens pre_sources.source_id pour les pre_sources
    non scrapées dont l'URL nettoyée (url_norm) correspond à une
    source DÉJÀ scrapée (aucun scraping : pure jointure SQL sur les
    index url_norm). Retourne le nombre de liens."""
    return conn.execute(
        "UPDATE pre_sources SET source_id = ("
        "  SELECT MIN(s.id) FROM sources s "
        "  WHERE s.url_norm = pre_sources.url_norm) "
        "WHERE source_id IS NULL AND url_norm IS NOT NULL "
        "AND url_norm IN (SELECT url_norm FROM sources "
        "                 WHERE url_norm IS NOT NULL)").rowcount
