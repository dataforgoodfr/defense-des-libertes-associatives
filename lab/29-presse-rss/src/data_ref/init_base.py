#!/usr/bin/env python3
"""init_base.py v3.4 - création d'une base À NEUF (schéma v19)

Crée la base avec TOUTES les tables du modèle, directement à la
dernière version du schéma (SCHEMA ci-dessous, commenté table par
table ; description des tables : docs/specs.md §4 et
docs/analyse-modele-donnees.md), et remplit le référentiel des
orientations (17 libellés, familles : Extrême droite / Droite / Centre
/ Gauche / Écologiste / Autre, data_ref/orientations.py). Aucune autre
donnée : la base est vide, prête pour l'ajout des fournisseurs et des
flux (fournisseurs/ajouter_fournisseur.py), l'import des communes
(data_ref/import_communes.py) et le poller.

Une base créée ici est identique à une base plus ancienne mise à jour
par maj_base.py : les deux fichiers décrivent LE MÊME modèle (version
tracée dans la table schema_version). Toute évolution du schéma se
fait dans les deux (SCHEMA ici, nouvelle migration dans maj_base.py),
avec un test de migration (tests/test_init_base.py).

REFUS d'écraser une base existante (sauf --recommencer).

Usage :
  uv run python src/data_ref/init_base.py                 # lab/data/libertes_culturelles.db
  uv run python src/data_ref/init_base.py --db AUTRE.db
  uv run python src/data_ref/init_base.py --recommencer   # efface et recrée
"""

import argparse
import os
import sys
from datetime import UTC

# Lancement comme fichier (uv run python src/data_ref/init_base.py) : le
# dossier src/ est ajouté au chemin de recherche des imports
# (« from commun import ... »). Inutile depuis src/ : uv run python -m data_ref.init_base
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from commun import base as BASE
from commun import chemins as CHEMINS
from commun import journal as JOURNAL
from data_ref.orientations import ORIENTATIONS

ICI = os.path.dirname(os.path.abspath(__file__))

SCHEMA_CIBLE = 19

SCHEMA = """
CREATE TABLE schema_version (version INTEGER PRIMARY KEY,
                             applique_utc TEXT NOT NULL);

-- ---- stockage brut ----
-- fournisseur de source : média, association, organisation
-- publique, syndicat... (colonne type OUVERTE, défaut 'Média',
-- PAS de table de référence)

CREATE TABLE fournisseur_source (
  id INTEGER PRIMARY KEY,
  nom TEXT NOT NULL UNIQUE,
  type TEXT NOT NULL DEFAULT 'Média',
  domaine_principal TEXT,
  categorie TEXT CHECK (categorie IN ('National','Régional','Autre'))
    NOT NULL DEFAULT 'Autre',
  copyright TEXT,
  paywall INTEGER,
  blocage_anti_bot TEXT,
  date_maj_utc TEXT
);

CREATE TABLE flux (
  id INTEGER PRIMARY KEY,
  media_id INTEGER REFERENCES fournisseur_source(id),
  type TEXT NOT NULL CHECK (type IN ('flux_rss','sitemap')),
  url TEXT NOT NULL UNIQUE,
  actif INTEGER NOT NULL DEFAULT 1,
  dernier_passage_utc TEXT,
  nb_items_moyen_flux REAL,
  frequence_publication_items_h REAL,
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
  media_id INTEGER REFERENCES fournisseur_source(id),
  date_scraping_utc TEXT,
  titre TEXT, sous_titre TEXT, contenu TEXT,
  statut TEXT,
  taille_titre INTEGER, taille_sous_titre INTEGER, taille_contenu INTEGER,
  paywall INTEGER,
  provenance TEXT,
  -- validation des cas (v10) : booléens INTEGER 0/1 (VRAI = 1,
  -- NULL = pas encore tranché) — cas_flag_reel (validation de mise
  -- au point du modèle), cas_sma (revue manuelle par un utilisateur
  -- métier)
  cas_flag_reel INTEGER CHECK (cas_flag_reel IN (0, 1)),
  cas_sma INTEGER CHECK (cas_sma IN (0, 1)),
  date_import_utc TEXT,
  -- identification (v4) : remplies par le poller à chaque scrape
  url_finale TEXT, url_canonique TEXT, og_url TEXT,
  id_editeur TEXT,
  date_publication_page TEXT, date_modification_page TEXT,
  est_live TEXT, disparu_utc TEXT,
  -- ordre de scraping (v5)
  a_rescraper INTEGER NOT NULL DEFAULT 0,
  -- URL nettoyée (v11, commun/urls.py) : clé de dédoublonnage et
  -- de liaison avec pre_sources.url_norm
  url_norm TEXT,
  -- dernier score de détection (score v2, 0-100) et décision qui en
  -- découle (v17) : cas_possible = 1 si le score atteint le seuil de la
  -- source (config/parametres.toml, [detection]), 0 sinon, vide tant
  -- que la page n'est pas scorée ; l'historique complet reste dans scores
  score_detection INTEGER,
  cas_possible INTEGER CHECK (cas_possible IN (0, 1)),
  date_detection_utc TEXT
);

CREATE TABLE pre_sources (
  id INTEGER PRIMARY KEY,
  flux_id INTEGER REFERENCES flux(id),
  media_id INTEGER REFERENCES fournisseur_source(id),
  date_publication_utc TEXT,
  titre TEXT, contenu_rss TEXT,
  url_page TEXT,
  -- page scrapée de l'article ; vidé si la page est supprimée (v15)
  source_id INTEGER REFERENCES sources(id) ON DELETE SET NULL,
  copyright TEXT,
  taille_titre_rss INTEGER, taille_contenu_rss INTEGER,
  -- validation des cas (v10) : booléens INTEGER 0/1 (pas de
  -- cas_sma ici : réservé aux sources)
  cas_flag_reel INTEGER CHECK (cas_flag_reel IN (0, 1)),
  date_import_utc TEXT,
  guid TEXT,                       -- champ GUID du flux RSS (v4)
  -- ordre de scraping (v5)
  prioritaire INTEGER NOT NULL DEFAULT 0,
  -- URL (v11) : url_origine = lien EXACT reçu dans le flux (lien de
  -- redirection Google compris, v15 : remplace url_proxy), jamais
  -- modifié ; url_page = URL FINALE de l'article ; url_norm = URL nettoyée
  -- (commun/urls.py), clé de dédoublonnage et de liaison
  url_origine TEXT,
  url_norm TEXT,
  -- dernier score de détection (score v2, 0-100) et décision qui en
  -- découle (v17) : cas_possible = 1 si le score atteint le seuil de la
  -- pre_source (config/parametres.toml, [detection]) : un cas est créé
  -- et la page est scrapée en priorité ; 0 = écartée ; vide = pas
  -- encore scorée. L'historique complet reste dans scores
  score_detection INTEGER,
  cas_possible INTEGER CHECK (cas_possible IN (0, 1)),
  date_detection_utc TEXT,
  UNIQUE (flux_id, url_page)
);

CREATE TABLE communes (
  id INTEGER PRIMARY KEY,
  code_insee TEXT UNIQUE,
  nom TEXT NOT NULL,
  -- population municipale (si le fichier importé la donne) : départage
  -- les homonymes non départagés par le texte (v18)
  population INTEGER
);
CREATE INDEX idx_communes_nom ON communes(nom);

CREATE TABLE orientations (
  id INTEGER PRIMARY KEY,
  nom TEXT NOT NULL UNIQUE,
  famille TEXT
);

-- ---- détection : historique des scores (une ligne par calcul) ----

CREATE TABLE scores (
  id INTEGER PRIMARY KEY,
  cible_type TEXT NOT NULL CHECK (cible_type IN ('pre_source','source')),
  cible_id INTEGER NOT NULL,
  score INTEGER,
  criteres TEXT,
  moteur_version TEXT NOT NULL,
  date_score_utc TEXT NOT NULL,
  -- exécution qui a produit le score (v12 ; NULL avant v12)
  execution_id INTEGER
);
CREATE INDEX idx_scores_cible ON scores(cible_type, cible_id, date_score_utc);

-- détail d'un score : une ligne « décision », éventuellement une
-- ligne « hors périmètre » (raison), puis une ligne par critère
-- contributif (valeurs = contribution signée, ex. « +1.06 ») ; liée à
-- sa ligne de scores (supprimée avec elle)
CREATE TABLE scores_criteres (
  id INTEGER PRIMARY KEY,
  score_id INTEGER NOT NULL REFERENCES scores(id) ON DELETE CASCADE,
  cible_type TEXT NOT NULL CHECK (cible_type IN ('pre_source','source')),
  cible_id INTEGER NOT NULL,
  critere TEXT NOT NULL,
  valeurs TEXT NOT NULL DEFAULT '',
  moteur_version TEXT NOT NULL,
  date_score_utc TEXT NOT NULL
);
CREATE INDEX idx_scores_criteres_cible
    ON scores_criteres(cible_type, cible_id);
CREATE INDEX idx_scores_criteres_score ON scores_criteres(score_id);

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
    'Symbolique et disqualification','Policière et physique',
    '(à préciser)')),
  motif TEXT NOT NULL CHECK (motif IN (
    'Contenu ou esthétique de l''œuvre','Engagement politique',
    'Contexte géopolitique',
    'Trouble à l''ordre public / non-respect du CER ou de la neutralité',
    'Religion','Genre et sexualités','Origines, racisme',
    'Contraintes budgétaires ou matérielles','(à préciser)')),
  consequence TEXT NOT NULL CHECK (consequence IN (
    'Annulation d''événement','Retrait de subvention ou de rémunération',
    'Sabotage/trouble de l''événement','Diffamation et menaces',
    'Déplacement d''événement (date/lieu)',
    'Déploiement de système de police renforcé','Retrait de locaux',
    '(à préciser)')),
  secteur TEXT NOT NULL CHECK (secteur IN (
    'Musique','Théâtre','Danse','Arts visuels','Cinéma','Livre',
    'Humour','Arts de la rue','Médias','(à préciser)')),
  niveau_donnees TEXT DEFAULT 'pre_source'
      CHECK (niveau_donnees IN ('pre_source','source')),
  date_creation_utc TEXT, date_modification_utc TEXT,
  date_dernier_affinage_utc TEXT,
  -- validation humaine (v17, saisie dans NocoDB) : 1 = cas avéré,
  -- 0 = pas un cas, vide = pas encore validé. Un cas validé (1 ou 0)
  -- n'est plus jamais supprimé automatiquement ; un cas à 0 n'est plus
  -- modifié ni recréé. Origine : ce qui a créé le cas
  cas_avere INTEGER CHECK (cas_avere IN (0, 1)),
  origine TEXT NOT NULL DEFAULT 'manuel'
      CHECK (origine IN ('pre_source','source','url','manuel'))
);

CREATE TABLE cas_auteurs (
  id INTEGER PRIMARY KEY,
  cas_id INTEGER NOT NULL REFERENCES cas(id) ON DELETE CASCADE,
  nom TEXT,
  auteur_type TEXT NOT NULL CHECK (auteur_type IN (
    'Élu-e','Parti politique','Groupuscule/collectif','Individu isolé-e',
    'Entreprise ou association tierce','État','Autorité religieuse',
    '(à préciser)')),
  orientation_id INTEGER REFERENCES orientations(id)
);

CREATE TABLE cas_communes (
  cas_id INTEGER NOT NULL REFERENCES cas(id) ON DELETE CASCADE,
  commune_id INTEGER NOT NULL REFERENCES communes(id),
  PRIMARY KEY (cas_id, commune_id)
);

CREATE TABLE cas_doublons (
  -- paires de cas qui décrivent sans doute le même événement (v19) :
  -- calculées par le rapport doublons_probables (rapports/doublons.py),
  -- tranchées par une relecture humaine (avis) ; avis_auto est réservé
  -- à une relecture automatique, jamais prise pour une décision
  id INTEGER PRIMARY KEY,
  cas_id_1 INTEGER NOT NULL REFERENCES cas(id) ON DELETE CASCADE,
  cas_id_2 INTEGER NOT NULL REFERENCES cas(id) ON DELETE CASCADE,
  groupe INTEGER,                    -- numéro de groupe au dernier calcul
  cas_principal_propose INTEGER REFERENCES cas(id) ON DELETE SET NULL,
  score INTEGER NOT NULL,            -- 0-100
  indices TEXT,                      -- « libellé +points ; ... »
  indices_json TEXT,                 -- [{"indice": ..., "points": ...}]
  donnees_manquantes TEXT,           -- « commune, date » : champ absent d'un des cas
  methode TEXT,                      -- version de la méthode de calcul
  date_calcul_utc TEXT NOT NULL,
  -- 0 : la paire n'est plus au seuil au dernier calcul (ligne et avis gardés)
  au_seuil INTEGER NOT NULL DEFAULT 1 CHECK (au_seuil IN (0, 1)),
  avis_auto TEXT CHECK (avis_auto IN ('doublon', 'différent', 'incertain')),
  justification_auto TEXT,
  moteur_avis_auto TEXT,
  date_avis_auto_utc TEXT,
  avis TEXT CHECK (avis IN ('doublon', 'différent', 'incertain')),
  commentaire TEXT,
  date_avis_utc TEXT,
  CHECK (cas_id_1 < cas_id_2),
  UNIQUE (cas_id_1, cas_id_2)
);
CREATE INDEX idx_cas_doublons_cas_2 ON cas_doublons(cas_id_2);
CREATE INDEX idx_cas_doublons_avis ON cas_doublons(avis, au_seuil);

CREATE TABLE cas_sources (
  cas_id INTEGER NOT NULL REFERENCES cas(id) ON DELETE CASCADE,
  url TEXT NOT NULL,
  media_id INTEGER REFERENCES fournisseur_source(id),
  -- articles du cas ; vidés si la page ou l'article est supprimé
  -- (v15) : le cas et son URL de référence restent
  source_id INTEGER REFERENCES sources(id) ON DELETE SET NULL,
  pre_source_id INTEGER REFERENCES pre_sources(id) ON DELETE SET NULL,
  PRIMARY KEY (cas_id, url)
);

-- ---- journal des tentatives (v4, append-only) ----

CREATE TABLE journal_lectures (
  id INTEGER PRIMARY KEY,
  flux_id INTEGER REFERENCES flux(id) ON DELETE SET NULL,
  media_id INTEGER REFERENCES fournisseur_source(id) ON DELETE SET NULL,
  date_tentative_utc TEXT NOT NULL,
  duree_s REAL,
  statut TEXT NOT NULL CHECK (statut IN ('succès','échec')),
  nb_items INTEGER,
  nb_nouveaux INTEGER,
  nb_doublons INTEGER,
  diagnostic TEXT
);

CREATE TABLE journal_scrapings (
  id INTEGER PRIMARY KEY,
  url TEXT NOT NULL,
  source_id INTEGER REFERENCES sources(id) ON DELETE SET NULL,
  pre_source_id INTEGER REFERENCES pre_sources(id) ON DELETE SET NULL,
  media_id INTEGER REFERENCES fournisseur_source(id) ON DELETE SET NULL,
  date_tentative_utc TEXT NOT NULL,
  duree_s REAL,
  statut TEXT NOT NULL CHECK (statut IN ('succès','échec')),
  no_tentative INTEGER NOT NULL DEFAULT 1,
  statut_contenu TEXT,
  paywall INTEGER,
  taille_titre INTEGER,
  taille_sous_titre INTEGER,
  taille_contenu INTEGER,
  diagnostic TEXT
);

-- ---- index ----

CREATE INDEX idx_pre_sources_url_page ON pre_sources(url_page);
CREATE INDEX idx_pre_sources_url_norm ON pre_sources(url_norm);
CREATE INDEX idx_sources_url_norm ON sources(url_norm);
CREATE INDEX idx_pre_sources_cas_possible ON pre_sources(cas_possible);
CREATE INDEX idx_sources_cas_possible ON sources(cas_possible);

-- ---- v12 : exécutions et historique des extractions ----

-- une ligne par exécution d'un traitement (relance du scoring,
-- passage du poller...) : permet de comparer deux exécutions
CREATE TABLE executions (
  id INTEGER PRIMARY KEY,
  nature TEXT NOT NULL,              -- relance, poller...
  moteurs TEXT,                      -- moteurs et versions utilisés
  parametres TEXT,                   -- options de lancement
  debut_utc TEXT NOT NULL,
  fin_utc TEXT,
  nb_cibles INTEGER,
  commentaire TEXT
);

-- champs de la grille extraits d'une cible, une ligne par champ et
-- par exécution (historique : jamais remplacé), avec la confiance
-- H / M / F et l'indice qui l'explique ; auteurs et communes : une
-- ligne par valeur
CREATE TABLE extractions_champs (
  id INTEGER PRIMARY KEY,
  execution_id INTEGER REFERENCES executions(id) ON DELETE SET NULL,
  cible_type TEXT NOT NULL CHECK (cible_type IN ('pre_source','source')),
  cible_id INTEGER NOT NULL,
  champ TEXT NOT NULL,
  valeur TEXT NOT NULL DEFAULT '',
  confiance TEXT NOT NULL DEFAULT '' CHECK (confiance IN ('H','M','F','')),
  indice TEXT,
  moteur_version TEXT NOT NULL,
  date_extraction_utc TEXT NOT NULL
);
CREATE INDEX idx_extractions_champs_cible
    ON extractions_champs(cible_type, cible_id, champ);
CREATE INDEX idx_extractions_champs_execution
    ON extractions_champs(execution_id);

-- dernière valeur AUTOMATIQUE écrite dans chaque champ d'un cas :
-- un champ dont la valeur actuelle en diffère a été modifié à la
-- main et n'est plus jamais écrasé par l'extraction
CREATE TABLE cas_champs_auto (
  cas_id INTEGER NOT NULL REFERENCES cas(id) ON DELETE CASCADE,
  champ TEXT NOT NULL,
  valeur TEXT,
  confiance TEXT,
  cible_type TEXT,
  cible_id INTEGER,
  execution_id INTEGER REFERENCES executions(id) ON DELETE SET NULL,
  date_utc TEXT,
  PRIMARY KEY (cas_id, champ)
);

CREATE INDEX idx_pre_sources_prioritaire ON pre_sources(prioritaire);
CREATE INDEX idx_sources_media ON sources(media_id);
CREATE INDEX idx_sources_id_editeur ON sources(id_editeur);
CREATE INDEX idx_sources_a_rescraper ON sources(a_rescraper);
CREATE INDEX idx_flux_media ON flux(media_id);
CREATE INDEX idx_journal_lectures_flux ON journal_lectures(flux_id, id);
CREATE INDEX idx_journal_scrapings_url ON journal_scrapings(url, id);
-- v15 : jointures des rapports, des priorités et du repérage des
-- médias qui bloquent
CREATE INDEX idx_cas_sources_pre_source ON cas_sources(pre_source_id);
CREATE INDEX idx_cas_sources_source ON cas_sources(source_id);
CREATE INDEX idx_pre_sources_source ON pre_sources(source_id);
CREATE INDEX idx_journal_scrapings_media ON journal_scrapings(media_id, id);
"""


def maintenant_utc():
    from datetime import datetime
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def creer(chemin):
    """Crée la base au chemin donné : SCHEMA complet, référentiel des
    orientations, versions 3 à SCHEMA_CIBLE dans schema_version."""
    conn = BASE.connecter(chemin)
    try:
        conn.executescript(SCHEMA)
        for version in range(3, SCHEMA_CIBLE + 1):
            conn.execute(
                "INSERT INTO schema_version (version, applique_utc) "
                "VALUES (?, ?)", (version, maintenant_utc()))
        conn.executemany(
            "INSERT INTO orientations (nom, famille) VALUES (?, ?)",
            ORIENTATIONS)
        conn.commit()
        tables = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "ORDER BY name")]
        nb = conn.execute("SELECT COUNT(*) FROM orientations").fetchone()
        log(f"[OK] base créée : {chemin}")
        log(f"      {len(tables)} tables : {', '.join(tables)}")
        log(f"      orientations : {nb[0]} libellés (avec famille)")
        log(f"      schema_version = {SCHEMA_CIBLE} "
            f"(viders de fournisseurs/flux : à alimenter)")
    finally:
        conn.close()


def parser_arguments():
    """Options de la ligne de commande (voir --help)."""
    ap = argparse.ArgumentParser(
        description="Créer une base À NEUF au schema "
                    f"v{SCHEMA_CIBLE} (aucun import).")
    CHEMINS.ajouter_option_db(ap, aide="base à créer")
    ap.add_argument("--recommencer", action="store_true",
                    help="écraser la base si elle existe déjà"
                         " (données perdues)")
    return ap.parse_args()


def main():
    """Ligne de commande : options dans --help, usage dans l'en-tête du module."""
    args = parser_arguments()
    JOURNAL.configurer("migration")
    # chemin relatif -> depuis le dossier du travail, quel que soit le
    # dossier de lancement (commun/chemins.py)
    args.db = CHEMINS.chemin_a_creer(args.db)
    dossier = os.path.dirname(os.path.abspath(args.db))
    if dossier:
        os.makedirs(dossier, exist_ok=True)
    if os.path.exists(args.db) and not args.recommencer:
        log(f"[REFUS] {args.db} existe déjà. Pour la METTRE À JOUR "
            f"(schéma v{SCHEMA_CIBLE}), utilisez maj_base.py ; pour "
            f"la recréer à vide : --recommencer.")
        sys.exit(1)
    if os.path.exists(args.db):
        os.remove(args.db)
    creer(args.db)
    sys.exit(0)


if __name__ == "__main__":
    main()
