"""Commandes de contrôle : --check (lecture des flux sans écriture) et
--couverture (jours et tranches horaires lus par média, d'après
journal_lectures)."""

import csv
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from polling.base import lire_flux_actifs
from polling.flux import presse_etrangere as PRESSE
from polling.flux.google_news import edition_francaise, est_flux_google_news
from polling.flux.lecture import lire_source
from polling.outils import log
from polling.parametres import CONFIG, JOURS_SEMAINE


def _tranches_compactes(heures):
    """[0, 1, 2, 7] -> '00h-02h, 07h'."""
    heures = sorted(heures)
    if not heures:
        return ""
    blocs, debut, prec = [], heures[0], heures[0]
    for h in heures[1:]:
        if h == prec + 1:
            prec = h
            continue
        blocs.append((debut, prec))
        debut = prec = h
    blocs.append((debut, prec))
    return ", ".join(f"{a:02d}h" if a == b else f"{a:02d}h-{b:02d}h"
                     for a, b in blocs)


def _jour_semaine(date_str):
    try:
        return JOURS_SEMAINE[datetime.fromisoformat(date_str).weekday()]
    except (ValueError, IndexError):
        return "?"


def afficher_couverture(conn):
    """Mesure la couverture du polling d'après journal_lectures.

    Une ligne par fournisseur : jours observés, jours complets
    (24 tranches horaires UTC couvertes), passages en erreur,
    flux RSS / sitemaps traités (flux distincts vus dans le
    journal), tranches jamais couvertes. Seuls les passages
    « succès » couvrent (une erreur n'a rien collecté). Conseils
    globaux puis détail jour/fournisseur écrit dans
    monitoring/couverture_fournisseurs.csv. Retourne 0, ou 1 si
    le journal est vide."""
    lignes = conn.execute(
        "SELECT jl.date_tentative_utc, jl.statut, jl.media_id, "
        "jl.flux_id, fs.nom, f.type, jl.nb_items, jl.nb_nouveaux "
        "FROM journal_lectures jl "
        "LEFT JOIN fournisseur_source fs ON fs.id = jl.media_id "
        "LEFT JOIN flux f ON f.id = jl.flux_id").fetchall()
    if not lignes:
        log("Aucune ligne dans journal_lectures : lancez d'abord le "
            "polling (--once) puis réessayez.", file=sys.stderr)
        return 1

    passages, erreurs = {}, {}
    couverture = {}      # fournisseur -> date -> {heures UTC couvertes}
    membres = {}         # fournisseur -> 'Flux RSS'/'Sitemap' -> {flux_id}
    tot_items = tot_nouveaux = tot_succes = 0
    for (date_t, statut, media_id, flux_id, nom, type_flux, nb_items,
         nb_nouveaux) in lignes:
        media = nom or (f"fournisseur #{media_id}" if media_id else "?")
        date = (date_t or "")[:10]
        if not date:
            continue
        passages[media] = passages.get(media, 0) + 1
        if flux_id is not None:
            libelle = "Sitemap" if type_flux == "sitemap" else "Flux RSS"
            membres.setdefault(media, {}).setdefault(
                libelle, set()).add(flux_id)
        if statut == "succès":
            tot_succes += 1
            tot_items += nb_items or 0
            tot_nouveaux += nb_nouveaux or 0
            try:
                heure = int((date_t or "")[11:13])
            except ValueError:
                continue
            couverture.setdefault(media, {}).setdefault(
                date, set()).add(heure)
        else:
            erreurs[media] = erreurs.get(media, 0) + 1

    medias = sorted(passages)
    log(f"[COUVERTURE] {len(medias)} fournisseur(s), "
        f"{len(lignes)} passage(s) dont {tot_succes} succès "
        f"({tot_items} items, {tot_nouveaux} nouvelles pre-sources) "
        f"(tranches horaires en UTC)")
    lignes_sortie = []
    for media in medias:
        jours = couverture.get(media, {})
        complets = sorted(d for d, hs in jours.items() if len(hs) == 24)
        heures_couvertes = set()
        for hs in jours.values():
            heures_couvertes |= hs
        jamais = sorted(set(range(24)) - heures_couvertes)
        nb_err = erreurs.get(media, 0)
        noms = membres.get(media, {})
        nb_rss = len(noms.get("Flux RSS", ()))
        nb_sm = len(noms.get("Sitemap", ()))
        traite_rss = f"oui ({nb_rss} flux)" if nb_rss else "non"
        traite_sm = f"oui ({nb_sm} sitemap)" if nb_sm else "non"
        resume = (f"  {media} : {len(jours)} jour(s) observé(s), "
                  f"{len(complets)} complet(s), "
                  f"{nb_err}/{passages[media]} passage(s) en erreur ; "
                  f"Traité Flux RSS : {traite_rss} ; "
                  f"Traité Sitemap : {traite_sm}")
        if jours:
            manquantes_moy = (sum(24 - len(hs) for hs in jours.values())
                              / len(jours))
            resume += f" ; {manquantes_moy:.1f} tranche(s)/jour en moyenne"
        if jamais:
            resume += (f" ; tranches jamais couvertes : "
                       f"{_tranches_compactes(jamais)}")
        log(resume)
        for date in sorted(jours):
            hs = jours[date]
            manquantes = sorted(set(range(24)) - hs)
            lignes_sortie.append([media, date, _jour_semaine(date),
                                  _tranches_compactes(hs),
                                  len(manquantes),
                                  _tranches_compactes(manquantes),
                                  traite_rss, traite_sm])

    # conseils globaux : tranches couvertes par peu de fournisseurs,
    # jours de semaine jamais observés par personne
    faibles = [h for h in range(24)
               if sum(1 for m in medias
                      if any(h in hs
                             for hs in couverture.get(m, {}).values()))
               < len(medias)]
    jours_vus = {_jour_semaine(d)
                 for m in medias for d in couverture.get(m, {})}
    manquants_semaine = [j for j in JOURS_SEMAINE if j not in jours_vus]
    log("\n  [CONSEILS]")
    if faibles:
        log(f"    tranches horaires non couvertes par tous les "
            f"fournisseurs : {_tranches_compactes(faibles)} -> "
            f"lancez le polling sur ces heures pour compléter")
    if manquants_semaine:
        log(f"    jours de semaine jamais observés : "
            f"{', '.join(manquants_semaine)} -> lancez le polling "
            f"ces jours-là")
    if not faibles and not manquants_semaine:
        log("    couverture complète : toutes les tranches horaires "
            "et tous les jours observés sont couverts")

    dossier = CONFIG.get("dossier_monitoring", "monitoring")
    os.makedirs(dossier, exist_ok=True)
    chemin_sortie = CONFIG["fichier_csv_couverture"]
    with open(chemin_sortie, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Fournisseur", "date (UTC)", "jour semaine",
                    "tranches couvertes (UTC)",
                    "nb tranches manquantes",
                    "tranches manquantes (UTC)",
                    "Traité Flux RSS", "Traité Sitemap"])
        w.writerows(lignes_sortie)
    log(f"\n  Détail par jour et par fournisseur : {chemin_sortie}")
    return 0


def verifier_flux(conn):
    """--check : lit chaque flux actif une fois, sans rien écrire en
    base, et affiche ce qui répond ou non. Retourne 0, ou 1 si un flux
    est en erreur ou s'il n'y a aucun flux actif."""
    sources = lire_flux_actifs(conn)
    if not sources:
        log("[ECHEC] aucun flux actif dans la base.", file=sys.stderr)
        return 1
    log(f"Pré-vérification de {len(sources)} flux actifs "
        f"(retries={CONFIG['retries']}, "
        f"timeout={CONFIG['timeout_http']} s, "
        f"threads={CONFIG['threads_max']})...\n")
    ok = echecs = vides = 0
    with ThreadPoolExecutor(max_workers=CONFIG["threads_max"]) as pool:
        resultats = [pool.submit(lire_source, s) for s in sources]
        for fut in as_completed(resultats):
            r = fut.result()
            media = r["flux"]["média"]
            if r["erreur"]:
                echecs += 1
                log(f"  [ECHEC] {media:<40} "
                    f"{r['erreur'].diagnostic}")
                log(f"          URL : {r['flux']['url']}")
            elif not r["entrees"]:
                vides += 1
                log(f"  [VIDE]  {media:<40} {r['avertissement']}")
            else:
                ok += 1
                log(f"  [OK]    {media:<40} {len(r['entrees'])} articles"
                    + (f" ; presse étrangère : {PRESSE.resume(r)}"
                       if PRESSE.resume(r) else ""))
            url = r["flux"].get("url", "")
            if est_flux_google_news(url) and not edition_francaise(url):
                log(f"          [ÉDITION GOOGLE] ajouter "
                    f"« hl=fr&gl=FR&ceid=FR:fr » à l'URL pour l'édition "
                    f"France : {url}")
    log(f"\nBilan : {ok} OK, {vides} vides, {echecs} "
        f"en échec sur {len(sources)} sources")
    if echecs:
        log("Les erreurs réseau transitoires n'empêchent pas le "
              "polling des autres flux ; un flux durablement en échec "
              "peut être désactivé : UPDATE flux SET actif = 0, "
              "a_retravailler = 1, notes_probleme = '...' "
              "WHERE id = ...;")
        return 1
    log("Tous les flux actifs répondent : vous pouvez lancer le "
          "polling.")
    return 0
