"""
megalis_lister_actes.py — actes publiés sur publication-actes.fr (BROUILLON)
===========================================================================
Source : API « marque blanche » des actes de la plateforme
publication-actes.fr (Mégalis Bretagne et plateformes partenaires). Les
communes l'intègrent dans un cadre (iframe) de leur page « publication des
actes », ex. https://publication-actes.fr/?siren=211802798 (Vierzon).

L'adresse de l'API se lit dans https://publication-actes.fr/env.js
(backend_url) ; son schéma est décrit par .../swagger.json :
  GET /search  query, siren, date_debut, date_fin,
               date_de_publication_debut, date_de_publication_fin,
               classifications, types_actes, lignes, page_suivante
  GET /get     id, hash
Réponse de /search : {"nb_resultats", "page_suivante", "resultats": [...]}.
Un résultat : id, hash, siren, type (1 = délibération, 2 = acte
réglementaire, d'après les données observées), typologie (99_DE, 99_AT),
classification_code et _libelle (nomenclature ACTES), objet, date_acte,
date_de_publication, url (PDF).

Pièges constatés le 09/12/2026 :
  - dates au format AAAA-MM-JJTHH:MM:SSZ ; une date seule (AAAA-MM-JJ)
    provoque une erreur HTTP 500 ;
  - « query » cherche aussi dans le texte des PDF (OCR côté plateforme),
    avec un OU entre les mots : « Grand Angle » trouve « angle » seul ;
  - pagination : renvoyer « page_suivante » tant qu'elle est fournie ;
  - « nb_resultats » compte aussi les annexes : 150 annoncés pour 96 actes
    et 54 annexes (Vierzon, 15/08 au 30/11/2026).

Brouillon d'exploration : sans test, sans état entre deux passages.

Usage, depuis lab/28-deliberations-municipales/ :
    uv run python src/exploration/brouillons/megalis_lister_actes.py --siren 211802798 --debut 2026-08-15 --fin 2026-11-30
    uv run python src/exploration/brouillons/megalis_lister_actes.py --siren 211802798 --mot spectacle
Sortie : outputs/exploration/megalis_<siren>_<debut>_<fin>_<mot>.csv
"""

import argparse
import csv
import json
import os
import re
import time
import urllib.parse
import urllib.request

DOSSIER_TRAVAIL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
API = "https://data-api.publication-actes.fr/mq_apis/actes/v1/search"
AGENT = "lab-dfg-deliberations/0.1 (exploration open data)"
COLONNES = ["date_acte", "date_de_publication", "type", "typologie", "classification_code",
            "classification_libelle", "objet", "id", "hash", "url"]


def rechercher(filtres, max_pages):
    """Tous les résultats d'une recherche, page après page."""
    resultats, suivante, total = [], None, None
    for _ in range(max_pages):
        params = {**filtres, "lignes": 100}
        if suivante:
            params["page_suivante"] = suivante
        requete = urllib.request.Request(API + "?" + urllib.parse.urlencode(params), headers={"User-Agent": AGENT})
        with urllib.request.urlopen(requete, timeout=60) as r:
            d = json.load(r)
        total = d.get("nb_resultats")
        resultats += d.get("resultats") or []
        suivante = d.get("page_suivante")
        print(f"{len(resultats)} / {total}", flush=True)
        if not d.get("resultats") or not suivante or len(resultats) >= (total or 0):
            break
        time.sleep(1)
    return total, resultats


def main():
    p = argparse.ArgumentParser(description="Actes d'une collectivité sur publication-actes.fr (brouillon).")
    p.add_argument("--siren", required=True, help="SIREN de la collectivité (Vierzon : 211802798)")
    p.add_argument("--debut", default="", help="date de l'acte, à partir de (AAAA-MM-JJ)")
    p.add_argument("--fin", default="", help="date de l'acte, jusqu'à (AAAA-MM-JJ)")
    p.add_argument("--mot", default="", help="recherche plein texte (OU entre les mots)")
    p.add_argument("--types", default="", help="filtre types_actes, valeurs à vérifier (ex. 2)")
    p.add_argument("--max-pages", type=int, default=50, help="garde-fou (défaut 50 pages de 100)")
    args = p.parse_args()

    filtres = {"siren": args.siren}
    if args.debut:
        filtres["date_debut"] = f"{args.debut}T00:00:00Z"
    if args.fin:
        filtres["date_fin"] = f"{args.fin}T23:59:59Z"
    if args.mot:
        filtres["query"] = args.mot
    if args.types:
        filtres["types_actes"] = args.types
    total, resultats = rechercher(filtres, args.max_pages)

    natures = {}
    for x in resultats:
        cle = f"{x.get('type')} {x.get('typologie')}"
        natures[cle] = natures.get(cle, 0) + 1
    print(f"{total} actes annoncés, {len(resultats)} lus ; type et typologie : {natures}")

    sortie = os.path.join(DOSSIER_TRAVAIL, "outputs", "exploration")
    os.makedirs(sortie, exist_ok=True)
    suffixe = "_".join(re.sub(r"\W+", "-", v) for v in (args.siren, args.debut or "debut", args.fin or "fin", args.mot or "tout"))
    chemin = os.path.join(sortie, f"megalis_{suffixe}.csv")
    with open(chemin, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(COLONNES)
        for x in sorted(resultats, key=lambda x: x.get("date_acte") or ""):
            w.writerow([re.sub(r"\s+", " ", str(x.get(c) or "")) for c in COLONNES])
    print(f"écrit : {chemin}")


if __name__ == "__main__":
    main()
