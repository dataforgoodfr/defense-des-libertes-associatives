"""Scraping d'un article vers la table sources : lien Google résolu,
politesse envers les sites (pause, délai minimum entre deux pages d'un
même site), lecture de la page (polling/scraping/pages.py), file des
pages en erreur, journaux. L'écriture de la source (garde-fou qualité,
liaison aux pre_sources, score de détection) est celle de l'entrée
commune ingestion/sources.py."""

import sys
import time

from commun import urls as URLS
from ingestion import sources as SOURCES
from polling.flux import google_news
from polling.flux.google_news import est_lien_google
from polling.journaux import (
    journaliser_erreur,
    journaliser_scraping,
    journaliser_tentative_scrape,
)
from polling.outils import ErreurFlux, log
from polling.parametres import CONFIG
from polling.scraping import pages
from polling.scraping.pages import temporisation_aleatoire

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
            SOURCES.marquer_disparue(conn, url)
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
    # écriture par l'entrée commune des pages (ingestion/sources.py) :
    # garde-fou qualité, liaison aux pre_sources, score de détection
    res = SOURCES.enregistrer_source(
        conn, url, page, provenance=provenance, media_id=media_id,
        pre_source_id=pre_source_id,
        contexte=f"{media_nom} : {page.get('url_finale') or url}")
    s_id, statut, liens, notes = (res["id"], res["statut"], res["liens"],
                                  res["notes"])
    media_id = res["media_id"]
    file_err.pop(url, None)   # succès : sortie de la file d'erreurs
    log(f"    [SCRAPE OK] {media_nom} [{statut}] : "
        f"{res['titre'][:60]}"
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
