#!/usr/bin/env python3
"""
ajouter_fournisseur.py — ajouter un média et ses flux RSS
=========================================================

Ajoute (ou complète) un fournisseur de sources, surtout un média, et ses
flux RSS. Rejouable sans risque :

- le fournisseur est cherché par son domaine, à défaut par son nom ; s'il
  existe déjà, seuls ses champs VIDES sont remplis ;
- un flux dont l'URL est déjà en base est laissé tel quel ; s'il est
  rattaché à un autre média, c'est signalé.

Pour ajouter beaucoup de médias d'un coup : data_ref/importer_referentiel.py.

Usage :
  uv run python src/fournisseurs/ajouter_fournisseur.py \
      --nom "WebThéâtre" --domaine webtheatre.fr --categorie National \
      --flux "https://www.webtheatre.fr/spip.php?page=backend"
"""

import argparse
import os
import sys

# Lancement comme fichier (uv run python src/fournisseurs/ajouter_fournisseur.py) :
# le dossier src/ est ajouté au chemin de recherche des imports.
# Inutile depuis src/ : uv run python -m fournisseurs.ajouter_fournisseur
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from commun import base as BASE
from commun import chemins as CHEMINS
from commun import journal as JOURNAL
from commun import urls as URLS
from commun.dates import date_sql, maintenant

CATEGORIES = ("National", "Régional", "Autre")


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def normaliser_domaine(saisie):
    """Domaine sans « www. », en minuscules ; accepte aussi une URL."""
    saisie = (saisie or "").strip()
    return URLS.domaine(saisie if "://" in saisie else "//" + saisie)


def trouver_fournisseur(conn, nom, domaine):
    """Id du fournisseur de ce domaine, à défaut de ce nom, sinon None.
    Comparaisons en Python : LOWER de SQLite ignore les majuscules
    accentuées (« L'Équipe »)."""
    lignes = conn.execute(
        "SELECT id, nom, domaine_principal FROM fournisseur_source "
        "ORDER BY id").fetchall()
    for id_, _, domaine_connu in lignes:
        if domaine_connu and normaliser_domaine(domaine_connu) == domaine:
            return id_
    for id_, nom_connu, _ in lignes:
        if nom_connu.strip().lower() == nom.lower():
            return id_
    return None


def creer_ou_completer(conn, nom, domaine, type_, categorie):
    """Crée le fournisseur, ou remplit ses champs vides. Retourne
    (id, « créé » / « complété » / « déjà présent »)."""
    id_ = trouver_fournisseur(conn, nom, domaine)
    if id_ is None:
        id_ = conn.execute(
            "INSERT INTO fournisseur_source "
            "(nom, type, domaine_principal, categorie, date_maj_utc) "
            "VALUES (?, ?, ?, ?, ?) RETURNING id",
            (nom, type_, domaine, categorie,
             date_sql(maintenant()))).fetchone()[0]
        return id_, "créé"
    # type et catégorie sont toujours remplis (NOT NULL) : seul le domaine
    # peut manquer
    domaine_connu = conn.execute(
        "SELECT domaine_principal FROM fournisseur_source WHERE id = ?",
        (id_,)).fetchone()[0]
    if domaine_connu:
        return id_, "déjà présent"
    conn.execute(
        "UPDATE fournisseur_source SET domaine_principal = ?, "
        "date_maj_utc = ? WHERE id = ?",
        (domaine, date_sql(maintenant()), id_))
    return id_, "complété"


def ajouter_flux(conn, media_id, url):
    """Ajoute un flux RSS actif au média, sauf si son URL est déjà en
    base. Retourne (id du flux, créé ou non, nom de l'autre média auquel
    il est déjà rattaché, sinon None)."""
    existant = conn.execute(
        "SELECT f.id, f.media_id, m.nom FROM flux f "
        "LEFT JOIN fournisseur_source m ON m.id = f.media_id "
        "WHERE f.url = ?", (url,)).fetchone()
    if existant:
        id_, media_connu, nom_connu = existant
        autre = None if media_connu == media_id else (nom_connu or "aucun média")
        return id_, False, autre
    id_ = conn.execute(
        "INSERT INTO flux (media_id, type, url, actif) "
        "VALUES (?, 'flux_rss', ?, 1) RETURNING id",
        (media_id, url)).fetchone()[0]
    return id_, True, None


def parser_arguments():
    """Options de la ligne de commande (voir --help)."""
    ap = argparse.ArgumentParser(
        description="Ajouter un média et ses flux RSS. Rejouable.")
    CHEMINS.ajouter_option_db(ap)
    ap.add_argument("--nom", required=True,
                    help="nom du fournisseur (ex. WebThéâtre)")
    ap.add_argument("--domaine", default=None,
                    help="domaine principal (ex. webtheatre.fr) ; "
                         "déduit du premier --flux si absent")
    ap.add_argument("--type", default="Média",
                    help="type de fournisseur, texte libre (défaut : Média)")
    ap.add_argument("--categorie", default="Autre", choices=CATEGORIES,
                    help="défaut : Autre")
    ap.add_argument("--flux", action="append", default=[],
                    help="URL d'un flux RSS à ajouter (répétable)")
    return ap.parse_args()


def main():
    """Ligne de commande : options dans --help, usage dans l'en-tête du module."""
    args = parser_arguments()
    JOURNAL.configurer("referentiels")

    nom = args.nom.strip()
    urls = [u.strip() for u in args.flux if u.strip()]
    domaine = normaliser_domaine(args.domaine or (urls[0] if urls else ""))
    if not nom or not domaine:
        log("[REFUS] --nom et --domaine requis (le domaine peut être "
            "déduit d'un --flux).")
        sys.exit(1)

    chemin, existe, essais = CHEMINS.resoudre_chemin_base(args.db)
    if not existe:
        log("[REFUS] base introuvable (créez-la avec init_base.py). "
            "Emplacements essayés : "
            + " ; ".join(os.path.abspath(c) for c in essais))
        sys.exit(1)

    conn = BASE.connecter(chemin)
    try:
        if not BASE.table_existe(conn, "fournisseur_source"):
            log(f"[REFUS] {chemin} : table fournisseur_source absente "
                "(base à créer avec init_base.py)")
            sys.exit(1)
        media_id, statut = creer_ou_completer(
            conn, nom, domaine, args.type.strip() or "Média", args.categorie)
        nom_base, type_, domaine_base, categorie = conn.execute(
            "SELECT nom, type, domaine_principal, categorie "
            "FROM fournisseur_source WHERE id = ?", (media_id,)).fetchone()
        flux = [(url, *ajouter_flux(conn, media_id, url)) for url in urls]
        conn.commit()
    finally:
        conn.close()

    log(f"[OK] fournisseur {nom_base} : {statut} (id {media_id}, type {type_}, "
        f"domaine {domaine_base}, catégorie {categorie})")
    for url, flux_id, cree, autre in flux:
        if autre:
            log(f"[ATTENTION] flux {flux_id} : {url} déjà rattaché à "
                f"« {autre} », laissé tel quel")
        else:
            log(f"[OK] flux {flux_id} : {url} "
                + ("ajouté" if cree else "déjà présent"))


if __name__ == "__main__":
    main()
