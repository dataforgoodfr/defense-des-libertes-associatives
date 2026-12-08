"""Lecture d'une page d'article (scraping) : téléchargement et extraction
du titre, du sous-titre, du texte, des dates et des identifiants
(URL canonique, og:url, identifiant éditeur, page live), statut du
contenu (complet, coupé, paywall...). Aucune écriture en base
(polling/scraping/scraper.py et ingestion/sources.py s'en chargent)."""

import html
import json
import os
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

from commun import urls as URLS
from ingestion.medias import deviner_media
from polling.outils import (
    HEADERS_PAGE,
    ErreurFlux,
    date_sql,
    diagnostiquer,
    log,
    maintenant,
    media_normalise,
    ouvrir_url,
    texte_propre,
)
from polling.parametres import CONFIG
from polling.scraping.contenu import paragraphes_article

# Zone de contenu principal : un petit réglage par média ; les
# médias absents utilisent les conteneurs courants (_CONTENEURS_COURANTS),
# puis le premier <article> qui n'est pas un bloc annexe, puis la page.
_CONTENEURS = {
    "Le Monde": r'<div[^>]*class="[^"]*article__content',
    "Télérama": r'(articlebody|class="[^"]*article--content|<article\b)',
    "L'Humanité": r'entry-content',
    "Le Figaro": r'class="[^"]*content-main',
    "France Info": r'<article\b',
    "Le HuffPost": r'class="[^"]*article-content',
}
# Conteneurs courants du corps d'un article (WordPress, Elementor,
# schema.org) : essayés pour tout média, après le réglage du média.
# Place Gre'net (Elementor) : le premier <article> de la page est un
# commentaire, le corps est dans « elementor-widget-theme-post-content ».
_CONTENEURS_COURANTS = re.compile(
    r'(?:class="[^"]*\b(?:elementor-widget-theme-post-content|entry-content|'
    r'post-content|article-body|article__body)\b|itemprop="articleBody")', re.I)

_MARQUEURS_PAYWALL = [
    "il vous reste", "réservé aux abonnés", "cet article est réservé",
    "pour lire l'intégralité", "l'intégralité de l'article",
    "profitez de l'offre", "déjà abonné ?",
]

_JUNK = re.compile(
    r"(lire aussi|à lire aussi|voir aussi|newsletter|abonnez-vous|"
    r"suivez-nous|partager|publicité|crédit photo|photo :|afp|reuters|"
    r"suivez? .{0,40}grâce à l'application|à découvrir également|"
    r"lisez également|nos articles sur)",
    re.I)

# _JUNK ne vaut que pour un paragraphe court (renvoi, crédit, bouton) :
# un paragraphe d'article qui cite l'AFP ou dit « partager » est gardé
LONGUEUR_JUNK = 200

# Paragraphes qui ne sont pas l'article, restés dans sa zone (constatés
# au scraping du 08/12/2026) : renvoi « À LIRE - Titre » (ActuaLitté),
# date seule « Publié le vendredi 17 juillet 2026 à 14h57 » (Ici).
_RENVOI = re.compile(r"^\s*(?:à lire|lire aussi|voir aussi)\s*[-–:]", re.I)
_DATE_SEULE = re.compile(r"^\s*(?:publié|mis à jour)\s+le\b", re.I)

# Fin de l'article : à ce paragraphe commencent les articles voisins ou
# les commentaires, rien n'est gardé après (franceinfo : « Vous pouvez
# désormais privilégier l'affichage des articles de franceinfo… » puis
# les titres d'autres articles ; Ici : « Autour de chez vous » ; La
# Dépêche : « Envie de donner votre avis ? (7 commentaires) »).
_FIN_ARTICLE = re.compile(
    r"^\s*(?:vous pouvez désormais privilégier l'affichage|"
    r"envie de donner votre avis|autour de chez vous|\d+ commentaires?\b|"
    r"sur le même sujet|dans la même rubrique|les plus lus|top articles|"
    r"plus d'articles|à lire également)", re.I)

# Morceaux à retirer DANS un paragraphe gardé (La Dépêche : lien interne
# et bouton de partage inclus dans le paragraphe).
_MORCEAUX = re.compile(
    r"Lien interne vers l['’]article n°\s*\d+"
    r"|(?<=[.!?»\"]) Fb(?= [A-ZÀ-Ý])")

# signature ou encadré de l'auteur resté dans un paragraphe :
# « Écrit par … », « Par Prénom Nom », « Contact : … », bio commençant
# par « Journaliste », adresse électronique
_SIGNATURE = re.compile(
    r"^\s*(?:écrit par\b|par\s+[A-ZÉÈ][\w'’-]+\s+[A-ZÉÈ][\w'’-]+\s*$|"
    r"contact\s*:|journaliste\b|propos recueillis par\b)"
    r"|[\w.+-]+@[\w-]+\.[\w.]+", re.I)

_META_RE = re.compile(r"<meta\b([^>]*)>", re.I)
_ATTR_RE = re.compile(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")


def _metas(html_txt):
    """{nom ou propriété en minuscules: contenu} des balises <meta>
    (guillemets simples ou doubles, attributs dans n'importe quel
    ordre) ; la première occurrence l'emporte."""
    metas = {}
    for m in _META_RE.finditer(html_txt or ""):
        # findall rend '' pour le groupe de guillemets non utilisé
        attrs = {k.lower(): v1 or v2 for k, v1, v2 in _ATTR_RE.findall(m.group(1))}
        cle = (attrs.get("property") or attrs.get("name") or "").lower()
        if cle and "content" in attrs and cle not in metas:
            metas[cle] = attrs["content"]
    return metas


def _titre_jsonld(html_txt):
    """Titre (headline, à défaut name) d'un article déclaré en JSON-LD."""
    titres = []

    def parcourir(obj):
        if isinstance(obj, dict):
            if isinstance(obj.get("headline"), str):
                titres.append(obj["headline"])
            for cle in ("@graph", "mainEntity", "mainEntityOfPage"):
                if cle in obj:
                    parcourir(obj[cle])
        elif isinstance(obj, list):
            for element in obj:
                parcourir(element)

    for bloc in _blocs_jsonld(html_txt):
        try:
            parcourir(json.loads(bloc))
        except Exception:  # noqa: BLE001 (page ou JSON-LD imprévisible d'un site : ignoré ou converti)
            continue
    return texte_propre(titres[0]) if titres else ""


def _titre_balise_title(html_txt):
    """<title> sans le nom du site ajouté en fin (« Titre - Le
    Monde », « Titre | Libération ») : on garde la partie la plus
    longue."""
    m = re.search(r"<title[^>]*>(.*?)</title>", html_txt or "", re.S | re.I)
    if not m:
        return ""
    titre = texte_propre(m.group(1))
    morceaux = [x.strip() for x in re.split(r"\s+[-|–—]\s+", titre) if x.strip()]
    return max(morceaux, key=len) if morceaux else titre


def extraire_titre_page(html_txt):
    """Titre de l'article. Sources essayées dans l'ordre :
    og:title, twitter:title (balises <meta> lues quel que soit l'ordre
    des attributs ou le type de guillemets), headline du JSON-LD,
    <h1>, <title> sans le nom du site. Plusieurs médias (Libération,
    Ouest-France, L'Union...) écrivent og:title entre guillemets
    simples ou avec les attributs dans un autre ordre."""
    metas = _metas(html_txt)
    for cle in ("og:title", "twitter:title"):
        titre = texte_propre(metas.get(cle, ""))
        if titre:
            return titre
    titre = _titre_jsonld(html_txt)
    if titre:
        return titre
    m = re.search(r"<h1[^>]*>(.*?)</h1>", html_txt or "", re.S | re.I)
    titre = texte_propre(m.group(1)) if m else ""
    return titre or _titre_balise_title(html_txt)


def extraire_sous_titre(html_txt):
    m = re.search(
        r'<meta[^>]+(?:property|name)="(?:og:)?description"[^>]+'
        r'content="([^"]*)"', html_txt, re.I)
    if not m:
        m = re.search(
            r'<meta[^>]+content="([^"]*)"[^>]+(?:property|name)='
            r'"(?:og:)?description"', html_txt, re.I)
    return texte_propre(m.group(1)) if m else ""


def _paywall_jsonld(html_txt):
    """True si le JSON-LD déclare isAccessibleForFree=false."""
    for m in re.finditer(
            r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>',
            html_txt, re.S | re.I):
        try:
            data = json.loads(m.group(1))
        except (ValueError, TypeError):
            continue
        items = data if isinstance(data, list) else [data]
        for it in items:
            if (isinstance(it, dict)
                    and it.get("@type") in ("NewsArticle", "Article")
                    and it.get("isAccessibleForFree") is False):
                return True
    return False


def extraire_corps_jsonld(html_page):
    """Texte de l'article déclaré dans le JSON-LD (articleBody,
    y compris dans un @graph) ; le plus long s'il y en a plusieurs, ''
    sinon. Souvent plus complet que les paragraphes HTML (mise en page
    éclatée, encarts)."""
    corps = []

    def parcourir(obj):
        if isinstance(obj, dict):
            if isinstance(obj.get("articleBody"), str):
                corps.append(obj["articleBody"])
            for cle in ("@graph", "mainEntity", "mainEntityOfPage"):
                if cle in obj:
                    parcourir(obj[cle])
        elif isinstance(obj, list):
            for element in obj:
                parcourir(element)

    for bloc in _blocs_jsonld(html_page):
        try:
            parcourir(json.loads(bloc))
        except Exception:  # noqa: BLE001 (page ou JSON-LD imprévisible d'un site : ignoré ou converti)
            continue
    return max((texte_propre(c) for c in corps), key=len, default="")


def extraire_contenu_page(html_txt, media):
    """Paragraphes de l'article : complet si accessible, tronqué au
    paywall. Seule la zone de l'article est lue (conteneur propre au
    média, sinon <article>, jusqu'à sa balise fermante), sans les blocs
    annexes (auteur, articles liés, partage, pied de page : voir
    polling/scraping/contenu.py) ; les paragraphes courts, de
    renvoi (« lire aussi »), de signature ou de contact sont écartés."""
    motif = _CONTENEURS.get(media_normalise(media))
    debut = None
    if motif:
        m = re.search(motif, html_txt, re.I)
        if m:
            debut = m.start()
    if debut is None:
        m = _CONTENEURS_COURANTS.search(html_txt)
        if m:
            debut = m.start()
    if debut is None:
        # premier <article> qui n'est pas un bloc annexe (commentaire,
        # carte d'un autre article)
        debut = next((m.start() for m in re.finditer(r"<article\b[^>]*>", html_txt, re.I)
                      if not re.search(r'class="[^"]*\b(?:comment|related|teaser|card)',
                                       m.group(0), re.I)), 0)
    # la lecture commence à la balise ouvrante qui contient le motif
    # (motif repéré dans un attribut : « entry-content »)
    if debut and html_txt[debut] != "<":
        debut = html_txt.rfind("<", 0, debut)
    texte, coupe = _filtrer_paragraphes(paragraphes_article(html_txt[debut:]))
    if debut and len(texte) < CONTENU_MINIMAL:
        # zone trop courte (le premier <article> de la page n'était
        # qu'une carte, par exemple) : toute la page, blocs annexes
        # toujours ignorés
        texte_page, coupe_page = _filtrer_paragraphes(paragraphes_article(html_txt))
        if len(texte_page) > len(texte):
            texte, coupe = texte_page, coupe_page
    return texte, coupe


# en dessous, la zone de l'article est jugée mal repérée
CONTENU_MINIMAL = 300


def _filtrer_paragraphes(paragraphes):
    """(texte, coupé au paywall ?) : paragraphes gardés, hors
    paragraphes courts, de renvoi, de date seule, de signature et de
    paywall ; lecture arrêtée au premier paragraphe de fin d'article
    (_FIN_ARTICLE : articles voisins, commentaires)."""
    gardes, coupe = [], False
    for p in paragraphes:
        t = _MORCEAUX.sub("", texte_propre(p)).strip()
        if _FIN_ARTICLE.search(t):
            break
        if any(k in t.lower() for k in _MARQUEURS_PAYWALL):
            coupe = True
            continue
        if (len(t) < 40 or _RENVOI.search(t) or _SIGNATURE.search(t)
                or ("©" in t and len(t) < 150)          # légende de photo
                or (_DATE_SEULE.search(t) and len(t) < 120)
                or (_JUNK.search(t) and len(t) < LONGUEUR_JUNK)):
            continue
        gardes.append(t)
    return " ".join(gardes), coupe


def statut_contenu_page(html_txt, contenu, coupe):
    if _paywall_jsonld(html_txt) or coupe:
        return "coupé (paywall)"
    if not contenu or len(contenu) < 100:
        return "échec extraction (contenu trop court)"
    return "complet"


def url_exclue_scraping(url, scrape_cfg=None):
    """True si l'URL contient un motif exclu (replays/vidéos
    BFM sans texte d'article)."""
    scrape_cfg = (scrape_cfg if scrape_cfg is not None
                  else CONFIG.get("scraping", {}))
    return any(motif in (url or "")
               for motif in scrape_cfg.get("exclure_scrap_url_contient",
                                           []))


def temporisation_aleatoire(borne_min, borne_max, raison=""):
    """Pause aléatoire courte (politesse / anti-blocage)."""
    delai = random.uniform(borne_min, borne_max)
    time.sleep(delai)
    libelle = f" ({raison})" if raison else ""
    log(f"    [TEMPO] pause de {delai:.1f} s{libelle}")
    return delai


# ---------------------------------------------------------------------------
# Identification des pages : canonical, og:url, dates JSON-LD/meta,
# identifiant éditeur dans l'URL, pages live (colonnes de sources).
# ---------------------------------------------------------------------------

try:
    from zoneinfo import ZoneInfo
    _TZ_PARIS = ZoneInfo("Europe/Paris")
except (ImportError, KeyError):   # base des fuseaux absente (ZoneInfoNotFoundError)
    import datetime as _dtmod
    _TZ_PARIS = _dtmod.timezone(_dtmod.timedelta(hours=1), "UTC+1")
    # (repli : fuseau fixe ; pip install tzdata si zoneinfo indisponible)


def convertir_date_page(texte):
    """Convertit une date de page (ISO 8601) en date_sql UTC.
    'Z' => UTC ; naïve => Paris ; retourne '' si non parsable."""
    texte = (texte or "").strip()
    if not texte:
        return ""
    try:
        if texte.endswith("Z"):
            texte = texte[:-1] + "+00:00"
        dt = datetime.fromisoformat(texte)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_TZ_PARIS)
        return date_sql(dt)
    except ValueError:
        return ""


def extraire_url_canonique(html_page):
    """rel=canonical déclaré par la page, entités HTML décodées ('' si absent)."""
    m = re.search(r'<link[^>]*rel=["\']canonical["\'][^>]*>', html_page,
                  re.I | re.S)
    m = m or re.search(
        r'<link[^>]*href=["\']([^"\']+)["\'][^>]*rel=["\']canonical["\']',
        html_page, re.I | re.S)
    if not m:
        m = re.search(r'rel=["\']canonical["\'][^>]*href=["\']([^"\']+)["\']',
                      html_page, re.I | re.S)
    if m:
        href = re.search(r'href=["\']([^"\']+)["\']', m.group(0),
                         re.I | re.S)
        if href:
            return html.unescape(href.group(1))
    return ""


def extraire_og_url(html_page):
    """meta property og:url ('' si absent)."""
    m = re.search(
        r'<meta[^>]*property=["\']og:url["\'][^>]*content=["\']([^"\']*)'
        r'["\']', html_page, re.I | re.S)
    m = m or re.search(
        r'content=["\']([^"\']*)["\'][^>]*property=["\']og:url["\']',
        html_page, re.I | re.S)
    return html.unescape(m.group(1)) if m else ""


_BLOCS_JSONLD_RE = re.compile(
    r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.I | re.S)


def _blocs_jsonld(html_page):
    """Blocs JSON-LD de la page (texte brut, jamais décodés en dur)."""
    return [b.strip() for b in _BLOCS_JSONLD_RE.findall(html_page)
            if b.strip()]


def extraire_dates_jsonld(html_page):
    """(datePublished, dateModified) au format date_sql, depuis JSON-LD
    (récursif sur @graph), replis meta article:*_time : ('', '')."""
    pub, mod = "", ""

    def parcourir(obj):
        nonlocal pub, mod
        if isinstance(obj, dict):
            if not pub and obj.get("datePublished"):
                pub = convertir_date_page(str(obj["datePublished"]))
            if not mod and obj.get("dateModified"):
                mod = convertir_date_page(str(obj["dateModified"]))
            if not pub and not mod:
                for cle in ("@graph",):
                    if cle in obj:
                        parcourir(obj[cle])
        elif isinstance(obj, list):
            for element in obj:
                if pub and mod:
                    return
                parcourir(element)

    for bloc in _blocs_jsonld(html_page):
        try:
            parcourir(json.loads(bloc))
        except Exception:  # noqa: BLE001 (page ou JSON-LD imprévisible d'un site : ignoré ou converti)
            continue
        if pub and mod:
            break
    if not pub:
        m = re.search(r'article:published_time["\'][^>]*content=["\']'
                      r'([^"\']+)["\']', html_page, re.I | re.S)
        m = m or re.search(r'content=["\']([^"\']+)["\'][^>]*'
                           r'article:published_time', html_page,
                           re.I | re.S)
        if m:
            pub = convertir_date_page(html.unescape(m.group(1)))
    if not mod:
        m = re.search(r'article:modified_time["\'][^>]*content=["\']'
                      r'([^"\']+)["\']', html_page, re.I | re.S)
        m = m or re.search(r'content=["\']([^"\']+)["\'][^>]*'
                           r'article:modified_time', html_page,
                           re.I | re.S)
        if m:
            mod = convertir_date_page(html.unescape(m.group(1)))
    return pub, mod


def extraire_id_editeur(url):
    """Identifiant d'article de l'éditeur ('' si l'URL n'en porte
    pas) : motifs par groupe de presse puis motif générique, une
    date AAAAMMJJ n'est jamais un identifiant (commun/urls.py)."""
    return URLS.extraire_id_editeur(url)


def extraire_est_live(html_page, url):
    """Page « en direct » ? LiveBlogPosting (JSON-LD) ou live/direct
    dans le chemin ('' => article normal)."""
    for bloc in _blocs_jsonld(html_page):
        if "LiveBlogPosting" in bloc:
            return "oui"
    try:
        chemin = urllib.parse.urlparse(url).path.lower()
    except ValueError:
        return ""
    if re.search(r"/(en-?)?(live|direct)(/|[-_]|$)", chemin):
        return "oui"
    return ""


def parser_page(url, media=None):
    """Télécharge une page et en extrait titre, sous-titre, contenu,
    identifiants (URL canonique, og:url, identifiant éditeur) et dates.
    Ne score pas : le scoring est fait par scraper_vers_source.

    Contournement anti-bot conservé : passer un fichier .html local
    ou une URL file:// à la place de l'URL, média forçable.
    """
    chemin = None
    if url.lower().startswith("file://"):
        chemin = urllib.parse.urlsplit(url).path
    elif not re.match(r"^https?://", url, re.I) and os.path.exists(url):
        chemin = url
    url_finale = url
    if chemin is not None:
        with open(chemin, encoding="utf-8", errors="replace") as f:
            html_txt = f.read()
        media = media_normalise(media) or ""
    else:
        if re.search(r"\s", url):
            raise ErreurFlux(f"URL invalide : espaces détectés "
                             f"(plusieurs URLs collées ?) : {url[:100]}",
                            url, "url", None)
        if not re.match(r"^https?://", url, re.I):
            raise ErreurFlux(f"URL invalide (doit commencer par "
                             f"http:// ou https://) : {url[:100]}",
                            url, "url", None)
        media = media_normalise(media) or deviner_media(url) or ""
        import gzip as _gzip
        try:
            rep = ouvrir_url(url, HEADERS_PAGE)
            try:
                donnees = rep.read()
                if rep.headers.get("Content-Encoding") == "gzip":
                    donnees = _gzip.decompress(donnees)
                url_finale = rep.geturl() or url
            finally:
                rep.close()
        except ErreurFlux:
            raise   # déjà diagnostiquée (connexion/HTTP)
        except Exception as e:  # toute erreur de lecture convertie en ErreurFlux
            # coupure pendant la lecture de la page :
            # convertie en ErreurFlux au lieu de faire échouer le
            # scraping de façon inattendue
            racine, type_, code = diagnostiquer(e)
            raise ErreurFlux(f"{racine} (pendant la lecture de la page)",
                             e, type_, code) from e
        html_txt = donnees.decode("utf-8", errors="replace")
    contenu, coupe = extraire_contenu_page(html_txt, media)
    # texte JSON-LD (articleBody) retenu s'il est plus long que
    # les paragraphes trouvés dans le HTML
    corps_jsonld = extraire_corps_jsonld(html_txt)
    if len(corps_jsonld) > len(contenu):
        contenu = corps_jsonld
    titre = extraire_titre_page(html_txt)
    sous_titre = extraire_sous_titre(html_txt)
    statut = statut_contenu_page(html_txt, contenu, coupe)
    # ---- identification de la page ----
    url_canonique = extraire_url_canonique(html_txt)
    og_url = extraire_og_url(html_txt)
    date_pub, date_mod = extraire_dates_jsonld(html_txt)
    url_pour_id = url_canonique or url_finale or url
    id_editeur = extraire_id_editeur(url_pour_id)
    est_live = extraire_est_live(html_txt, url_pour_id)
    # vides si identiques à l'URL effective (pas de doublon d'info)
    if url_canonique in (url, url_finale):
        url_canonique = ""
    if og_url in (url, url_finale):
        og_url = ""
    return {
        "média": media or "inconnu",
        "url": url,
        "url_finale": url_finale if url_finale != url else "",
        "url_canonique": url_canonique,
        "og_url": og_url,
        "date_publication_page": date_pub,
        "date_modification_page": date_mod,
        "id_editeur": id_editeur,
        "est_live": est_live,
        # format de date de la base « AAAA-MM-JJ HH:MM:SS » (date_sql),
        # jamais l'isoformat « T...+00:00 »
        "date_scraping": date_sql(maintenant()),
        "titre": titre,
        "sous_titre": sous_titre,
        "contenu": contenu,
        "statut": statut,
        "taille_titre": len(titre),
        "taille_sous_titre": len(sous_titre),
        "taille_contenu": len(contenu),
        "paywall": 1 if statut == "coupé (paywall)" else 0,
    }
