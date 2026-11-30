# -*- coding: utf-8 -*-
"""Socle commun des tests : localisation du dépôt, exécution des
scripts en sous-processus (sorties capturées en UTF-8, même sous
Windows)."""

import os
import tempfile
import subprocess
import sys

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEGACY = os.path.join(RACINE, "legacy")
# racine du dépôt : imports des paquets (from commun import ...), même
# si les tests sont lancés depuis un autre dossier
if RACINE not in sys.path:
    sys.path.insert(0, RACINE)

# journaux des scripts lancés par les tests : dossier temporaire
# (jamais le monitoring/ réel du dépôt)
DOSSIER_JOURNAUX = tempfile.mkdtemp(prefix="dfg_journaux_")
os.environ["DFG_DOSSIER_JOURNAUX"] = DOSSIER_JOURNAUX
ENV = dict(os.environ, PYTHONIOENCODING="utf-8",
           PYTHONUTF8="1")


def lancer_py(script, *args):
    """Exécute un script du dépôt en sous-processus, depuis la racine ;
    retourne (code_retour, sortie texte stdout+stderr). Un script d'un
    paquet (« data_ref/init_base.py ») est lancé comme module
    (python -m data_ref.init_base), comme recommandé dans le README ;
    un script de la racine (poller_sqlite.py) comme fichier."""
    if "/" in script:
        commande = ["-m", script[:-3].replace("/", ".")]
    else:
        commande = [os.path.join(RACINE, script)]
    proc = subprocess.run(
        [sys.executable, "-B"] + commande + list(args), cwd=RACINE,
        capture_output=True, text=True, encoding="utf-8",
        errors="replace", env=ENV, timeout=120)
    sortie = (proc.stdout or "") + (proc.stderr or "")
    return proc.returncode, sortie
