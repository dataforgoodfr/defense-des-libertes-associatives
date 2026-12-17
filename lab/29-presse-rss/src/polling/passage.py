"""Un passage de polling : lecture de tous les flux actifs en parallèle,
intégration des articles, relecture des flux en échec, puis scraping
d'un lot de pages ; synthèses dans le journal."""

import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from commun import base as BASE
from commun import journal as JOURNAL
from ingestion.detection import resume_detection
from polling.base import lire_flux_actifs
from polling.flux import frequences as FREQUENCES
from polling.flux.integration import integrer_resultat, libelle_flux
from polling.flux.lecture import lire_source
from polling.outils import log
from polling.parametres import CONFIG
from polling.scraping.file import rattraper_scraping

# numéro du passage depuis le lancement (traces [PASSAGE n°k] et
# séparateur de fin de passage)
_NUM_PASSAGE = 0


def _integrer(conn, resultat, urls_vues):
    """Intègre un flux lu et valide aussitôt ; base verrouillée :
    annulation, attente et nouvel essai (compteurs d'URL du passage
    remis dans leur état d'avant le flux)."""
    avant = dict(urls_vues)

    def travail():
        urls_vues.clear()
        urls_vues.update(avant)
        return integrer_resultat(conn, resultat, urls_vues)

    return BASE.reessayer_si_verrou(
        conn, travail, f"flux {resultat['flux'].get('url', '')}")


def passage(conn, etat, scraping_actif=False, types_flux=None):
    """Un passage : phase flux (parallèle) -> pre_sources, puis
    scraping optionnel -> sources. Transactions courtes : chaque flux
    intégré est validé aussitôt (aucun verrou tenu pendant la lecture
    réseau des autres flux ni pendant l'attente des reprises) ; base
    verrouillée par un autre programme : l'intégration du flux est
    rejouée (commun/base.py). Une interruption (Ctrl+C, erreur interne)
    n'annule que le flux en cours : ses articles seront redétectés au
    prochain passage, sans doublon (UNIQUE flux_id + url_page). types_flux : ne lire que
    ces types de flux, sans attendre leur échéance (voir
    polling/flux/frequences.py)."""
    global _NUM_PASSAGE
    _NUM_PASSAGE += 1
    numero = _NUM_PASSAGE
    log(f"[PASSAGE n°{numero}] lecture des flux, puis scraping")
    urls_vues = {}
    total_nouveaux = total_doublons = total_articles = 0
    nb_erreurs = nb_avertissements = 0
    erreur_passage = []   # flux en échec de CE passage (reprises)
    try:
        actifs = lire_flux_actifs(conn)
        if not actifs:
            log("  [ATTENTION] aucun flux actif dans la base "
                "(UPDATE flux SET actif = 1 ...)", file=sys.stderr)
            BASE.valider(conn)
            return
        # fréquence propre à chaque type de flux (Google actualités
        # toutes les 4 h...) : seuls les flux à échéance sont lus
        # types_flux (--google, touche g) : ces seuls flux, tout de suite
        sources, reportes = FREQUENCES.flux_a_lire(actifs, types=types_flux)
        if types_flux:
            log(f"  [FLUX] lecture immédiate des seuls flux : "
                f"{', '.join(types_flux)}")
        if reportes:
            log(f"  [FRÉQUENCE] {FREQUENCES.resume_reportes(reportes)}")
        log(f"  [PHASE FLUX + SITEMAPS] interrogation de "
            f"{len(sources)} source(s) active(s)...")
        with ThreadPoolExecutor(max_workers=CONFIG["threads_max"]) as pool:
            futures = {pool.submit(lire_source, s): s for s in sources}
            suivi = JOURNAL.Progression("flux et sitemaps lus", len(futures))
            for fut in as_completed(futures):
                suivi.avancer()
                try:
                    resultat = fut.result()
                except Exception as exc:  # noqa: BLE001 (erreur d'un seul flux isolée, les autres continuent)
                    # erreur inattendue d'UN SEUL flux (ex.
                    # coupure pendant la lecture du corps) : isolée,
                    # journalisée, reprise plus tard ; elle n'annule
                    # pas le passage entier
                    src = futures[fut]
                    log(f"    [ERREUR FLUX] "
                        f"{libelle_flux(src['média'], src.get('type', '?'), src.get('url', ''))} : "
                        f"{type(exc).__name__}: {exc} (flux isolé, "
                        f"le passage continue)", file=sys.stderr)
                    nb_erreurs += 1
                    erreur_passage.append(src)
                    continue
                nvc, dbl, tot, err = _integrer(conn, resultat, urls_vues)
                total_nouveaux += nvc
                total_doublons += dbl
                total_articles += tot
                if err is not None:
                    nb_erreurs += 1
                    erreur_passage.append(resultat["flux"])
                elif resultat.get("avertissement"):
                    nb_avertissements += 1

        # reprises : re-poller les flux en échec sans attendre
        # le passage suivant ; si la connexion est revenue, le batch
        # est sauvé ici, sinon l'erreur est journalisée
        nb_reprises = max(0, CONFIG.get("nb_reprises_par_passage", 2))
        delai_rep = max(0, CONFIG.get("delai_reprise_s", 30))
        for no in range(1, nb_reprises + 1):
            if not erreur_passage:
                break
            log(f"  [REPRISE {no}/{nb_reprises}] "
                f"{len(erreur_passage)} flux en échec : nouvelle "
                f"tentative dans {delai_rep} s...")
            time.sleep(delai_rep)
            a_repris = list(erreur_passage)
            erreur_passage = []
            with ThreadPoolExecutor(
                    max_workers=CONFIG["threads_max"]) as pool:
                futures = {pool.submit(lire_source, s): s
                           for s in a_repris}
                for fut in as_completed(futures):
                    try:
                        resultat = fut.result()
                    except Exception as exc:  # noqa: BLE001 (erreur d'un seul flux isolée, les autres continuent)
                        src = futures[fut]
                        log(f"    [ERREUR FLUX] "
                            f"{libelle_flux(src['média'], src.get('type', '?'), src.get('url', ''))} : "
                            f"{type(exc).__name__}: {exc} (flux "
                            f"isolé, le passage continue)",
                            file=sys.stderr)
                        nb_erreurs += 1
                        erreur_passage.append(src)
                        continue
                    nvc, dbl, tot, err = _integrer(conn, resultat, urls_vues)
                    total_nouveaux += nvc
                    total_doublons += dbl
                    total_articles += tot
                    if err is not None:
                        nb_erreurs += 1
                        erreur_passage.append(resultat["flux"])

        BASE.valider(conn)
        # synthèse puis séparateur de fin de la lecture des flux
        log(f"  [FLUX] bilan : {total_nouveaux} nouvelle(s) pre_source(s), "
            f"{total_doublons} déjà connue(s), {nb_erreurs} flux en erreur")
        JOURNAL.fin_etape("lecture des flux", niveau=2)

        # phase 2 : scraping des pages en attente ; --once et touche
        # « s » : nb_pages_par_passage pages, avec re-scrapes
        # d'enrichissement
        if scraping_actif and CONFIG.get("scraping", {}).get("activer"):
            limite = CONFIG["scraping"].get("nb_pages_par_passage", 20)
            rattraper_scraping(conn, etat, limite=limite)
            BASE.valider(conn)
        elif (CONFIG.get("scraping", {}).get("activer")
              and CONFIG["scraping"].get("pages_par_passage_en_boucle", 0)):
            # en boucle : petit budget de pages par passage, les
            # mieux notées d'abord (pre_sources promues en vague 1),
            # sans re-scrapes d'enrichissement
            _nb_ok, _nb_err = rattraper_scraping(
                conn, etat,
                limite=CONFIG["scraping"]["pages_par_passage_en_boucle"],
                enrichissement=False)
            BASE.valider(conn)

        nb_inter = sum(1 for v in urls_vues.values() if v > 1)
        resume = (f"-> {total_nouveaux} nouvelle(s) pre_source(s), "
                  f"{total_doublons} déjà connue(s), "
                  f"{nb_erreurs} erreur(s), "
                  f"{nb_avertissements} avertissement(s)")
        if nb_inter:
            resume += f" ; {nb_inter} URL(s) vues par plusieurs flux"
        log(resume)
        detection = resume_detection()
        if detection:
            log(detection)
        # séparateur de fin de passage, après sa synthèse
        JOURNAL.fin_etape(f"passage n°{numero}", niveau=1)
    except KeyboardInterrupt:
        conn.rollback()
        log("    [INTERRUPTION] flux en cours annulé (rollback) : ses "
            "articles seront redétectés au prochain passage, sans "
            "doublon ; les flux déjà intégrés sont enregistrés.",
            file=sys.stderr)
        raise
    except Exception as exc:
        conn.rollback()
        log(f"    [ERREUR PASSAGE] {type(exc).__name__}: {exc} : "
            f"fin du passage (étape en cours annulée, flux déjà "
            f"intégrés enregistrés), reprise au prochain passage.",
            file=sys.stderr)
        if BASE.est_verrou(exc):
            log("    base occupée trop longtemps par un autre programme "
                "(rescorage, nettoyage, DBeaver avec une transaction "
                "ouverte ?).", file=sys.stderr)
        if isinstance(exc, OSError):
            log("    l'écriture d'un fichier a échoué : disque ou "
                  "fichier verrouillé (base ouverte dans un autre "
                  "logiciel ? DB Browser ? Fermez-la).",
                file=sys.stderr)
        raise
