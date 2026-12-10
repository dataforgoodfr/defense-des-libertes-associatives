#!/usr/bin/env python3
"""
sauvegarder_base.py v1.1 — copie de sauvegarde de la base
=========================================================

DFG libertés culturelles. Copie la base SQLite dans un dossier de
sauvegarde, vérifie la copie, et ne garde qu'un nombre limité de copies.

  * Copie par l'API de sauvegarde de SQLite (`Connection.backup`) :
    sûre pendant que le poller ou NocoDB écrivent (copie cohérente,
    fichiers -wal compris), contrairement à une copie du fichier.
  * La copie est un fichier unique (mode de journal « delete ») :
    elle s'ouvre telle quelle dans DBeaver ou se restaure en la
    remettant à la place de la base (poller arrêté, sans les fichiers
    -wal et -shm de l'ancienne base).
  * Contrôle d'intégrité de la copie (PRAGMA integrity_check) : une
    copie abîmée (pages, index) est signalée et supprimée. Des données
    qui ne respectent pas une contrainte CHECK ou NOT NULL (saisies à la
    main, corrigées par une migration) ne sont pas une copie abîmée :
    signalées, la copie est gardée.
  * Contrôle des liens (PRAGMA foreign_key_check) sur la copie : lignes
    qui visent une ligne absente d'une autre table. Nos scripts activent
    les clés étrangères (commun/base.py) et ne peuvent pas en créer ;
    un autre programme qui ne les active pas (NocoDB, DBeaver sans la
    propriété foreign_keys) le peut. Liens cassés signalés par table
    dans le journal ; la copie est gardée.
  * Nom : <base>_AAAA-MM-JJ_HHMMSS.db ; une copie faite avant une
    migration ou un nettoyage porte en plus « _avant-vN » ou
    « _avant-<nettoyage> » et n'est jamais supprimée par la rotation.
  * Rotation : la dernière copie de chacun des `garder_jours` derniers
    jours, plus la dernière de chacune des `garder_semaines` semaines
    précédentes ; les autres sont supprimées. Plafond en plus :
    aucune copie de plus de `retention_max_jours` jours (défaut 7 : les
    copies hebdomadaires ne jouent que si ce plafond est relevé, par
    exemple à 35). Les copies d'avant migration échappent à la rotation
    et au plafond.

Dossier par défaut : sauvegardes/ à côté de la base (lab/data/
sauvegardes/, hors du dépôt Git). Mieux : un autre disque, par
--dossier ou la clé [sauvegarde].dossier de config/poller.toml.

Lancement : par le poller, une fois par jour ([sauvegarde] de
config/poller.toml), par maj_base.py avant une migration, ou à la main
(planificateur de tâches si le poller ne tourne pas en continu).

Usage :
  uv run python src/data_ref/sauvegarder_base.py
  uv run python src/data_ref/sauvegarder_base.py --dossier D:/sauvegardes --retention-max-jours 35
"""

import argparse
import os
import re
import sqlite3
import sys
from datetime import UTC, date, datetime, timedelta

# Lancement comme fichier (uv run python src/data_ref/sauvegarder_base.py) : le
# dossier src/ est ajouté au chemin de recherche des imports
# (« from commun import ... »). Inutile depuis src/ : uv run python -m data_ref.sauvegarder_base
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from commun import base as BASE
from commun import chemins as CHEMINS
from commun import journal as JOURNAL

VERSION = "v1.1"

GARDER_JOURS = 7
GARDER_SEMAINES = 4
RETENTION_MAX_JOURS = 7


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def dossier_par_defaut(chemin_base):
    """sauvegardes/ à côté de la base."""
    return os.path.join(os.path.dirname(os.path.abspath(chemin_base)), "sauvegardes")


def _motif(chemin_base):
    """Expression des noms de copie d'une base : (date, heure, suffixe)."""
    nom = re.escape(os.path.splitext(os.path.basename(chemin_base))[0])
    return re.compile(rf"^{nom}_(\d{{4}}-\d{{2}}-\d{{2}})_(\d{{6}})(_avant-[\w-]+)?\.db$")


def copies(chemin_base, dossier):
    """[(chemin, date, horodatage « AAAA-MM-JJ_HHMMSS », avant_migration)]
    des copies de cette base dans le dossier, de la plus récente à la
    plus ancienne."""
    if not os.path.isdir(dossier):
        return []
    motif = _motif(chemin_base)
    trouvees = []
    for nom in os.listdir(dossier):
        m = motif.match(nom)
        if m:
            trouvees.append((os.path.join(dossier, nom),
                             date.fromisoformat(m.group(1)),
                             f"{m.group(1)}_{m.group(2)}", bool(m.group(3))))
    return sorted(trouvees, key=lambda c: c[2], reverse=True)


def derniere_copie_utc(chemin_base, dossier):
    """Horodatage (datetime UTC) de la copie la plus récente, ou None."""
    for _chemin, _jour, horodatage, _avant in copies(chemin_base, dossier):
        return datetime.strptime(horodatage, "%Y-%m-%d_%H%M%S").replace(tzinfo=UTC)
    return None


def a_supprimer(liste, garder_jours=GARDER_JOURS, garder_semaines=GARDER_SEMAINES,
                retention_max_jours=RETENTION_MAX_JOURS, aujourd_hui=None):
    """Copies à supprimer par la rotation et le plafond (voir l'en-tête),
    parmi `liste` (format de copies(), de la plus récente à la plus
    ancienne). Seules les copies des retention_max_jours derniers jours
    (aujourd'hui UTC compris) sont gardées : avec 7, d'aujourd'hui à
    J-6. Les copies d'avant
    migration sont toujours gardées."""
    aujourd_hui = aujourd_hui or datetime.now(UTC).date()
    limite = aujourd_hui - timedelta(days=retention_max_jours)
    gardees, jours, semaines = set(), [], []
    for chemin, jour, _horodatage, avant in liste:
        if avant:
            gardees.add(chemin)
        elif jour not in jours and len(jours) < garder_jours:
            jours.append(jour)
            gardees.add(chemin)
    dernier_jour_garde = min(jours) if jours else None
    for chemin, jour, _horodatage, avant in liste:
        if avant or chemin in gardees:
            continue
        semaine = jour.isocalendar()[:2]
        if (dernier_jour_garde and jour < dernier_jour_garde
                and semaine not in semaines and len(semaines) < garder_semaines):
            semaines.append(semaine)
            gardees.add(chemin)
    return [c[0] for c in liste
            if c[0] not in gardees or (not c[3] and c[1] <= limite)]


def liens_casses_par_table(conn):
    """{(table, table visée): nombre de lignes} des liens cassés
    (PRAGMA foreign_key_check : colonnes de clé étrangère qui visent une
    ligne absente) ; {} si aucun."""
    compte = {}
    for table, _rowid, parent, _fk in conn.execute("PRAGMA foreign_key_check"):
        compte[(table, parent)] = compte.get((table, parent), 0) + 1
    return compte


def _contrainte_de_donnees(message):
    """Message d'integrity_check qui signale une donnée hors contrainte
    (CHECK, NOT NULL) et non une copie abîmée."""
    return message.startswith(("CHECK constraint failed", "NULL value in"))


def sauvegarder(chemin_base, dossier=None, garder_jours=GARDER_JOURS,
                garder_semaines=GARDER_SEMAINES, suffixe="", log=log,
                retention_max_jours=RETENTION_MAX_JOURS):
    """Copie la base, contrôle la copie, applique la rotation. suffixe :
    « avant-v19 » pour une copie d'avant migration. Retourne le chemin
    de la copie, ou None en cas d'échec (tracé)."""
    dossier = dossier or dossier_par_defaut(chemin_base)
    os.makedirs(dossier, exist_ok=True)
    maintenant = datetime.now(UTC)
    nom = (os.path.splitext(os.path.basename(chemin_base))[0]
           + maintenant.strftime("_%Y-%m-%d_%H%M%S")
           + (f"_{suffixe}" if suffixe else "") + ".db")
    cible = os.path.join(dossier, nom)
    provisoire = cible + ".en-cours"
    debut = datetime.now(UTC)
    source = BASE.connecter(chemin_base)
    copie = sqlite3.connect(provisoire)
    try:
        source.backup(copie)                 # copie cohérente, en une fois
        copie.execute("PRAGMA journal_mode = DELETE")   # fichier unique
        messages = [r[0] for r in copie.execute("PRAGMA integrity_check(20)")]
        liens_casses = liens_casses_par_table(copie)
    finally:
        copie.close()
        source.close()
    contraintes = [m for m in messages if _contrainte_de_donnees(m)]
    graves = [m for m in messages if m != "ok" and m not in contraintes]
    if graves:
        os.remove(provisoire)
        log(f"[ERREUR SAUVEGARDE] copie abîmée ({'; '.join(graves[:3])}) : "
            "supprimée. Vérifier la base : PRAGMA integrity_check", file=sys.stderr)
        return None
    if contraintes:
        log(f"[AVERTISSEMENT] {len(contraintes)} donnée(s) hors contrainte dans la "
            f"base (ex. : {contraintes[0]}) : copie gardée", file=sys.stderr)
    if liens_casses:
        log("[AVERTISSEMENT] liens cassés (clés étrangères) : "
            + ", ".join(f"{table} -> {parent} : {n}"
                        for (table, parent), n in sorted(liens_casses.items()))
            + " ; détail : PRAGMA foreign_key_check dans DBeaver",
            file=sys.stderr)
    os.replace(provisoire, cible)
    taille = os.path.getsize(cible) // 1048576
    duree = (datetime.now(UTC) - debut).total_seconds()
    log(f"[SAUVEGARDE] {cible} ({taille} Mo, contrôles d'intégrité et des "
        f"liens faits, "
        f"{duree:.0f} s)")
    supprimees = a_supprimer(copies(chemin_base, dossier), garder_jours,
                             garder_semaines, retention_max_jours)
    for chemin in supprimees:
        os.remove(chemin)
    if supprimees:
        log(f"[SAUVEGARDE] rotation : {len(supprimees)} ancienne(s) copie(s) "
            f"supprimée(s) ({garder_jours} jours, {garder_semaines} semaines, "
            f"au plus {retention_max_jours} jours)")
    return cible


def sauvegarde_due(chemin_base, dossier=None, intervalle_heures=24):
    """True si la dernière copie a plus de `intervalle_heures` (ou s'il
    n'y en a pas) : sauvegarde quotidienne lancée par le poller."""
    derniere = derniere_copie_utc(chemin_base, dossier or dossier_par_defaut(chemin_base))
    return (derniere is None
            or datetime.now(UTC) - derniere >= timedelta(hours=intervalle_heures))


def main():
    """Ligne de commande : options dans --help, usage dans l'en-tête du module."""
    ap = argparse.ArgumentParser(description="Copie de sauvegarde de la base, "
                                             "contrôlée, avec rotation.")
    CHEMINS.ajouter_option_db(ap, aide="base à sauvegarder")
    ap.add_argument("--dossier", default=None,
                    help="dossier des copies (défaut : sauvegardes/ à côté de la base)")
    ap.add_argument("--garder-jours", type=int, default=GARDER_JOURS,
                    help=f"copies quotidiennes gardées (défaut : {GARDER_JOURS})")
    ap.add_argument("--garder-semaines", type=int, default=GARDER_SEMAINES,
                    help=f"copies hebdomadaires gardées en plus (défaut : {GARDER_SEMAINES})")
    ap.add_argument("--retention-max-jours", type=int, default=RETENTION_MAX_JOURS,
                    help="aucune copie plus ancienne (défaut : "
                         f"{RETENTION_MAX_JOURS} ; copies d'avant migration exclues)")
    args = ap.parse_args()
    JOURNAL.configurer("sauvegarde")
    chemin, existe, essais = CHEMINS.resoudre_chemin_base(args.db)
    if not existe:
        log("[REFUS] base introuvable. Emplacements essayés : "
            + " ; ".join(os.path.abspath(c) for c in essais))
        sys.exit(1)
    log(f"[DÉBUT] sauvegarder_base.py {VERSION} : {chemin}")
    cible = sauvegarder(chemin, args.dossier, args.garder_jours, args.garder_semaines,
                        retention_max_jours=args.retention_max_jours)
    sys.exit(0 if cible else 1)


if __name__ == "__main__":
    main()
