# -*- coding: utf-8 -*-
"""
Import CSV -> SQLite « libertés culturelles » (v3 du modèle).

Crée la base unique et reprend l'historique des CSV du poller_sources.py
(format v24+). À exécuter UNE FOIS, depuis le dossier projet (celui qui
contient output/ et monitoring/), une fois les CSV sauvegardés ailleurs.

RÈGLES ACTÉES :
- articles_presources.csv  -> medias + flux + pre_sources
- sources_parsees.csv      -> sources (provenance 'urls_manuels')
- pages_presources.csv     -> sources (provenance 'polling')
- stats_presources.csv     -> stats de rotation agrégées -> flux
- champs ÉCARTÉS (commune(s), acteur(s), action, événement) : NON
  importés, aucune sauvegarde (les CSV d'origine font foi)
- TOUS les autres champs sont reportés, y compris :
  * « score pre-source » / « critères pre-source » (articles)
  * « score cas » / « critères cas » (pages)
    -> table scores, moteur_version 'poller_v36', avec la date du
    dernier scoring ; les lignes éliminées par dédoublonnage y
    participent aussi (historique des re-scrapings conservé)
  * « flag cas réel », dates, copyright, tailles, statuts
- v2 :
  * medias.categorie (National / Régional / Autre) : affectée par un
    référentiel intégré + heuristiques domaine (les médias du
    poller_2026-11.log déjà classés) ; à ajuster ensuite à la main
  * medias.copyright : la mention © (une par ligne d'article dans le
    CSV) est remontée au niveau du média ; pre_sources.copyright
    conserve la valeur ligne par ligne
  * flux.a_retravailler + flux.notes_probleme : posés par --log
    (analyse du log du poller : erreurs flux/sitemap, timeouts) ;
    les médias en HTTP 403 reçoivent blocage_anti_bot
  * flux.nb_passages + flux.date_premier_passage_utc : NULL à l'import ;
    ils seront remplis par le futur poller SQLite pour des fréquences
    calculées sur la fenêtre réellement observée (polling
    intermittent = fréquences actuelles SURÉVALUÉES, cf. le calcul
    nb/(nb_polls*intervalle) du poller actuel)
- sources dédoublonnées par URL : le scraping le plus récent gagne
  (égalité -> la ligne avec du contenu)
- pre_sources dédoublonnées par (flux, URL page) : la DERNIÈRE ligne du
  CSV gagne (plus récente / plus complète)
- liens pre_source -> source établis par URL en fin d'import
- orientations : référentiel libellé + famille (16 libellés, v2.2) ;
  sur une base existante, appliquez --orientations-seul (idempotent)
- refus d'écraser une base existante (sauf --recommencer)

Usage :

    python import_csv_vers_sqlite.py                    # défauts
    python import_csv_vers_sqlite.py --db mabase.db
    python import_csv_vers_sqlite.py --recommencer      # écrase la base
    python import_csv_vers_sqlite.py --version
    python import_csv_vers_sqlite.py --log poller_2026-11.log
    python import_csv_vers_sqlite.py --log-seul --log poller_2026-11.log
    python import_csv_vers_sqlite.py --orientations-seul

Aucune dépendance externe : bibliothèque standard uniquement.
"""

import argparse
import csv
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone
from urllib.parse import urlsplit

VERSION = "v2.2"
MOTEUR_HISTORIQUE = "poller_v36"   # scores importés = calculés par le
                                   # poller CSV actuel

# --- orientations politiques (v2.2) : libellé (nom) + famille -------
# Référentiel figé avec vous (16 libellés, 6 familles). L'ancienne
# liste provisoire (familles seules) est retirée à la migration si
# aucune ligne cas_auteurs ne la référence encore.

FAMILLES_ORIENTATIONS = ("Extrême droite", "Droite", "Centre", "Gauche",
                        "Écologiste", "Autre")

ORIENTATIONS = [
    ("Rassemblement national", "Extrême droite"),
    ("Reconquête", "Extrême droite"),
    ("UDR", "Extrême droite"),
    ("Identité-Libertés", "Extrême droite"),
    ("LR", "Droite"),
    ("Divers droite", "Droite"),
    ("Nouvelle Énergie", "Droite"),
    ("Horizons", "Centre"),
    ("Renaissance", "Centre"),
    ("UDI", "Centre"),
    ("Divers centre", "Centre"),
    ("PS", "Gauche"),
    ("PCF", "Gauche"),
    ("LFI", "Gauche"),
    ("Divers gauche", "Gauche"),
    ("EELV", "Écologiste"),
    ("Sans étiquette", "Autre"),
]

ORIENTATIONS_PROVISOIRES = ["Extrême droite", "Droite", "Centre",
                            "Centre gauche", "Gauche", "Extrême gauche",
                            "Écologiste", "Apolitique/indéterminée"]

# --- catégorie des médias (v2) : National / Régional / Autre -----------
# Référentiel établi depuis poller_2026-11.log ; tout média inconnu ->
# heuristiques -> 'Autre'. À retoucher ensuite directement en SQL.

MEDIAS_NATIONAUX = {
    "20 minutes", "actualitté", "bfm", "blind magazine", "france 24",
    "france info", "france inter", "france musique", "france télévisions",
    "la croix", "la scène", "le figaro", "le huffpost", "le monde",
    "le parisien", "les jours", "libération", "l'humanité", "mediapart",
    "melty", "public sénat", "rfi", "rmc", "radio france", "tf1 info",
    "tf1", "tsugi", "télérama",
}
MEDIAS_REGIONAUX = {
    "actu.fr rennes", "l'est républicain", "la dépêche du midi",
    "la semaine", "le bien public", "le courrier de la mayenne",
    "le dauphiné libéré", "lyon capitale", "moselle tv",
    "ouest france", "place grenet", "rue 89 lyon", "splann",
}

MEDIAS_AUTRE = {           # institutions / associations / cabinets
    "culturelink", "force ouvrière", "kohen avocats", "ldh",
    "ligue des droits de l'homme",
    "observatoire de la liberté de création",
    "observatoire des politiques culturelles",
}

# suffixes/noms de domaine -> Régional (médias locaux type Ici/France 3)
DOMAINES_REGIONAUX = ("france3-regions.", ".francebleu.", "ici.")
MOTS_NOM_REGIONAUX = ("france 3 ", "actu.fr", "ici (", "france bleu")

# --- entêtes lus dans les CSV (format v24+ du poller) -----------------

COL_ARTICLES = ["type pre-source", "Média", "URL pre-source",
                "date heure publication", "titre", "contenu",
                "URL de la page de détail", "copyright",
                "taille titre (caractères)",
                "taille contenu (caractères)",
                "score pre-source", "critères pre-source",
                "flag cas réel", "date dernier scoring (UTC)"]

COL_PAGES = ["type source", "date heure scraping (UTC)", "Média",
             "statut contenu (page)",
             "taille titre page (caractères)",
             "taille sous-titre page (caractères)",
             "taille contenu page (caractères)",
             "score cas", "critères cas", "flag cas réel", "URL",
             "titre (page)", "sous-titre (page)", "contenu (page)",
             "date dernier scoring (UTC)"]

COL_STATS = ["Média", "URL pre-source", "tranche horaire",
             "nb articles publiés (observés)",
             "fréquence de publication (articles/h observés)",
             "nb articles max dans le flux",
             "durée moyenne de présence dans le flux (min)",
             "nb articles disparus observés"]


# ------------------------------------------------------------------
# utilitaires
# ------------------------------------------------------------------


def log(msg):
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}",
          file=sys.stderr)


def maintenant_utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def normaliser_url(url):
    """Clef de jointure/dédoublonnage : host minuscule, pas de slash
    final, pas de fragment. L'URL d'ORIGINE est stockée telle quelle."""
    url = (url or "").strip()
    if not url:
        return ""
    u = urlsplit(url)
    host = (u.netloc or "").lower()
    chemin = u.path.rstrip("/")
    reste = f"?{u.query}" if u.query else ""
    return f"{host}{chemin}{reste}"


def host_domaine(url):
    try:
        return urlsplit(url).netloc.lower() or None
    except ValueError:
        return None


def type_flux_vers_sql(valeur_csv):
    v = (valeur_csv or "").strip().lower()
    return "sitemap" if "sitemap" in v else "flux_rss"


def categoriser_media(nom, domaine=None):
    """National / Régional / Autre. Référentiel intégré + heuristiques,
    en MINUSCULES ; le reste -> Autre."""
    nom_n = (nom or "").strip().lower()
    if nom_n in MEDIAS_NATIONAUX:
        return "National"
    if nom_n in MEDIAS_REGIONAUX:
        return "Régional"
    if nom_n in MEDIAS_AUTRE:
        return "Autre"
    if nom_n.startswith(MOTS_NOM_REGIONAUX):
        return "Régional"
    dom = (domaine or "").lower()
    if dom.startswith(DOMAINES_REGIONAUX) or \
            any(dom == d or dom.endswith("." + d) for d in DOMAINES_REGIONAUX):
        return "Régional"
    return "Autre"


def entier_ou_null(v):
    v = (v or "").strip()
    if not v:
        return None
    try:
        return int(float(v.replace(",", ".")))
    except ValueError:
        return None


def reel_ou_null(v):
    v = (v or "").strip()
    if not v:
        return None
    try:
        return float(v.replace(",", "."))
    except ValueError:
        return None


def lire_csv(chemin, colonnes):
    """Lit un CSV du poller (séparateur ;, utf-8-sig). Retourne None si
    le fichier est absent, sinon une liste de dicts {colonne: valeur} ;
    les colonnes absentes de l'entête valent "", les lignes courtes
    (anciens formats) sont complétées."""
    if not os.path.exists(chemin):
        return None
    try:
        csv.field_size_limit(2 ** 31 - 1)   # grands champs scrape (v34)
    except (OverflowError, ValueError):
        pass
    resultat = []
    with open(chemin, newline="", encoding="utf-8-sig",
              errors="replace") as f:
        lecteur = csv.reader(f, delimiter=";")
        entetes = next(lecteur, None)
        if not entetes:
            return []
        idx = {}
        for i, nom in enumerate(entetes):
            idx[nom.strip()] = i
        for ligne in lecteur:
            if not any(c.strip() for c in ligne):
                continue
            ligne += [""] * (len(entetes) - len(ligne))
            resultat.append({c: ligne[idx[c]] if c in idx else ""
                             for c in colonnes})
    return resultat


# ------------------------------------------------------------------
# schéma SQLite (modèle v3, cf. canvas « modele-sqlite-libertes... »)
# ------------------------------------------------------------------

SCHEMA = """
CREATE TABLE schema_version (version INTEGER PRIMARY KEY,
                             applique_utc TEXT NOT NULL);

CREATE TABLE medias (
  id INTEGER PRIMARY KEY,
  nom TEXT NOT NULL UNIQUE,
  domaine TEXT,
  categorie TEXT CHECK (categorie IN ('National','Régional','Autre'))
    NOT NULL DEFAULT 'Autre',
  copyright TEXT,
  paywall INTEGER,
  blocage_anti_bot TEXT,
  observations_blocage TEXT,
  date_maj_utc TEXT
);

CREATE TABLE flux (
  id INTEGER PRIMARY KEY,
  media_id INTEGER REFERENCES medias(id),
  type TEXT NOT NULL CHECK (type IN ('flux_rss','sitemap')),
  url TEXT NOT NULL UNIQUE,
  actif INTEGER NOT NULL DEFAULT 1,
  cree_utc TEXT,
  dernier_passage_utc TEXT,
  nb_items_moyen_flux REAL,
  frequence_publication_items_h REAL,
  duree_presence_moyenne_min REAL,
  date_maj_stats_utc TEXT,
  a_retravailler INTEGER NOT NULL DEFAULT 0,
  notes_probleme TEXT,
  nb_passages INTEGER,
  date_premier_passage_utc TEXT
);

CREATE TABLE sources (
  id INTEGER PRIMARY KEY,
  url TEXT NOT NULL UNIQUE,
  type_source TEXT NOT NULL DEFAULT 'web article',
  media_id INTEGER REFERENCES medias(id),
  date_scraping_utc TEXT,
  titre TEXT, sous_titre TEXT, contenu TEXT,
  statut TEXT,
  taille_titre INTEGER, taille_sous_titre INTEGER, taille_contenu INTEGER,
  paywall INTEGER,
  provenance TEXT,
  flag_cas_reel TEXT,
  date_import_utc TEXT
);

CREATE TABLE pre_sources (
  id INTEGER PRIMARY KEY,
  flux_id INTEGER REFERENCES flux(id),
  media_id INTEGER REFERENCES medias(id),
  date_publication_utc TEXT,
  titre TEXT, contenu_rss TEXT,
  url_page TEXT,
  source_id INTEGER REFERENCES sources(id),
  copyright TEXT,
  taille_titre_rss INTEGER, taille_contenu_rss INTEGER,
  flag_cas_reel TEXT,
  date_import_utc TEXT,
  UNIQUE (flux_id, url_page)
);

CREATE TABLE communes (
  id INTEGER PRIMARY KEY,
  code_insee TEXT UNIQUE,
  nom TEXT NOT NULL
);

CREATE TABLE orientations (
  id INTEGER PRIMARY KEY,
  nom TEXT NOT NULL UNIQUE,
  famille TEXT
);

-- ---- couche annotations : re-générables, jamais figées ----

CREATE TABLE extractions (
  id INTEGER PRIMARY KEY,
  cible_type TEXT NOT NULL CHECK (cible_type IN ('pre_source','source')),
  cible_id INTEGER NOT NULL,
  champ TEXT NOT NULL
      CHECK (champ IN ('commune','acteur','action','événement')),
  valeur TEXT NOT NULL,
  moteur_version TEXT NOT NULL,
  date_extraction_utc TEXT NOT NULL
);
CREATE INDEX idx_extractions_cible ON extractions(cible_type, cible_id);

CREATE TABLE scores (
  id INTEGER PRIMARY KEY,
  cible_type TEXT NOT NULL CHECK (cible_type IN ('pre_source','source')),
  cible_id INTEGER NOT NULL,
  score INTEGER,
  criteres TEXT,
  moteur_version TEXT NOT NULL,
  date_score_utc TEXT NOT NULL
);
CREATE INDEX idx_scores_cible ON scores(cible_type, cible_id, date_score_utc);

-- ---- analyse : cas ----

CREATE TABLE cas (
  id INTEGER PRIMARY KEY,
  titre TEXT NOT NULL,
  description TEXT,
  date_cas TEXT,
  structure_ciblee TEXT,
  structure_ciblee_type TEXT
      CHECK (structure_ciblee_type IN ('Artiste','Organisateur/ice')),
  type_entrave TEXT NOT NULL CHECK (type_entrave IN (
    'Financière et matérielle','Juridique et réglementaire',
    'Symbolique et disqualification','Policière et physique')),
  motif TEXT NOT NULL CHECK (motif IN (
    'Contenu ou esthétique de l''œuvre','Engagement politique',
    'Contexte géopolitique',
    'Trouble à l''ordre public / non-respect du CER ou de la neutralité',
    'Religion','Genre et sexualités','Origines, racisme',
    'Contraintes budgétaires ou matérielles')),
  consequence TEXT NOT NULL CHECK (consequence IN (
    'Annulation d''événement','Retrait de subvention ou de rémunération',
    'Sabotage/trouble de l''événement','Diffamation et menaces',
    'Déplacement d''événement (date/lieu)',
    'Déploiement de système de police renforcé','Retrait de locaux')),
  secteur TEXT NOT NULL CHECK (secteur IN (
    'Musique','Théâtre','Danse','Arts visuels','Cinéma','Livre',
    'Humour','Arts de la rue','Médias')),
  niveau_donnees TEXT DEFAULT 'pre_source'
      CHECK (niveau_donnees IN ('pre_source','source')),
  date_creation_utc TEXT, date_modification_utc TEXT,
  date_dernier_affinage_utc TEXT
);

CREATE TABLE cas_auteurs (
  id INTEGER PRIMARY KEY,
  cas_id INTEGER NOT NULL REFERENCES cas(id) ON DELETE CASCADE,
  nom TEXT,
  auteur_type TEXT NOT NULL CHECK (auteur_type IN (
    'Élu-e','Parti politique','Groupuscule/collectif','Individu isolé-e',
    'Entreprise ou association tierce','État','Autorité religieuse')),
  orientation_id INTEGER REFERENCES orientations(id)
);

CREATE TABLE cas_communes (
  cas_id INTEGER NOT NULL REFERENCES cas(id) ON DELETE CASCADE,
  commune_id INTEGER NOT NULL REFERENCES communes(id),
  PRIMARY KEY (cas_id, commune_id)
);

CREATE TABLE cas_sources (
  cas_id INTEGER NOT NULL REFERENCES cas(id) ON DELETE CASCADE,
  url TEXT NOT NULL,
  media_id INTEGER REFERENCES medias(id),
  source_id INTEGER REFERENCES sources(id),
  pre_source_id INTEGER REFERENCES pre_sources(id),
  PRIMARY KEY (cas_id, url)
);

CREATE INDEX idx_pre_sources_url_page ON pre_sources(url_page);
CREATE INDEX idx_sources_media ON sources(media_id);
CREATE INDEX idx_flux_media ON flux(media_id);
"""


# ------------------------------------------------------------------
# import
# ------------------------------------------------------------------


class Importateur:

    def __init__(self, connexion):
        self.db = connexion
        self.medias = {}      # nom minuscule -> id
        self.flux_ids = {}   # url normalisée -> id
        self.sources = {}     # url normalisée -> id
        self.rapport = {"pre_sources": 0, "pre_sources_remplacees": 0,
                        "sources": 0, "sources_doublons": 0,
                        "scores": 0, "liens_pre_source_source": 0,
                        "flux_avec_stats": 0}

    # ------- référentiels -------

    def media(self, nom, indice_domaine=None, copyright_ligne=None):
        propre = (nom or "").strip() or "inconnu"
        cle = propre.lower()
        if cle in self.medias:
            m_id = self.medias[cle]
            if indice_domaine:
                self.db.execute("UPDATE medias SET domaine = "
                                "COALESCE(domaine, ?) WHERE id = ?",
                                (indice_domaine, m_id))
            if (copyright_ligne or "").strip():
                # mention © remontée au niveau média (COALESCE : la
                # 1re valeur rencontrée gagne)
                self.db.execute("UPDATE medias SET copyright = "
                                "COALESCE(NULLIF(copyright, ''), ?) "
                                "WHERE id = ?",
                                (copyright_ligne.strip(), m_id))
            return m_id
        cur = self.db.execute(
            "INSERT INTO medias (nom, domaine, categorie, copyright, "
            "date_maj_utc) VALUES (?, ?, ?, ?, ?)",
            (propre, indice_domaine,
             categoriser_media(propre, indice_domaine),
             (copyright_ligne or "").strip() or None, maintenant_utc()))
        self.medias[cle] = cur.lastrowid
        return cur.lastrowid

    def flux(self, media_id, type_csv, url):
        url = (url or "").strip()
        if not url:
            return None
        norm = normaliser_url(url)
        if norm in self.flux_ids:
            return self.flux_ids[norm]
        cur = self.db.execute("INSERT INTO flux (media_id, type, url, "
                              "cree_utc, actif) VALUES (?, ?, ?, ?, 1)",
                              (media_id, type_flux_vers_sql(type_csv), url,
                               maintenant_utc()))
        self.flux_ids[norm] = cur.lastrowid
        return cur.lastrowid

    def score(self, cible_type, cible_id, score_csv, criteres_csv,
              date_csv):
        """Un score historique = une ligne dans scores (même pour les
        lignes éliminées par dédoublonnage : historique complet des
        re-scrapings)."""
        score_v = entier_ou_null(score_csv)
        if score_v is None and not (criteres_csv or "").strip():
            return
        self.db.execute("INSERT INTO scores (cible_type, cible_id, "
                        "score, criteres, moteur_version, date_score_utc)"
                        " VALUES (?, ?, ?, ?, ?, ?)",
                        (cible_type, cible_id, score_v,
                         (criteres_csv or "").strip(),
                         MOTEUR_HISTORIQUE,
                         (date_csv or "").strip() or maintenant_utc()))
        self.rapport["scores"] += 1

    # ------- sources (--urls, prioritaires, polling) -------

    def importer_sources(self, chemin, provenance):
        lignes = lire_csv(chemin, COL_PAGES)
        if lignes is None:
            log(f"  [ABSENT] {chemin} : rien à importer")
            return
        # 1. garder la MEILLEURE ligne par URL (la plus récente ; à
        #    égalité celle qui a du contenu) ; compter les éliminées
        meilleure = {}   # url normée -> [cle_tri, url, ligne, éliminées]
        ordre = []
        for lg in lignes:
            url = (lg.get("URL") or "").strip()
            if not url:
                continue
            norm = normaliser_url(url)
            cle = ((lg.get("date heure scraping (UTC)") or "").strip(),
                   bool((lg.get("contenu (page)") or "").strip()))
            if norm not in meilleure:
                meilleure[norm] = [cle, url, lg, []]
                ordre.append(norm)
                continue
            self.rapport["sources_doublons"] += 1
            garde = meilleure[norm]
            if cle > garde[0]:
                # nouvelle ligne plus récente : l'ancienne gardienne
                # rejoint les éliminées
                garde[3].append(garde[2])
                meilleure[norm] = [cle, url, lg, garde[3]]
            else:
                garde[3].append(lg)
        # 2. insérer la gardienne + importer les scores de TOUTES les
        #    lignes (chaque re-scrape garde son score historique)
        for norm in ordre:
            _, url, lg, eliminees = meilleure[norm]
            m_id = self.media(lg.get("Média"), host_domaine(url))
            cur = self.db.execute(
                "INSERT INTO sources (url, type_source, media_id,"
                " date_scraping_utc, titre, sous_titre, contenu,"
                " statut, taille_titre, taille_sous_titre, taille_contenu,"
                " paywall, provenance, flag_cas_reel, date_import_utc)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?,"
                " ?)",
                (url,
                 (lg.get("type source") or "").strip() or "web article",
                 m_id,
                 (lg.get("date heure scraping (UTC)") or "").strip(),
                 lg.get("titre (page)", ""),
                 lg.get("sous-titre (page)", ""),
                 lg.get("contenu (page)", ""),
                 (lg.get("statut contenu (page)") or "").strip(),
                 entier_ou_null(lg.get("taille titre page (caractères)")),
                 entier_ou_null(lg.get(
                     "taille sous-titre page (caractères)")),
                 entier_ou_null(lg.get("taille contenu page (caractères)")),
                 provenance,
                 (lg.get("flag cas réel") or "").strip(),
                 maintenant_utc()))
            s_id = cur.lastrowid
            self.sources[norm] = s_id
            self.rapport["sources"] += 1
            for row in [lg] + eliminees:
                self.score("source", s_id, row.get("score cas"),
                           row.get("critères cas"),
                           row.get("date dernier scoring (UTC)"))

    # ------- pre_sources (articles_presources.csv) -------

    def importer_pre_sources(self, chemin):
        lignes = lire_csv(chemin, COL_ARTICLES)
        if lignes is None:
            log(f"  [ABSENT] {chemin} : rien à importer")
            return
        deja_vu = {}       # (flux_id, url page normalisée) -> id
        for lg in lignes:
            # garde-fou v2.2 : lignes de CSV v36 mal alignées (fragments
            # de contenu, ex. Médias « complet », URL « 82 ») -> on ne
            # crée NI média NI flux NI pre_source pour ces lignes
            url_flux_lue = (lg.get("URL pre-source") or "").strip()
            if not url_flux_lue.lower().startswith(("http://",
                                                    "https://")):
                self.rapport["lignes_csv_illisibles"] = \
                    self.rapport.get("lignes_csv_illisibles", 0) + 1
                continue
            m_id = self.media(lg.get("Média"),
                              host_domaine(lg.get("URL pre-source"))
                              or host_domaine(
                                  lg.get("URL de la page de détail")),
                              lg.get("copyright"))
            f_id = self.flux(m_id, lg.get("type pre-source"),
                             lg.get("URL pre-source"))
            url_page = (lg.get("URL de la page de détail") or "").strip()
            cle = (f_id, normaliser_url(url_page))
            if cle in deja_vu:
                p_id = deja_vu[cle]
                # même flux + même URL page : la ligne la plus RÉCENTE
                # du CSV gagne (rescrapée, rescindrée : plus complète)
                self.db.execute(
                    "UPDATE pre_sources SET date_publication_utc = ?,"
                    " titre = ?, contenu_rss = ?, url_page = ?,"
                    " copyright = ?, taille_titre_rss = ?,"
                    " taille_contenu_rss = ?, flag_cas_reel = ?"
                    " WHERE id = ?",
                    ((lg.get("date heure publication") or "").strip(),
                     (lg.get("titre") or "").strip(),
                     (lg.get("contenu") or ""),
                     url_page,
                     (lg.get("copyright") or "").strip(),
                     entier_ou_null(lg.get("taille titre (caractères)")),
                     entier_ou_null(lg.get("taille contenu (caractères)")),
                     (lg.get("flag cas réel") or "").strip(),
                     p_id))
                self.rapport["pre_sources_remplacees"] += 1
            else:
                cur = self.db.execute(
                    "INSERT INTO pre_sources (flux_id, media_id,"
                    " date_publication_utc, titre, contenu_rss, url_page,"
                    " copyright, taille_titre_rss, taille_contenu_rss,"
                    " flag_cas_reel, date_import_utc)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (f_id, m_id,
                     (lg.get("date heure publication") or "").strip(),
                     (lg.get("titre") or "").strip(),
                     (lg.get("contenu") or ""),
                     url_page,
                     (lg.get("copyright") or "").strip(),
                     entier_ou_null(lg.get("taille titre (caractères)")),
                     entier_ou_null(lg.get("taille contenu (caractères)")),
                     (lg.get("flag cas réel") or "").strip(),
                     maintenant_utc()))
                p_id = cur.lastrowid
                deja_vu[cle] = p_id
                self.rapport["pre_sources"] += 1
            self.score("pre_source", p_id, lg.get("score pre-source"),
                       lg.get("critères pre-source"),
                       lg.get("date dernier scoring (UTC)"))

    # ------- stats de rotation des flux (stats_presources.csv) -------

    def importer_stats_flux(self, chemin):
        lignes = lire_csv(chemin, COL_STATS)
        if lignes is None:
            log(f"  [ABSENT] {chemin} : rien à importer")
            return
        agg = {}     # url flux normalisée -> listes de valeurs observées
        for lg in lignes:
            norm = normaliser_url(lg.get("URL pre-source"))
            if not norm:
                continue
            c = agg.setdefault(norm, {"max": [], "freq": [], "duree": []})
            v = reel_ou_null(lg.get("nb articles max dans le flux"))
            if v is not None:
                c["max"].append(v)
            v = reel_ou_null(lg.get(
                "fréquence de publication (articles/h observés)"))
            if v is not None:
                c["freq"].append(v)
            v = reel_ou_null(lg.get(
                "durée moyenne de présence dans le flux (min)"))
            if v is not None:
                c["duree"].append(v)
        for norm, c in agg.items():
            f_id = self.flux_ids.get(norm)
            if f_id is None:
                continue        # flux inconnu de la base : ignoré

            def moyenne(lst):
                return (sum(lst) / len(lst)) if lst else None

            self.db.execute(
                "UPDATE flux SET nb_items_moyen_flux = ?,"
                " frequence_publication_items_h = ?,"
                " duree_presence_moyenne_min = ?, date_maj_stats_utc = ?"
                " WHERE id = ?",
                (moyenne(c["max"]), moyenne(c["freq"]),
                 moyenne(c["duree"]), maintenant_utc(), f_id))
            self.rapport["flux_avec_stats"] += 1

    # ------- liens pre_source -> source -------

    def lier_pre_sources_sources(self):
        for p_id, url_page in self.db.execute(
                "SELECT id, url_page FROM pre_sources").fetchall():
            s_id = self.sources.get(normaliser_url(url_page))
            if s_id is not None:
                self.db.execute("UPDATE pre_sources SET source_id = ?"
                                " WHERE id = ?", (s_id, p_id))
                self.rapport["liens_pre_source_source"] += 1

    # ------- orientations provisoires -------

    def peupler_orientations(self):
        for libelle, famille in ORIENTATIONS:
            self.db.execute(
                "INSERT OR IGNORE INTO orientations (nom, famille)"
                " VALUES (?, ?)", (libelle, famille))


def migrer_orientations(conn):
    """Passe une base EXISTANTE au référentiel v2.2 (libellé+famille),
    idempotent : ajoute la colonne famille, retire les libellés
    provisoires non référencés, insère/met à jour les 16 libellés."""
    colonnes = {r[1] for r in conn.execute(
        "PRAGMA table_info(orientations)")}
    if "famille" not in colonnes:
        conn.execute("ALTER TABLE orientations ADD COLUMN famille TEXT")
        log("[ORIENTATIONS] colonne famille ajoutée à la table")
    # lignes encore référencées par des cas_auteurs : conservées
    utilisees = {o for (o,) in conn.execute(
        "SELECT DISTINCT orientation_id FROM cas_auteurs"
        " WHERE orientation_id IS NOT NULL")}
    gardees = set()
    for o_id, nom in conn.execute(
            "SELECT id, nom FROM orientations").fetchall():
        if o_id in utilisees or nom.lower() not in [
                p.lower() for p in ORIENTATIONS_PROVISOIRES]:
            gardees.add(nom)     # référencée ou ajoutée par vous : on garde
        else:
            conn.execute("DELETE FROM orientations WHERE id = ?", (o_id,))
    nb = 0
    for libelle, famille in ORIENTATIONS:
        if libelle in gardees:
            conn.execute("UPDATE orientations SET famille = ?"
                         " WHERE nom = ?", (famille, libelle))
        else:
            conn.execute("INSERT OR IGNORE INTO orientations (nom, famille)"
                         " VALUES (?, ?)", (libelle, famille))
            conn.execute("UPDATE orientations SET famille = ?"
                         " WHERE nom = ?", (famille, libelle))
    nb = conn.execute("SELECT COUNT(*) FROM orientations").fetchone()[0]
    return nb, len(gardees)



# ------------------------------------------------------------------
# analyse du log du poller : flags flux + blocages médias (v2)
# ------------------------------------------------------------------

RE_ERREUR_FLUX = re.compile(
    r"\[(ERREUR FLUX RSS|ERREUR SITEMAP)\]\s+(.+?)\s*:\s*(.+)$")
RE_URL = re.compile(r"\bURL\s*:\s*(\S+)\s*$")   # en fin de ligne (le
                                                # timestamp ouvre la ligne)
RE_RETRY = re.compile(r"retry \d+/\d+.*->\s*(\S+)$")


def raison_bref(raison):
    """« HTTP 403 - accès refusé (...) » -> « HTTP 403 »."""
    for sep in (" - ", " : "):
        pos = raison.find(sep)
        if pos > 0:
            raison = raison[:pos]
    return raison.strip()[:60]


def flaguer_depuis_log(conn, chemin):
    """Parcourt le log du poller et flaggue ce qui marche mal :
    - [ERREUR FLUX RSS] / [ERREUR SITEMAP] (l'URL suit sur « URL : »)
      et timeouts (« retry N/M ... -> URL »)
      -> flux.a_retravailler = 1 + notes_probleme (N erreurs, M retries)
    - HTTP 403 -> medias.blocage_anti_bot (si pas déjà renseigné)
    Retourne le nombre de flux flagués."""
    if not os.path.exists(chemin):
        log(f"  [ABSENT] {chemin} : aucun flag posé")
        return 0
    erreurs = {}    # url normée -> {"nb": int, "raisons": {bref: nb}}
    retries = {}   # url normée -> int
    raison_attendue = None      # raison d'une erreur dont l'URL n'est
                                # pas encore apparue
    with open(chemin, encoding="utf-8", errors="replace") as f:
        for brut in f:
            ligne = brut.strip()
            m = RE_ERREUR_FLUX.search(ligne)
            if m:
                raison_attendue = m.group(3).strip()
                continue
            if raison_attendue is not None:
                m = RE_URL.search(ligne)
                if m:
                    url = normaliser_url(m.group(1))
                    if url:
                        d = erreurs.setdefault(
                            url, {"nb": 0, "raisons": {}})
                        d["nb"] += 1
                        bref = raison_bref(raison_attendue)
                        d["raisons"][bref] = d["raisons"].get(bref, 0) + 1
                    raison_attendue = None
                    continue
                # l'URL ne suit pas la ligne d'erreur : on abandonne
                # cette raison pour ne pas l'attribuer à une autre URL
                raison_attendue = None
            m = RE_RETRY.search(ligne)
            if m:
                url = normaliser_url(m.group(1))
                if url:
                    retries[url] = retries.get(url, 0) + 1

    flagues = 0
    for f_id, url, m_id in conn.execute(
            "SELECT id, url, media_id FROM flux").fetchall():
        norm = normaliser_url(url)
        errs = erreurs.get(norm)
        nb_retries = retries.get(norm, 0)
        if not errs and nb_retries < 3:
            continue
        notes = []
        if errs:
            raisons = ", ".join(
                f"{r} x{n}" for r, n in sorted(
                    errs["raisons"].items(), key=lambda x: -x[1]))
            notes.append(f"{errs['nb']} erreur(s) : {raisons}")
            if m_id and any("403" in r for r in errs["raisons"]):
                conn.execute(
                    "UPDATE medias SET blocage_anti_bot = "
                    "'HTTP 403 (anti-bot)' WHERE id = ? AND "
                    "(blocage_anti_bot IS NULL OR blocage_anti_bot = '')",
                    (m_id,))
        if nb_retries:
            notes.append(f"{nb_retries} timeout(s)/retry(s)")
        conn.execute("UPDATE flux SET a_retravailler = 1, "
                     "notes_probleme = ? WHERE id = ?",
                     (" ; ".join(notes), f_id))
        flagues += 1
    log(f"  [LOG] {len(erreurs)} flux en erreur, "
        f"{sum(1 for n in retries.values() if n >= 3)} flux lents "
        f"(>=3 timeouts) -> {flagues} flux à retravailler")
    return flagues


# ------------------------------------------------------------------
# main
# ------------------------------------------------------------------


def parser_arguments():
    ap = argparse.ArgumentParser(
        description="Import CSV poller -> SQLite (modèle v3).")
    ap.add_argument("--articles",
                    default=os.path.join("output",
                                         "articles_presources.csv"),
                    help="CSV des articles pré-sources")
    ap.add_argument("--pages-parsees",
                    default=os.path.join("output", "sources_parsees.csv"),
                    help="CSV des pages scrapées manuellement/prioritaires")
    ap.add_argument("--pages-rss",
                    default=os.path.join("output", "pages_presources.csv"),
                    help="CSV des pages scrapées via flux")
    ap.add_argument("--stats",
                    default=os.path.join("monitoring",
                                         "stats_presources.csv"),
                    help="CSV des stats par pre-source")
    ap.add_argument("--db", default=os.path.join(
        "output", "libertes_culturelles.db"),
        help="base SQLite à créer (défaut : "
             "output/libertes_culturelles.db)")
    ap.add_argument("--recommencer", action="store_true",
                    help="écrase la base si elle existe déjà")
    ap.add_argument("--log", metavar="FICHIER",
                    help="log du poller (ex. poller_2026-11.log) : "
                         "flaggue les flux à retravailler et les "
                         "médias bloqués (HTTP 403)")
    ap.add_argument("--log-seul", action="store_true",
                    help="n'applique QUE l'analyse du log sur une base "
                         "EXISTANTE (aucune réimportation) : pratique "
                         "pour rattraper un mauvais chemin de log ou "
                         "flaguer chaque nouveau log mensuel")
    ap.add_argument("--orientations-seul", action="store_true",
                    help="passe une base EXISTANTE au référentiel "
                         "orientations libellé + famille (v2.2) : aucune "
                         "réimportation, idempotent, les lignes déjà "
                         "référencées par des cas_auteurs sont conservées")
    ap.add_argument("--version", action="version",
                    version=f"import_csv_vers_sqlite.py {VERSION}")
    return ap.parse_args()


def main():
    for flux_sortie in (sys.stdout, sys.stderr):   # Windows : accents OK
        try:
            flux_sortie.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    args = parser_arguments()

    # ---- mode --log-seul : patch d'une base existante -------------
    if args.log_seul:
        if not os.path.exists(args.db):
            log(f"[REFUS] {args.db} n'existe pas : --log-seul "
                f"s'applique à une base déjà importée.")
            sys.exit(1)
        if not args.log:
            log("[REFUS] --log-seul exige aussi --log FICHIER.")
            sys.exit(1)
        conn = sqlite3.connect(args.db)
        try:
            colonnes = {r[1] for r in conn.execute(
                "PRAGMA table_info(flux)")}
            if "a_retravailler" not in colonnes:
                log("[REFUS] cette base est au schéma v1 : relancez "
                    "l'import complet avec --recommencer --log FICHIER.")
                sys.exit(1)
            log(f"[LOG-SEUL] analyse de {args.log} sur {args.db}")
            nb = flaguer_depuis_log(conn, args.log)
            conn.commit()
            print()
            for url, notes in conn.execute(
                    "SELECT url, notes_probleme FROM flux "
                    "WHERE a_retravailler = 1 ORDER BY url").fetchall():
                print(f"  {url}\n      {notes}")
            print()
            print(f"[OK] {nb} flux à retravailler ; base inchangée par "
                  f"ailleurs : {args.db}")
        finally:
            conn.close()
        return

    # ---- mode --orientations-seul : patch du référentiel ---------
    if args.orientations_seul:
        if not os.path.exists(args.db):
            log(f"[REFUS] {args.db} n'existe pas : --orientations-seul "
                f"s'applique à une base déjà importée.")
            sys.exit(1)
        conn = sqlite3.connect(args.db)
        try:
            tables = {t for (t,) in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'")}
            if "orientations" not in tables:
                log("[REFUS] table orientations absente : relancez "
                    "l'import complet.")
                sys.exit(1)
            log(f"[ORIENTATIONS-SEUL] référentiel {VERSION} sur {args.db}")
            nb, nb_gardees = migrer_orientations(conn)
            conn.execute("INSERT OR REPLACE INTO schema_version "
                         "(version, applique_utc) VALUES (3, ?)",
                         (maintenant_utc(),))
            conn.commit()
            print()
            for nom, famille in conn.execute(
                    "SELECT nom, famille FROM orientations "
                    "ORDER BY famille, nom").fetchall():
                print(f"  {nom} : {famille or '(famille à préciser)'}")
            print()
            print(f"[OK] {nb} orientations en base dont "
                  f"{nb_gardees} conservée(s) (référencée(s) ou "
                  f"personnalisée(s)) ; reste de la base inchangé.")
        finally:
            conn.close()
        return

    if os.path.exists(args.db):
        if args.recommencer:
            for suffixe in ("", "-wal", "-shm"):
                if os.path.exists(args.db + suffixe):
                    os.remove(args.db + suffixe)
            log(f"[RECOMMENCER] base existante supprimée : {args.db}")
        else:
            log(f"[REFUS] {args.db} existe déjà. Sauvegardez-la puis "
                f"relancez avec --recommencer pour la reconstruire.")
            sys.exit(1)

    log(f"[IMPORT] création de la base : {args.db}")
    conn = sqlite3.connect(args.db)
    try:
        conn.executescript(SCHEMA)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("INSERT INTO schema_version (version, applique_utc)"
                     " VALUES (3, ?)", (maintenant_utc(),))
        imp = Importateur(conn)

        log("[IMPORT] sources (pages scrapées à la main / prioritaires)")
        imp.importer_sources(args.pages_parsees, "urls_manuels")
        log("[IMPORT] sources (pages scrapées via le polling)")
        imp.importer_sources(args.pages_rss, "polling")
        log("[IMPORT] pre_sources (articles des flux/sitemaps)")
        imp.importer_pre_sources(args.articles)
        log("[IMPORT] stats de rotation des flux")
        imp.importer_stats_flux(args.stats)
        log("[IMPORT] liens pre_source -> source")
        imp.lier_pre_sources_sources()
        log("[IMPORT] orientations (référentiel libellé + famille)")
        imp.peupler_orientations()
        if args.log:
            log(f"[IMPORT] analyse du log : {args.log}")
            nb_flagues = flaguer_depuis_log(conn, args.log)
        else:
            nb_flagues = 0
            log("[IMPORT] pas de --log : aucun flag flux posé "
                "(relancez avec --log pour flaguer les flux en erreur)")

        conn.commit()

        # ---------------- rapport final ----------------
        def compte(table):
            return conn.execute(f"SELECT COUNT(*) FROM {table}") \
                       .fetchone()[0]

        r = imp.rapport
        nb_non_scrapees = conn.execute("SELECT COUNT(*) FROM pre_sources "
                                       "WHERE source_id IS NULL") \
                                     .fetchone()[0]
        cats = dict(conn.execute(
            "SELECT categorie, COUNT(*) FROM medias "
            "GROUP BY categorie").fetchall())
        nb_cop = conn.execute("SELECT COUNT(*) FROM medias "
                               "WHERE copyright IS NOT NULL AND "
                               "copyright != ''").fetchone()[0]
        print()
        print("===== RAPPORT D'IMPORT =====")
        print(f"medias       : {compte('medias')} "
              f"(National {cats.get('National', 0)}, "
              f"Régional {cats.get('Régional', 0)}, "
              f"Autre {cats.get('Autre', 0)}) ; "
              f"{nb_cop} avec copyright")
        print(f"flux         : {compte('flux')} "
              f"(dont {r['flux_avec_stats']} avec stats de rotation, "
              f"{nb_flagues} à retravailler)")
        print(f"pre_sources  : {compte('pre_sources')} "
              f"({r['pre_sources_remplacees']} doublon(s) remplacé(s), "
              f"la ligne la plus récente du CSV a gagné)")
        if r.get("lignes_csv_illisibles"):
            print(f"lignes CSV illisibles ignorées : "
                  f"{r['lignes_csv_illisibles']} (URL pre-source non "
                  f"http/https : fragments mal alignés du CSV v36, "
                  f"aucun média/flux créé pour elles)")
        print(f"   non scrapées : {nb_non_scrapees}")
        print(f"sources      : {compte('sources')} "
              f"({r['sources_doublons']} doublon(s) éliminé(s), "
              f"scraping le plus récent gardé ; leurs scores "
              f"historiques sont conservés)")
        print(f"scores importés (poller_v36) : {compte('scores')}")
        print(f"liens pre_source -> source   : "
              f"{r['liens_pre_source_source']}")
        familles = ", ".join(f"{f}: {n}" for f, n in conn.execute(
            "SELECT famille, COUNT(*) FROM orientations"
            " WHERE famille IS NOT NULL GROUP BY famille"
            " ORDER BY MIN(id)").fetchall())
        print(f"orientations : {compte('orientations')} "
              f"({familles})")
        for table in ("extractions", "communes",
                      "cas", "cas_auteurs", "cas_communes", "cas_sources"):
            print(f"{table + ' (prêtes pour la suite)':<35}: "
                  f"{compte(table)}")
        print()
        print(f"[OK] base prête : {args.db}")
        log(f"[OK] import terminé : {args.db}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
