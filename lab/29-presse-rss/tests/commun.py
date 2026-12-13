"""Socle commun des tests : localisation du dossier du travail et de
son code (src/), exécution des scripts en sous-processus (sorties
capturées en UTF-8, même sous Windows)."""

import os
import subprocess
import sys
import tempfile

# dossier du travail (lab/29-presse-rss/) et dossier du code
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(RACINE, "src")
# modèle du score de détection figé pour les tests (copie du modèle
# n°3) : les tests qui lancent nlp_scoring.py ne dépendent pas du modèle
# réel, qui change à chaque réentraînement (scoring/modele_score_v2.json)
MODELE_TEST = os.path.join(RACINE, "tests", "donnees", "modele_score_test.json")
# src/ : imports des paquets (from commun import ...), même si les tests
# sont lancés depuis un autre dossier
if SRC not in sys.path:
    sys.path.insert(0, SRC)

# journaux des scripts lancés par les tests : dossier temporaire
# (jamais le monitoring/ réel du dépôt)
DOSSIER_JOURNAUX = tempfile.mkdtemp(prefix="dfg_journaux_")
os.environ["DFG_DOSSIER_JOURNAUX"] = DOSSIER_JOURNAUX
# sous-processus : src/ dans le chemin des imports (python -m paquet.script)
ENV = dict(os.environ, PYTHONIOENCODING="utf-8",
           PYTHONUTF8="1", PYTHONPATH=SRC)

# réglages du poller : base et journaux par défaut remplacés par des
# chemins temporaires. Sans cela, un test de la boucle sauvegarde la vraie
# base (sauvegarde_quotidienne lit CONFIG["db"]) et peut supprimer
# d'anciennes copies par rotation.
from polling.parametres import CONFIG  # noqa: E402 (src/ ajouté au chemin ci-dessus)

CONFIG["db"] = os.path.join(DOSSIER_JOURNAUX, "base_absente.db")
CONFIG["dossier_monitoring"] = DOSSIER_JOURNAUX
for _cle in [c for c in CONFIG if c.startswith("fichier_")]:
    CONFIG[_cle] = os.path.join(DOSSIER_JOURNAUX, os.path.basename(CONFIG[_cle]))


def lancer_py(script, *args):
    """Exécute un script de src/ en sous-processus, depuis le dossier du
    travail ; retourne (code_retour, sortie texte stdout+stderr). Le
    script (« data_ref/init_base.py », chemin relatif à src/) est lancé
    comme module (python -m data_ref.init_base), src/ étant dans le
    chemin des imports."""
    commande = ["-m", script[:-3].replace("/", ".")]
    proc = subprocess.run(
        [sys.executable, "-B", *commande, *args], cwd=RACINE,
        capture_output=True, text=True, encoding="utf-8",
        errors="replace", env=ENV, timeout=120)
    sortie = (proc.stdout or "") + (proc.stderr or "")
    return proc.returncode, sortie
