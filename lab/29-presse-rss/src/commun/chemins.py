"""
chemins.py — emplacement de la base SQLite, commun à tous les scripts
====================================================================

La base vit à la racine du Lab, partagée par tous les travaux (ils
alimentent les mêmes tables pre_sources, sources et cas) :
lab/data/libertes_culturelles.db, QUEL QUE SOIT le dossier depuis
lequel un script est lancé. Le dossier data/ n'est pas versionné
(.gitignore). Les fichiers produits par un travail (rapports, journaux)
restent dans son dossier : lab/29-presse-rss/output/ et
lab/29-presse-rss/monitoring/.

Règles pour l'option --db :
- chemin absolu : utilisé tel quel ;
- chemin relatif : cherché d'abord depuis le dossier du travail, puis
  depuis le répertoire courant (pour une base de test posée ailleurs) ;
  une base à CRÉER (init_base.py) l'est toujours depuis le dossier du
  travail.
"""

import os

# dossier du travail (lab/29-presse-rss/) : config/, output/ et
# monitoring/ y sont rangés ; src/commun/<ce fichier> -> trois niveaux
# au-dessus
RACINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# dossier du Lab (lab/) : la base, commune à tous les travaux, est dans
# lab/data/
LAB = os.path.dirname(RACINE)
BASE_DEFAUT = os.path.join(LAB, "data", "libertes_culturelles.db")
# dossier des fichiers produits (rapports CSV, exports) : hors de data/,
# pour pouvoir les partager sans donner accès à la base
SORTIES = os.path.join(RACINE, "output")
# chemin affiché dans les aides (--help), relatif au dossier du travail
BASE_AFFICHEE = os.path.relpath(BASE_DEFAUT, RACINE).replace(os.sep, "/")


def ajouter_option_db(parser, aide="base SQLite", defaut=None):
    """Déclare l'option --db d'un script, avec le même défaut et la même
    aide partout : un changement d'emplacement de la base se fait
    uniquement dans ce module."""
    parser.add_argument("--db", default=defaut or BASE_DEFAUT,
                        help=f"{aide} (défaut : {BASE_AFFICHEE})")


def resoudre_chemin_base(chemin):
    """Base EXISTANTE : retourne (chemin_effectif, existe, essais).
    Si aucun essai n'existe, chemin_effectif est le premier essai
    (dossier du travail pour un chemin relatif)."""
    chemin = chemin or BASE_DEFAUT
    if os.path.isabs(chemin):
        essais = [chemin]
    else:
        essais = [os.path.join(RACINE, chemin), os.path.abspath(chemin)]
        essais = list(dict.fromkeys(essais))      # sans doublon
    for c in essais:
        if os.path.exists(c):
            return c, True, essais
    return essais[0], False, essais


def chemin_a_creer(chemin):
    """Base à CRÉER : chemin absolu tel quel, relatif depuis le dossier
    du travail."""
    chemin = chemin or BASE_DEFAUT
    return chemin if os.path.isabs(chemin) else os.path.join(RACINE, chemin)
