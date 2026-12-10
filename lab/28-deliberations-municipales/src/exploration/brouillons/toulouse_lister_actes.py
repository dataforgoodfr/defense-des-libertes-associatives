"""
toulouse_lister_actes.py — liste des actes de la Mairie de Toulouse (BROUILLON)
==============================================================================
Source : moteur de recherche https://deliberations.toulouse.fr/ (« Actes
réglementaires »). Le formulaire de recherche envoie une requête POST à
?p=ajaxRechercheDocument ; la réponse est un fragment HTML encodé en JSON
(une chaîne), qui contient :
  - le nombre total d'actes (« 25749 acte(s) ») ;
  - un tableau : référence, titre, type, date de publication, lien PDF ;
  - les liens de pagination.

Paramètres utiles du formulaire (nommés comme dans le script recherche.js du site) :
  typePublication  « arretes » (arrêtés, arrêtés temporaires, décisions du
                   maire, autorisations de voirie) ou « deliberations »
  annee, mois      période de PUBLICATION ; mois « 09 » ou « 9 »
  recherche        mots-clés, cherchés dans les TITRES seulement
  typeRecherche    « OR » (un des mots) ; « AND » non vérifié
  parPage          jusqu'à 500 lignes par page (testé)
  tri, typeTri     « date_publication » et « DESC »

Constats du 09/12/2026 : 2 160 actes publiés en septembre 2023, dont 2 104
autorisations de voirie (type « Autorisation »), d'où l'option --sans-voirie.

Brouillon d'exploration : lecture du HTML par expressions régulières, sans
test, sans état entre deux passages.

Usage, depuis lab/28-deliberations-municipales/ :
    uv run python src/exploration/brouillons/toulouse_lister_actes.py --annee 2023 --mois 09
    uv run python src/exploration/brouillons/toulouse_lister_actes.py --mot spectacle --annee 2023
Sortie : outputs/exploration/toulouse_actes_<annee>_<mois>_<mot>.csv
"""

import argparse
import csv
import html
import json
import os
import re
import time
import urllib.parse
import urllib.request

DOSSIER_TRAVAIL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
URL = "https://deliberations.toulouse.fr/?p=ajaxRechercheDocument&nomDuSite=1"
AGENT = "lab-dfg-deliberations/0.1 (exploration open data)"
PAR_PAGE = 500


def page_de_resultats(mot, annee, mois, publication, page):
    """Une page de résultats : (nombre total d'actes ou None, lignes).
    Une ligne : [référence, titre, type, date de publication, URL du PDF]."""
    donnees = urllib.parse.urlencode({
        "recherche": mot, "typeRecherche": "OR", "annee": annee, "mois": mois, "seance": "",
        "typeSeance": "", "datePublication": "", "typePublication": publication, "typeDocument": "",
        "parPage": PAR_PAGE, "tri": "date_publication", "typeTri": "DESC", "theme": "", "page": page,
    }).encode()
    requete = urllib.request.Request(URL, donnees, {"User-Agent": AGENT})
    with urllib.request.urlopen(requete, timeout=120) as r:
        fragment = html.unescape(json.loads(r.read().decode("utf-8")))
    total = re.search(r"(\d+)\s*acte", fragment)
    lignes = []
    for tr in re.findall(r"<tr.*?</tr>", fragment, re.S):
        cellules = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", td)).strip()
                    for td in re.findall(r"<td.*?</td>", tr, re.S)]
        pdf = re.findall(r'href="([^"]+\.pdf)"', tr)
        if len(cellules) >= 4:
            lignes.append([*cellules[:4], pdf[0] if pdf else ""])
    return (int(total.group(1)) if total else None), lignes


def main():
    p = argparse.ArgumentParser(description="Liste des actes de la Mairie de Toulouse (brouillon).")
    p.add_argument("--annee", default="", help="année de publication (vide : toutes)")
    p.add_argument("--mois", default="", help="mois de publication, ex. 09 (vide : tous)")
    p.add_argument("--mot", default="", help="mots-clés, cherchés dans les titres")
    p.add_argument("--deliberations", action="store_true", help="délibérations au lieu des arrêtés et décisions")
    p.add_argument("--sans-voirie", action="store_true", help="écarter les autorisations de voirie")
    p.add_argument("--max-pages", type=int, default=20, help="garde-fou (défaut 20 pages de 500)")
    args = p.parse_args()
    publication = "deliberations" if args.deliberations else "arretes"

    lignes, page, total = [], 1, None
    while page <= args.max_pages:
        total_page, morceau = page_de_resultats(args.mot, args.annee, args.mois, publication, page)
        total = total if total is not None else total_page
        lignes += morceau
        print(f"page {page} : {len(morceau)} lignes (total annoncé : {total})", flush=True)
        if len(morceau) < PAR_PAGE:
            break
        page += 1
        time.sleep(1)
    if args.sans_voirie:
        lignes = [x for x in lignes if x[2] != "Autorisation"]

    types = {}
    for x in lignes:
        types[x[2]] = types.get(x[2], 0) + 1
    print("types :", dict(sorted(types.items(), key=lambda kv: -kv[1])))

    sortie = os.path.join(DOSSIER_TRAVAIL, "outputs", "exploration")
    os.makedirs(sortie, exist_ok=True)
    suffixe = "_".join(re.sub(r"\W+", "-", v) for v in (args.annee or "toutes", args.mois or "tous", args.mot or "tout"))
    chemin = os.path.join(sortie, f"toulouse_{publication}_{suffixe}.csv")
    with open(chemin, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["reference", "titre", "type", "date_publication", "url_pdf"])
        w.writerows(lignes)
    print(f"{len(lignes)} actes écrits dans {chemin}")


if __name__ == "__main__":
    main()
