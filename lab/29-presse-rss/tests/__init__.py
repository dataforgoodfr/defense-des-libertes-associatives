"""Tests automatiques (unittest), à lancer depuis lab/29-presse-rss/ :

    uv run python -m unittest discover -s tests -t .
    uv run python -m unittest tests.test_urls          (un seul fichier)

Le dossier src/ est ajouté ici au chemin de recherche des imports : ce
fichier est lu avant tout module de test, quel que soit l'ordre de
leurs imports (from polling ..., from tests import commun)."""

import os
import sys

_SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)
