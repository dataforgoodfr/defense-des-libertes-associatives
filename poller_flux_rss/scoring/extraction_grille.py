# -*- coding: utf-8 -*-
"""
extraction_grille.py v1.0 — extraction des champs de la grille des cas
=====================================================================

DFG libertés culturelles. Remplit, à partir du texte d'un article
(titre + résumé pour une pre_source, titre + texte de la page pour une
source), les champs de la grille d'un cas (cas/cas_entrave.py) :

  titre, description courte, date_cas, structure_ciblee +
  structure_ciblee_type (Artiste | Organisateur/ice), type_entrave,
  motif, consequence, secteur, auteurs (type, nom, orientation),
  communes (référentiel INSEE de la base),
  + indices complémentaires : œuvre, pays, départements/régions cités,
  signaux hors liste, suite judiciaire.

100 % règles : expressions régulières et lexiques pondérés, sans
apprentissage. Chaque champ reçoit une CONFIANCE :
  H (haute) : indice fort (dans le titre, ou nettement devant les
              autres valeurs possibles) ;
  M (moyenne) : indice net mais moins appuyé ;
  F (faible) : indice isolé ou valeur par défaut ;
  « » : rien trouvé (valeur « (à préciser) » pour les champs fermés).
nlp_scoring.py ne reporte dans un brouillon de cas que les valeurs de
confiance H ou M (CONFIANCE_MIN), les autres restent « (à préciser) ».

Classification (types d'entrave, motifs, conséquences, secteurs) :
chaque valeur de la grille a une liste de motifs pondérés ; la valeur
au plus gros total gagne (un motif trouvé aussi dans le titre compte
double). Règle de taxonomie retenue :
  - décision d'une AUTORITÉ (mairie, préfecture, ministère...) qui
    annule / interdit -> « Juridique et réglementaire » ;
  - pression, campagne, demande d'annulation par un TIERS ->
    « Symbolique et disqualification » (« demande l'interdiction »
    est réécrit en « fait pression » avant le classement du type).

Lexiques de classification, partis, personnes, festivals, pays et
villes étrangères : fichier externe config/lexiques_extraction.toml
(à compléter sans toucher au code) ; grandes communes et départements
restent embarqués ici ; les communes de la base
(table communes, import INSEE) sont utilisées en priorité pour
reconnaître une commune et retrouver son identifiant.

Point d'entrée : extraire(cible_type, titre, corps, date_publication,
url, communes) -> dict (voir sa documentation).
"""

import datetime as dt
import os
import re
import unicodedata
from collections import Counter, defaultdict

ICI = os.path.dirname(os.path.abspath(__file__))
from cas import cas_entrave as GRILLE  # vocabulaires de la grille
from commun import reglages as REGLAGES  # config/*.toml
from data_ref.orientations import ORIENTATIONS  # 17 orientations

VERSION = "v1.0"
LIBELLE = f"extraction_grille {VERSION}"
A_PRECISER = GRILLE.A_PRECISER
ORI_FAM = dict(ORIENTATIONS)          # libellé -> famille

# ---------------------------------------------------------------------------
# 1. Référentiels embarqués
# ---------------------------------------------------------------------------
# grandes communes et communes citées dans le corpus : servent au repli
# (mention d'une commune sans « à X » / « maire de X ») et quand le
# référentiel INSEE n'est pas importé dans la base
COMMUNES_FR = """
Paris Marseille Lyon Toulouse Nice Nantes Montpellier Strasbourg Bordeaux Lille Rennes Reims Toulon
Saint-Étienne Le_Havre Grenoble Dijon Angers Nîmes Villeurbanne Clermont-Ferrand Le_Mans Aix-en-Provence
Brest Tours Amiens Limoges Annecy Perpignan Boulogne-Billancourt Metz Besançon Orléans Rouen Mulhouse
Caen Nancy Argenteuil Montreuil Saint-Denis Roubaix Tourcoing Avignon Nanterre Créteil Poitiers Versailles
Pau Calais La_Rochelle Cannes Antibes Dunkerque Béziers Colmar Bourges Valence Quimper Ajaccio Bastia Troyes
Chambéry Niort Lorient Beauvais Vannes Saint-Nazaire Saint-Malo Cherbourg-en-Cotentin Laval Évreux Chartres
Blois Châteauroux Bourg-en-Bresse Laon Moulins Digne-les-Bains Gap Privas Charleville-Mézières Foix
Carcassonne Rodez Aurillac Angoulême Tulle Saint-Brieuc Guéret Périgueux Auch Lons-le-Saunier Mont-de-Marsan
Le_Puy-en-Velay Cahors Agen Mende Saint-Lô Châlons-en-Champagne Chaumont Bar-le-Duc Nevers Alençon Arras
Tarbes Vesoul Mâcon Melun Albi Montauban La_Roche-sur-Yon Épinal Auxerre Belfort Évry-Courcouronnes Bobigny
Cergy Basse-Terre Fort-de-France Cayenne Mamoudzou Saint-Pierre Bayonne Biarritz Anglet Arles Sète Narbonne
Castres Fréjus Hyères Grasse Menton Cagnes-sur-Mer Orange Carpentras Cavaillon Manosque Monteux Alès Vauvert
Uzès Bagnols-sur-Cèze Thionville Forbach Sarreguemines Lunéville Toul Verdun Hettange-Grande
Vandœuvre-lès-Nancy Saint-Dié-des-Vosges Haguenau Sélestat Montbéliard Dole Pontarlier Chalon-sur-Saône
Sens Beaune Vienne Bourgoin-Jallieu Villefranche-sur-Saône Roanne Annemasse Thonon-les-Bains Aix-les-Bains
Échirolles Saint-Martin-d'Hères Meylan Fontaine Voiron Bergerac Libourne Arcachon Dax Mérignac Pessac Millau
Colomiers Muret Lourdes Marmande Villeneuve-sur-Lot Saint-Gaudens Béthune Lens Liévin Hénin-Beaumont
Bruay-la-Buissière Grenay Valenciennes Douai Cambrai Maubeuge Saint-Quentin Soissons Compiègne Creil
Noisy-le-Sec Saint-Cloud Aubervilliers Ivry-sur-Seine Vitry-sur-Seine Clichy Rambouillet Mantes-la-Jolie
Poissy Vernon Allonnes Mayenne Ancenis Saint-Herblain Rezé Vertou Clisson Abbeville Bernay Ernée Fougères
Vitré Dinan Lannion Morlaix Concarneau Pont-l'Abbé Groix Carnac Sainte-Anne-d'Auray Vierzon Saumur Cholet
Chalonnes-sur-Loire Sablé-sur-Sarthe La_Flèche Montélimar Romans-sur-Isère Riom Vichy Montluçon Figeac
Uzeste Saint-Senoux Hennebont Quimperlé Bretoncelles Lisieux Dieppe Fécamp Saint-Quentin-en-Yvelines
Boulogne-sur-Mer Istres Martigues Aubagne La_Ciotat Salon-de-Provence Draguignan Saint-Raphaël
Villeneuve-d'Ascq Wattrelos Armentières Hazebrouck Maubeuge Charleville Sedan Épernay Saint-Dizier
Joué-lès-Tours Amboise Vendôme Romorantin-Lanthenay Dreux Montargis Gien Pithiviers Nogent-sur-Marne
Vincennes Ivry Pantin Saint-Ouen Gennevilliers Colombes Courbevoie Puteaux Rueil-Malmaison Issy-les-Moulineaux
Montrouge Malakoff Bagnolet Sevran Aulnay-sous-Bois Bondy Drancy Le_Blanc-Mesnil Champigny-sur-Marne
Saint-Maur-des-Fossés Sarcelles Garges-lès-Gonesse Pontoise Meaux Chelles Fontainebleau Étampes Corbeil-Essonnes
Massy Palaiseau Grigny Trappes Plaisir Sartrouville Houilles Le_Chesnay Saint-Germain-en-Laye Vélizy-Villacoublay
"""
# Lexiques et référentiels métier : fichier de configuration externe
# config/lexiques_extraction.toml (modifiable sans toucher au code).
# Chargés ici sous la forme utilisée par les extracteurs ;
# {AUTORITE} y est remplacé par le motif « autorite ».
_LEX = REGLAGES.charger("lexiques_extraction")
AUTORITE = _LEX["autorite"]


def _motif(m):
    """Motif du lexique avec {AUTORITE} remplacé par le motif des autorités."""
    return m.replace("{AUTORITE}", AUTORITE)


def _ponderes(table):
    """Table TOML {valeur: [{motif, poids}]} -> {valeur: [(motif, poids)]}."""
    return {valeur: [(_motif(e["motif"]), e["poids"]) for e in liste]
            for valeur, liste in table.items()}


TYPES_ENTRAVE = _ponderes(_LEX["types_entrave"])
MOTIFS = _ponderes(_LEX["motifs"])
SECTEURS = _ponderes(_LEX["secteurs"])
# (valeur, motif, priorité en cas d'égalité)
CONSEQUENCES = [(e["valeur"], _motif(e["motif"]), e["priorite"])
                for e in _LEX["consequences"]]
# signaux hors grille : (note, motif)
MOTIF_HORS_LISTE = [(e["note"], _motif(e["motif"])) for e in _LEX["motif_hors_liste"]]
CONSEQUENCE_HORS_LISTE = [(e["note"], _motif(e["motif"]))
                          for e in _LEX["consequence_hors_liste"]]
JUDICIAIRE = _LEX["judiciaire"]
# (motif, orientation, famille, sensible à la casse)
PARTIS = [(_motif(e["motif"]), e["orientation"], e["famille"], e["sensible_casse"])
          for e in _LEX["partis"]]
PERSONNES = dict(_LEX["personnes"])
FESTIVALS_CONNUS = list(_LEX["festivals"])
PAYS = list(_LEX["pays"])
VILLES_ETRANGERES = dict(_LEX["villes_etrangeres"])


DEPARTEMENTS = {
    "01": "Ain", "02": "Aisne", "03": "Allier", "04": "Alpes-de-Haute-Provence", "05": "Hautes-Alpes",
    "06": "Alpes-Maritimes", "07": "Ardèche", "08": "Ardennes", "09": "Ariège", "10": "Aube", "11": "Aude",
    "12": "Aveyron", "13": "Bouches-du-Rhône", "14": "Calvados", "15": "Cantal", "16": "Charente",
    "17": "Charente-Maritime", "18": "Cher", "19": "Corrèze", "21": "Côte-d'Or", "22": "Côtes-d'Armor",
    "23": "Creuse", "24": "Dordogne", "25": "Doubs", "26": "Drôme", "27": "Eure", "28": "Eure-et-Loir",
    "29": "Finistère", "30": "Gard", "31": "Haute-Garonne", "32": "Gers", "33": "Gironde", "34": "Hérault",
    "35": "Ille-et-Vilaine", "36": "Indre", "37": "Indre-et-Loire", "38": "Isère", "39": "Jura",
    "40": "Landes", "41": "Loir-et-Cher", "42": "Loire", "43": "Haute-Loire", "44": "Loire-Atlantique",
    "45": "Loiret", "46": "Lot", "47": "Lot-et-Garonne", "48": "Lozère", "49": "Maine-et-Loire",
    "50": "Manche", "51": "Marne", "52": "Haute-Marne", "53": "Mayenne", "54": "Meurthe-et-Moselle",
    "55": "Meuse", "56": "Morbihan", "57": "Moselle", "58": "Nièvre", "59": "Nord", "60": "Oise",
    "61": "Orne", "62": "Pas-de-Calais", "63": "Puy-de-Dôme", "64": "Pyrénées-Atlantiques",
    "65": "Hautes-Pyrénées", "66": "Pyrénées-Orientales", "67": "Bas-Rhin", "68": "Haut-Rhin",
    "69": "Rhône", "70": "Haute-Saône", "71": "Saône-et-Loire", "72": "Sarthe", "73": "Savoie",
    "74": "Haute-Savoie", "75": "Paris", "76": "Seine-Maritime", "77": "Seine-et-Marne", "78": "Yvelines",
    "79": "Deux-Sèvres", "80": "Somme", "81": "Tarn", "82": "Tarn-et-Garonne", "83": "Var", "84": "Vaucluse",
    "85": "Vendée", "86": "Vienne", "87": "Haute-Vienne", "88": "Vosges", "89": "Yonne",
    "90": "Territoire de Belfort", "91": "Essonne", "92": "Hauts-de-Seine", "93": "Seine-Saint-Denis",
    "94": "Val-de-Marne", "95": "Val-d'Oise", "2A": "Corse-du-Sud", "2B": "Haute-Corse",
    "974": "La Réunion",
}
REGIONS = ["Île-de-France", "Ile-de-France", "Grand Est", "Hauts-de-France", "Normandie", "Bretagne",
           "Pays de la Loire", "Pays-de-la-Loire", "Centre-Val de Loire", "Bourgogne-Franche-Comté",
           "Nouvelle-Aquitaine", "Occitanie", "Auvergne-Rhône-Alpes", "Provence-Alpes-Côte d'Azur",
           "PACA", "Paca", "Corse", "Alsace", "Lorraine"]



MOIS = {"janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
        "juillet": 7, "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11,
        "décembre": 12, "decembre": 12}
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]

# ---------------------------------------------------------------------------
# 2. Lexiques de classification (valeurs de la grille, cas_entrave.py)
# ---------------------------------------------------------------------------


VERBES_ACTION = r"annul\w*|d[ée]programm\w*|retir\w*|interdi\w*|suspend\w*|supprim\w*|censur\w*|refus\w*|perturb\w*|interromp\w*|sabot\w*|menac\w*|r[ée]sili\w*|ferm\w*|demand\w* l'annulation|veu\w+ faire annuler|appel\w* au boycott|exig\w*|priv\w*|sanctionn\w*|cibl\w*|pris pour cible"
DECLENCHEUR = re.compile(r"annul|d[ée]programm|interdi|censur|retir|suspend|supprim|perturb|interromp|sabot|menac|"
                     r"pression|boycott|vandalis|d[ée]grad|agress|refus|empêch|r[ée]sili|priv[ée]", re.I)

# ---------------------------------------------------------------------------
# 3. Utilitaires texte
# ---------------------------------------------------------------------------
MAJ = "A-ZÀÂÄÇÉÈÊËÎÏÔÖÙÛÜŒ"
MIN = "a-zàâäçéèêëîïôöùûüœ"
NOM_PROPRE = rf"(?:(?:Le|La|Les|L')\s?)?[{MAJ}][{MIN}{MAJ}'’]+(?:-(?:[{MIN}]+-)*[{MAJ}{MIN}][{MIN}{MAJ}'’]+)*(?:\s(?:sur|sous|en|lès)[- ][{MAJ}][{MIN}'’-]+)?"
STOP_LIEUX_BASE = {"France", "RN", "LFI", "Israël", "Gaza", "Palestine", "Europe", "État", "Etat", "Netflix",
              "Instagram", "Facebook", "Meta", "Queen", "Rock", "Culture", "Cultura", "Ouest", "Libération",
              "Le Monde", "La Région", "Région", "Département", "Mairie", "Ville", "Le Figaro", "L'Humanité",
              "Mediapart", "Télérama", "Marianne", "Paris Match"} | {j.capitalize() for j in JOURS} | {m.capitalize() for m in MOIS}
STOP_LIEUX = STOP_LIEUX_BASE | (set(DEPARTEMENTS.values()) - {"Paris", "Mayenne", "Vienne"}) | set(REGIONS) | set(PAYS)


def normaliser_texte(s):
    """Texte normalisé : apostrophe droite, espaces insécables et
    multiples ramenés à un espace simple."""
    s = "" if s is None else str(s)
    s = s.replace("’", "'").replace(" ", " ").replace(" ", " ")
    return re.sub(r"\s+", " ", s).strip()


def sans_accents(s):
    """Texte sans accents (« été » -> « ete »)."""
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def nettoyer_titre(t):
    """Titre sans le nom du média ajouté en fin (« Titre - Le Monde »)."""
    # Google News : "Titre - Média" ; ActuaLitté : "Titre - ActuaLitté.com"
    return re.sub(r"\s+[-|–]\s+[^-|–]{2,45}$", "", t).strip()


def phrases(texte):
    """Découpe en phrases (fin de phrase suivie d'une majuscule, d'un
    chiffre ou d'un guillemet) ; les fragments de 3 caractères au plus
    sont ignorés."""
    parts = re.split(r"(?<=[.!?…])\s+(?=[«\"A-ZÀ-Ý0-9])", texte)
    return [p.strip() for p in parts if len(p.strip()) > 3]


def score_lexique(texte, lexique, titre=""):
    """Total pondéré de chaque valeur d'un lexique {valeur: [(motif,
    poids)]} : poids × occurrences dans le texte (3 au plus), plus le
    poids une fois de plus si le motif est aussi dans le titre.
    Retourne un Counter {valeur: total}."""
    totaux = Counter()
    for label, pats in lexique.items():
        for pat, w in pats:
            n = len(re.findall(pat, texte, re.I))
            nt = len(re.findall(pat, titre, re.I)) if titre else 0
            if n:
                totaux[label] += w * min(n, 3) + w * min(nt, 1)
    return totaux


def confiance_des_totaux(totaux, seuil_fort=8):
    """(valeur gagnante, confiance, seconde valeur proche) d'après les
    totaux de score_lexique : H si le total atteint `seuil_fort` et dépasse
    1,5 fois le suivant, M si le total atteint 4, sinon F ; la seconde
    valeur est donnée si son total vaut au moins la moitié du premier."""
    if not totaux:
        return "", "", ""
    (l1, s1), *rest = totaux.most_common()
    s2 = rest[0][1] if rest else 0
    conf = "H" if s1 >= seuil_fort and s1 >= 1.5 * max(s2, 1) else ("M" if s1 >= 4 else "F")
    second = rest[0][0] if rest and s2 >= 0.5 * s1 else ""
    return l1, conf, second



def texte_de_l_url(url):
    """Mots lisibles du chemin d'une URL (segments à tirets, sans
    identifiants numériques) : texte de repli d'une source sans contenu."""
    path = re.sub(r"^https?://[^/]+", "", url or "").split("?")[0]
    words = []
    for seg in path.split("/"):
        seg = re.sub(r"\.(html?|php)$", "", seg)
        seg = re.sub(r"[_-][0-9a-f]{6,}(?:-[0-9a-f]{3,})*$", "", seg, flags=re.I)  # ids
        seg = re.sub(r"[_-]\d{5,}.*$", "", seg)
        if re.fullmatch(r"[\d-]+", seg) or len(seg) < 4 or "-" not in seg:
            continue
        words.append(seg.replace("-", " ").replace("_", " "))
    return normaliser_texte(" ".join(words))


# ---------------------------------------------------------------------------
# 4. Extraction de la date
# ---------------------------------------------------------------------------
def lire_date_publication(s):
    """Date de publication : « AAAA-MM-JJ ... » (base) ou « JJ/MM/AAAA »
    (exports CSV) ; None si absente ou illisible."""
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return dt.datetime.strptime(str(s or "")[:10], fmt).date()
        except ValueError:
            continue
    return None


def date_de_l_url(url):
    """Date de publication lue dans l'URL (/2026/08/25/, 20260825,
    -25-08-2026-), ou None."""
    m = re.search(r"/(20\d{2})/(\d{2})/(\d{2})/", url or "") or re.search(r"[-_/](20\d{2})(\d{2})(\d{2})[_-]", url or "")
    if m:
        try:
            return dt.date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return None
    m = re.search(r"-(\d{2})-(\d{2})-(20\d{2})-", url or "")  # Le Parisien : -25-08-2026-
    if m:
        try:
            return dt.date(int(m[3]), int(m[2]), int(m[1]))
        except ValueError:
            return None
    return None


def extraire_date(texte, phrases_action, date_pub):
    """Renvoie (date ISO, confiance, origine)."""
    cands = []
    mois = "|".join(MOIS)
    for m in re.finditer(rf"\b(?:(?:{'|'.join(JOURS)})\s+)?(1er|\d{{1,2}})\s+({mois})(?:\s+(20\d{{2}}))?", texte, re.I):
        d, mo, y = (1 if m[1] == "1er" else int(m[1])), MOIS[m[2].lower()], m[3]
        if y:
            year = int(y)
        elif date_pub:  # année manquante : la plus proche de la date de publication
            year = min((date_pub.year - 1, date_pub.year, date_pub.year + 1),
                       key=lambda yy: abs((dt.date(yy, mo, min(d, 28)) - date_pub).days))
        else:
            continue
        try:
            dd = dt.date(year, mo, d)
        except ValueError:
            continue
        in_trig = any(m[0] in s for s in phrases_action)
        cands.append((dd, "H" if in_trig else "M", "date explicite"))
    for m in re.finditer(r"\b(\d{1,2})/(\d{1,2})/(20\d{2})\b", texte):
        try:
            cands.append((dt.date(int(m[3]), int(m[2]), int(m[1])), "M", "date numérique"))
        except ValueError:
            pass
    if cands:
        cands.sort(key=lambda c: (c[1] != "H", abs((c[0] - date_pub).days) if date_pub else 0))
        c = cands[0]
        return c[0].isoformat(), c[1], c[2]
    if date_pub:
        m = re.search(rf"\b({'|'.join(JOURS)})\b(?:\s+(dernier|prochain|soir|matin))?", texte, re.I)
        if m:
            target = JOURS.index(m[1].lower())
            delta = (date_pub.weekday() - target) % 7
            dd = date_pub + dt.timedelta(days=(7 - delta) % 7) if (m[2] or "").lower() == "prochain" else date_pub - dt.timedelta(days=delta)
            return dd.isoformat(), "M", f"jour relatif ({m[0]})"
        if re.search(r"\bhier\b", texte, re.I):
            return (date_pub - dt.timedelta(days=1)).isoformat(), "M", "hier"
        return date_pub.isoformat(), "F", "date de publication"
    return "", "", ""



# ---------------------------------------------------------------------------
# 5. Communes, lieux, structure, œuvre, auteurs, titre et description
# ---------------------------------------------------------------------------
def cle_commune(nom):
    """Clé de comparaison : sans accents, minuscules, tirets et
    apostrophes neutralisés (« Saint-Étienne » = « saint etienne »)."""
    s = sans_accents(nom or "").lower().replace("'", " ").replace("-", " ")
    return re.sub(r"\s+", " ", s).strip()


class ReferentielCommunes:
    """Communes reconnues par l'extraction.

    lignes : [(id, code_insee, nom)] de la table communes (peut être
    vide : seules les communes embarquées sont alors reconnues, sans
    identifiant). Le département d'une commune est déduit de son code
    INSEE (2 premiers caractères, 3 pour l'outre-mer) et sert à
    départager les homonymes quand le texte cite un département."""

    def __init__(self, lignes=()):
        embarquees = {n.replace("_", " ") for n in COMMUNES_FR.split()}
        self.repli = {sans_accents(n).lower(): n for n in embarquees}
        self.fr = dict(self.repli)
        self.ids = defaultdict(list)      # clé -> [(id, code, département)]
        for ident, code, nom in lignes:
            if not nom:
                continue
            self.fr.setdefault(sans_accents(nom).lower(), nom)
            code = code or ""
            dep = code[:3] if code.startswith("97") else code[:2]
            self.ids[cle_commune(nom)].append((ident, code, dep))
        self.etr = {sans_accents(k).lower(): (k, v)
                    for k, v in VILLES_ETRANGERES.items()}

    @classmethod
    def depuis_base(cls, conn):
        return cls(conn.execute("SELECT id, code_insee, nom FROM communes"))

    def lookup(self, name, repli=False):
        """(nom canonique, pays) si le nom est une commune connue ;
        repli=True : seulement les communes embarquées (évite de
        prendre un mot courant pour une petite commune homonyme)."""
        table = self.repli if repli else self.fr
        k = sans_accents(name).lower()
        if k in table:
            return table[k], "France"
        if k in self.etr:
            return self.etr[k]
        k2 = re.sub(r"^(le|la|les|l')\s?", "", k)  # « à La Rochelle »
        if k2 in table:
            return table[k2], "France"
        pref = [v for kk, v in table.items() if kk.startswith(k + "-")]
        if len(pref) == 1 and len(k) >= 4:  # « Sablé » -> Sablé-sur-Sarthe
            return pref[0], "France"
        return None, None

    def identifiants(self, nom, territoire=""):
        """([id de la table communes], note). Homonymes : départagés
        par un département cité (« Isère (38) ») ; sinon tous gardés
        avec une note (la relecture tranchera)."""
        lst = self.ids.get(cle_commune(nom), [])
        if len(lst) <= 1:
            return [i for i, _, _ in lst], ""
        deps = set(re.findall(r"\((\w{2,3})\)", territoire or ""))
        retenus = [i for i, _, d in lst if d in deps]
        if len(retenus) == 1:
            return retenus, ""
        return [i for i, _, _ in lst], "homonymes : " + ", ".join(
            c for _, c, _ in lst[:6])


def extraire_commune(titre, texte, communes, mode_url=False):
    """Lieu principal de l'article -> (commune, pays, confiance, trois
    meilleures candidates « A;B;C »). Indices par force décroissante :
    « maire de X », dateline « X : ... », « à X », simple mention d'une
    grande commune connue. mode_url : texte tiré de l'URL (minuscules).
    Retourne quatre chaînes vides si rien n'est trouvé."""
    scores = defaultdict(float)
    info = {}
    if mode_url:  # texte d'URL en minuscules : recherche directe dans le référentiel
        low = " " + sans_accents(texte.lower()).replace("-", " ") + " "
        for k, v in communes.repli.items():
            if len(k) > 3 and f" {k.replace('-', ' ')} " in low:
                scores[v] += 3 + (1 if re.search(rf"\b(?:a|mairie d?e?|ville d?e?|maire d?e?)\s{re.escape(k.replace('-', ' '))}\b", low) else 0)
                info[v] = "France"
    strong_pats = [
        (rf"\b(?:mairie|maire|ville|commune|municipalit[ée]|agglom[ée]ration|agglo|m[ée]tropole)\s+(?:(?:RN|LR|PS|UDR|LFI|EELV|DVD)\s+|d'extr[êe]me droite\s+)?(?:de\s+|d'|du\s+)({NOM_PROPRE})", 4),
        (rf"^({NOM_PROPRE})\s*[.|:]\s", 3),  # dateline « Dijon. … », « Castres : … »
        (rf"^({NOM_PROPRE})\s+(?:{VERBES_ACTION})", 2.9),  # « Besançon censure… » (accepté seulement si commune connue)
        (rf"\b(?:à|au)\s+({NOM_PROPRE})", 2),
        (rf"\bprès de\s+({NOM_PROPRE})", 1.5),
        (rf"\b(?:de|d')\s+({NOM_PROPRE})", 0.5),
    ]
    for src, w_src in ((titre, 1.5), (texte, 1.0)):
        for pat, w in strong_pats:
            for m in re.finditer(pat, src):
                raw = m.group(1).strip(" '")
                raw = re.sub(r"'s$", "", raw)
                if raw in STOP_LIEUX or len(raw) < 3:
                    continue
                name, pays = communes.lookup(raw)
                if name:
                    scores[name] += w * w_src + 2 + (1 if src is titre else 0)
                    info[name] = pays
                elif w >= 3:  # inconnu du référentiel mais indice fort (maire de X, dateline)
                    scores[raw] += w * w_src * 0.6
                    info[raw] = "?"
    if not scores:  # repli : toute mention d'une grande commune connue
        for tok in set(re.findall(NOM_PROPRE, titre + " " + texte)):
            name, pays = communes.lookup(tok, repli=True)
            if name and tok not in STOP_LIEUX:
                scores[name] += 1
                info[name] = pays
    if not scores:
        return "", "", "", ""
    best = max(scores, key=scores.get)
    s = scores[best]
    conf = "H" if s >= 6 and info[best] != "?" else ("M" if s >= 3 else "F")
    pays = info[best] if info[best] != "?" else ""
    return best, pays or "", conf, ";".join(sorted(scores, key=scores.get, reverse=True)[:3])


def cite_departement(texte):
    """True si le texte cite un département ou une région."""
    return bool(extraire_territoire(texte))


def extraire_territoire(texte):
    """Départements et régions cités dans le texte ; les noms ambigus
    (Paris, Var, Nord, Loire...) ne comptent que derrière une tournure
    de lieu (« dans le Var », « (Isère) »)."""
    found = []
    for code, nom in DEPARTEMENTS.items():
        if nom in ("Paris", "Vienne", "Mayenne", "Loire", "Manche", "Nord", "Cher", "Var", "Lot", "Ain", "Orne",
                   "Gers", "Eure", "Indre", "Aube", "Jura", "Doubs", "Somme", "Marne", "Meuse", "Tarn", "Oise",
                   "Savoie", "Gard", "Aude", "Rhône", "Isère", "Drôme", "Yonne", "Allier", "Creuse", "Landes"):
            pat = rf"(?:dans l[ae']\s?|d[eu] l[ae']\s?|en |du |de la |département (?:de l[ae']\s?|du |de la |des )?|\()\b{re.escape(nom)}\b"
        else:
            pat = rf"\b{re.escape(nom)}\b"
        if re.search(pat, texte):
            found.append(f"{nom} ({code})")
    for r in REGIONS:
        if re.search(rf"\b{re.escape(r)}\b", texte):
            found.append(r)
    return ";".join(dict.fromkeys(found))



TYPES_STRUCTURE = (r"festival|th[ée][âa]tre|sc[èe]ne nationale|sc[èe]ne conventionn[ée]e|centre culturel|centre d'art(?: contemporain)?|"
                r"mus[ée]e|m[ée]diath[èe]que|biblioth[èe]que|cin[ée]ma|salle(?: de concert| municipale| de spectacle)?|z[ée]nith|op[ée]ra|"
                r"MJC|maison de la culture|galerie|association(?: culturelle)?|compagnie|[ée]glise|cath[ée]drale|basilique|abbatiale|"
                r"espace culturel|maison d'[ée]dition|revue")
NOM_STRUCTURE = rf"(?:«\s?[^»]{{2,60}}\s?»|\"[^\"]{{2,60}}\"|[{MAJ}0-9][\w'’.-]*(?:\s(?:du|de|des|d'|en|et|la|le|les|l'|sur|à)?\s?[{MAJ}0-9][\w'’.-]*){{0,4}})"


def extraire_structure(titre, texte):
    """Structure visée (festival connu, ou « type de lieu + Nom » :
    « la salle X », « le festival Y ») -> (nom, confiance)."""
    full = titre + " . " + texte
    cands = Counter()
    for kn in FESTIVALS_CONNUS:
        n = len(re.findall(rf"\b{re.escape(kn)}\b", full, re.I))
        if n:
            cands[kn] += 3 + n
    for m in re.finditer(rf"\b((?i:{TYPES_STRUCTURE}))\s+(?:de\s+la\s+|du\s+|des\s+|de\s+l'|d'|de\s+)?({NOM_STRUCTURE})", full):
        typ, nm = m.group(1), re.sub(r"(?:\s[\d.,]+)+(?:\s?(?:euros?|€))?$", "", m.group(2).strip(" «»\""))
        if not nm or nm[0].isdigit() and len(nm) < 3:
            continue
        if nm.split()[0] in STOP_LIEUX or nm.lower() in ("rn", "lfi"):
            continue
        label = f"{typ.capitalize()} {nm}" if not re.match(r"^(?:le|la|les)\b", nm, re.I) else f"{typ.capitalize()} {nm}"
        cands[label] += 2 + (1 if m.start() < len(titre) else 0)
    if cands:
        best, s = cands.most_common(1)[0]
        return best, ("H" if s >= 4 else "M")
    m = re.search(rf"\b(?:une?|la|le|l')\s+({TYPES_STRUCTURE})\b", full, re.I)
    if m:
        return m.group(1).capitalize() + " (non nommé)", "F"
    return "", ""


ROLES_ARTISTE = (r"rappeu(?:r|se)|chanteu(?:r|se)|groupe(?: de rap| irlandais| de musique)?|humoriste|polémiste|DJ|artiste|photographe|"
             r"metteu(?:r|se) en sc[èe]ne|chor[ée]graphe|r[ée]alisat(?:eur|rice)|[ée]crivain(?:e)?|autrice|auteur|po[èe]te|dessinat(?:eur|rice)|"
             r"com[ée]dien(?:ne)?|plasticien(?:ne)?|cin[ée]aste|drag[- ]queens?")
OEUVRES = r"concert(?:-hommage)?|spectacle|show|pi[èe]ce(?: de th[ée][âa]tre)?|exposition|expo|film|livre|roman|lecture|DJ set|projection|tableau|[œo]euvre|affiche|soir[ée]e"


def extraire_oeuvre(titre, texte):
    """Renvoie ((artiste, conf), (œuvre, conf))."""
    full = titre + " . " + texte
    art, oeu = Counter(), Counter()
    for m in re.finditer(rf"\b(?i:{ROLES_ARTISTE})\s+(?:controvers[ée]e?\s+|fran[çc]ais(?:e)?\s+|belge\s+|irlandais\s+|su[ée]dois\s+|juive?\s+|qu[ée]b[ée]cois(?:e)?\s+)?({NOM_PROPRE}(?:\s[{MAJ}][\w'-]+)?)", full):
        nm = m.group(1)
        if nm not in STOP_LIEUX and not re.match(r"^(?:Le|La|Les)$", nm):
            art[nm] += 3
    for m in re.finditer(rf"\b(?i:{OEUVRES})\s+(?:intitul[ée]e?\s+|hommage\s+[àa]\s+(?:Queen|[{MAJ}]\w+)\s+)?(«\s?[^»]{{2,60}}\s?»|\"[^\"]{{2,60}}\"|“[^”]{{2,60}}”)", full):
        q = m.group(1).strip(" «»\"“”")
        if q[:1].isupper():  # un titre d'œuvre commence par une majuscule ; « politique » = guillemets de distance
            oeu[q] += 3
    for m in re.finditer(rf"\b(?i:{OEUVRES})\s+(?:du |de la |de |d'|des )(?:la |l')?(?:(?i:{ROLES_ARTISTE})\s)?({NOM_PROPRE}(?:\s[{MAJ}][\w'-]+)?)", full):
        nm = m.group(1)
        if nm not in STOP_LIEUX and nm.split()[0] not in {"Le", "La", "Les"} | STOP_LIEUX:
            art[nm] += 2  # « concert de Médine », « spectacle de Dieudonné »
    for m in re.finditer(rf"\b(?i:{OEUVRES})\s+({NOM_PROPRE}(?:\s[{MAJ}][\w'-]+)?)", full):  # « concert Queen Forever »
        nm = m.group(1)
        if nm.split()[0] not in STOP_LIEUX | {"Le", "La", "Les", "L'"}:
            oeu[nm] += 3
    for m in re.finditer(rf"\bhommage (?:[àa] |au )(?:la |l')?({NOM_PROPRE})", full):
        oeu["Hommage à " + m.group(1)] += 3
    for m in re.finditer(r"«\s?([^»]{2,50})\s?»|\"([^\"]{2,50})\"|“([^”]{2,50})”", titre):
        q = (m.group(1) or m.group(2) or m.group(3)).strip()
        if m.start() < 3 or re.match(r"\s*:", titre[m.end():]) or re.search(r":\s*$", titre[:m.start()]):
            continue  # citation « … » : … , pas un titre d'œuvre
        if q[:1].isupper() and len(q.split()) <= 5 and not re.search(r"censure|inhumain|honte|scandal", q, re.I):
            oeu[q] += 1
    for p in PERSONNES:  # un élu n'est pas un artiste
        art.pop(p, None)

    def best(c):
        if not c:
            return "", ""
        b, totaux = c.most_common(1)[0]
        return b, ("H" if totaux >= 5 else ("M" if totaux >= 3 else "F"))
    return best(art), best(oeu)



TITRES_ELUS = r"maire|mairie|municipalit[ée]|ville|d[ée]put[ée]e?|s[ée]nat(?:eur|rice)|[ée]lue?s?|conseill(?:er|[èe]re)|adjoint(?:e)?|pr[ée]sident(?:e)?"
MOTIFS_AUTEURS = [  # (regex, auteur_type, précision, sensible à la casse)
    (r"\b(?:le |la |du |de la |au )?(?:nouve(?:au|lle) )?(?:maire|mairie|municipalit[ée]|ville|adjoint(?:e)? [àa] la culture)\b", "Élu-e", "commune", False),
    (r"\b(?:la |le )?(?:r[ée]gion|conseil r[ée]gional|pr[ée]sident(?:e)? (?:de (?:la )?r[ée]gion|du conseil r[ée]gional))\b", "Élu-e", "région", False),
    (r"\b(?:le |du )?(?:d[ée]partement|conseil d[ée]partemental|pr[ée]sident(?:e)? du (?:conseil )?d[ée]partement(?:al)?)\b", "Élu-e", "département", False),
    (r"\b(?:m[ée]tropole|agglom[ée]ration|agglo|communaut[ée] de communes|intercommunalit[ée])\b", "Élu-e", "intercommunalité", False),
    (r"\b(?:d[ée]put[ée]e?s?|s[ée]nat(?:eur|rice)s?|eurod[ée]put[ée]e?|[ée]lus?|[ée]lues?|conseill(?:er|[èe]re)s? (?:municipa(?:l|ux)|r[ée]gionaux?|d[ée]partementaux?)|opposition municipale)\b", "Élu-e", "élu", False),
    (r"\b(?:RN|LFI|UDR|(?i:rassemblement national|france insoumise|reconqu[êe]te|les r[ée]publicains|parti socialiste|parti communiste))\b", "Parti politique", "", True),
    (r"\b(?:pr[ée]fet|pr[ée]f[èe]te|pr[ée]fecture|l'[ÉE]tat|minist(?:re|[èe]re)|gouvernement|CNC|police nationale)\b", "État", "", False),
    (r"\b(?:[ée]v[êe]que|archev[êe]que|dioc[èe]se|cur[ée]|pr[êe]tre|imam|recteur|paroisse|clerg[ée])\b", "Autorité religieuse", "", False),
    (r"\b(?:un|une) (?:homme|femme|individu|suspect|[ée]tudiant(?:e)?|spectat(?:eur|rice)|internaute|militant(?:e)?|habitant(?:e)?|riverain(?:e)?|jeune)\b", "Individu isolé-e", "", False),
    (r"\b(?:militant(?:e)?s|manifestants?|activistes?|collectifs?|groupuscules?|Civitas|Riposte catholique|extr[ée]mistes?|int[ée]gristes?|cathos? identitaires|catholiques?|paroissiens|identitaires|l'(?:extr[êe]me|ultra)[- ]droite)\b", "Groupuscule/collectif", "", False),
    (r"\b(?:syndicats?|associations?(?! culturelle)|ligue|fondation|Facebook|Instagram|Meta|TikTok|YouTube|JCDecaux|RATP|SNCF|Radio-Canada|France Inter|Radio France|Random House|plateformes?|Relay)\b", "Entreprise ou association tierce", "", False),
    (r"\b(?:th[ée][âa]tre|festival|organisat(?:eur|rice)s?|programmat(?:eur|rice)s?|salle|direct(?:eur|rice)|mus[ée]e)\b(?=[^.]{0,25}\b(?:annul|d[ée]programm|retir|censur))", "Entreprise ou association tierce", "organisateur", False),
]
VERBES_REACTION = r"d[ée]nonc\w*|condamn\w*|d[ée]fend\w*|r[ée]ag\w*|soutien\w*|accueill\w*|reprogramm\w*|d[ée]fie\w*|s'indign\w*|regrett\w*|r[ée]pond\w*|port\w* plainte"
NOM_PERSONNE = rf"[{MAJ}][{MIN}]+(?:-[{MAJ}][{MIN}]+)?\s(?:de\s|d')?[{MAJ}][{MIN}{MAJ}'-]+"


def parti_proche(s, start, end, width=45):
    """Parti ou courant cité près d'une mention -> (libellé référentiel ou '', famille)."""
    win = s[max(0, start - 15): end + width]
    for pat, lab, fam, cs in PARTIS:
        if re.search(pat, win, 0 if cs else re.I):
            return lab, fam
    return "", ""


def extraire_auteurs(titre, texte):
    """Liste de dicts {auteur_type, nom, precision, orientation, famille, score}, triée par score."""
    sents = [titre] + phrases(texte)
    found = {}
    for si, s in enumerate(sents):
        for pat, typ, prec, cs in MOTIFS_AUTEURS:
            for m in re.finditer(pat, s, 0 if cs else re.I):
                a, b = m.start(), m.end()
                after, before = s[b:b + 70], s[max(0, a - 50):a]
                if typ == "Parti politique" and re.search(rf"\b(?:{TITRES_ELUS})\s*(?:\w+\s)?$", before, re.I):
                    continue  # « le maire RN » : c'est un élu, pas le parti
                totaux = 1.0
                if re.search(rf"^[^.;:]{{0,45}}\b(?:{VERBES_ACTION})", after, re.I):
                    totaux += 3  # sujet d'un verbe d'entrave
                if re.search(r"\b(?:par|sous (?:la )?pression d(?:e|es|u)|apr[èe]s (?:des |une )?(?:pressions?|menaces?) d(?:e|es|u)|mobilis[ée]e? par)\s+(?:la |le |l'|les |des |un |une |du site )?$", before, re.I):
                    totaux += 3  # « annulé par la mairie », « sous la pression de catholiques »
                if re.search(rf"^[^.;:]{{0,30}}\b(?:{VERBES_REACTION})", after, re.I) and totaux < 4:
                    totaux -= 1.5  # acteur qui réagit, pas auteur
                if si == 0:
                    totaux += 0.5
                lab, fam = parti_proche(s, a, b)
                if typ == "Parti politique":
                    lab, fam = parti_proche(m.group(0), 0, len(m.group(0)), 0)
                if typ == "État":
                    lab, fam = "", ""  # l'administration n'a pas d'orientation
                pers = ""
                mp = re.search(rf"^(?:\s(?:RN|LR|PS|UDR|LFI|DVD|d'extr[êe]me droite))?(?:\s(?:de|d'|du)\s?{NOM_PROPRE})?,?\s({NOM_PERSONNE})", after)
                mp2 = re.search(rf"({NOM_PERSONNE}),?\s(?:\w+\s)?$", before)
                for mm in (mp, mp2):
                    if mm and mm.group(1) in PERSONNES:
                        pers = mm.group(1)
                        lab = PERSONNES[pers]
                        fam = ORI_FAM[lab]
                    elif mm and not pers and len(mm.group(1).split()) == 2 and mm.group(1).split()[0] not in STOP_LIEUX:
                        pers = mm.group(1)
                nom = pers or (lab if typ == "Parti politique" else re.sub(r"^(?:le|la|les|du|de la|au|l')\s+", "", m.group(0).strip(), flags=re.I))
                key = (typ, prec)
                cur = dict(auteur_type=typ, nom=nom, precision=prec, orientation=lab, famille=fam, score=totaux)
                prev = found.get(key)
                if prev is None or totaux > prev["score"]:
                    if prev:
                        cur["orientation"] = cur["orientation"] or prev["orientation"]
                        cur["famille"] = cur["famille"] or prev["famille"]
                        cur["score"] += prev["score"] * 0.3
                        if prev["nom"] in PERSONNES and cur["nom"] not in PERSONNES:
                            cur["nom"] = prev["nom"]
                    found[key] = cur
                else:
                    prev["orientation"] = prev["orientation"] or lab
                    prev["famille"] = prev["famille"] or fam
    for p, lab in PERSONNES.items():  # personnes connues citées sans titre
        if p in titre + " " + texte and not any(v["nom"] == p for v in found.values()):
            found[("Élu-e", p)] = dict(auteur_type="Élu-e", nom=p, precision="personne", orientation=lab,
                                       famille=ORI_FAM[lab], score=1.5)
    res = sorted(found.values(), key=lambda v: -v["score"])
    return [r for r in res if r["score"] >= 1.0][:3]



def choisir_structure(type_entrave, artiste, structure, oeuvre):
    """structure_ciblee (artiste ou structure) + structure_ciblee_type (Artiste | Organisateur/ice | NULL)."""
    (a, ca), (st, cs), (o, _) = artiste, structure, oeuvre
    st_named = st and "(non nommé)" not in st
    if type_entrave == "Financière et matérielle" and st_named:  # l'argent est retiré à la structure
        return st, "Organisateur/ice", cs
    if a:
        return a, "Artiste", ca
    if st_named:
        return st, "Organisateur/ice", cs
    if o:
        return o, "Artiste", "F"  # titre d'œuvre : la cible est son ou ses auteurs
    if st:
        return "", "Organisateur/ice", "F"  # « une salle », « une église » : type connu, nom inconnu
    return "", "", ""


def construire_titre(type_entrave, cible, oeuvre, commune, titre_article):
    """Titre du cas « Type d'entrave : cible (commune) » si le type et
    la cible sont connus (confiance M), sinon titre de l'article (F)."""
    short = {"Financière et matérielle": "Entrave financière", "Juridique et réglementaire": "Décision/interdiction",
             "Symbolique et disqualification": "Pressions/disqualification",
             "Policière et physique": "Entrave physique"}.get(type_entrave, "")
    obj = oeuvre or cible
    if short and obj:
        return f"{short} : {obj}" + (f" ({commune})" if commune else ""), "M"
    return nettoyer_titre(titre_article), "F"


def construire_description(titre, texte, phrases_action):
    """Description courte (450 caractères au plus) : phrases qui
    contiennent une action d'entrave (phrases_action), sinon première phrase."""
    picks = []
    for s in phrases_action:
        if s not in picks and s.lower() != titre.lower():
            picks.append(s)
        if len(" ".join(picks)) > 300:
            break
    if picks:
        return " ".join(picks)[:450], "M"
    first = phrases(texte)[:1]
    return (first[0] if first else titre)[:450], "F"


DEMANDE = r"(?:demande\w*|r[ée]clam\w*|exig\w*|veu\w+ faire|appel\w* [àa])\s+(?:l'|l |d'|au chanteur d'|[àa] [^.]{0,30}d')?(?:annul|interdi|d[ée]programm)\w*"


def classer(texte, titre, lexique, seuil_fort):
    """Valeur d'un champ fermé (type d'entrave, motif, secteur) d'après
    son lexique : (valeur ou « (à préciser) », confiance, seconde valeur)."""
    if lexique is TYPES_ENTRAVE:  # « demande l'interdiction » est une pression, pas une interdiction
        texte, titre = re.sub(DEMANDE, "fait pression", texte, flags=re.I), re.sub(DEMANDE, "fait pression", titre, flags=re.I)
    lab, conf, second = confiance_des_totaux(score_lexique(texte, lexique, titre), seuil_fort=seuil_fort)
    return (lab or A_PRECISER), conf, second


# ---------------------------------------------------------------------------
# 6. Point d'entrée
# ---------------------------------------------------------------------------
# champs de la table cas remplis par l'extraction (ordre d'affichage)
CHAMPS_CAS = ("titre", "description", "date_cas", "structure_ciblee",
              "structure_ciblee_type", "type_entrave", "motif",
              "consequence", "secteur")
# champs de niveau 0-100 (poids des confiances)
POIDS_CONFIANCE = {"H": 1.0, "M": 0.66, "F": 0.33, "": 0.0}
CHAMPS_NIVEAU = ("titre", "description", "date_cas", "structure_ciblee",
                 "type_entrave", "motif", "consequence", "secteur",
                 "auteurs", "communes")
LONGUEUR_DESCRIPTION = 450


def preparer(cible_type, titre, corps, url=None):
    """(titre nettoyé, texte, origine du texte, mode URL) ; le résumé
    d'une pre_source qui ne fait que répéter le titre est ignoré ; une
    source sans texte est lue dans les mots de son URL."""
    titre = normaliser_texte(titre)
    corps = normaliser_texte(corps)
    if corps and titre and sans_accents(corps.lower()).startswith(
            sans_accents(nettoyer_titre(titre).lower())[:60]):
        corps = ""
    origine = "titre + texte" if corps else "titre seul"
    mode_url = False
    if cible_type == "source" and not corps:
        corps = texte_de_l_url(url)
        mode_url = bool(corps)
        origine = "titre + mots de l'URL" if corps else origine
        if not titre and corps:
            titre = corps.capitalize()
    if mode_url:   # sigles en majuscules pour les motifs sensibles à la casse
        corps = re.sub(r"\b(rn|lfi|lr|ps|udr|eelv|pcf|cnc)\b",
                       lambda m: m.group(1).upper(), corps)
    return nettoyer_titre(titre), corps, origine, mode_url


def extraire(cible_type, titre, corps, date_publication=None, url=None,
             communes=None):
    """Extraction des champs d'un cas.

    Retourne un dict :
      "champs"  : {champ: (valeur, confiance, indice)} pour CHAMPS_CAS
                  et les indices oeuvre, pays, territoire, hors_liste,
                  suite_judiciaire ;
      "auteurs" : [{auteur_type, nom, orientation, famille, confiance}]
                  (3 au plus, le plus probable en tête) ;
      "communes": [{nom, ids, confiance, note}] (3 au plus) ;
      "niveau"  : 0-100, part des champs trouvés pondérée par leur
                  confiance ;
      "texte"   : origine du texte utilisé.
    """
    communes = communes or ReferentielCommunes()
    title_c, texte, origine, mode_url = preparer(cible_type, titre, corps, url)
    date_pub = lire_date_publication(date_publication) or (
        date_de_l_url(url) if cible_type == "source" else None)
    full = title_c + ". " + texte
    sents = phrases(full)
    phrases_action = [s for s in sents if DECLENCHEUR.search(s)]
    trig_text = " ".join(phrases_action)
    champs, hors = {}, []

    d, c, o = extraire_date(full, phrases_action, date_pub)
    champs["date_cas"] = (d, c, o)

    # communes : principale + candidates du référentiel citées
    com, pays, conf_com, alt = extraire_commune(title_c, texte, communes, mode_url)
    terr = extraire_territoire(full)
    if not pays:
        mp = re.search(r"\b(" + "|".join(map(re.escape, PAYS)) + r")\b", full)
        pays = (mp.group(1).replace("Floride", "États-Unis")
                .replace("Ontario", "Canada") if mp
                else ("France" if terr else ""))
    noms = [com] if com else []
    for cand in (alt.split(";") if alt else []):
        if (cand and cand != com and communes.lookup(cand)[1] == "France"
                and cand in title_c + " " + texte):
            noms.append(cand)
    liste_communes = []
    for rang, nom in enumerate(noms[:3]):
        if communes.lookup(nom)[1] != "France":
            ids, note = [], "hors France"
        else:
            ids, note = communes.identifiants(nom, terr)
        liste_communes.append({"nom": nom, "ids": ids, "note": note,
                               "confiance": conf_com if rang == 0 else "F"})
    champs["pays"] = (pays, "M" if pays else "", "")
    champs["territoire"] = (terr, "M" if terr else "", "")

    structure = extraire_structure(title_c, texte)
    artiste, oeuvre = extraire_oeuvre(title_c, texte)
    champs["oeuvre"] = (oeuvre[0], oeuvre[1], "")

    auts = extraire_auteurs(title_c, texte)
    auteurs = [{"auteur_type": a["auteur_type"], "nom": a["nom"],
                "orientation": a["orientation"], "famille": a["famille"],
                "confiance": "H" if a["score"] >= 4 else
                ("M" if a["score"] >= 2 else "F")} for a in auts]

    te, cte, te2 = classer(trig_text or full, title_c, TYPES_ENTRAVE, 8)
    champs["type_entrave"] = (te, cte, f"2e choix : {te2}" if te2 else "")
    mo, cmo, mo2 = classer(full, title_c, MOTIFS, 7)
    for note, pat in MOTIF_HORS_LISTE:
        if re.search(pat, full, re.I):
            hors.append(f"motif : {note}")
            if cmo != "H":
                mo, cmo = A_PRECISER, ""
    champs["motif"] = (mo, cmo, f"2e choix : {mo2}" if mo2 else "")
    se, cse, se2 = classer(full, title_c, SECTEURS, 6)
    champs["secteur"] = (se, cse, f"2e choix : {se2}" if se2 else "")

    # conséquence : motif le plus présent (titre compté en plus), la
    # priorité départage les égalités
    totaux = Counter()
    for lab, pat, pr in CONSEQUENCES:
        n, nt = len(re.findall(pat, full, re.I)), len(re.findall(pat, title_c, re.I))
        if n:
            totaux[lab] = 2 * min(n, 3) + 3 * min(nt, 1) + pr / 10
    if (totaux.get("Annulation d'événement")
            and totaux.get("Retrait de subvention ou de rémunération")
            and te == "Financière et matérielle"
            and not re.search(r"annul|d[ée]programm|interdi", title_c, re.I)):
        totaux["Annulation d'événement"] = 0   # « festival privé de subvention »
    for note, pat in CONSEQUENCE_HORS_LISTE:
        if re.search(pat, full, re.I):
            hors.append(f"conséquence : {note}")
    if totaux and max(totaux.values()) > 0:
        lab = max(totaux, key=totaux.get)
        motif = dict((l, p) for l, p, _ in CONSEQUENCES)[lab]
        champs["consequence"] = (lab, "H" if re.search(motif, title_c, re.I)
                                 else "M", "")
    else:
        champs["consequence"] = (A_PRECISER, "", "")
    champs["suite_judiciaire"] = (
        "oui" if re.search(JUDICIAIRE, full, re.I) else "", "", "")
    champs["hors_liste"] = ("; ".join(dict.fromkeys(hors)), "", "")

    cible, ctype, cc = choisir_structure(te, artiste, structure, oeuvre)
    champs["structure_ciblee"] = (cible, cc if cible else "", "")
    champs["structure_ciblee_type"] = (ctype, cc if ctype else "", "")
    t, ct = construire_titre(te, cible, oeuvre[0], com, normaliser_texte(titre) or title_c)
    champs["titre"] = (t, ct, "")
    desc, cd = construire_description(title_c, texte, phrases_action)
    champs["description"] = (desc[:LONGUEUR_DESCRIPTION], cd, "")

    confiances = {k: champs[k][1] for k in CHAMPS_CAS if k in champs}
    confiances["auteurs"] = auteurs[0]["confiance"] if auteurs else ""
    confiances["communes"] = liste_communes[0]["confiance"] if liste_communes else ""
    niveau = round(100 * sum(POIDS_CONFIANCE[confiances.get(k, "")]
                             for k in CHAMPS_NIVEAU) / len(CHAMPS_NIVEAU))
    return {"champs": champs, "auteurs": auteurs, "communes": liste_communes,
            "niveau": niveau, "texte": origine}
