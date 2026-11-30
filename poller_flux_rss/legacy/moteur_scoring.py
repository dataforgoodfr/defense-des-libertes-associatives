# -*- coding: utf-8 -*-
"""
moteur_scoring.py v1.2 - moteur NLP + scoring du projet DFG
==========================================================

Extrait SANS MODIFICATION de poller_sources.py (heritage CSV) :
extraction regex (commune, acteur, action, evenement) + score
pondere de detection de cas (bareme 500, seuil_extraction 380).

v1.3 : motifs ancrés en début de mot (fonction ancrer : plus de
faux déclenchements « opéra » dans « coopération », « soirée »
dans « histoire », « élu » dans « celui »…), quelques motifs
fermés en fin de mot (opéra, soirée, élu, juge, groupe, acteur,
parti politique, extrême/ultra droite-gauche), « interromp » /
« interruption » ajoutés aux actions, communes connues cherchées
en respectant la casse et communes homonymes d'un nom courant
(« Orange ») retenues seulement derrière une préposition de lieu.

v1.2 : extraire_infos retourne en plus la clé « victimes »
(artistes suivis + métiers du champ victime capturés par le motif
générique) ; « acteurs » reste INCHANGÉ, les scores aussi — les
victimes servent à nlp_scoring v1.6 : structure_ciblee du brouillon
et cas_auteurs limités aux auteurs de l'entrave. Filtre renforcé
du champ commune : départements/régions et prénoms courants exclus
(« en Isère », « d'Alexis » ne sont plus des communes).

v1.1 : evaluer_cas collecte en plus, pour chaque critere matche,
LES VALEURS TROUVEES dans le texte (morceau matched par le motif,
communes pour le detecteur commune) -> cle « detail » du retour :
liste de (critere, valeurs "; "-joinnees). « criteres » (noms
seuls, ") "-joinnes dans extraire_cas) est INCHANGE pour
compatibilite ascendante (meme colonne scores.criteres).

Unique source de verite du moteur, partagee par :
  * nlp_scoring.py (scoring en base SQLite au poll/scrape + relance) ;
  * poller_sources.py (l'ancien pipeline CSV, pour compatibilite).

Reglages (a enrichir selon les besoins) : CONFIG ci-dessous
(listes lieux_connus, personnes_connues, motifs/criteres/poids,
liste noire, seuils). --sans-nlp (ou desactiver()) coupe tout.
"""

import os
import re
import sys
sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "commun"))
import journal as JOURNAL  # noqa: E402

VERSION = "v1.3"

NLP_ACTIF = True


def activer():
    global NLP_ACTIF
    NLP_ACTIF = True


def desactiver():
    global NLP_ACTIF
    NLP_ACTIF = False


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


CONFIG = {
    "extraction_infos": {
        "activer": True,
        # Communes détectées en priorité (insensible à la casse) ; les noms
        # composés (« Le Mans ») doivent être ici, le motif générique ne
        # prend qu'un seul mot
        # Recherche SENSIBLE à la casse (noms propres : « nice » ou
        # « orange » en minuscules ne sont pas des villes).
        "lieux_connus": ["Grenoble", "Paris", "Lyon", "Marseille",
                         "Toulouse", "Bordeaux", "Lille", "Nantes",
                         "Strasbourg", "Rennes", "Nice", "Montpellier",
                         "Villeurbanne", "Saint-Étienne", "Le Mans",
                         "Le Havre", "Aix-en-Provence"],
        # Communes homonymes d'un nom courant ou d'une marque
        # (« Orange » l'opérateur) : retenues seulement derrière une
        # préposition de lieu (« à Orange », « d'Orange », « de
        # Orange », « sur Orange »).
        "lieux_ambigus": ["Orange"],
        # Personnes et groupes suivis par le projet
        "personnes_connues": ["Barbara Butch", "Médine", "Kneecap",
                              "Civitas", "LFI", "RN", "La France insoumise",
                              "Rassemblement national"],
        # v1.2 : artistes/groupes suivis = VICTIMES (structure ciblée
        # du cas, pas auteurs de l'entrave) ; restent aussi extraites
        # dans « acteurs » pour compatibilité ascendante
        "victimes_connues": ["Barbara Butch", "Médine", "Kneecap"],
    },

    # Détection de cas par score pondéré (v20) : chaque critère matché
    # (au moins un motif trouvé dans le texte, insensible à la casse)
    # ajoute son poids ; score final 1-500 = bareme_max * (somme des
    # poids des critères matchés) / (somme des poids de tous les
    # critères). Un critère marqué "obligatoire" doit matcher, sinon le
    # score vaut 0 (pas un cas), quel que soit le reste. Les motifs sont
    # des regex (mots partiels acceptés : "annul" couvre
    # annulation/annulé/annule...) ; poids ajustables de 1 à 20 ;
    # listes enrichissables directement ici.
    # Les sous-données (commune, acteur, action, événement) ne sont
    # extraites que si score >= seuil_extraction ; le score et les
    # critères matchés sont toujours écrits dans les CSV (colonnes
    # « score cas » et « critères cas »).
    "scoring_cas": {
        "activer": True,
        "seuil_extraction": 380,   # 1-500 ; sous-données extraites au-delà
        "bareme_max": 500,
        # v26 : liste noire de mot-clés / regexp (insensible à la
        # casse) : motifs signalant un texte HORS sujet, qui n'est pas
        # un cas de libertés culturelles ; chaque motif trouvé
        # soustrait malus_liste_noire du score (minimum 0), et le
        # motif matché est tracé dans les critères (« liste noire :
        # ... »). À enrichir directement ici.
        "malus_liste_noire": 150,
        "liste_noire": ["sécurité routière", "stupéfiants"],
        # critères classés par pondération décroissante
        "criteres": [
            {"critère": "action", "poids": 20, "obligatoire": True,
             "motifs": ["annul", "intimid", "censur", "subvention",
                        "d[ée]programm", "provoqu", "interdi", "suspen",
                        "boycott", "menac", "agress", "attaqu",
                        "d[ée]nonc", "refus", "saccag", "d[ée]grad",
                        "empêch", "pressé de", "pression",
                        "interromp", "interruption",
                        # v22 : compléments fournis par l'utilisateur
                        # v24 : « appel », « soutien », « abandon »,
                        # « manifest » et « organisa » retirés (motifs
                        # trop larges : faux positifs sur des textes
                        # sans action réelle) ; « instrument »
                        # resserré en « instrumentalis »
                        "retir", "d[ée]plac", "agression",
                        "priv[ée]e?s? de\\b",
                        "s[ée]curit", "instrumentalis", "d[ée]nonce",
                        "tribunal", "condamn", "soup[cç]on",
                        "cibl[ée]", "r[ée]duir", "r[ée]duct", "subversion",
                        "critiqu", "profanation", "perturb", "pol[ée]miq",
                        "confront", "sabot",
                        "vis(?:e|é|ée|és|ées|ent)\\b", "relaxe",
                        "d[ée]l[ée]t[ée]re" , "expuls", "vandalism"]},
            {"critère": "contexte culture", "poids": 16,
             "motifs": ["culture", "culturel", "musique", "musical",
                        "\\brap\\b", "rappeu", "chanson", "th[ée][aâ]tre",
                        "cin[ée]ma", "\\bfilm", "livre", "litt[ée]rature",
                        "danse", "op[ée]ras?\\b", "artiste",
                        "cr[ée]ations?\\b(?! d'emplois?| d'entreprises?)",
                        "programmation", "spectacle vivant", "mus[ée]e",
                        "libert[ée] de (?:cr[ée]ation|programmation"
                        "|diffusion|l'art)", "concert"]},
            {"critère": "événement", "poids": 12,
             "motifs": ["concert", "spectacle", "festival", "op[ée]ras?\\b",
                        "pi[èe]ces?\\b(?! d'identit| justificati| jointe)",
                        "repr[ée]sentation", "projection",
                        "soir[ée]es?\\b", "culturel", "galas?\\b",
                        "conf[ée]rence",
                        "performance", "dj set", "exposition", "happening",
                        # v35 (inputs utilisateur) : libertés culturelles
                        "libert[ée] de cr[ée]ation",
                        "libert[ée] de programmation",
                        "observatoire de la libert[ée] de cr[ée]ation"]},
            {"critère": "acteur provocateur", "poids": 10,
             "motifs": ["maires?\\b", "adjoint", "[ée]lue?s?\\b",
                        "conseil municipal",
                        "d[ée]put", "ministre", "pr[ée]fet",
                        "association", "ultra[- ](?:droite|gauche)\\b",
                        "activiste", "militant",
                        "extrême droite", "\\bRN\\b", "\\bLFI\\b",
                        "catholique", "syndicat", "parquet", "police",
                        # v22 : compléments fournis par l'utilisateur
                        "partis? politiques?\\b",
                        "parti (?:socialiste|communiste)\\b",
                        "groupuscule", "pr[ée]fecture",
                        "r[ée]gion", "d[ée]partement", "juges?\\b",
                        "collectivit[ée]"]},
            {"critère": "groupe politique", "poids": 8,
             "motifs": ["\\bRN\\b", "Rassemblement national", "\\bLFI\\b",
                        "extr[êe]mes?[- ](?:droite|gauche)\\b",
                        "ultra[- ](?:droite|gauche)\\b", "gauche"]},
            {"critère": "acteur victime", "poids": 6,
             "motifs": ["chanteu", "rappeu", "artiste", "\\bDJ\\b",
                        "groupes?\\b(?! politiques?| parlementaires?"
                        "| scolaires?| de travail)",
                        "musicien", "compagnie", "organisateur",
                        "organisatrice", "programmateur", "metteu",
                        "com[ée]dien", "danseu", "[ée]crivain",
                        "cin[ée]aste", "libraire",
                        "acteurs?\\b(?! [ée]conomiques?| politiques?"
                        "| publics?| locaux| culturels?)", "actrices?\\b"]},
            {"critère": "commune", "poids": 7,
             # détectée par le moteur de lieux (lieux_connus + « à X »)
             # via extraire_infos : pas de motifs à lister
             "detecteur": "commune", "motifs": []},
        ],
    },
}

#   action   : annulation, provocation, interruption, censure...
#   événement: concert, spectacle, exposition...
# Heuristique volontairement simple et tunable : mieux vaut un champ
# rempli (à vérifier à la main) qu'un champ vide passé inaperçu.
# Valeurs multiples jointes par "; ".

# radical de mot -> action canonique (recherche insensible à la casse)
_ACTIONS = [
    (r"annul", "annulation"),
    (r"d[ée]programm", "déprogrammation"),
    (r"provoqu", "provocation"),
    (r"interromp", "interruption"),
    (r"censur", "censure"),
    (r"suspend", "suspension"),
    (r"interdi", "interdiction"),
    (r"boycott", "boycott"),
    (r"menac", "menaces"),
    (r"agress", "agression"),
    (r"critiqu", "critiques"),
    (r"pol[ée]miqu", "polémique"),
    (r"attaqu", "attaque"),
    (r"d[ée]nonc", "dénonciation"),
    (r"refus", "refus"),
    (r"d[ée]mission", "démission"),
    (r"plainte", "plainte"),
    # v26 : alignés sur les motifs d'action du scoring (inputs v22+)
    (r"intimid", "intimidation"),
    (r"retir", "retrait"),
    (r"sabot", "sabotage"),
    (r"profanation", "profanation"),
    (r"condamn", "condamnation"),
    (r"tribunal", "poursuite judiciaire"),
    (r"instrumentalis", "instrumentalisation"),
    (r"perturb", "perturbation"),
    (r"confront", "confrontation"),
]

# radical -> événement canonique
_EVENEMENTS = [
    (r"concert", "concert"),
    (r"spectacle", "spectacle"),
    (r"exposition", "exposition"),
    (r"festival", "festival"),
    (r"op[ée]ras?\b", "opéra"),
    (r"th[ée][aâ]tre|pi[èe]ce", "pièce de théâtre"),
    (r"repr[ée]sentation", "représentation"),
    (r"conf[ée]rence", "conférence"),
    (r"projection", "projection"),
    (r"\blivre\b|\bessai\b|\bouvrage\b|\broman\b", "publication"),
    (r"\bfilm", "film"),
    (r"\bgala\b", "gala"),
    # v26 : types d'événement impactés (inputs utilisateur)
    (r"soir[ée]e\b", "soirée"),
    (r"happening", "happening"),
    # v35 : alignés sur les motifs du critère événement (inputs v35)
    (r"libert[ée] de cr[ée]ation", "liberté de création"),
    (r"libert[ée] de programmation", "liberté de programmation"),
]

# lieu générique : "à Grenoble", "en France", "d'Orange" (un seul mot :
# les communes composées passent par lieux_connus ; les déterminants
# « Le », « La »... sont filtrés ensuite)
_LIEU_RE = re.compile(
    r"(?:\b(?:à|en|près de)\s+|\bd')"
    r"(?P<lieu>[A-ZÉÀÇ][\wéèêàçûï'-]*)")

# auteur générique : métier/civilité + Nom ("la DJ X", "le maire Y")
_AUTEUR_RE = re.compile(
    r"\b(?P<metier>DJ|maire|ministre|présidente?|députée?|sénatrice?|"
    r"s[ée]natrice?|rappeur|rappeuse|chanteur|chanteuse|groupe|artiste|"
    r"philosophe|élu(?:e)?|musicienne?|[ée]crivaine?|"
    r"metteu(?:r|se) en sc[èe]ne)\s+"
    r"(?P<auteur>[A-ZÉÀÇ][\wéèêàçûï'-]*(?:\s+[A-ZÉÀÇ][\wéèêàçûï'-]*){0,2})")

# v1.2 : métiers du motif générique qui font de la personne une
# VICTIME (clé « victimes ») et non un auteur de l'entrave
METIERS_VICTIMES = {
    "dj", "rappeur", "rappeuse", "chanteur", "chanteuse", "groupe",
    "artiste", "philosophe", "musicien", "musicienne", "ecrivain",
    "ecrivaine", "metteur en scene", "metteuse en scene"}

# signataire / acteur nommé : "par X", "de X", "signé X", "tribune de X"
_SIGNATAIRE_RE = re.compile(
    r"\b(?:par|de|sign[ée]e?(?: par)?|une tribune de|selon)\s+"
    r"(?P<auteur>[A-ZÉÀÇ][\wéèêàçûï'-]*(?:\s+[A-ZÉÀÇ][\wéèêàçûï'-]*)?)")

# noms exclus des extractions génériques (lieux/auteurs) :
# siglabels, groupes musicaux, plateformes... déjà couverts ou hors sujet
_NOMS_EXCLUS = {"RN", "LFI", "DJ", "AFP", "Reuters", "Queen", "Twitter",
                "Instagram", "TikTok", "Facebook", "SNCF", "PS", "PCF",
                "Le", "La", "Les", "Un", "Une", "Des", "L'", "Au", "En"}

# v1.2 : départements et régions — jamais des communes, mais le motif
# générique « à/en X » les capture (« en Isère », « dans le Morbihan »)
_DEPARTEMENTS_REGIONS = {
    "Ain", "Aisne", "Allier", "Alpes-de-Haute-Provence", "Hautes-Alpes",
    "Alpes-Maritimes", "Ardèche", "Ardennes", "Ariège", "Aube", "Aude",
    "Aveyron", "Bouches-du-Rhône", "Calvados", "Cantal", "Charente",
    "Charente-Maritime", "Cher", "Corrèze", "Corse-du-Sud", "Haute-Corse",
    "Côte-d'Or", "Côtes-d'Armor", "Creuse", "Deux-Sèvres", "Dordogne",
    "Doubs", "Drôme", "Eure", "Eure-et-Loir", "Essonne", "Finistère",
    "Gard", "Gers", "Gironde", "Hérault", "Ille-et-Vilaine", "Indre",
    "Indre-et-Loire", "Isère", "Jura", "Landes", "Loir-et-Cher", "Loire",
    "Haute-Loire", "Loire-Atlantique", "Loiret", "Lot", "Lot-et-Garonne",
    "Lozère", "Maine-et-Loire", "Manche", "Marne", "Haute-Marne",
    "Mayenne", "Meurthe-et-Moselle", "Meuse", "Morbihan", "Moselle",
    "Nièvre", "Nord", "Oise", "Orne", "Pas-de-Calais", "Puy-de-Dôme",
    "Pyrénées-Atlantiques", "Hautes-Pyrénées", "Pyrénées-Orientales",
    "Bas-Rhin", "Haut-Rhin", "Rhône", "Haute-Saône", "Saône-et-Loire",
    "Sarthe", "Savoie", "Haute-Savoie", "Seine-Maritime", "Seine-et-Marne",
    "Somme", "Tarn", "Tarn-et-Garonne", "Var", "Vaucluse", "Vendée",
    "Vienne", "Haute-Vienne", "Yonne", "Territoire de Belfort",
    "Yvelines", "Hauts-de-Seine", "Seine-Saint-Denis", "Val-de-Marne",
    "Val-d'Oise", "Auvergne-Rhône-Alpes", "Bourgogne-Franche-Comté",
    "Bretagne", "Centre-Val de Loire", "Corse", "Grand Est",
    "Hauts-de-France", "Île-de-France", "Normandie", "Nouvelle-Aquitaine",
    "Occitanie", "Pays de la Loire", "Provence-Alpes-Côte d'Azur",
    "Guadeloupe", "Martinique", "Guyane", "La Réunion", "Mayotte"}

# v1.2 : prénoms courants capturés par le motif « d'Alexis » —
# liste établie sans homonyme de commune française
_PRENOMS = {
    "Alexis", "Alice", "Anne", "Arthur", "Bruno", "Camille", "Claire",
    "Éric", "Eric", "Étienne", "Etienne", "Emma", "Hugo", "Jean",
    "Jules", "Julien", "Louis", "Louise", "Marc", "Marie", "Michel",
    "Nicolas", "Paul", "Pierre", "Thibault", "Victor"}

_NOMS_EXCLUS |= _DEPARTEMENTS_REGIONS | _PRENOMS
_MOIS = {"janvier", "février", "mars", "avril", "mai", "juin", "juillet",
         "août", "septembre", "octobre", "novembre", "décembre"}

# fins de mots à retirer d'un nom multi-mots capturé trop large
# (participes : « Queen Prétextant » -> « Queen » -> exclu ensuite)
_BOUT_PARTICIPE = re.compile(r"(?:ant|ent|[ée]e?s)$")

# sigle -> forme longue à retirer si le sigle est déjà présent
_SIGLES = {"RN": "Rassemblement national",
           "LFI": "La France insoumise"}


_ANCRE_DEBUT_MOT = r"(?<![\w])"


def ancrer(motif):
    """Ancre un motif en DÉBUT de mot : « annul » couvre annulé /
    annulation mais plus « réannulé », « op[ée]ra » ne matche plus
    à l'intérieur de « coopération ». Les motifs qui commencent
    déjà par une ancre (\\b, ^, groupe spécial) sont laissés tels
    quels. La FIN de mot reste libre (radicaux) sauf si le motif
    la fixe lui-même (\\b final)."""
    if motif.startswith(("\\b", "^", "(?")):
        return motif
    return _ANCRE_DEBUT_MOT + motif


def _sans_accent(txt):
    """Minuscule sans accents (comparaisons de métiers)."""
    t = (txt or "").lower()
    for a, sans in (("é", "e"), ("è", "e"), ("ê", "e"), ("à", "a"),
                    ("ç", "c"), ("ù", "u"), ("û", "u"), ("ï", "i"),
                    ("î", "i"), ("ô", "o")):
        t = t.replace(a, sans)
    return t


def _nettoyer_nom(cand):
    """Retire les mots de trop à droite d'un nom capturé."""
    mots = cand.split()
    while len(mots) > 1 and _BOUT_PARTICIPE.search(mots[-1]):
        mots.pop()
    return " ".join(mots)


def extraire_infos(texte, zone_entetes=None):
    """Extrait commune(s), acteur(s), action, événement et victimes
    d'un texte (v1.2 : « victimes » = artistes suivis + personnes au
    métier victime ; « acteurs » est inchangé).

    - `texte` : texte complet (titre + sous-titre + contenu, page ou RSS).
    - `zone_entetes` : titre (+ sous-titre) seul ; les expressions
      génériques (lieux "à + Nom", auteurs "métier + Nom", signataires)
      n'y sont cherchées que là pour limiter les faux positifs.
      Par défaut : les 300 premiers caractères de `texte`.

    Retourne un dict {communes, acteurs, action, événement} ; valeurs
    multiples jointes par "; ", champs vides si rien trouvé.
    """
    vides = {"communes": "", "acteurs": "", "action": "", "événement": "",
             "victimes": ""}
    cfg = CONFIG.get("extraction_infos", {})
    if (not NLP_ACTIF or not cfg.get("activer", True)
            or not texte):
        return vides
    texte = " ".join(texte.split())
    zone = (zone_entetes or texte[:300]).strip()

    # --- lieux : liste connue sur tout le texte, générique sur les entêtes
    lieux = []
    for lieu in cfg.get("lieux_connus", []):
        if re.search(r"\b" + re.escape(lieu) + r"\b", texte):
            lieux.append(lieu)
    # homonymes d'un nom courant ou d'une marque : seulement derrière
    # une préposition de lieu
    for lieu in cfg.get("lieux_ambigus", []):
        if re.search(r"(?:\b(?:[àÀ]|[dD]e|[sS]ur)\s+|\b[dD]')" + re.escape(lieu)
                     + r"\b", texte):
            lieux.append(lieu)
    for m in _LIEU_RE.finditer(zone):
        cand = m.group("lieu").strip()
        if (cand.lower() not in {l.lower() for l in lieux}
                and cand not in _NOMS_EXCLUS
                and cand.lower() not in _MOIS):
            lieux.append(cand)

    # --- auteur : personnes/groupes connus sur tout le texte, génériques
    # sur les entêtes ; un lieu détecté n'est pas un auteur
    auteurs = []
    for p in cfg.get("personnes_connues", []):
        if re.search(r"\b" + re.escape(p) + r"\b", texte, re.I):
            auteurs.append(p)
    noms_lieux = {l.lower() for l in lieux}
    for rex in (_AUTEUR_RE, _SIGNATAIRE_RE):
        for m in rex.finditer(zone):
            cand = _nettoyer_nom(m.group("auteur").strip())
            if (cand
                    and cand.lower() not in {a.lower() for a in auteurs}
                    and cand.lower() not in noms_lieux
                    and cand not in _NOMS_EXCLUS
                    and cand.lower() not in _MOIS):
                auteurs.append(cand)
    # consolidation : si le sigle est détecté, retirer la forme longue
    for sigle, longue in _SIGLES.items():
        if sigle in auteurs and longue in auteurs:
            auteurs.remove(longue)

    # --- victimes (v1.2) : personnes suivies + personnes au métier
    # victime du motif générique ; « acteurs » reste inchangé
    victimes = []
    for v in cfg.get("victimes_connues", []):
        if re.search(r"\b" + re.escape(v) + r"\b", texte, re.I):
            victimes.append(v)
    for m in _AUTEUR_RE.finditer(zone):
        metier = _sans_accent(m.group("metier") or "").strip().lower()
        if metier in METIERS_VICTIMES:
            cand = _nettoyer_nom(m.group("auteur").strip())
            if (cand
                    and cand.lower() not in {v.lower() for v in victimes}
                    and cand.lower() not in noms_lieux
                    and cand not in _NOMS_EXCLUS
                    and cand.lower() not in _MOIS):
                victimes.append(cand)

    # --- action et événement : d'abord sur les entêtes (titre/sous-titre),
    # c'est là que se joue l'information ; repli sur le début du texte
    # si les entêtes ne disent rien
    zone_bas = zone.lower()
    actions = [lbl for mot, lbl in _ACTIONS
               if re.search(ancrer(mot), zone_bas)]
    evenements = [lbl for mot, lbl in _EVENEMENTS
                  if re.search(ancrer(mot), zone_bas)]
    if not actions and not evenements:
        debut_bas = texte[:600].lower()
        actions = [lbl for mot, lbl in _ACTIONS
                   if re.search(ancrer(mot), debut_bas)]
        evenements = [lbl for mot, lbl in _EVENEMENTS
                      if re.search(ancrer(mot), debut_bas)]

    return {"communes": "; ".join(lieux),
            "acteurs": "; ".join(auteurs[:3]),
            "action": "; ".join(actions),
            "événement": "; ".join(evenements),
            "victimes": "; ".join(victimes[:3])}


def evaluer_cas(texte, infos=None):
    """Évalue le score de détection d'un cas (v20), de 1 à 500.

    Critères pondérés du CONFIG[\"scoring_cas\"] : un critère matche si
    au moins un de ses motifs (regex, insensible à la casse) est
    trouvé dans `texte` ; le critère « commune » (detecteur=commune)
    matche si extraire_infos a trouvé une commune (`infos`).
    v26 : la liste noire (CONFIG scoring_cas.liste_noire, ex. «
    sécurité routière », « stupéfiants ») soustrait malus_liste_noire
    du score par motif trouvé (jusqu'à 0 minimum) ; le motif pénalisant
    est ajouté aux critères (« liste noire : ... »).

    Retourne {\"score\": int, \"critères\": [noms des critères matchés]}.
    Score 0 si un critère obligatoire ne matche pas, si aucun critère
    ne matche, si --sans-nlp ou si le scoring est désactivé.
    """
    cfg = CONFIG.get("scoring_cas", {})
    vide = {"score": 0, "critères": [], "détail": []}
    if not NLP_ACTIF or not cfg.get("activer", True) or not texte:
        return vide
    criteres = cfg.get("criteres", [])
    if not criteres:
        return vide
    total = sum(c.get("poids", 0) for c in criteres)
    if total <= 0:
        return vide
    gagne, matches = 0, []
    detail = []            # v1.1 : [(critère, valeurs trouvées)]
    obligatoire_manque = False
    for crit in criteres:
        nom = crit.get("critère", "?")
        valeurs, matche = [], False
        if crit.get("detecteur") == "commune":
            communes = (infos or {}).get("communes") or ""
            if communes:
                matche = True
                valeurs = [v for v in communes.split("; ") if v]
        for motif in crit.get("motifs", []):
            try:
                m = re.search(ancrer(motif), texte, re.I)
                if m:
                    matche = True
                    # v1.1 : on ne s'arrête plus au 1er motif, on
                    # collecte TOUTES les valeurs trouvées
                    trouve = m.group(0).strip()
                    if trouve and trouve not in valeurs:
                        valeurs.append(trouve)
            except re.error:
                log(f"  [SCORING] motif invalide ignoré dans le critère "
                    f"« {crit.get('critère', '?')} » : {motif!r}",
                    file=sys.stderr)
        if matche:
            gagne += crit.get("poids", 0)
            matches.append(nom)
            detail.append((nom, "; ".join(valeurs)))
        elif crit.get("obligatoire"):
            obligatoire_manque = True
    if obligatoire_manque or not matches:
        return vide
    score = max(1, round(cfg.get("bareme_max", 500) * gagne / total))
    score = min(score, cfg.get("bareme_max", 500))
    # v26 : liste noire de mot-clés / regexp (insensible à la casse) :
    # motifs signalant un texte HORS sujet (ex. « sécurité routière »,
    # « stupéfiants ») ; chaque motif trouvé soustrait
    # malus_liste_noire (150 par défaut) du score, sans descendre sous
    # 0 ; le motif matché est ajouté aux critères pour tracer la
    # pénalité dans la colonne « critères cas » du CSV
    malus = cfg.get("malus_liste_noire", 150)
    for motif in cfg.get("liste_noire", []):
        try:
            if re.search(ancrer(motif), texte, re.I):
                score = max(0, score - malus)
                matches.append(f"liste noire : {motif}")
                detail.append(("liste noire", motif))
        except re.error:
            log(f"  [SCORING] motif de liste noire invalide ignoré : "
                f"{motif!r}", file=sys.stderr)
    return {"score": score, "critères": matches, "détail": detail}


def extraire_cas(texte, zone_entetes=None):
    """Extraction + scoring d'un cas (v20) : point d'entrée unique.

    Combine extraire_infos (commune(s), acteur(s), action, événement,
    lieux) et evaluer_cas (score pondéré). Les sous-données ne sont
    gardées que si le score atteint seuil_extraction du CONFIG ; le
    score et la liste des critères matchés (« ; »-joints) sont
    quant à eux toujours retournés.

    Retourne {\"score\", \"critères\", \"attributs\" (4 valeurs),
    \"cas_detecte\"} ; attributs vides si score < seuil.
    """
    cfg = CONFIG.get("scoring_cas", {})
    seuil = cfg.get("seuil_extraction", 0) if cfg.get("activer", True) else 0
    infos = extraire_infos(texte, zone_entetes)
    ev = evaluer_cas(texte, infos=infos)
    brut = [infos["communes"], infos["acteurs"],
            infos["action"], infos["événement"]]
    if not NLP_ACTIF or not cfg.get("activer", True):
        # extraction et scoring désactivés : attributs et score vides
        return {"score": "", "critères": "", "attributs": ["", "", "", ""],
                "cas_detecte": False, "détail": [],
                "victimes": infos.get("victimes", "")}
    if ev["score"] >= max(1, seuil):
        return {"score": ev["score"], "critères": "; ".join(ev["critères"]),
                "attributs": brut, "cas_detecte": True,
                "détail": ev.get("détail", []),
                "victimes": infos.get("victimes", "")}
    return {"score": ev["score"], "critères": "; ".join(ev["critères"]),
            "attributs": ["", "", "", ""], "cas_detecte": False,
            "détail": ev.get("détail", []),
            "victimes": infos.get("victimes", "")}

