# -*- coding: utf-8 -*-
"""
chemins.py — emplacement de la base SQLite, commun à tous les scripts
====================================================================

La base vit à la racine du dépôt : <dépôt>/output/libertes_culturelles.db,
QUEL QUE SOIT le dossier depuis lequel un script est lancé
(`python data_ref/init_base.py` depuis la racine ou `python init_base.py`
depuis data_ref/ donnent la même base).

Règles pour l'option --db :
- chemin absolu : utilisé tel quel ;
- chemin relatif : cherché d'abord depuis la racine du dépôt, puis
  depuis le répertoire courant (pour une base de test posée ailleurs) ;
  une base à CRÉER (init_base.py) l'est toujours depuis la racine.
"""

import os

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE_DEFAUT = os.path.join(RACINE, "output", "libertes_culturelles.db")


def resoudre_chemin_base(chemin):
    """Base EXISTANTE : retourne (chemin_effectif, existe, essais).
    Si aucun essai n'existe, chemin_effectif est le premier essai
    (racine du dépôt pour un chemin relatif)."""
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
    """Base à CRÉER : chemin absolu tel quel, relatif depuis la racine."""
    chemin = chemin or BASE_DEFAUT
    return chemin if os.path.isabs(chemin) else os.path.join(RACINE, chemin)
