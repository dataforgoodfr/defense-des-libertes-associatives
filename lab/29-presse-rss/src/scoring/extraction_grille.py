"""
extraction_grille.py v1.2 — extraction des champs de la grille des cas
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
import urllib.parse
from collections import Counter, defaultdict

from cas import cas_entrave as GRILLE  # vocabulaires de la grille
from commun import base as BASE
from commun import reglages as REGLAGES  # config/*.toml
from data_ref.orientations import ORIENTATIONS  # 17 orientations

ICI = os.path.dirname(os.path.abspath(__file__))

VERSION = "v1.11"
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



# Textes de la page qui ne sont pas l'article, restés dans le contenu
# enregistré (le nettoyage du scraping ne les voit pas : ils sont dans le
# même bloc que le texte).
# 1. Bandeau des pages La Dépêche / Midi Libre : crédit photo, « Ajouter
#    aux sources préférées sur Google », rubriques, « Publié le ... ,
#    mis à jour ... », « Article rédigé par Prénom Nom » (deux mots : le
#    texte suit sans ponctuation), signature courte suivie du lecteur
#    audio (« L.L. », « Adrien Pateau »), « l'essentiel ». Crédit photo
#    juste avant : « Photo ... », « Illustration ... », « - Auteur » ou
#    nom en capitales (« SEBASTIEN BELLAVAL »).
_DATE_HEURE = r"(?:le \d{2}/\d{2}/\d{4} )?à \d{1,2}[:h]\d{2}"
BANDEAU_PAGE = re.compile(
    r"(?:\b(?:Photo|Illustration)\b[^!?]{0,80}?\s|\s-\s[^-.!?]{1,40}?\s"
    r"|\s(?:[A-ZÀ-Ý]{2,}[A-ZÀ-Ý'-]*\s){1,3})?"
    r"Ajouter aux sources préférées sur Google"
    r"(?:.{0,300}?Publié le \d{2}/\d{2}/\d{4} à \d{1,2}[:h]\d{2}"
    rf"(?: ?, mis à jour {_DATE_HEURE})?)?"
    r"(?: Article rédigé par(?: [A-ZÀ-Ý][\w'-]*){2})?"
    r"(?:(?: [A-ZÀ-Ý][\w.'-]*){1,2}(?= (?:import \{|let \w+ = \{|[a-z]+[A-Z]\w*\()))?"
    r"(?: l'essentiel\b)?")
# 2. Lecteur audio : code JavaScript (« import { ... } from '...'; let
#    config = { ... }; initETXPlayer(config); ») ; chaque instruction est
#    coupée jusqu'à son « ; ».
CODE_PAGE = re.compile(
    r"import \{[^}]*\} from '[^']*';?|let \w+ = \{.*?\}\s*\)?;"
    r"|\b[a-z]+[A-Z]\w*\(\w*\);?(?: l'essentiel\b)?|\b[a-zA-Z_]\w*\(\w*\);", re.S)
# 3. Bandeaux d'autres médias : franceinfo (« Pour sauvegarder cet
#    article, connectez-vous ... », « Article rédigé par franceinfo - avec
#    ... Radio France », « Temps de lecture : 1min », « voir plus tard »),
#    actu.fr (« par La rédaction »), « • Mis à jour le », France 3
#    régions (« Télévision Radio Choisir votre région Menu ... », « ©
#    Radio France - Auteurs Publié le vendredi 17 juillet 2026 à 14h57 »),
#    boutons de partage (« copier le lien Twitter Facebook ... »).
#    « Publié le » n'est retiré que suivi d'une date ET d'une heure :
#    « l'arrêté publié le 20 septembre » reste.
BANDEAU_MEDIAS = re.compile(
    r"Pour sauvegarder cet article, connectez-vous ou créez un compte \w+"
    # Le Figaro : liens Google, tags, bouton « Sauvegarder », partage
    r"|(?:Google(?: Discover| News)? \(ouvre un nouvel onglet\) ?)+"
    r"(?:Sujets(?: [^ ]+){1,6}? (?=Lire dans l'app))?(?:Lire dans l'app ?)?"
    r"|(?:Sauvegarder )?Fermer Sauvegarder un article Pour sauvegarder un article"
    r" vous devez être connecté, vous pourrez ainsi les consulter sur tous vos"
    r" appareils\."
    r"|Copier le lien Lien copié"
    r"|Article rédigé par [^.]{1,80}?(?= Publié le \d{2}/)"
    r"|Télévision Radio Choisir votre région Menu Choisir votre région"
    r"|(?:© Radio France(?: - [A-ZÀ-Ý][\w'-]*(?: [A-ZÀ-Ý][\w'-]*){1,5})? )?"
    rf"Publié le (?:(?:{'|'.join(JOURS)}) )?\d{{1,2}} (?:{'|'.join(MOIS)}) \d{{4}}"
    r" à \d{1,2}h\d{2}"
    r"|(?:copier le lien )?(?:\b(?:Twitter|Facebook|Linked[Ii]n|Whats[Aa]pp|Messenger"
    r"|Pocket|Email|E-mail|Mail|X|Bluesky|Threads|Flipboard)\b ?){2,}"
    r"|Publié le \d{2}/\d{2}/\d{4}(?: à)? \d{1,2}[:h]\d{2}"
    r"(?: ?[•,] ?[Mm]is à jour le \d{2}/\d{2}/\d{4}(?: à)? \d{1,2}[:h]\d{2})?"
    r"(?: par [Ll]a rédaction)?(?: Temps de lecture ?: ?\d+ ?min)?(?: voir plus tard)?")
# 4. Fin de l'article : à partir des commentaires (« 16 commentaires »)
#    ou des listes d'autres articles (« Top Articles », « Plus
#    d'articles », « Les plus lus », « Sur le même sujet », « Dans la
#    même rubrique »), le texte n'est plus celui de l'article (cas 150 :
#    « La première manifestation est prévue à Nantes, le samedi 10
#    octobre », tiré d'un article voisin, devenait la date du cas). Coupé
#    seulement après les 200 premiers caractères (marqueur en tête de page
#    : menu, pas fin d'article).
FIN_ARTICLE = re.compile(
    r"\b\d+ commentaires?\b|\bPlus d'options\b|\bTop [Aa]rticles\b"
    r"|\bPlus d'articles\b|\bLes plus lus\b|\bSur le même sujet\b"
    r"|\bDans la même rubrique\b")


def couper_fin_article(texte):
    """Texte arrêté au premier marqueur de fin d'article (FIN_ARTICLE)
    situé après les 200 premiers caractères."""
    m = FIN_ARTICLE.search(texte, 200)
    return texte[:m.start()] if m else texte


# 5. Crédit « © Auteur/Agence » : jusqu'à 4 mots après « © » (majuscule,
#    « / » ou « - » après le premier) ; le dernier
#    est rendu s'il commence la phrase qui suit (mot suivant en minuscule :
#    « © Maxppp Le maire a ... » garde « Le maire »).
CREDIT = re.compile(r"©\s?([\w.'/-]+(?: (?:[A-ZÀ-Ý][\w.'/-]*|-)){0,3})")


def _sans_credit(m):
    mots = m.group(1).split()
    suite = m.string[m.end():].lstrip()
    if len(mots) > 1 and suite[:1].islower():
        return " " + mots[-1] + " "
    return " "


# 6. Légende de photo signée « (PRÉNOM NOM / AGENCE) » : la légende (depuis
#    la fin de la phrase précédente) est retirée avec la signature ; sa
#    date (« au Havre, le 11 mars 2023 ») n'est pas celle du cas.
_SIGNATURE_PHOTO = r"\([A-ZÀ-Ý][A-ZÀ-Ý .'-]+ / [A-ZÀ-Ý][A-ZÀ-Ý .'-]+\)"
LEGENDE_PHOTO = re.compile(
    rf"(?:(?:^|(?<=[.!?…»] ))[^.!?…]{{0,200}}[.!?]? ?)?{_SIGNATURE_PHOTO}")
# 7. Phrases de bandeau cookies ou de consentement : phrase entière écartée.
PHRASE_PARASITE = re.compile(
    r"cookies|retirer votre consentement|paramétrage des traceurs", re.I)


def retirer_textes_parasites(texte):
    """Texte de l'article sans bandeau de page, code ni phrase cookies."""
    if not texte:
        return texte
    texte = CODE_PAGE.sub(" ", BANDEAU_PAGE.sub(" ", couper_fin_article(texte)))
    texte = normaliser_texte(CREDIT.sub(_sans_credit, BANDEAU_MEDIAS.sub(" ", texte)))
    texte = LEGENDE_PHOTO.sub(" ", texte)
    texte = " ".join(s for s in phrases(texte) if not PHRASE_PARASITE.search(s))
    return normaliser_texte(texte)


def texte_de_l_url(url):
    """Mots lisibles du chemin d'une URL (segments à tirets, sans
    identifiants numériques) : texte de repli d'une source sans contenu."""
    # caractères encodés décodés (« %C3%A0 » -> « à »)
    path = urllib.parse.unquote(re.sub(r"^https?://[^/]+", "", url or "").split("?")[0])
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
            return dt.datetime.strptime(str(s or "")[:10], fmt).date()  # noqa: DTZ007 (date seule, sans heure)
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


# Date de l'événement visé (le concert, le spectacle, le festival), qui
# est la date du cas, et non celle de la décision ou de l'article : date
# annoncée par « prévu le », « programmé le », « devait se tenir le »,
# « initialement », ou début d'une période « du 4 au 6 septembre ».
ANNONCE_EVENEMENT = re.compile(
    r"\b(?:prévue?s?|programmée?s?|initialement|"
    r"devai(?:t|ent) (?:se tenir|avoir lieu|se dérouler|se produire|"
    r"être (?:jouée?s?|donnée?s?|présentée?s?|projetée?s?)))"
    r"(?:\s+[^\s.!?;]+){0,8}\s+$", re.I)
# événement déjà passé, reporté : « devait se tenir du 28 avril au 2 mai
# avant d'être reporté » (sans année : la dernière occurrence)
SUITE_REPORT = re.compile(
    r"^[^.!?;]{0,30}\bavant d['’]être (?:reportée?s?|décalée?s?|repoussée?s?)", re.I)


# Date d'un procès à venir (« sera jugé le 15 février », « convoqué devant
# le tribunal le », « devra répondre, le ») : ce n'est pas celle de
# l'événement. Seules les tournures qui annoncent l'audience comptent :
# « le tribunal autorise le concert du 12 juin » garde sa date.
ANNONCE_PROCES = re.compile(
    r"\b(?:(?:sera|seront|être) (?:jugée?s?|convoquée?s?)|"
    r"(?:jugée?s?|convoquée?s?) (?:en correctionnelle|au tribunal|devant)|"
    r"comparaî(?:tra|tront|tre)|devr(?:a|ont) répondre|"
    r"(?:procès|audience)(?: (?:devant|au|en)(?: [^\s.,!?;]+){1,8})? "
    r"(?:est|sera|aura lieu|se tiendra)|(?:procès|audience) (?:prévue?|fixée?))\b"
    r"[^.!?;]{0,60}$", re.I)


def extraire_date(texte, phrases_action, date_pub):
    """Renvoie (date ISO, confiance, origine). Ordre de préférence : date
    de l'événement visé (`ANNONCE_EVENEMENT`, période « du ... au ... »,
    ou mois seul « prévue en février 2027 » : le 1er du mois),
    puis date citée dans une phrase d'action, puis autre date du texte ;
    à égalité, la plus proche de la date de publication. À défaut : jour
    relatif (« samedi dernier », « hier »), puis date de publication.
    Les dates de procès (`ANNONCE_PROCES`) sont ignorées."""
    def proces(m):
        return ANNONCE_PROCES.search(texte[max(0, m.start() - 150):m.start()])

    cands = []
    mois = "|".join(MOIS)
    # « du 28 avril au 2 mai » : la date de l'événement est le début
    fin_periode = re.compile(rf"\bdu\s+(?:1er|\d{{1,2}})\s+(?:{mois})"
                             rf"(?:\s+20\d{{2}})?\s+au\s+$", re.I)
    for m in re.finditer(rf"\b(?:du\s+(1er|\d{{1,2}})\s+au\s+)?"
                         rf"(?:(?:{'|'.join(JOURS)})\s+)?(1er|\d{{1,2}})\s+({mois})"
                         rf"(?:\s+(20\d{{2}}))?", texte, re.I):
        if proces(m) or fin_periode.search(texte[max(0, m.start() - 40):m.start()]):
            continue
        periode = m[1] is not None
        jour = m[1] if periode else m[2]
        d, mo, y = (1 if jour == "1er" else int(jour)), MOIS[m[3].lower()], m[4]
        evenement = periode or bool(ANNONCE_EVENEMENT.search(texte[max(0, m.start() - 100):m.start()]))
        if y:
            year = int(y)
        elif date_pub and SUITE_REPORT.search(texte[m.end():m.end() + 80]):
            year = max(yy for yy in (date_pub.year - 1, date_pub.year)
                       if dt.date(yy, mo, min(d, 28)) <= date_pub)
        elif date_pub and evenement:
            # événement annoncé (« prévu le 27 février ») : la première
            # occurrence qui n'est pas passée de plus d'un mois à la
            # publication (un article de juin parle de février prochain)
            year = next(yy for yy in (date_pub.year - 1, date_pub.year, date_pub.year + 1)
                        if dt.date(yy, mo, min(d, 28)) >= date_pub - dt.timedelta(days=31))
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
        cands.append((dd, "H" if in_trig or evenement else "M",
                       "date de l'événement" if evenement else "date explicite", evenement))
    # événement annoncé au mois seulement (« prévue en février 2027 ») :
    # le 1er du mois (décision du 08/12/2026), origine « mois de
    # l'événement » ; sans année, le mois à venir
    for m in re.finditer(rf"\ben\s+({mois})(?:\s+(20\d{{2}}))?\b", texte, re.I):
        if proces(m) or not ANNONCE_EVENEMENT.search(
                texte[max(0, m.start() - 60):m.start()] + " "):
            continue
        mo = MOIS[m[1].lower()]
        if m[2]:
            year = int(m[2])
        elif date_pub:
            year = next(yy for yy in (date_pub.year, date_pub.year + 1)
                        if dt.date(yy, mo, 28) >= date_pub - dt.timedelta(days=31))
        else:
            continue
        cands.append((dt.date(year, mo, 1), "H", "mois de l'événement", True))
    for m in re.finditer(r"\b(\d{1,2})/(\d{1,2})/(20\d{2})\b", texte):
        if proces(m):
            continue
        try:
            cands.append((dt.date(int(m[3]), int(m[2]), int(m[1])), "M", "date numérique", False))
        except ValueError:
            pass
    if cands:
        cands.sort(key=lambda c: (not c[3], c[1] != "H",
                                  abs((c[0] - date_pub).days) if date_pub else 0))
        c = cands[0]
        return c[0].isoformat(), c[1], c[2]
    if date_pub:
        m = re.search(rf"\b({'|'.join(JOURS)})\b(?:\s+(dernier|prochain|soir|matin))?"
                      r"|\b(ce) (week-end|weekend)\b", texte, re.I)
        if m and m[3]:
            # « ce week-end » : le samedi de ce week-end ; article du lundi :
            # le week-end passé ; du mardi au vendredi : celui qui vient
            jour = date_pub.weekday()
            ecart = {0: -2, 6: -1}.get(jour, 5 - jour)
            dd = date_pub + dt.timedelta(days=ecart)
            return dd.isoformat(), "M", f"jour relatif ({m[0]})"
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


# Prénoms et mots courants qui sont aussi des noms de communes (clés
# sans accents) : retenus comme lieu seulement derrière une tournure
# forte (« à Marie », « maire de Saône »), jamais sur une simple
# mention (« de Dieudonné », « la Saône »). Liste reprise par le rapport
# communes_a_verifier.
NOMS_AMBIGUS = {
    "marie", "francois", "dieudonne", "pierre", "laurent", "vincent",
    "thomas", "martin", "germain", "saone", "loire", "seine", "la marche",
    "nay", "carly", "baden", "montreux",
}
# un homonyme non départagé par le texte est choisi s'il est au moins
# RATIO_POPULATION fois plus peuplé que le suivant
RATIO_POPULATION = 5


# commune secondaire : score minimal (« à X » dans le texte vaut 4,
# « de X » 2,5) et part minimale du score de la commune principale
SCORE_COMMUNE_SECONDAIRE = 3.0
# lieu présent dans l'URL de l'article (souvent la bonne commune :
# « /fougeres_35115/ », « ...-a-grenoble-... »)
BONUS_URL = 3.0
PART_COMMUNE_SECONDAIRE = 0.5


def departement_insee(code):
    """Département d'un code INSEE (3 caractères outre-mer, 2 sinon)."""
    code = code or ""
    return code[:3] if code.startswith("97") else code[:2]


class ReferentielCommunes:
    """Communes reconnues par l'extraction.

    lignes : [(id, code_insee, nom)] ou [(id, code_insee, nom,
    population)] de la table communes (peut être vide : seules les
    communes embarquées sont alors reconnues, sans identifiant). Le
    département d'une commune est déduit de son code INSEE (2 premiers
    caractères, 3 pour l'outre-mer) ; département et population servent
    à départager les homonymes (voir identifiants)."""

    def __init__(self, lignes=()):
        embarquees = {n.replace("_", " ") for n in COMMUNES_FR.split()}
        self.repli = {sans_accents(n).lower(): n for n in embarquees}
        self.fr = dict(self.repli)
        # clé -> [(id, code, département, population ou None)]
        self.ids = defaultdict(list)
        for ligne in lignes:
            ident, code, nom = ligne[:3]
            population = ligne[3] if len(ligne) > 3 else None
            if not nom:
                continue
            self.fr.setdefault(sans_accents(nom).lower(), nom)
            code = code or ""
            self.ids[cle_commune(nom)].append(
                (ident, code, departement_insee(code), population))
        self.etr = {sans_accents(k).lower(): (k, v)
                    for k, v in VILLES_ETRANGERES.items()}

    @classmethod
    def depuis_base(cls, conn):
        """Référentiel de la table communes ; population lue si la
        colonne existe (schéma v18)."""
        population = ("population" if "population" in BASE.colonnes(conn, "communes")
                      else "NULL")
        return cls(conn.execute(
            f"SELECT id, code_insee, nom, {population} FROM communes"))

    def lookup(self, name, repli=False, prefixe=True):
        """(nom canonique, pays) si le nom est une commune connue ;
        repli=True : seulement les communes embarquées (évite de
        prendre un mot courant pour une petite commune homonyme) ;
        prefixe=False : pas de début de nom (« West » n'est pas
        West-Cappel), réservé aux tournures fortes (« à Sablé »)."""
        table = self.repli if repli else self.fr
        k = sans_accents(name).lower()
        if k in table:
            return table[k], "France"
        if k in self.etr:
            return self.etr[k]
        k2 = re.sub(r"^(le|la|les|l')\s?", "", k)  # « à La Rochelle »
        if k2 in table:
            return table[k2], "France"
        if not prefixe:
            return None, None
        pref = [v for kk, v in table.items() if kk.startswith(k + "-")]
        if len(pref) == 1 and len(k) >= 4:  # « Sablé » -> Sablé-sur-Sarthe
            return pref[0], "France"
        return None, None

    def departements(self, nom):
        """Départements des communes de ce nom (un seul : pas d'homonyme)."""
        return {d for _, _, d, _ in self.ids.get(cle_commune(nom), [])}

    def departement_retenu(self, nom, territoire=""):
        """Départements de la commune une fois les homonymes départagés
        (département cité, population) : un seul si la commune est
        identifiée (« Castres » -> {"81"}), sinon tous ceux de ce nom."""
        ids, _ = self.identifiants(nom, territoire)
        if len(ids) == 1:
            return {d for i, _, d, _ in self.ids.get(cle_commune(nom), [])
                    if i == ids[0]}
        return self.departements(nom)

    def identifiants(self, nom, territoire="", departements_cas=()):
        """([id de la table communes], note). Homonymes départagés, dans
        l'ordre, par :
          1. un département cité dans le texte (« Isère (38) ») ;
          2. le département des autres communes du cas (Castres avec
             Albi : celle du Tarn) ;
          3. la population : la plus peuplée si elle l'est au moins
             RATIO_POPULATION fois plus que la suivante (population
             connue : schéma v18, import d'un fichier qui la donne).
        Sinon tous gardés avec une note (la relecture tranchera)."""
        lst = self.ids.get(cle_commune(nom), [])
        if len(lst) <= 1:
            return [i for i, *_ in lst], ""
        for deps, raison in (
                (set(re.findall(r"\((\w{2,3})\)", territoire or "")), ""),
                (set(departements_cas), "département des autres lieux du cas")):
            retenus = [(i, c) for i, c, d, _ in lst if d in deps]
            if len(retenus) == 1:
                return [retenus[0][0]], (f"homonymes : {retenus[0][1]} "
                                         f"retenue ({raison})" if raison else "")
        par_population = sorted(lst, key=lambda x: -(x[3] or 0))
        premiere, seconde = par_population[0][3] or 0, par_population[1][3] or 0
        if premiere and premiere >= RATIO_POPULATION * max(seconde, 1):
            return [par_population[0][0]], (
                f"homonymes : {par_population[0][1]} retenue (la plus peuplée)")
        return [i for i, *_ in lst], "homonymes : " + ", ".join(
            c for _, c, _, _ in lst[:6])


def extraire_commune(titre, texte, communes, mode_url=False, url=""):
    """Lieu principal de l'article -> (commune, pays, confiance, trois
    meilleures candidates « A;B;C »). Indices par force décroissante :
    « maire de X », dateline « X : ... », « à X », simple mention d'une
    grande commune connue. mode_url : texte tiré de l'URL (minuscules).
    Retourne quatre chaînes vides si rien n'est trouvé."""
    scores, info = candidats_commune(titre, texte, communes, mode_url, url)
    if not scores:
        return "", "", "", ""
    best = max(scores, key=scores.get)
    s = scores[best]
    conf = "H" if s >= 6 and info[best] != "?" else ("M" if s >= 3 else "F")
    pays = info[best] if info[best] != "?" else ""
    return best, pays or "", conf, ";".join(sorted(scores, key=scores.get, reverse=True)[:3])


# Lieu d'une institution, pas du cas : « tribunal administratif de
# Nîmes », « cour d'appel de Lyon », « préfecture de police de Paris ».
# Testé sur le texte qui précède « de X » / « à X ».
INSTITUTION_AVANT = re.compile(
    r"(?:tribunal(?: administratif| judiciaire| correctionnel| de grande instance)?"
    r"|cour(?: administrative)? d'appel|cour d'assises|parquet|procureure?"
    r"(?: de la République)?|pr[ée]fecture de police|barreau|juridiction)"
    r"\s+(?:de\s+|d'|du\s+)?$", re.I)
# Énumération après un lieu fort : « à Chartres, Caen et Tours »
SUITE_ENUMERATION = re.compile(rf"\s*(?:,|\bet\b|\bou\b)\s*({NOM_PROPRE})")


def mots_url(url):
    """Mots du chemin d'une URL, minuscules sans accents, entourés
    d'espaces (« /fougeres_35115/ » -> « fougeres ») ; vide pour un lien
    Google actualités (chemin codé, sans mots)."""
    if not url or "news.google." in url:
        return ""
    chemin = re.sub(r"^https?://[^/]+", "", url).split("?")[0]
    return " " + " ".join(re.findall(r"[a-z]+", sans_accents(chemin).lower())) + " "


def candidats_commune(titre, texte, communes, mode_url=False, url=""):
    """({lieu: score}, {lieu: pays}) : lieux candidats et force de leurs
    indices (voir extraire_commune).
      * un nom ambigu (NOMS_AMBIGUS : prénom, rivière...) ou un début
        de nom (« Sablé ») ne compte que derrière une tournure forte
        (« à X », « maire de X », dateline) ;
      * le lieu d'une institution (« tribunal administratif de
        Nîmes ») ne compte pas ;
      * une tournure forte vaut pour toute l'énumération qui suit
        (« à Chartres, Caen et Tours ») ;
      * bonus si le lieu est aussi dans l'URL de l'article ;
      * un nom qui est le début d'un autre candidat (« Bagnols » et
        « Bagnols-sur-Cèze ») lui est rattaché."""
    scores = defaultdict(float)
    info = {}
    if mode_url:  # texte d'URL en minuscules : recherche directe dans le référentiel
        low = " " + sans_accents(texte.lower()).replace("-", " ") + " "
        for k, v in communes.repli.items():
            if len(k) > 3 and f" {k.replace('-', ' ')} " in low:
                scores[v] += 3 + (1 if re.search(rf"\b(?:a|mairie d?e?|ville d?e?|maire d?e?)\s{re.escape(k.replace('-', ' '))}\b", low) else 0)
                info[v] = "France"
    strong_pats = [
        (rf"\b(?:mairies?|maires?|villes?|communes?|municipalit[ée]s?|agglom[ée]ration|agglo|m[ée]tropole)\s+(?:(?:RN|LR|PS|UDR|LFI|EELV|DVD)\s+|d'extr[êe]me droite\s+)?(?:de\s+|d'|du\s+)({NOM_PROPRE})", 4),
        (rf"^({NOM_PROPRE})\s*[.|:]\s", 3),  # dateline « Dijon. … », « Castres : … »
        # lieu d'une structure : « l'association Trans Musicales de
        # Rennes », « le Théâtre antique d'Orange », « festival d'Avignon »
        (rf"\b(?i:{TYPES_STRUCTURE})\s+(?:[\w’'-]+\s+){{0,3}}?(?:de\s+|d['’])({NOM_PROPRE})", 3),
        (rf"^({NOM_PROPRE})\s+(?:{VERBES_ACTION})", 2.9),  # « Besançon censure… » (accepté seulement si commune connue)
        (rf"\b(?:à|au)\s+({NOM_PROPRE})", 2),
        (rf"\bprès de\s+({NOM_PROPRE})", 1.5),
        (rf"\b(?:de|d')\s+({NOM_PROPRE})", 0.5),
    ]
    for src, w_src in ((titre, 1.5), (texte, 1.0)):
        for pat, w in strong_pats:
            for m in re.finditer(pat, src):
                if INSTITUTION_AVANT.search(src[max(0, m.start() - 60):m.start(1)]):
                    continue          # « tribunal administratif de Nîmes »
                noms_trouves = [m.group(1)]
                if w >= 2:            # « à Chartres, Caen et Tours »
                    fin = m.end(1)
                    while (suite := SUITE_ENUMERATION.match(src, fin)):
                        noms_trouves.append(suite.group(1))
                        fin = suite.end(1)
                for brut in noms_trouves:
                    raw = re.sub(r"'s$", "", brut.strip(" '"))
                    if raw in STOP_LIEUX or len(raw) < 3:
                        continue
                    name, pays = communes.lookup(raw, prefixe=w >= 2)
                    if name and w < 2 and sans_accents(name).lower() in NOMS_AMBIGUS:
                        continue      # « de Dieudonné », « la Saône » : pas un lieu
                    if name:
                        scores[name] += w * w_src + 2 + (1 if src is titre else 0)
                        info[name] = pays
                    elif w >= 3 and brut is m.group(1):
                        # inconnu du référentiel mais indice fort (maire de X, dateline)
                        scores[raw] += w * w_src * 0.6
                        info[raw] = "?"
    if not scores:  # repli : toute mention d'une grande commune connue
        tout = titre + " " + texte
        vus = set()
        for m in re.finditer(NOM_PROPRE, tout):
            tok = m.group(0)
            if tok in vus or INSTITUTION_AVANT.search(tout[max(0, m.start() - 60):m.start()]):
                continue      # « tribunal administratif de Nîmes » : pas le lieu
            vus.add(tok)
            name, pays = communes.lookup(tok, repli=True, prefixe=False)
            if (name and tok not in STOP_LIEUX
                    and sans_accents(name).lower() not in NOMS_AMBIGUS):
                scores[name] += 1
                info[name] = pays
    # « Bagnols » rattaché à « Bagnols-sur-Cèze » s'ils sont tous deux candidats
    cles = {nom: cle_commune(nom) for nom in scores}
    for court in sorted(scores, key=lambda n: len(cles[n])):
        longs = [n for n in scores if n != court
                 and cles[n].startswith(cles[court] + " ")]
        if len(longs) == 1:
            scores[longs[0]] += scores.pop(court)
            info.pop(court, None)
    # lieu présent dans l'URL de l'article : bonus
    dans_url = mots_url(url) if not mode_url else ""
    if dans_url:
        for nom in scores:
            if f" {cle_commune(nom)} " in dans_url:
                scores[nom] += BONUS_URL
    return scores, info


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
        if not nm or (nm[0].isdigit() and len(nm) < 3):
            continue
        if nm.split()[0] in STOP_LIEUX or nm.lower() in ("rn", "lfi"):
            continue
        label = f"{typ.capitalize()} {nm}"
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
    sents = [titre, *phrases(texte)]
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
                cur = {"auteur_type": typ, "nom": nom, "precision": prec, "orientation": lab, "famille": fam, "score": totaux}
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
            found[("Élu-e", p)] = {"auteur_type": "Élu-e", "nom": p, "precision": "personne", "orientation": lab,
                                       "famille": ORI_FAM[lab], "score": 1.5}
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


def _mots_comparables(texte):
    """Mots d'un texte pour le comparer à un titre : sans le nom du
    média en fin (« Titre - Le Monde »), sans accents ni ponctuation,
    en minuscules."""
    texte = sans_accents(nettoyer_titre(texte or "")).lower()
    return re.findall(r"[a-z0-9]+", texte)


def fait_partie_du_titre(phrase, titre):
    """True si la phrase n'est qu'un morceau du titre (au moins 2 mots,
    à la suite dans le titre) : un titre coupé en plusieurs « phrases »
    par des points de suspension ou un point d'exclamation."""
    mots_p, mots_t = _mots_comparables(phrase), _mots_comparables(titre)
    if len(mots_p) < 2 or len(mots_p) >= len(mots_t):
        return False
    return f" {' '.join(mots_p)} " in f" {' '.join(mots_t)} "


def meme_que_titre(phrase, titre):
    """True si la phrase ne fait que répéter le titre : mêmes mots
    après nettoyage (voir _mots_comparables), ou titre contenu dans la
    phrase (titre suivi du nom du média, « Titre Le Monde », comme dans
    les résumés Google actualités), ou au moins 80 % de mots communs
    pour des longueurs proches."""
    mots_p, mots_t = _mots_comparables(phrase), _mots_comparables(titre)
    if not mots_p or not mots_t:
        return False
    if mots_p == mots_t:
        return True
    texte_p, texte_t = " ".join(mots_p), " ".join(mots_t)
    if texte_t in texte_p and len(mots_p) <= len(mots_t) + 6:
        return True
    communs = len(set(mots_p) & set(mots_t))
    return (communs >= 0.8 * max(len(set(mots_p)), len(set(mots_t)))
            and len(mots_t) >= 4)


def retirer_titre_en_tete(phrase, titre):
    """Phrase sans le titre qu'elle répète au début (« Titre. Suite... »,
    « Titre Suite... » quand le texte colle le titre et la suite sans
    fin de phrase) : le texte qui suit le titre, débarrassé de la
    ponctuation de liaison ; la phrase telle quelle si elle ne commence
    pas par le titre (mots comparés comme dans meme_que_titre)."""
    mots_t = _mots_comparables(titre)
    if not mots_t:
        return phrase
    trouves = 0
    for m in re.finditer(r"[A-Za-zÀ-ÿ0-9]+", phrase):
        mots_m = _mots_comparables(m.group(0))
        if not mots_m:
            continue
        if mots_m[0] != mots_t[trouves]:
            return phrase
        trouves += 1
        if trouves == len(mots_t):
            reste = phrase[m.end():].lstrip(" \t\"'»«”“.:;,!?…-–—|")
            return reste or phrase
    return phrase


def construire_description(titre, texte, phrases_action):
    """Description courte (450 caractères au plus) : phrases qui
    contiennent une action d'entrave (phrases_action), sinon première
    phrase du texte. Une phrase qui ne fait que répéter le titre
    (meme_que_titre : nom du média en fin, ponctuation, accents
    ignorés) n'est jamais retenue : la description est vide plutôt
    qu'une copie du titre ; une phrase qui commence par le titre perd
    ce début (retirer_titre_en_tete)."""
    picks = []
    for s in phrases_action:
        # copie du titre (« Titre - Média » compris) ou morceau du titre :
        # écartée ; sinon le titre répété en tête est retiré
        if meme_que_titre(s, titre) or fait_partie_du_titre(s, titre):
            continue
        s = retirer_titre_en_tete(s, titre)
        if s not in picks:
            picks.append(s)
        if len(" ".join(picks)) > 300:
            break
    if picks:
        return " ".join(picks)[:450], "M"
    for phrase in phrases(texte):
        if not (meme_que_titre(phrase, titre) or fait_partie_du_titre(phrase, titre)):
            return retirer_titre_en_tete(phrase, titre)[:450], "F"
    return "", ""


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
    d'une pre_source qui commence par le titre est ignoré (résumé Google :
    le titre, puis les titres d'autres articles) ; le texte d'une source
    qui commence par le titre (sous-titre égal au titre, titre repris en
    tête de page) perd seulement ce début, jamais tout le texte ; une
    source sans texte est lue dans les mots de son URL ; les textes de
    page qui ne sont pas l'article sont retirés (`retirer_textes_parasites`)."""
    titre = normaliser_texte(titre)
    corps = retirer_textes_parasites(normaliser_texte(corps))
    if corps and titre and sans_accents(corps.lower()).startswith(
            sans_accents(nettoyer_titre(titre).lower())[:60]):
        if cible_type == "source":
            reste = retirer_titre_en_tete(corps, nettoyer_titre(titre))
            if reste != corps and len(_mots_comparables(reste)) <= 6:
                corps = ""          # le titre suivi du seul nom du média
            else:
                corps = reste
        else:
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

    # communes : principale + candidates secondaires assez solides
    com, pays, conf_com, alt = extraire_commune(title_c, texte, communes, mode_url, url)
    scores_lieux, _ = candidats_commune(title_c, texte, communes, mode_url, url)
    terr = extraire_territoire(full)
    if not pays:
        mp = re.search(r"\b(" + "|".join(map(re.escape, PAYS)) + r")\b", full)
        pays = (mp.group(1).replace("Floride", "États-Unis")
                .replace("Ontario", "Canada") if mp
                else ("France" if terr else ""))
    # une commune secondaire n'est gardée que si son indice est assez
    # fort (au moins « à X » dans le texte) et pas trop loin de la
    # principale : les lieux simplement cités (« de Paris ») sont
    # écartés ; hors du département de la principale, il faut en plus
    # qu'elle soit dans le titre ou l'URL (Paris cité comme siège d'un
    # ministère ou d'une société n'est pas un lieu du cas)
    meilleur = scores_lieux.get(com, 0)
    # département de la principale, homonymes départagés (Castres : 81,
    # Valence : 26) : sinon le filtre ne s'appliquerait pas aux cas dont
    # la commune principale a des homonymes
    deps_principale = communes.departement_retenu(com, terr) if com else set()
    dans_url = mots_url(url)
    noms = [com] if com else []
    for cand in (alt.split(";") if alt else []):
        score = scores_lieux.get(cand, 0)
        if not (cand and cand != com and communes.lookup(cand)[1] == "France"
                and cand in title_c + " " + texte
                and score >= SCORE_COMMUNE_SECONDAIRE
                and score >= PART_COMMUNE_SECONDAIRE * meilleur):
            continue
        if (len(deps_principale) == 1
                and not (communes.departements(cand) & deps_principale)
                and cand not in title_c
                and f" {cle_commune(cand)} " not in dans_url):
            continue
        noms.append(cand)
    noms = noms[:3]
    # départements des lieux sans homonyme : départagent les autres
    deps_cas = set()
    for nom in noms:
        deps = communes.departements(nom)
        if len(deps) == 1:
            deps_cas |= deps
    liste_communes = []
    for rang, nom in enumerate(noms):
        if communes.lookup(nom)[1] != "France":
            ids, note = [], "hors France"
        else:
            autres = deps_cas - (communes.departements(nom)
                                 if len(communes.departements(nom)) == 1 else set())
            ids, note = communes.identifiants(nom, terr, autres)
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
        motif = {ligne: p for ligne, p, _ in CONSEQUENCES}[lab]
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
    # description : jamais tirée des mots de l'URL (texte en minuscules,
    # sans phrase) ; vide si la source n'a pas de texte
    desc, cd = (("", "") if mode_url
                else construire_description(title_c, texte, phrases_action))
    champs["description"] = (desc[:LONGUEUR_DESCRIPTION], cd, "")

    confiances = {k: champs[k][1] for k in CHAMPS_CAS if k in champs}
    confiances["auteurs"] = auteurs[0]["confiance"] if auteurs else ""
    confiances["communes"] = liste_communes[0]["confiance"] if liste_communes else ""
    niveau = round(100 * sum(POIDS_CONFIANCE[confiances.get(k, "")]
                             for k in CHAMPS_NIVEAU) / len(CHAMPS_NIVEAU))
    return {"champs": champs, "auteurs": auteurs, "communes": liste_communes,
            "niveau": niveau, "texte": origine}
