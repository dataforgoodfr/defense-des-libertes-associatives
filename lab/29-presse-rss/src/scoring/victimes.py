"""
victimes.py v1.0 — victimes d'un cas (structure ciblée du brouillon)
====================================================================

DFG libertés culturelles. Repère dans un article les VICTIMES de
l'entrave : artistes et groupes suivis par le projet, et personnes
désignées par un métier du champ culturel (« le rappeur X », « la DJ
Y »). nlp_scoring s'en sert pour la structure ciblée du brouillon de
cas, et pour ne pas compter une victime parmi les auteurs de
l'entrave.

Reprise, sans changement de comportement, de l'ancien score par points
(ancien moteur_scoring.py, retiré du dépôt : historique git).

Méthode :
  * victimes connues (VICTIMES_CONNUES) : cherchées sur tout le texte ;
  * motif générique « métier + Nom » : cherché seulement dans la zone
    d'entêtes (titre + sous-titre, à défaut les 300 premiers
    caractères), pour limiter les faux positifs ;
  * un nom qui est un lieu détecté, un sigle, un mois, un département,
    une région ou un prénom courant seul n'est pas une victime.

Usage :
    from scoring import victimes as VICTIMES
    VICTIMES.extraire_victimes(texte, zone_entetes)   # "A; B" ou ""
"""

import re

VERSION = "v1.0"

# Artistes et groupes suivis par le projet : toujours des victimes
VICTIMES_CONNUES = ["Barbara Butch", "Médine", "Kneecap"]
# Communes cherchées en respectant la casse (« nice » n'est pas Nice) :
# un lieu détecté n'est jamais une victime
LIEUX_CONNUS = ["Grenoble", "Paris", "Lyon", "Marseille", "Toulouse",
                "Bordeaux", "Lille", "Nantes", "Strasbourg", "Rennes",
                "Nice", "Montpellier", "Villeurbanne", "Saint-Étienne",
                "Le Mans", "Le Havre", "Aix-en-Provence"]
# Communes homonymes d'un nom courant ou d'une marque : retenues
# seulement derrière une préposition de lieu (« à Orange »)
LIEUX_AMBIGUS = ["Orange"]

# lieu générique : « à Grenoble », « en France », « d'Orange »
_LIEU_RE = re.compile(
    r"(?:\b(?:à|en|près de)\s+|\bd')"
    r"(?P<lieu>[A-ZÉÀÇ][\wéèêàçûï'-]*)")

# « métier + Nom » : « la DJ X », « le rappeur Y », « le maire Z »
_PERSONNE_RE = re.compile(
    r"\b(?P<metier>DJ|maire|ministre|présidente?|députée?|sénatrice?|"
    r"s[ée]natrice?|rappeur|rappeuse|chanteur|chanteuse|groupe|artiste|"
    r"philosophe|élu(?:e)?|musicienne?|[ée]crivaine?|"
    r"metteu(?:r|se) en sc[èe]ne)\s+"
    r"(?P<nom>[A-ZÉÀÇ][\wéèêàçûï'-]*(?:\s+[A-ZÉÀÇ][\wéèêàçûï'-]*){0,2})")

# métiers qui font de la personne une VICTIME (les autres - maire,
# ministre, élu... - désignent plutôt un auteur de l'entrave)
METIERS_VICTIMES = {
    "dj", "rappeur", "rappeuse", "chanteur", "chanteuse", "groupe",
    "artiste", "philosophe", "musicien", "musicienne", "ecrivain",
    "ecrivaine", "metteur en scene", "metteuse en scene"}

# noms jamais retenus : sigles, plateformes, articles...
_NOMS_EXCLUS = {"RN", "LFI", "DJ", "AFP", "Reuters", "Queen", "Twitter",
                "Instagram", "TikTok", "Facebook", "SNCF", "PS", "PCF",
                "Le", "La", "Les", "Un", "Une", "Des", "L'", "Au", "En"}
# départements et régions, capturés par le motif « à/en X »
_NOMS_EXCLUS |= {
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
# prénoms courants capturés seuls (« d'Alexis »)
_NOMS_EXCLUS |= {
    "Alexis", "Alice", "Anne", "Arthur", "Bruno", "Camille", "Claire",
    "Éric", "Eric", "Étienne", "Etienne", "Emma", "Hugo", "Jean",
    "Jules", "Julien", "Louis", "Louise", "Marc", "Marie", "Michel",
    "Nicolas", "Paul", "Pierre", "Thibault", "Victor"}
_MOIS = {"janvier", "février", "mars", "avril", "mai", "juin", "juillet",
         "août", "septembre", "octobre", "novembre", "décembre"}

# fins de mots retirées d'un nom capturé trop large (participes :
# « Queen Prétextant » -> « Queen »)
_BOUT_PARTICIPE = re.compile(r"(?:ant|ent|[ée]e?s)$")


def _sans_accent(txt):
    """Minuscule sans accents (comparaison des métiers)."""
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


def _lieux(texte, zone):
    """Lieux détectés (en minuscules) : communes connues sur tout le
    texte, homonymes derrière une préposition, « à/en X » dans la
    zone d'entêtes. Servent seulement à écarter un lieu pris pour un
    nom de personne."""
    lieux = [ligne for ligne in LIEUX_CONNUS
             if re.search(r"\b" + re.escape(ligne) + r"\b", texte)]
    lieux += [ligne for ligne in LIEUX_AMBIGUS
              if re.search(r"(?:\b(?:[àÀ]|[dD]e|[sS]ur)\s+|\b[dD]')"
                           + re.escape(ligne) + r"\b", texte)]
    for m in _LIEU_RE.finditer(zone):
        cand = m.group("lieu").strip()
        if cand not in _NOMS_EXCLUS and cand.lower() not in _MOIS:
            lieux.append(cand)
    return {ligne.lower() for ligne in lieux}


def extraire_victimes(texte, zone_entetes=None):
    """Victimes de l'entrave citées dans le texte : au plus 3 noms
    joints par « ; », ou "" si aucune.

    texte : texte complet (titre + sous-titre + contenu) ;
    zone_entetes : titre (+ sous-titre) seul, où le motif générique
    « métier + Nom » est cherché (défaut : 300 premiers caractères)."""
    if not texte:
        return ""
    texte = " ".join(texte.split())
    zone = (zone_entetes or texte[:300]).strip()
    lieux = _lieux(texte, zone)
    victimes = [v for v in VICTIMES_CONNUES
                if re.search(r"\b" + re.escape(v) + r"\b", texte, re.I)]
    for m in _PERSONNE_RE.finditer(zone):
        if _sans_accent(m.group("metier") or "").strip() not in METIERS_VICTIMES:
            continue
        cand = _nettoyer_nom(m.group("nom").strip())
        if (cand and cand.lower() not in {v.lower() for v in victimes}
                and cand.lower() not in lieux
                and cand not in _NOMS_EXCLUS
                and cand.lower() not in _MOIS):
            victimes.append(cand)
    return "; ".join(victimes[:3])
