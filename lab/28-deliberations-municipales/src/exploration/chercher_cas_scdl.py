"""
chercher_cas_scdl.py — retrouver des cas connus dans les délibérations SCDL
==========================================================================
Question : les cas connus du SMA (export de la requête
src/requetes/cas_sma_actes.sql) apparaissent-ils dans les délibérations
publiées au format SCDL (schéma scdl/deliberations), et à quel niveau
(commune, intercommunalité, département, région) ?

Étapes :
  1. lecture des cas (CSV exporté par la requête, avec ou sans ligne
     d'en-tête, séparateur tabulation, « ; » ou « , ») ;
  2. référentiels : table SIREN <-> code INSEE des communes de la DGCL
     (Banatic, data.gouv.fr) pour reconnaître les communes par leur
     SIREN ; noms des départements et régions (geo.api.gouv.fr) pour
     reconnaître département et région par leur nom ;
  3. inventaire des fichiers SCDL :
       - data.gouv.fr : jeux qui déclarent le schéma, portent le mot-clé
         « deliberations » ou répondent à la recherche « délibérations »,
         ressources CSV dont la première ligne a les colonnes SCDL ;
       - réseau OpenDataSoft : jeux dont les champs sont ceux du SCDL ;
     fichiers téléchargés une fois dans cache/ (non versionné) ;
  4. pour chaque cas, délibérations des collectivités visées — la ou les
     communes du cas, les intercommunalités dont le nom contient celui de
     la commune, le département et la région de la commune — dans une
     fenêtre autour de la date du cas ; on y cherche :
       - les noms propres du cas (structure, artiste, festival...) :
         correspondance FORTE ;
       - le vocabulaire culture + subvention / annulation : correspondance
         FAIBLE, à relire ;
  5. sorties dans outputs/ (non versionné) : une ligne par cas
     (cas_scdl_resultats.csv) et le détail des délibérations trouvées
     (cas_scdl_detail.csv).

Journal : chaque étape est horodatée, affichée et ajoutée au fichier
mensuel logs/chercher_cas_scdl_AAAA-MM.log (non versionné), écrit au fil
de l'eau : on peut le suivre pendant l'exécution
(Get-Content -Wait sous PowerShell, tail -f ailleurs).

Usage, depuis lab/28-deliberations-municipales/ :
    uv run python src/exploration/chercher_cas_scdl.py
    uv run python src/exploration/chercher_cas_scdl.py --cas inputs/cas_sma.csv --fenetre-jours 180

Collecte polie : une requête à la fois, pause entre deux requêtes, robot
identifié ; un fichier déjà dans cache/ n'est pas retéléchargé (sauf
--rafraichir).
"""

import argparse
import csv
import datetime
import hashlib
import io
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request

DOSSIER_TRAVAIL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
AGENT = "lab-dfg-deliberations/0.1 (exploration open data)"
PAUSE_S = 0.5

API_DATAGOUV = "https://www.data.gouv.fr/api/1/datasets/"
JEU_BANATIC = "table-de-correspondance-entre-ndeg-siren-et-code-insee-des-communes"
API_ODS = "https://data.opendatasoft.com/api/explore/v2.1/catalog/datasets"
API_GEO = "https://geo.api.gouv.fr"

# colonnes de l'export de src/requetes/cas_sma_actes.sql, dans l'ordre
COLONNES_CAS = ("cas_id", "reference", "date_cas", "titre", "structure_ciblee",
                "structure_ciblee_type", "type_entrave", "consequence", "motif", "secteur",
                "communes", "codes_insee", "auteurs", "niveau_probable", "acte_probable",
                "nb_articles", "titres_articles", "medias", "urls", "cas_avere", "origine",
                "cas_sma")
# colonnes SCDL obligatoires qui suffisent à reconnaître un fichier
COLONNES_SCDL = {"COLL_NOM", "COLL_SIRET", "DELIB_ID", "DELIB_DATE", "DELIB_OBJET"}

# mots écartés des noms propres cherchés : mots courants qui prennent une
# majuscule en début de titre, et vocabulaire des collectivités
MOTS_VIDES = frozenset("""
le la les l des de du d un une et ou a au aux en dans sur sous pour par avec apres avant contre
ce cet cette ses son sa leurs leur qui que quand comme deux trois nouvelles nouveau
polemique entrave financiere annulation annule annulee annules annulees sabotage agression
decision interdiction pression menaces menace concert concerts spectacle spectacles festival
groupe rappeur rap musique association asso commune ville mairie maire elus elue elu region
departement conseil regional departemental municipal prefecture prefet gouvernement ministre
rassemblement national france grand est justice ici lire aussi organisateurs extreme droite
catholiques catholique integristes integriste syndicat police depute dj set soiree salle
eglise cathedrale public ordre raisons chanson village breton bretons provisoirement
""".split())  # noqa: SIM905 (liste longue, plus lisible en texte)
CULTURE = re.compile(r"\b(cultur\w*|spectacle\w*|theatr\w*|concert\w*|festival\w*|musique\w*|"
                     r"musical\w*|cinema\w*|artist\w*|compagnie\w*|danse\w*|cirque\w*|"
                     r"exposition\w*|rap|rappeur)\b")
ACTION = re.compile(r"\b(subvention\w*|annul\w*|retrait\w*|retir\w*|suppression\w*|supprim\w*|"
                    r"refus\w*|suspen\w*|interdi\w*|resili\w*|cachet\w*)\b")


# ---------------------------------------------------------------- journal

_JOURNAL = None   # fichier du journal, ouvert par ouvrir_journal()


def maintenant():
    """Date et heure locales (avec fuseau)."""
    return datetime.datetime.now().astimezone()


def ouvrir_journal(dossier):
    """Ouvre (en ajout) le journal mensuel du script dans `dossier`."""
    global _JOURNAL
    os.makedirs(dossier, exist_ok=True)
    chemin = os.path.join(dossier, f"chercher_cas_scdl_{maintenant():%Y-%m}.log")
    _JOURNAL = open(chemin, "a", encoding="utf-8")  # noqa: SIM115 (ouvert pour toute la durée du script)
    return chemin


def trace(message):
    """Ligne horodatée, dans la console et dans le journal ; écrite
    aussitôt sur le disque pour pouvoir suivre l'exécution."""
    ligne = f"[{maintenant():%Y-%m-%d %H:%M:%S}] {message}"
    print(ligne, flush=True)
    if _JOURNAL:
        _JOURNAL.write(ligne + "\n")
        _JOURNAL.flush()


# ---------------------------------------------------------------- outils

def normaliser(texte):
    """Minuscules sans accents, apostrophes et tirets remplacés par des
    espaces : « L'Isère » -> « l isere »."""
    t = unicodedata.normalize("NFD", (texte or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"[\s'’\-_/]+", " ", t).strip()


def http(url, octets=None):
    """GET avec trois essais ; retourne le corps (bytes). `octets` limite
    la lecture au début du fichier (en-tête Range)."""
    entetes = {"User-Agent": AGENT}
    if octets:
        entetes["Range"] = f"bytes=0-{octets - 1}"
    derniere = None
    for essai in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=entetes), timeout=180) as rep:
                return rep.read(octets) if octets else rep.read()
        except Exception as e:  # noqa: BLE001 (réseau : on retente puis on remonte l'erreur)
            derniere = e
            time.sleep(2 * (essai + 1))
    raise derniere


def sous_dossier(cache, *parties):
    """Sous-dossier du cache, créé au besoin. Organisation du cache :
        referentiels/                  communes (Banatic), départements, régions
        datagouv/catalogue/            réponses de l'API data.gouv.fr, en-têtes lus
        datagouv/fichiers/             CSV SCDL, un par empreinte, et _index.csv
        opendatasoft/catalogue/        réponses du catalogue OpenDataSoft
        opendatasoft/fichiers/         CSV SCDL exportés, et _index.csv
    _index.csv relie chaque fichier à son producteur, son titre et son URL."""
    chemin = os.path.join(cache, *parties)
    os.makedirs(chemin, exist_ok=True)
    return chemin


def ecrire_index(fichiers):
    """Écrit _index.csv dans chaque dossier de fichiers téléchargés :
    fichier ; producteur ; titre ; url ; taille ; date de téléchargement."""
    par_dossier = {}
    for url, chemin, _libelle, producteur, titre in fichiers:
        par_dossier.setdefault(os.path.dirname(chemin), []).append((url, chemin, producteur, titre))
    for dossier, lignes in par_dossier.items():
        with open(os.path.join(dossier, "_index.csv"), "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["fichier", "producteur", "titre", "url", "taille_octets", "telecharge_le"])
            for url, chemin, producteur, titre in sorted(lignes, key=lambda x: (x[2].lower(), x[3].lower())):
                present = os.path.exists(chemin)
                w.writerow([os.path.basename(chemin), producteur, titre, url,
                            os.path.getsize(chemin) if present else "",
                            datetime.datetime.fromtimestamp(os.path.getmtime(chemin)).astimezone().strftime("%Y-%m-%d %H:%M")
                            if present else ""])


def json_cache(url, chemin, rafraichir=False):
    """JSON lu depuis le cache s'il existe, sinon téléchargé et gardé."""
    if os.path.exists(chemin) and not rafraichir:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    donnees = json.loads(http(url))
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(donnees, f, ensure_ascii=False)
    time.sleep(PAUSE_S)
    return donnees


def fichier_cache(url, chemin, rafraichir=False):
    """Télécharge `url` dans `chemin` s'il n'y est pas encore."""
    if not os.path.exists(chemin) or rafraichir:
        debut = time.monotonic()
        contenu = http(url)
        with open(chemin + ".partiel", "wb") as f:
            f.write(contenu)
        os.replace(chemin + ".partiel", chemin)
        trace(f"[TÉLÉCHARGEMENT] {os.path.basename(chemin)} : {len(contenu) / 1e6:.1f} Mo "
              f"en {time.monotonic() - debut:.0f} s")
        time.sleep(PAUSE_S)
    return chemin


def decoder(octets):
    """Texte d'un fichier CSV : UTF-8 (avec ou sans BOM), sinon Windows-1252."""
    try:
        return octets.decode("utf-8-sig")
    except UnicodeDecodeError:
        return octets.decode("cp1252", errors="replace")


def lire_csv(texte):
    """Lignes d'un CSV au séparateur deviné (« ; », « , » ou tabulation),
    en-têtes en majuscules sans espaces ; lignes vides ignorées (certains
    fichiers exportés d'un tableur ont un million de lignes vides)."""
    premiere = texte[:5000].splitlines()[0] if texte else ""
    sep = max(";,\t", key=premiere.count)
    lecteur = csv.reader(io.StringIO(texte, newline=""), delimiter=sep)
    try:
        entetes = [c.strip().strip('"').upper() for c in next(lecteur)]
    except StopIteration:
        return
    for ligne in lecteur:
        if any(c.strip() for c in ligne):
            yield dict(zip(entetes, ligne, strict=False))


def lire_date(texte):
    """Date ISO (AAAA-MM-JJ, avec ou sans heure) ou JJ/MM/AAAA ; None sinon."""
    t = (texte or "").strip()[:10]
    m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", t)
    if m:
        t = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    try:
        return datetime.date.fromisoformat(t)
    except ValueError:
        return None


# ---------------------------------------------------------------- cas

def lire_cas(chemin):
    """Cas exportés par la requête : avec ou sans ligne d'en-tête."""
    with open(chemin, "rb") as f:
        texte = decoder(f.read())
    sep = max("\t;,", key=texte[:2000].count)
    lignes = [ligne for ligne in csv.reader(io.StringIO(texte, newline=""), delimiter=sep) if ligne]
    if lignes and not lignes[0][0].strip().isdigit():
        entetes, lignes = [c.strip() for c in lignes[0]], lignes[1:]
    else:
        entetes = COLONNES_CAS
    return [dict(zip(entetes, ligne, strict=False)) for ligne in lignes]


def noms_propres(cas, exclus):
    """Termes FORTS d'un cas : la structure visée en entier, puis les mots
    à majuscule des titres (artiste, festival, salle...) qui ne sont ni
    des mots courants ni des noms de lieux du cas."""
    termes = set()
    structure = normaliser(cas.get("structure_ciblee"))
    if len(structure) >= 4 and structure not in MOTS_VIDES:
        termes.add(structure)
    textes = " ".join([cas.get("structure_ciblee", ""), cas.get("titre", ""),
                       cas.get("titres_articles", "")])
    for mot in re.findall(r"\b[A-ZÉÈÀÂÎÔÛ][\w’'\-]{3,}", textes):
        m = normaliser(mot)
        if m and m not in MOTS_VIDES and m not in exclus and not m.isdigit():
            termes.add(m)
    return sorted(termes)


# ---------------------------------------------------------------- référentiels

def referentiels(cache, rafraichir):
    """(siren -> commune), (code INSEE -> commune), noms des départements
    et régions. Une commune : {siren, insee, nom, dep, reg}."""
    ref = sous_dossier(cache, "referentiels")
    jeu = json_cache(API_DATAGOUV + JEU_BANATIC + "/", os.path.join(ref, "banatic.json"), rafraichir)
    url = next(r["url"] for r in jeu["resources"] if (r.get("format") or "").lower() == "csv")
    chemin = fichier_cache(url, os.path.join(ref, "banatic.csv"), rafraichir)
    par_siren, par_insee = {}, {}
    with open(chemin, "rb") as f:
        for ligne in lire_csv(decoder(f.read())):
            c = {"siren": ligne.get("SIREN", "").strip().zfill(9), "insee": ligne.get("INSEE", "").strip(),
                 "nom": ligne.get("NOM_COM", "").strip(), "dep": ligne.get("DEP_COM", "").strip(),
                 "reg": ligne.get("REG_COM", "").strip()}
            par_siren[c["siren"]] = c
            par_insee[c["insee"]] = c
    deps = {d["code"]: d["nom"] for d in json_cache(API_GEO + "/departements", os.path.join(ref, "departements.json"), rafraichir)}
    regs = {r["code"]: r["nom"] for r in json_cache(API_GEO + "/regions", os.path.join(ref, "regions.json"), rafraichir)}
    return par_siren, par_insee, deps, regs


# ---------------------------------------------------------------- inventaire

def fichiers_datagouv(cache, rafraichir):
    """Ressources CSV au format SCDL sur data.gouv.fr, une par empreinte.
    Retourne [(url, chemin en cache, libellé, producteur, titre)]."""
    catalogue = sous_dossier(cache, "datagouv", "catalogue")
    dossier_fichiers = sous_dossier(cache, "datagouv", "fichiers")
    jeux = {}
    for nom, params in (("schema", {"schema": "scdl/deliberations"}), ("tag", {"tag": "deliberations"}),
                        ("q", {"q": "délibérations"})):
        page = 1
        while True:
            url = API_DATAGOUV + "?" + urllib.parse.urlencode({**params, "page_size": 100, "page": page})
            d = json_cache(url, os.path.join(catalogue, f"{nom}_{page}.json"), rafraichir)
            for j in d["data"]:
                jeux[j["id"]] = j
            if page * 100 >= d["total"]:
                break
            page += 1
    # en-têtes déjà lus : on ne relit pas la première ligne d'une ressource
    # dont l'empreinte n'a pas changé
    chemin_entetes = os.path.join(catalogue, "entetes_lus.json")
    entetes = {}
    if os.path.exists(chemin_entetes) and not rafraichir:
        with open(chemin_entetes, encoding="utf-8") as f:
            entetes = json.load(f)
    trace(f"[INVENTAIRE] data.gouv.fr : {len(jeux)} jeux candidats")
    ressources = [(j, r) for j in jeux.values() for r in j["resources"]
                  if (r.get("format") or "").lower() == "csv"]
    trace(f"[INVENTAIRE] data.gouv.fr : {len(ressources)} ressources CSV, "
          f"{sum(1 for j, r in ressources if r['id'] + ':' + ((r.get('checksum') or {}).get('value') or r['id']) in entetes)} "
          "déjà examinées (cache)")
    resultat, vus = [], set()
    for n, (j, r) in enumerate(ressources, 1):
        if n % 50 == 0:
            trace(f"[PROGRESSION] en-têtes data.gouv.fr : {n} / {len(ressources)}")
            # sauvegarde régulière : une relance reprend où on en était
            with open(chemin_entetes, "w", encoding="utf-8") as f:
                json.dump(entetes, f)
        empreinte = (r.get("checksum") or {}).get("value") or r["id"]
        cle = r["id"] + ":" + empreinte
        if cle not in entetes:
            try:
                debut = decoder(http(r["url"], octets=4096))
                premiere = debut.splitlines()[0] if debut else ""
                cols = {c.strip().strip('"').upper() for c in re.split(r"[;,\t]", premiere)}
                entetes[cle] = cols >= COLONNES_SCDL
            except Exception:  # noqa: BLE001 (ressource inaccessible : comptée comme non SCDL)
                entetes[cle] = False
            time.sleep(PAUSE_S)
        if entetes[cle] and empreinte not in vus:
            vus.add(empreinte)
            org = (j.get("organization") or {}).get("name") or "?"
            org = (j.get("organization") or {}).get("name") or org
            resultat.append((r["url"], os.path.join(dossier_fichiers, f"{empreinte}.csv"),
                             f"data.gouv.fr — {org} — {r['title']}", org, f"{j['title']} / {r['title']}"))
    with open(chemin_entetes, "w", encoding="utf-8") as f:
        json.dump(entetes, f)
    trace(f"[INVENTAIRE] data.gouv.fr : {len(resultat)} fichiers SCDL distincts")
    return resultat


def fichiers_ods(cache, rafraichir):
    """Jeux au format SCDL du réseau OpenDataSoft, exportés en CSV."""
    catalogue = sous_dossier(cache, "opendatasoft", "catalogue")
    dossier_fichiers = sous_dossier(cache, "opendatasoft", "fichiers")
    jeux = {}
    for terme in ('"deliberations"', '"délibérations"', '"deliberation"'):
        decalage = 0
        while True:
            url = API_ODS + "?" + urllib.parse.urlencode({"where": terme, "limit": 100, "offset": decalage})
            d = json_cache(url, os.path.join(catalogue, f"{re.sub(r'\W+', '', normaliser(terme))}_{decalage}.json"), rafraichir)
            for j in d["results"]:
                jeux[j["dataset_id"]] = j
            decalage += 100
            if decalage >= min(d["total_count"], 1000):
                break
    resultat = []
    for ident, j in jeux.items():
        champs = {f["name"].lower() for f in j.get("fields", [])}
        if not {"coll_nom", "delib_objet"} <= champs:
            continue
        # nom court tiré de l'identifiant : les identifiants OpenDataSoft
        # dépassent parfois la longueur de chemin admise par Windows
        nom_fichier = hashlib.sha1(ident.encode("utf-8")).hexdigest()[:16]
        url = f"{API_ODS}/{urllib.parse.quote(ident)}/exports/csv?delimiter=%3B"
        # éditeur déclaré, sinon le portail d'origine (« jeu@portail »)
        editeur = j["metas"]["default"].get("publisher") or (ident.split("@")[1] if "@" in ident else "?")
        titre = j["metas"]["default"].get("title") or ident
        resultat.append((url, os.path.join(dossier_fichiers, f"{nom_fichier}.csv"),
                         f"OpenDataSoft — {editeur} — {titre}", editeur, f"{titre} ({ident})"))
    trace(f"[INVENTAIRE] OpenDataSoft : {len(jeux)} jeux candidats, {len(resultat)} au format SCDL")
    return resultat


# ---------------------------------------------------------------- recherche

def cibles_du_cas(cas, par_insee, deps, regs):
    """Collectivités où chercher un cas : [(niveau, libellé, reconnaitre)]
    où `reconnaitre(siren, nom_normalisé)` dit si une délibération est de
    cette collectivité."""
    cibles = []
    codes = [c.strip() for c in (cas.get("codes_insee") or "").split("|") if c.strip()]
    for code in codes:
        c = par_insee.get(code)
        if not c:
            continue
        nom = normaliser(c["nom"])
        cibles.append(("communal", c["nom"], lambda s, n, siren=c["siren"]: s == siren))
        # intercommunalité dont le nom contient celui de la commune
        # (« Fougères Agglomération », « Dinan Agglomération »)
        motif_ic = re.compile(rf"\b{re.escape(nom)}\b")
        cibles.append(("intercommunal", f"intercommunalité de {c['nom']}",
                       lambda s, n, m=motif_ic: bool(m.search(n)) and bool(
                           re.search(r"\b(communaute|agglo\w*|metropole|cc|ca)\b", n))))
        if c["dep"] in deps:
            nd = normaliser(deps[c["dep"]])
            motif_dep = re.compile(rf"\b{re.escape(nd)}\b(?! (atlantique|maritime|et |de haute|superieure))")
            cibles.append(("départemental", f"département {deps[c['dep']]}",
                           lambda s, n, m=motif_dep: "depart" in n and bool(m.search(n))))
        if c["reg"] in regs:
            nr = normaliser(regs[c["reg"]])
            cibles.append(("régional", f"région {regs[c['reg']]}",
                           lambda s, n, r=nr: "region" in n and r in n))
    # dédoublonnage des cibles (deux communes du même département)
    vues, uniques = set(), []
    for niveau, libelle, f in cibles:
        if libelle not in vues:
            vues.add(libelle)
            uniques.append((niveau, libelle, f))
    return uniques


def main():
    p = argparse.ArgumentParser(description="Recherche des cas connus dans les délibérations SCDL.")
    p.add_argument("--cas", default=os.path.join(DOSSIER_TRAVAIL, "inputs", "cas_sma.csv"))
    p.add_argument("--cache", default=os.path.join(DOSSIER_TRAVAIL, "cache"))
    p.add_argument("--sortie", default=os.path.join(DOSSIER_TRAVAIL, "outputs"))
    p.add_argument("--fenetre-jours", type=int, default=180,
                   help="délibérations retenues de N jours avant à N jours après la date du cas (défaut 180)")
    p.add_argument("--logs", default=os.path.join(DOSSIER_TRAVAIL, "logs"),
                   help="dossier du journal (défaut : logs/ du travail)")
    p.add_argument("--rafraichir", action="store_true", help="retélécharger catalogues et fichiers")
    args = p.parse_args()
    debut = time.monotonic()
    chemin_journal = ouvrir_journal(args.logs)
    trace(f"==== DÉBUT : chercher_cas_scdl.py (journal : {chemin_journal}) ====")
    trace(f"[OPTIONS] cas={args.cas} fenêtre=±{args.fenetre_jours} j cache={args.cache}")
    os.makedirs(args.cache, exist_ok=True)
    os.makedirs(args.sortie, exist_ok=True)

    cas_liste = lire_cas(args.cas)
    trace(f"[CAS] {len(cas_liste)} cas lus dans {args.cas}")
    par_siren, par_insee, deps, regs = referentiels(args.cache, args.rafraichir)
    trace(f"[RÉFÉRENTIELS] {len(par_insee)} communes, {len(deps)} départements, {len(regs)} régions")

    # cibles et termes de chaque cas
    noms_lieux = {normaliser(c["nom"]) for c in par_insee.values()}
    preparation = []
    for cas in cas_liste:
        d = lire_date(cas.get("date_cas"))
        preparation.append({
            "cas": cas, "date": d,
            "cibles": cibles_du_cas(cas, par_insee, deps, regs),
            "forts": noms_propres(cas, noms_lieux | {normaliser(x) for x in deps.values()}
                                  | {normaliser(x) for x in regs.values()}),
            "lignes": {}, "forts_trouves": [], "faibles_trouves": []})

    fichiers = fichiers_datagouv(args.cache, args.rafraichir) + fichiers_ods(args.cache, args.rafraichir)
    trace(f"[INVENTAIRE] {len(fichiers)} fichiers SCDL (data.gouv.fr et OpenDataSoft)")
    ecrire_index(fichiers)   # avant lecture : l'index liste aussi les fichiers à télécharger

    presentes = {}           # libellé de cible -> nombre de délibérations, toutes dates
    detail = []
    deja = set()             # (siren, DELIB_ID) déjà vus : même acte sur deux portails
    # collectivité d'une délibération (siren, nom normalisé) -> cibles des
    # cas qu'elle concerne, calculé une seule fois par collectivité : il y
    # a quelques milliers de collectivités pour deux millions de lignes
    correspondances = {}

    def cibles_de(siren, nom):
        cle = (siren, nom)
        if cle not in correspondances:
            correspondances[cle] = [(prep, niveau, lib) for prep in preparation
                                    for niveau, lib, reconnait in prep["cibles"] if reconnait(siren, nom)]
        return correspondances[cle]

    for i, (url, chemin, libelle, _producteur, _titre) in enumerate(fichiers, 1):
        try:
            fichier_cache(url, chemin, args.rafraichir)
        except Exception as e:  # noqa: BLE001 (fichier inaccessible : signalé, on continue)
            trace(f"[ÉCHEC] {libelle} : {e}")
            continue
        if i % 25 == 0:
            trace(f"[PROGRESSION] {i} / {len(fichiers)} fichiers lus")
        with open(chemin, "rb") as f:
            lignes = lire_csv(decoder(f.read()))
            for delib in lignes:
                siren = re.sub(r"\D", "", delib.get("COLL_SIRET", ""))[:9]
                nom = normaliser(delib.get("COLL_NOM"))
                concernes = cibles_de(siren, nom)
                if not concernes:
                    continue
                cle = (siren or nom, delib.get("DELIB_ID", "").strip())
                if cle in deja:          # même acte déjà lu sur un autre portail
                    continue
                deja.add(cle)
                d = lire_date(delib.get("DELIB_DATE"))
                objet = normaliser(delib.get("DELIB_OBJET"))
                faible = bool(CULTURE.search(objet) and ACTION.search(objet))
                for prep, niveau, lib_cible in concernes:
                    presentes[lib_cible] = presentes.get(lib_cible, 0) + 1
                    if prep["date"] and (d is None or abs((d - prep["date"]).days) > args.fenetre_jours):
                        continue
                    prep["lignes"][lib_cible] = prep["lignes"].get(lib_cible, 0) + 1
                    forts = [t for t in prep["forts"] if re.search(rf"\b{re.escape(t)}\b", objet)]
                    if forts or faible:
                        ligne = {"cas_id": prep["cas"].get("cas_id"), "force": "forte" if forts else "faible",
                                 "termes": ", ".join(forts), "niveau": niveau, "collectivite": delib.get("COLL_NOM"),
                                 "date": delib.get("DELIB_DATE"), "objet": (delib.get("DELIB_OBJET") or "")[:400],
                                 "url_acte": delib.get("DELIB_URL", ""), "fichier": libelle}
                        detail.append(ligne)
                        (prep["forts_trouves"] if forts else prep["faibles_trouves"]).append(ligne)

    ecrire_index(fichiers)   # tailles et dates des fichiers téléchargés pendant ce passage
    # sorties
    resultats = []
    for prep in preparation:
        cas = prep["cas"]
        couverture = []
        for niveau, lib, _ in prep["cibles"]:
            if lib in presentes:
                couverture.append(f"{niveau} : {lib} ({prep['lignes'].get(lib, 0)} dans la fenêtre)")
        if prep["forts_trouves"]:
            verdict = "trouvé (nom propre dans l'objet)"
        elif prep["faibles_trouves"]:
            verdict = "à relire (culture + subvention / annulation dans la fenêtre)"
        elif couverture:
            verdict = "collectivité publiée, cas non trouvé"
        else:
            verdict = "aucune collectivité du cas dans le SCDL"
        resultats.append({
            "cas_id": cas.get("cas_id"), "date_cas": cas.get("date_cas"), "communes": cas.get("communes"),
            "niveau_probable": cas.get("niveau_probable"), "acte_probable": cas.get("acte_probable"),
            "structure_ciblee": cas.get("structure_ciblee"), "termes_cherches": ", ".join(prep["forts"]),
            "verdict": verdict,
            # la commune elle-même publie-t-elle ses délibérations en SCDL ?
            "commune_dans_scdl": "oui" if any(n == "communal" and lib in presentes
                                              for n, lib, _ in prep["cibles"]) else "non",
            "collectivites_publiees": " | ".join(couverture),
            "nb_forts": len(prep["forts_trouves"]), "nb_faibles": len(prep["faibles_trouves"]),
            "objets_forts": " | ".join(f"{x['collectivite']} {x['date']} : {x['objet'][:150]}" for x in prep["forts_trouves"][:5]),
            "objets_faibles": " | ".join(f"{x['collectivite']} {x['date']} : {x['objet'][:150]}" for x in prep["faibles_trouves"][:5]),
        })
    for nom_fichier, lignes in (("cas_scdl_resultats.csv", resultats), ("cas_scdl_detail.csv", detail)):
        chemin = os.path.join(args.sortie, nom_fichier)
        with open(chemin, "w", encoding="utf-8-sig", newline="") as f:
            if lignes:
                w = csv.DictWriter(f, fieldnames=list(lignes[0].keys()), delimiter=";")
                w.writeheader()
                w.writerows(lignes)
        trace(f"[SORTIE] {chemin} ({len(lignes)} lignes)")
    compte = {}
    for r in resultats:
        compte[r["verdict"]] = compte.get(r["verdict"], 0) + 1
    for v, n in sorted(compte.items(), key=lambda x: -x[1]):
        trace(f"[BILAN] {n:3d} cas : {v}")
    trace(f"==== FIN : chercher_cas_scdl.py ({(time.monotonic() - debut) / 60:.1f} min) ====")
    return 0


if __name__ == "__main__":
    sys.exit(main())
