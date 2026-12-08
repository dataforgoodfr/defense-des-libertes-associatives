"""Réglages du poller : config/poller.toml (CONFIG), version, constantes communes."""

import json
import os

from commun import chemins as CHEMINS
from commun import reglages as REGLAGES

VERSION = "v0.17.3"
UA = ("Mozilla/5.0 (compatible; RSSpoller-libertes-culturelles/2.0)")


def _charger_config():
    """Réglages du poller : config/poller.toml (voir les commentaires
    de ce fichier), complétés des chemins de travail.

    Les réglages de la section [reseau] sont remontés au premier niveau
    (CONFIG["timeout_http"]...), les autres sections restent des
    dictionnaires (CONFIG["scraping"]["blocage"]...). Copie profonde :
    modifier CONFIG (tests, options de la ligne de commande) ne touche
    pas le cache de lecture du fichier."""
    reglages = json.loads(json.dumps(REGLAGES.charger("poller")))
    reglages.update(reglages.pop("reseau", {}))
    monitoring = os.path.join(CHEMINS.RACINE, "monitoring")
    reglages.update({
        # base par défaut (option --db pour une autre)
        "db": CHEMINS.BASE_DEFAUT,
        # monitoring/ : traces, journaux CSV et état du poller, à la
        # dossier du travail quel que soit le dossier de lancement
        "dossier_monitoring": monitoring,
        "fichier_etat": os.path.join(monitoring, "etat_poller.json"),
        "fichier_erreurs": os.path.join(monitoring, "erreurs_poller.csv"),
        "fichier_journal_scraping": os.path.join(monitoring, "journal_sources.csv"),
        "fichier_journal_executions": os.path.join(monitoring, "executions_presources.csv"),
        "fichier_csv_couverture": os.path.join(monitoring, "couverture_fournisseurs.csv"),
    })
    return reglages


CONFIG = _charger_config()

# noms des fichiers de monitoring/ avant le renommage du poller
# (poller_sqlite.py -> polling/poller.py), repris une fois au démarrage
ANCIENS_FICHIERS = {"fichier_etat": "etat_poller_sqlite.json",
                    "fichier_erreurs": "erreurs_poller_sqlite.csv"}


def reprendre_anciens_fichiers():
    """Renomme l'ancien fichier d'état et l'ancien journal d'erreurs du
    poller s'ils existent encore et que les nouveaux n'existent pas : la
    file des pages en erreur et les pauses des liens Google sont
    gardées. Sans effet ensuite."""
    for cle, ancien_nom in ANCIENS_FICHIERS.items():
        nouveau = CONFIG[cle]
        ancien = os.path.join(os.path.dirname(nouveau), ancien_nom)
        if os.path.exists(ancien) and not os.path.exists(nouveau):
            os.replace(ancien, nouveau)

SEP_CSV = ";"
JOURS_SEMAINE = ["lundi", "mardi", "mercredi", "jeudi", "vendredi",
                 "samedi", "dimanche"]


# schéma minimal de la base (data_ref/maj_base.py)
SCHEMA_MINIMAL = 17
