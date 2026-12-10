"""
ta_chercher_decisions.py — décisions des tribunaux administratifs (BROUILLON)
===========================================================================
Source : open data de la justice administrative
(https://opendata.justice-administrative.fr/). Les décisions des tribunaux
administratifs (depuis le 30/06/2022) sont téléchargeables en archives ZIP
mensuelles : https://opendata.justice-administrative.fr/DTA/AAAA/MM/TA_AAAAMM.zip
(environ 55 à 70 Mo, 15 000 à 20 000 fichiers XML). La liste des archives
est la page https://opendata.justice-administrative.fr/DTA/ ; le fichier
DTA/TA_documents_reverses.csv liste les décisions ajoutées après coup
(nom du XML, numéro, date de lecture, date de reversement, archive).

Un fichier XML par décision, rangé par juridiction (TA75/, TA31/...) :
  DTA_<numéro>_<date>.xml   jugement, ordonnance ou décision du tribunal
  ORTA_<numéro>_<date>.xml  ordonnance (référés notamment)
Champs utilisés : Dossier/Code_Juridiction, Nom_Juridiction,
Numero_Dossier, Date_Lecture, Type_Decision, Type_Recours, Solution,
Decision/Texte_Integral (HTML en paragraphes <p>). Les noms des personnes
physiques sont pseudonymisés (« M. A C »).

Repérage (règles simples, à affiner) :
  - CULTURE : vocabulaire du spectacle, de la création, des lieux culturels ;
  - ENTRAVE : interdiction, annulation, retrait ou refus de subvention,
    résiliation, liberté d'expression ou de création, ordre public ;
  - une décision est retenue si le texte contient au moins un terme de
    chaque famille ; --mot ajoute des termes recherchés en plus (nom d'un
    artiste, d'un festival) : toute décision qui en contient un est retenue.

Brouillon d'exploration : sans test, règles naïves.

Usage, depuis lab/28-deliberations-municipales/ :
    uv run python src/exploration/brouillons/ta_chercher_decisions.py --mois 2023-11 2024-03
    uv run python src/exploration/brouillons/ta_chercher_decisions.py --mois 2023-11 --mot Dieudonné
Archives gardées dans cache/justice_administrative/ta/ (avec _index.csv) ;
résultats dans outputs/exploration/ta_decisions_<mois>.csv.
"""

import argparse
import csv
import datetime
import html
import os
import re
import time
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

DOSSIER_TRAVAIL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
BASE = "https://opendata.justice-administrative.fr/DTA"
AGENT = "lab-dfg-deliberations/0.1 (exploration open data)"

# textes comparés sans accents et en minuscules (voir normaliser)
CULTURE = re.compile(
    r"\b(spectacles?|concerts?|festivals?|representations? (theatrale|artistique)s?|piece de theatre|theatres?|"
    r"chanteur|chanteuse|rappeur|humoriste|artistes?|compagnie (theatrale|de theatre|de danse)|exposition|"
    r"oeuvres?|projection|cinema|film|salle de spectacle|creation artistique|diffusion culturelle|"
    r"association culturelle|programmation|drag)\b")
ENTRAVE = re.compile(
    r"\b(interdi\w*|annul\w*|deprogramm\w*|retrait de (la|sa|leur) subvention|refus de (la|sa) subvention|"
    r"subvention\w* .{0,40}(retir|supprim|refus|reduit|baiss)\w*|resili\w*|liberte d.expression|"
    r"liberte de (creation|reunion|la creation)|liberte artistique|ordre public|dignite de la personne humaine)\b")


def normaliser(texte):
    """Minuscules sans accents, espaces réduits."""
    t = unicodedata.normalize("NFD", texte.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", t)


def archive(mois, cache, journal_index):
    """Chemin local de l'archive du mois AAAA-MM, téléchargée au besoin."""
    annee, m = mois.split("-")
    nom = f"TA_{annee}{m}.zip"
    chemin = os.path.join(cache, nom)
    url = f"{BASE}/{annee}/{m}/{nom}"
    if not os.path.exists(chemin):
        debut = time.monotonic()
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=900) as r, \
                open(chemin + ".partiel", "wb") as f:
            while bloc := r.read(1 << 20):
                f.write(bloc)
        os.replace(chemin + ".partiel", chemin)
        print(f"téléchargé {nom} : {os.path.getsize(chemin) / 1e6:.0f} Mo en {time.monotonic() - debut:.0f} s", flush=True)
        time.sleep(1)
    journal_index[nom] = (url, os.path.getsize(chemin),
                          datetime.datetime.fromtimestamp(os.path.getmtime(chemin)).astimezone().strftime("%Y-%m-%d %H:%M"))
    return chemin


def ecrire_index(cache, journal_index):
    """_index.csv du dossier des archives : fichier ; url ; taille ; date (fusion avec l'existant)."""
    chemin = os.path.join(cache, "_index.csv")
    lignes = {}
    if os.path.exists(chemin):
        with open(chemin, encoding="utf-8-sig") as f:
            for x in csv.DictReader(f, delimiter=";"):
                lignes[x["fichier"]] = (x["url"], x["taille_octets"], x["telecharge_le"])
    lignes.update(journal_index)
    with open(chemin, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["fichier", "url", "taille_octets", "telecharge_le"])
        for nom in sorted(lignes):
            w.writerow([nom, *lignes[nom]])


def champ(racine, chemin):
    noeud = racine.find(chemin)
    return (noeud.text or "").strip() if noeud is not None and noeud.text else ""


def lire_decision(octets):
    """Champs utiles d'un XML de décision ; texte intégral débarrassé du HTML."""
    racine = ET.fromstring(octets)
    texte = racine.find("Decision/Texte_Integral")
    brut = ET.tostring(texte, encoding="unicode") if texte is not None else ""
    brut = html.unescape(re.sub(r"<[^>]+>", " ", brut))
    return {
        "juridiction": champ(racine, "Dossier/Code_Juridiction"),
        "nom_juridiction": champ(racine, "Dossier/Nom_Juridiction"),
        "numero": champ(racine, "Dossier/Numero_Dossier"),
        "date_lecture": champ(racine, "Dossier/Date_Lecture"),
        "type_decision": champ(racine, "Dossier/Type_Decision"),
        "type_recours": champ(racine, "Dossier/Type_Recours"),
        "solution": champ(racine, "Dossier/Solution"),
        "texte": re.sub(r"\s+", " ", brut).strip(),
    }


def extrait(texte_norm, texte, motif, largeur=160):
    """Passage du texte original autour de la première correspondance."""
    m = motif.search(texte_norm)
    if not m:
        return ""
    # la normalisation garde la longueur à quelques caractères près
    debut = max(0, m.start() - largeur)
    return "…" + texte[debut:m.end() + largeur] + "…"


def main():
    p = argparse.ArgumentParser(description="Décisions des tribunaux administratifs, repérage culture + entrave (brouillon).")
    p.add_argument("--mois", nargs="+", required=True, help="mois AAAA-MM (archives mensuelles)")
    p.add_argument("--mot", nargs="*", default=[], help="termes recherchés en plus (artiste, festival...)")
    args = p.parse_args()

    cache = os.path.join(DOSSIER_TRAVAIL, "cache", "justice_administrative", "ta")
    sortie = os.path.join(DOSSIER_TRAVAIL, "outputs", "exploration")
    os.makedirs(cache, exist_ok=True)
    os.makedirs(sortie, exist_ok=True)
    mots = re.compile(r"\b(" + "|".join(re.escape(normaliser(m)) for m in args.mot) + r")\b") if args.mot else None

    retenues, journal_index = [], {}
    for mois in args.mois:
        chemin = archive(mois, cache, journal_index)
        n = n_culture = 0
        with zipfile.ZipFile(chemin) as z:
            for nom in z.namelist():
                if not nom.endswith(".xml"):
                    continue
                n += 1
                try:
                    d = lire_decision(z.read(nom))
                except ET.ParseError:
                    continue
                t = normaliser(d["texte"])
                culture = sorted({m.group(0) for m in CULTURE.finditer(t)})
                entrave = sorted({m.group(0)[:40] for m in ENTRAVE.finditer(t)})
                demandes = sorted({m.group(0) for m in mots.finditer(t)}) if mots else []
                if culture:
                    n_culture += 1
                if (culture and entrave) or demandes:
                    retenues.append({
                        "mois": mois, "fichier": nom, **{k: v for k, v in d.items() if k != "texte"},
                        "termes_demandes": ", ".join(demandes), "termes_culture": ", ".join(culture[:8]),
                        "nb_culture": len(culture), "termes_entrave": ", ".join(entrave[:8]),
                        "extrait": extrait(t, d["texte"], mots if demandes else CULTURE),
                        "debut": d["texte"][:400],
                    })
        print(f"{mois} : {n} décisions, {n_culture} avec un terme culture, "
              f"{sum(1 for r in retenues if r['mois'] == mois)} retenues", flush=True)
    ecrire_index(cache, journal_index)

    retenues.sort(key=lambda r: (-bool(r["termes_demandes"]), -r["nb_culture"], r["date_lecture"]))
    nom_sortie = f"ta_decisions_{'_'.join(args.mois)}" + ("_" + re.sub(r"\W+", "-", "-".join(args.mot)) if args.mot else "")
    chemin_sortie = os.path.join(sortie, nom_sortie[:120] + ".csv")
    colonnes = ["mois", "juridiction", "nom_juridiction", "numero", "date_lecture", "type_decision", "type_recours",
                "solution", "termes_demandes", "nb_culture", "termes_culture", "termes_entrave", "extrait", "debut", "fichier"]
    with open(chemin_sortie, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=colonnes, delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(retenues)
    print(f"{len(retenues)} décisions retenues : {chemin_sortie}")


if __name__ == "__main__":
    main()
