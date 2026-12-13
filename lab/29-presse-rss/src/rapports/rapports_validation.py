#!/usr/bin/env python3
"""
rapports_validation.py v2.23 — rapports CSV de suivi et de validation
====================================================================

DFG libertés culturelles. Lit la base (sans rien y écrire) et produit
un rapport CSV, dans output/ par défaut (séparateur « ; », UTF-8
avec BOM pour Excel), avec une synthèse dans la console.

Rapports (--rapport, défaut : scoring_details) :

  bilan               décisions de détection des pre_sources et sources
                      (cas possible / écartée), part de vrais cas par
                      décision, cas identifiés et leur validation,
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
                      partagée avec DBeaver). Avec --avec-texte : ajoute
                      le résumé du flux, le début du texte de la page et
                      deux colonnes vides (avis, justification), pour
                      faire relire le fichier par un tiers.
  scoring_details     une ligne par pre_source puis par source : décision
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
  export_cas          les cas identifiés, une ligne par cas, en trois
                      fichiers : export_article.csv (simple : champs
                      essentiels, provenance, doublon possible),
                      export_article_detail.csv (détaillé : grille,
                      doublons, articles avec identifiants de jointure,
                      média et flux d'origine, scores et validations),
                      export_article_doublons.csv (détail des paires de
                      doublons ; doublons recalculés d'abord).
                      --depuis / --jusqua : date de création du cas.
  nouveaux_cas        simulation sans écriture : cas que le prochain
                      rescorage va créer, conserver, retirer ou garder
                      (validés, corrigés) avec les seuils de
                      config/parametres.toml, ou ceux de
                      --seuil-pre-source / --seuil-source ; précision
                      estimée sur les articles déjà étiquetés.
  doublons_probables  paires de cas qui décrivent sans doute le même
                      événement (texte repris, même structure, même
                      commune, noms propres rares, titres proches,
                      dates proches), groupées, avec un cas principal
                      proposé ; paires écrites dans la table
                      cas_doublons (avis conservés) ; groupes formés
                      par lien moyen (score moyen entre leurs cas)
                      et paires jugées « doublon ». --seuil-doublon,
                      --seuil-groupe-doublon, --fenetre-jours. Méthode : rapports/doublons.py.
  export_doublons     la table cas_doublons, une ligne par paire, avec
                      les champs des deux cas (dates, communes,
                      structure, auteurs, médias, URL, extraits) et les
                      avis ; plus un fichier .jsonl (un dossier JSON par
                      paire, textes plus longs) pour tester une
                      relecture automatique ; part de doublons par
                      tranche de score selon les avis humains.
  communes_a_verifier cas dont les communes sont douteuses (homonymes
                      non départagés, prénoms ou mots courants pris pour
                      un lieu, commune isolée) ; rien n'est modifié.
                      À rejouer après chaque rescorage (rapports/communes.py).

Une table absente (base trop ancienne) est signalée avec un renvoi
vers data_ref/init_base.py ou data_ref/maj_base.py.
Historique des versions : docs/historique-versions.md.

Usage :
  uv run python src/rapports/rapports_validation.py --rapport bilan
  uv run python src/rapports/rapports_validation.py --rapport revue_cas --depuis 2026-11-01
  uv run python src/rapports/rapports_validation.py --rapport scoring_details --sortie mon_rapport.csv
  uv run python src/rapports/rapports_validation.py --db AUTRE_BASE.db --rapport erreurs_media
  uv run python src/rapports/rapports_validation.py --rapport nouveaux_cas --seuil-pre-source 70
"""

import argparse
import csv
import os
import re
import sys
from collections import Counter
from datetime import UTC, date, datetime, timedelta

# Lancement comme fichier (uv run python src/rapports/rapports_validation.py) : le
# dossier src/ est ajouté au chemin de recherche des imports
# (« from commun import ... »). Inutile depuis src/ : uv run python -m rapports.rapports_validation
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from commun import base as BASE
from commun import chemins as CHEMINS
from commun import journal as JOURNAL
from commun import urls as URLS
from rapports import communes as COMMUNES
from rapports import doublons as DOUBLONS
from scoring import score_detection as SD

VERSION = "v2.23"

# préfixe de scores.moteur_version du score v2 (score_detection.py)
PREFIXE_V2 = "score_detection"


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def resoudre_chemin_base(chemin):
    """Chemin relatif résolu depuis le dossier du travail, puis depuis
    le répertoire courant (commun/chemins.py). Retourne
    (chemin_effectif, existe, essais)."""
    return CHEMINS.resoudre_chemin_base(chemin)


def verifier_base(conn, chemin, tables):
    """Refuse l'exécution si une table requise par le rapport est
    absente (base trop ancienne)."""
    for table in tables:
        if not BASE.table_existe(conn, table):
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
        + sql_decision("p") + " "
        "FROM pre_sources p "
        "LEFT JOIN fournisseur_source fs ON fs.id = p.media_id "
        "LEFT JOIN flux f ON f.id = p.flux_id "
        "ORDER BY p.id").fetchall()
    sources = conn.execute(
        "SELECT s.id, COALESCE(s.titre, ''), '', "
        "COALESCE(s.date_publication_page, ''), "
        "COALESCE(NULLIF(s.url_finale, ''), s.url, ''), '', "
        "COALESCE(fs.nom, ''), '', s.cas_flag_reel, s.cas_sma, "
        + sql_decision("s") + " "
        "FROM sources s "
        "LEFT JOIN fournisseur_source fs ON fs.id = s.media_id "
        "ORDER BY s.id").fetchall()

    def booleen(v):
        return {1: "true", 0: "false"}.get(v, "")

    entetes = ["type", "id", "titre", "média", "type flux",
               "description (pre_source)", "date publication", "URL",
               "URL d'origine (Google, flux)", "cas avéré", "cas SMA",
               "décision détection",
               "id score actuel", "score actuel", "décision actuelle",
               "critères (score actuel)", "modèle score actuel",
               "id score précédent", "score précédent",
               "décision précédente", "critères (score précédent)",
               "modèle score précédent"]
    lignes = []
    for cible_type, rangs in (("pre_source", pre_sources), ("source", sources)):
        for (cid, titre, description, date_pub, url, origine, media,
             type_flux, flag, sma, decision) in rangs:
            historique = historiques[cible_type].get(cid, [])
            lignes.append(
                [cible_type, cid, titre, media, type_flux, description, date_pub, url, origine, booleen(flag), booleen(sma), decision, *zone(historique[-1] if historique else None), *zone(historique[-2] if len(historique) > 1 else None)])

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
        pourcent = str(round(100 * echecs / tentatives)) if tentatives else "0"
        for code in sorted(codes):
            nb, premiere, derniere, cause = codes[code]
            lignes.append([niveau, nom, ftype, cat, str(fid),
                           tflux, uflux, cible, code, cause,
                           str(tentatives), str(nb), pourcent,
                           premiere, derniere])

    lignes.sort(key=lambda ligne: (0 if ligne[0] == "fournisseur" else 1,
                               -int(ligne[11])))
    nb_f = sum(1 for ligne in lignes if ligne[0] == "fournisseur")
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
    "cas", "cas avérés", "blocage anti-bot"]


def _filtre_periode(colonne):
    """Clause SQL « AND colonne entre --depuis et --jusqua » (vide sans
    option) et ses paramètres."""
    clause, params = "", []
    if BILAN_DEPUIS:
        clause += f" AND {colonne} >= ?"
        params.append(BILAN_DEPUIS)
    if BILAN_JUSQUA:
        # --jusqua est inclus : on compare au lendemain (calculé ici :
        # pas de fonction de date du moteur)
        clause += f" AND {colonne} < ?"
        params.append((date.fromisoformat(BILAN_JUSQUA) + timedelta(days=1)).isoformat())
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
    taux, dernière réussite), articles collectés et retenus (cas
    possibles), cas apportés et validés avérés (cas_avere = 1), état (bon, partiel, mauvais, bloqué, sans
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
        "SELECT media_id, COUNT(*), SUM(cas_possible = 1) FROM pre_sources "
        "GROUP BY media_id")
    # un cas compte pour chaque média qui a publié l'un de ses articles
    cas = compter(
        "SELECT m, COUNT(DISTINCT cas_id), "
        "COUNT(DISTINCT CASE WHEN cas_avere = 1 THEN cas_id END) "
        "FROM (SELECT COALESCE(cs.media_id, s.media_id, p.media_id) AS m, "
        "cs.cas_id, c.cas_avere FROM cas_sources cs "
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
    lignes.sort(key=lambda ligne: (ETATS_MEDIA.index(ligne[0]), -ligne[20], -ligne[18],
                               ligne[2]))

    dossier = os.path.dirname(os.path.abspath(chemin_sortie))
    if dossier and not os.path.isdir(dossier):
        os.makedirs(dossier, exist_ok=True)
    with open(chemin_sortie, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(ENTETE_ETAT_MEDIAS)
        w.writerows(lignes)

    par_etat = {e: [ligne for ligne in lignes if ligne[0] == e] for e in ETATS_MEDIA}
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
        for ligne in par_etat[etat][:10]:
            log(f"      {etat:<8} {ligne[2]:<32} flux {str(ligne[9]) or '-':>4} %, "
                f"pages {str(ligne[14]) or '-':>4} %, {ligne[18]:>5} article(s), "
                f"{ligne[20]:>3} cas" + (f" ; {ligne[22]}" if ligne[22] else ""))
        if len(par_etat[etat]) > 10:
            log(f"      ... {len(par_etat[etat]) - 10} autre(s) "
                f"« {etat} » dans le fichier")
    sans = len(par_etat["sans activité"])
    return len(lignes) - sans, sans, len(lignes)


# libellé SQL de la décision de détection (colonne cas_possible) d'une
# table aliasée : « cas possible », « écartée » ou vide (pas scorée)
def sql_decision(alias):
    return (f"CASE {alias}.cas_possible WHEN 1 THEN 'cas possible' "
            "WHEN 0 THEN 'écartée' ELSE '' END")


# libellé de la validation humaine d'un cas (cas.cas_avere)
LIBELLES_VALIDATION_CAS = {1: "avéré", 0: "non avéré", None: "à valider"}
SQL_VALIDATION_CAS = ("CASE cas_avere WHEN 1 THEN 'avéré' WHEN 0 THEN 'non avéré' "
                      "ELSE 'à valider' END")


# ------------------------------------------------------------------
# Rapport « export_cas » : les cas identifiés avec leur origine
# ------------------------------------------------------------------
# Une ligne par cas (08/12/2026 ; auparavant une par article) : les
# colonnes propres à un article (URL, ids, média, flux, scores...) sont
# réunies dans la cellule, une valeur par article séparées par « | »,
# dans le même ordre d'une colonne à l'autre (nb_articles). Colonnes de
# doublons : paires du cas dans la table cas_doublons (dernier calcul du
# rapport doublons_probables, paires au seuil) ; le détail de ces paires
# est écrit à côté (export_article_doublons.csv, format export_doublons).
# Les colonnes *_id permettent de retrouver chaque ligne dans la base.
ENTETE_EXPORT_CAS = [
    # cas (grille) et suivi
    "cas_id", "cas_avere", "origine", "niveau_donnees", "titre", "description",
    "date_cas", "structure_ciblee", "structure_ciblee_type", "type_entrave",
    "motif", "consequence", "secteur", "auteurs", "communes",
    "date_creation_utc", "date_modification_utc",
    "date_dernier_affinage_utc",
    # doublons possibles (table cas_doublons) : nombre, meilleur score,
    # « id (score) ; ... » du plus probable au moins probable, groupe et
    # cas principal proposé, avis humains donnés sur ces paires
    "nb_doublons", "score_doublon_max", "doublons_possibles", "groupe_doublon",
    "cas_principal_propose", "avis_doublons",
    # date commune proposée au groupe (date_cas n'est jamais modifiée)
    "date_groupe_proposee",
    # articles du cas (une valeur par article, séparées par « | »)
    "nb_articles",
    # article du cas et jointures
    "url_reference", "pre_source_id", "source_id", "flux_id",
    # média qui a publié l'article
    "media_id", "media_nom", "media_type", "media_categorie",
    "media_domaine",
    # flux qui a apporté l'article
    "type_flux", "flux_url", "flux_actif", "fournisseur_flux_id",
    "fournisseur_flux_nom", "fournisseur_flux_type",
    # article (resume_rss : résumé brut du flux, utile pour dédoublonner)
    "titre_article", "resume_rss", "date_publication_utc", "date_import_utc",
    # détection et validations
    "score_pre_source", "cas_possible_pre_source", "date_detection_pre_source_utc",
    "score_source", "cas_possible_source", "date_detection_source_utc",
    "date_scraping_utc", "cas_flag_reel_pre_source",
    "cas_flag_reel_source", "cas_sma"]

# pre_source et source de chaque article d'un cas : cas_sources garde
# l'une, l'autre ou les deux ; la pre_source d'une source (et
# inversement) se retrouve par pre_sources.source_id. Pour une page
# saisie à la main (sans pre_source), le média vient de la source.
SQL_EXPORT_CAS = """
SELECT c.id, c.cas_avere, c.origine, c.niveau_donnees, c.titre, c.description,
       c.date_cas, c.structure_ciblee, c.structure_ciblee_type,
       c.type_entrave, c.motif, c.consequence, c.secteur,
       c.date_creation_utc, c.date_modification_utc,
       c.date_dernier_affinage_utc,
       a.url, p.id, s.id, f.id,
       m.id, m.nom, m.type, m.categorie, m.domaine_principal,
       CASE WHEN p.id IS NULL AND s.id IS NOT NULL THEN 'URL saisie'
            WHEN f.id IS NULL THEN ''
            ELSE {type_flux} END,
       f.url, f.actif, mf.id, mf.nom, mf.type,
       COALESCE(s.titre, p.titre),
       COALESCE(p.date_publication_utc, s.date_publication_page),
       COALESCE(p.date_import_utc, s.date_import_utc),
       p.score_detection, p.cas_possible, p.date_detection_utc,
       s.score_detection, s.cas_possible, s.date_detection_utc,
       s.date_scraping_utc, p.cas_flag_reel, s.cas_flag_reel, s.cas_sma,
       s.url_canonique, s.og_url, s.url_finale, s.url, p.url_page, p.contenu_rss
FROM cas c
LEFT JOIN (
    SELECT cs.cas_id, cs.url, cs.media_id,
           COALESCE(cs.pre_source_id,
                    (SELECT MIN(p2.id) FROM pre_sources p2
                     WHERE p2.source_id = cs.source_id)) AS pre_id,
           COALESCE(cs.source_id,
                    (SELECT p3.source_id FROM pre_sources p3
                     WHERE p3.id = cs.pre_source_id)) AS src_id
    FROM cas_sources cs) a ON a.cas_id = c.id
LEFT JOIN pre_sources p ON p.id = a.pre_id
LEFT JOIN sources s ON s.id = a.src_id
LEFT JOIN flux f ON f.id = p.flux_id
LEFT JOIN fournisseur_source mf ON mf.id = f.media_id
LEFT JOIN fournisseur_source m
       ON m.id = COALESCE(a.media_id, p.media_id, s.media_id)
WHERE 1 = 1 {filtre}
ORDER BY c.id, a.url
"""


def _auteurs_par_cas(conn):
    """{cas_id: « type : nom (orientation) | ... »} (table cas_auteurs)."""
    auteurs = {}
    for cas_id, nom, typ, orientation in conn.execute(
            "SELECT a.cas_id, a.nom, a.auteur_type, o.nom FROM cas_auteurs a "
            "LEFT JOIN orientations o ON o.id = a.orientation_id "
            "ORDER BY a.cas_id, a.id"):
        texte = typ + (f" : {nom}" if nom else "") \
            + (f" ({orientation})" if orientation else "")
        auteurs.setdefault(cas_id, []).append(texte)
    return {k: " | ".join(v) for k, v in auteurs.items()}


def _communes_par_cas(conn):
    """{cas_id: « nom (code INSEE) | ... »} (table cas_communes)."""
    communes = {}
    for cas_id, nom, code in conn.execute(
            "SELECT cc.cas_id, co.nom, co.code_insee FROM cas_communes cc "
            "JOIN communes co ON co.id = cc.commune_id "
            "ORDER BY cc.cas_id, co.nom"):
        communes.setdefault(cas_id, []).append(
            f"{nom} ({code})" if code else nom)
    return {k: " | ".join(v) for k, v in communes.items()}


# positions dans une ligne de SQL_EXPORT_CAS (avant l'ajout des auteurs
# et communes) : URL de l'article et titre de l'article
POS_URL_REFERENCE = 16
POS_TITRE_ARTICLE = 31


# colonnes de doublons, vides si le cas n'en a pas (ENTETE_EXPORT_CAS)
SANS_DOUBLON = ["0", "", "", "", "", "", ""]

# Export simple (export_article.csv), une ligne par cas : champs essentiels
# du cas, provenance, doublon possible. Le détail complet est
# export_article_detail.csv (ENTETE_EXPORT_CAS). Chaque colonne simple est
# soit une colonne du détail (même nom), soit calculée (validation,
# doublon_possible). Validations humaines des articles : cas_flag_reel
# (étiquette pre_source, source) et cas_sma (revue métier de la source),
# une valeur par article comme la provenance.
ENTETE_EXPORT_CAS_SIMPLE = [
    # cas
    "cas_id", "validation", "cas_flag_reel_pre_source", "cas_flag_reel_source",
    "cas_sma", "titre", "description", "date_cas", "communes",
    "structure_ciblee", "type_entrave", "motif", "consequence", "secteur",
    "auteurs",
    # provenance (une valeur par article, séparées par « | »)
    "nb_articles", "media_nom", "url_reference", "type_flux",
    "date_publication_utc", "pre_source_id", "source_id",
    "score_pre_source", "score_source",
    # doublon possible
    "doublon_possible", "score_doublon_max", "doublons_possibles",
    "groupe_doublon", "date_groupe_proposee"]
VALIDATION_LIBELLE = {"1": "avéré", "0": "pas un cas", "": "à valider"}


def chemin_a_cote(chemin_sortie, suffixe):
    """Chemin d'un fichier joint à l'export simple : export_article.csv
    -> export_article_detail.csv, export_article_doublons.csv."""
    racine, extension = os.path.splitext(chemin_sortie)
    return f"{racine}_{suffixe}{extension or '.csv'}"


def ligne_simple(ligne_detail, index):
    """Ligne de l'export simple à partir d'une ligne du détail
    (index : {colonne: position} de ENTETE_EXPORT_CAS)."""
    valeurs = []
    for colonne in ENTETE_EXPORT_CAS_SIMPLE:
        if colonne == "validation":
            valeurs.append(VALIDATION_LIBELLE.get(
                str(ligne_detail[index["cas_avere"]]), "à valider"))
        elif colonne == "doublon_possible":
            valeurs.append("oui" if ligne_detail[index["nb_doublons"]] not in ("", "0")
                           else "non")
        else:
            valeurs.append(ligne_detail[index[colonne]])
    return valeurs


def _doublons_par_cas(conn):
    """{cas_id: [nb, score max, « id (score) ; ... », groupe, principal,
    avis, date proposée au groupe]} d'après la table cas_doublons (paires au seuil du dernier
    calcul, et paires jugées « doublon » par une personne même sous le
    seuil) ; {} sans table."""
    if not BASE.table_existe(conn, "cas_doublons"):
        return {}
    paires = {}
    infos = {}
    for a, b, score, groupe, principal, avis in conn.execute(
            "SELECT cas_id_1, cas_id_2, score, groupe, cas_principal_propose, "
            "avis FROM cas_doublons WHERE au_seuil = 1 OR avis = 'doublon'"):
        for x, y in ((a, b), (b, a)):
            paires.setdefault(x, []).append((score, y, avis))
            if groupe and x not in infos:
                infos[x] = (groupe, principal)
    cas = DOUBLONS.charger_cas(conn)
    membres = {}
    for cas_id, (groupe, _) in infos.items():
        if cas_id in cas:
            membres.setdefault(groupe, []).append(cas[cas_id])
    dates = {g: DOUBLONS.date_proposee(m) for g, m in membres.items()}
    resultat = {}
    for cas_id, liste in paires.items():
        liste.sort(key=lambda p: (-p[0], p[1]))
        groupe, principal = infos.get(cas_id, ("", ""))
        avis = Counter(a for _, _, a in liste if a)
        resultat[cas_id] = [
            str(len(liste)), str(liste[0][0]),
            " ; ".join(f"{y} ({s})" for s, y, _ in liste),
            groupe or "", principal or "",
            ", ".join(f"{n} {a}" for a, n in avis.most_common()),
            dates.get(groupe, "")]
    return resultat


def rapport_export_cas(conn, chemin_sortie):
    """Écrit deux exports des cas (validés ou non), une ligne par cas :
      * export_article.csv (chemin_sortie), SIMPLE : champs essentiels du
        cas, provenance (média, URL, type de source, date, ids, scores)
        et doublon possible (ENTETE_EXPORT_CAS_SIMPLE) ;
      * export_article_detail.csv à côté, DÉTAILLÉ : champs de la grille,
        doublons possibles (table cas_doublons), puis les articles du
        cas (une valeur par article dans chaque cellule, séparées par
        « | ») : identifiants de jointure, média et flux d'origine,
        scores et validations (ENTETE_EXPORT_CAS ; lu par
        nettoyage/importer_avis.py). Lance
    d'abord le calcul des doublons (table cas_doublons à jour, sans
    écrire doublons_probables.csv). Écrit à côté export_article_doublons.csv :
    le détail des paires de doublons de ces cas (format export_doublons). --depuis / --jusqua filtrent sur
    la date de création du cas. Retourne (cas, articles, lignes)."""
    # doublons recalculés d'abord (calcul du rapport doublons_probables,
    # table cas_doublons seule : pas de doublons_probables.csv, le détail
    # des paires est export_article_doublons.csv), pour que les colonnes de
    # doublons soient à jour ; les avis déjà donnés sont gardés
    dossier = os.path.dirname(os.path.abspath(chemin_sortie))
    if dossier and not os.path.isdir(dossier):
        os.makedirs(dossier, exist_ok=True)
    chemin_doublons = chemin_a_cote(chemin_sortie, "doublons")
    chemin_detail = chemin_a_cote(chemin_sortie, "detail")
    log("[ÉTAPE 1/3] calcul des doublons possibles entre cas (méthode du "
        "rapport doublons_probables) : table cas_doublons mise à jour, avis "
        "déjà donnés conservés")
    DOUBLONS.rapport_doublons(conn, None, log=log)
    log(f"[ÉTAPE 2/3] export des cas, une ligne par cas : {chemin_sortie} "
        f"(simple) et {chemin_detail} (détaillé)")
    clause, params = _filtre_periode("c.date_creation_utc")
    # SQL_TYPE_FLUX est défini plus bas dans le module (revue_cas) :
    # inséré à l'exécution
    requete = SQL_EXPORT_CAS.format(filtre=clause, type_flux=SQL_TYPE_FLUX)
    lignes_sql = conn.execute(requete, params).fetchall()
    auteurs, communes = _auteurs_par_cas(conn), _communes_par_cas(conn)
    lignes = []
    for ligne in lignes_sql:
        ligne = ["" if v is None else v for v in ligne]
        # 6 dernières colonnes : URL de la page et de la pre_source,
        # résumé du flux. url_reference recalculée ici (jamais un lien
        # Google si la page est connue), pas reprise de cas_sources.url
        *ligne, canon, og, finale, url_page_src, url_page_pre, resume = ligne
        ligne[POS_URL_REFERENCE] = (
            URLS.url_reference(canon, og, finale, url_page_src)
            or URLS.url_reference(url_page=url_page_pre)
            or ligne[POS_URL_REFERENCE])
        ligne.insert(POS_TITRE_ARTICLE + 1, resume)
        cas_id = ligne[0]
        # les 13 premières colonnes (jusqu'au secteur) sont celles du cas ;
        # auteurs et communes s'insèrent juste après (ENTETE_EXPORT_CAS)
        lignes.append([*ligne[:13], auteurs.get(cas_id, ""), communes.get(cas_id, ""), *ligne[13:]])

    # une ligne par cas : colonnes du cas (jusqu'à
    # date_dernier_affinage_utc), doublons, puis articles réunis
    i = {c: n for n, c in enumerate(ENTETE_EXPORT_CAS)}
    fin_cas = i["date_dernier_affinage_utc"] + 1
    articles = {}
    for ligne in lignes:
        articles.setdefault(ligne[0], []).append(ligne)
    doublons = _doublons_par_cas(conn)
    par_cas = {}
    for cas_id, ses_lignes in articles.items():
        premiere = ses_lignes[0]
        reunies = [" | ".join(str(lg[k]) for lg in ses_lignes)
                   if len(ses_lignes) > 1 else premiere[k]
                   for k in range(fin_cas, len(premiere))]
        nb_articles = sum(1 for lg in ses_lignes if lg[fin_cas])  # avec une URL
        par_cas[cas_id] = [*premiere[:fin_cas],
                           *doublons.get(cas_id, SANS_DOUBLON),
                           str(nb_articles), *reunies]

    with open(chemin_detail, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(ENTETE_EXPORT_CAS)
        w.writerows(par_cas.values())
    with open(chemin_sortie, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(ENTETE_EXPORT_CAS_SIMPLE)
        w.writerows(ligne_simple(ligne, i) for ligne in par_cas.values())
    def compte(colonne, ensemble):
        res = {}
        for ligne in ensemble:
            cle = ligne[i[colonne]] or "(vide)"
            res[cle] = res.get(cle, 0) + 1
        return ", ".join(f"{n} {k}" for k, n in
                         sorted(res.items(), key=lambda kv: -kv[1]))
    avec_doublons = sum(1 for c in par_cas if c in doublons)
    log(f"[EXPORT CAS] {len(par_cas)} cas (une ligne par cas), {len(lignes)} "
        f"article(s) ; {avec_doublons} cas avec des doublons possibles"
        + ("" if doublons or not par_cas else
           " (table cas_doublons vide ou absente : lancer le rapport "
           "doublons_probables)"))
    validation = {"1": "avéré", "0": "non avéré", "": "à valider"}
    par_validation = {}
    for ligne in par_cas.values():
        cle = validation.get(str(ligne[i["cas_avere"]]), "à valider")
        par_validation[cle] = par_validation.get(cle, 0) + 1
    log("      validation (cas_avere) : " + ", ".join(
        f"{n} {k}" for k, n in sorted(par_validation.items(), key=lambda kv: -kv[1])))
    log(f"      par niveau de données : "
        f"{compte('niveau_donnees', par_cas.values())}")
    # lignes par article : sans les colonnes de doublons ni nb_articles
    i_flux = i["type_flux"] - len(SANS_DOUBLON) - 1
    par_flux = Counter(lg[i_flux] or "(vide)" for lg in lignes)
    log("      par type de flux (articles) : " + ", ".join(
        f"{n} {k}" for k, n in par_flux.most_common()))
    # détail des paires de doublons de ces cas, à côté
    log(f"[ÉTAPE 3/3] détail des paires de doublons de ces cas, une ligne par "
        f"paire : {chemin_doublons}")
    nb_paires = 0
    if doublons:
        _, _, nb_paires = DOUBLONS.export_doublons(
            conn, chemin_doublons, log=log, jsonl=False, cas_ids=set(par_cas))
    elif os.path.exists(chemin_doublons):
        os.remove(chemin_doublons)          # pas de doublon : pas d'ancien fichier
    log("[FICHIERS] " + os.path.basename(chemin_sortie)
        + f" (simple) et {os.path.basename(chemin_detail)} (détaillé) : "
        + f"{len(par_cas)} cas ; "
        + (f"{os.path.basename(chemin_doublons)} : {nb_paires} paire(s) "
           "de doublons possibles" if nb_paires else
           "aucun doublon possible : pas de fichier de paires"))
    return avec_doublons, len(par_cas) - avec_doublons, len(par_cas)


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
    retenus = [y for ligne, y in lignes if regle(ligne)]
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
        # décision qui crée un cas : « retenir » (seuil unique), ou
        # « promouvoir » / « confirmer » pour un score d'avant le seuil
        # unique (deux seuils, tranche intermédiaire « scraper » /
        # « tri humain »)
        cree_cas = ("retenir", "promouvoir", "confirmer")
        for nom, cle in (("actuel", "decision"), ("précédent", "decision_prec")):
            base = etiquetees if cle == "decision" else comparables
            if not base:
                continue
            for regle_nom, regle in (
                    ("hors « écarter »",
                     lambda lg, c=cle: lg[c] not in ("", "écarter")),
                    ("cas créé",
                     lambda lg, c=cle, cree=cree_cas: lg[c] in cree)):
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
        f"SELECT DISTINCT {BASE.expr_jour('date_import_utc')} FROM pre_sources "
        "WHERE date_import_utc IS NOT NULL")}
    jours.discard(None)
    if BILAN_DEPUIS:
        jours = {j for j in jours if j >= BILAN_DEPUIS}
    if BILAN_JUSQUA:
        jours = {j for j in jours if j <= BILAN_JUSQUA}
    if len(jours) < 2:
        return []
    debut = date.fromisoformat(min(jours))
    fin = date.fromisoformat(max(jours))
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
        d = date.fromisoformat(j)
        if plages and (d - plages[-1][1]).days == 1:
            plages[-1][1] = d
        else:
            plages.append([d, d])
    return [a.isoformat() if a == b else f"{a.isoformat()} au {b.isoformat()}"
            for a, b in plages]


# décisions de détection (colonne cas_possible) dans l'ordre d'affichage
DECISIONS_BILAN = ("cas possible", "écartée")


def _bilan_cibles(conn, table, colonne_cas):
    """Décisions de détection d'une table (cas possible / écartée /
    non scorée) et validations humaines par décision (période
    --depuis / --jusqua). colonne_cas : expression SQL « cas réel »
    (1/0/NULL)."""
    filtre = _filtre_bilan(table)
    total = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {filtre}").fetchone()[0]
    par = {decision or "non scorée": (n, et, cas)
           for decision, n, et, cas in conn.execute(
               f"SELECT {sql_decision(table)}, COUNT(*), "
               f"SUM(CASE WHEN {colonne_cas} IS NOT NULL THEN 1 ELSE 0 END), "
               f"SUM(CASE WHEN {colonne_cas} = 1 THEN 1 ELSE 0 END) "
               f"FROM {table} WHERE {filtre} GROUP BY 1")}
    log(f"  [{table}] {total} ligne(s)")
    for decision in (*DECISIONS_BILAN, "non scorée"):
        n, etiquetees, cas = par.get(decision, (0, 0, 0))
        if not n:
            continue
        detail = ""
        if etiquetees:
            detail = (f" ; validées : {etiquetees} dont {cas} cas réel(s) "
                      f"({round(100 * cas / etiquetees)} %)")
        log(f"      {decision:<14} {n:>7}{detail}")
    return par


# un article est « ancien » s'il a été importé plus de ce nombre de
# jours après sa publication (rattrapage : Google actualités renvoie
# des articles de plusieurs mois, poller arrêté puis relancé)
BILAN_ANCIEN_JOURS = 30
_ANCIEN_SQL = (BASE.expr_ecart_jours("date_import_utc", "date_publication_utc")
               + f" > {BILAN_ANCIEN_JOURS}")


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
            "WHEN c.valeurs LIKE 'presse étrangère%' THEN 'presse étrangère' "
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
    """Bilan de la détection : décisions des pre_sources et des sources
    (cas possible / écartée, avec les validations humaines par
    décision, donc la part de vrais cas de chaque côté du seuil), cas
    identifiés (table cas : validation, origine, niveau), et bilan.csv :
    une ligne par semaine (articles reçus, cas possibles, sources
    scrapées, cas créés et leur validation). Retourne (nb pre_sources, nb cas, nb semaines)."""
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
    log("[DÉTECTION] décision de la dernière détection (seuils "
        f"pre_source {SD.seuil('pre_source')}, source {SD.seuil('source')}) :")
    _bilan_cibles(conn, "pre_sources", "cas_flag_reel")
    _bilan_cibles(conn, "sources",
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
    for nom, colonne in (("validation", SQL_VALIDATION_CAS),
                         ("origine", "origine"),
                         ("niveau_donnees", "niveau_donnees")):
        repartition = conn.execute(
            f"SELECT COALESCE({colonne}, '?'), COUNT(*) FROM cas "
            f"WHERE {filtre_cas} "
            f"GROUP BY 1 ORDER BY COUNT(*) DESC").fetchall()
        if repartition:
            log(f"      par {nom} : " + ", ".join(
                f"{v} {n}" for v, n in repartition))
    # médias qui bloquent le scraping (fournisseur_source.blocage_anti_bot)
    bloques = conn.execute(
        "SELECT f.nom, f.blocage_anti_bot, "
        "(SELECT COUNT(*) FROM pre_sources p WHERE p.media_id = f.id "
        " AND p.source_id IS NULL "
        " AND COALESCE(p.cas_possible, 1) != 0) "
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
    # retenue (--par, voir DATES_BILAN) avec sa décision ACTUELLE.
    colonnes = (["pre_sources reçues"]
                + [f"pre_sources {d}" for d in DECISIONS_BILAN]
                + ["pre_sources non scorées",
                   f"pre_sources anciennes (> {BILAN_ANCIEN_JOURS} j)",
                   "sources scrapées"]
                + [f"sources {d}" for d in DECISIONS_BILAN]
                + ["sources non scorées", "cas créés"]
                + [f"cas {v}" for v in ("à valider", "avéré", "non avéré")])
    nb_periodes = 0
    for format_date, suffixe in (("%Y-S%W", ""), ("%Y-%m-%d", "_jours")):
        periodes = {}

        # periodes lié à la boucle en cours (appelée dans le même tour)
        def ajouter(requete, prefixe, periodes=periodes):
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
        for table, colonne_valeur in (("pre_sources", sql_decision("pre_sources")),
                                      ("sources", sql_decision("sources")),
                                      ("cas", SQL_VALIDATION_CAS)):
            ajouter(f"SELECT {_date_bilan(table, format_date)}, "
                    f"NULLIF({colonne_valeur}, ''), "
                    f"COUNT(*) FROM {table} WHERE {_filtre_bilan(table)} "
                    f"GROUP BY 1, 2", table)
        chemin = chemin_sortie if not suffixe else (
            os.path.splitext(chemin_sortie)[0] + suffixe + ".csv")
        dossier = os.path.dirname(os.path.abspath(chemin))
        if dossier and not os.path.isdir(dossier):
            os.makedirs(dossier, exist_ok=True)
        with open(chemin, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow([("semaine" if not suffixe else "jour") + (" (publication)" if BILAN_PAR == "publication" else " (traitement)"), *colonnes])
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
                        f"pre_source(s) dont {p_.get('pre_sources cas possible', 0)} "
                        f"cas possible(s) ; {p_.get('sources scrapées', 0)} source(s) "
                        f"dont {p_.get('sources cas possible', 0)} cas possible(s) ; "
                        f"{p_.get('cas créés', 0)} cas créé(s), dont "
                        f"{p_.get('cas à valider', 0)} à valider")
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
          AND p.cas_possible = 1),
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
    nombre d'articles, d'articles retenus (cas possibles), de pages
    scrapées, d'échecs et de cas : synthèse dans la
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
    "catégorie", "raison", "validation", "cas_id", "cas_validation",
    "cas_origine", "cas_titre", "pre_source_id", "source_id", "média",
    "titre", "url", "date_publication", "date_traitement",
    "score_pre_source", "decision_pre_source", "score_source",
    "decision_source", "hors_périmètre", "ancienneté", "type de flux",
    "niveau", "parcours", "critères pour (score)", "critères contre (score)",
    "fournisseur du flux"]

# définitions écrites à côté du rapport (<rapport>_definitions.csv)
DEFINITIONS_REVUE = [
    ("Période", "Articles TRAITÉS par l'outil pendant la période (importés depuis "
     "un flux, ou scrapés pour une page sans résumé), même publiés avant."),
    ("Validation humaine", "1 = vrai cas, 0 = pas un cas, vide = non tranché. Lue dans "
     "cas_flag_reel (résumé ou page), cas_sma (page), et la validation du cas relié "
     "dans NocoDB (cas_avere : 1 = vrai cas, 0 = pas un cas). Un « vrai cas » "
     "l'emporte."),
    ("identifié", "L'outil a repéré un cas : cas créé automatiquement, ou score au "
     "seuil (cas_possible = 1) sur le résumé ou la page. Seuils : config/"
     "parametres.toml, [detection]."),
    ("identifié, avéré", "Repéré par l'outil ET validé vrai cas : bonne détection."),
    ("identifié, NON avéré (faux positif)", "Repéré par l'outil mais validé « pas un "
     "cas » : fausse alerte. Voir « critères pour » : ce qui a fait monter le score."),
    ("identifié, à valider", "Repéré par l'outil, pas encore tranché par une personne."),
    ("avéré MANQUÉ", "Validé vrai cas mais NON repéré par l'outil. Voir « raison » "
     "(écarté sur le résumé sous le seuil, page sous le seuil, hors périmètre, pas "
     "encore scoré) et « critères contre » : ce qui a fait baisser le score."),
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
    ("niveau", "Identifiés : « page » si la page a atteint son seuil, « résumé » sinon. "
     "Manqués : niveau où le cas a été perdu (« page » si la page a été notée)."),
    ("type de flux", "RSS, sitemap, Google actualités (recherche news.google.com), "
     "URL saisie (page sans résumé : touche u, --urls). « Seul par ce type » : vrai "
     "cas qu'aucun autre type de flux n'a apporté (toute la base, URL nettoyée)."),
    ("fournisseur du flux", "Média (ou agrégateur) propriétaire du flux qui a "
     "apporté l'article : « Google » pour une recherche Google actualités, le média "
     "lui-même pour son flux RSS ou son sitemap. La colonne « média » donne le média "
     "qui a publié l'article."),
    ("parcours", "Étapes suivies par l'article, dans l'ordre : « résumé » (titre "
     "et résumé du flux, pre_source) avec sa décision, puis « page » (article "
     "scrapé, source) avec la sienne si la page a été lue. Ex. « résumé : cas "
     "possible -> page : écartée », « résumé seul : écartée (jamais scrapé) », "
     "« page seule (URL saisie) : cas possible »."),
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
        pub = date.fromisoformat((date_publication or "")[:10])
        trait = date.fromisoformat((date_traitement or "")[:10])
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
    validation = cas_avere, origine, titre). Un article relié à plusieurs
    cas garde le plus récent."""
    par_pre, par_src = {}, {}
    for cas_id, validation, origine, titre, pre_id, src_id in conn.execute(
            "SELECT c.id, c.cas_avere, c.origine, c.titre, cs.pre_source_id, "
            "cs.source_id FROM cas c JOIN cas_sources cs ON cs.cas_id = c.id "
            "ORDER BY c.id"):
        cas = {"id": cas_id, "validation": validation, "origine": origine,
               "titre": titre}
        if pre_id is not None:
            par_pre[pre_id] = cas
        if src_id is not None:
            par_src[src_id] = cas
    return par_pre, par_src


def _validation(flags, cas):
    """Vérité humaine d'un article : 1 (cas avéré), 0 (pas un cas) ou
    None (non tranché). Sources : cas_flag_reel (pre_source, source),
    cas_sma (source), et validation du cas relié dans NocoDB
    (cas_avere). Un 1 l'emporte sur un 0."""
    valeurs = [f for f in flags if f is not None]
    if cas and cas["validation"] is not None:
        valeurs.append(cas["validation"])
    if 1 in valeurs:
        return 1
    return 0 if valeurs else None


def _raison_manque(art, hors):
    """Pourquoi un article n'a pas donné de cas automatique."""
    if hors:
        return "hors périmètre : " + hors
    decision_src, decision_pre = art["decision_source"], art["decision_pre_source"]
    if art["source_id"] is not None and decision_src:
        return (f"page sous le seuil (score {art['score_source']}, seuil "
                f"{SD.seuil('source')})")
    if decision_pre == "écartée":
        return (f"écartée sur le résumé (score {art['score_pre_source']}, seuil "
                f"{SD.seuil('pre_source')}), jamais scrapée")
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
    s'il a été scrapé, page (source), chacune avec sa décision."""
    decision_pre = art["decision_pre_source"] or "pas encore scoré"
    decision_src = art["decision_source"] or "pas encore scorée"
    if art["pre_source_id"] is None:
        return f"page seule (URL saisie) : {decision_src}"
    if art["source_id"] is None:
        suite = {"écartée": " (jamais scrapé)", "cas possible": " (page pas encore lue)"}
        return f"résumé seul : {decision_pre}{suite.get(decision_pre, '')}"
    return f"résumé : {decision_pre} -> page : {decision_src}"


def _niveau(art, identifie):
    """Niveau de détection d'un article identifié (« page » si sa page
    a atteint son seuil, sinon « résumé »), ou niveau où un cas avéré a
    été perdu (« page » si la page a été scrapée et notée, sinon
    « résumé »)."""
    if identifie:
        return "page" if art["decision_source"] == "cas possible" else "résumé"
    return "page" if art["source_id"] is not None and art["decision_source"] else "résumé"


def _articles_periode(conn, debut, fin):
    """Articles traités sur la période : une pre_source (avec la source
    produite par son scraping) ou une source sans pre_source (URL
    saisie, import). Dates de traitement : import de la pre_source,
    scraping de la source seule."""
    requete = (
        "SELECT p.id, s.id, COALESCE(NULLIF(s.titre, ''), p.titre), "
        "COALESCE(s.url, p.url_page), m.nom, "
        "COALESCE(p.date_publication_utc, s.date_publication_page), "
        "p.date_import_utc, p.score_detection, " + sql_decision("p") + ", "
        "s.score_detection, " + sql_decision("s") + ", p.cas_flag_reel, "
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
        + sql_decision("s") + ", NULL, s.cas_flag_reel, s.cas_sma, 'URL saisie', "
        "s.url_norm, '(URL saisie)' "
        "FROM sources s LEFT JOIN fournisseur_source m ON m.id = s.media_id "
        "WHERE s.id NOT IN (SELECT source_id FROM pre_sources "
        "                   WHERE source_id IS NOT NULL) "
        "AND date(s.date_scraping_utc) BETWEEN ? AND ?")
    cles = ("pre_source_id", "source_id", "titre", "url", "média",
            "date_publication", "date_traitement", "score_pre_source",
            "decision_pre_source", "score_source", "decision_source",
            "flag_pre", "flag_src", "sma", "type_flux", "url_norm", "fournisseur_flux")
    return [dict(zip(cles, ligne, strict=True))
            for ligne in conn.execute(requete, (debut, fin, debut, fin))]


def rapport_revue_cas(conn, chemin_sortie):
    """Revue des cas sur une période récente (défaut : les REVUE_JOURS
    derniers jours ; --depuis / --jusqua), articles pris à leur date
    de TRAITEMENT (identifiés par l'outil pendant la période, même
    publiés avant) :

    - cas identifiés (cas créé automatiquement, ou score au seuil :
      cas_possible = 1) croisés avec la validation humaine : avérés,
      non avérés (faux positifs), à valider ;
    - cas avérés MANQUÉS (validés par une personne mais sans cas
      automatique), avec la raison : résumé ou page sous le seuil,
      hors périmètre, pas encore scoré ;
    - cas saisis à la main (cas.origine = « manuel ») créés pendant la
      période ou dont l'événement s'y situe : article trouvé dans la
      base ou non (couverture du polling), et ce que l'outil en a dit.

    Validation humaine d'un article : cas_flag_reel (pre_source ou
    source), cas_sma (source), validation du cas relié (cas_avere).
    revue_cas.csv : une ligne par article identifié ou validé et par
    cas saisi à la main. Retourne (nb articles, nb cas manuels,
    nb lignes)."""
    fin = BILAN_JUSQUA or datetime.now().astimezone().strftime("%Y-%m-%d")
    debut = BILAN_DEPUIS or (date.fromisoformat(fin)
                             - timedelta(days=REVUE_JOURS - 1)).isoformat()
    log(f"[PÉRIODE] du {debut} au {fin} (articles traités par l'outil "
        "pendant la période, même publiés avant)")
    cas_pre, cas_src = _cas_par_cible(conn)
    hors_pre = _hors_perimetre_par_cible(conn, "pre_source")
    hors_src = _hors_perimetre_par_cible(conn, "source")
    articles = _articles_periode(conn, debut, fin)
    lignes, compte = [], {}
    # mêmes comptes par ancienneté de l'article
    par_age = {g: {} for g in GROUPES_AGE}
    nb_par_age = dict.fromkeys(GROUPES_AGE, 0)
    # mêmes comptes par niveau de détection et par type de flux
    par_niveau = {n: {} for n, _ in NIVEAUX}
    par_type = {t: {} for t in TYPES_FLUX}
    nb_par_type = dict.fromkeys(TYPES_FLUX, 0)
    hors_par_type = dict.fromkeys(TYPES_FLUX, 0)
    seul_par_type = dict.fromkeys(TYPES_FLUX, 0)   # cas avérés vus par ce seul type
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
        identifie = bool(auto) or art["decision_pre_source"] == "cas possible" \
            or art["decision_source"] == "cas possible"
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
            cas["id"] if cas else "",
            LIBELLES_VALIDATION_CAS[cas["validation"]] if cas else "",
            cas["origine"] if cas else "", cas["titre"] if cas else "",
            art["pre_source_id"] or "", art["source_id"] or "",
            art["média"] or "", art["titre"] or "", art["url"] or "",
            art["date_publication"] or "", art["date_traitement"] or "",
            "" if art["score_pre_source"] is None else art["score_pre_source"],
            art["decision_pre_source"] or "",
            "" if art["score_source"] is None else art["score_source"],
            art["decision_source"] or "", hors or "", age, type_flux, niveau,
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
        "SELECT c.id, c.cas_avere, c.titre, c.date_cas, c.date_creation_utc "
        "FROM cas c WHERE c.origine = 'manuel' AND ("
        " date(c.date_creation_utc) BETWEEN ? AND ? "
        " OR date(c.date_cas) BETWEEN ? AND ?) ORDER BY c.id",
        (debut, fin, debut, fin)).fetchall()
    bilan_manuels = {}
    for cas_id, validation, titre, date_cas, date_creation in manuels:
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
                f"(SELECT {sql_decision('pre_sources')} FROM pre_sources WHERE id = ?), "
                "(SELECT score_detection FROM sources WHERE id = ?), "
                f"(SELECT {sql_decision('sources')} FROM sources WHERE id = ?)",
                (pre_id, pre_id, src_id, src_id)).fetchone()
            auto = (cas_src.get(src_id) if src_id is not None else None) \
                or cas_pre.get(pre_id)
            if (auto and auto["origine"] != "manuel") or statuts[1] == "cas possible" \
                    or statuts[3] == "cas possible":
                resultat = "détecté par l'outil"
            else:
                art = {"source_id": src_id, "pre_source_id": pre_id,
                       "score_pre_source": statuts[0], "decision_pre_source": statuts[1],
                       "score_source": statuts[2], "decision_source": statuts[3]}
                resultat = "manqué : " + _raison_manque(
                    art, hors_src.get(src_id) or hors_pre.get(pre_id))
        cle_bilan = resultat.split(" :")[0].split(" (")[0]
        bilan_manuels[cle_bilan] = bilan_manuels.get(cle_bilan, 0) + 1
        lignes.append(["cas saisi à la main", resultat, {1: "avéré", 0: "non avéré"}.get(validation, "non tranché"), cas_id, LIBELLES_VALIDATION_CAS[validation], "manuel", titre or "", pre_id or "", src_id or "", "", "", url_txt, date_cas or "", date_creation or "", "" if statuts[0] is None else statuts[0], statuts[1] or "", "" if statuts[2] is None else statuts[2], statuts[3] or "", "", _anciennete(date_cas, date_creation), "", "", _parcours({"pre_source_id": pre_id, "source_id": src_id, "decision_pre_source": statuts[1], "decision_source": statuts[3]}) if pre_id is not None or src_id is not None else "", *list(_pour_contre(crit_src.get(src_id) or crit_pre.get(pre_id, []))), ""])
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
    1: "pages proches du seuil",
    2: "résumé et page en désaccord",
    3: "cas créés à valider",
    4: "résumés écartés juste sous le seuil",
    5: "écartés avec un mot d'entrave dans le titre",
    6: "hors périmètre malgré un score élevé",
}


# --avec-texte : longueur maximale du texte de page recopié (caractères ;
# un article complet dépasse rarement 6 000 caractères)
PRIORITES_AVEC_TEXTE = False
PRIORITES_LONGUEUR_TEXTE = 4000
COLONNES_TEXTE_PRIORITES = ["résumé du flux", "texte de la page (début)",
                            "avis (1 = cas, 0 = pas un cas)",
                            "justification"]


def _textes_article(conn, table, ident):
    """(résumé du flux, début du texte de la page) d'un article de
    priorites_validation.sql. Pour une page (sources), le résumé est
    celui du premier article de flux qui y mène ; pour un résumé
    (pre_sources), le texte est celui de la page si elle a été lue."""
    if table == "sources":
        resume = conn.execute(
            "SELECT contenu_rss FROM pre_sources WHERE source_id = ? "
            "ORDER BY id LIMIT 1", (ident,)).fetchone()
        page = conn.execute(
            "SELECT sous_titre, contenu FROM sources WHERE id = ?",
            (ident,)).fetchone()
    else:
        resume = conn.execute(
            "SELECT contenu_rss FROM pre_sources WHERE id = ?",
            (ident,)).fetchone()
        page = conn.execute(
            "SELECT s.sous_titre, s.contenu FROM pre_sources p "
            "JOIN sources s ON s.id = p.source_id WHERE p.id = ?",
            (ident,)).fetchone()
    texte = ""
    if page:
        texte = "\n".join(t for t in page if t)
        # espaces et sauts de ligne multiples réduits : le fichier reste
        # lisible dans un tableur
        texte = re.sub(r"\s+", " ", texte).strip()
        if len(texte) > PRIORITES_LONGUEUR_TEXTE:
            texte = texte[:PRIORITES_LONGUEUR_TEXTE].rsplit(" ", 1)[0] + " […]"
    return ((resume[0] or "").strip() if resume else ""), texte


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
    if PRIORITES_AVEC_TEXTE:
        i_table, i_id = entete.index("table_a_valider"), entete.index("id")
        lignes = [list(ligne) + list(_textes_article(conn, ligne[i_table], ligne[i_id]))
                  + ["", ""] for ligne in lignes]
        entete = entete + COLONNES_TEXTE_PRIORITES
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
    if PRIORITES_AVEC_TEXTE:
        log(f"[TEXTES] résumé et début de page (au plus "
            f"{PRIORITES_LONGUEUR_TEXTE} caractères) ajoutés ; colonnes "
            "« avis » et « justification » à remplir par le relecteur")
    log(f"[FICHIER] {os.path.basename(chemin_sortie)} : valider en renseignant "
        "cas_flag_reel (1 = cas réel, 0 = pas un cas) dans la table indiquée "
        "(colonne table_a_valider)")
    return len(lignes), len(par_groupe), len(lignes)


# ------------------------------------------------------------------
# Rapport « nouveaux_cas » : effet des seuils sur la base existante
# ------------------------------------------------------------------
# Simulation, sans rien écrire : pour chaque article (une pre_source et
# la source qu'elle a produite, ou une source sans pre_source), on
# applique les seuils au DERNIER score enregistré (score_detection) et
# on compare avec les cas déjà présents. On prévoit ainsi ce que fera
# le prochain rescorage complet (nlp_scoring.py), qui recalcule les
# mêmes scores tant que le modèle ne change pas, puis applique les
# mêmes règles (voir scoring/nlp_scoring.py, maj_candidature) :
#   * un article est retenu si sa pre_source OU sa source atteint son
#     seuil, hors périmètre exclu ;
#   * retenu sans cas -> « nouveau cas » ; retenu avec cas -> « cas
#     conservé » ;
#   * non retenu avec un cas : le cas est retiré, sauf s'il est validé
#     dans NocoDB (cas_avere renseigné) ou corrigé / relu à la main.
# Un article jamais scoré n'est pas prévisible : il est seulement
# compté. Les seuils sont ceux de config/parametres.toml, ou ceux des
# options --seuil-pre-source / --seuil-source pour en essayer d'autres.
SEUILS_SIMULATION = {"pre_source": None, "source": None}

PREVISIONS = ("nouveau cas", "cas conservé", "cas retiré",
              "cas gardé : validé", "cas gardé : corrigé à la main")

ENTETE_NOUVEAUX_CAS = [
    "prevision", "cas_id", "cas_validation", "niveau",
    "titre_article", "url", "media", "type_flux",
    "date_publication_utc", "date_import_utc",
    "pre_source_id", "score_pre_source", "decision_pre_source",
    "source_id", "score_source", "decision_source", "hors_perimetre",
    "cas_possible_actuel", "validation_humaine_article"]

SQL_ARTICLES_SIMULATION = """
SELECT p.id, p.score_detection, p.cas_possible, p.cas_flag_reel,
       s.id, s.score_detection, s.cas_possible, s.cas_flag_reel, s.cas_sma,
       COALESCE(s.titre, p.titre), COALESCE(s.url, p.url_page, p.url_origine),
       m.nom, {type_flux}, COALESCE(p.date_publication_utc,
       s.date_publication_page), COALESCE(p.date_import_utc, s.date_import_utc)
FROM pre_sources p
LEFT JOIN sources s ON s.id = p.source_id
LEFT JOIN flux f ON f.id = p.flux_id
LEFT JOIN fournisseur_source m ON m.id = COALESCE(p.media_id, s.media_id)
UNION ALL
SELECT NULL, NULL, NULL, NULL,
       s.id, s.score_detection, s.cas_possible, s.cas_flag_reel, s.cas_sma,
       s.titre, s.url, m.nom, 'URL saisie', s.date_publication_page,
       s.date_import_utc
FROM sources s
LEFT JOIN fournisseur_source m ON m.id = s.media_id
WHERE NOT EXISTS (SELECT 1 FROM pre_sources p2 WHERE p2.source_id = s.id)
"""


def _seuil_simulation(cible_type):
    """Seuil appliqué par la simulation : option de la ligne de
    commande, sinon celui de config/parametres.toml."""
    valeur = SEUILS_SIMULATION[cible_type]
    return SD.seuil(cible_type) if valeur is None else valeur


def _decision_simulee(cible_type, cible_id, score, hors):
    """(retenue ?, libellé) d'une cible pour la simulation ;
    (None, ...) si la cible n'existe pas ou n'est pas scorée."""
    if cible_id is None:
        return None, ""
    if score is None:
        return None, "pas scorée"
    if cible_id in hors:
        return False, "hors périmètre"
    if score >= _seuil_simulation(cible_type):
        return True, "retenue"
    return False, "écartée"


def rapport_nouveaux_cas(conn, chemin_sortie):
    """Écrit nouveaux_cas.csv : articles dont le cas va être créé,
    conservé, retiré ou gardé par le prochain rescorage complet avec
    les seuils actuels. Synthèse dans la console, dont la part de vrais
    cas parmi les nouveaux cas déjà étiquetés à la main (précision
    estimée). Retourne (nouveaux cas, autres lignes, lignes)."""
    # import tardif : seule la règle « cas corrigé ou relu à la main »
    # du pipeline est utilisée, pour ne pas la réécrire ici
    from scoring import nlp_scoring as NLP
    hors = {"pre_source": _hors_perimetre_par_cible(conn, "pre_source"),
            "source": _hors_perimetre_par_cible(conn, "source")}
    cas_pre, cas_src = _cas_par_cible(conn)
    seuils = {t: _seuil_simulation(t) for t in ("pre_source", "source")}
    lignes, compte, pas_scores = [], {}, 0
    nouveaux = {"flux": {}, "niveau": {}, "vrais": 0, "faux": 0}
    affines = {}
    requete = SQL_ARTICLES_SIMULATION.format(type_flux=SQL_TYPE_FLUX)
    for (pid, score_p, poss_p, flag_p, sid, score_s, poss_s, flag_s, sma,
         titre, url, media, type_flux, date_pub, date_imp) in conn.execute(
            requete):
        ret_p, lib_p = _decision_simulee("pre_source", pid, score_p,
                                         hors["pre_source"])
        ret_s, lib_s = _decision_simulee("source", sid, score_s,
                                         hors["source"])
        if ret_p is None and ret_s is None:
            pas_scores += 1
            continue
        retenu = bool(ret_p) or bool(ret_s)
        cas = cas_pre.get(pid) or cas_src.get(sid)
        if retenu:
            prevision = "cas conservé" if cas else "nouveau cas"
        elif not cas:
            continue
        elif cas["validation"] is not None:
            prevision = "cas gardé : validé"
        else:
            if cas["id"] not in affines:
                affines[cas["id"]] = NLP.cas_affine(conn, cas["id"])
            prevision = ("cas gardé : corrigé à la main"
                         if affines[cas["id"]] else "cas retiré")
        compte[prevision] = compte.get(prevision, 0) + 1
        niveau = "page" if ret_s else "résumé"
        verite = _validation((flag_p, flag_s, sma), None)
        if prevision == "nouveau cas":
            nouveaux["flux"][type_flux or ""] = \
                nouveaux["flux"].get(type_flux or "", 0) + 1
            nouveaux["niveau"][niveau] = nouveaux["niveau"].get(niveau, 0) + 1
            if verite == 1:
                nouveaux["vrais"] += 1
            elif verite == 0:
                nouveaux["faux"] += 1
        hors_txt = hors["source"].get(sid) or hors["pre_source"].get(pid) or ""
        actuel = " / ".join(
            f"{t} {'' if v is None else v}" for t, i, v in
            (("pre_source", pid, poss_p), ("source", sid, poss_s))
            if i is not None)
        lignes.append([
            prevision, cas["id"] if cas else "",
            LIBELLES_VALIDATION_CAS.get(cas["validation"]) if cas else "",
            niveau if retenu else "", titre or "", url or "", media or "",
            type_flux or "", date_pub or "", date_imp or "",
            pid or "", "" if score_p is None else score_p, lib_p,
            sid or "", "" if score_s is None else score_s, lib_s, hors_txt,
            actuel, {1: "vrai cas", 0: "pas un cas"}.get(verite, "")])

    ordre = {p: i for i, p in enumerate(PREVISIONS)}
    # nouveaux cas d'abord, les mieux notés en tête
    lignes.sort(key=lambda ligne: (ordre[ligne[0]], -max(
        [v for v in (ligne[11], ligne[14]) if v != ""] or [0])))
    dossier = os.path.dirname(os.path.abspath(chemin_sortie))
    if dossier and not os.path.isdir(dossier):
        os.makedirs(dossier, exist_ok=True)
    with open(chemin_sortie, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(ENTETE_NOUVEAUX_CAS)
        w.writerows(lignes)

    log(f"[SEUILS] pre_source {seuils['pre_source']}, source "
        f"{seuils['source']} (appliqués au dernier score enregistré)")
    for prevision in PREVISIONS:
        log(f"      {prevision:<30} {compte.get(prevision, 0):>6}")
    nb_nouveaux = compte.get("nouveau cas", 0)
    if nb_nouveaux:
        log("[NOUVEAUX CAS] par niveau : " + ", ".join(
            f"{n} {k}" for k, n in sorted(nouveaux["niveau"].items())))
        log("      par type de flux : " + ", ".join(
            f"{n} {k}" for k, n in sorted(nouveaux["flux"].items(),
                                          key=lambda kv: -kv[1])))
        etiquetes = nouveaux["vrais"] + nouveaux["faux"]
        if etiquetes:
            log(f"      déjà étiquetés à la main : {etiquetes} "
                f"({nouveaux['vrais']} vrai(s) cas, {nouveaux['faux']} "
                f"non) ; précision estimée "
                f"{round(100 * nouveaux['vrais'] / etiquetes)} %")
    if pas_scores:
        log(f"[INFO] {pas_scores} article(s) jamais scoré(s) : non "
            "prévisible(s), ils seront scorés au rescorage")
    return nb_nouveaux, len(lignes) - nb_nouveaux, len(lignes)


RAPPORTS = {
    "scoring_details": (rapport_scoring_details, "scoring_details.csv",
                        ("scores", "scores_criteres")),
    "erreurs_media": (rapport_erreurs_media, "erreurs_media.csv",
                      ("journal_lectures", "journal_scrapings")),
    "export_cas": (rapport_export_cas, "export_article.csv",
                   ("cas", "cas_sources", "cas_auteurs", "cas_communes",
                    "communes", "orientations", "pre_sources", "sources",
                    "flux", "fournisseur_source")),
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
    "doublons_probables": (lambda conn, sortie: DOUBLONS.rapport_doublons(
                               conn, sortie, log=log),
                           "doublons_probables.csv",
                           ("cas", "cas_sources", "cas_communes", "communes",
                            "cas_auteurs", "pre_sources", "sources",
                            "fournisseur_source")),
    "export_doublons": (lambda conn, sortie: DOUBLONS.export_doublons(
                            conn, sortie, log=log),
                        "export_doublons.csv",
                        ("cas", "cas_sources", "cas_communes", "communes",
                         "cas_auteurs", "cas_doublons", "pre_sources",
                         "sources", "fournisseur_source")),
    "communes_a_verifier": (lambda conn, sortie: COMMUNES.rapport_communes(
                                conn, sortie, log=log),
                            "communes_a_verifier.csv",
                            ("cas", "cas_communes", "communes", "cas_sources")),
    "nouveaux_cas": (rapport_nouveaux_cas, "nouveaux_cas.csv",
                     ("pre_sources", "sources", "cas", "cas_sources",
                      "cas_champs_auto", "scores", "scores_criteres", "flux",
                      "fournisseur_source")),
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
    CHEMINS.ajouter_option_db(ap)
    ap.add_argument("--rapport", default="scoring_details",
                    choices=sorted(RAPPORTS),
                    help="rapport à générer (défaut : scoring_details)")
    ap.add_argument("--sortie", default=None,
                    help="fichier CSV de sortie (défaut : output/ à la "
                         "dossier du travail)")
    ap.add_argument("--par", default="publication",
                    choices=("publication", "import"),
                    help="bilan : compter les articles à leur date de "
                         "publication (défaut ; juste même si le poller n'a "
                         "pas tourné en continu) ou à leur date de traitement")
    ap.add_argument("--depuis", default=None, metavar="AAAA-MM-JJ",
                    help="bilan, etat_medias, export_cas : début de la période "
                         "(défaut : tout l'historique) ; revue_cas : défaut "
                         f"{REVUE_JOURS} derniers jours")
    ap.add_argument("--jusqua", default=None, metavar="AAAA-MM-JJ",
                    help="bilan, etat_medias, export_cas : fin de la période (incluse)")
    ap.add_argument("--avec-texte", action="store_true",
                    help="priorites : ajoute le résumé du flux, le début "
                         "du texte de la page et les colonnes avis / "
                         "justification (relecture par un tiers)")
    ap.add_argument("--longueur-texte", type=int,
                    default=PRIORITES_LONGUEUR_TEXTE, metavar="N",
                    help="priorites --avec-texte : nombre maximal de "
                         "caractères du texte de page (défaut "
                         f"{PRIORITES_LONGUEUR_TEXTE})")
    ap.add_argument("--seuil-doublon", type=int,
                    default=DOUBLONS.REGLAGES["seuil"], metavar="N",
                    help="doublons_probables : score minimal d'une paire "
                         "listée (0-100, défaut %(default)s)")
    ap.add_argument("--seuil-groupe-doublon", type=int,
                    default=DOUBLONS.REGLAGES["seuil_groupe"], metavar="N",
                    help="doublons_probables, export_cas : score moyen "
                         "minimal entre les cas de deux groupes pour les "
                         "réunir (défaut %(default)s)")
    ap.add_argument("--fenetre-jours", type=int,
                    default=DOUBLONS.REGLAGES["fenetre_jours"], metavar="J",
                    help="doublons_probables : écart de dates au-delà "
                         "duquel une paire est pénalisée (défaut %(default)s)")
    ap.add_argument("--seuil-pre-source", type=int, default=None,
                    metavar="N", help="nouveaux_cas : seuil des pre_sources "
                    "à simuler (défaut : config/parametres.toml)")
    ap.add_argument("--seuil-source", type=int, default=None, metavar="N",
                    help="nouveaux_cas : seuil des sources à simuler "
                         "(défaut : config/parametres.toml)")
    ap.add_argument("--executions", default=None,
                    help="comparaison_extractions : deux numéros "
                         "d'exécution « ancienne,nouvelle » (défaut : "
                         "les deux dernières)")
    return ap.parse_args()


def appliquer_options(args):
    """Options de période et d'exécutions, contrôlées puis rangées dans
    les variables du module lues par les rapports (BILAN_PAR,
    BILAN_DEPUIS, BILAN_JUSQUA, EXECUTIONS, PRIORITES_AVEC_TEXTE,
    PRIORITES_LONGUEUR_TEXTE). Sortie du programme si une
    valeur est mal écrite."""
    global BILAN_PAR, BILAN_DEPUIS, BILAN_JUSQUA, EXECUTIONS
    global PRIORITES_AVEC_TEXTE, PRIORITES_LONGUEUR_TEXTE
    BILAN_PAR = args.par
    PRIORITES_AVEC_TEXTE = args.avec_texte
    if args.longueur_texte < 200:
        log("[REFUS] --longueur-texte attend au moins 200 caractères")
        sys.exit(1)
    PRIORITES_LONGUEUR_TEXTE = args.longueur_texte
    for nom in ("depuis", "jusqua"):
        valeur = getattr(args, nom)
        if valeur:
            try:
                date.fromisoformat(valeur)
            except ValueError:
                log(f"[REFUS] --{nom} attend une date AAAA-MM-JJ : {valeur}")
                sys.exit(1)
    BILAN_DEPUIS, BILAN_JUSQUA = args.depuis, args.jusqua
    DOUBLONS.REGLAGES.update(seuil=args.seuil_doublon,
                             seuil_groupe=args.seuil_groupe_doublon,
                             fenetre_jours=args.fenetre_jours)
    for cible_type in ("pre_source", "source"):
        valeur = getattr(args, "seuil_" + cible_type)
        if valeur is not None and not 0 <= valeur <= 100:
            log(f"[REFUS] --seuil-{cible_type.replace('_', '-')} attend "
                "un entier de 0 à 100")
            sys.exit(1)
        SEUILS_SIMULATION[cible_type] = valeur
    if args.executions:
        try:
            EXECUTIONS = tuple(int(x) for x in args.executions.split(","))
            assert len(EXECUTIONS) == 2
        except (ValueError, AssertionError):
            log("[REFUS] --executions attend deux numéros : 12,15")
            sys.exit(1)


def resoudre_base(chemin_demande):
    """Chemin de la base (recherche depuis le dossier du travail) ; sortie du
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

    sortie = args.sortie or os.path.join(CHEMINS.SORTIES,
                                         RAPPORTS[args.rapport][1])

    conn = BASE.connecter(chemin)
    verifier_base(conn, chemin, RAPPORTS[args.rapport][2])
    log("[RAPPORT] " + args.rapport + " (" + VERSION + ") sur "
        + chemin)
    t0 = datetime.now(UTC)
    fonction, _, _ = RAPPORTS[args.rapport]
    nb_a, nb_b, nb_lignes = fonction(conn, sortie)
    duree = (datetime.now(UTC) - t0).total_seconds()
    etiquette = {"erreurs_media": "ligne(s) fournisseur/flux",
                 "etat_medias": "médias actifs / sans activité",
                 "export_cas": "cas avec doublons possibles / sans",
                 "comparaison_extractions": "cibles communes / changements",
                 "corrections_manuelles": "cas / corrections",
                 "bilan": "pre-sources / cas / semaines",
                 "revue_cas": "articles / cas saisis à la main",
                 "priorites": "articles à valider / groupes",
                 "nouveaux_cas": "nouveaux cas / autres prévisions",
                 "doublons_probables": "paires à 70 et plus / sous 70",
                 "export_doublons": "paires avec avis / sans avis",
                 "communes_a_verifier": "cas à vérifier / autres cas avec communes"}.get(
        args.rapport, "pre-source(s)/source(s)")
    log("[OK] " + str(nb_a) + " + " + str(nb_b) + " (" + etiquette
        + ") = " + str(nb_lignes) + " ligne(s) en "
        + f"{duree:.1f} s : " + sortie)
    conn.close()


if __name__ == "__main__":
    main()
