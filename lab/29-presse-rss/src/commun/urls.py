"""
urls.py — règles uniques de traitement des URL d'articles
=========================================================

Toutes les briques du projet (poller, scoring, cas, nettoyage)
passent par ce module pour :

  * nettoyer une URL (``normaliser_url``) : clé de dédoublonnage
    et de liaison pre_source <-> source, stockée dans la colonne
    ``url_norm`` des tables pre_sources et sources ;
  * choisir l'URL à proposer dans un cas (``url_reference``) ;
  * extraire l'identifiant d'article attribué par l'éditeur
    (``extraire_id_editeur``), second critère de dédoublonnage.

Trois URL coexistent pour un même article, aucune n'est perdue :

  url_origine  lien exact reçu dans le flux (lien Google compris),
               jamais modifié après l'insertion ;
  url_page     URL finale de l'article (lien Google résolu), brute ;
  url_norm     URL nettoyée calculée ici (paramètres de suivi
               retirés, AMP ramenée à la page normale, schéma et
               hôte unifiés, fragment retiré).

Bibliothèque standard uniquement.
"""

import re
import urllib.parse

# ------------------------------------------------------------------
# Paramètres de requête sans effet sur le contenu de la page :
# mesure d'audience, campagnes, partages. Ils sont retirés de
# url_norm. Les paramètres FONCTIONNELS (ex. spip.php?article=12)
# sont conservés : on retire une liste connue, on ne vide jamais
# toute la requête.
# ------------------------------------------------------------------
PARAMS_SUIVI_EXACTS = frozenset((
    "fbclid", "gclid", "dclid", "msclkid", "yclid", "igshid",
    "mc_cid", "mc_eid", "ref", "ref_src", "xtor", "xtref", "xts",
    "ito", "ocid", "cmp", "cmpid", "smid", "s_cid", "wt_mc", "_ga",
    "_gl", "oc", "outputtype", "amp", "redirected", "partner",
    "sr_share", "share", "from",
))
# préfixes : utm_source, at_medium, at_campaign, at_locale,
# gaa_at, pk_campaign, mtm_source, ns_campaign...
PARAMS_SUIVI_PREFIXES = ("utm_", "at_", "gaa_", "pk_", "mtm_", "ns_",
                         "hsa_", "vero_")

# hôtes de redirection de Google actualités : jamais une cible
HOTES_GOOGLE = ("news.google.com",)


def _parametre_de_suivi(nom):
    """True si le paramètre de requête ne sert qu'au suivi."""
    n = (nom or "").lower()
    return n in PARAMS_SUIVI_EXACTS or n.startswith(PARAMS_SUIVI_PREFIXES)


def _chemin_sans_amp(hote, chemin):
    """Ramène une page AMP à la page normale quand la règle est
    sûre : sous-domaine « amp. », segment final « /amp », suffixe
    « .amp » / « .amp.html ». Retourne (hote, chemin)."""
    if hote.startswith("amp."):
        hote = hote[4:]
    chemin = re.sub(r"/amp/?$", "", chemin) or "/"
    chemin = re.sub(r"\.amp(\.html?)$", r"\1", chemin)
    chemin = re.sub(r"\.amp$", "", chemin)
    return hote, chemin


def normaliser_url(url):
    """URL nettoyée (clé url_norm). Règles :
      * schéma https (http et absent unifiés) ;
      * hôte en minuscules, sans « www. » ni « m. » ;
      * page AMP ramenée à la page normale ;
      * slash final retiré (sauf racine), fragment (#...) retiré ;
      * paramètres de suivi retirés, les autres triés pour qu'un
        ordre différent donne la même clé.
    Une chaîne qui n'est pas une URL http(s) est rendue telle
    quelle (débarrassée de ses espaces), sans lever."""
    u = (url or "").strip()
    if not u:
        return ""
    try:
        p = urllib.parse.urlsplit(u)
    except ValueError:
        return u
    if p.scheme.lower() not in ("", "http", "https") or not p.netloc:
        return u
    hote = p.netloc.lower()
    for prefixe in ("www.", "m."):
        if hote.startswith(prefixe):
            hote = hote[len(prefixe):]
    chemin = p.path or "/"
    hote, chemin = _chemin_sans_amp(hote, chemin)
    if chemin != "/" and chemin.endswith("/"):
        chemin = chemin.rstrip("/")
    params = sorted((k, v) for k, v in
                    urllib.parse.parse_qsl(p.query, keep_blank_values=True)
                    if not _parametre_de_suivi(k))
    requete = urllib.parse.urlencode(params, doseq=True)
    return urllib.parse.urlunsplit(("https", hote, chemin, requete, ""))


def est_lien_google(url):
    """True si l'URL est un lien de redirection Google actualités."""
    try:
        hote = (urllib.parse.urlsplit(url or "").hostname or "").lower()
    except ValueError:
        return False
    return hote in HOTES_GOOGLE


def url_reference(url_canonique=None, og_url=None, url_finale=None,
                  url_page=None, url_norm=None):
    """URL à proposer dans un cas : la plus fiable disponible,
    nettoyée, jamais un lien Google. Ordre : URL canonique
    déclarée par la page, og:url, URL finale après redirections,
    URL de l'article, enfin URL déjà nettoyée. Retourne '' si
    aucune ne convient."""
    for candidate in (url_canonique, og_url, url_finale, url_page,
                      url_norm):
        c = (candidate or "").strip()
        if c.lower().startswith("http") and not est_lien_google(c):
            return normaliser_url(c)
    return ""


# ------------------------------------------------------------------
# Identifiant d'article attribué par l'éditeur.
#
# Chaque groupe de presse a son format ; un motif générique ne
# suffit pas (ex. Le Monde « _6812755_3224.html » : l'identifiant
# est l'avant-dernier nombre). Les motifs par domaine passent
# d'abord, le motif générique ensuite. Un nombre qui n'est qu'une
# date (AAAAMMJJ) n'est jamais un identifiant : Le Figaro termine
# ses URL par la date de publication.
# Les groupes sans identifiant dans l'URL (EBRA : Le Dauphiné,
# L'Est Républicain, Le Bien Public… ; La Dépêche, Midi Libre,
# L'Humanité, Mediapart, La Semaine) retournent '' : leur URL
# nettoyée suffit à les identifier.
# ------------------------------------------------------------------
MOTIFS_ID_PAR_DOMAINE = [
    ("lemonde.fr", r"_(\d{6,8})_\d+(?:\.html)?$"),
    ("actualitte.com", r"/article/(\d+)(?:/|$)"),
    ("leparisien.fr", r"-\d{2}-\d{2}-\d{4}-([A-Z0-9]{6,})(?:\.php)?$"),
    ("ouest-france.fr",
     r"-([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"
     r"(?:\.html)?$"),
    ("liberation.fr", r"_([A-Z0-9]{16,})/?$"),
    ("20minutes.fr", r"/(\d{6,8})-\d{8}-"),
    ("bfmtv.com", r"_((?:AN|AD|AV|VN|GN)-\d{10,14})\.html$"),
    ("lavoixdunord.fr", r"/(\d{6,8})/article/"),
    ("lepoint.fr", r"-(\d{6,8})_\d+\.php$"),
    ("lefigaro.fr", None),
]
_MOTIF_ID_GENERIQUE = re.compile(
    r"[/_-](\d{6,12})(?:[._-][a-zA-Z0-9]{1,5})?$")
_DATE_AAAAMMJJ = re.compile(r"^(?:19|20)\d{2}(?:0[1-9]|1[0-2])"
                            r"(?:0[1-9]|[12]\d|3[01])$")


def _domaine(url):
    try:
        hote = (urllib.parse.urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""
    for prefixe in ("www.", "m.", "amp."):
        if hote.startswith(prefixe):
            hote = hote[len(prefixe):]
    return hote


def domaine(url):
    """Domaine d'une URL, sans « www. » (ex. « lemonde.fr »)."""
    return _domaine(url)


def extraire_id_editeur(url):
    """Identifiant d'article de l'éditeur, ou '' si l'URL n'en
    porte pas. Travaille sur le chemin seul (requête et fragment
    ignorés)."""
    u = (url or "").strip()
    if not u:
        return ""
    try:
        chemin = urllib.parse.urlsplit(u).path or ""
    except ValueError:
        return ""
    domaine = _domaine(u)
    for dom, motif in MOTIFS_ID_PAR_DOMAINE:
        if domaine == dom or domaine.endswith("." + dom):
            if motif is None:
                return ""
            m = re.search(motif, chemin)
            return m.group(1) if m else ""
    m = _MOTIF_ID_GENERIQUE.search(chemin.rstrip("/"))
    if not m or _DATE_AAAAMMJJ.match(m.group(1)):
        return ""
    return m.group(1)


# extensions d'un chemin qui ne sont pas des articles (images, médias,
# documents)
_EXT_NON_ARTICLE = frozenset((".jpg", ".jpeg", ".png", ".gif", ".webp",
                             ".bmp", ".svg", ".avif", ".tif", ".tiff",
                             ".ico", ".mp3", ".mp4", ".webm", ".mov",
                             ".pdf"))


def est_url_article(url):
    """True si l'URL peut être celle d'un article. Décision par
    extension du chemin (insensible à la casse) : suffisant pour
    les CDN d'images ; pas d'extension = considérée article. Une
    valeur qui n'est pas une URL est laissée au reste du traitement."""
    u = (url or "").strip().lower()
    if not u.startswith("http"):
        return True
    chemin = urllib.parse.urlsplit(u).path
    fin = chemin[chemin.rfind("/"):]
    return not any(fin.endswith(ext) for ext in _EXT_NON_ARTICLE)


def est_hote_google_news(hote):
    """True pour news.google.com et ses variantes nationales
    (news.google.fr...) : agrégateur, jamais un média."""
    hote = (hote or "").lower()
    return hote == "news.google.com" or hote.startswith("news.google.")
