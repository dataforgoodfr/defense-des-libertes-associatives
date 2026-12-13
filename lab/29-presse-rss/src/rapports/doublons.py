"""Rapport « doublons_probables » : cas qui décrivent sans doute le même
événement (rapprochement d'enregistrements, sans apprentissage).

Un même événement (concert annulé, exposition décrochée...) est souvent
rapporté par plusieurs médias : chaque article retenu crée son propre
cas. Ce rapport propose les paires de cas qui se ressemblent assez pour
être des doublons, à faire valider par une personne. Il ne modifie RIEN
dans la base.

Méthode, en trois temps :

1. Préparation de chaque cas (cas à 0 « pas un cas » exclus) : textes
   de ses articles (titres, résumés du flux, début des pages), communes
   (codes INSEE) et départements, structure ciblée, date de référence
   (date du cas extraite, sinon date de publication du premier article,
   sinon date de création du cas), noms propres et passages de 5 mots
   (« shingles ») de ses textes.

2. Paires candidates (« blocage ») : comparer tous les cas entre eux
   coûterait trop cher et ferait ressortir des paires sans rapport. Une
   paire n'est comparée que si les deux cas ont au moins une clé
   commune parmi : une commune, la même structure ciblée, un nom propre
   RARE (peu de cas le citent : un nom d'élu ou de ministre cité
   partout ne compte pas), un passage de 5 mots rare. Plusieurs clés
   indépendantes : un cas dont la commune ou la date n'a pas été
   extraite peut quand même être rapproché par ses textes.

3. Score de la paire (0-100), somme d'indices pondérés (POIDS) :
   texte quasi identique (dépêche reprise par plusieurs médias), même
   structure ciblée, même commune ou même département, noms propres
   rares en commun, titres proches (cosinus TF-IDF), même type
   d'entrave, même secteur, dates proches. Deux indices contraires
   retirent des points : communes connues dans des départements
   différents, dates trop éloignées. Un champ absent d'un des deux cas
   ne donne ni bonus ni pénalité : il est signalé dans la colonne
   « données manquantes » (fiabilité de la paire).

Deux cas ont deux dates comparables : la date de référence et celle de
leur premier article. L'écart retenu est le plus PETIT des deux : les
articles d'une même affaire donnent tantôt la date du spectacle (avril
2027), tantôt aucune date (publication, septembre 2026).

Les groupes sont formés par LIEN MOYEN (grouper) : deux groupes sont
réunis si la MOYENNE des scores entre tous leurs cas atteint
REGLAGES["seuil_groupe"] (une paire non comparée compte 0). Un seul lien
fort ou douteux ne suffit donc plus à souder deux affaires, et une
affaire dont les paires sont moyennes (40 à 60) mais nombreuses est
réunie. Deux cas ne sont jamais mis dans le même groupe si (separes) :
  - une personne a jugé la paire « différent » ;
  - leurs dates sont à plus de REGLAGES["ecart_max_groupe"] jours
    (éditions successives d'un festival) ;
  - la collectivité qui décide n'est pas du même niveau (commune,
    département, région) : la Ville puis la Région qui retirent leur
    subvention au même festival sont deux affaires.
Une paire jugée « doublon » réunit toujours ses deux cas. Un cas
principal est proposé par groupe : un cas déjà validé (cas_avere = 1),
sinon le plus ancien.

Table cas_doublons (schéma v19) : chaque paire au seuil y est écrite
(une ligne par paire, cas_id_1 < cas_id_2), à chaque lancement :
score, indices (lisibles et en JSON), données manquantes, groupe et cas
principal proposé sont mis à jour ; une paire qui n'est plus au seuil
garde sa ligne avec au_seuil = 0. Les avis ne sont JAMAIS modifiés par
le rapport : avis + commentaire (relecture humaine, dans NocoDB) et
avis_auto + justification_auto (relecture automatique éventuelle). Ils
servent au calcul suivant : une paire jugée « différent » par une
personne sépare ses deux cas ; une paire jugée « doublon » les réunit
même sous le seuil. L'export ne reprend que les paires du dernier calcul
et celles qui portent un avis ou un commentaire. Le CSV reprend les avis déjà
donnés. Base antérieure à v19 : CSV seul, avec un avertissement.

Réglages (options de rapports_validation.py) : --seuil-doublon (score
minimal d'une paire listée, défaut 40), --fenetre-jours (écart de dates
au-delà duquel la paire est pénalisée, défaut 60). Les poids sont une
première version, à régler sur des paires validées.
"""

import csv
import json
import math
import os
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import UTC, date, datetime

from commun import base as BASE

# seuil : score minimal d'une paire listée ; seuil_groupe : score MOYEN
# minimal entre deux groupes pour les réunir (voir grouper) ;
# ecart_max_groupe : écart de dates (jours) au-delà duquel deux cas ne
# sont jamais dans le même groupe. Valeurs choisies le 13/12/2026 sur les
# 214 cas de l'export du 08/12.
REGLAGES = {"seuil": 40, "seuil_groupe": 40, "fenetre_jours": 60,
            "ecart_max_groupe": 180}
# version de la méthode, écrite avec chaque paire (cas_doublons.methode)
METHODE = "doublons v2.0"

# points apportés (ou retirés) par chaque indice
POIDS = {
    # deux cas sur le même article (même pre_source ou même page) : le
    # scoring les fusionne seul, sauf si plusieurs ont été validés ou
    # corrigés à la main (nlp_scoring.fusionner_cas_article) : décision
    # humaine, la paire est remontée en tête
    "même article": 100,
    "texte quasi identique": 60,   # >= 50 % de passages de 5 mots communs
    "texte très proche": 35,       # >= 20 %
    "même structure ciblée": 30,
    "même commune": 25,
    "même département": 8,
    "nom propre rare commun": 10,  # par nom, plafonné (MAX_NOMS)
    "titres proches": 20,          # multiplié par le cosinus des titres
    "même type d'entrave": 5,
    "même secteur": 5,
    "dates très proches": 10,      # <= 3 jours
    "dates proches": 5,            # <= 15 jours
    "départements différents": -25,
    "dates éloignées": -20,        # > fenetre_jours
}
MAX_NOMS = 3
# un nom propre ou un passage est « rare » s'il apparaît dans au plus
# RARE_MAX cas, ou dans au plus RARE_PART des cas si c'est plus grand
RARE_MAX, RARE_PART = 4, 0.01
# longueur maximale de texte de page lue par article (caractères)
LONGUEUR_PAGE = 4000
VIDES = {"", "(à préciser)"}



def sans_accents(texte):
    """Minuscules sans accents (comparaisons)."""
    texte = unicodedata.normalize("NFKD", texte or "")
    return "".join(c for c in texte if not unicodedata.combining(c)).lower()


def _mots_listes(texte):
    """Ensemble de mots écrits à la suite (séparés par des blancs),
    sans accents : les listes ci-dessous se lisent et se complètent
    plus facilement ainsi qu'en liste Python."""
    return frozenset(sans_accents(m) for m in texte.split())


# mots en majuscule initiale qui ne sont pas des noms propres
MOTS_OUTILS = _mots_listes("""
le la les l un une des de du d au aux a à et ou mais donc or ni car ce cet
cette ces il elle ils elles on nous vous je tu son sa ses leur leurs pour
par dans sur sous avec sans selon après avant depuis pendant contre entre
vers chez lors quand comme si alors puis ainsi enfin aussi encore même
lundi mardi mercredi jeudi vendredi samedi dimanche janvier février mars
avril mai juin juillet août septembre octobre novembre décembre france
français française monsieur madame mme m mr dr saint sainte
""")

MOTS_VIDES_TITRE = MOTS_OUTILS | _mots_listes("""
est sont été être a ont avait fait faire plus moins très tout tous toute
toutes qui que quoi dont où ne pas n se s y en
""")

_RE_MOT = re.compile(r"[\w'’-]+")
_RE_DATE_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_RE_DATE_FR = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
_RE_FIN_PHRASE = re.compile(r"[.!?:;«»\"()\[\]\n]")


def mots(texte):
    """Mots normalisés d'un texte (sans accents, minuscules)."""
    return [m.strip("'’-") for m in _RE_MOT.findall(sans_accents(texte))
            if m.strip("'’-")]


def normaliser_nom(nom):
    """Nom comparable : sans accents, sans articles ni ponctuation."""
    return " ".join(m for m in mots(nom) if m not in MOTS_OUTILS)


def lire_date(texte):
    """date d'un texte « AAAA-MM-JJ… » ou « JJ/MM/AAAA », sinon None."""
    texte = texte or ""
    m = _RE_DATE_ISO.search(texte)
    if m:
        a, mo, j = (int(x) for x in m.groups())
    else:
        m = _RE_DATE_FR.search(texte)
        if not m:
            return None
        j, mo, a = (int(x) for x in m.groups())
    try:
        return date(a, mo, j)
    except ValueError:
        return None


def departement(code_insee):
    """Département d'un code INSEE : 3 caractères outre-mer (97x), 2
    sinon (2A / 2B pour la Corse)."""
    code = (code_insee or "").strip()
    return code[:3] if code.startswith("97") else code[:2]


def noms_propres(texte):
    """Suites de mots à majuscule initiale qui ne commencent pas une
    phrase (« Barbara Butch », « Théâtre de la Ville ») : chaque suite
    complète et son dernier mot (souvent un nom de famille), normalisés.
    Particules (de, du, la...) admises au milieu d'une suite."""
    resultat = set()
    for phrase in _RE_FIN_PHRASE.split(texte or ""):
        jetons = _RE_MOT.findall(phrase)
        suite = []
        for i, jeton in enumerate(jetons):
            majuscule = jeton[:1].isupper() and i > 0
            particule = jeton.lower() in ("de", "du", "des", "la", "le", "d'", "l'")
            if (majuscule and sans_accents(jeton) not in MOTS_OUTILS) or (particule and suite):
                suite.append(jeton)
            else:
                _ajouter_suite(suite, resultat)
                suite = []
        _ajouter_suite(suite, resultat)
    return resultat


def _ajouter_suite(suite, resultat):
    """Ajoute une suite de noms propres (sans particule finale)."""
    while suite and suite[-1].lower() in ("de", "du", "des", "la", "le", "d'", "l'"):
        suite.pop()
    if not suite:
        return
    complet = normaliser_nom(" ".join(suite))
    if len(complet) >= 4:
        resultat.add(complet)
    dernier = normaliser_nom(suite[-1])
    if len(dernier) >= 4:
        resultat.add(dernier)


def shingles(texte, taille=5):
    """Empreintes des passages de `taille` mots consécutifs."""
    liste = [m for m in mots(texte) if len(m) > 1]
    return {hash(" ".join(liste[i:i + taille]))
            for i in range(len(liste) - taille + 1)}


# ------------------------------------------------------------------
# Lecture des cas
# ------------------------------------------------------------------

SQL_CAS = """
SELECT c.id, c.titre, c.date_cas, c.structure_ciblee, c.type_entrave,
       c.secteur, c.cas_avere, c.date_creation_utc
FROM cas c
WHERE c.cas_avere IS NULL OR c.cas_avere = 1
"""

SQL_ARTICLES = """
SELECT cs.cas_id, cs.url, m.nom,
       p.titre, p.contenu_rss, p.date_publication_utc,
       s.titre, substr(s.contenu, 1, ?), s.date_publication_page,
       p.id, s.id
FROM cas_sources cs
LEFT JOIN pre_sources p ON p.id = COALESCE(cs.pre_source_id,
    (SELECT MIN(p2.id) FROM pre_sources p2 WHERE p2.source_id = cs.source_id))
LEFT JOIN sources s ON s.id = COALESCE(cs.source_id, p.source_id)
LEFT JOIN fournisseur_source m ON m.id = COALESCE(cs.media_id, s.media_id, p.media_id)
"""

SQL_COMMUNES = """
SELECT cc.cas_id, co.code_insee, co.nom
FROM cas_communes cc JOIN communes co ON co.id = cc.commune_id
"""


SQL_AUTEURS = """
SELECT cas_id, nom FROM cas_auteurs WHERE auteur_type = 'Élu-e' AND id IN
    (SELECT MIN(id) FROM cas_auteurs GROUP BY cas_id)
"""

# niveau de la collectivité qui décide, lu dans le nom de l'auteur
# principal du cas (« mairie », « conseil départemental », « région »)
NIVEAUX = [("région", re.compile(r"\bregion")),
           ("département", re.compile(r"departement")),
           ("commune", re.compile(r"\bmairie|\bmaire\b|\bville\b|municipal"))]


def niveau_collectivite(nom):
    """« région », « département », « commune », ou "" si le nom de
    l'auteur ne le dit pas (nom de personne, parti...)."""
    nom = sans_accents(nom)
    return next((niveau for niveau, motif in NIVEAUX if motif.search(nom)), "")


def charger_cas(conn, tous=False):
    """{cas_id: dict} : champs du cas, textes de ses articles et
    indices dérivés (voir l'en-tête du module). tous=True : cas « pas
    un cas » compris (export des paires déjà calculées)."""
    cas = {}
    sql = SQL_CAS.split("WHERE")[0] if tous else SQL_CAS
    for (cid, titre, date_cas, structure, type_e, secteur, avere,
         creation) in conn.execute(sql):
        cas[cid] = {
            "id": cid, "titre": titre or "", "structure": structure or "",
            "type": type_e or "", "secteur": secteur or "",
            "avere": avere, "creation": creation or "",
            "date_cas": lire_date(date_cas), "dates_articles": [],
            "communes": {}, "medias": set(), "urls": [], "articles": set(),
            "titres": [titre or ""], "textes": [], "niveau": "",
        }
    for (cid, url, media, p_titre, p_resume, p_date, s_titre, s_texte,
         s_date, p_id, s_id) in conn.execute(SQL_ARTICLES, (LONGUEUR_PAGE,)):
        c = cas.get(cid)
        if c is None:
            continue
        c["urls"].append(url or "")
        # article : la page si elle est connue, sinon la pre_source ;
        # aucun pour une URL saisie à la main sans article en base
        if s_id or p_id:
            c["articles"].add(("source", s_id) if s_id else ("pre_source", p_id))
        if media:
            c["medias"].add(media)
        for t in (p_titre, s_titre):
            if t:
                c["titres"].append(t)
        c["textes"] += [t for t in (p_resume, s_texte) if t]
        d = lire_date(p_date) or lire_date(s_date)
        if d:
            c["dates_articles"].append(d)
    for cid, code, nom in conn.execute(SQL_COMMUNES):
        if cid in cas and code:
            cas[cid]["communes"][code] = nom
    for cid, nom in conn.execute(SQL_AUTEURS):
        if cid in cas:
            cas[cid]["niveau"] = niveau_collectivite(nom)
    for c in cas.values():
        _deriver(c)
    return cas


def _deriver(c):
    """Indices dérivés d'un cas : date de référence et son origine,
    départements, structure normalisée, noms propres, passages, mots
    des titres."""
    if c["date_cas"]:
        c["date"], c["origine_date"] = c["date_cas"], "date du cas"
    elif c["dates_articles"]:
        c["date"], c["origine_date"] = min(c["dates_articles"]), "publication"
    else:
        c["date"] = lire_date(c["creation"])
        c["origine_date"] = "création du cas" if c["date"] else ""
    c["departements"] = {departement(code) for code in c["communes"]}
    c["structure_norm"] = ("" if c["structure"] in VIDES
                           else normaliser_nom(c["structure"]))
    titres = " . ".join(c["titres"])
    c["noms"] = noms_propres(titres + " . " + " . ".join(c["textes"][:4]))
    c["shingles"] = set().union(*(shingles(t) for t in c["textes"])) \
        if c["textes"] else set()
    c["mots_titres"] = Counter(m for m in mots(titres)
                               if len(m) > 2 and m not in MOTS_VIDES_TITRE)


# ------------------------------------------------------------------
# Paires candidates et score
# ------------------------------------------------------------------

def _rares(cas, cle):
    """Valeurs « rares » d'un indice (noms, passages) : citées par peu
    de cas (voir RARE_MAX, RARE_PART)."""
    frequence = Counter(v for c in cas.values() for v in c[cle])
    limite = max(RARE_MAX, int(RARE_PART * len(cas)))
    return {v for v, n in frequence.items() if 2 <= n <= limite}


def paires_candidates(cas):
    """Paires (id1, id2) qui partagent au moins une clé de blocage :
    commune, structure ciblée, nom propre rare, passage rare."""
    index = defaultdict(set)
    noms_rares, passages_rares = _rares(cas, "noms"), _rares(cas, "shingles")
    for c in cas.values():
        for article in c["articles"]:
            index[("article", article)].add(c["id"])
        for code in c["communes"]:
            index[("commune", code)].add(c["id"])
        if c["structure_norm"]:
            index[("structure", c["structure_norm"])].add(c["id"])
        for nom in c["noms"] & noms_rares:
            index[("nom", nom)].add(c["id"])
        for passage in c["shingles"] & passages_rares:
            index[("passage", passage)].add(c["id"])
    paires = set()
    for ids in index.values():
        ids = sorted(ids)
        if len(ids) > 200:          # clé trop banale : pas un indice utile
            continue
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                paires.add((a, b))
    return paires, noms_rares


def _idf(cas):
    """Poids IDF des mots des titres, sur l'ensemble des cas."""
    df = Counter(m for c in cas.values() for m in c["mots_titres"])
    n = len(cas)
    return {m: math.log((n + 1) / (k + 1)) + 1 for m, k in df.items()}


def _cosinus(a, b, idf):
    """Cosinus TF-IDF de deux sacs de mots."""
    commun = set(a) & set(b)
    if not commun:
        return 0.0
    produit = sum(a[m] * b[m] * idf[m] ** 2 for m in commun)
    na = math.sqrt(sum((a[m] * idf[m]) ** 2 for m in a))
    nb = math.sqrt(sum((b[m] * idf[m]) ** 2 for m in b))
    return produit / (na * nb) if na and nb else 0.0


def ecart_dates(a, b):
    """Écart en jours entre deux cas : le plus petit entre l'écart des
    dates de référence et celui des premières publications ; None si
    aucune des deux n'est comparable."""
    ecarts = []
    if a["date"] and b["date"]:
        ecarts.append(abs((a["date"] - b["date"]).days))
    if a["dates_articles"] and b["dates_articles"]:
        ecarts.append(abs((min(a["dates_articles"]) - min(b["dates_articles"])).days))
    return min(ecarts) if ecarts else None


def scorer_paire(a, b, noms_rares, idf):
    """(score 0-100, indices [(libellé, points)], données manquantes)."""
    indices, manquantes = [], []
    if a.get("articles", set()) & b.get("articles", set()):
        indices.append(("même article", POIDS["même article"]))
    if a["shingles"] and b["shingles"]:
        recouvrement = (len(a["shingles"] & b["shingles"])
                        / min(len(a["shingles"]), len(b["shingles"])))
        if recouvrement >= 0.5:
            indices.append(("texte quasi identique", POIDS["texte quasi identique"]))
        elif recouvrement >= 0.2:
            indices.append(("texte très proche", POIDS["texte très proche"]))
    if a["structure_norm"] and b["structure_norm"]:
        if a["structure_norm"] == b["structure_norm"]:
            indices.append(("même structure ciblée", POIDS["même structure ciblée"]))
    else:
        manquantes.append("structure")
    if a["communes"] and b["communes"]:
        if set(a["communes"]) & set(b["communes"]):
            indices.append(("même commune", POIDS["même commune"]))
        elif a["departements"] & b["departements"]:
            indices.append(("même département", POIDS["même département"]))
        else:
            indices.append(("départements différents",
                            POIDS["départements différents"]))
    else:
        manquantes.append("commune")
    communs = a["noms"] & b["noms"] & noms_rares
    # un nom de famille seul (« butch ») ne compte pas en plus du nom
    # complet qui le contient (« barbara butch »)
    noms = sorted(n for n in communs
                  if not any(n != m and m.endswith(" " + n) for m in communs))
    if noms:
        indices.append((f"noms propres rares communs ({', '.join(noms[:MAX_NOMS])})",
                        POIDS["nom propre rare commun"] * min(len(noms), MAX_NOMS)))
    cos = _cosinus(a["mots_titres"], b["mots_titres"], idf)
    if cos >= 0.2:
        indices.append((f"titres proches ({cos:.2f})",
                        round(POIDS["titres proches"] * cos)))
    for champ, libelle in (("type", "même type d'entrave"), ("secteur", "même secteur")):
        if a[champ] not in VIDES and a[champ] == b[champ]:
            indices.append((libelle, POIDS[libelle]))
    ecart = ecart_dates(a, b)
    if ecart is not None:
        if ecart <= 3:
            indices.append((f"dates très proches ({ecart} j)", POIDS["dates très proches"]))
        elif ecart <= 15:
            indices.append((f"dates proches ({ecart} j)", POIDS["dates proches"]))
        elif ecart > REGLAGES["fenetre_jours"]:
            indices.append((f"dates éloignées ({ecart} j)", POIDS["dates éloignées"]))
    else:
        manquantes.append("date")
    score = max(0, min(100, sum(p for _, p in indices)))
    return score, indices, manquantes


# ------------------------------------------------------------------
# Groupes et rapport
# ------------------------------------------------------------------

def separes(a, b):
    """True si deux cas ne peuvent pas être la même affaire : dates trop
    éloignées, ou décision de deux collectivités de niveau différent."""
    ecart = ecart_dates(a, b)
    if ecart is not None and ecart > REGLAGES["ecart_max_groupe"]:
        return True
    return bool(a["niveau"] and b["niveau"] and a["niveau"] != b["niveau"])


def grouper(scores, incompatibles, doublons=()):
    """Groupes de cas par lien moyen : {cas_id: numéro de groupe},
    numérotés par taille décroissante.

    scores : {(a, b): score} de toutes les paires comparées, même sous le
    seuil ; incompatibles(a, b) : True si les deux cas ne doivent pas
    être réunis ; doublons : paires jugées « doublon », réunies d'abord.
    À chaque tour, les deux groupes dont la moyenne des scores est la
    plus haute sont réunis, tant qu'elle atteint le seuil de groupe."""
    membres, liens = {}, defaultdict(dict)     # liens : somme des scores
    for (a, b), score in scores.items():
        liens[a][b] = liens[b][a] = score
    for a, b in [*scores, *doublons]:
        membres[a], membres[b] = [a], [b]

    def reunir(a, b):
        membres[a] += membres.pop(b)
        for c, somme in liens.pop(b, {}).items():
            del liens[c][b]
            if c != a:
                liens[a][c] = liens[c][a] = liens[a].get(c, 0) + somme

    for paire in doublons:
        a, b = (next(g for g, m in membres.items() if x in m) for x in paire)
        if a != b:
            reunir(min(a, b), max(a, b))
    while True:
        possibles = [(-somme / (len(membres[a]) * len(membres[b])), a, b)
                     for a in liens for b, somme in liens[a].items() if a < b]
        for moyenne, a, b in sorted(possibles):
            if -moyenne < REGLAGES["seuil_groupe"]:
                return _numeroter(membres)
            if any(incompatibles(x, y) for x in membres[a] for y in membres[b]):
                # définitif : réunis à d'autres, ils resteraient incompatibles
                del liens[a][b], liens[b][a]
                continue
            reunir(a, b)
            break
        else:
            return _numeroter(membres)


def _numeroter(membres):
    """{cas_id: numéro} des groupes d'au moins deux cas, du plus grand
    au plus petit."""
    ordre = sorted((m for m in membres.values() if len(m) > 1),
                   key=lambda m: (-len(m), min(m)))
    return {x: n for n, m in enumerate(ordre, start=1) for x in m}


def cas_principal(ids, cas):
    """Cas principal proposé d'un groupe : validé (cas_avere = 1)
    d'abord, puis le plus ancien (identifiant le plus petit)."""
    return min(ids, key=lambda i: (cas[i]["avere"] != 1, i))


def date_proposee(cas_groupe):
    """Date commune proposée pour un groupe (ISO, ou "" sans date) : celle
    du mois le plus cité par les date_cas, puis du jour le plus cité dans
    ce mois. Une date_cas égale à la publication est souvent un repli
    (aucune date dans l'article) : écartée s'il en reste d'autres. Le 1er
    du mois (souvent « prévu en février ») cède à un jour précis. À
    égalité, la plus ancienne."""
    dates = [c["date_cas"] for c in cas_groupe if c["date_cas"]]
    precises = [c["date_cas"] for c in cas_groupe if c["date_cas"]
                and c["date_cas"] not in c["dates_articles"]]
    dates = precises or dates
    if not dates:
        return ""
    mois = Counter((d.year, d.month) for d in dates)
    retenu = min(mois, key=lambda m: (-mois[m], m))
    jours = Counter(d for d in dates if (d.year, d.month) == retenu)
    return min(jours, key=lambda d: (d.day == 1, -jours[d], d)).isoformat()


ENTETE = [
    "groupe", "cas_principal_propose", "score", "avis", "commentaire",
    "avis_auto", "indices",
    "donnees_manquantes", "cas_id_1", "cas_id_2", "titre_1", "titre_2",
    "date_1", "date_2", "origine_date_1", "origine_date_2",
    "communes_1", "communes_2", "structure_1", "structure_2",
    "validation_1", "validation_2", "medias_1", "medias_2",
    "url_1", "url_2"]


def _validation(avere):
    return {1: "avéré", 0: "pas un cas"}.get(avere, "à valider")


def table_doublons(conn):
    """True si la base a la table cas_doublons (schéma v19)."""
    return BASE.table_existe(conn, "cas_doublons")


def lire_avis(conn):
    """{(cas_id_1, cas_id_2): (avis, commentaire, avis_auto)} des paires
    déjà relues ; {} sans table cas_doublons."""
    if not table_doublons(conn):
        return {}
    return {(a, b): (avis or "", commentaire or "", auto or "")
            for a, b, avis, commentaire, auto in conn.execute(
                "SELECT cas_id_1, cas_id_2, avis, commentaire, avis_auto "
                "FROM cas_doublons WHERE avis IS NOT NULL "
                "OR avis_auto IS NOT NULL OR commentaire IS NOT NULL")}


def former_groupes(scores, avis, cas):
    """(groupes {cas_id: numéro}, paires jugées « doublon ») : scores de
    toutes les paires comparées, corrigés par les avis humains."""
    doublons = [cle for cle, (decision, _, _) in avis.items()
                if decision == "doublon" and cle[0] in cas and cle[1] in cas]
    differents = {cle for cle, (decision, _, _) in avis.items()
                  if decision == "différent"}

    def incompatibles(a, b):
        return (min(a, b), max(a, b)) in differents or separes(cas[a], cas[b])

    return grouper(scores, incompatibles, doublons), doublons


def groupe_commun(groupes, a, b):
    """Groupe de la paire si ses deux cas sont dans le même groupe,
    sinon None (paire à relire, ou jugée « différent »)."""
    g = groupes.get(a)
    return g if g is not None and g == groupes.get(b) else None


def enregistrer_paires(conn, retenues, groupes, membres, cas, paires_groupe):
    """Écrit les paires au seuil dans cas_doublons (insertion ou mise à
    jour du calcul ; avis jamais touchés). Les autres lignes passent à
    au_seuil = 0 ; celles jugées « doublon » gardent un groupe."""
    horodatage = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
    conn.execute("UPDATE cas_doublons SET au_seuil = 0, groupe = NULL, "
                 "cas_principal_propose = NULL")
    for a, b, score, indices, manquantes in retenues:
        groupe = groupe_commun(groupes, a, b)
        conn.execute(
            "INSERT INTO cas_doublons (cas_id_1, cas_id_2, groupe, "
            "cas_principal_propose, score, indices, indices_json, "
            "donnees_manquantes, methode, date_calcul_utc, au_seuil) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1) "
            "ON CONFLICT (cas_id_1, cas_id_2) DO UPDATE SET "
            "groupe = excluded.groupe, "
            "cas_principal_propose = excluded.cas_principal_propose, "
            "score = excluded.score, indices = excluded.indices, "
            "indices_json = excluded.indices_json, "
            "donnees_manquantes = excluded.donnees_manquantes, "
            "methode = excluded.methode, "
            "date_calcul_utc = excluded.date_calcul_utc, au_seuil = 1",
            (a, b, groupe,
             cas_principal(membres[groupe], cas) if groupe else None,
             score, " ; ".join(f"{lib} {p:+d}" for lib, p in indices),
             json.dumps([{"indice": lib, "points": p} for lib, p in indices],
                        ensure_ascii=False),
             ", ".join(manquantes), METHODE, horodatage))
    for a, b in paires_groupe:
        groupe = groupe_commun(groupes, a, b)
        conn.execute("UPDATE cas_doublons SET groupe = ?, "
                     "cas_principal_propose = ? WHERE cas_id_1 = ? "
                     "AND cas_id_2 = ? AND au_seuil = 0",
                     (groupe, cas_principal(membres[groupe], cas)
                      if groupe else None, a, b))
    conn.commit()


def rapport_doublons(conn, chemin_sortie, log=print):
    """chemin_sortie None : met seulement la table cas_doublons à jour.
    Sinon écrit aussi doublons_probables.csv (une ligne par paire au seuil, par
    groupe puis score décroissant) et la table cas_doublons (v19).
    Retourne (paires à 70 et plus, paires sous 70, lignes écrites)."""
    cas = charger_cas(conn)
    candidates, noms_rares = paires_candidates(cas)
    idf = _idf(cas)
    retenues, manques, scores = [], Counter(), {}
    for a, b in candidates:
        a, b = min(a, b), max(a, b)
        score, indices, manquantes = scorer_paire(cas[a], cas[b], noms_rares, idf)
        scores[(a, b)] = score
        if score >= REGLAGES["seuil"]:
            retenues.append((a, b, score, indices, manquantes))
            manques.update(manquantes)
    avis = lire_avis(conn)
    groupes, paires_groupe = former_groupes(scores, avis, cas)
    membres = defaultdict(list)
    for cid, g in groupes.items():
        membres[g].append(cid)
    # paires sans groupe (jugées « différent ») après les groupes
    retenues.sort(key=lambda r: (groupe_commun(groupes, r[0], r[1]) is None,
                                 groupes.get(r[0], 0), -r[2], r[0], r[1]))

    # chemin_sortie None : table seule (export_cas, qui écrit son propre
    # détail des paires : export_article_doublons.csv)
    if chemin_sortie:
        dossier = os.path.dirname(os.path.abspath(chemin_sortie))
        os.makedirs(dossier, exist_ok=True)
        with open(chemin_sortie, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(ENTETE)
            for a, b, score, indices, manquantes in retenues:
                ca, cb = cas[a], cas[b]
                groupe = groupe_commun(groupes, a, b)
                decision, commentaire, auto = avis.get((a, b), ("", "", ""))
                w.writerow([
                    groupe or "",
                    cas_principal(membres[groupe], cas) if groupe else "",
                    score, decision, commentaire, auto,
                    " ; ".join(f"{lib} {p:+d}" for lib, p in indices),
                    ", ".join(manquantes), a, b, ca["titre"], cb["titre"],
                    ca["date"] or "", cb["date"] or "",
                    ca["origine_date"], cb["origine_date"],
                    ", ".join(sorted(ca["communes"].values())),
                    ", ".join(sorted(cb["communes"].values())),
                    ca["structure"], cb["structure"],
                    _validation(ca["avere"]), _validation(cb["avere"]),
                    ", ".join(sorted(ca["medias"])), ", ".join(sorted(cb["medias"])),
                    (ca["urls"] or [""])[0], (cb["urls"] or [""])[0]])

    if table_doublons(conn):
        enregistrer_paires(conn, retenues, groupes, membres, cas, paires_groupe)
        relues = Counter(d for d, _, _ in avis.values() if d)
        log(f"[DOUBLONS] table cas_doublons : {len(retenues)} paire(s) au seuil "
            "écrite(s) (score de ressemblance, pas une probabilité) ; avis déjà "
            "donnés : " + (", ".join(
                f"{n} {d}" for d, n in relues.most_common()) or "aucun"))
    else:
        log("[AVERTISSEMENT] table cas_doublons absente (schéma < v19 : "
            "lancer maj_base.py) : CSV seul, avis non conservés")
    sans_commune = sum(1 for c in cas.values() if not c["communes"])
    sans_date = sum(1 for c in cas.values() if c["origine_date"] != "date du cas")
    log(f"[DOUBLONS] {len(cas)} cas comparés (cas « pas un cas » exclus), "
        f"{len(candidates)} paire(s) candidate(s), {len(retenues)} au seuil "
        f"{REGLAGES['seuil']}, {len(membres)} groupe(s) (score moyen d'au "
        f"moins {REGLAGES['seuil_groupe']} entre leurs cas, ou jugés « doublon »)")
    log(f"      cas sans commune extraite : {sans_commune} ; sans date du cas "
        f"(date de publication ou de création prise à la place) : {sans_date}")
    if retenues:
        log("      paires au seuil avec un champ manquant : " + ", ".join(
            f"{n} sans {champ}" for champ, n in manques.most_common()))
        tailles = Counter(len(m) for m in membres.values())
        log("      taille des groupes : " + ", ".join(
            f"{n} de {t} cas" for t, n in sorted(tailles.items())))
    sures = sum(1 for r in retenues if r[2] >= 70)
    return sures, len(retenues) - sures, len(retenues)


# ------------------------------------------------------------------
# Export de la table cas_doublons (rapport export_doublons)
# ------------------------------------------------------------------
#
# Une ligne par paire du dernier calcul (les paires d'anciens calculs
# restent dans la table, au_seuil = 0, mais ne sont exportées que si elles
# portent un avis ou un commentaire) : d'abord TOUTES les colonnes de la table
# cas_doublons, avec les mêmes noms et dans le même ordre (lues dans la
# table : une colonne ajoutée plus tard suit d'elle-même), puis les
# compléments : tranche de score, écart en jours et les champs des deux cas
# (titre, dates, communes, structure, type, motif, conséquence,
# secteur, auteurs, médias, URL, titres et extrait des articles).
# Deux fichiers : le CSV (relecture, tableur) et, à côté, un JSONL
# (un objet JSON par ligne et par paire : « dossier » complet, textes
# plus longs), prévu pour tester une relecture automatique : la
# question posée par paire, les indices du calcul, et l'avis humain
# comme réponse attendue quand il existe.

# longueur des extraits : CSV (un extrait par cas) et JSONL (par article)
EXTRAIT_CSV, EXTRAIT_JSON, ARTICLES_JSON = 600, 1500, 3

SQL_EXPORT = """
SELECT * FROM cas_doublons
WHERE au_seuil = 1 OR avis IS NOT NULL OR avis_auto IS NOT NULL
   OR commentaire IS NOT NULL
ORDER BY au_seuil DESC, score DESC, cas_id_1, cas_id_2
"""

CHAMPS_CAS_EXPORT = ["titre", "validation", "date", "origine_date",
                     "date_cas", "premiere_publication", "derniere_publication",
                     "type_entrave", "motif", "consequence", "secteur",
                     "structure", "structure_type", "communes", "departements",
                     "auteurs", "description", "origine", "niveau_donnees",
                     "date_creation_utc", "date_modification_utc",
                     "nb_articles", "medias", "urls", "titres_articles",
                     "extrait"]

# compléments, après les colonnes de la table
COMPLEMENTS_EXPORT = (["tranche_score", "ecart_jours", "taille_groupe",
                       "communes_communes", "medias_communs"]
                      + [f"{c}_{n}" for n in (1, 2) for c in CHAMPS_CAS_EXPORT])


def _complements(conn):
    """{cas_id: {motif, consequence, description, auteurs}} (champs que
    le calcul des paires n'utilise pas)."""
    comp = {cid: {"motif": m or "", "consequence": c or "",
                  "description": d or "", "date_cas": dc or "",
                  "structure_type": st or "", "origine": o or "",
                  "niveau_donnees": nd or "", "date_creation_utc": cr or "",
                  "date_modification_utc": mo or "", "auteurs": []}
            for cid, m, c, d, dc, st, o, nd, cr, mo in conn.execute(
                "SELECT id, motif, consequence, description, date_cas, "
                "structure_ciblee_type, origine, niveau_donnees, "
                "date_creation_utc, date_modification_utc FROM cas")}
    for cid, nom, typ, orientation in conn.execute(
            "SELECT a.cas_id, a.nom, a.auteur_type, o.nom FROM cas_auteurs a "
            "LEFT JOIN orientations o ON o.id = a.orientation_id ORDER BY a.id"):
        if cid in comp:
            comp[cid]["auteurs"].append(
                f"{nom or '?'} ({typ}{', ' + orientation if orientation else ''})")
    return comp


def tranche(score):
    """Tranche de score par dizaine (« 40-49 ») : sert à mesurer la part
    de vrais doublons par tranche une fois des paires relues."""
    bas = min(score // 10 * 10, 90)
    return f"{bas}-{bas + 9 if bas < 90 else 100}"


def _propre(texte, longueur):
    """Texte sur une ligne, coupé à longueur caractères."""
    texte = re.sub(r"\s+", " ", texte or "").strip()
    return texte if len(texte) <= longueur else texte[:longueur].rstrip() + " …"


def _dossier_cas(c, comp):
    """Champs d'un cas pour l'export (dict ; listes gardées pour le JSON)."""
    return {
        "titre": c["titre"], "validation": _validation(c["avere"]),
        "date": c["date"].isoformat() if c["date"] else "",
        "origine_date": c["origine_date"], "date_cas": comp.get("date_cas", ""),
        "premiere_publication": min(c["dates_articles"]).isoformat()
        if c["dates_articles"] else "",
        "derniere_publication": max(c["dates_articles"]).isoformat()
        if c["dates_articles"] else "",
        "type_entrave": c["type"],
        "motif": comp.get("motif", ""), "consequence": comp.get("consequence", ""),
        "secteur": c["secteur"], "structure": c["structure"],
        "structure_type": comp.get("structure_type", ""),
        "communes": [f"{nom} ({code})" for code, nom in sorted(c["communes"].items())],
        "departements": sorted(c["departements"]),
        "auteurs": comp.get("auteurs", []),
        "description": comp.get("description", ""),
        "origine": comp.get("origine", ""),
        "niveau_donnees": comp.get("niveau_donnees", ""),
        "date_creation_utc": comp.get("date_creation_utc", ""),
        "date_modification_utc": comp.get("date_modification_utc", ""),
        "nb_articles": len(c["urls"]), "medias": sorted(c["medias"]),
        "urls": c["urls"], "titres_articles": list(dict.fromkeys(c["titres"][1:])),
        "textes": [_propre(t, EXTRAIT_JSON) for t in c["textes"][:ARTICLES_JSON]],
    }


def export_doublons(conn, chemin_sortie, log=print, jsonl=True, cas_ids=None):
    """Écrit export_doublons.csv (une ligne par paire : les colonnes de
    cas_doublons telles quelles, puis les champs des deux cas) et export_doublons.jsonl (même
    contenu, un dossier JSON par paire, textes plus longs). jsonl=False :
    CSV seul ; cas_ids : seulement les paires dont un cas est dans cet
    ensemble (détail joint à export_cas). Retourne (paires avec avis
    humain, paires sans avis, lignes)."""
    if not table_doublons(conn):
        log("[ERREUR] table cas_doublons absente : lancer maj_base.py puis "
            "le rapport doublons_probables")
        return 0, 0, 0
    cas = charger_cas(conn, tous=True)
    comp = _complements(conn)
    chemin_jsonl = (os.path.splitext(chemin_sortie)[0] + ".jsonl" if jsonl
                    else os.devnull)
    os.makedirs(os.path.dirname(os.path.abspath(chemin_sortie)), exist_ok=True)
    avec_avis = lignes = 0
    avis_par_tranche = defaultdict(Counter)
    # cas de chaque groupe (taille du groupe d'une paire)
    membres_groupe = defaultdict(set)
    for g, a, b in conn.execute("SELECT groupe, cas_id_1, cas_id_2 FROM "
                                "cas_doublons WHERE groupe IS NOT NULL"):
        membres_groupe[g] |= {a, b}
    curseur = conn.execute(SQL_EXPORT)
    colonnes = [d[0] for d in curseur.description]
    with open(chemin_sortie, "w", encoding="utf-8-sig", newline="") as f, \
            open(chemin_jsonl, "w", encoding="utf-8") as fj:
        w = csv.writer(f, delimiter=";")
        w.writerow(colonnes + COMPLEMENTS_EXPORT)
        for valeurs in curseur:
            r = dict(zip(colonnes, valeurs, strict=True))
            a, b, score = r["cas_id_1"], r["cas_id_2"], r["score"]
            if a not in cas or b not in cas or (
                    cas_ids is not None and a not in cas_ids and b not in cas_ids):
                continue
            ca, cb = (_dossier_cas(cas[x], comp.get(x, {})) for x in (a, b))
            ecart = ecart_dates(cas[a], cas[b])
            ecart = "" if ecart is None else ecart
            ligne = ["" if v is None else v for v in valeurs]
            communes_communes = sorted(set(ca["communes"]) & set(cb["communes"]))
            medias_communs = sorted(set(ca["medias"]) & set(cb["medias"]))
            taille = len(membres_groupe.get(r["groupe"], ())) or ""
            ligne += [tranche(score), ecart, taille, " ; ".join(communes_communes),
                      " ; ".join(medias_communs)]
            for d in (ca, cb):
                for champ in CHAMPS_CAS_EXPORT:
                    if champ == "extrait":
                        ligne.append(_propre(" ".join(d["textes"][:1]), EXTRAIT_CSV))
                    elif champ == "urls":
                        ligne.append(" | ".join(d["urls"]))
                    elif isinstance(d[champ], list):
                        ligne.append(" ; ".join(d[champ]))
                    else:
                        ligne.append(d[champ])
            w.writerow(ligne)
            manquantes = r["donnees_manquantes"] or ""
            fj.write(json.dumps({
                "paire_id": r["id"],
                "question": "Les deux cas décrivent-ils le même événement "
                            "(même entrave, même lieu, même période) ? "
                            "Réponse : doublon, différent ou incertain.",
                "calcul": {"score": score, "tranche_score": tranche(score),
                           "au_seuil": r["au_seuil"], "ecart_jours": ecart,
                           "taille_groupe": taille or None,
                           "communes_communes": communes_communes,
                           "medias_communs": medias_communs,
                           "indices": json.loads(r["indices_json"] or "[]"),
                           "donnees_manquantes": [m for m in manquantes.split(", ") if m],
                           "groupe": r["groupe"],
                           "cas_principal_propose": r["cas_principal_propose"],
                           "methode": r["methode"], "date_calcul_utc": r["date_calcul_utc"]},
                "cas_1": {"id": a, **ca}, "cas_2": {"id": b, **cb},
                "avis_humain": {"avis": r["avis"], "commentaire": r["commentaire"],
                                "date": r["date_avis_utc"]},
                "avis_auto": {"avis": r["avis_auto"],
                              "justification": r["justification_auto"],
                              "moteur": r["moteur_avis_auto"],
                              "date": r["date_avis_auto_utc"]},
            }, ensure_ascii=False) + "\n")
            lignes += 1
            if r["avis"]:
                avec_avis += 1
                avis_par_tranche[tranche(score)][r["avis"]] += 1
    log(f"[EXPORT DOUBLONS] {os.path.basename(chemin_sortie)} : {lignes} "
        f"paire(s), dont {avec_avis} avec un avis "
        "humain" + (f" ; dossiers JSON : {chemin_jsonl}" if jsonl else ""))
    for t in sorted(avis_par_tranche):
        n = avis_par_tranche[t]
        total = sum(n.values())
        log(f"      score {t} : {total} avis, {n['doublon']} doublon(s) "
            f"({100 * n['doublon'] // total} %), {n['différent']} différent(s), "
            f"{n['incertain']} incertain(s)")
    return avec_avis, lignes - avec_avis, lignes
