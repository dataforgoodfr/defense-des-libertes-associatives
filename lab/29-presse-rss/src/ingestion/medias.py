"""Médias (table fournisseur_source) des articles, quelle que soit
l'entrée qui les apporte : retrouver le média d'une URL par son
domaine, le créer s'il est inconnu, le nommer.

Un article est toujours rangé sous le média qui l'a PUBLIÉ (le site
de l'URL), pas sous l'outil qui l'a trouvé (Google actualités, un
autre agrégateur, un import) : l'alternance des médias au scraping,
le repérage des médias qui bloquent et les rapports par média valent
ainsi pour le vrai site."""

import urllib.parse

from commun import journal as JOURNAL
from commun import urls as URLS
from commun.dates import date_sql, maintenant

# Domaine -> nom du média, pour nommer le média d'une page dont le
# fournisseur n'est pas connu (trouver_media crée alors le média sous ce
# nom). Un domaine absent : média nommé d'après son domaine.
DOMAINES_MEDIAS = {
    "lemonde.fr": "Le Monde",
    "telerama.fr": "Télérama",
    "humanite.fr": "L'Humanité",
    "lefigaro.fr": "Le Figaro",
    "francetvinfo.fr": "France Info",
    "franceinfo.fr": "France Info",
    "huffingtonpost.fr": "Le HuffPost",
    "la-croix.com": "La Croix",
    "liberation.fr": "Libération",
    "bfmtv.com": "BFM",
    "ouest-france.fr": "Ouest France",
    "bienpublic.com": "Le Bien Public",
    "estrepublicain.fr": "L'Est Républicain",
    "ledauphine.com": "Le Dauphiné Libéré",
    "tsugi.fr": "Tsugi",
    "lascene.com": "La Scène",
    "placegrenet.fr": "Place Grenet",
    "moselle.tv": "Moselle TV",
    "melty.fr": "Melty",
    "splann.org": "Splann",
    "lasemaine.fr": "La Semaine",
    "rue89lyon.fr": "Rue 89 Lyon",
    "lyoncapitale.fr": "Lyon Capitale",
    "radiofrance.fr": "Radio France",
    "marianne.net": "Marianne",
    "mediapart.fr": "Mediapart",
    "tf1info.fr": "TF1 Info",
    "lesjours.fr": "Les Jours",
    "culturelink.fr": "Culturelink",
    "lecourrierdelamayenne.fr": "Le Courrier de la Mayenne",
    "lavoixdunord.fr": "La Voix du Nord",
    "lardennais.fr": "L'Ardennais",
    "lunion.fr": "L'Union",
    "ici.fr": "Ici",
    "actu.fr": "Actu.fr",
    "france3-regions.franceinfo.fr": "France 3 régions",
    "reporterre.net": "Reporterre",
    "metropole.nantes.fr": "Nantes Métropole",
    "courrierinternational.com": "Courrier international",
}


def deviner_media(url):
    """Nom du média d'une URL d'après DOMAINES_MEDIAS ('' si inconnu)."""
    try:
        hote = urllib.parse.urlsplit(url).hostname or ""
    except ValueError:
        return ""
    hote = hote.lower()
    if hote.startswith("www."):
        hote = hote[4:]
    for domaine, media in DOMAINES_MEDIAS.items():
        if hote == domaine or hote.endswith("." + domaine):
            return media
    return ""


def trouver_media_par_domaine(conn, url):
    """Id du fournisseur_source dont domaine_principal correspond au
    domaine de l'URL (www. retiré, casse ignorée), sous-domaines
    compris (fr.news.yahoo.com -> news.yahoo.com -> yahoo.com) ; None
    sinon."""
    hote = (urllib.parse.urlsplit(url or "").hostname or "").lower()
    if hote.startswith("www."):
        hote = hote[4:]
    if not hote:
        return None
    morceaux = hote.split(".")
    for k in range(len(morceaux) - 1):
        candidat = ".".join(morceaux[k:])
        r = conn.execute(
            "SELECT id FROM fournisseur_source WHERE LOWER(REPLACE("
            "COALESCE(domaine_principal, ''), 'www.', '')) = ? "
            "LIMIT 1", (candidat,)).fetchone()
        if r:
            return r[0]
    return None


def media_pour_url(conn, url, defaut=None, creer=False, origine=""):
    """Média d'un article dont on ne connaît que l'URL : celui du
    domaine s'il est connu ; sinon, avec creer, un média est créé pour
    ce domaine (nom = domaine, catégorie « Autre », à revoir : rapport
    bilan, nouveaux médias) ; à défaut, `defaut`. Jamais de média pour
    un agrégateur (news.google.*). origine : qui a trouvé l'article,
    pour la trace."""
    media = trouver_media_par_domaine(conn, url)
    if media:
        return media
    dom = URLS.domaine(url or "")
    if not creer or not dom or URLS.est_hote_google_news(dom):
        return defaut
    ligne = conn.execute("SELECT id FROM fournisseur_source WHERE nom = ?",
                         (dom,)).fetchone()
    if ligne:
        return ligne[0]
    cur = conn.execute(
        "INSERT INTO fournisseur_source (nom, type, domaine_principal, "
        "categorie, date_maj_utc) VALUES (?, 'Média', ?, 'Autre', ?)",
        (dom, dom, date_sql(maintenant())))
    JOURNAL.log(f"    [NOUVEAU MÉDIA] {dom} (article trouvé via "
                f"{origine or 'une URL'}, catégorie Autre)")
    return cur.lastrowid


def trouver_media(conn, nom, url=None):
    """Id du média par son NOM, créé au besoin (catégorie Autre, domaine
    de l'URL) ; None sans nom. Sert quand le média n'est connu que par
    le nom déduit de la page (URL saisie à la main, autre entrée)."""
    nom_propre = (nom or "").strip()
    if not nom_propre:
        return None
    ligne = conn.execute(
        "SELECT id FROM fournisseur_source WHERE nom = ?",
        (nom_propre,)).fetchone()
    if ligne:
        return ligne[0]
    domaine = None
    try:
        domaine = urllib.parse.urlsplit(url).netloc.lower() or None
    except ValueError:
        pass
    cur = conn.execute(
        "INSERT INTO fournisseur_source "
        "(nom, domaine_principal, categorie, date_maj_utc) "
        "VALUES (?, ?, 'Autre', ?)",
        (nom_propre, domaine, date_sql(maintenant())))
    return cur.lastrowid
