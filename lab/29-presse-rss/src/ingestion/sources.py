"""Entrée commune des pages d'articles (table sources).

Une source est le texte complet d'un article. Le poller la produit en
scrapant la page d'une pre_source (polling/scraping/scraper.py) ; une
autre entrée qui dispose déjà du texte (import de fichier, API d'un
éditeur, lettre d'information...) l'écrit directement. Toutes passent
par enregistrer_source, qui applique les mêmes règles :

  1. titre absent : celui de la pre_source de même URL ;
  2. média : celui passé par l'entrée, sinon retrouvé ou créé d'après
     le nom de média de la page (ingestion.medias.trouver_media) ;
  3. une source existe déjà pour cette URL nettoyée (url_norm) : mise
     à jour, avec un GARDE-FOU qualité (un contenu moins bon — coupé,
     vide — ne remplace jamais un contenu complet) ; nouveau score
     seulement si le texte a changé ;
  4. sinon insertion, liaison des pre_sources de même URL AVANT le
     score (la source complète ainsi le cas créé par sa pre_source au
     lieu d'en créer un second), puis score de détection et trace.

La page est un dictionnaire (voir PAGE_PAR_DEFAUT) ; polling.scraping
.pages.parser_page en produit un complet. Aucun commit ici, sauf
marquer_disparue (voir sa note)."""

import sys

from commun import journal as JOURNAL
from commun import urls as URLS
from commun.dates import date_sql, maintenant
from ingestion import medias as MEDIAS
from ingestion.detection import scorer_sans_bloquer, tracer_detection
from scoring import nlp_scoring as NLP_SCORING

# champs d'une page et leur valeur quand l'entrée ne les fournit pas ;
# les tailles sont recalculées si absentes
PAGE_PAR_DEFAUT = {
    "média": "",              # nom du média (sert si media_id est inconnu)
    "titre": "", "sous_titre": "", "contenu": "",
    "statut": "complet",      # complet, coupé (paywall), échec extraction...
    "paywall": 0,
    "date_scraping": None,    # « AAAA-MM-JJ HH:MM:SS » (défaut : maintenant)
    "url_finale": "", "url_canonique": "", "og_url": "", "id_editeur": "",
    "date_publication_page": "", "date_modification_page": "",
    "est_live": "",
}


def completer_page(page):
    """Copie de la page complétée des champs absents (PAGE_PAR_DEFAUT)
    et des tailles."""
    complete = dict(PAGE_PAR_DEFAUT)
    complete.update({k: v for k, v in (page or {}).items() if v is not None})
    if not complete["date_scraping"]:
        complete["date_scraping"] = date_sql(maintenant())
    for champ in ("titre", "sous_titre", "contenu"):
        complete[champ] = complete[champ] or ""
        complete.setdefault("taille_" + champ, len(complete[champ]))
    return complete


def rang_statut(statut):
    """Hiérarchie de qualité d'un contenu (garde-fou) : complet (2) >
    coupé paywall (1) > échec d'extraction ou autre (0)."""
    if statut == "complet":
        return 2
    if statut and "paywall" in statut:
        return 1
    return 0


def lier_pre_sources(conn, source_id, url):
    """Complète pre_sources.source_id pour toutes les pre_sources de
    cette URL nettoyée (index url_norm). Retourne le nombre de liens."""
    cle = URLS.normaliser_url(url)
    if not cle:
        return 0
    return conn.execute(
        "UPDATE pre_sources SET source_id = ? "
        "WHERE source_id IS NULL AND url_norm = ?",
        (source_id, cle)).rowcount


def lier_sources_existantes(conn):
    """Complète les liens pre_sources.source_id des pre_sources non
    scrapées dont l'URL nettoyée correspond à une source DÉJÀ en base
    (jointure SQL sur url_norm, sans scraping). Retourne le nombre de
    liens."""
    return conn.execute(
        "UPDATE pre_sources SET source_id = ("
        "  SELECT MIN(s.id) FROM sources s "
        "  WHERE s.url_norm = pre_sources.url_norm) "
        "WHERE source_id IS NULL AND url_norm IS NOT NULL "
        "AND url_norm IN (SELECT url_norm FROM sources "
        "                 WHERE url_norm IS NOT NULL)").rowcount


def marquer_disparue(conn, url):
    """Page en 404/410 : la source de cette URL reçoit disparu_utc
    (elle n'est PAS supprimée ; disparition réversible au prochain
    scraping réussi). Commit immédiat : après un échec, rien d'autre ne
    validerait la transaction pour cette URL."""
    cle = URLS.normaliser_url(url)
    if not cle:
        return
    ligne = conn.execute("SELECT id FROM sources WHERE url_norm = ? "
                         "ORDER BY id LIMIT 1", (cle,)).fetchone()
    if ligne:
        conn.execute("UPDATE sources SET disparu_utc = COALESCE("
                     "disparu_utc, ?) WHERE id = ?",
                     (date_sql(maintenant()), ligne[0]))
        conn.commit()
        JOURNAL.log(f"    [DISPARUE ?] page en 404/410, source "
                    f"marquée : {url[:80]}", file=sys.stderr)


def _titre_de_pre_source(conn, url, pre_source_id):
    """Titre de la pre_source de l'article (par id ou URL nettoyée)."""
    ligne = conn.execute(
        "SELECT titre FROM pre_sources WHERE (id = ? OR url_norm = ?) "
        "AND COALESCE(titre, '') != '' ORDER BY id LIMIT 1",
        (pre_source_id, URLS.normaliser_url(url))).fetchone()
    return " ".join(ligne[0].split()) if ligne else ""


def _mettre_a_jour(conn, source_id, page, provenance, media_id, notes):
    """Source déjà en base : nouvelle lecture écrite, sauf contenu de
    moins bonne qualité (garde-fou, noté dans notes). Les champs
    d'identification ne sont complétés que s'ils sont vides. Retourne
    (statut retenu, texte changé ?)."""
    ancien = conn.execute(
        "SELECT statut, titre, sous_titre, contenu, taille_titre, "
        "taille_sous_titre, taille_contenu, a_rescraper "
        "FROM sources WHERE id = ?", (source_id,)).fetchone()
    ancien_statut = ancien[0] or ""
    if rang_statut(page["statut"]) < rang_statut(ancien_statut):
        # nouvelle extraction MOINS bonne (accès durci, page cassée) :
        # le contenu de qualité déjà en base est gardé
        notes.append(f"contenu conservé : ancien « {ancien_statut} » "
                     f"gardé, nouveau « {page['statut']} » écarté")
        titre, sous_titre, contenu = ancien[1], ancien[2], ancien[3]
        statut = ancien_statut
        tailles = (ancien[4] or 0, ancien[5] or 0, ancien[6] or 0)
    else:
        titre, sous_titre = page["titre"], page["sous_titre"]
        contenu, statut = page["contenu"], page["statut"]
        tailles = (page["taille_titre"], page["taille_sous_titre"],
                   page["taille_contenu"])
    if ancien[7]:
        notes.append("re-scrape demandé (a_rescraper) : effectué")
    conn.execute(
        "UPDATE sources SET media_id = ?, date_scraping_utc = ?, "
        "titre = ?, sous_titre = ?, contenu = ?, statut = ?, "
        "taille_titre = ?, taille_sous_titre = ?, taille_contenu = ?, "
        "paywall = ?, "
        # provenance : jamais écrasée (saisie manuelle / poller / autre)
        "provenance = COALESCE(NULLIF(provenance, ''), ?), "
        # identification : complétée sans écraser une valeur acquise
        "url_finale = COALESCE(NULLIF(url_finale, ''), NULLIF(?, '')), "
        "url_canonique = COALESCE(NULLIF(url_canonique, ''), NULLIF(?, '')), "
        "og_url = COALESCE(NULLIF(og_url, ''), NULLIF(?, '')), "
        "id_editeur = COALESCE(NULLIF(id_editeur, ''), NULLIF(?, '')), "
        "date_publication_page = COALESCE(date_publication_page, NULLIF(?, '')), "
        "date_modification_page = COALESCE(date_modification_page, NULLIF(?, '')), "
        "est_live = COALESCE(NULLIF(est_live, ''), NULLIF(?, '')), "
        # la page a répondu : plus disparue ; re-scrape demandé : soldé
        "disparu_utc = NULL, a_rescraper = 0 WHERE id = ?",
        (media_id, page["date_scraping"][:19], titre, sous_titre, contenu,
         statut, *tailles, 1 if statut == "coupé (paywall)" else 0,
         provenance, page["url_finale"], page["url_canonique"],
         page["og_url"], page["id_editeur"], page["date_publication_page"],
         page["date_modification_page"], page["est_live"], source_id))
    change = (titre, sous_titre, contenu) != (ancien[1], ancien[2], ancien[3])
    return statut, change, (titre, sous_titre, contenu)


def _inserer(conn, url, page, provenance, media_id):
    """Nouvelle source ; retourne son id."""
    return conn.execute(
        "INSERT INTO sources (url, url_norm, type_source, media_id, "
        "date_scraping_utc, titre, sous_titre, contenu, statut, "
        "taille_titre, taille_sous_titre, taille_contenu, paywall, "
        "provenance, date_import_utc, url_finale, url_canonique, og_url, "
        "id_editeur, date_publication_page, date_modification_page, est_live) "
        "VALUES (?, ?, 'web article', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
        "?, ?, ?, ?, ?, ?, ?)",
        (url, URLS.normaliser_url(url), media_id, page["date_scraping"][:19],
         page["titre"], page["sous_titre"], page["contenu"], page["statut"],
         page["taille_titre"], page["taille_sous_titre"],
         page["taille_contenu"], page["paywall"], provenance,
         date_sql(maintenant()),
         page["url_finale"] or None, page["url_canonique"] or None,
         page["og_url"] or None, page["id_editeur"] or None,
         page["date_publication_page"] or None,
         page["date_modification_page"] or None,
         page["est_live"] or None)).lastrowid


def enregistrer_source(conn, url, page, *, provenance, media_id=None,
                       pre_source_id=None, contexte="", scorer=True):
    """Écrit la page d'un article (voir les règles du module).

    url : URL de l'article (clé de dédoublonnage après nettoyage) ;
    page : dictionnaire des champs (PAGE_PAR_DEFAUT) ; provenance :
    entrée qui l'apporte (« polling », « urls_manuels », nom d'un autre
    parser) ; media_id : média connu de l'entrée ; pre_source_id :
    pre_source d'origine (titre de secours, trace « avant ») ;
    contexte : texte de la trace (« média : URL ») ; scorer=False : pas
    de score.

    Retourne {"id", "nouvelle" (bool), "statut" (statut du contenu
    retenu), "liens" (pre_sources reliées), "notes" (garde-fou),
    "titre" (titre écrit), "media_id" (média retenu)}."""
    page = completer_page(page)
    if not page["titre"]:
        # titre introuvable dans la page : celui de la pre_source, pour
        # que le score et la revue disposent au moins du titre
        page["titre"] = _titre_de_pre_source(conn, url, pre_source_id)
        page["taille_titre"] = len(page["titre"])
    if media_id is None:
        media_id = MEDIAS.trouver_media(conn, page["média"], url)
    url_score = page["url_finale"] or url
    notes, liens = [], 0
    ligne = conn.execute("SELECT id FROM sources WHERE url_norm = ? "
                         "ORDER BY id LIMIT 1",
                         (URLS.normaliser_url(url),)).fetchone()
    if ligne:
        source_id, nouvelle = ligne[0], False
        statut, change, textes = _mettre_a_jour(conn, source_id, page,
                                                provenance, media_id, notes)
        # nouveau score SEULEMENT si le texte a changé (sinon l'historique
        # des scores se remplirait de valeurs identiques à chaque relecture)
        if change and scorer:
            r = scorer_sans_bloquer(NLP_SCORING.scorer_source, conn,
                                    source_id, *textes, url_score)
            tracer_detection(conn, "source", source_id, r,
                             f"(re-scrape modifié) {textes[0]}")
    else:
        nouvelle, statut = True, page["statut"]
        source_id = _inserer(conn, url, page, provenance, media_id)
        # pre_sources liées AVANT le score : la source complète le cas de
        # sa pre_source au lieu d'en créer un second
        liens = lier_pre_sources(conn, source_id, url)
        if scorer:
            r = scorer_sans_bloquer(NLP_SCORING.scorer_source, conn,
                                    source_id, page["titre"],
                                    page["sous_titre"], page["contenu"],
                                    url_score)
            avant = None
            if pre_source_id:
                ligne = conn.execute(
                    "SELECT score_detection, cas_possible FROM pre_sources "
                    "WHERE id = ?", (pre_source_id,)).fetchone()
                if ligne:
                    avant = (ligne[0], {1: "retenue", 0: "écartée"}.get(
                        ligne[1], "non scorée"))
            tracer_detection(conn, "source", source_id, r, page["titre"],
                             avant, contexte=contexte)
    liens += lier_pre_sources(conn, source_id, url)
    return {"id": source_id, "nouvelle": nouvelle, "statut": statut,
            "liens": liens, "notes": notes, "titre": page["titre"],
            "media_id": media_id}
