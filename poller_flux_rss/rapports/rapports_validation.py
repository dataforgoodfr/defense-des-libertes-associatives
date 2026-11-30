#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
rapports_validation.py v2.7 — rapports CSV de suivi et de validation
====================================================================

DFG libertés culturelles. Lit la base (sans rien y écrire) et produit
un rapport CSV, à côté de la base par défaut (séparateur « ; », UTF-8
avec BOM pour Excel), avec une synthèse dans la console.

Rapports (--rapport, défaut : scoring_details) :

  bilan               statuts de détection des pre_sources et sources,
                      part de vrais cas par statut, cas identifiés,
                      cibles hors périmètre, médias bloqués, nouveaux
                      médias à revoir ; bilan.csv par semaine,
                      bilan_jours.csv par jour, <bilan>_nouveaux_medias.csv.
                      Options : --par publication|import, --depuis,
                      --jusqua.
  revue_cas           sur une période récente (défaut : 21 jours) :
                      cas identifiés croisés avec la validation humaine
                      (avérés, faux positifs, à valider), cas avérés
                      manqués et pourquoi, cas saisis à la main
                      retrouvés ou non ; synthèses par ancienneté
                      (récents / anciens), par niveau de détection
                      (résumé / page) et par type de flux (RSS,
                      sitemap, Google actualités : qualité et cas
                      avérés apportés par ce seul type) ; parcours
                      de chaque article (résumé puis page), critères
                      qui ont fait monter / baisser le score, causes
                      récurrentes des faux positifs et des manqués ;
                      chiffres par fournisseur du flux (Google, chaque
                      média) ; définitions dans <rapport>_definitions.csv.
  priorites           articles à valider en priorité pour améliorer le
                      modèle (requête rapports/priorites_validation.sql,
                      partagée avec DBeaver).
  scoring_details     une ligne par pre_source puis par source : statut
                      de détection, URL, URL d'origine, validation
                      humaine, score actuel et score précédent
                      (décision, critères, modèle).
  comparaison_scores  modèle actuel / modèle précédent sur chaque cible
                      scorée ; console : croisement des décisions, AUC,
                      précision / rappel sur les cibles étiquetées. À
                      lancer après un réentraînement et un rescoring.
  comparaison_extractions  champs extraits par deux exécutions
                      (--executions A,B ; défaut : les deux dernières).
  corrections_manuelles    valeurs automatiques des cas corrigées ou
                      confirmées à la main, précision observée par champ.
  erreurs_media       échecs de lecture des flux et de scraping, par
                      fournisseur puis par flux, avec le code d'erreur.
  etat_medias         une ligne par média, qu'il marche bien ou non :
                      réussite des lectures de flux et des pages,
                      articles collectés et retenus, cas apportés et
                      validés, état (bon, partiel, mauvais, bloqué,
                      sans activité). --depuis / --jusqua limitent les
                      journaux.

Une table absente (base trop ancienne) est signalée avec un renvoi
vers data_ref/init_base.py ou data_ref/maj_base.py.
Historique des versions : docs/historique-versions.md.

Usage :
  uv run python rapports/rapports_validation.py --rapport bilan
  uv run python rapports/rapports_validation.py --rapport revue_cas --depuis 2026-11-01
  uv run python rapports/rapports_validation.py --rapport scoring_details --sortie mon_rapport.csv
  uv run python rapports/rapports_validation.py --db AUTRE_BASE.db --rapport erreurs_media
"""

import argparse
import csv
import os
import re
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
# Lancement comme fichier (uv run python rapports/rapports_validation.py) : la
# racine du dépôt est ajoutée au chemin de recherche des imports
# (« from commun import ... »). Inutile avec : uv run python -m rapports.rapports_validation
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from commun import chemins as CHEMINS
from commun import journal as JOURNAL
from commun import urls as URLS

VERSION = "v2.8"

# préfixe de scores.moteur_version du score v2 (score_detection.py)
PREFIXE_V2 = "score_detection"


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def resoudre_chemin_base(chemin):
    """Chemin relatif résolu depuis la racine du dépôt, puis depuis
    le répertoire courant (commun/chemins.py). Retourne
    (chemin_effectif, existe, essais)."""
    return CHEMINS.resoudre_chemin_base(chemin)


def verifier_base(conn, chemin, tables):
    """Refuse l'exécution si une table requise par le rapport est
    absente (base trop ancienne)."""
    for table in tables:
        if not conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' "
                "AND name = ?", (table,)).fetchone():
            log("[REFUS] " + chemin + " : table " + table
                + " absente (base trop ancienne ?). Lancez "
                "init_base.py ou maj_base.py (v2.3+).")
            sys.exit(1)


def charger_criteres(conn):
    """{score_id: « critère (valeurs) ; ... »} de scores_criteres
    (ordre d'insertion, celui du moteur à l'exécution)."""
    detail = {}
    for sid, critere, valeurs in conn.execute(
            "SELECT score_id, critere, valeurs FROM scores_criteres "
            "ORDER BY score_id, id"):
        detail.setdefault(sid, []).append(
            critere + " (" + valeurs + ")")
    return {sid: " ; ".join(parties) for sid, parties in detail.items()}


def historiques_scores(conn, cible_type):
    """{cible_id: [(score_id, score, moteur_version), ...]} des scores
    de détection (score v2), dans l'ordre d'insertion (dernières
    lignes = scores les plus récents). Les lignes de l'ancien score
    v1 d'une base non migrée sont ignorées."""
    par_cible = {}
    for cid, sid, score, moteur in conn.execute(
            "SELECT cible_id, id, score, moteur_version FROM scores "
            "WHERE cible_type = ? AND moteur_version LIKE ? || '%' "
            "ORDER BY cible_id, id", (cible_type, PREFIXE_V2)):
        par_cible.setdefault(cid, []).append((sid, score, moteur))
    return par_cible


def _decisions(conn):
    """{score_id: décision} des scores de détection."""
    return dict(conn.execute(
        "SELECT score_id, valeurs FROM scores_criteres "
        "WHERE critere = 'décision' AND moteur_version LIKE ? || '%'",
        (PREFIXE_V2,)))


def rapport_scoring_details(conn, chemin_sortie):
    """Écrit scoring_details.csv ; retourne (nb pre_sources,
    nb sources, nb lignes)."""
    criteres = charger_criteres(conn)
    historiques = {t: historiques_scores(conn, t) for t in ("pre_source", "source")}
    decisions = _decisions(conn)

    def zone(entree):
        """(id, score, décision, critères, modèle) d'un score ; vides
        si pas de score. Les critères n'incluent pas la décision."""
        if entree is None:
            return ["", "", "", "", ""]
        sid, score, moteur = entree
        return [str(sid), "" if score is None else str(score),
                decisions.get(sid, ""),
                " ; ".join(p for p in criteres.get(sid, "").split(" ; ")
                           if p and not p.startswith("décision (")),
                moteur]

    pre_sources = conn.execute(
        "SELECT p.id, COALESCE(p.titre, ''), COALESCE(p.contenu_rss, ''), "
        "COALESCE(p.date_publication_utc, ''), COALESCE(p.url_page, ''), "
        "CASE WHEN COALESCE(p.url_origine, '') != COALESCE(p.url_page, '') "
        "THEN p.url_origine ELSE '' END, "
        "COALESCE(fs.nom, ''), COALESCE(f.type, ''), p.cas_flag_reel, NULL, "
        "COALESCE(p.statut_detection, '') "
        "FROM pre_sources p "
        "LEFT JOIN fournisseur_source fs ON fs.id = p.media_id "
        "LEFT JOIN flux f ON f.id = p.flux_id "
        "ORDER BY p.id").fetchall()
    sources = conn.execute(
        "SELECT s.id, COALESCE(s.titre, ''), '', "
        "COALESCE(s.date_publication_page, ''), "
        "COALESCE(NULLIF(s.url_finale, ''), s.url, ''), '', "
        "COALESCE(fs.nom, ''), '', s.cas_flag_reel, s.cas_sma, "
        "COALESCE(s.statut_detection, '') "
        "FROM sources s "
        "LEFT JOIN fournisseur_source fs ON fs.id = s.media_id "
        "ORDER BY s.id").fetchall()

    def booleen(v):
        return {1: "true", 0: "false"}.get(v, "")

    entetes = ["type", "id", "titre", "média", "type flux",
               "description (pre_source)", "date publication", "URL",
               "URL d'origine (Google, flux)", "cas avéré", "cas SMA",
               "statut détection",
               "id score actuel", "score actuel", "décision actuelle",
               "critères (score actuel)", "modèle score actuel",
               "id score précédent", "score précédent",
               "décision précédente", "critères (score précédent)",
               "modèle score précédent"]
    lignes = []
    for cible_type, rangs in (("pre_source", pre_sources), ("source", sources)):
        for (cid, titre, description, date_pub, url, origine, media,
             type_flux, flag, sma, statut) in rangs:
            historique = historiques[cible_type].get(cid, [])
            lignes.append(
                [cible_type, cid, titre, media, type_flux, description,
                 date_pub, url, origine, booleen(flag), booleen(sma), statut]
                + zone(historique[-1] if historique else None)
                + zone(historique[-2] if len(historique) > 1 else None))

    dossier = os.path.dirname(os.path.abspath(chemin_sortie))
    if dossier and not os.path.isdir(dossier):
        os.makedirs(dossier, exist_ok=True)
    with open(chemin_sortie, "w", encoding="utf-8-sig",
              newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(entetes)
        w.writerows(lignes)
    return len(pre_sources), len(sources), len(lignes)


RE_HTTP = re.compile(r"HTTP (\d+)")


def _code_erreur(diagnostic):
    """Classe un diagnostic : « HTTP NNN » si présent, sinon DNS,
    timeout, TLS-certificat, connexion, résolution Google,
    « non renseigné », sinon « autre »."""
    m = RE_HTTP.search(diagnostic or "")
    if m:
        return "HTTP " + m.group(1)
    d = (diagnostic or "").strip().lower()
    if not d:
        return "non renseigné"
    if "dns" in d:
        return "DNS"
    if ("délai" in d or "delai" in d or "timeout" in d
            or "timed out" in d):
        return "timeout"
    if "tls" in d or "ssl" in d or "certificat" in d:
        return "TLS-certificat"
    if ("reset" in d or "connexion" in d or "connection" in d
            or "incomplet" in d):
        return "connexion"
    if "quota" in d or "google" in d:
        return "résolution Google"
    return "autre"


def _cause_racine(diagnostic):
    """Texte après « HTTP N - » (ou premier « - »), sinon le
    diagnostic tronqué à 120 caractères."""
    texte = (diagnostic or "").strip()
    if " - " in texte:
        texte = texte.split(" - ", 1)[1]
    return texte[:120]


def rapport_erreurs_media(conn, chemin_sortie):
    """Écrit erreurs_media.csv : erreurs consolidées par
    FOURNISSEUR puis par FLUX. Retourne (lignes fournisseur,
    lignes flux, lignes totales)."""
    fournisseurs = {fid: (nom, ftype, cat) for fid, nom, ftype, cat
                    in conn.execute(
                        "SELECT id, COALESCE(nom, ''), "
                        "COALESCE(type, ''), COALESCE(categorie, '') "
                        "FROM fournisseur_source")}
    flux = {fid: (media_id, ftype, url) for fid, media_id, ftype, url
            in conn.execute(
                "SELECT id, COALESCE(media_id, 0), "
                "COALESCE(type, ''), COALESCE(url, '') FROM flux")}

    # (niveau, entite_id, cible) -> [tentatives, échecs]
    entites = {}
    # (niveau, entite_id, cible, code) -> [nb, 1re, dernière, cause]
    erreurs = {}

    def toucher(cle, statut, diagnostic, date_tentative):
        cpt = entites.setdefault(cle, [0, 0])
        cpt[0] += 1
        if statut != "succès":
            cpt[1] += 1
            code = _code_erreur(diagnostic)
            d = erreurs.setdefault(cle, {}).setdefault(
                code, [0, date_tentative, date_tentative, ""])
            d[0] += 1
            if date_tentative < d[1]:
                d[1] = date_tentative
            if date_tentative > d[2]:
                d[2] = date_tentative
            d[3] = _cause_racine(diagnostic)

    for media_id, flux_id, statut, diagnostic, date_t in conn.execute(
            "SELECT COALESCE(media_id, 0), COALESCE(flux_id, 0), "
            "statut, COALESCE(diagnostic, ''), "
            "COALESCE(date_tentative_utc, '') "
            "FROM journal_lectures"):
        toucher(("fournisseur", media_id, "lectures flux"),
                statut, diagnostic, date_t)
        if flux_id:
            toucher(("flux", flux_id, "lectures flux"),
                    statut, diagnostic, date_t)

    for media_id, statut, diagnostic, date_t in conn.execute(
            "SELECT COALESCE(media_id, 0), statut, "
            "COALESCE(diagnostic, ''), "
            "COALESCE(date_tentative_utc, '') "
            "FROM journal_scrapings"):
        toucher(("fournisseur", media_id, "scrapings pages"),
                statut, diagnostic, date_t)

    def fiche_fournisseur(media_id):
        if media_id in fournisseurs:
            return fournisseurs[media_id]
        return ("(hors fournisseur / supprimé)", "", "")

    entetes = ["niveau", "fournisseur", "type fournisseur",
               "catégorie", "flux id", "type flux", "URL flux",
               "cible", "code erreur", "cause racine",
               "nb tentatives", "nb échecs", "% échec",
               "première erreur (UTC)", "dernière erreur (UTC)"]
    lignes = []
    for cle, codes in erreurs.items():
        niveau, entite, cible = cle
        tentatives, echecs = entites[cle]
        if niveau == "fournisseur":
            nom, ftype, cat = fiche_fournisseur(entite)
            fid, tflux, uflux = "", "", ""
        else:
            f_media, tflux, uflux = flux.get(entite, (0, "", ""))
            nom, ftype, cat = fiche_fournisseur(f_media)
            fid = entite
        if tentatives:
            pourcent = str(round(100 * echecs / tentatives))
        else:
            pourcent = "0"
        for code in sorted(codes):
            nb, premiere, derniere, cause = codes[code]
            lignes.append([niveau, nom, ftype, cat, str(fid),
                           tflux, uflux, cible, code, cause,
                           str(tentatives), str(nb), pourcent,
                           premiere, derniere])

    lignes.sort(key=lambda l: (0 if l[0] == "fournisseur" else 1,
                               -int(l[11])))
    nb_f = sum(1 for l in lignes if l[0] == "fournisseur")
    nb_flux = len(lignes) - nb_f

    dossier = os.path.dirname(os.path.abspath(chemin_sortie))
    if dossier and not os.path.isdir(dossier):
        os.makedirs(dossier, exist_ok=True)
    with open(chemin_sortie, "w", encoding="utf-8-sig",
              newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(entetes)
        w.writerows(lignes)
    return nb_f, nb_flux, len(lignes)


# ------------------------------------------------------------------
# Rapport « etat_medias » : une ligne par média, qu'il marche bien
# ou non (erreurs_media ne liste que les médias en erreur)
# ------------------------------------------------------------------
# taux de réussite (en %) : au moins SEUIL_BON sur les flux ET sur les
# pages -> « bon » ; sous SEUIL_PARTIEL sur l'un des deux -> « mauvais »
# ; entre les deux -> « partiel ». Un taux sans tentative est ignoré.
SEUIL_BON = 90
SEUIL_PARTIEL = 50
# ordre d'affichage des états (fichier et console)
ETATS_MEDIA = ("bon", "partiel", "mauvais", "bloqué", "sans activité")
ENTETE_ETAT_MEDIAS = [
    "état", "media_id", "fournisseur", "type", "catégorie", "domaine",
    "flux actifs", "lectures de flux", "lectures réussies",
    "% réussite flux", "dernière lecture réussie (UTC)",
    "nouveaux articles lus", "pages tentées", "pages lues",
    "% réussite pages", "pages complètes", "pages coupées (paywall)",
    "dernière page lue (UTC)", "articles", "articles retenus",
    "cas", "cas validés", "blocage anti-bot"]


def _filtre_periode(colonne):
    """Clause SQL « AND colonne entre --depuis et --jusqua » (vide sans
    option) et ses paramètres."""
    clause, params = "", []
    if BILAN_DEPUIS:
        clause += f" AND {colonne} >= ?"
        params.append(BILAN_DEPUIS)
    if BILAN_JUSQUA:
        # --jusqua est inclus : on compare au lendemain
        clause += f" AND {colonne} < date(?, '+1 day')"
        params.append(BILAN_JUSQUA)
    return clause, params


def _taux(reussites, tentatives):
    """Pourcentage arrondi, None sans tentative."""
    return round(100 * reussites / tentatives) if tentatives else None


def _etat_media(blocage, taux_flux, taux_pages):
    """État d'un média à partir du blocage enregistré par le poller et
    des taux de réussite (voir SEUIL_BON / SEUIL_PARTIEL)."""
    if blocage:
        return "bloqué"
    taux = [t for t in (taux_flux, taux_pages) if t is not None]
    if not taux:
        return "sans activité"
    if min(taux) >= SEUIL_BON:
        return "bon"
    if min(taux) < SEUIL_PARTIEL:
        return "mauvais"
    return "partiel"


def rapport_etat_medias(conn, chemin_sortie):
    """Écrit etat_medias.csv : pour chaque média (fournisseur_source),
    lectures de flux et scrapings de pages (tentatives, réussites,
    taux, dernière réussite), articles collectés et retenus, cas
    apportés et validés, état (bon, partiel, mauvais, bloqué, sans
    activité). Les journaux sont limités par --depuis / --jusqua ;
    articles et cas couvrent tout l'historique. Retourne (médias
    actifs, médias sans activité, lignes)."""
    def compter(requete, params=()):
        """{media_id: ligne de compteurs} d'une requête groupée par
        média (1re colonne)."""
        return {r[0]: r[1:] for r in conn.execute(requete, params)}

    clause, params = _filtre_periode("date_tentative_utc")
    lectures = compter(
        "SELECT media_id, COUNT(*), SUM(statut = 'succès'), "
        "MAX(CASE WHEN statut = 'succès' THEN date_tentative_utc END), "
        "SUM(CASE WHEN statut = 'succès' THEN COALESCE(nb_nouveaux, 0) "
        "ELSE 0 END) FROM journal_lectures WHERE media_id IS NOT NULL"
        + clause + " GROUP BY media_id", params)
    pages = compter(
        "SELECT media_id, COUNT(*), SUM(statut = 'succès'), "
        "SUM(statut_contenu = 'complet'), "
        "SUM(statut_contenu = 'coupé (paywall)'), "
        "MAX(CASE WHEN statut = 'succès' THEN date_tentative_utc END) "
        "FROM journal_scrapings WHERE media_id IS NOT NULL"
        + clause + " GROUP BY media_id", params)
    flux_actifs = compter(
        "SELECT media_id, COUNT(*) FROM flux WHERE actif = 1 "
        "GROUP BY media_id")
    articles = compter(
        "SELECT media_id, COUNT(*), SUM(statut_detection IN "
        "('cas probable', 'à revoir', 'à scraper')) FROM pre_sources "
        "GROUP BY media_id")
    # un cas compte pour chaque média qui a publié l'un de ses articles
    cas = compter(
        "SELECT m, COUNT(DISTINCT cas_id), "
        "COUNT(DISTINCT CASE WHEN statut = 'validé' THEN cas_id END) "
        "FROM (SELECT COALESCE(cs.media_id, s.media_id, p.media_id) AS m, "
        "cs.cas_id, c.statut FROM cas_sources cs "
        "JOIN cas c ON c.id = cs.cas_id "
        "LEFT JOIN sources s ON s.id = cs.source_id "
        "LEFT JOIN pre_sources p ON p.id = cs.pre_source_id) "
        "WHERE m IS NOT NULL GROUP BY m")

    lignes = []
    for mid, nom, ftype, cat, domaine, blocage in conn.execute(
            "SELECT id, nom, COALESCE(type, ''), COALESCE(categorie, ''), "
            "COALESCE(domaine_principal, ''), "
            "COALESCE(blocage_anti_bot, '') FROM fournisseur_source"):
        lec_n, lec_ok, lec_der, nouveaux = lectures.get(mid, (0, 0, "", 0))
        pag_n, pag_ok, complet, coupe, pag_der = pages.get(
            mid, (0, 0, 0, 0, ""))
        nb_art, retenus = articles.get(mid, (0, 0))
        nb_cas, valides = cas.get(mid, (0, 0))
        taux_flux, taux_pages = _taux(lec_ok, lec_n), _taux(pag_ok, pag_n)
        lignes.append([
            _etat_media(blocage, taux_flux, taux_pages), mid, nom, ftype,
            cat, domaine, flux_actifs.get(mid, (0,))[0], lec_n, lec_ok,
            "" if taux_flux is None else taux_flux, lec_der or "",
            nouveaux, pag_n, pag_ok,
            "" if taux_pages is None else taux_pages, complet or 0,
            coupe or 0, pag_der or "", nb_art, retenus or 0, nb_cas,
            valides, blocage])
    # par état, puis les médias qui apportent le plus de cas d'abord
    lignes.sort(key=lambda l: (ETATS_MEDIA.index(l[0]), -l[20], -l[18],
                               l[2]))

    dossier = os.path.dirname(os.path.abspath(chemin_sortie))
    if dossier and not os.path.isdir(dossier):
        os.makedirs(dossier, exist_ok=True)
    with open(chemin_sortie, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(ENTETE_ETAT_MEDIAS)
        w.writerows(lignes)

    par_etat = {e: [l for l in lignes if l[0] == e] for e in ETATS_MEDIA}
    periode = ""
    if BILAN_DEPUIS or BILAN_JUSQUA:
        fin = BILAN_JUSQUA or "aujourd'hui"
        periode = f" (journaux du {BILAN_DEPUIS or 'début'} au {fin})"
    log(f"[ÉTAT DES MÉDIAS]{periode} "
        + ", ".join(f"{len(par_etat[e])} {e}" for e in ETATS_MEDIA)
        + f" ; « bon » = au moins {SEUIL_BON} % de réussite sur les flux "
        f"et sur les pages, « mauvais » = moins de {SEUIL_PARTIEL} % sur "
        "l'un des deux")
    for etat in ETATS_MEDIA[:-1]:
        for l in par_etat[etat][:10]:
            log(f"      {etat:<8} {l[2]:<32} flux {str(l[9]) or '-':>4} %, "
                f"pages {str(l[14]) or '-':>4} %, {l[18]:>5} article(s), "
                f"{l[20]:>3} cas" + (f" ; {l[22]}" if l[22] else ""))
        if len(par_etat[etat]) > 10:
            log(f"      ... {len(par_etat[etat]) - 10} autre(s) "
                f"« {etat} » dans le fichier")
    sans = len(par_etat["sans activité"])
    return len(lignes) - sans, sans, len(lignes)


def _auc(paires):
    """Aire sous la courbe ROC de [(score, cas 0/1), ...] : part des
    couples (cas, non-cas) où le cas a le plus haut score (ex æquo
    comptés pour moitié). None s'il manque cas ou non-cas."""
    paires = sorted(paires)
    n1 = sum(y for _, y in paires)
    n0 = len(paires) - n1
    if not n1 or not n0:
        return None
    somme_rangs, i = 0.0, 0
    while i < len(paires):
        j = i
        while j + 1 < len(paires) and paires[j + 1][0] == paires[i][0]:
            j += 1
        rang_moyen = (i + j) / 2 + 1
        somme_rangs += rang_moyen * sum(y for _, y in paires[i:j + 1])
        i = j + 1
    return round((somme_rangs - n1 * (n1 + 1) / 2) / (n1 * n0), 3)


def _precision_rappel(lignes, regle):
    """(retenus, précision %, rappel %) d'une règle sur des lignes
    étiquetées [(ligne, cas 0/1)]."""
    retenus = [y for l, y in lignes if regle(l)]
    cas = sum(y for _, y in lignes)
    return (len(retenus),
            round(100 * sum(retenus) / len(retenus)) if retenus else None,
            round(100 * sum(retenus) / cas) if cas else None)


def rapport_comparaison_scores(conn, chemin_sortie):
    """Écrit comparaison_scores.csv (une ligne par cible scorée) et
    compare le modèle ACTUEL au modèle PRÉCÉDENT : pour chaque cible,
    dernier score, et dernier score calculé par une AUTRE version du
    modèle (moteur_version différent). Retourne (nb pre_sources,
    nb sources, nb lignes)."""
    decisions = _decisions(conn)
    lignes, comptes = [], {}
    for cible_type, requete in (
            ("pre_source", "SELECT id, COALESCE(titre, ''), cas_flag_reel, "
                           "NULL FROM pre_sources ORDER BY id"),
            ("source", "SELECT id, COALESCE(titre, ''), cas_flag_reel, "
                       "cas_sma FROM sources ORDER BY id")):
        historiques = historiques_scores(conn, cible_type)
        nb = 0
        for cid, titre, flag, sma in conn.execute(requete):
            h = historiques.get(cid)
            if not h:
                continue
            nb += 1
            actuel = h[-1]
            precedent = next((e for e in reversed(h[:-1]) if e[2] != actuel[2]),
                             None)
            cas = 1 if 1 in (flag, sma) else 0 if flag == 0 else None
            lignes.append({
                "type": cible_type, "id": cid, "titre": titre, "cas": cas,
                "flag": flag, "sma": sma,
                "actuel": actuel[1], "modele": actuel[2],
                "decision": decisions.get(actuel[0], ""),
                "precedent": precedent[1] if precedent else None,
                "modele_prec": precedent[2] if precedent else "",
                "decision_prec": decisions.get(precedent[0], "") if precedent else ""})
        comptes[cible_type] = nb

    entetes = ["type", "id", "titre", "cas avéré", "cas SMA",
               "score précédent", "décision précédente", "modèle précédent",
               "score actuel", "décision actuelle", "modèle actuel"]

    def txt(v):
        return "" if v is None else str(v)
    dossier = os.path.dirname(os.path.abspath(chemin_sortie))
    if dossier and not os.path.isdir(dossier):
        os.makedirs(dossier, exist_ok=True)
    with open(chemin_sortie, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(entetes)
        for lg in lignes:
            w.writerow([lg["type"], lg["id"], lg["titre"], txt(lg["flag"]),
                        txt(lg["sma"]), txt(lg["precedent"]), lg["decision_prec"],
                        lg["modele_prec"], txt(lg["actuel"]), lg["decision"],
                        lg["modele"]])

    for cible_type in ("pre_source", "source"):
        du_type = [lg for lg in lignes if lg["type"] == cible_type]
        if not du_type:
            continue
        avec_prec = [lg for lg in du_type if lg["precedent"] is not None]
        log(f"  [{cible_type}] {len(du_type)} cible(s) scorée(s), dont "
            f"{len(avec_prec)} avec un score d'un modèle précédent")
        if avec_prec:
            log("      décision précédente × actuelle :")
            croise = {}
            for lg in avec_prec:
                cle = (lg["decision_prec"] or "?", lg["decision"] or "?")
                croise[cle] = croise.get(cle, 0) + 1
            for (d1, d2), n in sorted(croise.items()):
                log(f"      {d1:<12} -> {d2:<12} : {n}")
        etiquetees = [(lg, lg["cas"]) for lg in du_type if lg["cas"] is not None]
        if not etiquetees:
            log("      (aucune cible étiquetée : pas de précision/rappel)")
            continue
        a_act = _auc([(lg["actuel"], y) for lg, y in etiquetees])
        comparables = [(lg, y) for lg, y in etiquetees if lg["precedent"] is not None]
        a_prec = _auc([(lg["precedent"], y) for lg, y in comparables])
        a_act_c = _auc([(lg["actuel"], y) for lg, y in comparables])
        log(f"      {len(etiquetees)} étiquetée(s) dont "
            f"{sum(y for _, y in etiquetees)} cas ; AUC modèle actuel {a_act}"
            + (f" ; sur les {len(comparables)} scorées par les deux modèles : "
               f"précédent {a_prec}, actuel {a_act_c}" if comparables else ""))
        fort = "promouvoir" if cible_type == "pre_source" else "confirmer"
        for nom, cle in (("actuel", "decision"), ("précédent", "decision_prec")):
            base = etiquetees if cle == "decision" else comparables
            if not base:
                continue
            for regle_nom, regle in (
                    ("hors « écarter »",
                     lambda lg, c=cle: lg[c] not in ("", "écarter")),
                    (f"« {fort} »", lambda lg, c=cle: lg[c] == fort)):
                n, p, r = _precision_rappel(base, regle)
                log(f"      {nom:<10} {regle_nom:<18} : {n} retenue(s), "
                    f"précision {p} %, rappel {r} %")
    return comptes.get("pre_source", 0), comptes.get("source", 0), len(lignes)


# ------------------------------------------------------------------
# extraction des champs de la grille
# ------------------------------------------------------------------

# --executions A,B du rapport comparaison_extractions (None = les deux
# dernières exécutions qui ont écrit des extractions)
EXECUTIONS = None
CHAMPS_MULTIPLES = ("auteur", "commune")


def _extractions_par_execution(conn, execution_id):
    """{(cible_type, cible_id, champ): {valeur: confiance}} d'une
    exécution (plusieurs valeurs pour auteurs et communes)."""
    res = {}
    for t, i, champ, valeur, conf in conn.execute(
            "SELECT cible_type, cible_id, champ, valeur, confiance "
            "FROM extractions_champs WHERE execution_id = ?",
            (execution_id,)):
        res.setdefault((t, i, champ), {})[valeur] = conf
    return res


def rapport_comparaison_extractions(conn, chemin_sortie):
    """Compare les champs extraits par deux exécutions sur les cibles
    qu'elles ont en commun (comparaison_extractions.csv : une ligne
    par champ qui change) ; console : changements par champ.
    Retourne (nb cibles communes, nb lignes de changement, nb lignes)."""
    if EXECUTIONS:
        ancienne, nouvelle = EXECUTIONS
    else:
        dernieres = [r[0] for r in conn.execute(
            "SELECT DISTINCT execution_id FROM extractions_champs "
            "WHERE execution_id IS NOT NULL ORDER BY execution_id DESC "
            "LIMIT 2")]
        if len(dernieres) < 2:
            log("  [EXTRACTIONS] il faut au moins deux exécutions avec "
                "des extractions (relance ou --extraction-seule).")
            return 0, 0, 0
        nouvelle, ancienne = dernieres
    a = _extractions_par_execution(conn, ancienne)
    b = _extractions_par_execution(conn, nouvelle)
    cibles_a = {(t, i) for t, i, _ in a}
    cibles_b = {(t, i) for t, i, _ in b}
    communes = cibles_a & cibles_b
    infos = {i: (m, d) for i, m, d in conn.execute(
        "SELECT id, moteurs, debut_utc FROM executions "
        "WHERE id IN (?, ?)", (ancienne, nouvelle))}
    for ex in (ancienne, nouvelle):
        m, d = infos.get(ex, ("?", "?"))
        log(f"  exécution {ex} ({d}) : {m}")
    log(f"  cibles extraites par les deux : {len(communes)}")
    lignes, compte = [], {}
    cles = sorted({k for k in set(a) | set(b) if (k[0], k[1]) in communes})
    for t, i, champ in cles:
        va, vb = a.get((t, i, champ), {}), b.get((t, i, champ), {})
        if champ == "niveau":
            continue
        if set(va) == set(vb):
            nature = "identique"
        elif not va:
            nature = "ajouté"
        elif not vb:
            nature = "retiré"
        else:
            nature = "modifié"
        compte.setdefault(champ, {}).setdefault(nature, 0)
        compte[champ][nature] += 1
        if nature != "identique":
            def txt(v):
                return " | ".join(f"{x} ({c})" if c else x
                                  for x, c in sorted(v.items()))
            lignes.append([t, i, champ, txt(va), txt(vb), nature])
    for champ, natures in sorted(compte.items()):
        log(f"    {champ:<22} " + ", ".join(
            f"{n} {nat}" for nat, n in sorted(natures.items())))
    dossier = os.path.dirname(os.path.abspath(chemin_sortie))
    if dossier and not os.path.isdir(dossier):
        os.makedirs(dossier, exist_ok=True)
    with open(chemin_sortie, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["type", "id", "champ", f"exécution {ancienne}",
                    f"exécution {nouvelle}", "changement"])
        w.writerows(lignes)
    return len(communes), len(lignes), len(lignes)


def rapport_corrections_manuelles(conn, chemin_sortie):
    """Valeurs automatiques des cas comparées aux valeurs actuelles
    (corrections_manuelles.csv : une ligne par champ corrigé à la
    main) ; console, par champ : valeurs automatiques écrites,
    corrigées, confirmées (cas relus : date_dernier_affinage_utc
    renseignée et valeur inchangée), et précision observée =
    confirmées / (confirmées + corrigées).
    Retourne (nb cas, nb corrections, nb lignes)."""
    champs = ("titre", "description", "date_cas", "structure_ciblee",
              "structure_ciblee_type", "type_entrave", "motif",
              "consequence", "secteur")
    vides = (None, "", "(à préciser)")
    cas = {r[0]: r for r in conn.execute(
        f"SELECT id, {', '.join(champs)}, date_dernier_affinage_utc "
        f"FROM cas")}
    stats, lignes = {}, []
    for cas_id, champ, auto, conf in conn.execute(
            "SELECT cas_id, champ, valeur, confiance FROM cas_champs_auto "
            "WHERE champ IN (" + ",".join("?" * len(champs)) + ")", champs):
        ligne = cas.get(cas_id)
        if not ligne:
            continue
        actuelle = ligne[1 + champs.index(champ)]
        relu = bool(ligne[-1])
        st = stats.setdefault(champ, {"auto": 0, "corrigé": 0, "confirmé": 0})
        if auto in vides:
            if actuelle not in vides:      # champ laissé vide, complété
                st["corrigé"] += 1
                lignes.append([cas_id, champ, auto or "", conf or "",
                               actuelle, "complété"])
            continue
        st["auto"] += 1
        if actuelle != auto and actuelle not in vides:
            st["corrigé"] += 1
            lignes.append([cas_id, champ, auto, conf or "", actuelle,
                           "corrigé"])
        elif actuelle == auto and relu:
            st["confirmé"] += 1
    log(f"  {len(cas)} cas ; par champ : valeurs automatiques écrites, "
        "corrigées / complétées à la main, confirmées (cas relus) :")
    for champ in champs:
        st = stats.get(champ)
        if not st:
            continue
        juges = st["confirmé"] + st["corrigé"]
        precision = (f"{round(100 * st['confirmé'] / juges)} %"
                     if juges else "n.d.")
        log(f"    {champ:<22} {st['auto']} écrites, {st['corrigé']} "
            f"corrigées, {st['confirmé']} confirmées ; précision "
            f"observée {precision}")
    dossier = os.path.dirname(os.path.abspath(chemin_sortie))
    if dossier and not os.path.isdir(dossier):
        os.makedirs(dossier, exist_ok=True)
    with open(chemin_sortie, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["cas_id", "champ", "valeur automatique", "confiance",
                    "valeur actuelle", "nature"])
        w.writerows(lignes)
    return len(cas), len(lignes), len(lignes)


# ------------------------------------------------------------------
# bilan de la détection
# ------------------------------------------------------------------

# options du bilan (--par, --depuis, --jusqua)
BILAN_PAR = "publication"
BILAN_DEPUIS = None
BILAN_JUSQUA = None
# (date de publication / de l'événement, date de traitement) par table :
# « publication » compte un article au jour où il a été publié (et un
# cas au jour de l'événement), ce qui reste juste quand le poller n'a
# pas tourné en continu et a rattrapé des articles plus tard ;
# « import » compte au jour où l'outil l'a traité. Une date absente ou
# illisible est remplacée par la date de traitement.
DATES_BILAN = {"pre_sources": ("date_publication_utc", "date_import_utc"),
               "sources": ("date_publication_page", "date_scraping_utc"),
               "cas": ("date_cas", "date_creation_utc")}


def _date_bilan(table, format_date="%Y-%m-%d"):
    """Expression SQL de la date retenue pour une ligne de la table."""
    publication, traitement = DATES_BILAN[table]
    if BILAN_PAR == "import":
        return f"strftime('{format_date}', {traitement})"
    return (f"COALESCE(strftime('{format_date}', {publication}), "
            f"strftime('{format_date}', {traitement}))")


def _filtre_bilan(table):
    """Clause SQL (« 1 » sans filtre) limitant à --depuis / --jusqua."""
    morceaux = []
    if BILAN_DEPUIS:
        morceaux.append(f"{_date_bilan(table)} >= '{BILAN_DEPUIS}'")
    if BILAN_JUSQUA:
        morceaux.append(f"{_date_bilan(table)} <= '{BILAN_JUSQUA}'")
    return " AND ".join(morceaux) or "1"


def _jours_sans_polling(conn):
    """Jours, entre le premier et le dernier import de la période,
    où aucune pre_source n'a été importée (poller arrêté ?)."""
    jours = {j for (j,) in conn.execute(
        "SELECT DISTINCT strftime('%Y-%m-%d', date_import_utc) FROM pre_sources "
        "WHERE date_import_utc IS NOT NULL")}
    jours.discard(None)
    if BILAN_DEPUIS:
        jours = {j for j in jours if j >= BILAN_DEPUIS}
    if BILAN_JUSQUA:
        jours = {j for j in jours if j <= BILAN_JUSQUA}
    if len(jours) < 2:
        return []
    debut = datetime.strptime(min(jours), "%Y-%m-%d").date()
    fin = datetime.strptime(max(jours), "%Y-%m-%d").date()
    manquants, jour = [], debut
    while jour <= fin:
        if jour.isoformat() not in jours:
            manquants.append(jour.isoformat())
        jour += timedelta(days=1)
    return manquants


def _plages(jours):
    """['2026-11-10', '2026-11-11', '2026-11-14'] ->
    ['2026-11-10 au 2026-11-11', '2026-11-14']."""
    plages = []
    for j in jours:
        d = datetime.strptime(j, "%Y-%m-%d").date()
        if plages and (d - plages[-1][1]).days == 1:
            plages[-1][1] = d
        else:
            plages.append([d, d])
    return [a.isoformat() if a == b else f"{a.isoformat()} au {b.isoformat()}"
            for a, b in plages]


STATUTS_PRE = ("cas probable", "à revoir", "à scraper", "écartée")
STATUTS_SRC = ("cas confirmé", "à revoir", "à scraper", "écartée")


def _bilan_cibles(conn, table, statuts, colonne_cas):
    """Statuts de détection d'une table et validations humaines par
    statut (période --depuis / --jusqua). colonne_cas : expression SQL
    « cas réel » (1/0/NULL)."""
    filtre = _filtre_bilan(table)
    total = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {filtre}").fetchone()[0]
    par = {statut or "non scorée": (n, et, cas) for statut, n, et, cas in conn.execute(
        f"SELECT statut_detection, COUNT(*), "
        f"SUM(CASE WHEN {colonne_cas} IS NOT NULL THEN 1 ELSE 0 END), "
        f"SUM(CASE WHEN {colonne_cas} = 1 THEN 1 ELSE 0 END) "
        f"FROM {table} WHERE {filtre} GROUP BY statut_detection")}
    log(f"  [{table}] {total} ligne(s)")
    for statut in statuts + ("non scorée",):
        n, etiquetees, cas = par.get(statut, (0, 0, 0))
        if not n:
            continue
        detail = ""
        if etiquetees:
            detail = (f" ; validées : {etiquetees} dont {cas} cas réel(s) "
                      f"({round(100 * cas / etiquetees)} %)")
        log(f"      {statut:<14} {n:>7}{detail}")
    a_relire = conn.execute(
        f"SELECT COUNT(*) FROM {table} WHERE statut_detection = 'à revoir' "
        f"AND {colonne_cas} IS NULL AND {filtre}").fetchone()[0]
    if a_relire:
        log(f"      -> {a_relire} « à revoir » pas encore validée(s) "
            f"(cas_flag_reel vide)")
    return par


# un article est « ancien » s'il a été importé plus de ce nombre de
# jours après sa publication (rattrapage : Google actualités renvoie
# des articles de plusieurs mois, poller arrêté puis relancé)
BILAN_ANCIEN_JOURS = 30
_ANCIEN_SQL = ("julianday(date_import_utc) - julianday(date_publication_utc) "
               f"> {BILAN_ANCIEN_JOURS}")


def _bilan_hors_perimetre(conn):
    """Cibles dont la DERNIÈRE détection v2 est hors périmètre
    (critère « hors périmètre » de scores_criteres : langue ou
    étranger), par table et par motif, avec celles qu'une personne a
    marquées cas réel : erreur du contrôle ou marquage à revoir."""
    lignes = []
    for cible_type, table, colonne_cas in (
            ("pre_source", "pre_sources", "t.cas_flag_reel"),
            ("source", "sources",
             "CASE WHEN t.cas_flag_reel = 1 OR t.cas_sma = 1 THEN 1 "
             "ELSE t.cas_flag_reel END")):
        filtre = _filtre_bilan(table)
        requete = (
            "SELECT CASE WHEN c.valeurs LIKE 'langue%' THEN 'langue' "
            "ELSE 'étranger' END, COUNT(*), "
            f"SUM(CASE WHEN {colonne_cas} = 1 THEN 1 ELSE 0 END) "
            f"FROM {table} t "
            "JOIN (SELECT cible_id, MAX(id) AS id FROM scores "
            "      WHERE cible_type = ? AND moteur_version LIKE 'score_detection%' "
            "      GROUP BY cible_id) d ON d.cible_id = t.id "
            "JOIN scores_criteres c ON c.score_id = d.id "
            "     AND c.critere = 'hors périmètre' "
            # colonnes de date propres à la cible (pas d'homonyme dans
            # scores / scores_criteres) : filtre utilisable tel quel
            f"WHERE {filtre} "
            "GROUP BY 1")
        for motif, n, reels in conn.execute(requete, (cible_type,)):
            lignes.append((table, motif, n, reels or 0))
    if not lignes:
        return
    log("[HORS PÉRIMÈTRE] cibles écartées (autre langue, cas à l'étranger) :")
    for table, motif, n, reels in lignes:
        log(f"      {table} {motif:<9} {n:>7}"
            + (f" ; dont {reels} marquée(s) cas réel -> à vérifier" if reels else ""))


def rapport_bilan(conn, chemin_sortie):
    """Bilan de la détection : statuts des pre_sources et des sources
    (avec les validations humaines par statut, donc la part de vrais
    cas dans chaque tranche), cas identifiés (table cas : statut,
    origine, niveau), et bilan.csv : une ligne par semaine (articles
    reçus, cas probables, à revoir, sources scrapées, cas confirmés,
    cas créés). Retourne (nb pre_sources, nb cas, nb semaines)."""
    bornes = conn.execute(
        f"SELECT MIN({_date_bilan('pre_sources')}), MAX({_date_bilan('pre_sources')}) "
        f"FROM pre_sources WHERE {_filtre_bilan('pre_sources')}").fetchone()
    filtre_txt = " ".join(x for x in (
        f"depuis {BILAN_DEPUIS}" if BILAN_DEPUIS else "",
        f"jusqu'au {BILAN_JUSQUA}" if BILAN_JUSQUA else "") if x)
    log(f"[PÉRIODE] du {bornes[0] or '?'} au {bornes[1] or '?'} — articles "
        "comptés à leur date de "
        + ("publication (cas : date de l'événement)" if BILAN_PAR == "publication"
           else "traitement (import, scraping, création du cas)")
        + (f" ; filtre : {filtre_txt}" if filtre_txt else ""))
    manquants = _jours_sans_polling(conn)
    if manquants:
        plages = _plages(manquants)
        log(f"      jours sans aucun article importé (poller arrêté ?) : "
            f"{len(manquants)} — " + ", ".join(plages[:8])
            + (f" … (+{len(plages) - 8})" if len(plages) > 8 else ""))
    log("[DÉTECTION] statut de la dernière détection (score v2) :")
    _bilan_cibles(conn, "pre_sources", STATUTS_PRE, "cas_flag_reel")
    _bilan_cibles(conn, "sources", STATUTS_SRC,
                  "CASE WHEN cas_flag_reel = 1 OR cas_sma = 1 THEN 1 "
                  "ELSE cas_flag_reel END")
    _bilan_hors_perimetre(conn)
    filtre_pre = _filtre_bilan("pre_sources")
    total_p, anciens = conn.execute(
        f"SELECT COUNT(*), SUM(CASE WHEN {_ANCIEN_SQL} THEN 1 ELSE 0 END) "
        f"FROM pre_sources WHERE {filtre_pre}").fetchone()
    if anciens:
        log(f"[ANCIENNETÉ] {anciens} pre_source(s) sur {total_p} "
            f"({round(100 * anciens / total_p)} %) importée(s) plus de "
            f"{BILAN_ANCIEN_JOURS} jours après leur publication (rattrapage) ; "
            + ("comptées à leur date de publication, elles ne gonflent pas "
               "les dernières semaines" if BILAN_PAR == "publication" else
               "comptées à leur date d'import, elles gonflent la semaine "
               "où elles ont été reçues (colonne « pre_sources anciennes »)"))
    filtre_cas = _filtre_bilan("cas")
    nb_cas = conn.execute(f"SELECT COUNT(*) FROM cas WHERE {filtre_cas}").fetchone()[0]
    log(f"[CAS] {nb_cas} cas identifié(s) dans la table cas")
    for colonne in ("statut", "origine", "niveau_donnees"):
        repartition = conn.execute(
            f"SELECT COALESCE({colonne}, '?'), COUNT(*) FROM cas "
            f"WHERE {filtre_cas} "
            f"GROUP BY {colonne} ORDER BY COUNT(*) DESC").fetchall()
        if repartition:
            log(f"      par {colonne} : " + ", ".join(
                f"{v} {n}" for v, n in repartition))
    # médias qui bloquent le scraping (fournisseur_source.blocage_anti_bot)
    bloques = conn.execute(
        "SELECT f.nom, f.blocage_anti_bot, "
        "(SELECT COUNT(*) FROM pre_sources p WHERE p.media_id = f.id "
        " AND p.source_id IS NULL "
        " AND COALESCE(p.statut_detection, '') != 'écartée') "
        "FROM fournisseur_source f WHERE COALESCE(f.blocage_anti_bot, '') != '' "
        "ORDER BY f.nom").fetchall()
    if bloques:
        log(f"[MÉDIAS BLOQUÉS] {len(bloques)} média(s) (articles traités sur "
            "le seul résumé du flux) :")
        for nom, blocage, en_attente in bloques:
            log(f"      {nom} : {blocage} ; {en_attente} page(s) non scrapée(s)")
    articles = conn.execute(
        "SELECT COUNT(DISTINCT COALESCE('p' || pre_source_id, 's' || source_id)) "
        f"FROM cas_sources WHERE cas_id IN (SELECT id FROM cas WHERE {filtre_cas})"
    ).fetchone()[0]
    log(f"      articles rattachés à un cas : {articles}")

    # ---- par période : une ligne par jour (bilan_jours.csv) et par
    # semaine (bilan.csv), sur TOUT l'historique de la base (ou la
    # période --depuis / --jusqua). Chaque ligne est comptée à sa date
    # retenue (--par, voir DATES_BILAN) avec son statut ACTUEL.
    colonnes = (["pre_sources reçues"]
                + [f"pre_sources {st}" for st in STATUTS_PRE]
                + ["pre_sources non scorées",
                   f"pre_sources anciennes (> {BILAN_ANCIEN_JOURS} j)",
                   "sources scrapées"]
                + [f"sources {st}" for st in STATUTS_SRC if st != "à scraper"]
                + ["sources non scorées", "cas créés"]
                + [f"cas {st}" for st in ("à valider", "validé", "rejeté")])
    nb_periodes = 0
    for format_date, suffixe in (("%Y-S%W", ""), ("%Y-%m-%d", "_jours")):
        periodes = {}

        def ajouter(requete, prefixe):
            for periode, statut, n in conn.execute(requete):
                if not periode:
                    continue
                ligne = periodes.setdefault(periode, {})
                cle_totale = {"pre_sources": "pre_sources reçues",
                              "sources": "sources scrapées",
                              "cas": "cas créés"}[prefixe]
                ligne[cle_totale] = ligne.get(cle_totale, 0) + n
                nom = f"{prefixe} {statut or 'non scorées'}"
                ligne[nom] = ligne.get(nom, 0) + n
        for periode, n in conn.execute(
                f"SELECT {_date_bilan('pre_sources', format_date)}, COUNT(*) "
                f"FROM pre_sources WHERE {_filtre_bilan('pre_sources')} "
                f"AND {_ANCIEN_SQL} GROUP BY 1"):
            if periode:
                periodes.setdefault(periode, {})[
                    f"pre_sources anciennes (> {BILAN_ANCIEN_JOURS} j)"] = n
        for table, colonne_statut in (("pre_sources", "statut_detection"),
                                      ("sources", "statut_detection"),
                                      ("cas", "statut")):
            ajouter(f"SELECT {_date_bilan(table, format_date)}, {colonne_statut}, "
                    f"COUNT(*) FROM {table} WHERE {_filtre_bilan(table)} "
                    f"GROUP BY 1, 2", table)
        chemin = chemin_sortie if not suffixe else (
            os.path.splitext(chemin_sortie)[0] + suffixe + ".csv")
        dossier = os.path.dirname(os.path.abspath(chemin))
        if dossier and not os.path.isdir(dossier):
            os.makedirs(dossier, exist_ok=True)
        with open(chemin, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow([("semaine" if not suffixe else "jour")
                        + (" (publication)" if BILAN_PAR == "publication"
                           else " (traitement)")] + colonnes)
            for periode in sorted(periodes):
                w.writerow([periode] + [periodes[periode].get(c, 0)
                                        for c in colonnes])
        if not suffixe:
            nb_periodes = len(periodes)
            if periodes:
                log(f"[SEMAINES] {len(periodes)} semaine(s) dans les fichiers ; "
                    "les 4 dernières ci-dessous (détail par semaine dans "
                    f"{os.path.basename(chemin)}, par jour dans "
                    f"{os.path.basename(chemin)[:-4]}_jours.csv)")
                for periode in sorted(periodes)[-4:]:
                    p_ = periodes[periode]
                    log(f"      {periode} : {p_.get('pre_sources reçues', 0)} "
                        f"pre_source(s) dont {p_.get('pre_sources cas probable', 0)} "
                        f"cas probable(s) et {p_.get('pre_sources à revoir', 0)} "
                        f"à revoir ; {p_.get('sources scrapées', 0)} source(s) "
                        f"dont {p_.get('sources cas confirmé', 0)} cas confirmé(s) ; "
                        f"{p_.get('cas créés', 0)} cas créé(s)")
    _bilan_nouveaux_medias(conn, chemin_sortie)
    total_pre = conn.execute("SELECT COUNT(*) FROM pre_sources").fetchone()[0]
    return total_pre, nb_cas, nb_periodes


# médias créés automatiquement pour un site trouvé via Google actualités
# (poller : media_pour_url) et pas encore revus : nom encore égal
# au domaine, catégorie « Autre ». Un média renommé sort de la liste.
REQUETE_NOUVEAUX_MEDIAS = """
SELECT m.id, m.nom, m.domaine_principal, m.date_maj_utc,
       (SELECT COUNT(*) FROM pre_sources p WHERE p.media_id = m.id),
       (SELECT COUNT(*) FROM pre_sources p WHERE p.media_id = m.id
          AND p.statut_detection IN ('cas probable', 'à revoir', 'à scraper')),
       (SELECT COUNT(*) FROM sources s WHERE s.media_id = m.id),
       (SELECT COUNT(*) FROM journal_scrapings j WHERE j.media_id = m.id
          AND j.statut = 'échec'),
       (SELECT COUNT(DISTINCT cs.cas_id) FROM cas_sources cs
          LEFT JOIN pre_sources p ON p.id = cs.pre_source_id
          LEFT JOIN sources s ON s.id = cs.source_id
          WHERE COALESCE(s.media_id, p.media_id) = m.id),
       COALESCE(m.blocage_anti_bot, '')
FROM fournisseur_source m
WHERE m.categorie = 'Autre' AND m.nom = m.domaine_principal
ORDER BY 9 DESC, 6 DESC, 5 DESC, m.nom
"""
ENTETE_NOUVEAUX_MEDIAS = [
    "media_id", "nom", "domaine", "créé le", "articles", "articles retenus",
    "pages scrapées", "échecs de scraping", "cas", "blocage"]


def _bilan_nouveaux_medias(conn, chemin_bilan):
    """Médias créés automatiquement et pas encore revus, avec le
    nombre d'articles, d'articles retenus (cas probable, à revoir, à
    scraper), de pages scrapées, d'échecs et de cas : synthèse dans la
    console (les 15 premiers) et fichier <bilan>_nouveaux_medias.csv.
    À revoir en priorité : ceux qui ont des cas ou beaucoup d'articles
    retenus (nom, catégorie, paywall, flux RSS propre, média étranger :
    voir README)."""
    lignes = conn.execute(REQUETE_NOUVEAUX_MEDIAS).fetchall()
    chemin = chemin_bilan[:-4] + "_nouveaux_medias.csv"
    with open(chemin, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(ENTETE_NOUVEAUX_MEDIAS)
        w.writerows(lignes)
    if not lignes:
        log("[NOUVEAUX MÉDIAS] aucun média créé automatiquement en attente de revue")
        return
    avec_cas = sum(1 for lg in lignes if lg[8])
    log(f"[NOUVEAUX MÉDIAS] {len(lignes)} média(s) créé(s) automatiquement "
        f"(sites trouvés via Google actualités) à revoir, dont {avec_cas} avec "
        f"des cas ; détail dans {os.path.basename(chemin)}")
    for lg in lignes[:15]:
        log(f"      {lg[1]:<32} {lg[4]:>5} article(s), {lg[5]:>4} retenu(s), "
            f"{lg[8]:>3} cas, {lg[7]:>3} échec(s) de scraping"
            + (f" ; {lg[9]}" if lg[9] else ""))
    if len(lignes) > 15:
        log(f"      ... {len(lignes) - 15} autre(s) dans le fichier")


# ------------------------------------------------------------------
# Rapport « revue_cas » : cas identifiés sur une période
# récente croisés avec la vérité humaine
# ------------------------------------------------------------------
# période par défaut quand --depuis n'est pas donné (2-3 semaines)
REVUE_JOURS = 21
ENTETE_REVUE = [
    "catégorie", "raison", "validation", "cas_id", "cas_statut",
    "cas_origine", "cas_titre", "pre_source_id", "source_id", "média",
    "titre", "url", "date_publication", "date_traitement",
    "score_pre_source", "statut_pre_source", "score_source",
    "statut_source", "hors_périmètre", "ancienneté", "type de flux",
    "niveau", "parcours", "critères pour (score)", "critères contre (score)",
    "fournisseur du flux"]

# définitions écrites à côté du rapport (<rapport>_definitions.csv)
DEFINITIONS_REVUE = [
    ("Période", "Articles TRAITÉS par l'outil pendant la période (importés depuis "
     "un flux, ou scrapés pour une page sans résumé), même publiés avant."),
    ("Validation humaine", "1 = vrai cas, 0 = pas un cas, vide = non tranché. Lue dans "
     "cas_flag_reel (résumé ou page), cas_sma (page), et le statut du cas relié "
     "(« validé » = vrai cas, « rejeté » = pas un cas). Un « vrai cas » l'emporte."),
    ("identifié", "L'outil a repéré un cas : brouillon de cas créé, ou statut "
     "« cas probable » (résumé) / « cas confirmé » (page)."),
    ("identifié, avéré", "Repéré par l'outil ET validé vrai cas : bonne détection."),
    ("identifié, NON avéré (faux positif)", "Repéré par l'outil mais validé « pas un "
     "cas » : fausse alerte. Voir « critères pour » : ce qui a fait monter le score."),
    ("identifié, à valider", "Repéré par l'outil, pas encore tranché par une personne."),
    ("avéré MANQUÉ", "Validé vrai cas mais NON repéré par l'outil. Voir « raison » "
     "(écarté sur le résumé, page écartée ou à revoir, hors périmètre, page pas encore "
     "scrapée) et « critères contre » : ce qui a fait baisser le score."),
    ("non-cas validés, bien écartés", "Validés « pas un cas » et non repérés : bonne "
     "décision (comptés dans la console, pas dans le fichier)."),
    ("cas saisi à la main", "Cas créé à la main (cas.origine = manuel) pendant la "
     "période : article retrouvé en base (par son URL nettoyée) et détecté ou manqué, "
     "ou absent de la base (non collecté)."),
    ("précision", "Parmi les cas repérés ET tranchés : part de vrais cas "
     "(avérés / (avérés + faux positifs))."),
    ("rappel", "Parmi les vrais cas validés : part repérée par l'outil "
     "(identifiés / (identifiés + manqués))."),
    ("ancienneté", "« ancien » : publié plus de 30 jours avant d'être traité "
     "(rattrapage, Google actualités) ; « récent » sinon."),
    ("niveau", "Identifiés : « page » si la page a confirmé le cas, « résumé » sinon. "
     "Manqués : niveau où le cas a été perdu (« page » si la page a été notée)."),
    ("type de flux", "RSS, sitemap, Google actualités (recherche news.google.com), "
     "URL saisie (page sans résumé : touche u, --urls). « Seul par ce type » : vrai "
     "cas qu'aucun autre type de flux n'a apporté (toute la base, URL nettoyée)."),
    ("fournisseur du flux", "Média (ou agrégateur) propriétaire du flux qui a "
     "apporté l'article : « Google » pour une recherche Google actualités, le média "
     "lui-même pour son flux RSS ou son sitemap. La colonne « média » donne le média "
     "qui a publié l'article."),
    ("parcours", "Étapes suivies par l'article, dans l'ordre : « résumé » (titre "
     "et résumé du flux, pre_source) avec son statut, puis « page » (article "
     "scrapé, source) avec le sien si la page a été lue. Ex. « résumé : cas "
     "probable -> page : à revoir », « résumé seul : écartée (jamais scrapé) », "
     "« page seule (URL saisie) : cas confirmé »."),
    ("critères pour / contre", "Dernier score de détection de la page (ou du résumé "
     "sans page) : les 3 critères qui ont le plus fait MONTER le score, et les 3 qui "
     "l'ont le plus fait BAISSER, avec leur contribution (mot:… = mot du lexique "
     "trouvé dans le texte)."),
]
GROUPES_AGE = ("récent", "ancien", "date inconnue")
# type de flux d'un article : Google actualités (recherche
# news.google.com), sitemap, RSS ; « URL saisie » pour une page sans
# pre_source (touche u, --urls, import)
TYPES_FLUX = ("RSS", "sitemap", "Google actualités", "URL saisie")
SQL_TYPE_FLUX = ("CASE WHEN f.url LIKE '%news.google.%' THEN 'Google actualités' "
                 "WHEN f.type = 'sitemap' THEN 'sitemap' ELSE 'RSS' END")
# niveau de détection : « page » (source scrapée), « résumé »
# (pre_source seule : titre et résumé du flux)
NIVEAUX = (("résumé", " RÉSUMÉ"), ("page", " PAGE"))


def _anciennete(date_publication, date_traitement):
    """« ancien » si l'article a été traité plus de BILAN_ANCIEN_JOURS
    jours après sa publication (rattrapage Google actualités...),
    « récent » sinon, « date inconnue » sans date de publication."""
    try:
        pub = datetime.strptime((date_publication or "")[:10], "%Y-%m-%d")
        trait = datetime.strptime((date_traitement or "")[:10], "%Y-%m-%d")
    except ValueError:
        return "date inconnue"
    return "ancien" if (trait - pub).days > BILAN_ANCIEN_JOURS else "récent"


def _synthese_revue(compte, libelle):
    """Lignes [CAS IDENTIFIÉS] / [CAS AVÉRÉS] d'un ensemble d'articles
    (compte : {catégorie: nombre})."""
    identifies = sum(n for c, n in compte.items() if c.startswith("identifié"))
    averes_ok = compte.get("identifié, avéré", 0)
    faux = compte.get("identifié, NON avéré (faux positif)", 0)
    nb_manques = compte.get("avéré MANQUÉ", 0)
    log(f"[CAS IDENTIFIÉS{libelle}] {identifies} : {averes_ok} avéré(s), {faux} non "
        f"avéré(s), {compte.get('identifié, à valider', 0)} à valider"
        + (f" ; précision sur les validés {round(100 * averes_ok / (averes_ok + faux))} %"
           if averes_ok + faux else ""))
    total_averes = averes_ok + nb_manques
    log(f"[CAS AVÉRÉS{libelle}] {total_averes} article(s) validé(s) cas réel : "
        f"{averes_ok} identifié(s), {nb_manques} manqué(s)"
        + (f" ; rappel {round(100 * averes_ok / total_averes)} %" if total_averes else "")
        + f" ; {compte.get('non-cas validés, bien écartés', 0)} non-cas validé(s) "
          "bien écarté(s)")


def _hors_perimetre_par_cible(conn, cible_type):
    """{id: raison} des cibles dont la DERNIÈRE détection v2 est hors
    périmètre (critère « hors périmètre » de scores_criteres)."""
    return dict(conn.execute(
        "SELECT d.cible_id, c.valeurs FROM "
        "(SELECT cible_id, MAX(id) AS id FROM scores WHERE cible_type = ? "
        f" AND moteur_version LIKE '{PREFIXE_V2}%' GROUP BY cible_id) d "
        "JOIN scores_criteres c ON c.score_id = d.id "
        "AND c.critere = 'hors périmètre'", (cible_type,)))


def _cas_par_cible(conn):
    """({pre_source_id: cas}, {source_id: cas}) ; cas = dict (id,
    statut, origine, titre). Un article relié à plusieurs cas garde le
    plus récent."""
    par_pre, par_src = {}, {}
    for cas_id, statut, origine, titre, pre_id, src_id in conn.execute(
            "SELECT c.id, c.statut, c.origine, c.titre, cs.pre_source_id, "
            "cs.source_id FROM cas c JOIN cas_sources cs ON cs.cas_id = c.id "
            "ORDER BY c.id"):
        cas = {"id": cas_id, "statut": statut, "origine": origine, "titre": titre}
        if pre_id is not None:
            par_pre[pre_id] = cas
        if src_id is not None:
            par_src[src_id] = cas
    return par_pre, par_src


def _validation(flags, cas):
    """Vérité humaine d'un article : 1 (cas avéré), 0 (pas un cas) ou
    None (non tranché). Sources : cas_flag_reel (pre_source, source),
    cas_sma (source), et statut du cas relié (« validé » = avéré,
    « rejeté » = pas un cas). Un 1 l'emporte sur un 0."""
    valeurs = [f for f in flags if f is not None]
    if cas and cas["statut"] == "validé":
        valeurs.append(1)
    elif cas and cas["statut"] == "rejeté":
        valeurs.append(0)
    if 1 in valeurs:
        return 1
    return 0 if valeurs else None


def _raison_manque(art, hors):
    """Pourquoi un article n'a pas donné de cas automatique."""
    if hors:
        return "hors périmètre : " + hors
    statut_src, statut_pre = art["statut_source"], art["statut_pre_source"]
    if art["source_id"] is not None and statut_src:
        if statut_src == "à revoir":
            return f"page à revoir (score {art['score_source']}, tranche moyenne)"
        return f"page écartée (score {art['score_source']})"
    if statut_pre == "écartée":
        return f"écartée sur le résumé (score {art['score_pre_source']}), jamais scrapée"
    if statut_pre in ("à revoir", "à scraper"):
        return (f"résumé {statut_pre} (score {art['score_pre_source']}), "
                "page pas encore scrapée")
    return "pas encore scoré"


def _types_flux_par_url(conn):
    """{URL nettoyée: types de flux qui ont apporté cet article} sur
    toute la base : un article trouvé par un seul type de flux mesure
    l'apport propre de ce type (ex. Google actualités)."""
    types = {}
    for url_norm, type_flux in conn.execute(
            "SELECT p.url_norm, " + SQL_TYPE_FLUX + " FROM pre_sources p "
            "JOIN flux f ON f.id = p.flux_id WHERE p.url_norm IS NOT NULL"):
        types.setdefault(url_norm, set()).add(type_flux)
    return types


def _criteres_derniers_scores(conn, cible_type):
    """{cible_id: [(critère, contribution)]} du DERNIER score de
    détection de chaque cible (lignes de scores_criteres hors
    « décision » et « hors périmètre »)."""
    criteres = {}
    for cible_id, critere, valeur in conn.execute(
            "SELECT d.cible_id, c.critere, c.valeurs FROM "
            "(SELECT cible_id, MAX(id) AS id FROM scores WHERE cible_type = ? "
            f" AND moteur_version LIKE '{PREFIXE_V2}%' GROUP BY cible_id) d "
            "JOIN scores_criteres c ON c.score_id = d.id "
            "AND c.critere NOT IN ('décision', 'hors périmètre')", (cible_type,)):
        try:
            criteres.setdefault(cible_id, []).append((critere, float(valeur)))
        except (TypeError, ValueError):
            continue
    return criteres


def _pour_contre(criteres, nb=3):
    """(critères qui ont fait monter le score, ceux qui l'ont fait
    baisser), les nb plus forts, en texte « mot:annul +1.20 »."""
    pour = sorted((c for c in criteres if c[1] > 0), key=lambda c: -c[1])[:nb]
    contre = sorted((c for c in criteres if c[1] < 0), key=lambda c: c[1])[:nb]
    def texte(liste):
        return " ; ".join(f"{n} {v:+.2f}" for n, v in liste)
    return texte(pour), texte(contre)


def _parcours(art):
    """Étapes suivies par un article : résumé du flux (pre_source) puis,
    s'il a été scrapé, page (source), chacune avec son statut."""
    statut_pre = art["statut_pre_source"] or "pas encore scoré"
    statut_src = art["statut_source"] or "pas encore scorée"
    if art["pre_source_id"] is None:
        return f"page seule (URL saisie) : {statut_src}"
    if art["source_id"] is None:
        suite = {"écartée": " (jamais scrapé)", "cas probable": " (page pas encore lue)",
                 "à scraper": " (page pas encore lue)", "à revoir": " (page pas encore lue)"}
        return f"résumé seul : {statut_pre}{suite.get(statut_pre, '')}"
    return f"résumé : {statut_pre} -> page : {statut_src}"


def _niveau(art, identifie):
    """Niveau de détection d'un article identifié (« page » si sa page
    a confirmé le cas, sinon « résumé »), ou niveau où un cas avéré a
    été perdu (« page » si la page a été scrapée et notée, sinon
    « résumé »)."""
    if identifie:
        return "page" if art["statut_source"] == "cas confirmé" else "résumé"
    return "page" if art["source_id"] is not None and art["statut_source"] else "résumé"


def _articles_periode(conn, debut, fin):
    """Articles traités sur la période : une pre_source (avec la source
    produite par son scraping) ou une source sans pre_source (URL
    saisie, import). Dates de traitement : import de la pre_source,
    scraping de la source seule."""
    requete = (
        "SELECT p.id, s.id, COALESCE(NULLIF(s.titre, ''), p.titre), "
        "COALESCE(s.url, p.url_page), m.nom, "
        "COALESCE(p.date_publication_utc, s.date_publication_page), "
        "p.date_import_utc, p.score_detection, p.statut_detection, "
        "s.score_detection, s.statut_detection, p.cas_flag_reel, "
        "s.cas_flag_reel, s.cas_sma, " + SQL_TYPE_FLUX + ", "
        "COALESCE(p.url_norm, s.url_norm), fm.nom "
        "FROM pre_sources p LEFT JOIN sources s ON s.id = p.source_id "
        "LEFT JOIN fournisseur_source m ON m.id = p.media_id "
        "LEFT JOIN flux f ON f.id = p.flux_id "
        "LEFT JOIN fournisseur_source fm ON fm.id = f.media_id "
        "WHERE date(p.date_import_utc) BETWEEN ? AND ? "
        "UNION ALL "
        "SELECT NULL, s.id, s.titre, s.url, m.nom, s.date_publication_page, "
        "s.date_scraping_utc, NULL, NULL, s.score_detection, "
        "s.statut_detection, NULL, s.cas_flag_reel, s.cas_sma, 'URL saisie', "
        "s.url_norm, '(URL saisie)' "
        "FROM sources s LEFT JOIN fournisseur_source m ON m.id = s.media_id "
        "WHERE s.id NOT IN (SELECT source_id FROM pre_sources "
        "                   WHERE source_id IS NOT NULL) "
        "AND date(s.date_scraping_utc) BETWEEN ? AND ?")
    cles = ("pre_source_id", "source_id", "titre", "url", "média",
            "date_publication", "date_traitement", "score_pre_source",
            "statut_pre_source", "score_source", "statut_source",
            "flag_pre", "flag_src", "sma", "type_flux", "url_norm", "fournisseur_flux")
    return [dict(zip(cles, ligne))
            for ligne in conn.execute(requete, (debut, fin, debut, fin))]


def rapport_revue_cas(conn, chemin_sortie):
    """Revue des cas sur une période récente (défaut : les REVUE_JOURS
    derniers jours ; --depuis / --jusqua), articles pris à leur date
    de TRAITEMENT (identifiés par l'outil pendant la période, même
    publiés avant) :

    - cas identifiés (cas créé automatiquement, ou statut « cas
      probable » / « cas confirmé ») croisés avec la validation
      humaine : avérés, non avérés (faux positifs), à valider ;
    - cas avérés MANQUÉS (validés par une personne mais sans cas
      automatique), avec la raison : écartés par le score, hors
      périmètre, tranche moyenne, page pas encore scrapée ;
    - cas saisis à la main (cas.origine = « manuel ») créés pendant la
      période ou dont l'événement s'y situe : article trouvé dans la
      base ou non (couverture du polling), et ce que l'outil en a dit.

    Validation humaine d'un article : cas_flag_reel (pre_source ou
    source), cas_sma (source), statut du cas relié (validé / rejeté).
    revue_cas.csv : une ligne par article identifié ou validé et par
    cas saisi à la main. Retourne (nb articles, nb cas manuels,
    nb lignes)."""
    fin = BILAN_JUSQUA or datetime.now().strftime("%Y-%m-%d")
    debut = BILAN_DEPUIS or (datetime.strptime(fin, "%Y-%m-%d")
                             - timedelta(days=REVUE_JOURS - 1)).strftime("%Y-%m-%d")
    log(f"[PÉRIODE] du {debut} au {fin} (articles traités par l'outil "
        "pendant la période, même publiés avant)")
    cas_pre, cas_src = _cas_par_cible(conn)
    hors_pre = _hors_perimetre_par_cible(conn, "pre_source")
    hors_src = _hors_perimetre_par_cible(conn, "source")
    articles = _articles_periode(conn, debut, fin)
    lignes, compte = [], {}
    # mêmes comptes par ancienneté de l'article
    par_age = {g: {} for g in GROUPES_AGE}
    nb_par_age = {g: 0 for g in GROUPES_AGE}
    # mêmes comptes par niveau de détection et par type de flux
    par_niveau = {n: {} for n, _ in NIVEAUX}
    par_type = {t: {} for t in TYPES_FLUX}
    nb_par_type = {t: 0 for t in TYPES_FLUX}
    hors_par_type = {t: 0 for t in TYPES_FLUX}
    seul_par_type = {t: 0 for t in TYPES_FLUX}   # cas avérés vus par ce seul type
    # par fournisseur du flux : [articles, hors périmètre, identifiés,
    # avérés identifiés, faux positifs, avérés manqués, type de flux]
    par_fournisseur = {}
    types_par_url = _types_flux_par_url(conn)
    crit_pre = _criteres_derniers_scores(conn, "pre_source")
    crit_src = _criteres_derniers_scores(conn, "source")
    # critères les plus fréquents parmi les faux positifs (pour) et les
    # manqués (contre) : causes récurrentes
    causes = {"faux positif": {}, "manqué": {}}
    manques = []
    for art in articles:
        age = _anciennete(art["date_publication"], art["date_traitement"])
        nb_par_age[age] += 1
        type_flux = art["type_flux"]
        nb_par_type[type_flux] += 1
        cas = (cas_src.get(art["source_id"]) or cas_pre.get(art["pre_source_id"]))
        auto = cas if cas and cas["origine"] != "manuel" else None
        identifie = bool(auto) or art["statut_pre_source"] == "cas probable" \
            or art["statut_source"] == "cas confirmé"
        valide = _validation((art["flag_pre"], art["flag_src"], art["sma"]), cas)
        hors = hors_src.get(art["source_id"]) or hors_pre.get(art["pre_source_id"])
        if hors:
            hors_par_type[type_flux] += 1
        if valide == 1 and types_par_url.get(art["url_norm"], {type_flux}) == {type_flux}:
            seul_par_type[type_flux] += 1
        niveau = _niveau(art, identifie)
        fournisseur = art["fournisseur_flux"] or "(inconnu)"
        # un même média peut avoir un flux RSS et un sitemap : clé
        # (fournisseur, type de flux)
        stats = par_fournisseur.setdefault((fournisseur, type_flux),
                                           [0, 0, 0, 0, 0, 0, type_flux])
        stats[0] += 1
        stats[1] += 1 if hors else 0
        if identifie:
            stats[2] += 1
            stats[3] += 1 if valide == 1 else 0
            stats[4] += 1 if valide == 0 else 0
        elif valide == 1:
            stats[5] += 1
        if art["source_id"] is not None and crit_src.get(art["source_id"]):
            criteres = crit_src[art["source_id"]]
        else:
            criteres = crit_pre.get(art["pre_source_id"], [])
        pour, contre = _pour_contre(criteres)
        raison = ""
        if identifie:
            categorie = {1: "identifié, avéré", 0: "identifié, NON avéré (faux positif)",
                         None: "identifié, à valider"}[valide]
        elif valide == 1:
            categorie = "avéré MANQUÉ"
            raison = _raison_manque(art, hors)
            manques.append((art, raison))
        else:
            if valide == 0:
                for c in (compte, par_age[age], par_niveau[niveau], par_type[type_flux]):
                    c["non-cas validés, bien écartés"] = (
                        c.get("non-cas validés, bien écartés", 0) + 1)
            continue
        for c in (compte, par_age[age], par_niveau[niveau], par_type[type_flux]):
            c[categorie] = c.get(categorie, 0) + 1
        if categorie.endswith("(faux positif)"):
            for nom, _ in sorted((c for c in criteres if c[1] > 0),
                                 key=lambda c: -c[1])[:3]:
                causes["faux positif"][nom] = causes["faux positif"].get(nom, 0) + 1
        elif categorie == "avéré MANQUÉ" and not hors:
            for nom, _ in sorted((c for c in criteres if c[1] < 0),
                                 key=lambda c: c[1])[:3]:
                causes["manqué"][nom] = causes["manqué"].get(nom, 0) + 1
        lignes.append([
            categorie, raison,
            {1: "avéré", 0: "non avéré", None: "non tranché"}[valide],
            cas["id"] if cas else "", cas["statut"] if cas else "",
            cas["origine"] if cas else "", cas["titre"] if cas else "",
            art["pre_source_id"] or "", art["source_id"] or "",
            art["média"] or "", art["titre"] or "", art["url"] or "",
            art["date_publication"] or "", art["date_traitement"] or "",
            "" if art["score_pre_source"] is None else art["score_pre_source"],
            art["statut_pre_source"] or "",
            "" if art["score_source"] is None else art["score_source"],
            art["statut_source"] or "", hors or "", age, type_flux, niveau,
            _parcours(art), pour, contre, fournisseur])

    # ---- synthèse des articles de la période ----
    log(f"[ARTICLES] {len(articles)} article(s) traité(s) sur la période : "
        f"{nb_par_age['récent']} récent(s), {nb_par_age['ancien']} ancien(s) "
        f"(publiés plus de {BILAN_ANCIEN_JOURS} jours avant d'être traités)"
        + (f", {nb_par_age['date inconnue']} sans date de publication"
           if nb_par_age["date inconnue"] else ""))
    _synthese_revue(compte, "")
    # récents (l'actualité de la période) et anciens (rattrapage)
    for groupe, libelle in (("récent", " RÉCENTS"), ("ancien", " ANCIENS")):
        if nb_par_age[groupe]:
            _synthese_revue(par_age[groupe], libelle)
    # niveau de détection : résumé du flux seul, ou page confirmée
    log("[PAR NIVEAU] identifiés : niveau atteint (page si la page a "
        "confirmé le cas) ; manqués : niveau où le cas a été perdu")
    for niveau, libelle in NIVEAUX:
        if par_niveau[niveau]:
            _synthese_revue(par_niveau[niveau], libelle)
    # type de flux : apport et qualité de chaque type
    log("[PAR TYPE DE FLUX] « seul » = cas avéré que les autres types de "
        "flux n'ont pas apporté (sur toute la base)")
    for type_flux in TYPES_FLUX:
        if not nb_par_type[type_flux]:
            continue
        nb = nb_par_type[type_flux]
        log(f"[{type_flux.upper()}] {nb} article(s), dont {hors_par_type[type_flux]} "
            f"hors périmètre ({round(100 * hors_par_type[type_flux] / nb)} %) ; "
            f"{seul_par_type[type_flux]} cas avéré(s) trouvé(s) seulement par ce "
            "type de flux")
        _synthese_revue(par_type[type_flux], f" {type_flux.upper()}")
    # fournisseur du flux : qualité de chaque flux (Google, chaque média)
    log("[PAR FOURNISSEUR DE FLUX] articles ; hors périmètre ; identifiés "
        "(avérés / faux positifs) ; avérés manqués — 20 plus gros, détail "
        "dans le fichier")
    for (fournisseur, _), st in sorted(par_fournisseur.items(),
                                       key=lambda x: (-x[1][0], x[0]))[:20]:
        log(f"      {fournisseur} ({st[6]}) : {st[0]} ; {st[1]} hors périmètre ; "
            f"{st[2]} identifié(s) ({st[3]} avéré(s) / {st[4]} faux positif(s)) ; "
            f"{st[5]} manqué(s)")
    if manques:
        par_motif = {}
        for _, raison in manques:
            motif = raison.split(" (")[0].split(" :")[0]
            par_motif[motif] = par_motif.get(motif, 0) + 1
        log("[MANQUÉS] " + ", ".join(f"{n} {m}" for m, n in
                                     sorted(par_motif.items(), key=lambda x: (-x[1], x[0]))))
        for art, raison in manques[:30]:
            cible = (f"source {art['source_id']}" if art["source_id"] is not None
                     else f"pre_source {art['pre_source_id']}")
            log(f"      {cible} « {(art['titre'] or '')[:70]} » : {raison}")
        if len(manques) > 30:
            log(f"      ... {len(manques) - 30} autre(s) dans le fichier")
    # causes récurrentes, d'après les critères du score
    for cle, texte in (("faux positif", "[CAUSES FAUX POSITIFS] critères qui ont "
                        "le plus souvent fait monter le score"),
                       ("manqué", "[CAUSES MANQUÉS] critères qui ont le plus "
                        "souvent fait baisser le score (hors périmètre exclus)")):
        if causes[cle]:
            log(texte + " : " + ", ".join(
                f"{nom} ({n})" for nom, n in sorted(
                    causes[cle].items(), key=lambda x: (-x[1], x[0]))[:8]))

    # ---- cas saisis à la main ----
    # url_norm -> id, pour retrouver l'article d'un cas saisi à la main
    # à partir de son URL (cas_sources.url, nettoyée comme url_norm)
    index_pre = {u: i for i, u in conn.execute(
        "SELECT id, url_norm FROM pre_sources WHERE url_norm IS NOT NULL")}
    index_src = {u: i for i, u in conn.execute(
        "SELECT url_norm, id FROM sources WHERE url_norm IS NOT NULL")}
    manuels = conn.execute(
        "SELECT c.id, c.statut, c.titre, c.date_cas, c.date_creation_utc "
        "FROM cas c WHERE c.origine = 'manuel' AND ("
        " date(c.date_creation_utc) BETWEEN ? AND ? "
        " OR date(c.date_cas) BETWEEN ? AND ?) ORDER BY c.id",
        (debut, fin, debut, fin)).fetchall()
    bilan_manuels = {}
    for cas_id, statut, titre, date_cas, date_creation in manuels:
        liens = conn.execute(
            "SELECT url, pre_source_id, source_id FROM cas_sources WHERE cas_id = ?",
            (cas_id,)).fetchall()
        pre_id = src_id = None
        url_txt = ""
        for url, p_id, s_id in liens:
            url_txt = url_txt or url
            cle = URLS.normaliser_url(url) if url else None
            pre_id = pre_id or p_id or index_pre.get(cle)
            src_id = src_id or s_id or index_src.get(cle)
        if pre_id is None and src_id is not None:
            ligne = conn.execute("SELECT id FROM pre_sources WHERE source_id = ?",
                                 (src_id,)).fetchone()
            pre_id = ligne[0] if ligne else None
        if pre_id is None and src_id is None:
            resultat = ("article absent de la base (non collecté par le polling)"
                        if liens else "aucun article relié au cas")
            statuts = (None, None, None, None)
        else:
            statuts = conn.execute(
                "SELECT (SELECT score_detection FROM pre_sources WHERE id = ?), "
                "(SELECT statut_detection FROM pre_sources WHERE id = ?), "
                "(SELECT score_detection FROM sources WHERE id = ?), "
                "(SELECT statut_detection FROM sources WHERE id = ?)",
                (pre_id, pre_id, src_id, src_id)).fetchone()
            auto = (cas_src.get(src_id) if src_id is not None else None) \
                or cas_pre.get(pre_id)
            if (auto and auto["origine"] != "manuel") or statuts[1] == "cas probable" \
                    or statuts[3] == "cas confirmé":
                resultat = "détecté par l'outil"
            else:
                art = {"source_id": src_id, "pre_source_id": pre_id,
                       "score_pre_source": statuts[0], "statut_pre_source": statuts[1],
                       "score_source": statuts[2], "statut_source": statuts[3]}
                resultat = "manqué : " + _raison_manque(
                    art, hors_src.get(src_id) or hors_pre.get(pre_id))
        cle_bilan = resultat.split(" :")[0].split(" (")[0]
        bilan_manuels[cle_bilan] = bilan_manuels.get(cle_bilan, 0) + 1
        lignes.append([
            "cas saisi à la main", resultat,
            {"validé": "avéré", "rejeté": "non avéré"}.get(statut, "non tranché"),
            cas_id, statut, "manuel", titre or "", pre_id or "", src_id or "",
            "", "", url_txt, date_cas or "", date_creation or "",
            "" if statuts[0] is None else statuts[0], statuts[1] or "",
            "" if statuts[2] is None else statuts[2], statuts[3] or "", "",
            _anciennete(date_cas, date_creation), "", "",
             _parcours({"pre_source_id": pre_id, "source_id": src_id,
                        "statut_pre_source": statuts[1], "statut_source": statuts[3]})
             if pre_id is not None or src_id is not None else ""]
            + list(_pour_contre(crit_src.get(src_id) or crit_pre.get(pre_id, [])))
            + [""])
    if manuels:
        log(f"[CAS SAISIS À LA MAIN] {len(manuels)} : " + ", ".join(
            f"{n} {m}" for m, n in sorted(bilan_manuels.items(), key=lambda x: (-x[1], x[0]))))
    else:
        log("[CAS SAISIS À LA MAIN] aucun sur la période")

    ordre = {"avéré MANQUÉ": 0, "identifié, NON avéré (faux positif)": 1,
             "cas saisi à la main": 2, "identifié, à valider": 3,
             "identifié, avéré": 4}
    lignes.sort(key=lambda lg: (ordre.get(lg[0], 9), str(lg[13])))
    dossier = os.path.dirname(os.path.abspath(chemin_sortie))
    if dossier and not os.path.isdir(dossier):
        os.makedirs(dossier, exist_ok=True)
    with open(chemin_sortie, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(ENTETE_REVUE)
        w.writerows(lignes)
    log(f"[FICHIER] {os.path.basename(chemin_sortie)} : manqués d'abord, puis "
        "faux positifs, cas saisis à la main, à valider, avérés")
    chemin_def = os.path.splitext(chemin_sortie)[0] + "_definitions.csv"
    with open(chemin_def, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["terme", "définition"])
        w.writerows(DEFINITIONS_REVUE)
    log(f"[DÉFINITIONS] {os.path.basename(chemin_def)} : sens des catégories, "
        "des colonnes et des indicateurs")
    return len(articles), len(manuels), len(lignes)


# ------------------------------------------------------------------
# Rapport « priorites » : articles à valider en priorité
# ------------------------------------------------------------------
# requête partagée avec DBeaver : une seule source de vérité
REQUETE_PRIORITES = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                 "priorites_validation.sql")
LIBELLES_PRIORITES = {
    1: "pages où le modèle hésite",
    2: "résumé et page en désaccord",
    3: "cas créés à valider",
    4: "résumés où le modèle hésite",
    5: "écartés avec un mot d'entrave dans le titre",
    6: "hors périmètre malgré un score élevé",
}


def rapport_priorites(conn, chemin_sortie):
    """Articles à valider en priorité pour améliorer le modèle : exécute
    rapports/priorites_validation.sql (6 groupes, du plus utile au moins
    utile, chacun plafonné) et écrit le résultat en CSV. Valider en
    renseignant cas_flag_reel (1 / 0) dans la table de la colonne
    table_a_valider. Retourne (nb lignes, nb groupes, nb lignes)."""
    with open(REQUETE_PRIORITES, encoding="utf-8") as f:
        requete = f.read()
    curseur = conn.execute(requete)
    entete = [d[0] for d in curseur.description]
    lignes = curseur.fetchall()
    par_groupe = {}
    for ligne in lignes:
        par_groupe[ligne[0]] = par_groupe.get(ligne[0], 0) + 1
    log(f"[PRIORITÉS] {len(lignes)} article(s) à valider, du plus utile au "
        "moins utile pour le modèle :")
    for num, libelle in LIBELLES_PRIORITES.items():
        log(f"      {num}. {libelle:<45} {par_groupe.get(num, 0):>4}")
    dossier = os.path.dirname(os.path.abspath(chemin_sortie))
    if dossier and not os.path.isdir(dossier):
        os.makedirs(dossier, exist_ok=True)
    with open(chemin_sortie, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(entete)
        w.writerows(lignes)
    log(f"[FICHIER] {os.path.basename(chemin_sortie)} : valider en renseignant "
        "cas_flag_reel (1 = cas réel, 0 = pas un cas) dans la table indiquée "
        "(colonne table_a_valider)")
    return len(lignes), len(par_groupe), len(lignes)


RAPPORTS = {
    "scoring_details": (rapport_scoring_details, "scoring_details.csv",
                        ("scores", "scores_criteres")),
    "erreurs_media": (rapport_erreurs_media, "erreurs_media.csv",
                      ("journal_lectures", "journal_scrapings")),
    "etat_medias": (rapport_etat_medias, "etat_medias.csv",
                    ("journal_lectures", "journal_scrapings", "flux",
                     "pre_sources", "sources", "cas", "cas_sources")),
    "comparaison_scores": (rapport_comparaison_scores,
                           "comparaison_scores.csv",
                           ("scores", "scores_criteres")),
    "comparaison_extractions": (rapport_comparaison_extractions,
                                "comparaison_extractions.csv",
                                ("executions", "extractions_champs")),
    "corrections_manuelles": (rapport_corrections_manuelles,
                              "corrections_manuelles.csv",
                              ("cas", "cas_champs_auto")),
    "bilan": (rapport_bilan, "bilan.csv", ("pre_sources", "sources", "cas")),
    "revue_cas": (rapport_revue_cas, "revue_cas.csv",
                  ("pre_sources", "sources", "cas", "cas_sources")),
    "priorites": (rapport_priorites, "priorites.csv",
                  ("pre_sources", "sources", "cas", "cas_sources", "scores",
                   "scores_criteres")),
}


def parser_arguments():
    """Options de la ligne de commande (voir --help)."""
    ap = argparse.ArgumentParser(
        description="Rapports CSV de validation (scoring) sur la "
                    "base SQLite.")
    ap.add_argument("--version", action="version",
                    version="rapports_validation.py " + VERSION)
    ap.add_argument("--db",
                    default=CHEMINS.BASE_DEFAUT,
                    help="base SQLite (défaut : "
                         "output/libertes_culturelles.db)")
    ap.add_argument("--rapport", default="scoring_details",
                    choices=sorted(RAPPORTS),
                    help="rapport à générer (défaut : scoring_details)")
    ap.add_argument("--sortie", default=None,
                    help="fichier CSV de sortie (défaut : à côté de "
                         "la base)")
    ap.add_argument("--par", default="publication",
                    choices=("publication", "import"),
                    help="bilan : compter les articles à leur date de "
                         "publication (défaut ; juste même si le poller n'a "
                         "pas tourné en continu) ou à leur date de traitement")
    ap.add_argument("--depuis", default=None, metavar="AAAA-MM-JJ",
                    help="bilan, etat_medias : début de la période "
                         "(défaut : tout l'historique) ; revue_cas : défaut "
                         f"{REVUE_JOURS} derniers jours")
    ap.add_argument("--jusqua", default=None, metavar="AAAA-MM-JJ",
                    help="bilan, etat_medias : fin de la période (incluse)")
    ap.add_argument("--executions", default=None,
                    help="comparaison_extractions : deux numéros "
                         "d'exécution « ancienne,nouvelle » (défaut : "
                         "les deux dernières)")
    return ap.parse_args()


def appliquer_options(args):
    """Options de période et d'exécutions, contrôlées puis rangées dans
    les variables du module lues par les rapports (BILAN_PAR,
    BILAN_DEPUIS, BILAN_JUSQUA, EXECUTIONS). Sortie du programme si une
    valeur est mal écrite."""
    global BILAN_PAR, BILAN_DEPUIS, BILAN_JUSQUA, EXECUTIONS
    BILAN_PAR = args.par
    for nom in ("depuis", "jusqua"):
        valeur = getattr(args, nom)
        if valeur:
            try:
                datetime.strptime(valeur, "%Y-%m-%d")
            except ValueError:
                log(f"[REFUS] --{nom} attend une date AAAA-MM-JJ : {valeur}")
                sys.exit(1)
    BILAN_DEPUIS, BILAN_JUSQUA = args.depuis, args.jusqua
    if args.executions:
        try:
            EXECUTIONS = tuple(int(x) for x in args.executions.split(","))
            assert len(EXECUTIONS) == 2
        except (ValueError, AssertionError):
            log("[REFUS] --executions attend deux numéros : 12,15")
            sys.exit(1)


def resoudre_base(chemin_demande):
    """Chemin de la base (recherche à la racine du dépôt) ; sortie du
    programme si elle est introuvable."""
    chemin, existe, essais = resoudre_chemin_base(chemin_demande)
    if not existe:
        log("[REFUS] base introuvable. Emplacements essayés : "
            + " ; ".join(os.path.abspath(c) for c in essais))
        sys.exit(1)
    if os.path.abspath(chemin) != os.path.abspath(chemin_demande):
        log("[INFO] base résolue : " + os.path.abspath(chemin))

    return chemin


def main():
    """Ligne de commande : options dans --help, usage dans l'en-tête du
    module."""
    for flux_sortie in (sys.stdout, sys.stderr):   # Windows : accents
        try:
            flux_sortie.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    args = parser_arguments()
    JOURNAL.configurer("rapports")
    appliquer_options(args)
    chemin = resoudre_base(args.db)

    sortie = args.sortie or os.path.join(
        os.path.dirname(os.path.abspath(chemin)),
        RAPPORTS[args.rapport][1])

    conn = sqlite3.connect(chemin, timeout=30)
    conn.execute("PRAGMA busy_timeout = 30000")
    verifier_base(conn, chemin, RAPPORTS[args.rapport][2])
    log("[RAPPORT] " + args.rapport + " (" + VERSION + ") sur "
        + chemin)
    t0 = datetime.now(timezone.utc)
    fonction, _, _ = RAPPORTS[args.rapport]
    nb_a, nb_b, nb_lignes = fonction(conn, sortie)
    duree = (datetime.now(timezone.utc) - t0).total_seconds()
    etiquette = {"erreurs_media": "ligne(s) fournisseur/flux",
                 "etat_medias": "médias actifs / sans activité",
                 "comparaison_extractions": "cibles communes / changements",
                 "corrections_manuelles": "cas / corrections",
                 "bilan": "pre-sources / cas / semaines",
                 "revue_cas": "articles / cas saisis à la main",
                 "priorites": "articles à valider / groupes"}.get(
        args.rapport, "pre-source(s)/source(s)")
    log("[OK] " + str(nb_a) + " + " + str(nb_b) + " (" + etiquette
        + ") = " + str(nb_lignes) + " ligne(s) en "
        + f"{duree:.1f} s : " + sortie)
    conn.close()


if __name__ == "__main__":
    main()
