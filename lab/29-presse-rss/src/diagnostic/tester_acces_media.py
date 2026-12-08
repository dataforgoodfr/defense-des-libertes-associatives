#!/usr/bin/env python3
"""
tester_acces_media.py — diagnostic de l'accès aux médias
========================================================
Script autonome, à lancer au besoin (n'écrit rien dans la base).
Teste, pour les principaux médias français (rubriques politique & culture),
4 voies d'accès aux articles :

  1. RSS          – flux de rubrique (candidats connus + auto-découverte)
  2. Sitemap      – robots.txt -> sitemaps (news sitemap en priorité)
  3. Page web     – page rubrique (listing) + page article (niveau 2)
  4. Google News  – flux RSS de recherche "site:domaine when:1d"

et propose les notes N1 (RSS seul, /5) et N2 (page article, /8) du barème
du tableau "Médias FR – complexité de scraping".

Installation
------------
    Bibliothèque standard seule. feedparser et trafilatura sont
    facultatifs (meilleure analyse s'ils sont présents) :
    uv run --with feedparser --with trafilatura python src/diagnostic/tester_acces_media.py

Exemples (depuis lab/29-presse-rss/)
------------------------------------
    uv run python src/diagnostic/tester_acces_media.py                          # tous les médias
    uv run python src/diagnostic/tester_acces_media.py --only "Le Monde,Franceinfo"
    uv run python src/diagnostic/tester_acces_media.py --no-article             # niveau 1 seulement
    uv run python src/diagnostic/tester_acces_media.py --articles 5 --out resultats
    uv run python src/diagnostic/tester_acces_media.py --config mes_medias.json # liste perso

Sorties (dossier --out, par défaut ./resultats_<date>) :
    resultats.csv   une ligne par média, notes N1/N2 proposées
    resultats.json  détail complet de chaque test
    rapport.md      synthèse lisible

Bonnes pratiques intégrées : délai entre requêtes d'un même site, robots.txt
respecté pour les pages article (désactivable avec --ignore-robots), un petit
nombre d'articles échantillonnés par média.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import http.client
import http.cookiejar
import json
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import urllib.robotparser
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path
from urllib.parse import quote, urljoin, urlparse

try:
    import feedparser  # type: ignore[import-not-found]
except ImportError:
    feedparser = None

try:
    import trafilatura  # type: ignore[import-not-found]
except ImportError:
    trafilatura = None


# --------------------------------------------------------------------------
# Configuration des médias
# --------------------------------------------------------------------------
# rss    : URL candidates par rubrique (testées dans l'ordre ; si aucune ne
#          marche, le script cherche les flux annoncés dans les pages)
# pages  : page rubrique (listing) par rubrique
# gnews  : domaine pour la requête Google News (par défaut = domain)

def declarer_media(name, domain, rss=None, pages=None, gnews=None, group=""):
    rss = rss or {}
    pages = pages or {
        "politique": f"https://www.{domain}/politique/",
        "culture": f"https://www.{domain}/culture/",
    }
    return {
        "name": name, "domain": domain, "group": group,
        "rss": {"politique": rss.get("politique", []), "culture": rss.get("culture", [])},
        "pages": pages, "gnews": gnews or domain,
    }


MEDIAS = [
    # --- Nationaux -------------------------------------------------------
    declarer_media("Le Monde", "lemonde.fr",
      {"politique": ["https://www.lemonde.fr/politique/rss_full.xml"],
       "culture": ["https://www.lemonde.fr/culture/rss_full.xml"]}),
    declarer_media("Le Figaro", "lefigaro.fr",
      {"politique": ["https://www.lefigaro.fr/rss/figaro_politique.xml"],
       "culture": ["https://www.lefigaro.fr/rss/figaro_culture.xml"]},
      {"politique": "https://www.lefigaro.fr/politique", "culture": "https://www.lefigaro.fr/culture"}),
    declarer_media("Libération", "liberation.fr",
      {"politique": ["https://www.liberation.fr/arc/outboundfeeds/rss/category/politique/?outputType=xml"],
       "culture": ["https://www.liberation.fr/arc/outboundfeeds/rss/category/culture/?outputType=xml"]}),
    declarer_media("Le Parisien", "leparisien.fr",
      {"politique": ["https://feeds.leparisien.fr/leparisien/rss/politique"],
       "culture": ["https://feeds.leparisien.fr/leparisien/rss/culture-loisirs"]},
      {"politique": "https://www.leparisien.fr/politique/", "culture": "https://www.leparisien.fr/culture-loisirs/"}),
    declarer_media("Les Échos", "lesechos.fr", {},
      {"politique": "https://www.lesechos.fr/politique-societe", "culture": "https://www.lesechos.fr/weekend"}),
    declarer_media("L'Opinion", "lopinion.fr", {"politique": ["https://www.lopinion.fr/rss"]},
      {"politique": "https://www.lopinion.fr/politique", "culture": "https://www.lopinion.fr/culture"}),
    declarer_media("La Croix", "la-croix.com", {},
      {"politique": "https://www.la-croix.com/france", "culture": "https://www.la-croix.com/culture"}),
    declarer_media("L'Humanité", "humanite.fr",
      {"politique": ["https://www.humanite.fr/rss/actu.rss", "https://humanite.fr/rss/actu.rss"]},
      {"politique": "https://www.humanite.fr/politique", "culture": "https://www.humanite.fr/culture-et-savoirs"}),
    declarer_media("Mediapart", "mediapart.fr", {"politique": ["https://www.mediapart.fr/articles/feed"]},
      {"politique": "https://www.mediapart.fr/journal/france", "culture": "https://www.mediapart.fr/journal/culture-et-idees"}),
    declarer_media("20 Minutes", "20minutes.fr",
      {"politique": ["https://www.20minutes.fr/feeds/rss-politique.xml"],
       "culture": ["https://www.20minutes.fr/feeds/rss-culture.xml", "https://www.20minutes.fr/feeds/rss-arts-stars.xml"]},
      {"politique": "https://www.20minutes.fr/politique/", "culture": "https://www.20minutes.fr/arts-stars/"}),
    declarer_media("Franceinfo", "francetvinfo.fr",
      {"politique": ["https://www.francetvinfo.fr/politique.rss"],
       "culture": ["https://www.francetvinfo.fr/culture.rss"]}),
    declarer_media("BFMTV", "bfmtv.com",
      {"politique": ["https://www.bfmtv.com/rss/politique/"],
       "culture": ["https://www.bfmtv.com/rss/people/", "https://www.bfmtv.com/rss/culture/"]},
      {"politique": "https://www.bfmtv.com/politique/", "culture": "https://www.bfmtv.com/people/"}),
    declarer_media("France 24", "france24.com",
      {"politique": ["https://www.france24.com/fr/france/rss"],
       "culture": ["https://www.france24.com/fr/culture/rss"]},
      {"politique": "https://www.france24.com/fr/france/", "culture": "https://www.france24.com/fr/culture/"}),
    declarer_media("RFI", "rfi.fr",
      {"politique": ["https://www.rfi.fr/fr/france/rss"],
       "culture": ["https://www.rfi.fr/fr/culture/rss"]},
      {"politique": "https://www.rfi.fr/fr/france/", "culture": "https://www.rfi.fr/fr/culture/"}),
    declarer_media("Radio France (Inter, Culture)", "radiofrance.fr", {},
      {"politique": "https://www.radiofrance.fr/franceinter", "culture": "https://www.radiofrance.fr/franceculture"}),
    declarer_media("Public Sénat", "publicsenat.fr", {},
      {"politique": "https://www.publicsenat.fr/", "culture": "https://www.publicsenat.fr/"}),
    declarer_media("Le Point", "lepoint.fr",
      {"politique": ["https://www.lepoint.fr/politique/rss.xml"],
       "culture": ["https://www.lepoint.fr/culture/rss.xml"]}),
    declarer_media("L'Express", "lexpress.fr",
      {"politique": ["https://www.lexpress.fr/arc/outboundfeeds/rss/politique.xml", "https://www.lexpress.fr/rss/politique.xml"],
       "culture": ["https://www.lexpress.fr/arc/outboundfeeds/rss/culture.xml", "https://www.lexpress.fr/rss/culture.xml"]}),
    declarer_media("L'Obs", "nouvelobs.com",
      {"politique": ["https://www.nouvelobs.com/politique/rss.xml"],
       "culture": ["https://www.nouvelobs.com/culture/rss.xml"]}),
    declarer_media("Marianne", "marianne.net", {"politique": ["https://www.marianne.net/rss.xml"]},
      {"politique": "https://www.marianne.net/politique", "culture": "https://www.marianne.net/culture"}),
    declarer_media("Télérama", "telerama.fr", {}, {"culture": "https://www.telerama.fr/"}),
    declarer_media("Les Inrocks", "lesinrocks.com", {"culture": ["https://www.lesinrocks.com/feed/"]},
      {"politique": "https://www.lesinrocks.com/actu/", "culture": "https://www.lesinrocks.com/"}),
    declarer_media("HuffPost FR", "huffingtonpost.fr",
      {"politique": ["https://www.huffingtonpost.fr/politique/rss_feed.xml", "https://www.huffingtonpost.fr/feeds/index.xml"],
       "culture": ["https://www.huffingtonpost.fr/culture/rss_feed.xml"]}),
    declarer_media("Slate.fr", "slate.fr", {},
      {"politique": "https://www.slate.fr/politique", "culture": "https://www.slate.fr/culture"}),
    # --- Régionaux -------------------------------------------------------
    declarer_media("Ouest-France", "ouest-france.fr",
      {"politique": ["https://www.ouest-france.fr/rss/politique", "https://www.ouest-france.fr/rss-en-continu.xml"],
       "culture": ["https://www.ouest-france.fr/rss/culture", "https://www.ouest-france.fr/rss-en-continu.xml"]}),
    declarer_media("Sud Ouest", "sudouest.fr",
      {"politique": ["https://www.sudouest.fr/politique/rss.xml"],
       "culture": ["https://www.sudouest.fr/culture/rss.xml"]}),
    declarer_media("La Voix du Nord", "lavoixdunord.fr", {}, group="Rossel"),
    declarer_media("Le Télégramme", "letelegramme.fr",
      {"politique": ["https://www.letelegramme.fr/rss.xml"], "culture": ["https://www.letelegramme.fr/rss.xml"]}),
    declarer_media("La Dépêche du Midi", "ladepeche.fr",
      {"politique": ["https://www.ladepeche.fr/rss/politique.rss", "https://www.ladepeche.fr/rss/home.rss"],
       "culture": ["https://www.ladepeche.fr/rss/culture.rss", "https://www.ladepeche.fr/rss/home.rss"]},
      group="La Dépêche"),
    declarer_media("Midi Libre", "midilibre.fr",
      {"politique": ["https://www.midilibre.fr/rss/politique.rss"], "culture": ["https://www.midilibre.fr/rss/culture.rss"]},
      group="La Dépêche"),
    declarer_media("Le Progrès (EBRA)", "leprogres.fr",
      {"politique": ["https://www.leprogres.fr/politique/rss", "https://www.leprogres.fr/rss"],
       "culture": ["https://www.leprogres.fr/culture-loisirs/rss", "https://www.leprogres.fr/rss"]},
      {"politique": "https://www.leprogres.fr/politique", "culture": "https://www.leprogres.fr/culture-loisirs"}, group="EBRA"),
    declarer_media("Le Dauphiné Libéré (EBRA)", "ledauphine.com",
      {"politique": ["https://www.ledauphine.com/politique/rss", "https://www.ledauphine.com/rss"],
       "culture": ["https://www.ledauphine.com/culture-loisirs/rss", "https://www.ledauphine.com/rss"]},
      {"politique": "https://www.ledauphine.com/politique", "culture": "https://www.ledauphine.com/culture-loisirs"}, group="EBRA"),
    declarer_media("L'Est Républicain (EBRA)", "estrepublicain.fr",
      {"politique": ["https://www.estrepublicain.fr/politique/rss", "https://www.estrepublicain.fr/rss"],
       "culture": ["https://www.estrepublicain.fr/culture-loisirs/rss", "https://www.estrepublicain.fr/rss"]},
      {"politique": "https://www.estrepublicain.fr/politique", "culture": "https://www.estrepublicain.fr/culture-loisirs"}, group="EBRA"),
    declarer_media("La Montagne", "lamontagne.fr", {}, group="Centre France"),
    declarer_media("Nice-Matin", "nicematin.com", {}),
    declarer_media("La Provence", "laprovence.com", {}),
    declarer_media("La Nouvelle République", "lanouvellerepublique.fr", {}),
    declarer_media("France 3 Régions", "france3-regions.francetvinfo.fr",
      {"politique": ["https://france3-regions.francetvinfo.fr/bretagne/rss"],
       "culture": ["https://france3-regions.francetvinfo.fr/bretagne/rss"]},
      {"politique": "https://france3-regions.francetvinfo.fr/bretagne", "culture": "https://france3-regions.francetvinfo.fr/bretagne"}),
    declarer_media("ici (ex-France Bleu)", "francebleu.fr",
      {"politique": ["https://www.francebleu.fr/rss/infos.xml"], "culture": ["https://www.francebleu.fr/rss/infos.xml"]},
      {"politique": "https://www.francebleu.fr/infos", "culture": "https://www.francebleu.fr/culture"}),
    declarer_media("actu.fr", "actu.fr", {}),
]

RUBRIQUES = ("politique", "culture")
MOTS_CLES_RUBRIQUES = {
    "politique": ("politique", "elections", "gouvernement", "assemblee", "senat", "france"),
    "culture": ("culture", "cinema", "musique", "livres", "arts", "spectacle", "loisirs", "people"),
}

UA_NAVIGATEUR = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
UA_ROBOT_DEFAUT = "VeilleMediasTest/0.1 (+contact: a-renseigner@example.org)"
ROBOTS_IA = ("GPTBot", "CCBot", "Google-Extended", "ClaudeBot", "anthropic-ai", "PerplexityBot", "Bytespider")
MAINTENANT = datetime.now(UTC)


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------
@dataclass
class Reponse:
    url: str
    status: int = 0
    final_url: str = ""
    headers: dict = field(default_factory=dict)
    cookies: list = field(default_factory=list)
    body: bytes = b""
    elapsed: float = 0.0
    error: str = ""

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300 and not self.error

    @property
    def text(self) -> str:
        for enc in ("utf-8", "latin-1"):
            try:
                return self.body.decode(enc)
            except UnicodeDecodeError:
                continue
        return self.body.decode("utf-8", "replace")


class _SansRedirection(urllib.request.HTTPRedirectHandler):
    """Ne suit pas les redirections : la réponse 3xx est renvoyée telle
    quelle (sous forme d'HTTPError, lue comme une réponse)."""

    def redirect_request(self, *args, **kwargs):
        return None


class ClientHttp:
    """Client HTTP de la bibliothèque standard (urllib) : une « session »
    par thread (cookies conservés d'une requête à l'autre, comme un
    navigateur), avec ou sans suivi des redirections."""

    def __init__(self, bot_ua: str, timeout: float, delay: float, max_bytes: int = 25_000_000):
        self.bot_ua, self.timeout, self.delay, self.max_bytes = bot_ua, timeout, delay, max_bytes
        self._local = threading.local()

    def _session(self, allow_redirects: bool):
        """(ouvreur, cookies) du thread courant ; les deux ouvreurs (avec
        et sans redirections) partagent les mêmes cookies."""
        if not hasattr(self._local, "cookies"):
            self._local.cookies = http.cookiejar.CookieJar()
            cookies = urllib.request.HTTPCookieProcessor(self._local.cookies)
            self._local.ouvreurs = {
                True: urllib.request.build_opener(cookies),
                False: urllib.request.build_opener(cookies, _SansRedirection()),
            }
        return self._local.ouvreurs[allow_redirects], self._local.cookies

    def ua(self, mode: str) -> str:
        return UA_NAVIGATEUR if mode == "browser" else self.bot_ua

    def get(self, url: str, mode: str = "bot", extra_headers: dict | None = None,
            allow_redirects: bool = True) -> Reponse:
        headers = {
            "User-Agent": self.ua(mode),
            "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.6",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/rss+xml,*/*;q=0.8",
        }
        headers.update(extra_headers or {})
        r = Reponse(url=url)
        t0 = time.monotonic()
        ouvreur, cookies = self._session(allow_redirects)
        try:
            try:
                resp = ouvreur.open(urllib.request.Request(url, headers=headers),
                                    timeout=self.timeout)
            except urllib.error.HTTPError as e:
                resp = e   # 4xx, 5xx (ou 3xx non suivie) : une réponse comme une autre
            with resp:
                r.status = resp.code
                r.final_url = resp.geturl()
                r.headers = {k.lower(): v for k, v in resp.headers.items()}
                chunks, size = [], 0
                while chunk := resp.read(65536):
                    chunks.append(chunk)
                    size += len(chunk)
                    if size > self.max_bytes:
                        r.error = "réponse tronquée (taille max atteinte)"
                        break
                r.body = b"".join(chunks)
        except (OSError, ValueError, http.client.HTTPException) as e:
            # URLError, délai dépassé, connexion coupée, URL invalide
            r.error = f"{type(e).__name__}: {str(e)[:150]}"
        r.cookies = [c.name for c in cookies]
        r.elapsed = round(time.monotonic() - t0, 2)
        if r.body[:2] == b"\x1f\x8b":
            try:
                r.body = gzip.decompress(r.body)
            except OSError:
                pass
        time.sleep(self.delay)
        return r


# --------------------------------------------------------------------------
# Détection des protections
# --------------------------------------------------------------------------
def detecter_protection(r: Reponse) -> dict:
    h, body = r.headers, r.text[:200_000].lower() if r.body else ""
    cookies = " ".join(r.cookies).lower() + " " + h.get("set-cookie", "").lower()
    vendors = set()
    challenge = False

    if "x-datadome" in h or "x-dd-b" in h or "datadome" in cookies or "captcha-delivery.com" in body:
        vendors.add("DataDome")
        challenge |= "captcha-delivery.com" in body or r.status in (403, 401)
    if "cf-ray" in h or "cloudflare" in h.get("server", "").lower():
        vendors.add("Cloudflare")
        if "cf-mitigated" in h or "challenge-platform" in body or "just a moment" in body:
            challenge = True
    if "_abck" in cookies or "bm_sz" in cookies or "akamai" in h.get("server", "").lower() \
            or any(k.startswith("x-akamai") for k in h):
        vendors.add("Akamai")
        if r.status == 403 and "reference #" in body:
            challenge = True
    if "_px" in cookies or "px-captcha" in body or "perimeterx" in body:
        vendors.add("PerimeterX/HUMAN")
        challenge |= "px-captcha" in body
    if "x-iinfo" in h or "incap_ses" in cookies or "visid_incap" in cookies:
        vendors.add("Imperva")
    if "fastly" in h.get("via", "").lower() or "x-fastly-request-id" in h:
        vendors.add("Fastly (CDN)")
    if r.status in (401, 403, 429, 451, 503) and not r.error:
        challenge = True

    advanced = bool(vendors & {"DataDome", "Akamai", "PerimeterX/HUMAN", "Imperva"})
    return {"vendors": sorted(vendors), "blocked": challenge or bool(r.error and r.status == 0),
            "advanced_bot_mgmt": advanced}


# --------------------------------------------------------------------------
# Parsing de dates / XML
# --------------------------------------------------------------------------
def lire_date(s: str | None) -> datetime | None:
    if not s:
        return None
    s = s.strip()
    try:
        d = parsedate_to_datetime(s)
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except (TypeError, ValueError, IndexError):
        pass
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except ValueError:
        return None


def nom_local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower() if "}" in tag else tag.split(":")[-1].lower()


def sans_balises(s: str) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def lire_flux(body: bytes) -> list[dict] | None:
    """Retourne la liste des items {title, link, date, summary_len, content_len, categories}."""
    items = []
    if feedparser is not None:
        fp = feedparser.parse(body)
        if not fp.entries and (fp.bozo or not fp.version):
            return None
        for e in fp.entries:
            d = None
            for key in ("published", "updated"):
                if e.get(key):
                    d = lire_date(e.get(key))
                    if d:
                        break
            content = " ".join(c.get("value", "") for c in e.get("content", []) or [])
            items.append({
                "title": sans_balises(e.get("title", "")), "link": e.get("link", ""), "date": d,
                "summary_len": len(sans_balises(e.get("summary", ""))),
                "content_len": len(sans_balises(content)),
                "categories": [t.get("term", "") for t in e.get("tags", []) or []],
            })
        return items if fp.entries or not fp.bozo else None
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return None
    if nom_local(root.tag) not in ("rss", "feed", "rdf"):
        return None
    for el in root.iter():
        if nom_local(el.tag) not in ("item", "entry"):
            continue
        it = {"title": "", "link": "", "date": None, "summary_len": 0, "content_len": 0, "categories": []}
        for c in el:
            t = nom_local(c.tag)
            if t == "title":
                it["title"] = sans_balises(c.text or "")
            elif t == "link":
                it["link"] = (c.text or c.get("href") or "").strip() or it["link"]
            elif t in ("pubdate", "published", "updated", "date") and not it["date"]:
                it["date"] = lire_date(c.text)
            elif t in ("description", "summary"):
                it["summary_len"] = len(sans_balises(c.text or ""))
            elif t in ("encoded", "content"):
                it["content_len"] = len(sans_balises(c.text or ""))
            elif t in ("category", "subject"):
                it["categories"].append((c.text or c.get("term") or "").strip())
        items.append(it)
    return items


def decouvrir_flux(html: str, base: str) -> list[str]:
    out = []
    for m in re.finditer(r"<link\b[^>]*>", html, re.I):
        tag = m.group(0)
        if re.search(r"rel=[\"']?alternate", tag, re.I) and re.search(r"(rss|atom)\+xml", tag, re.I):
            href = re.search(r"href=[\"']([^\"']+)", tag, re.I)
            if href:
                out.append(urljoin(base, unescape(href.group(1))))
    return list(dict.fromkeys(out))


# --------------------------------------------------------------------------
# 1. RSS
# --------------------------------------------------------------------------
def mesures_flux(items: list[dict]) -> dict:
    dates = sorted([i["date"] for i in items if i["date"]], reverse=True)
    m = {"items": len(items), "dated_items": len(dates)}
    if dates:
        span = (dates[0] - dates[-1]).total_seconds() / 3600
        m.update({
            "newest": dates[0].isoformat(), "oldest": dates[-1].isoformat(),
            "span_hours": round(span, 1),
            "items_last_1h": sum(d > MAINTENANT - timedelta(hours=1) for d in dates),
            "items_last_24h": sum(d > MAINTENANT - timedelta(hours=24) for d in dates),
            "age_newest_hours": round((MAINTENANT - dates[0]).total_seconds() / 3600, 1),
        })
        rate = len(dates) / span if span > 0 else None
        m["items_per_hour"] = round(rate, 1) if rate else None
        # Risque de perte en polling 60 min : le flux doit couvrir nettement plus d'1 h
        if span < 1.5 and len(dates) >= 10:
            m["loss_risk_60min"] = "Élevé"
        elif span < 3 and len(dates) >= 10:
            m["loss_risk_60min"] = "Moyen"
        else:
            m["loss_risk_60min"] = "Faible"
    sl = [i["summary_len"] for i in items]
    m["avg_summary_len"] = round(sum(sl) / len(sl)) if sl else 0
    m["full_content_in_feed"] = any(i["content_len"] > 1500 for i in items)
    m["has_categories"] = any(i["categories"] for i in items)
    return m


def tester_url_flux(http: ClientHttp, url: str) -> dict:
    r = http.get(url, "bot")
    res = {"url": url, "status": r.status, "error": r.error, "elapsed_s": r.elapsed,
           "protection": detecter_protection(r), "ua_used": "bot"}
    if not r.ok:  # second essai avec UA navigateur : le blocage dépend-il de l'UA ?
        r2 = http.get(url, "browser")
        res["status_browser_ua"] = r2.status
        if r2.ok:
            r, res["ua_used"] = r2, "browser"
            res["protection"] = detecter_protection(r2)
    if not r.ok:
        return res
    items = lire_flux(r.body)
    if items is None:
        res["error"] = "pas un flux RSS/Atom valide"
        return res
    res["valid"] = True
    res.update(mesures_flux(items))
    res["sample_links"] = [i["link"] for i in items if i["link"]][:10]
    # Requête conditionnelle : le serveur supporte-t-il ETag / Last-Modified ?
    cond = {}
    if r.headers.get("etag"):
        cond["If-None-Match"] = r.headers["etag"]
    if r.headers.get("last-modified"):
        cond["If-Modified-Since"] = r.headers["last-modified"]
    res["etag"] = bool(r.headers.get("etag"))
    res["last_modified"] = bool(r.headers.get("last-modified"))
    if cond:
        r3 = http.get(url, res["ua_used"], cond)
        res["conditional_get_304"] = r3.status == 304
    return res


def trouver_flux(http: ClientHttp, media: dict, rubric: str, page_html: dict) -> dict:
    tried = []
    for url in media["rss"].get(rubric, []):
        res = tester_url_flux(http, url)
        res["source"] = "candidat"
        tried.append(res)
        if res.get("valid"):
            res["general_feed"] = not any(k in url.lower() for k in MOTS_CLES_RUBRIQUES[rubric])
            res["tried"] = [t["url"] for t in tried]
            return res
    # Auto-découverte : flux annoncés dans la page rubrique puis la home
    for where in (rubric, "_home"):
        html, base = page_html.get(where, ("", ""))
        feeds = decouvrir_flux(html, base)
        feeds.sort(key=lambda u: not any(k in u.lower() for k in MOTS_CLES_RUBRIQUES[rubric]))
        for url in feeds[:4]:
            if url in [t["url"] for t in tried]:
                continue
            res = tester_url_flux(http, url)
            res["source"] = f"auto-découverte ({'page rubrique' if where == rubric else 'home'})"
            tried.append(res)
            if res.get("valid"):
                res["general_feed"] = not any(k in url.lower() for k in MOTS_CLES_RUBRIQUES[rubric])
                res["tried"] = [t["url"] for t in tried]
                return res
    last = tried[-1] if tried else {}
    return {"valid": False, "tried": [t["url"] for t in tried],
            "last_status": last.get("status"), "last_error": last.get("error"),
            "protection": last.get("protection", {})}


# --------------------------------------------------------------------------
# 2. Sitemap + robots.txt
# --------------------------------------------------------------------------
def lire_robots(text: str) -> dict:
    sitemaps = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", text)
    groups: dict[str, list[str]] = {}
    agents, seen_rule = [], False
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        k, v = (x.strip() for x in line.split(":", 1))
        k = k.lower()
        if k == "user-agent":
            if seen_rule:
                agents, seen_rule = [], False
            agents.append(v.lower())
        elif k in ("allow", "disallow"):
            seen_rule = True
            if k == "disallow":
                for a in agents:
                    groups.setdefault(a, []).append(v)
    blocked_ai = [b for b in ROBOTS_IA if "/" in groups.get(b.lower(), [])]
    return {"sitemaps": list(dict.fromkeys(sitemaps)), "ai_bots_blocked": blocked_ai}


def base_site(domain: str) -> str:
    return f"https://www.{domain}" if domain.count(".") == 1 else f"https://{domain}"


def telecharger_robots(http: ClientHttp, domain: str):
    r = http.get(base_site(domain) + "/robots.txt", "bot")
    if not r.ok:
        return r.status, "", None
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(r.text.splitlines())
    return r.status, r.text, rp


def lire_sitemap(body: bytes) -> dict:
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return {"error": "XML invalide"}
    kind = nom_local(root.tag)
    if kind == "sitemapindex":
        children = []
        for sm in root:
            loc = lastmod = None
            for c in sm:
                if nom_local(c.tag) == "loc":
                    loc = (c.text or "").strip()
                elif nom_local(c.tag) == "lastmod":
                    lastmod = lire_date(c.text)
            if loc:
                children.append({"loc": loc, "lastmod": lastmod})
        return {"kind": "index", "children": children}
    urls = []
    for u in root:
        if nom_local(u.tag) != "url":
            continue
        rec = {"loc": None, "date": None, "news": False}
        for c in u.iter():
            t = nom_local(c.tag)
            if t == "loc" and rec["loc"] is None:
                rec["loc"] = (c.text or "").strip()
            elif t == "publication_date":
                rec["date"], rec["news"] = lire_date(c.text), True
            elif t == "lastmod" and rec["date"] is None:
                rec["date"] = lire_date(c.text)
        if rec["loc"]:
            urls.append(rec)
    return {"kind": "urlset", "urls": urls}


def tester_sitemap(http: ClientHttp, media: dict, robots_status: int, robots_text: str) -> dict:
    base = base_site(media["domain"])
    res: dict = {"robots_status": robots_status}
    robots = lire_robots(robots_text) if robots_text else {"sitemaps": [], "ai_bots_blocked": []}
    res.update(robots)
    t = http.get(base + "/.well-known/tdmrep.json", "bot")
    res["tdmrep_json"] = t.ok and t.text.strip().startswith(("[", "{"))

    candidates = robots["sitemaps"] or [base + p for p in ("/sitemap_news.xml", "/news-sitemap.xml",
                                                           "/sitemap-news.xml", "/sitemap.xml")]
    candidates.sort(key=lambda u: "news" not in u.lower())
    urls, fetched = [], []
    for sm_url in candidates[:6]:
        sr = http.get(sm_url, "bot")
        if not sr.ok:
            sr = http.get(sm_url, "browser")
        fetched.append({"url": sm_url, "status": sr.status})
        if not sr.ok:
            continue
        parsed = lire_sitemap(sr.body)
        if parsed.get("kind") == "index":
            kids = parsed["children"]
            kids.sort(key=lambda c: ("news" not in c["loc"].lower(),
                                     -(c["lastmod"].timestamp() if c["lastmod"] else 0)))
            for kid in kids[:3]:
                kr = http.get(kid["loc"], "bot")
                fetched.append({"url": kid["loc"], "status": kr.status})
                if kr.ok:
                    p2 = lire_sitemap(kr.body)
                    urls += p2.get("urls", [])
        elif parsed.get("kind") == "urlset":
            urls += parsed["urls"]
        if any(u["news"] for u in urls):
            break
    res["sitemaps_fetched"] = fetched
    recent = [u for u in urls if u["date"] and u["date"] > MAINTENANT - timedelta(hours=24)]
    res["urls_total"] = len(urls)
    res["news_sitemap"] = any(u["news"] for u in urls)
    res["urls_last_24h"] = len(recent)
    for rub in RUBRIQUES:
        res[f"urls_24h_{rub}"] = sum(any(f"/{k}" in u["loc"].lower() for k in MOTS_CLES_RUBRIQUES[rub][:4]) for u in recent)
    res["sample_links"] = [u["loc"] for u in sorted(recent, key=lambda u: u["date"], reverse=True)[:10]]
    return res


# --------------------------------------------------------------------------
# 3. Pages web (listing + article)
# --------------------------------------------------------------------------
def liens_articles(html: str, base: str, domain: str) -> list[str]:
    links = []
    for href in re.findall(r"<a\b[^>]*href=[\"']([^\"'#]+)", html, re.I):
        u = urljoin(base, unescape(href))
        p = urlparse(u)
        if domain not in p.netloc:
            continue
        path = p.path
        if len(path) > 35 and (re.search(r"\d{4,}", path) or path.endswith(".html") or path.count("-") >= 4):
            links.append(u.split("?")[0])
    return list(dict.fromkeys(links))


def extraire_jsonld(html: str) -> list[dict]:
    out = []
    for block in re.findall(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", html, re.I | re.S):
        try:
            data = json.loads(block.strip())
        except json.JSONDecodeError:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            d = stack.pop()
            if isinstance(d, list):
                stack += d
            elif isinstance(d, dict):
                if "@graph" in d:
                    stack += d["@graph"] if isinstance(d["@graph"], list) else [d["@graph"]]
                out.append(d)
    return out


MARQUEURS_CMP = {"Didomi": "didomi", "Sourcepoint": "sourcepoint", "OneTrust": "onetrust",
               "Sirdata": "sirdata", "Axeptio": "axeptio", "Quantcast": "quantcast", "TCF __tcfapi": "__tcfapi"}
MARQUEURS_PAYWALL = ("paywall", "réservé aux abonnés", "reserve aux abonnes", "article réservé",
                   "contenu réservé", "article-premium", "premium-content", "abonnez-vous pour lire",
                   "pour lire la suite", "il vous reste")
MOTIFS_MUR = (r"accepter\s+ou\s+s.abonner", r"refuser\s+et\s+s.abonner", r"s.abonner\s+pour\s+refuser",
                 r"sans\s+publicit[ée].{0,60}abonn", r"pay.or.ok")
MARQUEURS_SPA = ("__NEXT_DATA__", "id=\"__nuxt\"", "window.__INITIAL_STATE__", "window.__APOLLO_STATE__",
               "id=\"root\"></div>", "id=\"app\"></div>", "Fusion.globalContent")


def analyse_article(http: ClientHttp, url: str, modes: list[str], rp, respect_robots: bool) -> dict:
    res = {"url": url}
    if respect_robots and rp is not None and not rp.can_fetch(http.bot_ua, url):
        res["skipped"] = "interdit par robots.txt pour notre UA"
        return res
    best = None
    for mode in modes:
        r = http.get(url, mode)
        prot = detecter_protection(r)
        res[f"status_{mode}"] = r.status
        res[f"protection_{mode}"] = prot
        if r.ok and not prot["blocked"] and best is None:
            best, res["ua_ok"] = r, mode
    if best is None:
        res["fetched"] = False
        return res
    html = best.text
    low = html.lower()
    res["fetched"] = True
    res["html_kb"] = round(len(best.body) / 1024)
    res["tdm_header"] = best.headers.get("tdm-reservation")

    # JSON-LD
    lds = extraire_jsonld(html)
    arts = [d for d in lds if any(t in str(d.get("@type", "")) for t in ("Article", "NewsArticle", "Reportage"))]
    a = arts[0] if arts else {}
    free = a.get("isAccessibleForFree")
    if isinstance(free, str):
        free = free.strip().lower() not in ("false", "0", "no")
    res["jsonld_article"] = bool(a)
    res["jsonld_isAccessibleForFree"] = free
    res["jsonld_body_len"] = len(a.get("articleBody", "") or "")
    res["jsonld_datePublished"] = bool(a.get("datePublished"))

    # Texte extrait
    if trafilatura is not None:
        txt = trafilatura.extract(html) or ""
    else:
        clean = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html)
        txt = " ".join(sans_balises(p) for p in re.findall(r"(?is)<p\b[^>]*>(.*?)</p>", clean)
                       if len(sans_balises(p)) > 40)
    res["text_len"] = len(txt)

    # Paywall / consent / JS
    res["paywall_markers"] = [m for m in MARQUEURS_PAYWALL if m in low]
    res["premium"] = (free is False) or (bool(res["paywall_markers"]) and res["text_len"] < 1500)
    res["cmp"] = [n for n, m in MARQUEURS_CMP.items() if m.lower() in low]
    res["consent_wall_hint"] = any(re.search(p, low) for p in MOTIFS_MUR)
    spa = [m for m in MARQUEURS_SPA if m in html]
    res["spa_markers"] = spa
    if res["text_len"] < 600 and res["jsonld_body_len"] < 600 and not res["premium"]:
        res["js_rendering"] = "requis (probable)" if spa else "texte introuvable (structure à vérifier)"
    elif spa:
        res["js_rendering"] = "partiel (SSR + hydratation)"
    else:
        res["js_rendering"] = "non (HTML serveur)"
    return res


# --------------------------------------------------------------------------
# 4. Google News
# --------------------------------------------------------------------------
def tester_google_news(http: ClientHttp, media: dict) -> dict:
    q = f"site:{media['gnews']} when:1d"
    url = f"https://news.google.com/rss/search?q={quote(q)}&hl=fr&gl=FR&ceid=FR:fr"
    r = http.get(url, "browser")
    res = {"query": q, "status": r.status, "error": r.error}
    if not r.ok:
        return res
    items = lire_flux(r.body) or []
    res["items_24h"] = len(items)   # Google plafonne à ~100 résultats
    res["capped"] = len(items) >= 100
    m = mesures_flux(items) if items else {}
    res["newest"] = m.get("newest")
    res["age_newest_hours"] = m.get("age_newest_hours")
    if items:
        link = items[0]["link"]
        res["sample_link"] = link
        res["links_are_google_redirects"] = "news.google.com" in link
        rr = http.get(link, "browser")
        res["redirect_resolved_to_publisher"] = media["gnews"].split(".")[-2] in urlparse(rr.final_url).netloc
    return res


# --------------------------------------------------------------------------
# Orchestration par média + notes
# --------------------------------------------------------------------------
def noter_media(m: dict) -> dict:
    feeds = [m["rss"][r] for r in RUBRIQUES if r in m["rss"]]
    valid = [f for f in feeds if f.get("valid")]
    dedicated = [f for f in valid if not f.get("general_feed")]
    n1 = {}
    n1["dispo"] = 0 if len(dedicated) >= 2 or (len(dedicated) == 1 and len(feeds) == 1) else (1 if valid else 2)
    n1["acces"] = int(any(f.get("ua_used") == "browser" or (f.get("protection") or {}).get("advanced_bot_mgmt")
                          for f in valid)) if valid else int(any((f.get("protection") or {}).get("blocked") for f in feeds))
    n1["volume"] = int(any(f.get("loss_risk_60min") in ("Élevé", "Moyen") or f.get("general_feed") for f in valid)
                       or not valid)
    n1["richesse"] = int(not valid or all(f.get("avg_summary_len", 0) < 40 for f in valid))

    arts = [a for a in m.get("articles", []) if a.get("fetched")]
    n2 = {}
    if m.get("articles") is None:
        n2 = None
    else:
        prem = [a for a in arts if a.get("premium")]
        markers = any(a.get("paywall_markers") for a in arts)
        if not arts:
            n2["paywall"] = None
        elif len(prem) == len(arts):
            n2["paywall"] = 3
        elif prem:
            n2["paywall"] = 2
        else:
            n2["paywall"] = 1 if markers else 0
        all_art = m.get("articles", [])
        blocked = [a for a in all_art if not a.get("fetched") and not a.get("skipped")]
        prots = [a.get(f"protection_{mo}", {}) for a in all_art for mo in ("bot", "browser")]
        # Les signaux vus ailleurs sur le site (flux, pages rubriques) comptent aussi
        prots += [(f.get("protection") or {}) for f in feeds]
        prots += [(p.get("protection") or {}) for p in m.get("pages", {}).values()]
        if blocked or any(p.get("advanced_bot_mgmt") for p in prots):
            n2["antibot"] = 2
        elif any(p.get("vendors") for p in prots) or any(a.get("ua_ok") == "browser" for a in arts):
            n2["antibot"] = 1
        else:
            n2["antibot"] = 0
        js = [a.get("js_rendering", "") for a in arts]
        n2["js"] = 2 if any(j.startswith("requis") for j in js) else (1 if any(j.startswith("partiel") for j in js) else 0)
        n2["consent"] = int(any(a.get("consent_wall_hint") for a in arts))
    out = {"N1": n1, "score_N1": sum(n1.values())}
    if n2 is not None:
        out["N2"] = n2
        out["score_N1_N2"] = out["score_N1"] + sum(v for v in n2.values() if v is not None)
    return out


def niveau(v, thresholds):
    lo, hi = thresholds
    return "Faible" if v < lo else ("Moyen" if v < hi else "Élevé")


def analyser_media(http: ClientHttp, media: dict, args) -> dict:
    out = {"name": media["name"], "domain": media["domain"], "group": media["group"]}
    t0 = time.monotonic()
    respect = not args.ignore_robots
    robots_status, robots_text, rp = telecharger_robots(http, media["domain"])

    # Pages rubriques + home (servent aussi à l'auto-découverte des flux)
    page_html, out["pages"] = {}, {}
    home = base_site(media["domain"]) + "/"
    for key, url in [("_home", home)] + [(r, media["pages"].get(r)) for r in RUBRIQUES]:
        if not url:
            continue
        if respect and rp is not None and not rp.can_fetch(http.bot_ua, url):
            if key != "_home":
                out["pages"][key] = {"url": url, "skipped": "interdit par robots.txt"}
            continue
        r = http.get(url, "bot")
        if not r.ok:
            r2 = http.get(url, "browser")
            ua_ok = "browser" if r2.ok else None
            r = r2 if r2.ok else r
        else:
            ua_ok = "bot"
        page_html[key] = (r.text if r.ok else "", r.final_url or url)
        if key != "_home":
            links = liens_articles(r.text, r.final_url or url, media["domain"].split(".")[-2]) if r.ok else []
            out["pages"][key] = {"url": url, "status": r.status, "ua_ok": ua_ok,
                                 "protection": detecter_protection(r), "article_links": len(links),
                                 "sample_links": links[:10]}

    # 1. RSS
    out["rss"] = {rub: trouver_flux(http, media, rub, page_html) for rub in RUBRIQUES
                  if media["rss"].get(rub) or media["pages"].get(rub)}

    # 2. Sitemap
    if not args.no_sitemap:
        out["sitemap"] = tester_sitemap(http, media, robots_status, robots_text)
    else:
        out["sitemap"] = {"robots_status": robots_status, **lire_robots(robots_text)}

    # 4. Google News
    if not args.no_gnews:
        out["gnews"] = tester_google_news(http, media)

    # 3. Pages article (niveau 2)
    if not args.no_article:
        # Échantillon alterné politique / culture : RSS d'abord, puis sitemap, puis pages listing
        sources = [(out["rss"].get(r) or {}).get("sample_links", [])[:3] for r in RUBRIQUES]
        sources.append((out.get("sitemap") or {}).get("sample_links", [])[:3])
        sources += [(out["pages"].get(r) or {}).get("sample_links", [])[:3] for r in RUBRIQUES]
        pool = []
        for i in range(3):
            pool += [s[i] for s in sources[:2] if len(s) > i]
        for s in sources[2:]:
            pool += s
        pool = [u for u in dict.fromkeys(pool) if media["domain"].split(".")[-2] in urlparse(u).netloc]
        modes = ["bot", "browser"] if args.ua_mode == "both" else [args.ua_mode]
        out["articles"] = [analyse_article(http, u, modes, rp, respect)
                           for u in pool[:args.articles]]

    out.update(noter_media(out))
    out["duration_s"] = round(time.monotonic() - t0, 1)
    return out


# --------------------------------------------------------------------------
# Sorties
# --------------------------------------------------------------------------
def vers_ligne(m: dict) -> dict:
    rp, rc = m["rss"].get("politique") or {}, m["rss"].get("culture") or {}
    sm, gn = m.get("sitemap") or {}, m.get("gnews") or {}
    arts = m.get("articles") or []
    fetched = [a for a in arts if a.get("fetched")]
    vendors = sorted({v for a in arts for mo in ("bot", "browser") for v in a.get(f"protection_{mo}", {}).get("vendors", [])}
                     | {v for f in (rp, rc) for v in (f.get("protection") or {}).get("vendors", [])})
    n1, n2 = m.get("N1", {}), m.get("N2") or {}
    return {
        "Média": m["name"], "Domaine": m["domain"],
        "Score N1 /5": m.get("score_N1"),
        "Niveau N1": niveau(m["score_N1"], (2, 4)) if m.get("score_N1") is not None else "ERREUR",
        "Score N1+N2 /13": m.get("score_N1_N2", ""),
        "Niveau N1+N2": niveau(m["score_N1_N2"], (4, 8)) if "score_N1_N2" in m else "",
        "RSS politique OK": rp.get("valid", False), "RSS politique URL": rp.get("url", ""),
        "RSS politique source": rp.get("source", ""), "RSS politique général": rp.get("general_feed", ""),
        "RSS politique items": rp.get("items", ""), "RSS politique couverture (h)": rp.get("span_hours", ""),
        "RSS politique risque 60 min": rp.get("loss_risk_60min", ""),
        "RSS culture OK": rc.get("valid", False), "RSS culture URL": rc.get("url", ""),
        "RSS culture items": rc.get("items", ""), "RSS culture couverture (h)": rc.get("span_hours", ""),
        "RSS culture risque 60 min": rc.get("loss_risk_60min", ""),
        "RSS chapô moyen (car.)": rp.get("avg_summary_len", rc.get("avg_summary_len", "")),
        "RSS texte intégral": rp.get("full_content_in_feed", rc.get("full_content_in_feed", "")),
        "RSS ETag/304": rp.get("conditional_get_304", ""),
        "Sitemap news": sm.get("news_sitemap", ""), "Sitemap URLs 24h": sm.get("urls_last_24h", ""),
        "Sitemap 24h politique": sm.get("urls_24h_politique", ""), "Sitemap 24h culture": sm.get("urls_24h_culture", ""),
        "Bots IA bloqués (robots.txt)": ", ".join(sm.get("ai_bots_blocked", [])),
        "TDMRep": sm.get("tdmrep_json", ""),
        "Page politique statut": (m["pages"].get("politique") or {}).get("status", ""),
        "Page politique liens articles": (m["pages"].get("politique") or {}).get("article_links", ""),
        "Google News items 24h": gn.get("items_24h", ""), "Google News liens redirigés": gn.get("links_are_google_redirects", ""),
        "Articles testés": len(arts), "Articles récupérés": len(fetched),
        "Articles abonnés": sum(bool(a.get("premium")) for a in fetched),
        "Anti-bot détecté": ", ".join(vendors),
        "Statut article UA bot": ", ".join(str(a.get("status_bot", "")) for a in arts),
        "Statut article UA navigateur": ", ".join(str(a.get("status_browser", "")) for a in arts),
        "JSON-LD article": any(a.get("jsonld_article") for a in fetched) if fetched else "",
        "Texte extrait moyen (car.)": round(sum(a.get("text_len", 0) for a in fetched) / len(fetched)) if fetched else "",
        "Rendu JS": "; ".join(sorted({a.get("js_rendering", "") for a in fetched})),
        "CMP": ", ".join(sorted({c for a in fetched for c in a.get("cmp", [])})),
        "Consent wall (indice)": any(a.get("consent_wall_hint") for a in fetched) if fetched else "",
        "N1 dispo": n1.get("dispo"), "N1 accès": n1.get("acces"), "N1 volume": n1.get("volume"),
        "N1 richesse": n1.get("richesse"),
        "N2 paywall": n2.get("paywall", ""), "N2 anti-bot": n2.get("antibot", ""),
        "N2 JS": n2.get("js", ""), "N2 consent": n2.get("consent", ""),
        "Durée (s)": m.get("duration_s"),
        "Erreur": m.get("error", ""),
    }


def ecrire_sorties(results: list[dict], outdir: Path) -> None:
    outdir.mkdir(parents=True, exist_ok=True)
    rows = [vers_ligne(m) for m in results]
    if not rows:
        return
    with open(outdir / "resultats.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), delimiter=";")
        w.writeheader()
        w.writerows(rows)
    with open(outdir / "resultats.json", "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2, default=str)

    def b(v):
        return "✅" if v is True else ("❌" if v is False else ("" if v in (None, "") else str(v)))

    lines = [f"# Test d'accès médias – {MAINTENANT.astimezone().strftime('%d/%m/%Y %H:%M')}", "",
             "| Média | N1 /5 | N1+N2 /13 | RSS pol. | RSS cult. | Couv. RSS (h) | Sitemap 24h | GNews 24h | Articles OK | Abonnés | Anti-bot | Rendu JS |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append("| " + " | ".join([
            r["Média"], f"{r['Score N1 /5']} ({r['Niveau N1']})",
            f"{r['Score N1+N2 /13']} ({r['Niveau N1+N2']})" if r["Score N1+N2 /13"] != "" else "—",
            b(r["RSS politique OK"]), b(r["RSS culture OK"]),
            str(r["RSS politique couverture (h)"] or r["RSS culture couverture (h)"]),
            str(r["Sitemap URLs 24h"]), str(r["Google News items 24h"]),
            f"{r['Articles récupérés']}/{r['Articles testés']}", str(r["Articles abonnés"]),
            r["Anti-bot détecté"] or "—", r["Rendu JS"] or "—"]) + " |")
    lines += ["", "Notes proposées automatiquement à partir des tests, selon le barème N1/N2 du tableau.",
              "Paywall estimé sur un petit échantillon d'articles : à confirmer sur un volume plus large.",
              "Google News : liens de redirection news.google.com, à décoder pour obtenir l'URL éditeur."]
    (outdir / "rapport.md").write_text("\n".join(lines), encoding="utf-8")


# --------------------------------------------------------------------------
def main() -> None:
    """Ligne de commande : options dans --help, usage dans l'en-tête du module."""
    ap = argparse.ArgumentParser(description="Teste RSS / sitemap / page web / Google News pour des médias FR.")
    ap.add_argument("--only", help="Noms de médias séparés par des virgules")
    ap.add_argument("--config", help="Fichier JSON de médias (même structure que MEDIAS)")
    ap.add_argument("--out", default=f"resultats_{MAINTENANT.strftime('%Y%m%d_%H%M')}")
    ap.add_argument("--workers", type=int, default=4, help="Médias testés en parallèle (défaut 4)")
    ap.add_argument("--delay", type=float, default=1.0, help="Pause entre 2 requêtes d'un même média (s)")
    ap.add_argument("--timeout", type=float, default=20.0)
    ap.add_argument("--articles", type=int, default=3, help="Articles échantillonnés par média (défaut 3)")
    ap.add_argument("--ua-mode", choices=["bot", "browser", "both"], default="both",
                    help="User-Agent pour les pages article (défaut : les deux, pour mesurer le filtrage)")
    ap.add_argument("--bot-ua", default=UA_ROBOT_DEFAUT, help="User-Agent déclaré du robot")
    ap.add_argument("--ignore-robots", action="store_true", help="Ne pas respecter robots.txt pour les articles")
    ap.add_argument("--no-article", action="store_true", help="Niveau 1 seulement (pas de page article)")
    ap.add_argument("--no-sitemap", action="store_true")
    ap.add_argument("--no-gnews", action="store_true")
    args = ap.parse_args()

    medias = MEDIAS
    if args.config:
        # Format : [{"name": "...", "domain": "...", "rss": {"politique": [...], "culture": [...]},
        #            "pages": {"politique": "...", "culture": "..."}}, ...]  (rss/pages optionnels)
        medias = [declarer_media(**d) for d in json.loads(Path(args.config).read_text(encoding="utf-8"))]
    if args.only:
        wanted = {w.strip().lower() for w in args.only.split(",")}
        medias = [m for m in medias if m["name"].lower() in wanted or m["domain"] in wanted]
        if not medias:
            sys.exit("Aucun média ne correspond à --only")

    print(f"{len(medias)} média(s) | feedparser={'oui' if feedparser else 'non'} "
          f"| trafilatura={'oui' if trafilatura else 'non'} | sortie : {args.out}\n")
    http = ClientHttp(args.bot_ua, args.timeout, args.delay)
    results = []
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(analyser_media, http, m, args): m for m in medias}
        for fut in as_completed(futs):
            m = futs[fut]
            try:
                res = fut.result()
            except Exception as e:  # noqa: BLE001 (un média en erreur ne bloque pas les autres)
                res = {"name": m["name"], "domain": m["domain"], "group": m["group"], "error": repr(e),
                       "rss": {}, "pages": {}, "N1": {}, "score_N1": None}
            results.append(res)
            n12 = res.get("score_N1_N2", "—")
            print(f"  {res['name']:<30} N1={res.get('score_N1')}/5  N1+N2={n12}/13  "
                  f"({res.get('duration_s', '?')} s){'  ERREUR ' + res['error'] if res.get('error') else ''}")
    order = {m["name"]: i for i, m in enumerate(medias)}
    results.sort(key=lambda r: order.get(r["name"], 999))
    ecrire_sorties(results, Path(args.out))
    print(f"\nRésultats : {args.out}/resultats.csv, resultats.json, rapport.md")


if __name__ == "__main__":
    main()
