"""Filtre de la presse étrangère à la lecture des flux.

Les recherches Google actualités ramènent aussi des articles de médias
belges, suisses, canadiens... L'observatoire ne recense que les cas
survenus en France, couverts par la presse française : ces articles
sont ignorés dès la lecture du flux, AVANT la résolution des liens
Google (économie de requêtes) et avant toute écriture en base (ni
pre_source, ni score, ni nouveau média créé).

Deux passes pour un flux Google actualités :
  1. avant résolution, sur le média annoncé par Google dans l'item
     (<source url="https://www.lesoir.be">Le Soir</source>) ;
  2. après résolution, sur l'URL finale de l'article (items sans
     <source>, ou média renommé).
Pour un flux RSS ou un sitemap (si on l'active pour ces types), seule
l'URL de l'article est examinée.

La règle (domaines, suffixes, noms de médias) est celle du contrôle du
périmètre, scoring/perimetre.presse_etrangere (listes dans
config/lexique_perimetre.toml) : un article qui passerait le filtre
serait de toute façon écarté au scoring. Réglages : section
[presse_etrangere] de config/poller.toml."""

from polling.flux.google_news import est_lien_google
from polling.parametres import CONFIG
from scoring import perimetre as PERIM

# libellé du type de lecture (resultat["type"]) -> clé du réglage
# presse_etrangere.types_flux
CLES_TYPES = {"Google actualités": "google", "Sitemap": "sitemap",
              "Flux RSS": "rss"}


def filtre_actif(type_lecture):
    """True si le filtre s'applique à ce type de lecture (« Google
    actualités », « Sitemap », « Flux RSS »)."""
    cfg = CONFIG.get("presse_etrangere", {})
    if not cfg.get("activer", True):
        return False
    return CLES_TYPES.get(type_lecture, "rss") in cfg.get("types_flux",
                                                          ["google"])


def raison_entree(entree):
    """Raison lisible si l'entrée vient de la presse étrangère, sinon
    ''. Examine le média annoncé par Google (source_url, source_nom)
    puis l'URL de l'article, sauf si c'est encore un lien de
    redirection Google (domaine google, sans information)."""
    raison = PERIM.presse_etrangere(entree.get("source_url") or "",
                                    entree.get("source_nom") or "")
    if raison:
        return raison
    lien = (entree.get("lien") or "").strip()
    if lien and not est_lien_google(lien):
        return PERIM.presse_etrangere(lien)
    return ""


def filtrer(resultat):
    """Retire de resultat["entrees"] les articles de la presse
    étrangère si le filtre est actif pour ce type de flux ; les
    articles retirés sont ajoutés à resultat["presse_etrangere"]
    (liste de (titre, raison)), pour la trace du passage. Peut être
    appelé plusieurs fois sur le même résultat (avant puis après
    résolution des liens Google)."""
    if resultat.get("erreur") or not filtre_actif(resultat.get("type")):
        return resultat
    gardees, ecartees = [], resultat.setdefault("presse_etrangere", [])
    for e in resultat["entrees"]:
        raison = raison_entree(e)
        if raison:
            ecartees.append((e.get("titre") or "", raison))
        else:
            gardees.append(e)
    resultat["entrees"] = gardees
    return resultat


def resume(resultat, nb_exemples=3):
    """« 4 article(s) ignoré(s) : domaine étranger rtbf.be ; ... » ou
    '' si rien n'a été filtré."""
    ecartees = resultat.get("presse_etrangere") or []
    if not ecartees:
        return ""
    raisons = []
    for _, raison in ecartees:
        if raison not in raisons:
            raisons.append(raison)
    texte = " ; ".join(raisons[:nb_exemples])
    if len(raisons) > nb_exemples:
        texte += f" ; {len(raisons) - nb_exemples} autre(s) média(s)"
    return f"{len(ecartees)} article(s) ignoré(s) : {texte}"
