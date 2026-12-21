"""Socle commun des tests : localisation du dossier du travail et de
son code (src/), journaux des tests dans un dossier temporaire,
exécution des scripts en sous-processus."""

import os
import subprocess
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
# sous-processus : sorties en UTF-8 (même sous Windows), src/ dans le
# chemin des imports
ENV = dict(os.environ, PYTHONIOENCODING="utf-8",
           PYTHONUTF8="1", PYTHONPATH=SRC)


def lancer_py(script, *args):
    """Exécute un script de src/ (« data_ref/init_base.py ») comme module,
    en sous-processus, depuis le dossier du travail ; retourne
    (code_retour, sortie texte stdout+stderr)."""
    module = script[:-3].replace("/", ".")
    proc = subprocess.run(
        [sys.executable, "-B", "-m", module, *args], cwd=RACINE,
        capture_output=True, text=True, encoding="utf-8",
        errors="replace", env=ENV, timeout=120)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
