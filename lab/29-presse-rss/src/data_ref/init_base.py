#!/usr/bin/env python3
"""init_base.py — création d'une base vide

Crée la base avec toutes les tables du modèle (SCHEMA ci-dessous,
commenté table par table ; champs expliqués dans
docs/schema-base.md) et remplit le référentiel des orientations
politiques (data_ref/orientations.py). Aucune autre donnée.

Trois couches :
  * stockage brut : médias, flux, articles repérés dans les flux
    (pre_sources), pages lues (sources) ;
  * détection : scores, valeurs extraites des articles, exécutions ;
  * analyse : cas d'entrave, auteurs, communes, articles, doublons.
S'y ajoutent les référentiels (communes, orientations) et les journaux
de la collecte.

Conventions : dates en texte « AAAA-MM-JJ HH:MM:SS » UTC (colonnes
*_utc) ; booléens en INTEGER 0/1, vide = pas encore tranché.

La version du schéma est enregistrée dans schema_version : toute
évolution de SCHEMA augmente SCHEMA_CIBLE et met à jour
docs/schema-base.md.

Refus d'écraser une base existante, sauf --recommencer (données
perdues) ; refus dans tous les cas si le poller tourne sur la base.

Usage :
  uv run python src/data_ref/init_base.py                 # lab/data/libertes_culturelles.db
  uv run python src/data_ref/init_base.py --db AUTRE.db
  uv run python src/data_ref/init_base.py --recommencer   # efface et recrée
"""

import argparse
import os
import sys
from datetime import UTC, datetime

# Lancement comme fichier (uv run python src/data_ref/init_base.py) : le
# dossier src/ est ajouté au chemin de recherche des imports
# (« from commun import ... »). Inutile depuis src/ : uv run python -m data_ref.init_base
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from commun import base as BASE
from commun import chemins as CHEMINS
from commun import journal as JOURNAL
from data_ref.orientations import ORIENTATIONS

SCHEMA_CIBLE = 19

SCHEMA = """
-- Version du schéma de la base : les scripts la lisent pour refuser une
-- base trop ancienne.
CREATE TABLE schema_version (
  version INTEGER PRIMARY KEY,
  applique_utc TEXT NOT NULL
);

-- ---- stockage brut ----

-- Fournisseurs de sources : surtout des médias, mais aussi associations,
-- organisations publiques, syndicats (type : texte libre). Une ligne par
-- fournisseur ; blocage_anti_bot : renseigné si le site refuse la lecture
-- de ses pages.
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

-- Flux lus par le poller (RSS, sitemap, recherche Google actualités) :
-- une ligne par URL de flux, rattachée à son fournisseur, avec l'état et
-- les statistiques de lecture.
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

-- Pages d'articles lues sur le site du média : titre, texte, URL et dates
-- de la page. Une ligne par page ; les articles seulement repérés dans un
-- flux sont dans pre_sources.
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
  -- validations humaines : cas_flag_reel (mise au point du modèle de
  -- détection), cas_sma (revue par un utilisateur métier)
  cas_flag_reel INTEGER CHECK (cas_flag_reel IN (0, 1)),
  cas_sma INTEGER CHECK (cas_sma IN (0, 1)),
  date_import_utc TEXT,
  -- identification de la page, remplie à chaque lecture
  url_finale TEXT, url_canonique TEXT, og_url TEXT,
  id_editeur TEXT,
  date_publication_page TEXT, date_modification_page TEXT,
  est_live TEXT, disparu_utc TEXT,
  -- 1 : page à relire au prochain passage
  a_rescraper INTEGER NOT NULL DEFAULT 0,
  -- URL nettoyée (commun/urls.py) : clé de dédoublonnage et de liaison
  -- avec pre_sources.url_norm
  url_norm TEXT,
  -- dernier score de détection (0-100) et décision : cas_possible = 1 si
  -- le score atteint le seuil des sources (config/parametres.toml,
  -- [detection]), 0 sinon, vide si la page n'est pas scorée ;
  -- historique dans scores
  score_detection INTEGER,
  cas_possible INTEGER CHECK (cas_possible IN (0, 1)),
  date_detection_utc TEXT
);

-- Articles repérés dans un flux, avant lecture de leur page : titre et
-- résumé donnés par le flux. Une ligne par article ; source_id pointe vers
-- la page une fois lue.
CREATE TABLE pre_sources (
  id INTEGER PRIMARY KEY,
  flux_id INTEGER REFERENCES flux(id),
  media_id INTEGER REFERENCES fournisseur_source(id),
  date_publication_utc TEXT,
  titre TEXT, contenu_rss TEXT,
  url_page TEXT,
  -- page lue de l'article ; vidé si la page est supprimée
  source_id INTEGER REFERENCES sources(id) ON DELETE SET NULL,
  copyright TEXT,
  taille_titre_rss INTEGER, taille_contenu_rss INTEGER,
  -- validation humaine (mise au point du modèle de détection)
  cas_flag_reel INTEGER CHECK (cas_flag_reel IN (0, 1)),
  date_import_utc TEXT,
  guid TEXT,                       -- identifiant donné par le flux RSS
  -- 1 : page à lire en premier
  prioritaire INTEGER NOT NULL DEFAULT 0,
  -- url_origine = lien exact reçu dans le flux (lien de redirection
  -- Google compris), jamais modifié ; url_page = URL finale de l'article ;
  -- url_norm = URL nettoyée (commun/urls.py), clé de dédoublonnage et de
  -- liaison
  url_origine TEXT,
  url_norm TEXT,
  -- dernier score de détection (0-100) et décision : cas_possible = 1 si
  -- le score atteint le seuil des pre_sources (config/parametres.toml,
  -- [detection]) : un cas est créé et la page est lue en priorité ;
  -- 0 = écartée ; vide = pas encore scorée ; historique dans scores
  score_detection INTEGER,
  cas_possible INTEGER CHECK (cas_possible IN (0, 1)),
  date_detection_utc TEXT,
  UNIQUE (flux_id, url_page)
);

-- ---- référentiels ----

-- Communes françaises (référentiel INSEE, à importer) : relie un cas à son
-- ou ses lieux.
CREATE TABLE communes (
  id INTEGER PRIMARY KEY,
  code_insee TEXT UNIQUE,
  nom TEXT NOT NULL,
  -- population municipale (si le fichier importé la donne) : départage
  -- les communes de même nom
  population INTEGER
);
CREATE INDEX idx_communes_nom ON communes(nom);

-- Orientations politiques des auteurs d'entrave, avec leur famille.
-- Remplie à la création de la base (data_ref/orientations.py).
CREATE TABLE orientations (
  id INTEGER PRIMARY KEY,
  nom TEXT NOT NULL UNIQUE,
  famille TEXT
);

-- ---- détection ----

-- Historique des scores de détection : une ligne par calcul, pour un
-- article de flux ou une page (cible_type + cible_id). Le dernier score est
-- recopié dans pre_sources et sources.
CREATE TABLE scores (
  id INTEGER PRIMARY KEY,
  cible_type TEXT NOT NULL CHECK (cible_type IN ('pre_source','source')),
  cible_id INTEGER NOT NULL,
  score INTEGER,
  criteres TEXT,
  moteur_version TEXT NOT NULL,
  date_score_utc TEXT NOT NULL,
  -- exécution qui a produit le score (table executions)
  execution_id INTEGER
);
CREATE INDEX idx_scores_cible ON scores(cible_type, cible_id, date_score_utc);

-- Détail d'un score, pour l'expliquer : une ligne « décision »,
-- éventuellement une ligne « hors périmètre » (raison), puis une ligne par
-- critère (valeurs = contribution signée, ex. « +1.06 »).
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

-- Exécutions des traitements (scoring, poller) : une ligne par lancement.
-- Rattache scores et extractions à leur lancement, pour en comparer deux.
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

-- Historique des valeurs de la grille extraites d'un article : une ligne
-- par champ et par exécution (auteurs et communes : une par valeur), avec
-- la confiance (H haute, M moyenne, F faible) et l'indice qui l'explique.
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

-- ---- analyse ----

-- Cas d'entrave à la liberté de création ou de diffusion, décrits selon la
-- grille de saisie (« (à préciser) » = valeur d'attente). Créés
-- automatiquement depuis un article ou saisis à la main.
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
  -- validation humaine (saisie dans NocoDB) : 1 = cas avéré, 0 = pas un
  -- cas, vide = pas encore validé. Un cas validé (1 ou 0) n'est jamais
  -- supprimé automatiquement ; un cas à 0 n'est ni modifié ni recréé
  cas_avere INTEGER CHECK (cas_avere IN (0, 1)),
  -- ce qui a créé le cas
  origine TEXT NOT NULL DEFAULT 'manuel'
      CHECK (origine IN ('pre_source','source','url','manuel'))
);

-- Auteurs de l'entrave (qui l'a décidée ou provoquée) : un ou plusieurs par
-- cas, avec leur type et leur orientation politique. La personne ou la
-- structure visée est dans cas.structure_ciblee.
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

-- Communes où se déroule le cas : une ligne par couple cas / commune.
CREATE TABLE cas_communes (
  cas_id INTEGER NOT NULL REFERENCES cas(id) ON DELETE CASCADE,
  commune_id INTEGER NOT NULL REFERENCES communes(id),
  PRIMARY KEY (cas_id, commune_id)
);

-- Paires de cas qui décrivent sans doute le même événement, avec leur score
-- de ressemblance. Tranchées par une relecture humaine (avis) ; avis_auto
-- est réservé à une relecture automatique, jamais prise pour une décision.
CREATE TABLE cas_doublons (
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

-- Articles d'un cas : une ligne par article, avec l'URL à citer et les liens
-- vers la page lue (source_id) et l'article du flux (pre_source_id).
CREATE TABLE cas_sources (
  cas_id INTEGER NOT NULL REFERENCES cas(id) ON DELETE CASCADE,
  url TEXT NOT NULL,
  media_id INTEGER REFERENCES fournisseur_source(id),
  -- vidés si la page ou l'article est supprimé : le cas et l'URL restent
  source_id INTEGER REFERENCES sources(id) ON DELETE SET NULL,
  pre_source_id INTEGER REFERENCES pre_sources(id) ON DELETE SET NULL,
  PRIMARY KEY (cas_id, url)
);

-- Dernière valeur automatique écrite dans chaque champ d'un cas : si la
-- valeur actuelle du cas est différente, elle a été corrigée à la main et
-- n'est plus écrasée.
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

-- ---- journaux de la collecte (lignes ajoutées, jamais modifiées) ----

-- Lectures de flux : une ligne par tentative, avec le nombre d'articles
-- trouvés ou la cause de l'échec (diagnostic).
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

-- Lectures de pages : une ligne par tentative, avec le résultat ou la cause
-- de l'échec. Sert aussi à repérer les médias qui bloquent.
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
CREATE INDEX idx_pre_sources_prioritaire ON pre_sources(prioritaire);
CREATE INDEX idx_sources_media ON sources(media_id);
CREATE INDEX idx_sources_id_editeur ON sources(id_editeur);
CREATE INDEX idx_sources_a_rescraper ON sources(a_rescraper);
CREATE INDEX idx_flux_media ON flux(media_id);
CREATE INDEX idx_journal_lectures_flux ON journal_lectures(flux_id, id);
CREATE INDEX idx_journal_scrapings_url ON journal_scrapings(url, id);
CREATE INDEX idx_cas_sources_pre_source ON cas_sources(pre_source_id);
CREATE INDEX idx_cas_sources_source ON cas_sources(source_id);
CREATE INDEX idx_pre_sources_source ON pre_sources(source_id);
CREATE INDEX idx_journal_scrapings_media ON journal_scrapings(media_id, id);
"""


def maintenant_utc():
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def creer(chemin):
    """Crée la base au chemin donné : SCHEMA complet, référentiel des
    orientations, version du schéma."""
    conn = BASE.connecter(chemin)
    try:
        conn.executescript(SCHEMA)
        conn.execute(
            "INSERT INTO schema_version (version, applique_utc) "
            "VALUES (?, ?)", (SCHEMA_CIBLE, maintenant_utc()))
        conn.executemany(
            "INSERT INTO orientations (nom, famille) VALUES (?, ?)",
            ORIENTATIONS)
        conn.commit()
        tables = sorted(BASE.tables(conn))
        nb = conn.execute("SELECT COUNT(*) FROM orientations").fetchone()
        log(f"[OK] base créée : {chemin}")
        log(f"      {len(tables)} tables : {', '.join(tables)}")
        log(f"      orientations : {nb[0]} libellés (avec famille)")
        log(f"      schema_version = {SCHEMA_CIBLE} "
            "(médias et flux : à ajouter)")
    finally:
        conn.close()


def parser_arguments():
    """Options de la ligne de commande (voir --help)."""
    ap = argparse.ArgumentParser(
        description=f"Créer une base vide (schéma v{SCHEMA_CIBLE}).")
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
    if os.path.exists(args.db):
        if not args.recommencer:
            log(f"[REFUS] {args.db} existe déjà. Pour la recréer à vide "
                "(données perdues) : --recommencer.")
            sys.exit(1)
        verrou = BASE.VerrouExecution(args.db, "poller")
        if verrou.est_tenu():
            log("[REFUS] le poller tourne sur cette base "
                f"({verrou.description()}) : l'arrêter d'abord.")
            sys.exit(1)
        os.remove(args.db)
    creer(args.db)
    sys.exit(0)


if __name__ == "__main__":
    main()
