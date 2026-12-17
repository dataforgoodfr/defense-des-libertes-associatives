"""Accès à la base SQLite, commun à tous les scripts.

Une seule façon d'ouvrir la base (`connecter`), pour que tous les
scripts aient les mêmes réglages :
  * clés étrangères actives (les règles ON DELETE CASCADE / SET NULL du
    schéma s'appliquent : pas de lignes orphelines) ;
  * délai d'attente du verrou (DELAI_VERROU_S) : une écriture attend
    qu'un autre programme ait fini au lieu d'échouer tout de suite ;
  * mode WAL (journal « write-ahead log ») : les lecteurs (NocoDB,
    DBeaver, rapports) ne bloquent plus l'écrivain, ni l'inverse. Il
    reste un seul écrivain à la fois. Le mode est enregistré dans le
    fichier de la base : posé une fois, il vaut pour tous les
    programmes. Deux fichiers accompagnent alors la base
    (`...db-wal`, `...db-shm`) : ne pas les supprimer, et copier la base
    avec data_ref/sauvegarder_base.py plutôt qu'en copiant le fichier.
    WAL suppose un disque local : jamais un dossier réseau ou
    synchronisé (OneDrive...).

Verrou « database is locked » : si l'attente dépasse DELAI_VERROU_S,
SQLite lève sqlite3.OperationalError. `est_verrou` reconnaît cette
erreur, `valider` retente la validation d'une transaction,
`reessayer_si_verrou` rejoue une unité de travail courte (un flux, une
page).

Ce qui dépend du moteur de base de données est rassemblé ici, pour
qu'un changement de moteur (PostgreSQL...) se fasse surtout dans ce
fichier : ouverture, verrous, lecture de la structure (`tables`,
`table_existe`, `colonnes`), expressions de date (`expr_jour`,
`expr_semaine`, `expr_mois`). Ailleurs, préférer la syntaxe commune
aux deux moteurs : `INSERT ... ON CONFLICT (...) DO NOTHING / DO
UPDATE` plutôt que `INSERT OR IGNORE / OR REPLACE`, `RETURNING id`
plutôt que `cursor.lastrowid`. Analyse : docs/revue-sqlite.md § 7.

Verrou d'exécution (`VerrouExecution`) : un fichier à côté de la base
(`<base>.verrou-<nom>`) verrouillé par le système tant que le
programme tourne (libéré même si le programme est tué) : empêche deux
pollers en même temps et une migration pendant que le poller tourne.

Usage :
    from commun import base as BASE
    conn = BASE.connecter(chemin)
    ...
    BASE.valider(conn)
"""

import os
import socket
import sqlite3
import sys
import time
from datetime import UTC, datetime

# attente maximale d'un verrou tenu par un autre programme (secondes)
DELAI_VERROU_S = 30
# reprises après « database is locked » (reessayer_si_verrou, valider)
NB_REPRISES_VERROU = 3
PAUSE_REPRISE_S = 5


def _log(message):
    """Message sur la sortie d'erreur (ce module n'a pas de journal à
    lui : les scripts appelants ont le leur)."""
    print(message, file=sys.stderr, flush=True)


def connecter(chemin, wal=True):
    """Connexion à la base existante ou à créer `chemin`, avec les
    réglages communs (voir l'en-tête). wal=False : ne pas poser le mode
    WAL (base en mémoire, copie de sauvegarde)."""
    conn = sqlite3.connect(chemin, timeout=DELAI_VERROU_S)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(f"PRAGMA busy_timeout = {DELAI_VERROU_S * 1000}")
    if wal and chemin != ":memory:":
        activer_wal(conn)
    return conn


def activer_wal(conn):
    """Passe la base en mode WAL si elle ne l'est pas (sans effet sinon).
    Échec possible (base ouverte ailleurs en mode exclusif, système de
    fichiers sans mémoire partagée) : averti, la base reste utilisable
    dans son mode actuel. Retourne le mode obtenu."""
    mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    if mode.lower() == "wal":
        return mode
    try:
        mode = conn.execute("PRAGMA journal_mode = WAL").fetchone()[0]
    except sqlite3.OperationalError as exc:
        _log(f"[AVERTISSEMENT] mode WAL non activé ({exc}) : la base reste "
             f"en mode {mode}")
        return mode
    if mode.lower() != "wal":
        _log(f"[AVERTISSEMENT] mode WAL refusé par SQLite : la base reste "
             f"en mode {mode}")
    return mode


def est_verrou(exc):
    """True si l'exception est « base verrouillée par un autre
    programme » (attente dépassée)."""
    texte = str(exc).lower()
    return (isinstance(exc, sqlite3.OperationalError)
            and ("locked" in texte or "busy" in texte))


def valider(conn, reprises=NB_REPRISES_VERROU, pause_s=PAUSE_REPRISE_S):
    """conn.commit() qui retente si la base est verrouillée. Une
    validation refusée pour cause de verrou laisse la transaction
    ouverte et intacte : la retenter est sans risque."""
    for essai in range(reprises + 1):
        try:
            conn.commit()
            return
        except sqlite3.OperationalError as exc:
            if not est_verrou(exc) or essai == reprises:
                raise
            _log(f"[VERROU] base occupée par un autre programme : nouvelle "
                 f"tentative de validation dans {pause_s} s "
                 f"({essai + 1}/{reprises})")
            time.sleep(pause_s)


def reessayer_si_verrou(conn, travail, libelle, reprises=NB_REPRISES_VERROU,
                        pause_s=PAUSE_REPRISE_S):
    """Exécute travail() puis valide. Si la base est verrouillée : annule
    ce qui a été écrit (rollback), attend, rejoue travail(). Pour des
    unités de travail courtes et rejouables (un flux, une page), jamais
    pour un traitement qui fait des accès réseau à rejouer. Retourne le
    résultat de travail() ; relève l'erreur après `reprises` essais."""
    for essai in range(reprises + 1):
        try:
            resultat = travail()
            conn.commit()
            return resultat
        except sqlite3.OperationalError as exc:
            if not est_verrou(exc) or essai == reprises:
                raise
            conn.rollback()
            _log(f"[VERROU] {libelle} : base occupée par un autre programme, "
                 f"reprise dans {pause_s} s ({essai + 1}/{reprises})")
            time.sleep(pause_s)
    return None


# ------------------------------------------------------------------
# Structure de la base (propre au moteur : sqlite_master et PRAGMA ici,
# information_schema avec PostgreSQL)
# ------------------------------------------------------------------

def tables(conn):
    """Noms des tables de la base (tables internes du moteur exclues)."""
    return {nom for (nom,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' "
        "AND name NOT LIKE 'sqlite_%'")}


def table_existe(conn, table):
    """True si la table existe."""
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' "
                        "AND name = ?", (table,)).fetchone() is not None


def colonnes(conn, table):
    """Noms des colonnes d'une table, dans l'ordre de la table (liste
    vide si la table n'existe pas). `table` vient du code, jamais d'une
    saisie : il est inséré tel quel dans la requête."""
    return [ligne[1] for ligne in conn.execute(f"PRAGMA table_info({table})")]


# ------------------------------------------------------------------
# Expressions de date (colonnes en texte « AAAA-MM-JJ HH:MM:SS » UTC)
# ------------------------------------------------------------------

def expr_jour(colonne):
    """Expression SQL : jour « AAAA-MM-JJ » d'une colonne de date."""
    return f"strftime('%Y-%m-%d', {colonne})"


def expr_semaine(colonne):
    """Expression SQL : semaine « AAAA-SS » d'une colonne de date
    (semaines commençant le lundi, numérotées comme %W de SQLite)."""
    return f"strftime('%Y-%W', {colonne})"


def expr_mois(colonne):
    """Expression SQL : mois « AAAA-MM » d'une colonne de date."""
    return f"strftime('%Y-%m', {colonne})"


def expr_ecart_jours(colonne_fin, colonne_debut):
    """Expression SQL : nombre de jours (décimal) de colonne_debut à
    colonne_fin."""
    return f"(julianday({colonne_fin}) - julianday({colonne_debut}))"


# ------------------------------------------------------------------
# Verrou d'exécution
# ------------------------------------------------------------------

def chemin_verrou(chemin_base, nom):
    """Fichier verrou d'un programme pour une base : à côté de la base."""
    return f"{os.path.abspath(chemin_base)}.verrou-{nom}"


def _verrouiller(fichier):
    """Pose un verrou exclusif non bloquant sur le fichier ouvert ;
    False s'il est déjà tenu. Verrou du système : libéré à la fin du
    processus, même s'il est tué."""
    try:
        if os.name == "nt":
            import msvcrt  # Windows seulement
            fichier.seek(0)
            msvcrt.locking(fichier.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl  # Linux, macOS seulement
            fcntl.flock(fichier.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _deverrouiller(fichier):
    if os.name == "nt":
        import msvcrt  # Windows seulement
        fichier.seek(0)
        msvcrt.locking(fichier.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl  # Linux, macOS seulement
        fcntl.flock(fichier.fileno(), fcntl.LOCK_UN)


class VerrouExecution:
    """Verrou d'exécution d'un programme sur une base (voir l'en-tête).

        verrou = VerrouExecution(chemin_base, "poller")
        if not verrou.prendre():
            ... refus : verrou.description() dit qui le tient
        ...
        verrou.liberer()     # facultatif : libéré à la fin du processus
    """

    def __init__(self, chemin_base, nom):
        self.chemin = chemin_verrou(chemin_base, nom)
        self.fichier = None

    def prendre(self):
        """True si le verrou est pris ; False s'il est tenu par un autre
        processus."""
        fichier = open(self.chemin, "a+", encoding="utf-8")  # noqa: SIM115 (gardé ouvert tant que le verrou est tenu)
        if not _verrouiller(fichier):
            fichier.close()
            return False
        # qui tient le verrou (lu par description) ; après l'octet
        # verrouillé sous Windows, lisible par les autres processus
        fichier.seek(0)
        fichier.truncate()
        fichier.write(" pid {} sur {} depuis {} UTC\n".format(
            os.getpid(), socket.gethostname(),
            datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")))
        fichier.flush()
        self.fichier = fichier
        return True

    def liberer(self):
        if self.fichier is not None:
            try:
                _deverrouiller(self.fichier)
            finally:
                self.fichier.close()
                self.fichier = None

    def est_tenu(self):
        """True si un AUTRE processus tient le verrou (sans le prendre)."""
        if self.fichier is not None or not os.path.exists(self.chemin):
            return False
        with open(self.chemin, "a+", encoding="utf-8") as fichier:
            if _verrouiller(fichier):
                _deverrouiller(fichier)
                return False
        return True

    def description(self):
        """« pid ... sur ... depuis ... » écrit par le détenteur (vide si
        illisible)."""
        try:
            with open(self.chemin, encoding="utf-8") as fichier:
                fichier.seek(1)          # octet 0 : verrouillé sous Windows
                return fichier.read().strip()
        except OSError:
            return ""
