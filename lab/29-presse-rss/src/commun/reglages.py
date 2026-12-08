"""
reglages.py — lecture des fichiers de configuration externes (config/)
=====================================================================

Usage : from commun import reglages as REGLAGES ; REGLAGES.charger("poller")

Les réglages métier modifiables sans toucher au code sont dans des
fichiers TOML du dossier config/ du travail (lab/29-presse-rss/config/ ; format lisible,
commentaires autorisés ; lu par la bibliothèque standard, tomllib) :

  config/poller.toml            réglages du poller (réseau, scraping,
                                Google actualités)
  config/parametres.toml        mode de travail (mise au point /
                                production), confiances retenues,
                                contrôle du périmètre
  config/lexique_score.toml     mots-clés du score de détection v2
  config/lexique_perimetre.toml pays, médias étrangers, repères
                                français (contrôle du périmètre)
  config/lexiques_extraction.toml  lexiques de l'extraction des champs
                                (types d'entrave, motifs, secteurs,
                                conséquences, partis, personnes...)

Un fichier absent ou mal écrit arrête le script avec un message qui
dit lequel et où (ligne, colonne) : on ne travaille jamais avec une
configuration à moitié lue.

Expressions régulières dans un fichier TOML : les écrire entre
apostrophes simples '...' (ou triples '''...''' si le motif contient
lui-même une apostrophe) : rien n'y est alors interprété, « \\b » s'écrit
\\b tel quel.
"""

import os
import tomllib

# dossier du travail (lab/29-presse-rss/) : src/commun/<ce fichier>
# -> trois niveaux au-dessus
RACINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DOSSIER = os.path.join(RACINE, "config")
_CACHE = {}


class ConfigurationInvalide(Exception):
    """Fichier de configuration absent ou illisible."""


def charger(nom, dossier=None):
    """Contenu (dict) de config/<nom>.toml, lu une seule fois."""
    chemin = os.path.join(dossier or DOSSIER, f"{nom}.toml")
    if chemin not in _CACHE:
        try:
            with open(chemin, "rb") as f:
                _CACHE[chemin] = tomllib.load(f)
        except FileNotFoundError:
            raise ConfigurationInvalide(
                f"fichier de configuration absent : {chemin}") from None
        except tomllib.TOMLDecodeError as e:
            raise ConfigurationInvalide(f"{chemin} mal écrit : {e}") from e
    return _CACHE[chemin]


def valeur(nom, *cles, defaut=None):
    """Valeur config/<nom>.toml[cle1][cle2]..., ou defaut si absente."""
    v = charger(nom)
    for cle in cles:
        if not isinstance(v, dict) or cle not in v:
            return defaut
        v = v[cle]
    return v
