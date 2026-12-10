"""
sonder_portail.py — repérer où une commune publie ses actes (BROUILLON)
=====================================================================
Lit une page (accueil de la commune ou page « publication des actes ») et
affiche :
  - les liens dont l'adresse ou le texte évoque des actes (arrêté, acte,
    délibération, décision, recueil, publication) ;
  - les cadres (iframe) : une page « publication des actes » intègre
    souvent la plateforme de publication (ex. publication-actes.fr) ;
  - les scripts : une application JavaScript cache une API qu'on retrouve
    en lisant ses fichiers (variables d'environnement, adresses d'appel).

Brouillon d'exploration : lecture par expressions régulières, sans test.

Usage :
    uv run python src/exploration/brouillons/sonder_portail.py URL [URL...]
"""

import html
import re
import sys
import time
import urllib.request

AGENT = "lab-dfg-deliberations/0.1 (exploration open data)"
MOTIF_ACTES = re.compile(r"arr[eê]t[eé]|actes?\b|d[ée]lib|d[ée]cision|recueil|publication|raa\b", re.I)


def lire(url):
    """Page décodée (UTF-8, à défaut Windows-1252) et adresse finale après redirections."""
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=60) as r:
        octets = r.read()
        finale = r.geturl()
    try:
        return octets.decode("utf-8"), finale
    except UnicodeDecodeError:
        return octets.decode("cp1252", errors="replace"), finale


def sonder(url):
    page, finale = lire(url)
    print(f"==== {finale} ({len(page)} caractères)")
    vus = set()
    for href, texte in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', page, re.S | re.I):
        texte = re.sub(r"<[^>]+>|\s+", " ", html.unescape(texte)).strip()
        if MOTIF_ACTES.search(href + " " + texte) and href not in vus:
            vus.add(href)
            print(f"  lien    {href[:120]}  |  {texte[:60]}")
    for cadre in re.findall(r"<iframe[^>]*\bsrc=\"([^\"]+)\"", page, re.I):
        print(f"  cadre   {cadre}")
    for script in re.findall(r"<script[^>]*\bsrc=\"([^\"]+)\"", page, re.I):
        print(f"  script  {script}")


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    for n, url in enumerate(sys.argv[1:]):
        if n:
            time.sleep(1)
        try:
            sonder(url)
        except Exception as e:  # noqa: BLE001 (brouillon : on signale et on passe à la suivante)
            print(f"==== {url} : ÉCHEC {e}")


if __name__ == "__main__":
    main()
