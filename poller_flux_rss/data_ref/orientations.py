#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
orientations.py — référentiel des orientations politiques
DFG libertés culturelles
=========================================================

Données de référence du projet, partagées par init_base.py et
maj_base.py (data_ref/), et lues par l'extraction des auteurs.

FAMILLES_ORIENTATIONS : familles SEULES (colonne orientations.famille).
ORIENTATIONS : libellés + famille (17 entrées, peuplées à la
création/migration v3).
ORIENTATIONS_PROVISOIRES : liste historique provisoire, retirée à la
migration v3 si aucune ligne cas_auteurs ne la référence.
"""

FAMILLES_ORIENTATIONS = ("Extrême droite", "Droite", "Centre", "Gauche",
                        "Écologiste", "Autre")

ORIENTATIONS = [
    ("Rassemblement national", "Extrême droite"),
    ("Reconquête", "Extrême droite"),
    ("UDR", "Extrême droite"),
    ("Identité-Libertés", "Extrême droite"),
    ("LR", "Droite"),
    ("Divers droite", "Droite"),
    ("Nouvelle Énergie", "Droite"),
    ("Horizons", "Centre"),
    ("Renaissance", "Centre"),
    ("UDI", "Centre"),
    ("Divers centre", "Centre"),
    ("PS", "Gauche"),
    ("PCF", "Gauche"),
    ("LFI", "Gauche"),
    ("Divers gauche", "Gauche"),
    ("EELV", "Écologiste"),
    ("Sans étiquette", "Autre"),
]

ORIENTATIONS_PROVISOIRES = ["Extrême droite", "Droite", "Centre",
                            "Centre gauche", "Gauche", "Extrême gauche",
                            "Écologiste", "Apolitique/indéterminée"]
