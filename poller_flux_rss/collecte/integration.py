# -*- coding: utf-8 -*-
"""Intégration du résultat d'une lecture de flux : nouveaux articles
insérés dans pre_sources (dédoublonnés sur l'URL nettoyée), scorés,
journalisés ; statistiques du flux mises à jour."""

import sys
from datetime import datetime
from datetime import timezone

from scoring import nlp_scoring as NLP_SCORING
from collecte.outils import (date_sql, est_url_article, log, maintenant,
    normaliser_url_article)
from collecte.base import media_pour_url
from collecte.journaux import (journaliser_erreur, journaliser_execution,
    journaliser_lecture)
from collecte.detection import scorer_pendant_collecte, tracer_detection


def libelle_flux(media, type_source, url):
    """« Le Monde [Flux RSS] https://... » : média, type du
    flux et URL du flux, pour les traces."""
    return f"{media} [{type_source}] {url}"


def integrer_resultat(conn, resultat, urls_vues_passage):
    """Insère les nouvelles entrées d'un flux dans pre_sources et met
    à jour flux (passages, fenêtre d'observation, fréquence RÉELLE)
    et fournisseur_source.copyright. Retourne (nb_nouveaux, nb_doublons,
    nb_articles, erreur_ou_none)."""
    flux = resultat["flux"]
    media = flux["média"]
    url = flux["url"]
    type_source = resultat.get("type", "Flux RSS")
    ts = maintenant()
    horodatage = date_sql(ts)

    if resultat["erreur"]:
        # le passage A EU lieu (tenté) : dernier_passage concerné
        conn.execute(
            "UPDATE flux SET dernier_passage_utc = ?, "
            "nb_passages = COALESCE(nb_passages, 0) + 1, "
            "date_premier_passage_utc = COALESCE("
            "date_premier_passage_utc, ?) WHERE id = ?",
            (horodatage, horodatage, flux["flux_id"]))
        etiquette = ("SITEMAP" if type_source == "Sitemap"
                     else "GOOGLE ACTUALITÉS"
                     if type_source == "Google actualités"
                     else "FLUX RSS")
        log(f"  [ERREUR {etiquette}] "
            f"{libelle_flux(media, type_source, url)} : "
            f"{resultat['erreur'].diagnostic}", file=sys.stderr)
        log(f"    URL : {url}", file=sys.stderr)
        journaliser_erreur(flux, resultat["erreur"], cible="flux RSS")
        journaliser_execution(media, url, 0, 0, "erreur",
                              resultat["erreur"].diagnostic,
                              type_source=type_source)
        journaliser_lecture(conn, resultat, 0, 0, 0)
        return 0, 0, 0, resultat["erreur"]

    entrees = resultat["entrees"]
    etat_google = (type_source == "Google actualités")
    copyright_flux = (resultat.get("copyright") or "").strip()
    nb_nouveaux = nb_doublons = nb_non_articles = 0
    for e in entrees:
        url_page = (e["lien"] or "").strip()
        if not url_page:
            continue
        # URL non article (image, vidéo...) : ignorée
        if not est_url_article(url_page):
            nb_non_articles += 1
            continue
        guid = ((e.get("id") or "") or "").strip()
        if guid == url_page:
            guid = ""                       # guid = URL : pas d'info en +
        # recherches Google : la pre-source est rattachée
        # au VRAI fournisseur dès que le domaine de l'URL finale
        # est connu, sinon elle reste sur Google
        media_item = flux["media_id"]
        if etat_google:
            media_item = media_pour_url(conn, url_page, flux["media_id"])
        # ANTI-DOUBLON GLOBAL, TOUS les types de flux : une
        # URL déjà connue d'un AUTRE média/flux (pre_sources, tout
        # flux confondu) ou déjà scrapée/importée (sources) ne
        # crée PAS de nouvelle pre-source, quel que soit le média
        # qui la détecte ; pour Google c'est aussi l'URL FINALE qui
        # est comparée (le lien de redirection est dans url_origine)
        # la comparaison se fait sur l'URL NETTOYÉE (url_norm,
        # indexée) : une même page vue avec des paramètres de
        # suivi différents (at_medium, xtor, utm...) n'est insérée
        # qu'une fois
        url_norm = normaliser_url_article(url_page)
        if conn.execute(
                "SELECT 1 FROM pre_sources WHERE url_norm = ? "
                "LIMIT 1", (url_norm,)).fetchone() is not None:
            nb_doublons += 1
            continue
        if conn.execute(
                "SELECT 1 FROM sources WHERE url_norm = ? "
                "LIMIT 1", (url_norm,)).fetchone() is not None:
            nb_doublons += 1
            continue
        # url_origine : lien EXACT du flux, jamais modifié ensuite
        # (lien Google pour les flux Google actualités)
        url_origine = ((e.get("lien_google") or "").strip()
                       or (e.get("lien_flux") or "").strip() or url_page)
        cur = conn.execute(
            "INSERT OR IGNORE INTO pre_sources "
            "(flux_id, media_id, date_publication_utc, titre, "
            "contenu_rss, url_page, url_origine, url_norm, "
            "copyright, taille_titre_rss, taille_contenu_rss, "
            "date_import_utc, guid) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (flux["flux_id"], media_item,
             date_sql(e["date"] or ts),
             e["titre"], e["contenu"], url_page,
             url_origine, url_norm, copyright_flux,
             len(e["titre"]), len(e["contenu"]), horodatage,
             guid or None))
        if cur.rowcount == 1:
            nb_nouveaux += 1
            # score de détection de chaque NOUVELLE pre-source
            r = scorer_pendant_collecte(
                NLP_SCORING.scorer_pre_source, conn, cur.lastrowid,
                e["titre"], e["contenu"])
            tracer_detection(conn, "pre_source", cur.lastrowid, r,
                             e["titre"],
                             contexte=libelle_flux(media, type_source, url))
        else:
            nb_doublons += 1
            # guid appris plus tard sur une entrée déjà connue ?
            # remplissage rétroactif (jamais d'écrasement)
            if guid:
                conn.execute(
                    "UPDATE pre_sources SET guid = ? "
                    "WHERE flux_id = ? AND url_page = ? "
                    "AND guid IS NULL",
                    (guid, flux["flux_id"], url_page))
        # info doublon inter-flux (même article vu par 2 sources au
        # cours du même passage) : compté, mais 1 ligne par flux reste
        # le modèle (pre-source = détection dans UN flux)
        cle = normaliser_url_article(url_page)
        if cle:
            urls_vues_passage.setdefault(cle, 0)
            urls_vues_passage[cle] += 1

    if nb_non_articles:
        log(f"  [FILTRE URL] {libelle_flux(media, type_source, url)} : "
            f"{nb_non_articles} entrée(s) ignorée(s) (URL non article : "
            f"image, vidéo...)")

    if copyright_flux:
        conn.execute(
            "UPDATE fournisseur_source SET copyright = "
            "COALESCE(NULLIF(copyright, ''), ?), "
            "date_maj_utc = COALESCE(date_maj_utc, ?) WHERE id = ?",
            (copyright_flux, horodatage, flux["media_id"]))

    # ---- stats du flux : fenêtre d'observation RÉELLE ----
    (premier, moyenne_precedente,) = conn.execute(
        "SELECT date_premier_passage_utc, nb_items_moyen_flux "
        "FROM flux WHERE id = ?", (flux["flux_id"],)).fetchone()
    nb_passages = conn.execute(
        "SELECT COALESCE(nb_passages, 0) FROM flux WHERE id = ?",
        (flux["flux_id"],)).fetchone()[0] + 1
    if moyenne_precedente is None:
        moyenne_items = float(len(entrees))
    else:
        totale = (moyenne_precedente * (nb_passages - 1)
                  + len(entrees))
        moyenne_items = totale / nb_passages
    conn.execute(
        "UPDATE flux SET dernier_passage_utc = ?, "
        "nb_passages = ?, "
        "date_premier_passage_utc = COALESCE("
        "date_premier_passage_utc, ?), "
        "nb_items_moyen_flux = ?, date_maj_stats_utc = ? "
        "WHERE id = ?",
        (horodatage, nb_passages, horodatage,
         round(moyenne_items, 2), horodatage, flux["flux_id"]))
    if premier is None:
        premier = horodatage
    # fréquence sur la fenêtre RÉELLE : pre_sources détectées depuis
    # le premier passage / heures réellement écoulées (ne suppose
    # pas que le poller a tourné sans interruption)
    try:
        debut_fenetre = datetime.strptime(premier,
                                          "%Y-%m-%d %H:%M:%S"
                                          ).replace(tzinfo=timezone.utc)
        fenetre_h = (ts - debut_fenetre).total_seconds() / 3600
        # fenêtre MINIMALE : en dessous de 0,5 h réelle d'observation
        # la fréquence serait absurde (premiers passages rapprochés) ;
        # l'ancienne valeur est conservée en attendant assez de recul
        if fenetre_h >= 0.5:
            nb_fenetre = conn.execute(
                "SELECT COUNT(*) FROM pre_sources WHERE flux_id = ? "
                "AND date_import_utc >= ?", (flux["flux_id"],
                                             premier)).fetchone()[0]
            freq = round(nb_fenetre / fenetre_h, 4)
            conn.execute("UPDATE flux SET "
                         "frequence_publication_items_h = ? "
                         "WHERE id = ?", (freq, flux["flux_id"]))
    except ValueError:
        pass

    if resultat["avertissement"]:
        log(f"  [ATTENTION] {libelle_flux(media, type_source, url)} : "
            f"{resultat['avertissement']}", file=sys.stderr)
    resume = (f"  {libelle_flux(media, type_source, url)} : "
              f"{len(entrees)} articles dans le flux, {nb_nouveaux} nouveaux")
    if nb_doublons:
        resume += f" ; {nb_doublons} déjà connus (ignorés)"
    log(resume)
    journaliser_execution(media, url, len(entrees), nb_nouveaux, "ok",
                          type_source=type_source)
    journaliser_lecture(conn, resultat, nb_nouveaux, nb_doublons,
                        len(entrees))
    return nb_nouveaux, nb_doublons, len(entrees), None
