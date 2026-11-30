# -*- coding: utf-8 -*-
"""Outils de base de la collecte : dates, traces, téléchargement HTTP
(avec reprises et diagnostic des erreurs), nettoyage du texte, URL
d'article (extensions exclues, URL nettoyée)."""

import html
import http.client
import re
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from datetime import timezone
from email.utils import parsedate_to_datetime

from commun import urls as URLS
from commun import journal as JOURNAL
from collecte.parametres import CONFIG, UA


class ErreurFlux(Exception):
    """Erreur de flux avec diagnostic de cause racine."""
    def __init__(self, diagnostic, cause, type_erreur="autre",
                 code_http=None):
        super().__init__(diagnostic)
        self.diagnostic = diagnostic
        self.cause = cause
        self.type_erreur = type_erreur
        self.code_http = code_http


def maintenant():
    return datetime.now(timezone.utc)


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def date_sql(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def diagnostiquer(e):
    """Classe une exception réseau en cause racine compréhensible."""
    if isinstance(e, urllib.error.HTTPError):
        code = e.code
        causes = {
            301: "redirection permanente (suivre la nouvelle URL)",
            302: "redirection temporaire (suivre la nouvelle URL)",
            400: "requête rejetée par le serveur (URL mal formée ?)",
            401: "authentification requise",
            403: ("accès refusé (anti-bot / IP bloquée / "
                  "headers manquants)"),
            404: "ressource inexistante à cette adresse (page ou flux)",
            405: "méthode refusée (anti-bot / flux protégé)",
            429: ("trop de requêtes (rate-limit : augmenter "
                  "intervalle_minutes)"),
            500: "erreur interne du serveur",
            503: "service indisponible (réessayer plus tard)",
        }
        racine = causes.get(code, "erreur HTTP inattendue")
        return f"HTTP {code} - {racine}", "http", code
    if isinstance(e, urllib.error.URLError):
        raison = e.reason
        if isinstance(raison, socket.gaierror):
            return ("DNS : domaine introuvable (getaddrinfo failed) - "
                    "vérifiez l'URL, la connexion internet ou changez "
                    "de DNS (ex. 8.8.8.8 / 1.1.1.1)"), "dns", None
        if isinstance(raison, (socket.timeout, TimeoutError)):
            return (f"délai dépassé ({CONFIG['timeout_http']} s) - "
                    "serveur lent ou réseau saturé"), "timeout", None
        if isinstance(raison, ConnectionRefusedError):
            return "connexion refusée par le serveur", "refus", None
        if isinstance(raison, ConnectionResetError):
            return ("connexion fermée par l'hôte distant (WinError "
                    "10054) - coupure réseau temporaire, VPN/pare-feu, "
                    "ou serveur qui coupe les robots : le retry "
                    "devrait suffire"), "reset", None
        if isinstance(raison, ssl.SSLError):
            msg = str(raison)
            if "UNEXPECTED_EOF" in msg or "EOF occurred" in msg:
                return ("TLS : connexion interrompue pendant la "
                        "négociation (EOF) - coupure réseau "
                        "transitoire, pare-feu/VPN, ou anti-bot au "
                        "niveau TLS ; pas un problème de certificat : "
                        "réessayez"), "tls", None
            if ("CERTIFICATE_VERIFY_FAILED" in msg
                    or "certificate" in msg.lower()):
                return (f"certificat SSL invalide/expiré/non reconnu : "
                        f"{raison} (horloge système, antivirus MITM ou "
                        f"certificat du site)"), "ssl", None
            if "WRONG_VERSION_NUMBER" in msg:
                return ("TLS : version de protocole refusée (proxy ou "
                        "pare-feu qui intercepte la connexion)",
                        "tls", None)
            return f"erreur TLS : {raison}", "tls", None
        return f"erreur réseau : {raison}", "reseau", None
    # erreurs http.client levées DIRECTEMENT (non wrappées
    # dans URLError) : pendant la lecture du corps surtout
    if isinstance(e, http.client.IncompleteRead):
        return ("réponse incomplète : la connexion a été coupée en "
                "plein transfert (réseau instable ou serveur/anti-bot "
                "qui limite) : le retry devrait suffire",
                "incomplet", None)
    if isinstance(e, (socket.timeout, TimeoutError)):
        return (f"délai dépassé ({CONFIG['timeout_http']} s) - "
                "serveur lent ou réseau saturé"), "timeout", None
    if isinstance(e, (ConnectionResetError, ConnectionAbortedError)):
        # RemoteDisconnected hérite de ConnectionResetError
        return ("connexion fermée par l'hôte distant (Remote end "
                "closed connection sans réponse) - coupure réseau "
                "temporaire, VPN/pare-feu, ou serveur qui coupe les "
                "robots : le retry devrait suffire"), "reset", None
    return f"erreur inattendue : {e}", "autre", None


def ouvrir_url(url, entetes=None):
    """Ouvre une URL avec retries et RETOURNE la réponse http
    (corps NON lu) : rep.geturl donne l'URL finale après
    redirections ; le corps sera lu par l'appelant, décodage gzip à
    sa charge. Lève ErreurFlux."""
    essais = max(1, CONFIG["retries"])
    derniere = None
    for i in range(essais):
        try:
            req = urllib.request.Request(
                url, headers=entetes or {"User-Agent": UA})
            return urllib.request.urlopen(
                req, timeout=CONFIG["timeout_http"])
        except ValueError as e:
            raise ErreurFlux(f"URL invalide (espaces ou caractères de "
                             f"contrôle ?) : {e}", e, "url", None)
        except Exception as e:
            derniere = e
            racine, _, _ = diagnostiquer(e)
            if (isinstance(e, urllib.error.HTTPError)
                    and e.code in (401, 403, 404, 405)):
                break
            if i < essais - 1:
                log(f"    retry {i + 1}/{essais - 1} dans "
                      f"{CONFIG['delai_retry_s']} s ({racine}) "
                      f"-> {url}", file=sys.stderr)
                time.sleep(CONFIG["delai_retry_s"])
    racine, type_, code = diagnostiquer(derniere)
    raise ErreurFlux(racine, derniere, type_, code)


def telecharger(url, entetes=None):
    """Télécharge le corps d'une URL (gzip décodé). Les erreurs
    pendant la LECTURE du corps (IncompleteRead, coupure réseau,
    timeout) sont retentées puis converties en ErreurFlux : non
    rattrapées, elles traverseraient le thread de lecture et
    annuleraient le passage entier."""
    essais = max(1, CONFIG["retries"])
    derniere = None
    for i in range(essais):
        if i:
            log(f"    relecture {i}/{essais - 1} dans "
                  f"{CONFIG['delai_retry_s']} s (corps incomplet) "
                  f"-> {url}", file=sys.stderr)
            time.sleep(CONFIG["delai_retry_s"])
        try:
            with ouvrir_url(url, entetes) as rep:
                donnees = rep.read()
                if rep.headers.get("Content-Encoding") == "gzip":
                    import gzip as _gzip
                    donnees = _gzip.decompress(donnees)
                return donnees
        except ErreurFlux:
            raise   # déjà diagnostiquée (connexion/HTTP) par ouvrir_url
        except Exception as e:
            derniere = e
    racine, type_, code = diagnostiquer(derniere)
    raise ErreurFlux(f"{racine} (pendant la lecture du corps)",
                     derniere, type_, code)


_SANS_BALISES = re.compile(r"<[^>]+>")
_WSP = re.compile(r"\s+")


def texte_propre(txt):
    if not txt:
        return ""
    txt = html.unescape(txt)
    txt = _SANS_BALISES.sub(" ", txt)
    return _WSP.sub(" ", txt).strip()


def parser_date(valeur):
    """RSS pubDate ou Atom published/updated -> datetime UTC (ou None)."""
    if not valeur:
        return None
    valeur = valeur.strip()
    try:
        return parsedate_to_datetime(valeur).astimezone(timezone.utc)
    except (TypeError, ValueError):
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ",
                "%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(valeur, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except ValueError:
            continue
    return None


HEADERS_PAGE = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/124.0 Safari/537.36"),
    "Accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,"
               "*/*;q=0.8"),
    "Accept-Language": "fr-FR,fr;q=0.9",
}


def media_normalise(nom):
    """« Télérama (culture) » -> « Télérama »."""
    return re.sub(r"\s*\([^)]*\)\s*$", "", (nom or "").strip())


def normaliser_url_article(u):
    """URL nettoyée, clé de dédoublonnage et de liaison (colonne
    url_norm). Règles uniques du projet : voir
    commun/urls.py (paramètres de suivi, AMP, www/m., schéma,
    slash final, fragment)."""
    return URLS.normaliser_url(u)


_EXT_NON_ARTICLE = frozenset((".jpg", ".jpeg", ".png", ".gif", ".webp",
                             ".bmp", ".svg", ".avif", ".tif", ".tiff",
                             ".ico", ".mp3", ".mp4", ".webm", ".mov",
                             ".pdf"))


def est_url_article(url):
    """True si l'URL peut être celle d'un article. Décision par
    extension du chemin (insensible à la casse) : suffisant pour
    les CDN d'images ; pas d' extension = considérée article."""
    u = (url or "").strip().lower()
    if not u.startswith("http"):
        return True          # pas une URL : le reste du pipeline décide
    chemin = urllib.parse.urlsplit(u).path
    fin = chemin[chemin.rfind("/"):]
    return not any(fin.endswith(ext) for ext in _EXT_NON_ARTICLE)
