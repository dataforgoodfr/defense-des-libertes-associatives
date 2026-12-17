"""
perimetre.py v1.2 — contrôle du périmètre de l'observatoire
===========================================================

DFG libertés culturelles. L'observatoire recense les cas survenus en
FRANCE et s'appuie sur des articles en FRANÇAIS. Ce module repère les
cibles hors de ce périmètre ; nlp_scoring.scorer_v2 les écarte quel
que soit leur score (statut « écartée ») et trace la raison dans
scores_criteres (critère « hors périmètre »).

Ce n'est pas un critère du score : le score mesure « est-ce une
entrave à la création ? », le périmètre « est-ce un cas pour
l'observatoire ? ». Les garder séparés évite de réentraîner le modèle
et laisse la raison lisible.

Trois contrôles, dans cet ordre :

1. Langue (detecter_langue) : proportion de mots-outils propres à
   chaque langue (« the », « und », « los »...) parmi les mots du
   texte. Écrit autrement qu'en français (avec assez de mots pour en
   juger) -> hors périmètre « langue ». Les écritures arabe et
   cyrillique sont reconnues à leurs caractères.

2. Presse étrangère (presse_etrangere) : article d'un média étranger
   (domaine .be, .ch, .ca... ou média listé, voir la section
   [presse_etrangere] du lexique) -> hors périmètre « presse
   étrangère », quel que soit le lieu du cas : les cas français sont
   couverts par la presse française. Réglage exclure_presse_etrangere.

3. Lieu (localiser) : un cas est écarté comme « étranger » quand
   a) le lieu principal trouvé par l'extraction de la commune
      (extraction_grille.extraire_commune) est une ville étrangère
      (« à Bruxelles », dateline « Montréal : ... »), avec une
      confiance haute ou moyenne ;
   b) sinon, quand AUCUN lieu français n'a été trouvé avec une
      confiance haute ou moyenne et que les indices étrangers
      atteignent SEUIL_ETRANGER points :
        pays dans le titre (« en Belgique », « au Québec ») : 2 ;
        pays dans le texte (repris du titre ou non) : 1 par pays
        distinct (2 au plus) ;
        ville étrangère citée sans être le lieu principal : 1 ;
        média étranger (domaine .be, .ch, .ca... ou liste) : 2.
   Un lieu français identifié l'emporte toujours (b) : en cas de
   doute on garde l'article, pour ne pas perdre de vrai cas.
   Un REPÈRE français (festival, lieu ou institution connus,
   [france] du lexique : Rock en Seine, Bataclan, Conseil d'État...)
   présent dans le titre ou le texte l'emporte aussi sur a) et b).

Lexiques : config/lexique_perimetre.toml (pays, médias étrangers) et
config/lexiques_extraction.toml (villes étrangères). Réglages :
config/parametres.toml, section [perimetre].

Usage :
    from scoring import perimetre as PERIM
    raison = PERIM.hors_perimetre(titre, corps, url, communes)
    # None (dans le périmètre) ou {"motif": "langue" | "presse étrangère"
    #                                       | "étranger",
    #                              "detail": "texte lisible"}
"""

import os
import re

from commun import reglages as REGLAGES
from commun import urls as URLS
from scoring import extraction_grille as EXT

ICI = os.path.dirname(os.path.abspath(__file__))

VERSION = "v1.2"

# ------------------------------------------------------------------
# Réglages (config/parametres.toml, [perimetre])
# ------------------------------------------------------------------


def reglages():
    """Réglages du contrôle, avec valeurs par défaut si la section ou
    le fichier manque."""
    try:
        section = REGLAGES.valeur("parametres", "perimetre", defaut={}) or {}
    except REGLAGES.ConfigurationInvalide:
        section = {}
    return {
        "activer": bool(section.get("activer", True)),
        "langues_acceptees": list(section.get("langues_acceptees", ["fr"])),
        "exclure_etranger": bool(section.get("exclure_etranger", True)),
        "exclure_presse_etrangere": bool(
            section.get("exclure_presse_etrangere", True)),
        "min_mots_langue": int(section.get("min_mots_langue", 12)),
    }


# ------------------------------------------------------------------
# 1. Langue
# ------------------------------------------------------------------
# Mots-outils DISTINCTIFS de chaque langue : on évite ceux que le
# français partage (« de », « la », « en », « a »...) pour qu'un mot
# compté signe bien la langue. Une dizaine de mots très fréquents par
# langue suffit sur un titre + résumé.
MOTS_OUTILS = {
    "fr": {"le", "les", "des", "du", "et", "est", "une", "dans", "pour",
           "qui", "sur", "pas", "au", "aux", "avec", "par", "ce", "cette",
           "ses", "ont", "été", "plus", "mais", "leur", "après", "selon",
           "où", "être", "aussi", "contre", "lors", "depuis"},
    "en": {"the", "and", "of", "to", "is", "that", "for", "with", "was",
           "are", "this", "from", "at", "by", "has", "have", "will",
           "after", "its", "it", "his", "their", "been", "which", "who"},
    "es": {"el", "los", "las", "del", "por", "para", "una", "su", "al",
           "lo", "como", "pero", "más", "fue", "este", "esta", "sus",
           "sobre", "también", "muy"},
    "it": {"di", "che", "è", "per", "della", "gli", "nel", "alla",
           "sono", "anche", "dei", "delle", "questo", "più", "stato"},
    "de": {"der", "die", "und", "das", "ist", "nicht", "den", "mit", "von",
           "zu", "sich", "auf", "für", "ein", "eine", "dem", "auch", "wird",
           "wurde", "nach", "bei"},
    "nl": {"het", "een", "van", "zijn", "voor", "met", "niet", "dat",
           "werd", "ook", "naar", "bij", "wordt", "deze"},
    "pt": {"das", "dos", "em", "uma", "com", "não", "foi", "pelo",
           "pela", "seu", "sua", "também"},
}
# Écartés car courants en français : « il », « non », « y », « en »,
# « entre », « mais », « con »... Un mot-outil présent dans deux
# langues (« para » : es/pt) compte pour les deux ; le total départage.
_MOT = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?", re.U)
_ARABE = re.compile(r"[؀-ۿ]")
_CYRILLIQUE = re.compile(r"[Ѐ-ӿ]")
_LETTRE = re.compile(r"[^\W\d_]", re.U)


def detecter_langue(texte, min_mots=12):
    """(code langue, part des mots-outils de cette langue) ou
    (None, 0.0) si le texte est trop court ou sans mot-outil reconnu.

    Le code est celui de la langue qui a le plus de mots-outils ; la
    part (0 à 1) est sa proportion parmi tous les mots-outils trouvés :
    0.9 = sans ambiguïté, 0.5 = mélange (citation, nom d'œuvre...)."""
    texte = texte or ""
    lettres = _LETTRE.findall(texte)
    if lettres:
        # écritures non latines : décidées à la proportion de lettres
        for code, rx in (("ar", _ARABE), ("ru", _CYRILLIQUE)):
            if len(rx.findall(texte)) / len(lettres) > 0.3:
                return code, 1.0
    mots = [m.lower() for m in _MOT.findall(texte.replace("’", "'"))]
    if len(mots) < min_mots:
        return None, 0.0
    comptes = {code: sum(1 for m in mots if m in outils)
               for code, outils in MOTS_OUTILS.items()}
    total = sum(comptes.values())
    if total < 3:
        return None, 0.0
    code = max(comptes, key=comptes.get)
    return code, comptes[code] / total


def controle_langue(texte, regl):
    """Raison « langue » ou None. N'écarte que si la langue détectée
    n'est pas acceptée ET domine nettement (part ≥ 0.6) ET que le
    français est presque absent (part < 0.2) : un article français qui
    cite un titre anglais reste dans le périmètre."""
    code, part = detecter_langue(texte, regl["min_mots_langue"])
    if code is None or code in regl["langues_acceptees"]:
        return None
    if part < 0.6:
        return None
    if "fr" in regl["langues_acceptees"] and code not in ("ar", "ru"):
        mots = [m.lower() for m in _MOT.findall(texte.replace("’", "'"))]
        fr = sum(1 for m in mots if m in MOTS_OUTILS["fr"])
        tous = sum(1 for m in mots if any(m in o for o in MOTS_OUTILS.values()))
        if tous and fr / tous >= 0.2:
            return None
    return {"motif": "langue",
            "detail": f"langue : {code} ({round(100 * part)} % des mots-outils)"}


# ------------------------------------------------------------------
# 2. Lieu
# ------------------------------------------------------------------
SEUIL_ETRANGER = 3

_LEX = REGLAGES.charger("lexique_perimetre")
# (pays, expression de la tournure) ; mots entiers, casse ignorée
# sauf la majuscule du nom de pays, portée par le lexique
LOCATIFS = [(pays, re.compile(r"(?<!\w)" + re.escape(forme) + r"(?!\w)", re.I))
            for pays, formes in _LEX.get("pays", {}).items() for forme in formes]
SUFFIXES_ETRANGERS = tuple(_LEX.get("medias", {}).get("suffixes", []))
DOMAINES_ETRANGERS = set(_LEX.get("medias", {}).get("domaines", []))
_REPERES = _LEX.get("france", {}).get("reperes", [])
REPERES_FRANCE = re.compile(r"(?<!\w)(" + "|".join(
    re.escape(r) for r in sorted(_REPERES, key=len, reverse=True))
    + r")(?!\w)", re.I) if _REPERES else None


def reperes_france(texte):
    """Repères français ([france] du lexique) cités dans le texte."""
    if REPERES_FRANCE is None:
        return []
    return sorted({m.group(1) for m in REPERES_FRANCE.finditer(texte or "")})
# villes étrangères (lexique de l'extraction) en mots entiers
_VILLES = re.compile(r"(?<!\w)(" + "|".join(
    re.escape(v) for v in sorted(EXT.VILLES_ETRANGERES, key=len, reverse=True))
    + r")(?!\w)") if EXT.VILLES_ETRANGERES else None


def media_etranger(url):
    """Domaine de l'URL s'il désigne un média étranger, sinon ''."""
    dom = URLS.domaine(url or "") if url else ""
    if not dom:
        return ""
    if dom in DOMAINES_ETRANGERS or any(dom.endswith("." + d) for d in DOMAINES_ETRANGERS):
        return dom
    return dom if dom.endswith(SUFFIXES_ETRANGERS) else ""


_PRESSE = _LEX.get("presse_etrangere", {})
SUFFIXES_FRANCE = tuple(_PRESSE.get("suffixes_france", [".fr"]))
SUFFIXES_GENERIQUES = tuple(_PRESSE.get("suffixes_generiques", []))
DOMAINES_FRANCE = set(_PRESSE.get("domaines_france", []))
NOMS_PRESSE_ETRANGERE = {n.casefold() for n in _PRESSE.get("noms", [])}


def _dans_liste(dom, domaines):
    """True si dom est l'un des domaines ou l'un de leurs
    sous-domaines (ici.radio-canada.ca pour radio-canada.ca)."""
    return dom in domaines or any(dom.endswith("." + d) for d in domaines)


def presse_etrangere(url, nom=""):
    """Raison lisible si l'article vient de la presse étrangère, sinon
    '' (règle : section [presse_etrangere] du lexique). url : URL de
    l'article ou du site du média ; nom : nom du média affiché par
    Google actualités, s'il est connu."""
    dom = URLS.domaine(url or "") if url else ""
    if dom and _dans_liste(dom, DOMAINES_FRANCE):
        return ""                        # média français déclaré
    if dom and _dans_liste(dom, DOMAINES_ETRANGERS):
        return f"média étranger {dom}"
    suffixe = "." + dom.rsplit(".", 1)[-1] if dom else ""
    if (len(suffixe) == 3 and not dom.endswith(SUFFIXES_FRANCE)
            and suffixe not in SUFFIXES_GENERIQUES):
        return f"domaine étranger {dom}"
    # nom affiché par Google (média sans domaine reconnu, ou en .com)
    if nom and nom.strip().casefold() in NOMS_PRESSE_ETRANGERE:
        return f"média étranger « {nom.strip()} »"
    return ""


def pays_cites(texte):
    """{pays: première tournure trouvée} pour les tournures locatives
    du lexique présentes dans le texte."""
    trouves = {}
    for pays, rx in LOCATIFS:
        if pays not in trouves:
            m = rx.search(texte or "")
            if m:
                trouves[pays] = m.group(0)
    return trouves


def localiser(titre, corps, url, communes):
    """Analyse des lieux : dict {"lieu", "pays_lieu", "confiance",
    "points", "indices"} — lieu principal de l'extraction, et indices
    étrangers comptés selon la règle b) du module."""
    lieu, pays_lieu, conf, _ = EXT.extraire_commune(titre or "", corps or "", communes)
    indices, points = [], 0
    p_titre = pays_cites(titre)
    for forme in p_titre.values():
        indices.append(f"titre « {forme} »")
    if p_titre:
        points += 2
    # un pays du titre repris dans le texte compte aussi : la
    # répétition confirme que l'action s'y déroule
    p_texte = pays_cites(corps)
    for _pays, forme in list(p_texte.items())[:2]:
        indices.append(f"texte « {forme} »")
        points += 1
    if _VILLES is not None:
        villes = {v for v in _VILLES.findall((titre or "") + " " + (corps or ""))
                  if v != lieu}
        if villes:
            indices.append("ville " + ", ".join(sorted(villes)[:2]))
            points += 1
    dom = media_etranger(url)
    if dom:
        indices.append(f"média {dom}")
        points += 2
    return {"lieu": lieu, "pays_lieu": pays_lieu, "confiance": conf,
            "points": points, "indices": indices}


def controle_lieu(titre, corps, url, communes):
    """Raison « étranger » ou None (voir règles a et b du module)."""
    loc = localiser(titre, corps, url, communes)
    if reperes_france((titre or "") + " " + (corps or "")):
        return None                      # repère français
    fiable = loc["confiance"] in ("H", "M")
    if loc["lieu"] and fiable and loc["pays_lieu"] and loc["pays_lieu"] != "France":
        return {"motif": "étranger",
                "detail": f"étranger : {loc['lieu']} ({loc['pays_lieu']}), "
                          "lieu principal"}
    if loc["lieu"] and fiable and loc["pays_lieu"] == "France":
        return None
    if loc["points"] >= SEUIL_ETRANGER:
        return {"motif": "étranger",
                "detail": "étranger : " + " ; ".join(loc["indices"])
                          + f" ({loc['points']} points, aucun lieu français)"}
    return None


# ------------------------------------------------------------------
# Contrôle complet
# ------------------------------------------------------------------

def hors_perimetre(titre, corps, url=None, communes=None, regl=None):
    """None si la cible est dans le périmètre, sinon {"motif",
    "detail"}. communes : EXT.ReferentielCommunes (à défaut, les
    seules communes embarquées) ; regl : réglages (défaut : config)."""
    regl = regl or reglages()
    if not regl["activer"]:
        return None
    texte = ((titre or "") + ". " + (corps or "")).strip(". ")
    raison = controle_langue(texte, regl)
    if raison:
        return raison
    if regl.get("exclure_presse_etrangere", True):
        presse = presse_etrangere(url)
        if presse:
            return {"motif": "presse étrangère",
                    "detail": "presse étrangère : " + presse}
    if regl["exclure_etranger"]:
        return controle_lieu(titre, corps, url,
                             communes or EXT.ReferentielCommunes())
    return None
