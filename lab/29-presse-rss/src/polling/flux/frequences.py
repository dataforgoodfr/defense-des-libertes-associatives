"""Fréquence de lecture propre à chaque type de flux.

Le poller fait un passage toutes les intervalle_minutes (15 min par
défaut) ; à chaque passage, il ne lit que les flux arrivés à
échéance. L'échéance d'un flux se calcule sur sa dernière lecture
(flux.dernier_passage_utc, écrite à chaque tentative, réussie ou non)
et sur l'intervalle de son type, réglé dans la section [frequences]
de config/poller.toml :
    google  = 240   recherches Google actualités : toutes les 4 h ;
    rss     = 0     flux RSS : à chaque passage ;
    sitemap = 0     sitemaps : à chaque passage ;
et, pour un flux particulier, par son id : [frequences.par_flux].

Comme les passages tombent toutes les 15 min, une échéance de 240 min
tomberait rarement pile sur un passage : un flux est lu dès qu'il ne
lui manque plus que la moitié d'un intervalle de passage (7 min 30 s),
pour ne pas attendre un passage de plus (4 h 15 au lieu de 4 h).

Lecture immédiate des seules recherches Google actualités, sans
attendre leur échéance : option --google du poller (un passage, puis
arrêt) ou touche g pendant la boucle.

Aucun réglage dans la base : la fréquence se change dans le fichier,
prise en compte au lancement suivant du poller. L'option --tous-flux
du poller lit tous les flux à chaque passage."""

from datetime import UTC, datetime

from polling.flux.google_news import est_flux_google_news
from polling.parametres import CONFIG


def type_frequence(flux):
    """Clé de [frequences] d'un flux : « google », « sitemap » ou
    « rss » (même reconnaissance que polling.flux.lecture.lire_source)."""
    if est_flux_google_news(flux.get("url", "")):
        return "google"
    if (flux.get("type") == "sitemap"
            or "sitemap" in (flux.get("média") or "").lower()):
        return "sitemap"
    return "rss"


def intervalle_minutes(flux):
    """Minutes minimales entre deux lectures du flux (0 = à chaque
    passage) : réglage du flux (par_flux), sinon de son type."""
    cfg = CONFIG.get("frequences", {})
    par_flux = cfg.get("par_flux", {}) or {}
    valeur = par_flux.get(str(flux.get("flux_id")))
    if valeur is None:
        valeur = cfg.get(type_frequence(flux), 0)
    try:
        return max(0.0, float(valeur))
    except (TypeError, ValueError):
        return 0.0


def _date(texte):
    """Date UTC d'une colonne « AAAA-MM-JJ HH:MM:SS », ou None."""
    try:
        return datetime.strptime((texte or "")[:19], "%Y-%m-%d %H:%M:%S"
                                 ).replace(tzinfo=UTC)
    except ValueError:
        return None


def minutes_restantes(flux, maintenant=None):
    """Minutes avant l'échéance du flux (0 ou moins : à lire). Un flux
    jamais lu est toujours à lire."""
    intervalle = intervalle_minutes(flux)
    derniere = _date(flux.get("dernier_passage_utc"))
    if not intervalle or derniere is None:
        return 0.0
    maintenant = maintenant or datetime.now(UTC)
    ecoule = (maintenant - derniere).total_seconds() / 60
    # tolérance : moitié de l'intervalle entre deux passages
    marge = float(CONFIG.get("intervalle_minutes", 15)) / 2
    return intervalle - marge - ecoule


def flux_a_lire(flux_actifs, maintenant=None, types=None):
    """(flux à lire ce passage, [(flux reporté, minutes restantes)]).
    types : liste de types (« google », « rss », « sitemap ») : seuls
    ces flux sont lus, TOUT DE SUITE, échéance ou non (option --google,
    touche g) ; les autres ne sont ni lus ni comptés comme reportés.
    Avec frequences.ignorer (option --tous-flux), tout est à lire."""
    if types:
        return [f for f in flux_actifs if type_frequence(f) in types], []
    if CONFIG.get("frequences", {}).get("ignorer"):
        return list(flux_actifs), []
    a_lire, reportes = [], []
    for flux in flux_actifs:
        reste = minutes_restantes(flux, maintenant)
        if reste > 0:
            reportes.append((flux, reste))
        else:
            a_lire.append(flux)
    return a_lire, reportes


def resume_reportes(reportes):
    """« 3 flux reportés (google : 3, prochain dans 2 h 10 min) » ou ''."""
    if not reportes:
        return ""
    par_type = {}
    for flux, reste in reportes:
        par_type.setdefault(type_frequence(flux), []).append(reste)
    morceaux = []
    for cle, restes in sorted(par_type.items()):
        mini = round(min(restes))
        delai = (f"{mini // 60} h {mini % 60:02d} min" if mini >= 60
                 else f"{mini} min")
        morceaux.append(f"{cle} : {len(restes)}, prochain dans {delai}")
    return f"{len(reportes)} flux pas encore à échéance ({' ; '.join(morceaux)})"
