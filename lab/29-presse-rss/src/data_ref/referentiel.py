"""
referentiel.py — export et import des données de référence
==========================================================

Le « référentiel » est le minimum à recharger dans une base vide tout
juste créée par init_base.py pour que le poller puisse tourner :

  fournisseurs.csv   fournisseur_source (médias et autres fournisseurs)
  flux.csv           flux surveillés, rattachés à leur média par son NOM
  orientations.csv   orientations politiques (init_base en crée 17 ;
                     le fichier garde celles ajoutées à la main)
  communes.csv       communes françaises, avec leur population

Ce qui n'est PAS exporté, et pourquoi :
- identifiants techniques (id) : recalculés à l'import ; les flux sont
  rattachés à leur média par le nom (fournisseur_source.nom est unique) ;
- statistiques de lecture des flux (dernier passage, nombre de passages,
  fréquence...) : recalculées par le poller ;
- blocage_anti_bot posé automatiquement (« auto : ... ») : état du
  poller, recalculé ; une valeur saisie à la main est gardée ;
- articles, pages, scores, cas, journaux : données collectées, pas de
  référence (une sauvegarde de la base les conserve).

Format : un fichier CSV par table, séparateur « ; », UTF-8 avec BOM
(lisible tel quel dans un tableur), première ligne = noms de colonnes.
Colonnes dans un ordre libre, toutes obligatoires sauf la population des
communes.

Import : idempotent. Une ligne est repérée par sa clé naturelle (nom du
fournisseur, URL du flux, nom de l'orientation, code INSEE) :
- absente de la base : insérée ;
- déjà présente : laissée telle quelle (jamais d'écrasement), sauf avec
  mettre_a_jour=True où les colonnes du fichier remplacent celles de la
  base ;
- flux dont le média n'existe ni dans la base ni dans le fichier :
  ignoré et signalé.

Scripts : data_ref/exporter_referentiel.py, data_ref/importer_referentiel.py.
"""

import csv
import os
import sqlite3

from commun import base as BASE
from commun import chemins as CHEMINS
from commun.medias import blocage_automatique

# dossier des CSV, à l'export comme à l'import
REPERTOIRE_DEFAUT = os.path.join(CHEMINS.SORTIES, "referentiel")

# Description des tables du référentiel, dans l'ordre d'import (les
# flux après les fournisseurs, dont ils dépendent).
#   fichier : nom du CSV ; cle : colonne(s) de la clé naturelle ;
#   colonnes : colonnes exportées (dans l'ordre du fichier) ;
#   entiers : colonnes converties en entier à l'import (vide = NULL) ;
#   facultatives : colonnes qui peuvent manquer dans le fichier (la base
#   garde alors ses valeurs).
# Pour flux, la colonne « media » du fichier est le NOM du fournisseur,
# traduit en media_id à l'import.
TABLES = {
    "fournisseurs": {
        "table": "fournisseur_source",
        "fichier": "fournisseurs.csv",
        "cle": "nom",
        "colonnes": ["nom", "type", "domaine_principal", "categorie",
                     "copyright", "paywall", "blocage_anti_bot",
                     "date_maj_utc"],
        "entiers": ["paywall"],
    },
    "flux": {
        "table": "flux",
        "fichier": "flux.csv",
        "cle": "url",
        "colonnes": ["media", "type", "url", "actif", "a_retravailler",
                     "notes_probleme"],
        "entiers": ["actif", "a_retravailler"],
    },
    "orientations": {
        "table": "orientations",
        "fichier": "orientations.csv",
        "cle": "nom",
        "colonnes": ["nom", "famille"],
        "entiers": [],
    },
    "communes": {
        "table": "communes",
        "fichier": "communes.csv",
        "cle": "code_insee",
        "colonnes": ["code_insee", "nom", "population"],
        "entiers": ["population"],
        "facultatives": ["population"],
    },
}

# Colonnes NOT NULL avec valeur par défaut dans le schéma : une cellule
# vide du fichier prend cette valeur plutôt que NULL (refusé par SQLite).
DEFAUTS = {
    ("fournisseur_source", "type"): "Média",
    ("fournisseur_source", "categorie"): "Autre",
    ("flux", "actif"): 1,
    ("flux", "a_retravailler"): 0,
}


class ErreurReferentiel(Exception):
    """Fichier ou base inutilisable (message destiné à l'utilisateur)."""


def verifier_tables(conn, noms):
    """Refuse une base où manque une table du référentiel demandé."""
    presentes = BASE.tables(conn)
    manquantes = [TABLES[n]["table"] for n in noms
                  if TABLES[n]["table"] not in presentes]
    if manquantes:
        raise ErreurReferentiel(
            "table(s) absente(s) : " + ", ".join(manquantes)
            + " (base à créer avec init_base.py)")


# ---------------------------------------------------------------- export

def lignes_a_exporter(conn, nom):
    """Lignes d'une table du référentiel, dans l'ordre des colonnes du
    fichier, triées par clé (fichiers stables d'un export à l'autre)."""
    if nom == "flux":
        # média désigné par son nom ; un flux sans média garde une case vide
        requete = (
            "SELECT m.nom, f.type, f.url, f.actif, f.a_retravailler, "
            "f.notes_probleme FROM flux f "
            "LEFT JOIN fournisseur_source m ON m.id = f.media_id "
            "ORDER BY f.url")
        return [list(r) for r in conn.execute(requete)]
    t = TABLES[nom]
    requete = ("SELECT " + ", ".join(t["colonnes"]) + " FROM " + t["table"]
               + " ORDER BY " + t["cle"])
    lignes = [list(r) for r in conn.execute(requete)]
    if nom == "fournisseurs":
        i = t["colonnes"].index("blocage_anti_bot")
        for ligne in lignes:
            # blocage posé par le poller : état recalculé, pas une référence
            if blocage_automatique(ligne[i]):
                ligne[i] = None
    return lignes


def exporter(conn, repertoire, noms):
    """Écrit un CSV par table demandée ; retourne {nom: nb de lignes}."""
    verifier_tables(conn, noms)
    os.makedirs(repertoire, exist_ok=True)
    comptes = {}
    for nom in noms:
        t = TABLES[nom]
        lignes = lignes_a_exporter(conn, nom)
        chemin = os.path.join(repertoire, t["fichier"])
        with open(chemin, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(t["colonnes"])
            for ligne in lignes:
                w.writerow(["" if v is None else v for v in ligne])
        comptes[nom] = len(lignes)
    return comptes


# ---------------------------------------------------------------- import

def lire_fichier(chemin, colonnes, facultatives=()):
    """Lignes du CSV sous forme de dictionnaires {colonne: valeur ou
    None}. Les colonnes sont lues par leur nom (ordre libre). Une colonne
    absente est refusée, ou laissée hors du résultat si elle est
    facultative ; un fichier qui n'est pas en UTF-8 est refusé."""
    fichier = os.path.basename(chemin)
    try:
        with open(chemin, encoding="utf-8-sig", newline="") as f:
            lecteur = csv.DictReader(f, delimiter=";")
            entetes = [c.strip() for c in (lecteur.fieldnames or [])]
            brutes = list(lecteur)
    except UnicodeDecodeError:
        raise ErreurReferentiel(
            fichier + " : fichier à enregistrer en UTF-8 (dans un tableur : "
            "« CSV UTF-8 »)") from None
    manquantes = [c for c in colonnes
                  if c not in entetes and c not in facultatives]
    if manquantes:
        raise ErreurReferentiel(
            fichier + " : colonne(s) absente(s) : " + ", ".join(manquantes)
            + " (séparateur attendu : « ; »)")
    lues = [c for c in colonnes if c in entetes]
    lignes = []
    for brute in brutes:
        ligne = {(k or "").strip(): (v.strip() if isinstance(v, str) else v)
                 for k, v in brute.items()}
        lignes.append({c: (ligne.get(c) or None) for c in lues})
    return lignes


def preparer_valeurs(t, ligne):
    """Valeurs à écrire : entiers convertis, cases vides remplacées par
    la valeur par défaut du schéma quand la colonne est NOT NULL."""
    valeurs = {}
    for col, val in ligne.items():
        if val is not None and col in t["entiers"]:
            try:
                val = int(float(val))
            except ValueError:
                raise ErreurReferentiel(
                    t["fichier"] + " : « " + str(val) + " » n'est pas un "
                    "nombre (colonne " + col + ")") from None
        if val is None:
            val = DEFAUTS.get((t["table"], col))
        valeurs[col] = val
    return valeurs


def importer_table(conn, nom, lignes, mettre_a_jour=False):
    """Importe les lignes d'un fichier dans sa table. Retourne
    {"insérées", "mises à jour", "déjà présentes", "ignorées"} et la
    liste des messages pour les lignes ignorées."""
    t = TABLES[nom]
    bilan = {"insérées": 0, "mises à jour": 0, "déjà présentes": 0,
             "ignorées": 0}
    messages = []
    for ligne in lignes:
        valeurs = preparer_valeurs(t, ligne)
        cle = valeurs.get(t["cle"])
        if not cle:
            bilan["ignorées"] += 1
            messages.append(t["fichier"] + " : ligne sans " + t["cle"])
            continue
        if nom == "communes" and cle.isdigit():
            valeurs["code_insee"] = cle = cle.zfill(5)  # code INSEE : 5 car.
        if nom == "flux":
            # média désigné par son nom dans le fichier -> media_id
            media = valeurs.pop("media")
            ligne_media = conn.execute(
                "SELECT id FROM fournisseur_source WHERE nom = ?",
                (media,)).fetchone() if media else None
            if not ligne_media:
                bilan["ignorées"] += 1
                messages.append("flux " + cle + " : média « " + str(media)
                                + " » inconnu (absent de fournisseurs.csv "
                                "et de la base)")
                continue
            valeurs["media_id"] = ligne_media[0]

        try:
            ecrire_ligne(conn, t, valeurs, cle, mettre_a_jour, bilan)
        except sqlite3.Error as e:
            # valeur refusée par le schéma (CHECK, NOT NULL...) : la ligne
            # fautive est nommée, l'appelant annule tout l'import
            raise ErreurReferentiel(
                t["fichier"] + " : ligne « " + str(cle) + " » refusée par "
                "la base (" + str(e) + ")") from None
    return bilan, messages


def ecrire_ligne(conn, t, valeurs, cle, mettre_a_jour, bilan):
    """Insère la ligne, ou la met à jour si elle existe et que
    mettre_a_jour est demandé ; compte le résultat dans bilan."""
    existe = conn.execute(
        "SELECT 1 FROM " + t["table"] + " WHERE " + t["cle"] + " = ?",
        (cle,)).fetchone()
    colonnes = list(valeurs)
    if not existe:
        conn.execute(
            "INSERT INTO " + t["table"] + " (" + ", ".join(colonnes)
            + ") VALUES (" + ", ".join("?" * len(colonnes)) + ")",
            [valeurs[c] for c in colonnes])
        bilan["insérées"] += 1
    elif mettre_a_jour:
        autres = [c for c in colonnes if c != t["cle"]]
        conn.execute(
            "UPDATE " + t["table"] + " SET "
            + ", ".join(c + " = ?" for c in autres)
            + " WHERE " + t["cle"] + " = ?",
            [valeurs[c] for c in autres] + [cle])
        bilan["mises à jour"] += 1
    else:
        bilan["déjà présentes"] += 1


def importer(conn, repertoire, noms, mettre_a_jour=False):
    """Importe les fichiers présents dans le répertoire, dans l'ordre de
    TABLES ; un fichier absent est sauté (signalé dans le résultat).
    Tout ou rien : une erreur de fichier annule l'import entier.
    Retourne {nom: (bilan ou None si fichier absent, messages)}."""
    verifier_tables(conn, noms)
    # lecture de tous les fichiers avant toute écriture : un fichier
    # mal formé est refusé sans avoir rien importé
    contenus = {}
    for nom in TABLES:
        if nom not in noms:
            continue
        chemin = os.path.join(repertoire, TABLES[nom]["fichier"])
        t = TABLES[nom]
        contenus[nom] = (lire_fichier(chemin, t["colonnes"],
                                      t.get("facultatives", ()))
                         if os.path.exists(chemin) else None)
    resultats = {}
    try:
        for nom, lignes in contenus.items():
            if lignes is None:
                resultats[nom] = (None, [])
                continue
            resultats[nom] = importer_table(conn, nom, lignes, mettre_a_jour)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return resultats
