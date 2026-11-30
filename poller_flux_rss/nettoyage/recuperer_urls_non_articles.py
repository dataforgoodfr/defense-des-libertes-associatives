# -*- coding: utf-8 -*-
"""
recuperer_urls_non_articles.py v1.2 — récupérer les ARTICLES cachés
derrière les pre-sources à URL image
===============================================================

DFG libertés culturelles. Les pre-sources dont url_page est une
image (img.lemde.fr, www.radiofrance.fr/s3/..., images.bfmtv.com)
portaient souvent un VRAI article (titre/description corrects),
dont l'URL a été perdue (le flux donnait l'image comme lien). Purger ces
lignes perdrait ces articles : ce script tente de les RETROUVER
avant tout nettoyage.

Méthode, pour chaque pre-source à URL non article (dans l'ordre) :
1. recherche Google actualités : "titre exact" + site:domaine-de-
   l'image (préfixes img./images./static./www. retirés) ; si elle
   renvoie vide (apostrophe/ponctuation typographique), le titre
   est retenté SANS guillemets ;
2. les liens google du résultat sont résolus comme dans le poller
   (signature + batchexecute) ;
3. on retient l'entrée dont le titre correspond EXACTEMENT à la
   pre-source (normalisé : casse, accents, ponctuation), sinon un
   titre fortement ressemblant (ratio >= 0.90 : tolère le suffixe
   de source " - Le Figaro" ajouté par Google actualités), sinon
   la première du même domaine ; si rien et que le domaine de
   l'image est un CDN distinct du domaine rédactionnel (ex.
   i.f1g.fr pour lefigaro.fr), recherche élargie SANS site: où
   seul un titre identique/ressemblant est accepté ;
4. l'URL finale remplace url_page (url_origine garde l'URL d'image
   reçue du flux ; le lien google de la recherche n'est pas gardé) ;
   la pre-source garde son titre, sa date...

Anti-doublon : si l'URL retrouvée existe déjà (pre_sources d'un
autre flux, ou sources), la pre-source est redondante :
listée, ou supprimée avec --supprimer-doublons (le nettoyage
final se fait ensuite avec purger_urls_non_articles.py --appliquer).

Ordre conseillé sur votre base :
  1. uv run python nettoyage/recuperer_urls_non_articles.py --db ... --reperage
  2. uv run python nettoyage/recuperer_urls_non_articles.py --db ...  (relancer
     --max parLot tant qu'il en reste ; non résolues retentées)
  3. uv run python nettoyage/purger_urls_non_articles.py --db ... --appliquer

Base au schéma v11 au moins (url_origine). Réseau requis (Google
actualités).
"""

import argparse
import difflib
import os
import sqlite3
import sys
import unicodedata
from urllib.parse import urlsplit, quote_plus

# Lancement comme fichier (uv run python nettoyage/recuperer_urls_non_articles.py) : la
# racine du dépôt est ajoutée au chemin de recherche des imports
# (« from commun import ... »). Inutile avec : uv run python -m nettoyage.recuperer_urls_non_articles
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from collecte import flux as FLUX
from collecte import outils as OUTILS
from collecte import parametres as PARAMETRES
from commun import chemins as CHEMINS
from commun import journal as JOURNAL

VERSION = "v1.2"

MODELE_RECHERCHE = ("https://news.google.com/rss/search?q={q}"
                    "&hl=fr&gl=FR&ceid=FR:fr")


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def est_url_article(url):
    return OUTILS.est_url_article(url)


def normaliser_titre(t):
    """Titre comparable : NFD sans accents, minuscules, sans
    ponctuation, espaces compactés."""
    if not t:
        return ""
    t = unicodedata.normalize("NFD", t)
    t = ("".join(c for c in t
                 if not unicodedata.combining(c)).lower())
    t = "".join(c if c.isalnum() else " " for c in t)
    return " ".join(t.split())


_PREFIXES_IMAGES = ("img.", "images.", "image.", "static.", "cdn.",
                    "medias.", "media.", "s3.")


def domaine_image(url):
    """Domaine de base déduit de l'URL image (img.lemde.fr ->
    lemde.fr), pour cibler la recherche et valider l'URL retrouvée."""
    d = (urlsplit(url).hostname or "").lower().rstrip(".")
    # www. puis les préfixes de CDN les plus courants
    while d and any(d.startswith(p) for p in
                    _PREFIXES_IMAGES + ("www.",)):
        d = d.split(".", 1)[1] if "." in d else d
        if d.count(".") <= 1:
            break
    return d


def resoudre_chemin_base(chemin):
    """Chemin relatif résolu depuis la racine du dépôt, puis depuis
    le répertoire courant (commun/chemins.py). Retourne
    (chemin_effectif, existe, essais)."""
    return CHEMINS.resoudre_chemin_base(chemin)


def verifier_base(conn, chemin):
    colonnes = {r[1] for r in conn.execute(
        "PRAGMA table_info(pre_sources)")}
    if "url_origine" not in colonnes:
        log(f"[REFUS] {chemin} : pre_sources.url_origine absent "
            f"(schéma < v11). Lancez d'abord : uv run python data_ref/maj_base.py "
            f"--db \"{chemin}\"")
        sys.exit(1)


SEUIL_TITRE = 0.90     # ressemblance mini (suffixe " - Le Figaro" etc.)


def choisir(candidats, titre_n, domaine):
    """Choisit dans la liste résolue (dans l'ordre) : titre normalisé
    identique ; sinon titre fortement ressemblant (ratio >= 0.90,
    tolère le suffixe de source " - Le Figaro" ajouté par Google
    actualités) ; sinon (si domaine fourni) première URL de ce
    domaine."""
    if not titre_n or not candidats:
        return None
    meilleur = (0.0, None)
    for t, finale, proxy in candidats:
        tn = normaliser_titre(t)
        if tn == titre_n:
            return (finale.strip(), (proxy or "").strip())
        ratio = difflib.SequenceMatcher(None, titre_n, tn).ratio()
        if ratio > meilleur[0]:
            meilleur = (ratio, (finale.strip(), (proxy or "").strip()))
    if meilleur[0] >= SEUIL_TITRE:
        return meilleur[1]
    if domaine:
        for t, finale, proxy in candidats:
            dom = (urlsplit(finale).hostname or "").lower()
            if dom.endswith(domaine) or domaine.endswith(dom):
                return (finale.strip(), (proxy or "").strip())
    return None


def chercher_article(titre, domaine):
    """Recherche Google actualités résolue : liste (titre, url
    finale, lien google). Retourne [] si aucun résultat résolu.
    Le titre est d'abord cherché ENTRE GUILLEMETS (match strict) ;
    si Google ne renvoie rien (certaines ponctuations
    typographiques, ex. l'apostrophe ', cassent la recherche de
    phrase), on retente le titre SANS guillemets."""
    base = (titre or "").strip().replace('"', ' ')
    if not base:
        return []
    deja_vus = set()
    for q_brut in ('"' + base + '"', base):
        q = q_brut + (" site:" + domaine if domaine else "")
        url = MODELE_RECHERCHE.format(q=quote_plus(q))
        resultat = FLUX.lire_google_news({"id": 0, "média": "RÉCUPÉRATION",
                                       "url": url})
        out = []
        for e in resultat.get("entrees", []):
            entree = ((e.get("titre") or ""),
                      (e.get("lien") or "").strip(),
                      (e.get("lien_google") or "").strip())
            if entree[1] and entree[1] not in deja_vus:
                deja_vus.add(entree[1])
                out.append(entree)
        if out:
            return out
    return []


def parser_arguments():
    """Options de la ligne de commande (voir --help)."""
    ap = argparse.ArgumentParser(
        description="Retrouver l'URL du VRAI article derrière les "
                    "pre-sources à URL image (recherche titre + "
                    "site sur Google actualités).")
    ap.add_argument("--version", action="version",
                    version=f"recuperer_urls_non_articles.py {VERSION}")
    ap.add_argument("--db",
                    default=CHEMINS.BASE_DEFAUT,
                    help="base SQLite (défaut : "
                         "output/libertes_culturelles.db)")
    ap.add_argument("--max", type=int, default=50,
                    help="pre-sources traitées par exécution (50)")
    ap.add_argument("--delai", type=float, default=0.5,
                    help="délai s entre signatures google (0.5)")
    ap.add_argument("--supprimer-doublons", action="store_true",
                    help="supprimer une pre-source dont l'URL "
                         "retrouvée existe déjà ailleurs (sinon "
                         "listée)")
    ap.add_argument("--reperage", action="store_true",
                    help="lister sans rien modifier ni accéder au "
                         "réseau")
    return ap.parse_args()


def ouvrir_base(chemin_demande):
    """Connexion à la base (clés étrangères actives), après contrôle de
    ses colonnes ; sortie du programme si elle est introuvable."""
    chemin, existe, essais = resoudre_chemin_base(chemin_demande)
    if not existe:
        log("[REFUS] base introuvable. Emplacements essayés : "
            + " ; ".join(os.path.abspath(c) for c in essais))
        sys.exit(1)
    if os.path.abspath(chemin) != os.path.abspath(chemin_demande):
        log(f"[INFO] base résolue : {os.path.abspath(chemin)}")

    conn = sqlite3.connect(chemin, timeout=30)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    verifier_base(conn, chemin)

    return conn, chemin


def pre_sources_non_articles(conn):
    """[(id, url_page, titre)] des pre_sources dont l'URL n'est pas celle
    d'un article (image, document...)."""
    lignes = []
    for pid, url, titre in conn.execute(
            "SELECT id, url_page, titre FROM pre_sources "
            "WHERE url_page IS NOT NULL ORDER BY id"):
        if not est_url_article(url):
            lignes.append((pid, url, (titre or "").strip()))
    return lignes


def retrouver_article(pid, url, titre):
    """(URL de l'article, lien google) retrouvé par une recherche Google
    actualités sur le titre, d'abord sur le domaine de l'image, puis sans
    domaine (titre identique ou très ressemblant) ; None si rien."""
    domaine = domaine_image(url)
    titre_n = normaliser_titre(titre)
    choisi = None
    if titre:
        candidats = chercher_article(titre, domaine)
        choisi = choisir(candidats, titre_n, domaine)
        if choisi is None and domaine:
            # CDN distinct du domaine rédactionnel (ex. i.f1g.fr
            # pour lefigaro.fr) : recherche élargie SANS site:,
            # titre identique ou fortement ressemblant uniquement
            log(f"  id={pid} rien sur {domaine}, élargissement "
                f"sans site: (titre identique/ressemblant)")
            choisi = choisir(chercher_article(titre, ""),
                             titre_n, None)
    return choisi


def main():
    """Ligne de commande : options dans --help, usage dans l'en-tête du module."""
    for flux_sortie in (sys.stdout, sys.stderr):   # Windows : accents
        try:
            flux_sortie.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    args = parser_arguments()
    JOURNAL.configurer("nettoyage")
    conn, chemin = ouvrir_base(args.db)
    lignes = pre_sources_non_articles(conn)
    log(f"[RÉCUPÉRATION] {len(lignes)} pre-source(s) à URL non "
        f"article (image...) sur {chemin}")
    if not lignes:
        conn.close()
        return
    if args.reperage:
        for pid, url, titre in lignes[:5]:
            log(f"    id={pid} : {titre[:70]}")
            log(f"        {url}")
        log("[REPÉRAGE] rien n'a été modifié.")
        conn.close()
        return

    # cadence des appels google (fonctions de résolution du poller)
    PARAMETRES.CONFIG.setdefault("google_news", {})
    PARAMETRES.CONFIG["google_news"]["delai_resolution_s"] = max(
        0.0, args.delai)

    cas_pre = {r[0] for r in conn.execute(
        "SELECT DISTINCT pre_source_id FROM cas_sources "
        "WHERE pre_source_id IS NOT NULL")}
    nb_recup = nb_doublons = nb_suppr = nb_echoues = 0
    a_traiter = lignes[:max(1, args.max)]
    suivi = JOURNAL.Progression("recherches d'articles", len(a_traiter),
                                intervalle_s=20)
    for pid, url, titre in a_traiter:
        suivi.avancer()
        choisi = retrouver_article(pid, url, titre) if titre else None
        if not choisi:
            nb_echoues += 1
            continue
        finale, _lien_google = choisi
        existante = conn.execute(
            "SELECT 1 FROM pre_sources WHERE url_page = ? AND "
            "id != ? LIMIT 1", (finale, pid)).fetchone() is not None
        existante = existante or conn.execute(
            "SELECT 1 FROM sources WHERE url = ? LIMIT 1",
            (finale,)).fetchone() is not None
        if existante:
            nb_doublons += 1
            if (args.supprimer_doublons and pid not in cas_pre):
                conn.execute("DELETE FROM pre_sources WHERE id = ?",
                             (pid,))
                nb_suppr += 1
            else:
                log(f"  doublon conservé, id={pid} : déjà en base "
                    f"-> {finale}")
            continue
        conn.execute(
            "UPDATE pre_sources SET url_page = ?, url_norm = ?, "
            "source_id = NULL WHERE id = ?",
            (finale, OUTILS.normaliser_url_article(finale), pid))
        nb_recup += 1
        log(f"  id={pid} récupéré : {finale}")
    conn.commit()
    log(f"[OK] {nb_recup} pre-source(s) récupérée(s) (url_page = "
        f"article retrouvé), "
        f"{nb_doublons} doublon(s) dont {nb_suppr} supprimé(s) "
        f"(option), {nb_echoues} sans correspondance "
        f"(relancez pour les retenter).")
    log("  nettoyage final des irrécupérables : "
        "purger_urls_non_articles.py --appliquer")
    conn.close()


if __name__ == "__main__":
    main()