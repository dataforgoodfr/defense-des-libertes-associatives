# -*- coding: utf-8 -*-
"""Médias qui bloquent le scraping.

Boucle de rétroaction : chaque scraping commence par évaluer, pour
chaque média, ses dernières tentatives (journal_scrapings) ; au-delà
du taux d'échec réglé (config/poller.toml, [scraping.blocage]), le
média est marqué « auto : ... » dans fournisseur_source.blocage_anti_bot
et ses pages sont reportées, sauf une page d'essai par jour ; un essai
réussi lève le blocage. Une valeur saisie à la main n'est jamais
modifiée. Les articles d'un média bloqué restent traités sur le résumé
du flux (pre_source : cas probable, à revoir...)."""

import re
import sys

from collecte.parametres import CONFIG
from collecte.outils import date_sql, log, maintenant


PREFIXE_BLOCAGE_AUTO = "auto :"
_CODE_HTTP = re.compile(r"\b([45]\d\d)\b")


def _code_dominant(diagnostics):
    """Code HTTP le plus fréquent cité dans des diagnostics d'échec
    (« 403 », « 429 »...), sinon le début du diagnostic le plus
    fréquent, sinon ''."""
    codes = [m.group(1) for d in diagnostics if d
             for m in [_CODE_HTTP.search(d)] if m]
    if codes:
        return "HTTP " + max(set(codes), key=codes.count)
    textes = [d[:40] for d in diagnostics if d]
    return max(set(textes), key=textes.count) if textes else ""


def evaluer_blocages(conn, cfg=None):
    """Met à jour le blocage automatique de chaque média d'après ses
    dernières tentatives et retourne {media_id: nom} des médias
    bloqués. Trace [MÉDIA BLOQUÉ] / [MÉDIA DÉBLOQUÉ] à chaque
    changement."""
    cfg = cfg or CONFIG["scraping"].get("blocage", {})
    if not cfg.get("activer", True):
        return {}
    fenetre = max(1, cfg.get("fenetre_tentatives", 20))
    minimum = max(1, cfg.get("min_tentatives", 10))
    seuil = cfg.get("taux_echec_min", 0.8)
    bloques = {}
    medias = conn.execute(
        "SELECT id, nom, COALESCE(blocage_anti_bot, '') FROM fournisseur_source "
        "WHERE id IN (SELECT DISTINCT media_id FROM journal_scrapings "
        "WHERE media_id IS NOT NULL)").fetchall()
    # l'agrégateur Google n'est jamais un site scrapé (ses liens
    # sont résolus vers l'article) : il n'est pas évalué, et un
    # blocage automatique posé sur lui est levé.
    google = {i for (i,) in conn.execute(
        "SELECT id FROM fournisseur_source WHERE domaine_principal LIKE 'news.google.%'")}
    if google:
        conn.execute(
            "UPDATE fournisseur_source SET blocage_anti_bot = NULL WHERE id IN ("
            + ",".join("?" * len(google)) + f") AND blocage_anti_bot LIKE '{PREFIXE_BLOCAGE_AUTO}%'",
            tuple(google))
    medias = [m for m in medias if m[0] not in google]
    for media_id, nom, blocage in medias:
        if blocage and not blocage.startswith(PREFIXE_BLOCAGE_AUTO):
            continue                   # valeur saisie à la main : intouchée
        tentatives = conn.execute(
            "SELECT statut, diagnostic, date_tentative_utc FROM journal_scrapings "
            "WHERE media_id = ? ORDER BY id DESC LIMIT ?",
            (media_id, fenetre)).fetchall()
        echecs = [d for st, d, _ in tentatives if st == "échec"]
        etait_bloque = bool(blocage)
        if etait_bloque:
            # bloqué : levé dès que l'essai le plus récent a réussi
            if tentatives and tentatives[0][0] == "succès":
                conn.execute("UPDATE fournisseur_source SET blocage_anti_bot = NULL, "
                             "date_maj_utc = ? WHERE id = ?",
                             (date_sql(maintenant()), media_id))
                log(f"  [MÉDIA DÉBLOQUÉ] {nom} : l'essai du "
                    f"{tentatives[0][2][:10]} a réussi, scraping normal repris")
            else:
                bloques[media_id] = nom
            continue
        if len(tentatives) >= minimum and len(echecs) / len(tentatives) >= seuil:
            motif = _code_dominant(echecs)
            valeur = (f"{PREFIXE_BLOCAGE_AUTO} {len(echecs)}/{len(tentatives)} échecs"
                      + (f" ({motif})" if motif else "")
                      + f" depuis le {date_sql(maintenant())[:10]}")
            conn.execute("UPDATE fournisseur_source SET blocage_anti_bot = ?, "
                         "date_maj_utc = ? WHERE id = ?",
                         (valeur, date_sql(maintenant()), media_id))
            log(f"  [MÉDIA BLOQUÉ] {nom} : {len(echecs)} échecs sur les "
                f"{len(tentatives)} dernières tentatives"
                + (f" ({motif})" if motif else "")
                + f" — pages reportées, {cfg.get('essais_par_jour', 1)} "
                  "essai(s) par jour", file=sys.stderr)
            bloques[media_id] = nom
    return bloques


def filtrer_medias_bloques(conn, cibles, bloques, essais_par_jour=1):
    """Retire de la file les pages des médias bloqués, sauf leurs
    page(s) d'essai du jour. cibles : tuples (id, url, media_id, nom).
    Retourne (cibles gardées, {nom du média: nb de pages reportées})."""
    if not bloques:
        return cibles, {}
    aujourd_hui = date_sql(maintenant())[:10]
    essais_restants = {}
    for media_id in bloques:
        faits = conn.execute(
            "SELECT COUNT(*) FROM journal_scrapings WHERE media_id = ? "
            "AND date_tentative_utc >= ?", (media_id, aujourd_hui)).fetchone()[0]
        essais_restants[media_id] = max(0, essais_par_jour - faits)
    gardees, reportees = [], {}
    for cible in cibles:
        media_id = cible[2]
        if media_id not in bloques:
            gardees.append(cible)
        elif essais_restants[media_id] > 0:
            essais_restants[media_id] -= 1
            gardees.append(cible)
            log(f"    [ESSAI] {bloques[media_id]} (média bloqué) : page "
                "d'essai du jour")
        else:
            reportees[bloques[media_id]] = reportees.get(bloques[media_id], 0) + 1
    return gardees, reportees
