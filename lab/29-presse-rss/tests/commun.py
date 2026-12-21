"""Socle commun des tests : localisation du dossier du travail et de
son code (src/), journaux des tests dans un dossier temporaire."""

import os
import sys
import tempfile

# dossier du travail (lab/29-presse-rss/) et dossier du code
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(RACINE, "src")
# src/ : imports des paquets (from commun import ...), même si les tests
# sont lancés depuis un autre dossier
if SRC not in sys.path:
    sys.path.insert(0, SRC)

# journaux écrits pendant les tests : dossier temporaire (jamais le
# monitoring/ réel du travail)
DOSSIER_JOURNAUX = tempfile.mkdtemp(prefix="dfg_journaux_")
os.environ["DFG_DOSSIER_JOURNAUX"] = DOSSIER_JOURNAUX
