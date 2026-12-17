"""Intégration du résultat d'une lecture de flux : chaque article passe
par l'entrée commune ingestion.pre_sources (dédoublonnage sur l'URL
nettoyée, insertion, score de détection) ; journaux de lecture et
statistiques du flux mis à jour."""

import sys
from datetime import UTC, datetime

from ingestion import pre_sources as PRE_SOURCES
from polling.flux import presse_etrangere as PRESSE
from polling.journaux import (
    journaliser_erreur,
    journaliser_execution,
    journaliser_lecture,
)
from polling.outils import date_sql, log, maintenant, normaliser_url_article
from polling.parametres import CONFIG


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
    creer_medias = CONFIG.get("google_news", {}).get("creer_medias", True)
    contexte = libelle_flux(media, type_source, url)
    for e in entrees:
        url_page = (e["lien"] or "").strip()
        # entrée commune à tous les parsers (ingestion/pre_sources.py) :
        # URL non article ignorée, dédoublonnage global sur l'URL
        # nettoyée, insertion, score de détection et trace.
        # Recherches Google : la pre_source est rattachée au média du
        # domaine de l'URL finale (créé au besoin), sinon reste sur
        # Google ; url_origine garde le lien EXACT du flux (lien Google)
        statut, _ = PRE_SOURCES.ajouter_pre_source(
            conn, url_page, e["titre"], e["contenu"],
            media_id=flux["media_id"], flux_id=flux["flux_id"],
            date_publication=e["date"] or ts,
            url_origine=((e.get("lien_google") or "").strip()
                         or (e.get("lien_flux") or "").strip() or url_page),
            guid=e.get("id"), mention_copyright=copyright_flux,
            media_par_domaine=etat_google,
            creer_media=etat_google and creer_medias,
            origine=type_source, contexte=contexte)
        if statut == PRE_SOURCES.NON_ARTICLE:
            nb_non_articles += 1
            continue
        if statut == PRE_SOURCES.SANS_URL:
            continue
        if statut == PRE_SOURCES.NOUVELLE:
            nb_nouveaux += 1
        else:
            nb_doublons += 1
        # même article vu par plusieurs flux au cours du même passage :
        # compté pour la synthèse du passage
        cle = normaliser_url_article(url_page)
        if cle:
            urls_vues_passage[cle] = urls_vues_passage.get(cle, 0) + 1

    filtre_presse = PRESSE.resume(resultat)
    if filtre_presse:
        log(f"  [PRESSE ÉTRANGÈRE] {libelle_flux(media, type_source, url)} : "
            f"{filtre_presse}")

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
                                          ).replace(tzinfo=UTC)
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
