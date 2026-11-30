# -*- coding: utf-8 -*-
"""Réglages du poller : config/poller.toml (CONFIG), version, constantes communes."""

import json
import os

from commun import chemins as CHEMINS
from commun import reglages as REGLAGES


VERSION = "v0.13.0"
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
        # racine du dépôt quel que soit le dossier de lancement
        "dossier_monitoring": monitoring,
        "fichier_etat": os.path.join(monitoring, "etat_poller_sqlite.json"),
        "fichier_erreurs": os.path.join(monitoring, "erreurs_poller_sqlite.csv"),
        "fichier_journal_scraping": os.path.join(monitoring, "journal_sources.csv"),
        "fichier_journal_executions": os.path.join(monitoring, "executions_presources.csv"),
        "fichier_csv_couverture": os.path.join(monitoring, "couverture_fournisseurs.csv"),
    })
    return reglages


CONFIG = _charger_config()

SEP_CSV = ";"
JOURS_SEMAINE = ["lundi", "mardi", "mercredi", "jeudi", "vendredi",
                 "samedi", "dimanche"]


# schéma minimal de la base (data_ref/maj_base.py)
SCHEMA_MINIMAL = 16
