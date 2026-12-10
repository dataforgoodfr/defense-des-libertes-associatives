"""
ta_chercher_cas.py — décisions des tribunaux administratifs liées aux cas connus (BROUILLON)
==========================================================================================
Pour chaque cas (export de src/requetes/cas_sma_actes.sql), on lit les
décisions des tribunaux administratifs rendues d'un mois avant à deux mois
après la date du cas. Les archives mensuelles doivent déjà être dans
cache/justice_administrative/ta/ (voir ta_chercher_decisions.py) : un mois
absent est signalé, pas téléchargé.

Une décision est rapprochée d'un cas si son texte contient :
  - un NOM PROPRE du cas (structure visée, artiste, festival : mêmes
    termes que chercher_cas_scdl.py) ET le LIEU (commune du cas, précédée
    de « à », « de », « d' », « du ») ou un terme culture ;  -> FORTE
  - ou le LIEU, un terme culture et un terme d'entrave ;      -> FAIBLE
Termes trop fréquents : un « nom propre » présent dans plus de
--seuil-frequence décisions sur l'ensemble des mois lus est un mot courant
ou un prénom (« michel », « criminel », « seine »...). Ses correspondances
sont écartées à la fin, et la liste des termes écartés est donnée dans le
journal et dans ta_cas_termes_ecartes.csv.

Les noms des personnes physiques sont pseudonymisés dans les décisions
(« M. A B ») : un artiste n'est souvent retrouvé que par le titre de son
spectacle, le nom de son festival ou de sa structure.

Vitesse : une décision n'est comparée cas par cas que si elle contient un
des noms propres recherchés ce mois-là, ou un terme culture (environ 2 %
des décisions) ; sinon elle est écartée en deux recherches.

Mémoire et reprise : les rapprochements sont écrits au fil de l'eau, mois
par mois, dans ta_cas_detail_brut.csv ; l'état (mois faits, fréquence des
termes) est gardé dans ta_cas_etat.json après chaque mois. Une relance
reprend au premier mois non fait (--recommencer pour tout refaire). Un
terme qui dépasse déjà le seuil n'est plus enregistré dans les mois
suivants. Les fichiers finaux sont produits à la fin, en relisant le brut.

Brouillon d'exploration : sans test, règles naïves.

Usage, depuis lab/28-deliberations-municipales/ :
    uv run python src/exploration/brouillons/ta_chercher_cas.py --cas inputs/cas_reel.csv --sma inputs/cas_sma.csv
Journal : logs/ta_chercher_cas_AAAA-MM.log (suivi : Get-Content -Wait).
Sorties dans outputs/exploration/ : ta_cas_resultats.csv (une ligne par
cas), ta_cas_detail.csv (une ligne par décision rapprochée, termes écartés
retirés), ta_cas_termes_ecartes.csv ; fichiers de travail
ta_cas_detail_brut.csv et ta_cas_etat.json.
"""

import argparse
import csv
import json
import os
import re
import sys
import time
import zipfile

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
sys.path.insert(0, os.path.dirname(ICI))
import chercher_cas_scdl as scdl  # noqa: E402 (lecture des cas, noms propres, référentiels)
import ta_chercher_decisions as ta  # noqa: E402 (lecture des XML, vocabulaire)

DOSSIER_TRAVAIL = os.path.dirname(os.path.dirname(os.path.dirname(ICI)))
# vocabulaire d'entrave plus strict que celui de ta_chercher_decisions :
# « annul » seul est dans presque toutes les décisions (« annuler l'arrêté »)
ENTRAVE = re.compile(
    r"\b(interdi\w*|deprogramm\w*|annulation (du|de la|d un) (spectacle|concert|festival|representation|evenement)|"
    r"subvention\w*|resili\w*|liberte d.expression|liberte de (creation|reunion)|"
    r"dignite de la personne humaine|mise a disposition)\b")
# référé-liberté : le juge statue en 48 heures sur une atteinte grave à une liberté fondamentale
# « L. 521-2 », tiret simple ou insécable (le premier motif oubliait le tiret)
REFERE_LIBERTE = re.compile(r"l\.? ?521[ \-‑]?2\b")
JOURNAL = None


def trace(message):
    """Ligne horodatée dans la console et dans le journal (écrite aussitôt)."""
    ligne = f"[{scdl.maintenant():%Y-%m-%d %H:%M:%S}] {message}"
    print(ligne, flush=True)
    if JOURNAL:
        JOURNAL.write(ligne + "\n")
        JOURNAL.flush()


def mois_fenetre(d):
    """Mois AAAA-MM d'un mois avant à deux mois après la date d."""
    res = []
    for k in range(-1, 3):
        a, m = d.year, d.month + k
        a += (m - 1) // 12
        m = (m - 1) % 12 + 1
        res.append(f"{a}-{m:02d}")
    return res


def union(termes):
    """Une seule expression pour une liste de termes (None si vide)."""
    termes = sorted(set(termes), key=len, reverse=True)
    return re.compile(r"\b(" + "|".join(map(re.escape, termes)) + r")\b") if termes else None


def main():
    global JOURNAL
    p = argparse.ArgumentParser(description="Décisions des tribunaux administratifs liées aux cas (brouillon).")
    p.add_argument("--cas", default=os.path.join(DOSSIER_TRAVAIL, "inputs", "cas_reel.csv"))
    p.add_argument("--sma", default="", help="export des cas SMA, pour marquer ces cas dans les sorties")
    p.add_argument("--seuil-frequence", type=int, default=60,
                   help="terme écarté s'il est dans plus de N décisions sur les mois lus (défaut 60)")
    p.add_argument("--recommencer", action="store_true", help="ignorer l'état et tout refaire")
    args = p.parse_args()
    cache = os.path.join(DOSSIER_TRAVAIL, "cache")
    dossier_ta = os.path.join(cache, "justice_administrative", "ta")
    sortie = os.path.join(DOSSIER_TRAVAIL, "outputs", "exploration")
    logs = os.path.join(DOSSIER_TRAVAIL, "logs")
    os.makedirs(sortie, exist_ok=True)
    os.makedirs(logs, exist_ok=True)
    JOURNAL = open(os.path.join(logs, f"ta_chercher_cas_{scdl.maintenant():%Y-%m}.log"), "a", encoding="utf-8")  # noqa: SIM115
    debut = time.monotonic()
    trace(f"==== DÉBUT : ta_chercher_cas.py (cas={args.cas}, seuil={args.seuil_frequence}) ====")

    ids_sma = {c.get("cas_id") for c in scdl.lire_cas(args.sma)} if args.sma else set()
    _par_siren, par_insee, deps, regs = scdl.referentiels(cache, False)
    lieux = {scdl.normaliser(c["nom"]) for c in par_insee.values()}
    exclus = lieux | {scdl.normaliser(x) for x in deps.values()} | {scdl.normaliser(x) for x in regs.values()}

    cas_liste = []
    for cas in scdl.lire_cas(args.cas):
        d = scdl.lire_date(cas.get("date_cas"))
        codes = [c.strip() for c in (cas.get("codes_insee") or "").split("|") if c.strip()]
        noms = [scdl.normaliser(par_insee[c]["nom"]) for c in codes if c in par_insee]
        forts = [t for t in scdl.noms_propres(cas, exclus) if len(t) >= 5]
        cas_liste.append({
            "cas": cas, "sma": cas.get("cas_id") in ids_sma, "date": d, "mois": mois_fenetre(d) if d else [],
            "lieu": re.compile(r"\b(a|de|d|du) (" + "|".join(map(re.escape, noms)) + r")\b") if noms else None,
            "forts": union(forts), "termes": forts})
    trace(f"[CAS] {len(cas_liste)} cas, dont {sum(c['sma'] for c in cas_liste)} SMA ; "
          f"{sum(1 for c in cas_liste if not c['mois'])} sans date (non cherchés)")

    colonnes_detail = ["cas_id", "sma", "titre_cas", "force", "terme", "lieu", "refere_liberte", "juridiction",
                       "nom_juridiction", "numero", "date_lecture", "type_decision", "type_recours", "solution",
                       "extrait", "fichier", "mois"]
    chemin_brut = os.path.join(sortie, "ta_cas_detail_brut.csv")
    chemin_etat = os.path.join(sortie, "ta_cas_etat.json")
    # état d'un passage précédent : reprise si les mêmes cas sont cherchés
    etat = {"cas": os.path.abspath(args.cas), "faits": [], "frequence": {}}
    if not args.recommencer and os.path.exists(chemin_etat) and os.path.exists(chemin_brut):
        with open(chemin_etat, encoding="utf-8") as f:
            precedent = json.load(f)
        if precedent.get("cas") == etat["cas"]:
            etat = precedent
            trace(f"[REPRISE] {len(etat['faits'])} mois déjà faits")
    if not etat["faits"]:
        with open(chemin_brut, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f, delimiter=";").writerow(colonnes_detail)
    frequence = etat["frequence"]       # terme fort -> nombre de décisions qui le contiennent

    tous_mois = sorted({m for c in cas_liste for m in c["mois"]})
    absents = []
    for n_mois, mois in enumerate(tous_mois, 1):
        chemin = os.path.join(dossier_ta, f"TA_{mois.replace('-', '')}.zip")
        if not os.path.exists(chemin):
            absents.append(mois)
            continue
        if mois in etat["faits"]:
            continue
        t0 = time.monotonic()
        concernes = [c for c in cas_liste if mois in c["mois"]]
        forts_du_mois = union([t for c in concernes for t in c["termes"]])
        n = n_retenues = 0
        with zipfile.ZipFile(chemin) as z, open(chemin_brut, "a", encoding="utf-8", newline="") as brut:
            w = csv.writer(brut, delimiter=";")
            for nom in z.namelist():
                if not nom.endswith(".xml"):
                    continue
                n += 1
                try:
                    dec = ta.lire_decision(z.read(nom))
                except ta.ET.ParseError:
                    continue
                t = ta.normaliser(dec["texte"])
                termes_presents = {m.group(0) for m in forts_du_mois.finditer(t)} if forts_du_mois else set()
                for terme in termes_presents:
                    frequence[terme] = frequence.get(terme, 0) + 1
                # terme déjà trop fréquent : plus enregistré (bruit écarté dès la lecture)
                termes_utiles = {x for x in termes_presents if frequence[x] <= args.seuil_frequence}
                culture = ta.CULTURE.search(t)
                if not termes_utiles and not culture:
                    continue          # ni nom propre utile ni culture : rien à comparer
                entrave = ENTRAVE.search(t)
                refere = bool(REFERE_LIBERTE.search(t))
                for c in concernes:
                    lieu = c["lieu"].search(t) if c["lieu"] else None
                    fort = next((m for m in c["forts"].finditer(t) if m.group(0) in termes_utiles), None) \
                        if c["forts"] and termes_utiles else None
                    if fort and (lieu or culture):
                        force = "forte"
                    elif lieu and culture and entrave:
                        force = "faible"
                    else:
                        continue
                    n_retenues += 1
                    w.writerow([c["cas"].get("cas_id"), "oui" if c["sma"] else "", c["cas"].get("titre"), force,
                                fort.group(0) if fort else "", lieu.group(0) if lieu else "",
                                "oui" if refere else "", dec["juridiction"], dec["nom_juridiction"], dec["numero"],
                                dec["date_lecture"], dec["type_decision"], dec["type_recours"], dec["solution"],
                                ta.extrait(t, dec["texte"], c["forts"] if fort else ta.CULTURE), nom, mois])
        etat["faits"].append(mois)
        with open(chemin_etat, "w", encoding="utf-8") as f:
            json.dump(etat, f, ensure_ascii=False)
        trace(f"[MOIS] {n_mois}/{len(tous_mois)} {mois} : {n} décisions, {len(concernes)} cas concernés, "
              f"{n_retenues} rapprochements ({time.monotonic() - t0:.0f} s)")
    if absents:
        trace(f"[ABSENTS] {len(absents)} mois hors de l'open data ou absents du cache : {' '.join(absents)}")

    # termes trop fréquents sur l'ensemble : leurs correspondances fortes sont écartées
    ecartes = {t: f for t, f in frequence.items() if f > args.seuil_frequence}
    trace(f"[TERMES ÉCARTÉS] {len(ecartes)} (plus de {args.seuil_frequence} décisions) : "
          + ", ".join(f"{t} ({f})" for t, f in sorted(ecartes.items(), key=lambda x: -x[1])[:40]))
    with open(os.path.join(sortie, "ta_cas_termes_ecartes.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["terme", "nb_decisions"])
        w.writerows(sorted(ecartes.items(), key=lambda x: -x[1]))

    # détail final et compteurs par cas, en relisant le brut ligne à ligne
    compteurs = {}
    with open(chemin_brut, encoding="utf-8-sig", newline="") as entree, \
            open(os.path.join(sortie, "ta_cas_detail.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(colonnes_detail)
        for x in csv.DictReader(entree, delimiter=";"):
            if x["force"] == "forte" and x["terme"] in ecartes:
                continue
            w.writerow([x[k] for k in colonnes_detail])
            k = compteurs.setdefault(x["cas_id"], {"forte": 0, "faible": 0, "refere": 0})
            k[x["force"]] += 1
            k["refere"] += x["refere_liberte"] == "oui"
    with open(os.path.join(sortie, "ta_cas_resultats.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["cas_id", "sma", "date_cas", "titre", "communes", "termes_cherches", "termes_ecartes",
                    "mois_lus", "mois_absents", "nb_forts", "nb_faibles", "nb_referes_liberte"])
        for c in cas_liste:
            k = compteurs.get(c["cas"].get("cas_id"), {"forte": 0, "faible": 0, "refere": 0})
            w.writerow([c["cas"].get("cas_id"), "oui" if c["sma"] else "", c["cas"].get("date_cas"),
                        c["cas"].get("titre"), c["cas"].get("communes"),
                        ", ".join(t for t in c["termes"] if t not in ecartes),
                        ", ".join(t for t in c["termes"] if t in ecartes),
                        " ".join(m for m in c["mois"] if m not in absents),
                        " ".join(m for m in c["mois"] if m in absents),
                        k["forte"], k["faible"], k["refere"]])
    trace(f"[SORTIE] {sortie} : ta_cas_resultats.csv, ta_cas_detail.csv, ta_cas_termes_ecartes.csv")
    trace(f"==== FIN : ta_chercher_cas.py ({(time.monotonic() - debut) / 60:.1f} min) ====")


if __name__ == "__main__":
    main()
