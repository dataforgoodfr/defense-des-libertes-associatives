"""
score_detection.py v3.0 — score de détection des cas d'entrave
==============================================================

DFG libertés culturelles. Score de détection des cas : il décide quels
articles scraper et lesquels deviennent un brouillon de cas.
Bibliothèque standard uniquement : les
poids sont lus dans un fichier JSON produit par entrainer_score.py
(seul script qui utilise numpy/scipy, en développement).

Principe
--------
1. Le texte est décrit par des CRITÈRES binaires explicables
   (fonction caracteristiques) :
   - « mot:<nom> » : un mot-clé du LEXIQUE est présent (mots entiers :
     « opéra » ne matche pas « opération ») ;
   - « titre:<famille> » : la famille est présente dans le titre ;
   - « cooc:... » : une action d'entrave et un objet culturel dans la
     même phrase, ou dans le titre (c'est la combinaison qui signe
     un cas, pas les mots isolés) ;
   - « seul:... » : une famille présente sans sa complémentaire
     (entrave sans objet culturel, réaction sans entrave...) ;
   - « nb familles ... » : nombre de mots distincts d'une famille,
     ramené entre 0 et 1 (plafond 4).
   La commune et le parti politique ne sont PAS des critères : ce
   sont des champs à extraire, pas des signes d'entrave.
2. Chaque critère a un poids appris (régression logistique) ; le
   score est la probabilité estimée × 100 :
       score = round(100 / (1 + exp(-(constante + Σ poids × critère))))
   Deux jeux de poids : « pre_source » (titre + résumé du flux,
   décision de récupérer la page / de créer le cas) et « source »
   (titre + texte de la page, confirmation).
3. Un seuil unique par type de cible donne la décision (fonction
   decision) : score >= seuil -> « retenir » (un cas possible est créé,
   à valider par une personne dans NocoDB), sinon « écarter ». Seuils
   réglables dans config/parametres.toml, section [detection]
   (seuil_pre_source, seuil_source ; défaut 60 et 50), sans toucher au
   modèle : le modèle donne la probabilité, le seuil est un choix
   d'exploitation (combien de cas à valider pour combien de cas
   manqués).
4. Les contributions (poids × critère) expliquent chaque score ;
   nlp_scoring.py les écrit dans scores_criteres.

Modifier le lexique change les critères : réentraîner ensuite
(entrainer_score.py), sinon les nouveaux critères ont un poids nul.

Usage en bibliothèque :
    from scoring import score_detection as SD
    modele = SD.charger_modele()             # fichier par défaut
    r = SD.evaluer(modele, "pre_source", titre, resume)
    r["score"], r["decision"], r["contributions"]
"""

import json
import math
import os
import re

from commun import reglages as REGLAGES

VERSION = "v3.0"

ICI = os.path.dirname(os.path.abspath(__file__))
FICHIER_MODELE = os.path.join(ICI, "modele_score_v2.json")

# ------------------------------------------------------------------
# Lexique : (famille, nom du critère, expression régulière)
# ------------------------------------------------------------------
# Mots-clés : fichier externe config/lexique_score.toml (famille, nom,
# motif ; {D} / {F} = début / fin de mot), modifiable sans toucher au
# code — réentraîner ensuite le modèle (entrainer_score.py). Motifs
# compilés insensibles à la casse. Familles :
#   culture  : objet culturel (œuvre, lieu, métier, événement) ;
#   entrave  : action d'entrave ;
#   auteur   : auteurs typiques d'une entrave (indices faibles) ;
#   reaction : réaction ou suite judiciaire (faibles seules) ;
#   negatif  : autres causes d'annulation, autres sujets.
D = r"(?<!\w)"
F = r"(?!\w)"
LEXIQUE = [(e["famille"], e["nom"], e["motif"].replace("{D}", D).replace("{F}", F))
           for e in REGLAGES.charger("lexique_score")["mot"]]
FAMILLES = ("culture", "entrave", "auteur", "reaction", "negatif")

_LEXIQUE_C = [(fam, nom, re.compile(motif, re.I)) for fam, nom, motif in LEXIQUE]
# une expression par famille (alternative des motifs) : sert aux
# tests « la famille est-elle dans cette phrase ? », bien plus
# rapides qu'une boucle sur chaque motif
_PAR_FAMILLE = {
    fam: re.compile("|".join(f"(?:{m})" for f_, _, m in LEXIQUE if f_ == fam), re.I)
    for fam in FAMILLES}

# critères calculés en plus des « mot:<nom> » (ordre = ordre du modèle)
CRITERES_COMPOSES = (
    "titre:culture", "titre:entrave", "titre:auteur", "titre:reaction",
    "titre:negatif",
    "cooc:entrave+culture même phrase", "cooc:entrave+culture dans le titre",
    "cooc:auteur+entrave même phrase",
    "seul:réaction sans entrave", "seul:entrave sans culture",
    "seul:culture sans entrave",
    "nb familles entrave", "nb familles culture", "texte vide")


def liste_criteres():
    """Tous les critères possibles, dans un ordre stable."""
    return [f"mot:{nom}" for _, nom, _ in LEXIQUE] + list(CRITERES_COMPOSES)


# ------------------------------------------------------------------
# Préparation du texte
# ------------------------------------------------------------------

def _propre(s):
    s = "" if s is None else str(s)
    return re.sub(r"\s+", " ", s.replace("’", "'").replace(" ", " ")).strip()


def titre_sans_media(titre):
    """Retire le suffixe « - Le Monde », « | France 3 » ajouté par
    certains flux (Google actualités notamment)."""
    return re.sub(r"\s+[-|–]\s+[^-|–]{2,45}$", "", titre).strip()


def texte_de_l_url(url):
    """Mots lisibles du chemin d'une URL (« /culture/le-maire-annule-
    le-concert_123456.html » -> « le maire annule le concert ») :
    dernier recours quand une source n'a pas de contenu."""
    chemin = re.sub(r"^https?://[^/]+", "", url or "").split("?")[0]
    morceaux = []
    for seg in chemin.split("/"):
        seg = re.sub(r"\.(html?|php)$", "", seg)
        seg = re.sub(r"[_-][0-9a-f]{6,}(?:-[0-9a-f]{3,})*$", "", seg, flags=re.I)
        seg = re.sub(r"[_-]\d{5,}.*$", "", seg)
        if "-" in seg and len(seg) > 8 and not re.fullmatch(r"[\d-]+", seg):
            morceaux.append(seg.replace("-", " ").replace("_", " "))
    return " ".join(morceaux)


def preparer(cible_type, titre, corps, url=None):
    """(titre, corps) vus par le score.
    pre_source : corps = résumé du flux, ignoré s'il ne fait que
    répéter le titre. source : corps = texte de la page, à défaut
    les mots de l'URL."""
    titre = titre_sans_media(_propre(titre))
    corps = _propre(corps)
    if cible_type == "source":
        if not corps:
            corps = texte_de_l_url(url)
        if not titre:
            titre = corps[:150]
    elif corps and titre and corps.lower().startswith(titre.lower()[:60]):
        corps = ""
    return titre, corps


def _phrases(texte):
    return [p for p in re.split(r"(?<=[.!?…])\s+|\s+[|:]\s+", texte) if p.strip()]


# ------------------------------------------------------------------
# Critères
# ------------------------------------------------------------------

def caracteristiques(titre, corps):
    """Retourne ({critère: valeur entre 0 et 1}, {famille: {noms}})
    pour un texte déjà préparé. Seuls les critères non nuls sont
    présents dans le dictionnaire."""
    x = {}
    complet = (titre + ". " + corps).strip() if corps else titre
    trouves = {}
    for fam, nom, rx in _LEXIQUE_C:
        if rx.search(complet):
            x[f"mot:{nom}"] = 1.0
            trouves.setdefault(fam, set()).add(nom)
            if titre and rx.search(titre):
                x[f"titre:{fam}"] = 1.0

    def dans(phrase, fam):
        return fam in trouves and _PAR_FAMILLE[fam].search(phrase) is not None

    phrases = _phrases(complet) or [complet]
    if any(dans(p, "entrave") and dans(p, "culture") for p in phrases):
        x["cooc:entrave+culture même phrase"] = 1.0
    if titre and dans(titre, "entrave") and dans(titre, "culture"):
        x["cooc:entrave+culture dans le titre"] = 1.0
    if any(dans(p, "auteur") and dans(p, "entrave") for p in phrases):
        x["cooc:auteur+entrave même phrase"] = 1.0
    if trouves.get("reaction") and not trouves.get("entrave"):
        x["seul:réaction sans entrave"] = 1.0
    if trouves.get("entrave") and not trouves.get("culture"):
        x["seul:entrave sans culture"] = 1.0
    if trouves.get("culture") and not trouves.get("entrave"):
        x["seul:culture sans entrave"] = 1.0
    for fam in ("entrave", "culture"):
        if trouves.get(fam):
            x[f"nb familles {fam}"] = min(len(trouves[fam]), 4) / 4
    if len(complet) < 15:
        x["texte vide"] = 1.0
    return x, trouves


# ------------------------------------------------------------------
# Modèle
# ------------------------------------------------------------------

class ModeleAbsent(Exception):
    """Fichier de modèle introuvable ou illisible."""


def charger_modele(chemin=FICHIER_MODELE):
    """Lit le modèle JSON (format écrit par entrainer_score.py) :
    {"version", "date_entrainement", "pre_source": {"constante",
    "poids": {critère: poids}, "seuils": {"bas", "haut"}},
    "source": {...}, "evaluation": {...}}."""
    try:
        with open(chemin, encoding="utf-8") as f:
            modele = json.load(f)
    except (OSError, ValueError) as e:
        raise ModeleAbsent(f"{chemin} : {type(e).__name__}: {e}") from e
    for cible in ("pre_source", "source"):
        if cible not in modele or "poids" not in modele[cible]:
            raise ModeleAbsent(f"{chemin} : section « {cible} » absente")
    return modele


def libelle(modele):
    """Valeur de scores.moteur_version pour ce moteur et ce modèle."""
    numero = f" n°{modele['numero']}" if modele.get("numero") else ""
    return (f"score_detection {VERSION} (modèle "
            f"{modele.get('date_entrainement', '?')}{numero})")


# décisions possibles, la première est le rejet
DECISIONS = {"pre_source": ("écarter", "retenir"),
             "source": ("écarter", "retenir")}
DECISION_CAS = "retenir"
# seuils par défaut (config/parametres.toml, [detection]) : choisis le
# 02/12/2026 sur la revue des cas du 18 au 29/11 (voir docs/progress.md)
SEUILS_DEFAUT = {"pre_source": 60, "source": 50}


def seuil(cible_type):
    """Seuil de création d'un cas pour le type de cible, lu dans
    config/parametres.toml ([detection] seuil_pre_source / seuil_source,
    entier de 0 à 100), sinon la valeur par défaut."""
    try:
        valeur = REGLAGES.valeur("parametres", "detection",
                                 f"seuil_{cible_type}",
                                 defaut=SEUILS_DEFAUT[cible_type])
    except REGLAGES.ConfigurationInvalide:
        valeur = SEUILS_DEFAUT[cible_type]
    if not isinstance(valeur, (int, float)) or not 0 <= valeur <= 100:
        return SEUILS_DEFAUT[cible_type]
    return valeur


def decision(cible_type, score, seuil_cible=None):
    """« retenir » si le score atteint le seuil (un cas possible est
    créé), sinon « écarter »."""
    limite = seuil(cible_type) if seuil_cible is None else seuil_cible
    return DECISIONS[cible_type][1 if score >= limite else 0]


def evaluer(modele, cible_type, titre, corps, url=None):
    """Score d'une cible. Retourne {"score": 0-100, "decision",
    "contributions": [(critère, poids × valeur), ...] triées par
    importance décroissante (valeur absolue)}."""
    titre, corps = preparer(cible_type, titre, corps, url)
    x, _ = caracteristiques(titre, corps)
    jeu = modele[cible_type]
    poids = jeu["poids"]
    z = float(jeu.get("constante", 0.0))
    contributions = []
    for critere, valeur in x.items():
        c = poids.get(critere, 0.0) * valeur
        if c:
            contributions.append((critere, c))
            z += c
    # logistique stable numériquement (pas de débordement d'exp)
    proba = 1 / (1 + math.exp(-z)) if z >= 0 else math.exp(z) / (1 + math.exp(z))
    score = round(100 * proba)
    contributions.sort(key=lambda c: -abs(c[1]))
    return {"score": score, "decision": decision(cible_type, score),
            "contributions": contributions}


def resume_criteres(resultat, nb=6):
    """Texte court pour scores.criteres : « décision ; +critère ;
    -critère ... » (contributions les plus fortes)."""
    parties = [resultat["decision"]]
    for critere, c in resultat["contributions"][:nb]:
        parties.append(("+" if c > 0 else "-") + critere)
    return " ; ".join(parties)
