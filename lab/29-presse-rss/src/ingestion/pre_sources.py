"""Entrée commune des articles repérés (table pre_sources).

Une pre_source est un article repéré par une entrée (flux RSS,
sitemap, recherche Google actualités, et demain tout autre parser :
lettre d'information, réseau social, import de fichier...) : un titre,
un résumé et l'URL de l'article, sans le texte complet de la page.
Toutes les entrées passent par ajouter_pre_source, qui applique les
mêmes règles :

  1. URL vide -> rien ; URL qui n'est pas un article (image, vidéo,
     PDF : commun.urls.est_url_article) -> rien ;
  2. dédoublonnage GLOBAL sur l'URL nettoyée (url_norm,
     commun.urls.normaliser_url) : un article déjà connu comme
     pre_source (toute entrée confondue) ou comme source (page déjà
     scrapée) n'est pas réinséré ;
  3. média : celui passé par l'entrée, ou celui du domaine de l'URL
     (media_par_domaine : agrégateurs, un média peut alors être créé) ;
  4. insertion, puis score de détection (scoring/nlp_scoring.py) : un
     cas possible est créé si le score atteint le seuil, et la
     pre_source passe en tête de la file de scraping ;
  5. trace [CAS POSSIBLE] / [HORS PÉRIMÈTRE] dans le journal.

Le scraping de la page (pre_source -> source) est fait ensuite par le
poller pour toutes les pre_sources retenues, quelle que soit l'entrée
qui les a créées. Une entrée qui dispose déjà du texte complet passe
directement par ingestion.sources.enregistrer_source.

Aucun commit ici : l'entrée valide sa transaction (par lot ou par
passage)."""

from datetime import datetime

from commun import urls as URLS
from commun.dates import date_sql, maintenant
from ingestion import medias as MEDIAS
from ingestion.detection import scorer_sans_bloquer, tracer_detection
from scoring import nlp_scoring as NLP_SCORING

# résultat d'ajouter_pre_source (premier élément du couple retourné)
NOUVELLE = "nouvelle"
DOUBLON = "doublon"
NON_ARTICLE = "non article"
SANS_URL = "sans URL"


def _date_colonne(valeur, defaut):
    """Date au format des colonnes (« AAAA-MM-JJ HH:MM:SS ») : datetime
    converti en UTC, texte gardé tel quel, sinon defaut."""
    if isinstance(valeur, datetime):
        return date_sql(valeur)
    if valeur:
        return str(valeur)[:19]
    return defaut


def pre_source_connue(conn, url):
    """Id de la pre_source de même URL nettoyée, ou True si l'article
    n'est connu que comme source (page déjà scrapée ou saisie), sinon
    None."""
    cle = URLS.normaliser_url(url)
    if not cle:
        return None
    ligne = conn.execute("SELECT id FROM pre_sources WHERE url_norm = ? "
                         "ORDER BY id LIMIT 1", (cle,)).fetchone()
    if ligne:
        return ligne[0]
    if conn.execute("SELECT 1 FROM sources WHERE url_norm = ? LIMIT 1",
                    (cle,)).fetchone():
        return True
    return None


def ajouter_pre_source(conn, url, titre, contenu="", *, media_id=None,
                       flux_id=None, date_publication=None,
                       url_origine=None, guid=None, mention_copyright="",
                       media_par_domaine=False, creer_media=False,
                       origine="", contexte="", scorer=True):
    """Ajoute un article repéré (voir les règles du module).

    url : URL de l'article (finale : un lien de redirection doit être
    résolu avant) ; titre, contenu : titre et résumé, texte brut ;
    media_id : média qui a publié l'article, ou média par défaut avec
    media_par_domaine (le domaine de l'URL l'emporte s'il est connu ;
    creer_media : un média est créé pour un domaine inconnu) ;
    flux_id : flux d'origine (None pour une entrée sans flux) ;
    date_publication : datetime ou texte (défaut : maintenant) ;
    url_origine : lien exact reçu (défaut : url), jamais modifié
    ensuite ; guid : identifiant de l'article dans l'entrée ;
    mention_copyright : mention de droits du flux (colonne copyright) ;
    origine : qui a trouvé l'article (trace d'un média créé) ;
    contexte : texte de la trace (« média [type] URL du flux ») ;
    scorer=False : pas de score (rescorage ultérieur).

    Retourne (statut, id) : (NOUVELLE, id), (DOUBLON, id de la
    pre_source existante ou None si l'article n'est connu que comme
    source), (NON_ARTICLE, None) ou (SANS_URL, None)."""
    url = (url or "").strip()
    if not url:
        return SANS_URL, None
    if not URLS.est_url_article(url):
        return NON_ARTICLE, None
    connue = pre_source_connue(conn, url)
    if connue is not None:
        return DOUBLON, (None if connue is True else connue)
    if media_par_domaine:
        media_id = MEDIAS.media_pour_url(conn, url, media_id,
                                         creer=creer_media, origine=origine)
    titre, contenu = titre or "", contenu or ""
    guid = (guid or "").strip()
    if guid == url:
        guid = ""                         # guid = URL : aucune information en plus
    horodatage = date_sql(maintenant())
    cur = conn.execute(
        "INSERT OR IGNORE INTO pre_sources "
        "(flux_id, media_id, date_publication_utc, titre, "
        "contenu_rss, url_page, url_origine, url_norm, "
        "copyright, taille_titre_rss, taille_contenu_rss, "
        "date_import_utc, guid) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (flux_id, media_id, _date_colonne(date_publication, horodatage),
         titre, contenu, url, (url_origine or "").strip() or url,
         URLS.normaliser_url(url), mention_copyright or "", len(titre),
         len(contenu), horodatage, guid or None))
    if cur.rowcount != 1:
        # même flux et même URL déjà présents (contrainte UNIQUE) :
        # identifiant appris après coup, complété sans rien écraser
        if guid:
            conn.execute("UPDATE pre_sources SET guid = ? WHERE flux_id IS ? "
                         "AND url_page = ? AND guid IS NULL",
                         (guid, flux_id, url))
        return DOUBLON, None
    pre_source_id = cur.lastrowid
    if scorer:
        r = scorer_sans_bloquer(NLP_SCORING.scorer_pre_source, conn,
                                pre_source_id, titre, contenu)
        tracer_detection(conn, "pre_source", pre_source_id, r, titre,
                         contexte=contexte)
    return NOUVELLE, pre_source_id
