"""Lecture des flux : RSS / Atom, sitemaps d'actualités, recherches
Google actualités.

Chaque lecture (lire_source) tourne dans un thread et rend un
dictionnaire {'flux', 'entrees', 'copyright', 'erreur',
'avertissement', 'duree_s'} ; aucune écriture en base ici
(polling.flux.integration s'en charge)."""

import re
import time
import xml.etree.ElementTree as ET
from datetime import UTC, datetime

from polling.flux import presse_etrangere as PRESSE
from polling.flux.google_news import (
    est_flux_google_news,
    est_lien_google,
    resoudre_liens_google,
)
from polling.outils import (
    ErreurFlux,
    est_url_article,
    parser_date,
    telecharger,
    texte_propre,
)

_URL_BRUTE_RE = re.compile(r"https?://[^\s\"'<>]+")
_GN_URL_RE = re.compile(r"https://news\.google\.com/rss/(?:articles|read)/")


def _url_article_de_secours(item, url_image):
    """Le <lien> de l'item n'est pas un article (image ou
    autre binaire) : ne pas s'arrêter à la première URL. On
    parcourt le reste de l'item — guid permalien d'abord, puis
    toute URL du XML brut de l'item (textes ET attributs href) —
    en ignorant les URL non articles (images...), jusqu'à trouver
    une URL d'article. Retourne '' si aucune."""
    g = item.find("guid")
    if g is not None and (g.get("isPermaLink") or "true").lower() != "false":
        cand = (g.text or "").strip()
        if (cand and cand.startswith("http")
                and cand != url_image
                and est_url_article(cand)):
            return cand
    try:
        brut = ET.tostring(item, encoding="unicode")
    except Exception:  # noqa: BLE001 (élément XML imprévisible : pas d'URL de secours)
        return ""
    for u in _URL_BRUTE_RE.findall(brut):
        u = u.rstrip(");,.\"'")
        if u == url_image or u.startswith(url_image):
            continue
        if _GN_URL_RE.match(u):        # lien de redirection google :
            continue                   # pas une cible directe
        if est_url_article(u):
            return u
    return ""


def extraire_entrees(racine):
    """RSS 2.0 ou Atom -> liste de dicts {id, titre, lien, date,
    contenu}."""
    entrees = []
    for item in racine.iter("item"):
        titre = item.findtext("title") or ""
        lien = (item.findtext("link") or "").strip()
        guid = (item.findtext("guid") or lien or "").strip()
        contenu = item.findtext("description") or ""
        # lien non article (image...) : chercher une URL
        # d'article ailleurs dans l'item au lieu de s'arrêter là
        lien_flux = lien        # lien EXACT reçu (url_origine)
        if lien and not est_url_article(lien):
            lien = _url_article_de_secours(item, lien) or lien
        date = parser_date(item.findtext("pubDate"))
        # média annoncé par l'item (Google actualités :
        # <source url="https://www.lesoir.be">Le Soir</source>) ; sert au
        # filtre de la presse étrangère avant la résolution du lien
        source = item.find("source")
        entrees.append({"id": guid, "titre": texte_propre(titre),
                        "lien": lien, "lien_flux": lien_flux,
                        "date": date,
                        "contenu": texte_propre(contenu),
                        "source_url": (source.get("url") or "").strip()
                        if source is not None else "",
                        "source_nom": texte_propre(source.text or "")
                        if source is not None else ""})
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for item in (racine.findall(".//a:entry", ns)
                 + racine.findall(".//{http://www.w3.org/2005/Atom}entry")):
        titre = item.findtext("a:title", default="", namespaces=ns)
        contenu = (item.findtext("a:summary", default="", namespaces=ns)
                   or item.findtext("a:content", default="", namespaces=ns))
        lien = ""
        for alt in item.findall("a:link", ns):
            if alt.get("rel") in (None, "alternate"):
                lien = alt.get("href") or ""
                break
        if not lien:
            lien = item.findtext("a:id", default="", namespaces=ns)
        lien = lien.strip()
        lien_flux = lien        # lien EXACT reçu (url_origine)
        # lien non article (image...) : chercher une URL
        # d'article ailleurs dans l'entrée
        if lien and not est_url_article(lien):
            lien = _url_article_de_secours(item, lien) or lien
        guid = (item.findtext("a:id", default="", namespaces=ns)
                or lien).strip()
        date = (parser_date(
            item.findtext("a:published", default=None, namespaces=ns))
            or parser_date(
                item.findtext("a:updated", default=None, namespaces=ns)))
        entrees.append({"id": guid, "titre": texte_propre(titre),
                        "lien": lien.strip(), "lien_flux": lien_flux,
                        "date": date,
                        "contenu": texte_propre(contenu)})
    vus, uniques = set(), []
    for e in entrees:
        if e["id"] and e["id"] not in vus:
            vus.add(e["id"])
            uniques.append(e)
    return uniques


def extraire_copyright_rss(racine):
    """Copyright du flux : RSS <copyright>, Dublin Core ou Atom
    <rights>."""
    canal = racine.find("channel")
    if canal is not None:
        cp = (canal.findtext("copyright") or "").strip()
        if cp:
            return texte_propre(cp)
        dc = canal.findtext("{http://purl.org/dc/elements/1.1/}rights")
        if dc and dc.strip():
            return texte_propre(dc.strip())
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for elem in racine.findall(".//a:rights", ns) + racine.findall(
            ".//{http://www.w3.org/2005/Atom}rights"):
        if elem.text and elem.text.strip():
            return texte_propre(elem.text)
    cp = (racine.findtext("copyright") or "").strip()
    return texte_propre(cp) if cp else ""


def lire_google_news(flux):
    """Lecture d'un flux Google actualités : RSS lu
    normalement, puis chaque lien de redirection news.google.com
    est résolu vers l'URL FINALE de l'article (décodage base64 des
    anciens liens, sinon signature + un POST batchexecute regroupé).
    Les entrées non résolues sont IGNORÉES ce passage (le flux
    redonne les mêmes items au suivant : pas de vide, pas de
    doublon). Les entrees gardent le guid google en champ id :
    stable d'un passage à l'autre."""
    resultat = lire_flux(flux)
    resultat["type"] = "Google actualités"
    if resultat["erreur"]:
        return resultat
    # presse étrangère : écartée avant la résolution (média annoncé par
    # Google), puis sur l'URL finale (polling/flux/presse_etrangere.py)
    PRESSE.filtrer(resultat)
    return PRESSE.filtrer(resoudre_liens_google(resultat))


def lire_flux(flux):
    """Interroge un flux RSS (exécutable dans un thread) :
    {'flux':..., 'entrees': [...], 'copyright': str, 'erreur': ...}."""
    url = flux["url"]
    resultat = {"flux": flux, "entrees": [], "copyright": "",
                "erreur": None, "avertissement": "", "type": "Flux RSS"}
    try:
        donnees = telecharger(url)
    except ErreurFlux as e:
        resultat["erreur"] = e
        return resultat
    try:
        racine = ET.fromstring(donnees)
    except ET.ParseError as e:
        apercu = donnees[:120].decode("utf-8",
                                      errors="replace").replace("\n", " ")
        if "<html" in apercu.lower():
            cause = ("XML invalide : le serveur renvoie une page HTML et "
                     "non un flux (mauvaise URL ou page anti-bot)")
        else:
            cause = f"XML invalide : {e}"
        resultat["erreur"] = ErreurFlux(cause, e, "xml", None)
        return resultat
    entrees = extraire_entrees(racine)
    resultat["copyright"] = extraire_copyright_rss(racine)
    if not entrees:
        resultat["avertissement"] = ("flux lu mais aucun article "
                                    "extrait")
    resultat["entrees"] = entrees
    return resultat


def parser_sitemap(donnees):
    """Sitemap d'actualités (urlset) -> entrées."""
    try:
        racine = ET.fromstring(donnees)
    except ET.ParseError as e:
        raise ErreurFlux(f"sitemap XML invalide : {e}", e, "xml", None) from e
    if racine.tag.split("}")[-1] == "sitemapindex":
        raise ErreurFlux("sitemap index (liste de sous-sitemaps) : "
                         "configurez directement le sous-sitemap des "
                         "articles dans la table flux", None, "sitemap",
                         None)
    entrees = []
    for u in racine:
        if u.tag.split("}")[-1] != "url":
            continue
        loc = titre = None
        date = None
        for c in u.iter():
            t = c.tag
            if t.endswith("}loc") or t == "loc":
                loc = (c.text or "").strip()
            elif t.endswith("}lastmod"):
                try:
                    date = datetime.fromisoformat(
                        (c.text or "").strip().replace("Z", "+00:00")
                    ).astimezone(UTC)
                except ValueError:
                    pass
            elif t.endswith("}publication_date"):
                date = date or parser_date((c.text or "").strip())
            elif (t.endswith("}title") and "news" in t.lower()
                  and c.text and c.text.strip()):
                titre = texte_propre(c.text)
        if loc:
            entrees.append({"id": loc, "titre": titre or "",
                            "lien": loc, "date": date, "contenu": ""})
    vus, uniques = set(), []
    for e in entrees:
        if e["id"] and e["id"] not in vus:
            vus.add(e["id"])
            uniques.append(e)
    return uniques


def lire_sitemap(source):
    """Interroge un sitemap (thread) ; même contrat que lire_flux."""
    url = source["url"]
    resultat = {"flux": source, "entrees": [], "copyright": "",
                "erreur": None, "avertissement": "", "type": "Sitemap"}
    try:
        donnees = telecharger(url)
    except ErreurFlux as e:
        resultat["erreur"] = e
        return resultat
    try:
        entrees = parser_sitemap(donnees)
    except ErreurFlux as e:
        resultat["erreur"] = e
        return resultat
    if not entrees:
        resultat["avertissement"] = ("sitemap lu mais aucune URL "
                                    "extraite")
    entrees.sort(key=lambda e: e["date"] or datetime(
        1970, 1, 1, tzinfo=UTC), reverse=True)
    resultat["entrees"] = entrees
    return resultat


def lire_source(source):
    """Dispatch unifié RSS / sitemap / Google actualités +
    durée de la tentative (resultat['duree_s'] pour le
    journal en base)."""
    t0 = time.time()
    if est_flux_google_news(source.get("url", "")):
        resultat = lire_google_news(source)
    elif (source.get("type") == "sitemap"
            or "sitemap" in source["média"].lower()):
        resultat = lire_sitemap(source)
    else:
        resultat = lire_flux(source)
        # flux dont les liens sont des liens Google (flux
        # Google déclaré sous une autre forme d'URL) : résolus comme
        # un flux Google, sinon ils entreraient tels quels en base
        if not resultat["erreur"] and any(
                est_lien_google(e.get("lien")) for e in resultat["entrees"]):
            resultat["type"] = "Google actualités"
            PRESSE.filtrer(resultat)
            resultat = resoudre_liens_google(resultat)
    # presse étrangère, sur l'URL (finale) des articles, si le filtre est
    # activé pour ce type de flux ; sans effet sur des entrées déjà
    # filtrées (Google actualités)
    PRESSE.filtrer(resultat)
    resultat["duree_s"] = round(time.time() - t0, 2)
    return resultat
