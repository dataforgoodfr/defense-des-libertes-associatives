"""File de scraping : choix des pages à scraper et exécution.

Ordre : articles prioritaires (cas possibles, à compléter par leur
page), pages à re-scraper, puis les articles pas encore scorés (score
de détection coupé) ; articles écartés par le score et pages
abandonnées hors file ; médias bloqués reportés."""

import os
import re
import sys
import time
import urllib.parse
from datetime import timedelta

from commun import base as BASE
from commun import journal as JOURNAL
from commun.dates import date_sql, maintenant
from ingestion.sources import lier_sources_existantes
from polling.flux.google_news import est_lien_google
from polling.flux.liens_google import preparer_liens_google
from polling.outils import log, media_normalise, normaliser_url_article
from polling.parametres import CONFIG
from polling.scraping import scraper as sources
from polling.scraping.blocages import evaluer_blocages, filtrer_medias_bloques
from polling.scraping.pages import url_exclue_scraping


def alterner_medias(candidats, media_de):
    """Réordonne une file déjà triée par priorité pour ne pas
    prendre deux fois de suite le même média : à chaque rang, le
    premier candidat (le plus prioritaire) d'un AUTRE média que le
    précédent ; s'il n'y en a plus, la file reprend dans l'ordre."""
    restants = list(candidats)
    resultat = []
    precedent = object()
    while restants:
        # premier candidat d'un autre média que le précédent, sinon le premier
        i = next((k for k, c in enumerate(restants)
                  if media_de(c) != precedent), 0)
        candidat = restants.pop(i)
        resultat.append(candidat)
        precedent = media_de(candidat)
    return resultat


def derniers_scores_v2(conn):
    """{pre_source_id: (dernier score de détection, décision)} lus sur
    les pre_sources scorées (score_detection, cas_possible) : décision
    « retenir » (cas possible) ou « écarter »."""
    return {i: (score, "retenir" if possible == 1 else "écarter")
            for i, score, possible in conn.execute(
                "SELECT id, score_detection, cas_possible FROM pre_sources "
                "WHERE cas_possible IS NOT NULL")}


def selection_pre_sources_a_scrap(conn, limite=None, media_filtre=None,
                                  prioritaire=None):
    """Pre_sources non scrapées, sans URL exclue, sans doublon d'URL
    normalisée ; les URLs déjà dans sources sont liées (pas scrapées à
    nouveau). Ordre (scraping.ordre = "score", défaut) : meilleurs
    scores v2 d'abord, en alternant les médias, pre_sources « écarter »
    ignorées (scraping.ignorer_ecartees) ; scraping.ordre = "roulement"
    : ROULEMENT par média (A,B,C,A,B,C...), les plus
    récentes de chaque média d'abord. prioritaire :
    None = toutes, True = uniquement les pre_sources.prioritaire = 1
    (vague 1), False = uniquement les autres (vague 3). Retourne
    (a_scraper, nb_deja_scrapees_liees)."""
    cfg = CONFIG["scraping"]
    medias_cfg = cfg.get("medias", [])
    condition = ""
    if prioritaire is True:
        condition = " AND COALESCE(p.prioritaire, 0) = 1"
    elif prioritaire is False:
        condition = " AND COALESCE(p.prioritaire, 0) = 0"
    candidats = conn.execute(
        "SELECT p.id, p.url_page, p.media_id, m.nom, "
        "p.date_import_utc FROM pre_sources p "
        "JOIN fournisseur_source m ON m.id = p.media_id "
        "WHERE p.source_id IS NULL AND p.url_page != ''"
        + condition +
        " ORDER BY p.date_import_utc DESC, p.id DESC").fetchall()
    sources_existantes = {normaliser_url_article(u)
                          for (u,) in conn.execute(
                              "SELECT url FROM sources").fetchall()}
    # dernier score v2 et décision de chaque pre_source
    scores_v2 = derniers_scores_v2(conn)
    ignorer = cfg.get("ignorer_ecartees", True)
    a_scrap_vus, a_scrap_lies = [], 0
    vues = set()
    par_media = {}      # media_id -> candidats (récents d'abord)
    for p_id, url_page, media_id, nom, _ in candidats:
        if url_exclue_scraping(url_page, cfg):
            continue
        if ignorer and scores_v2.get(p_id, (None, ""))[1] == "écarter":
            continue          # décision v2 « écarter » : pas de scraping
        if media_filtre and nom != media_filtre:
            continue
        if medias_cfg and media_normalise(nom) not in [
                media_normalise(m) for m in medias_cfg]:
            continue
        cle = normaliser_url_article(url_page)
        if not cle or cle in vues:
            continue
        if cle in sources_existantes:
            continue          # déjà scrapée : sera liée, pas scrapée
        vues.add(cle)
        par_media.setdefault(media_id, []).append(
            (p_id, url_page, media_id, nom))
    if cfg.get("ordre", "score") == "score":
        # meilleurs scores v2 d'abord (les plus récentes à score
        # égal) ; une pre_source pas encore notée passe en dernier
        tous = [c for file_m in par_media.values() for c in file_m]
        rang = {c[0]: i for i, c in enumerate(tous)}   # récents d'abord

        def cle(candidat):
            score = scores_v2.get(candidat[0], (None, ""))[0]
            return (-(score if score is not None else -1), rang[candidat[0]])
        # meilleurs scores d'abord, mais jamais deux pages du
        # même média à la suite quand un autre média attend
        a_scrap_vus = alterner_medias(sorted(tous, key=cle),
                                      lambda c: c[2])
        par_media = {}
    # ROULEMENT : panel représentatif, on alterne d'un média
    # à l'autre (un média par tour) au lieu de vider un média à la
    # suite ; dans chaque média, les plus récentes d'abord
    medias_a_prendre = list(par_media)
    while medias_a_prendre:
        for media_courant in list(medias_a_prendre):
            a_scrap_vus.append(
                par_media[media_courant].pop(0))
            if not par_media[media_courant]:
                medias_a_prendre.remove(media_courant)
    # liens purs pour les URLs déjà scrapées (au fil de l'eau)
    liables = [p for p in candidats
               if normaliser_url_article(p[1]) in sources_existantes]
    if liables:
        # liens purs (aucun scraping) : le nombre de liens créés se
        # mesure par différence de pre_sources non scrapées
        nb_avant = conn.execute(
            "SELECT COUNT(*) FROM pre_sources "
            "WHERE source_id IS NULL").fetchone()[0]
        lier_sources_existantes(conn)
        nb_apres = conn.execute(
            "SELECT COUNT(*) FROM pre_sources "
            "WHERE source_id IS NULL").fetchone()[0]
        a_scrap_lies = nb_avant - nb_apres
    if limite is not None and limite >= 0:
        a_scrap_vus = a_scrap_vus[:limite]
    return a_scrap_vus, a_scrap_lies


def selection_sources_a_rescraper(conn, limite=None, media_filtre=None):
    """Sources marquées a_rescraper = 1 (vague 2), en ROULEMENT
    par média comme le reste. Retourne une liste
    (source_id, url, media_id, nom_media)."""
    cfg = CONFIG["scraping"]
    medias_cfg = cfg.get("medias", [])
    candidats = []
    for s_id, url_s, media_id, nom in conn.execute(
            "SELECT s.id, s.url, s.media_id, m.nom FROM sources s "
            "JOIN fournisseur_source m ON m.id = s.media_id "
            "WHERE COALESCE(s.a_rescraper, 0) = 1 "
            "ORDER BY s.date_scraping_utc").fetchall():
        if url_exclue_scraping(url_s, cfg):
            continue
        if media_filtre and nom != media_filtre:
            continue
        if medias_cfg and media_normalise(nom) not in [
                media_normalise(m) for m in medias_cfg]:
            continue
        candidats.append((s_id, url_s, media_id, nom))
    candidats = _roulement(candidats)
    if limite is not None and limite >= 0:
        candidats = candidats[:limite]
    return candidats


def _roulement(candidats):
    """Entrelace les candidats par média (A,B,C,A,B,C...), l'ordre
    initial est préservé au sein de chaque média."""
    par_media = {}
    for t in candidats:
        par_media.setdefault(t[2], []).append(t)
    resultats = []
    while par_media:
        for m in list(par_media):
            file_m = par_media[m]
            resultats.append(file_m.pop(0))
            if not file_m:
                del par_media[m]
    return resultats


def rescrapes_enrichissement(conn, etat):
    """Re-scrape NON prioritaire : un petit quota de sources
    DÉJÀ scrapées mais sans identification complète (url_canonique
    NULL), en roulement par média pour un panel représentatif, jamais
    en séquence sur un seul média. Chaque source au plus 1 fois par
    7 jours (toute tentative récente l'exclut). Retourne (nb_ok,
    nb_err)."""
    quota = CONFIG["scraping"].get("nb_rescrapes_enrichissement", 5)
    if not quota:
        return 0, 0
    cibles = conn.execute(
        "SELECT s.id, s.url, s.media_id, m.nom FROM sources s "
        "JOIN fournisseur_source m ON m.id = s.media_id "
        "WHERE s.url_canonique IS NULL AND s.disparu_utc IS NULL "
        "AND NOT EXISTS (SELECT 1 FROM journal_scrapings js "
        "  WHERE js.url = s.url AND js.date_tentative_utc >= ?) "
        "ORDER BY s.date_scraping_utc",
        (date_sql(maintenant() - timedelta(days=7)),)).fetchall()
    if not cibles:
        return 0, 0
    # roulement inter-médias : on prend 1 source par média à chaque
    # tour, jusqu'au quota (panel représentatif, pas de séquencage)
    alternance = _roulement(cibles)[:quota]
    nb = len(alternance)
    media_restants = len({m for _s, _u, m, _n in alternance})
    log(f"  [ENRICHISSEMENT] re-scrape de {nb} source(s) sans "
        f"URL canonique ({media_restants} média(s), roulement "
        f"alterné, max 1 tentative/7 j par source)...")
    nb_ok = nb_err = 0
    for _s_id, url_s, media_id, nom in alternance:
        try:
            ok = sources.scraper_vers_source(conn, url_s, media_id=media_id,
                                     media_nom=nom, etat=etat)
        except Exception as exc:  # noqa: BLE001 (erreur d'une page isolée, le scraping continue)
            if BASE.est_verrou(exc):
                conn.rollback()   # base occupée : page reprise au passage suivant
            log(f"    [ERREUR ENRICHISSEMENT] {nom} : "
                f"{type(exc).__name__}: {exc}", file=sys.stderr)
            ok = False
        # chaque page validée, réussie ou non : pas de transaction
        # ouverte pendant l'accès réseau et la pause de la page suivante
        BASE.valider(conn)
        if ok:
            nb_ok += 1
        else:
            nb_err += 1
    return nb_ok, nb_err


# bilan du dernier appel à rattraper_scraping : pages
# prévues et pages en attente (le rattrapage entre deux passages
# s'arrête quand la file est vide)
DERNIER_SCRAPING = {"prevues": 0, "en_attente": 0}


def rattraper_scraping(conn, etat, limite=None, media_filtre=None,
                       enrichissement=True, echeance=None, arreter=None):
    """Scrape selon la file de scraping, DANS L'ORDRE :
    1. PRIORITAIRES (pre_sources.prioritaire = 1 non scrapées : cas
       possibles à compléter par leur page),
    2. À RE-SCRAPER (sources.a_rescraper = 1),
    3. les AUTRES (pre_sources non scrapées, meilleurs scores v2
       d'abord, médias alternés) ; puis re-scrapes d'enrichissement
    (non prioritaires). Le plafond `limite` s'applique à l'ensemble
    des vagues 1-3. Un re-scrape réussi solde l'a_rescraper (retombe
    à 0). Utilisé par --once, --scrape-en-attente, touche « s », et
    à chaque passage en boucle. Retourne (nb_ok, nb_err).

    La file complète (trois vagues) est construite AVANT de
    scraper : les médias bloqués sont retirés une seule fois, le
    plafond est appliqué, et chaque page est annoncée avec son rang
    dans le total réel : [SCRAPING 3/20]. Fin : bilan [SCRAPING] et
    séparateur de fin d'étape.

    echeance (horodatage time.time) et arreter (fonction
    sans argument) arrêtent la file avant la page suivante : utilisés
    par le rattrapage entre deux passages."""
    nb_ok = nb_err = 0
    debut = time.monotonic()
    # médias qui bloquent : évalués avant chaque scraping
    cfg_blocage = CONFIG["scraping"].get("blocage", {})
    bloques = evaluer_blocages(conn, cfg_blocage)

    liens_premiers = lier_sources_existantes(conn)
    if liens_premiers:
        log(f"  [LIAISON] {liens_premiers} pre_source(s) d'URL "
            f"déjà scrapée(s) liée(s) sans nouveau scraping")
    ordre = ("meilleurs scores d'abord, médias alternés"
             if CONFIG["scraping"].get("ordre", "score") == "score"
             else "roulement entre les médias, plus récentes d'abord")
    # vagues : (numéro, libellé, cibles, cibles avec pre_source ?)
    # cibles : tuples (id, url, media_id, nom) ; id = pre_source pour
    # les vagues 1 et 3, source pour la vague 2
    a_prio, _ = selection_pre_sources_a_scrap(
        conn, limite=None, media_filtre=media_filtre, prioritaire=True)
    a_rescraper = selection_sources_a_rescraper(
        conn, limite=None, media_filtre=media_filtre)
    a_faire, _ = selection_pre_sources_a_scrap(
        conn, limite=None, media_filtre=media_filtre, prioritaire=False)
    # liens Google encore en url_page : résolus avant
    # scraping, jamais scrapés tels quels ; une source à re-scraper
    # dont l'URL est un lien Google n'est pas re-scrapée (nettoyage :
    # nettoyage/corriger_presources_google.py)
    # plafond de résolutions par appel : celui du lot quand
    # la file est plafonnée (rattrapage), pour que les liens Google ne
    # prennent pas tout le temps du lot
    plafond_google = (min(limite, CONFIG.get("google_news", {}).get(
        "max_a_resoudre_par_passage", 60)) if limite else None)
    a_prio = preparer_liens_google(conn, a_prio, plafond_google, etat)
    a_faire = preparer_liens_google(conn, a_faire, plafond_google, etat)
    a_rescraper = [c for c in a_rescraper if not est_lien_google(c[1])]
    # pages ABANDONNÉES (trop d'échecs, etat["pages_en_erreur"])
    # retirées de la file : elles occupaient chaque lot sans rien
    # scraper ; pages déjà en échec (pas encore abandonnées) placées
    # après les autres
    erreurs = (etat or {}).get("pages_en_erreur", {})
    abandonnees = 0

    def trier(cibles):
        nonlocal abandonnees
        gardees, en_echec = [], []
        for c in cibles:
            info = erreurs.get(c[1]) or {}
            if info.get("abandonne"):
                abandonnees += 1
            elif info.get("echecs"):
                en_echec.append(c)
            else:
                gardees.append(c)
        return gardees + en_echec

    a_prio, a_rescraper, a_faire = trier(a_prio), trier(a_rescraper), trier(a_faire)
    if abandonnees:
        log(f"  [SCRAPING] {abandonnees} page(s) abandonnée(s) (trop d'échecs) "
            "laissée(s) hors de la file")
    vagues = [
        (1, "pre_source(s) PRIORITAIRE(s) (cas possibles à compléter "
            "par leur page)", a_prio, True),
        (2, "source(s) à RE-SCRAPER (a_rescraper)", a_rescraper, False),
        (3, f"page(s) à scraper ({ordre})", a_faire, True),
    ]
    # file unique dans l'ordre des vagues ; médias bloqués retirés
    # (sauf l'essai du jour) AVANT le plafond, pour que le budget
    # serve à des pages réellement tentées
    file = [(num, cible, avec_pre) for num, _, cibles, avec_pre in vagues
            for cible in cibles]
    gardees, reportees_total = filtrer_medias_bloques(
        conn, [c for _, c, _ in file], bloques,
        cfg_blocage.get("essais_par_jour", 1))
    gardees_ids = {id(c) for c in gardees}       # mêmes objets tuples
    file = [e for e in file if id(e[1]) in gardees_ids]
    disponibles = len(file)
    if limite is not None and limite >= 0:
        file = file[:limite]
    total = len(file)
    if not total:
        log("  [SCRAPING] aucune page à scraper : tout est scrapé, lié "
            "ou écarté")
    else:
        log(f"  [SCRAPING] {total} page(s) à scraper"
            + (f" sur {disponibles} en attente (plafond {limite})"
               if disponibles > total else ""))
    suivi = JOURNAL.Progression("pages scrapées", total,
                                pas_pct=10, intervalle_s=60)
    vague_courante = None
    interrompu = False
    for rang, (num, cible, avec_pre) in enumerate(file, 1):
        if (echeance is not None and time.time() >= echeance) or (
                arreter is not None and arreter()):
            log(f"  [SCRAPING] interrompu avant la page {rang}/{total} "
                "(prochain passage proche ou touche du menu)")
            interrompu = True
            break
        if num != vague_courante:
            vague_courante = num
            libelle = next(v[1] for v in vagues if v[0] == num)
            dans_file = sum(1 for e in file if e[0] == num)
            log(f"  [VAGUE {num}/3] {dans_file} {libelle}")
        suivi.avancer()
        if avec_pre:
            _p_id, url_page, media_id, nom = cible
        else:
            _p_id = None
            _s_id, url_page, media_id, nom = cible
        log(f"  [SCRAPING {rang}/{total}] {nom} : {url_page}")
        try:
            ok = sources.scraper_vers_source(
                conn, url_page, media_id=media_id, media_nom=nom,
                provenance="polling", etat=etat, pre_source_id=_p_id)
        except Exception as exc:  # noqa: BLE001 (erreur d'une page isolée, le scraping continue)
            if BASE.est_verrou(exc):
                conn.rollback()   # base occupée : page reprise au passage suivant
            log(f"    [ERREUR SCRAPING INATTENDUE] {nom} : "
                f"{type(exc).__name__}: {exc}", file=sys.stderr)
            ok = False
        # chaque page validée, réussie ou non : pas de transaction
        # ouverte pendant l'accès réseau et la pause de la page suivante
        BASE.valider(conn)
        if ok:
            nb_ok += 1
        else:
            nb_err += 1
    suivi.terminer(f"{nb_ok} réussie(s), {nb_err} échec(s)")

    # ---- re-scrapes d'ENRICHISSEMENT (non prioritaires) ----
    if media_filtre is None and enrichissement:
        nb_ok_e, nb_err_e = rescrapes_enrichissement(conn, etat)
        nb_ok += nb_ok_e
        nb_err += nb_err_e
    if bloques:
        log(f"  [MÉDIAS BLOQUÉS] {len(bloques)} média(s) : "
            + ", ".join(f"{nom} ({reportees_total.get(nom, 0)} page(s) reportée(s))"
                        for nom in sorted(bloques.values())))
    restantes = disponibles - (nb_ok + nb_err if interrompu else total)
    DERNIER_SCRAPING.update(prevues=total, en_attente=max(0, restantes))
    log(f"  [SCRAPING] bilan : {nb_ok} page(s) réussie(s), {nb_err} échec(s)"
        f" en {JOURNAL.duree_lisible(time.monotonic() - debut)}"
        + (f" ; {restantes} page(s) restent en attente" if restantes > 0 else ""))
    JOURNAL.fin_etape("scraping", niveau=2)
    return nb_ok, nb_err


def site_de(url):
    """Site d'une URL (domaine sans « www. ») : clé de l'alternance."""
    return urllib.parse.urlsplit(url).netloc.lower().removeprefix("www.")


def repartir_par_site(urls):
    """URLs réparties par tours : à chaque tour, une page de chaque site
    qui en a encore, les sites les plus chargés en premier ; l'ordre du
    fichier est gardé à l'intérieur d'un site. Entre deux pages d'un
    même site passent les pages des autres sites (au lieu d'attendre
    l'écart minimal entre deux pages d'un site) ; seul le site le plus
    chargé peut finir seul."""
    par_site = {}
    for url in urls:
        par_site.setdefault(site_de(url), []).append(url)
    files = sorted(par_site.values(), key=len, reverse=True)
    return [f[tour] for tour in range(len(files[0]) if files else 0)
            for f in files if tour < len(f)]


def scraper_urls_directes(conn, urls, media=None, etat=None):
    """Scrape des URLs saisies (--urls, --urls-fichier, touche « u »)
    directement en sources (provenance 'urls_manuels' pour une page
    nouvelle ; une source existante garde la sienne). URL en double
    retirées ; file répartie par SITE (repartir_par_site) : un fichier
    trié par id enchaînerait les pages d'un même site, chacune attendant
    l'écart minimal entre deux pages d'un site (delai_min_meme_site_s,
    20 s)."""
    nb_ok = nb_err = 0
    propres = []
    for url in urls:
        url = (url or "").strip()
        if not url:
            continue
        if not re.match(r"^https?://", url, re.I) \
                and not os.path.exists(url):
            url = "https://" + url
        if url not in propres:
            propres.append(url)
    file = repartir_par_site(propres)
    total = len(file)
    if total > 1:
        log(f"  [URLS] {total} page(s) sur {len(set(map(site_de, file)))} "
            "site(s), une page par site à tour de rôle")
    for rang, url in enumerate(file, 1):
        if total > 1:
            log(f"  [URL {rang}/{total}] {url[:100]}")
        try:
            media_nom = (media or "").strip() or None
            ok = sources.scraper_vers_source(conn, url, media_id=None,
                                     media_nom=media_nom or "",
                                     provenance="urls_manuels",
                                     etat=etat)
        except Exception as exc:  # noqa: BLE001 (erreur d'une page isolée, le scraping continue)
            if BASE.est_verrou(exc):
                conn.rollback()   # base occupée : page reprise au passage suivant
            log(f"  [ERREUR URL] {url[:80]} : {type(exc).__name__}: "
                f"{exc}", file=sys.stderr)
            ok = False
        # chaque page validée, réussie ou non : pas de transaction
        # ouverte pendant l'accès réseau et la pause de la page suivante
        BASE.valider(conn)
        if ok:
            nb_ok += 1
        else:
            nb_err += 1
    log(f"-> {nb_ok} page(s) scrapée(s), {nb_err} en erreur")
    return nb_ok, nb_err
