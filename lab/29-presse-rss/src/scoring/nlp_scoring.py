"""
nlp_scoring.py v4.1 — détection des cas branchée sur la base SQLite
=================================================================

DFG libertés culturelles. Pour chaque article (pre_source : résumé du
flux ; source : page scrapée) :

  1. score de détection v2 (score_detection.py, modèle
     modele_score_v2.json) : une ligne AJOUTÉE à scores (historique)
     et le détail des critères dans scores_criteres ; la cible reçoit
     score_detection (0-100), cas_possible (1 si le score atteint le
     seuil de config/parametres.toml, [detection], sinon 0) et
     date_detection_utc ;
  2. contrôle du périmètre (perimetre.py) : autre langue que le
     français ou cas à l'étranger -> écartée quel que soit le score,
     raison dans scores_criteres (critère « hors périmètre ») ;
  3. décision (seuil unique) : une cible « retenir » est un CAS
     POSSIBLE -> cas dans la grille (cas, cas_auteurs, cas_communes,
     cas_sources, cas_champs_auto) rempli par l'extraction des champs
     (extraction_grille.py) et les victimes (victimes.py), à valider
     par une personne dans NocoDB (cas.cas_avere) ; la source d'un
     article déjà retenu complète son cas même sous le seuil ; une
     cible qui n'est plus retenue perd son cas s'il n'a été ni validé
     ni retouché à la main.

Règles des cas : UN SEUL cas par article (la source complète le cas de
sa pre_source) ; priorité saisie manuelle > source > pre_source ; une
correction manuelle n'est jamais écrasée ; un cas validé avéré
(cas_avere = 1) n'est que complété, un cas validé non avéré
(cas_avere = 0) n'est plus modifié ni recréé.

Historique des versions : docs/historique-versions.md.

Deux usages :

1. Branché au poller : scorer_pre_source(conn, id, titre, contenu_rss)
   après l'insertion d'une pre_source ; scorer_source(conn, id, titre,
   sous_titre, contenu, url) après un scraping. Interrupteurs :
   ACTIF (module), option --sans-nlp du poller.

2. Relance sur toute la base (CLI) :
     uv run python src/scoring/nlp_scoring.py
   Options : --cible pre_sources|sources|toutes, --max N,
   --seulement-nouvelles (cibles sans score du modèle actuel),
   --modele <fichier>, --extraction-seule (refaire l'extraction des
   candidats sans rescorer). Chaque relance est une ligne de la table
   executions (scores et extractions rattachés par execution_id).
   Base au schéma v17 requise (data_ref/maj_base.py).

Les fonctions peuvent lever : le poller isole ses appels (try/except).
"""

import argparse
import os
import sqlite3
import sys
from datetime import UTC, datetime

# Lancement comme fichier (uv run python src/scoring/nlp_scoring.py) : le
# dossier src/ est ajouté au chemin de recherche des imports
# (« from commun import ... »). Inutile depuis src/ : uv run python -m scoring.nlp_scoring
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cas import cas_entrave as GRILLE  # grille des cas DFG
from commun import base as BASE
from commun import chemins as CHEMINS
from commun import journal as JOURNAL
from commun import reglages as REGLAGES
from commun import urls as URLS  # règles d'URL communes
from scoring import extraction_grille as EXT  # champs de la grille
from scoring import perimetre as PERIM  # langue, cas à l'étranger
from scoring import score_detection as SD  # score v2, poids appris
from scoring import victimes as VICTIMES  # victimes : structure ciblée

VERSION = "v4.1"
# libellé de ce module dans la table executions
LIBELLE_MOTEUR = "nlp_scoring v4.0"
# schéma minimal de la base (data_ref/maj_base.py)
SCHEMA_MINIMAL = 17

# Score modèle chargé une fois au premier usage (charger_v2) ;
# None = indisponible (fichier absent ou illisible) : rien n'est alors
# scoré (message), le poller continue sans détection.
MODELE_V2 = None
_MODELE_V2_CHARGE = False
# décision du score qui fait d'une cible un cas possible
# (colonne cas_possible = 1, lue par les autres traitements)
DECISION_CAS = SD.DECISION_CAS

# Relance sur toute la base : validation (commit) tous les N
# cibles, pour ne pas garder un verrou d'écriture pendant toute la
# relance et ne rien perdre en cas d'interruption.
TAILLE_PAQUET = 500


class RefusBase(Exception):
    """Base incompatible avec ce module (table/colonne absente ou
    type inattendu) : message à afficher, arrêt du programme
    décidé par l'appelant (main)."""
ACTIF = True          # commutable par le poller (option --sans-nlp)


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def maintenant_sql():
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")


def desactiver():
    global ACTIF
    ACTIF = False


# ----------------------------------------------------------------
# candidats et brouillons de cas dans la grille DFG
# ----------------------------------------------------------------
# cible retenue (cas_possible = 1) -> cas possible persisté avec la
# grille cas_entrave ; plus retenue -> le cas NON VALIDÉ et NON AFFINÉ
# de la cible est retiré de la table cas.

TABLE_CIBLE = {"pre_source": "pre_sources", "source": "sources"}
A_PRECISER = GRILLE.A_PRECISER

# exécution en cours (table executions) : rattachée aux scores
# et aux extractions écrits ; None hors exécution déclarée
EXECUTION_ID = None
# confiances d'extraction reportées dans un brouillon de cas (les
# autres valeurs restent « (à préciser) » / vides) :
# config/parametres.toml, [extraction] confiances_retenues
CONFIANCES_RETENUES = tuple(REGLAGES.valeur(
    "parametres", "extraction", "confiances_retenues", defaut=["H", "M"]))
# référentiel des communes de l'extraction, chargé une fois par base
_REF_EXTRACTION = {}

_COMMUNES_REF: dict = {}      # cache par chemin de base (référentiel INSEE)


def _chemin_base(conn):
    """Chemin du fichier de la connexion (clé du cache communes)."""
    for ligne in conn.execute("PRAGMA database_list"):
        fichier = ligne[2] if len(ligne) > 2 else ""
        if fichier:
            return os.path.abspath(fichier)
    return ":memory:"


def charger_communes(conn):
    """Référentiel des communes EN MÉMOIRE, caché par chemin de
    base : {GRILLE._norm(nom): [(id, nom), ...]} — les homonymes
    (plusieurs id pour un même nom) sont tous conservés."""
    cle = _chemin_base(conn)
    if cle in _COMMUNES_REF:
        return _COMMUNES_REF[cle]
    ref: dict = {}
    for identifiant, nom in conn.execute(
            "SELECT id, nom FROM communes"):
        ref.setdefault(GRILLE._norm(nom), []).append(
            (identifiant, nom))
    _COMMUNES_REF[cle] = ref
    return ref


_MOTS_RE = __import__("re").compile(r"[\w À-ÿ'’-]+", __import__("re").UNICODE)


def _couper_mots(texte):
    """Mots candidats d'une séquence (n-grammes : le 1er mot doit
    garder son initiale majuscule pour matcher un nom de commune).
    Les séquences (groupes d'un même nom propre, ex « l'île
    de Groix ») sont RECOUPÉES en mots — les n-grammes tombent
    ainsi sur le nom seul, au milieu d'une séquence plus longue."""
    return [mot for seq in _MOTS_RE.findall(texte or "")
            for mot in seq.split()]


def detecter_communes_referentiel(texte, ref):
    """Communes du référentiel présentes dans le texte : n-grammes
    de 1 à 4 MOTS (le 1er avec initiale majuscule) confrontés au
    dict du référentiel ; le plus long gagne. Insensible à la casse
    et aux accents (GRILLE._norm). Retourne une liste de noms
    canoniques (unitaire : si plusieurs communes portent le même
    nom, toutes sont liées au cas)."""
    trouves, vus = [], set()
    mots = _couper_mots(texte)
    for i, debut in enumerate(mots):
        if not debut or not debut[0].isupper():
            continue
        for taille in (4, 3, 2, 1):
            if i + taille > len(mots):
                continue
            cle = GRILLE._norm(" ".join(mots[i:i + taille]))
            if cle in ref:
                if cle not in vus:
                    vus.add(cle)
                    trouves.extend(nom for _, nom in ref[cle])
                break   # le plus long possible pour cette position
    return trouves


def _infos_cible(conn, cible_type, cible_id):
    """(titre, description, date_cas, url, media_id, media_nom) de la
    cible, pour remplir le brouillon de cas."""
    if cible_type == "pre_source":
        r = conn.execute(
            "SELECT p.titre, p.contenu_rss, p.date_publication_utc, "
            "p.url_page, p.media_id, COALESCE(f.nom, '') "
            "FROM pre_sources p "
            "LEFT JOIN fournisseur_source f ON f.id = p.media_id "
            "WHERE p.id = ?", (cible_id,)).fetchone()
        if r:
            # URL proposée dans le cas : nettoyée, jamais un lien
            # Google (commun/urls.py, url_reference)
            r = (*r[:3], URLS.url_reference(url_page=r[3]) or r[3], *r[4:])
    else:
        r = conn.execute(
            "SELECT s.titre, s.contenu, s.date_publication_page, "
            "s.url_canonique, s.og_url, s.url_finale, s.url, "
            "s.media_id, COALESCE(f.nom, '') "
            "FROM sources s "
            "LEFT JOIN fournisseur_source f ON f.id = s.media_id "
            "WHERE s.id = ?", (cible_id,)).fetchone()
        if r:
            url = URLS.url_reference(url_canonique=r[3], og_url=r[4],
                                     url_finale=r[5], url_page=r[6])
            r = (*r[:3], url or r[5] or r[6], *r[7:])
    return r or ("", "", "", "", None, "")


def _cibles_liees(conn, cible_type, cible_id):
    """Cibles du même article : une pre_source et la source qu'elle
    a produite (pre_sources.source_id). Retourne {(type, id)}, la
    cible elle-même comprise."""
    cibles = {(cible_type, cible_id)}
    if cible_type == "pre_source":
        r = conn.execute("SELECT source_id FROM pre_sources WHERE id = ?",
                         (cible_id,)).fetchone()
        if r and r[0]:
            cibles.add(("source", r[0]))
    else:
        cibles |= {("pre_source", i) for (i,) in conn.execute(
            "SELECT id FROM pre_sources WHERE source_id = ?", (cible_id,))}
    return cibles


def _cas_lies(conn, cible_type, cible_id):
    """cas_id rattachés à la cible OU à l'autre cible du même
    article (une pre_source et sa source alimentent UN SEUL
    cas), du plus ancien au plus récent."""
    ids = set()
    for t, i in _cibles_liees(conn, cible_type, cible_id):
        colonne = "pre_source_id" if t == "pre_source" else "source_id"
        ids |= {r[0] for r in conn.execute(
            f"SELECT cas_id FROM cas_sources WHERE {colonne} = ?", (i,))}
    return sorted(ids)


def _autre_cible_candidate(conn, cas_id, cible_type, cible_id):
    """True si une AUTRE cible rattachée au cas (ou à l'article) est
    encore candidate : le cas ne doit alors pas être retiré."""
    cibles = set()
    for p, s in conn.execute(
            "SELECT pre_source_id, source_id FROM cas_sources "
            "WHERE cas_id = ?", (cas_id,)):
        if p:
            cibles |= _cibles_liees(conn, "pre_source", p)
        if s:
            cibles |= _cibles_liees(conn, "source", s)
    cibles.discard((cible_type, cible_id))
    for t, i in cibles:
        r = conn.execute(f"SELECT cas_possible FROM {TABLE_CIBLE[t]} "
                         f"WHERE id = ?", (i,)).fetchone()
        if r and r[0] == 1:
            return True
    return False


def _validation(conn, cas_id):
    """Validation humaine du cas (cas.cas_avere) : 1 = avéré, 0 = pas
    un cas, None = pas encore validé (ou cas inexistant)."""
    r = conn.execute("SELECT cas_avere FROM cas WHERE id = ?",
                     (cas_id,)).fetchone()
    return r[0] if r else None


def demarrer_execution(conn, nature, parametres="", moteurs=None):
    """Ouvre une exécution (une ligne executions) ; les scores et
    extractions écrits ensuite y sont rattachés (EXECUTION_ID).
    Retourne son id, ou None si la base n'a pas la table."""
    global EXECUTION_ID
    try:
        moteurs = moteurs or " + ".join(
            [LIBELLE_MOTEUR, EXT.LIBELLE]
            + ([SD.libelle(MODELE_V2)] if charger_v2() else []))
        EXECUTION_ID = conn.execute(
            "INSERT INTO executions (nature, moteurs, parametres, "
            "debut_utc) VALUES (?, ?, ?, ?)",
            (nature, moteurs, parametres, maintenant_sql())).lastrowid
    except sqlite3.Error:
        EXECUTION_ID = None
    return EXECUTION_ID


def terminer_execution(conn, nb_cibles=None, commentaire=None):
    """Ferme l'exécution en cours (date de fin, nombre de cibles)."""
    global EXECUTION_ID
    if EXECUTION_ID is not None:
        conn.execute(
            "UPDATE executions SET fin_utc = ?, nb_cibles = ?, "
            "commentaire = ? WHERE id = ?",
            (maintenant_sql(), nb_cibles, commentaire, EXECUTION_ID))
    EXECUTION_ID = None


# ----------------------------------------------------------------
# protection des corrections manuelles (table cas_champs_auto)
# ----------------------------------------------------------------
# Principe : à chaque écriture automatique d'un champ de cas, la
# valeur écrite est notée dans cas_champs_auto. Plus tard, si la
# valeur actuelle du cas DIFFÈRE de cette valeur notée (et n'est pas
# vide ni « (à préciser) »), quelqu'un l'a modifiée à la main : le
# champ n'est plus jamais réécrit. Aucune saisie supplémentaire
# n'est demandée à la personne qui corrige un cas.

CHAMPS_CAS_AUTO = ("titre", "description", "date_cas", "structure_ciblee",
                   "structure_ciblee_type", "type_entrave", "motif",
                   "consequence", "secteur")
VIDES = (None, "", A_PRECISER)
# champs de grille qu'un brouillon d'avant le schéma v12 laissait vides :
# une valeur présente y a forcément été saisie à la main
CHAMPS_GRILLE_ANCIENS = ("type_entrave", "motif", "consequence", "secteur")


def _valeurs_auto(conn, cas_id):
    """{champ: valeur automatique notée} d'un cas."""
    return dict(conn.execute(
        "SELECT champ, valeur FROM cas_champs_auto WHERE cas_id = ?",
        (cas_id,)))


def champ_modifie_a_la_main(actuelle, champ, valeurs_auto):
    """True si la valeur actuelle d'un champ vient d'une correction
    manuelle (voir le principe ci-dessus)."""
    if actuelle in VIDES:
        return False
    if champ not in valeurs_auto:
        # pas de valeur automatique notée (cas d'avant le schéma v12) : seuls
        # les champs de grille étaient laissés vides par l'automate
        return champ in CHAMPS_GRILLE_ANCIENS
    return actuelle != valeurs_auto[champ]


def cas_affine(conn, cas_id):
    """True si le cas a été relu : date_dernier_affinage_utc
    renseignée (marque explicite, utile quand les valeurs
    automatiques ont été jugées justes et donc laissées telles
    quelles), ou au moins un champ corrigé à la main."""
    ligne = conn.execute(
        f"SELECT {', '.join(CHAMPS_CAS_AUTO)}, date_dernier_affinage_utc "
        f"FROM cas WHERE id = ?", (cas_id,)).fetchone()
    if not ligne:
        return False
    if ligne[-1]:
        return True
    ligne = ligne[:-1]
    auto = _valeurs_auto(conn, cas_id)
    return any(champ_modifie_a_la_main(v, c, auto)
               for c, v in zip(CHAMPS_CAS_AUTO, ligne, strict=True))


def retirer_brouillon(conn, cible_type, cible_id):
    """Cible qui n'est plus retenue : retire son cas, sauf
      * si le cas est validé, avéré ou non (cas_avere renseigné ; un
        cas non avéré est gardé, il empêche de recréer le même cas) ;
      * si l'autre cible du même article est encore retenue (une
        source sous le seuil ne supprime pas le cas créé par sa
        pre_source retenue) ;
      * s'il a été corrigé à la main ou marqué relu (cas_affine),
        auquel cas il est conservé et signalé."""
    for cas_id in _cas_lies(conn, cible_type, cible_id):
        if _validation(conn, cas_id) is not None:
            continue
        if _autre_cible_candidate(conn, cas_id, cible_type, cible_id):
            continue
        if not cas_affine(conn, cas_id):
            # suppressions explicites : le PRAGMA foreign_keys est
            # un no-op dans une transaction, la cascade ne jouerait
            # pas forcément
            for table_enfant in ("cas_auteurs", "cas_communes",
                                  "cas_sources", "cas_champs_auto"):
                conn.execute(
                    f"DELETE FROM {table_enfant} WHERE cas_id = ?",
                    (cas_id,))
            conn.execute("DELETE FROM cas WHERE id = ?", (cas_id,))
        else:
            log(f"      [CAS] cas #{cas_id} conservé : affiné à la "
                "main alors que la cible repasse sous le seuil")


# ----------------------------------------------------------------
# extraction des champs de la grille (extraction_grille.py)
# ----------------------------------------------------------------

def referentiel_extraction(conn):
    """Référentiel des communes de l'extraction, chargé une fois par
    base (table communes)."""
    cle = _chemin_base(conn)
    if cle not in _REF_EXTRACTION:
        _REF_EXTRACTION[cle] = EXT.ReferentielCommunes.depuis_base(conn)
    return _REF_EXTRACTION[cle]


def extraire_cible(conn, cible_type, cible_id, horodatage=None, texte=None):
    """Extraction des champs de la grille d'une cible + historique
    (extractions_champs : une ligne par champ et par exécution).
    texte : texte déjà scoré (« titre\\ncorps ») ; sinon relu en base.
    La date de publication et l'URL sont toujours lues en base.
    Retourne le résultat de EXT.extraire."""
    if cible_type == "pre_source":
        r = conn.execute(
            "SELECT titre, contenu_rss, date_publication_utc, url_page "
            "FROM pre_sources WHERE id = ?", (cible_id,)).fetchone()
    else:
        r = conn.execute(
            "SELECT titre, TRIM(COALESCE(sous_titre, '') || ' ' || "
            "COALESCE(contenu, '')), date_publication_page, "
            "COALESCE(NULLIF(url_finale, ''), url) FROM sources "
            "WHERE id = ?", (cible_id,)).fetchone()
    titre, corps, date_pub, url = r or ("", "", "", "")
    if texte:
        titre, _, corps = texte.partition("\n")
    ext = EXT.extraire(cible_type, titre, corps, date_pub, url,
                       referentiel_extraction(conn))
    horodatage = horodatage or maintenant_sql()
    lignes = [(c, v, conf, ind) for c, (v, conf, ind)
              in ext["champs"].items() if v]
    lignes += [("auteur", f"{a['auteur_type']} | {a['nom']} | "
                f"{a['orientation'] or a['famille']}", a["confiance"], "")
               for a in ext["auteurs"]]
    lignes += [("commune", c["nom"], c["confiance"], c["note"])
               for c in ext["communes"]]
    lignes.append(("niveau", str(ext["niveau"]), "", ext["texte"]))
    conn.executemany(
        "INSERT INTO extractions_champs (execution_id, cible_type, "
        "cible_id, champ, valeur, confiance, indice, moteur_version, "
        "date_extraction_utc) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(EXECUTION_ID, cible_type, cible_id, c, v, conf or "", ind,
          EXT.LIBELLE, horodatage) for c, v, conf, ind in lignes])
    return ext


def _valeurs_brouillon(ext, titre_cible, date_cible, victimes):
    """Valeurs proposées pour les champs du cas à partir de
    l'extraction, et l'ensemble des champs TROUVÉS (valeur extraite
    de confiance H ou M ; la description courte compte toujours comme
    trouvée). Les autres reçoivent une valeur d'attente : titre et
    date de l'article, « (à préciser) », vide ; les victimes
    (victimes.py) servent de repli pour la structure ciblée."""
    champs = ext["champs"]
    # la description courte compte comme trouvée si l'extraction en
    # propose une (jamais une copie du titre : construire_description)
    trouves = {"description"} if champs["description"][0] else set()

    def retenue(champ, defaut):
        valeur, confiance, _ = champs.get(champ, ("", "", ""))
        if valeur and valeur != A_PRECISER and confiance in CONFIANCES_RETENUES:
            trouves.add(champ)
            return valeur
        return defaut
    valeurs = {
        "titre": retenue("titre", (titre_cible or "").strip()),
        # description courte (extrait de 2-3 phrases), jamais le texte
        # intégral de l'article ni une copie du titre : vide sinon
        "description": champs["description"][0] or "",
        "date_cas": retenue("date_cas", champs["date_cas"][0]
                            or (date_cible or "")[:10]),
        "structure_ciblee": retenue("structure_ciblee", None),
        "structure_ciblee_type": retenue("structure_ciblee_type", None),
    }
    for champ in ("type_entrave", "motif", "consequence", "secteur"):
        valeurs[champ] = retenue(champ, A_PRECISER)
    if not valeurs["structure_ciblee"] and victimes:
        valeurs["structure_ciblee"] = "; ".join(victimes)
        valeurs["structure_ciblee_type"] = "Artiste"
    if not valeurs["structure_ciblee"]:
        valeurs["structure_ciblee_type"] = None
    return valeurs, trouves


def _ids_orientations(conn):
    return {nom: i for i, nom in conn.execute(
        "SELECT id, nom FROM orientations")}


def _origine_creation(conn, cible_type, cible_id):
    """Origine d'un cas créé automatiquement : « url » pour une
    source saisie à la main (--urls, provenance urls_manuels), sinon
    le type de la cible."""
    if cible_type == "source":
        r = conn.execute("SELECT provenance FROM sources WHERE id = ?",
                         (cible_id,)).fetchone()
        if r and r[0] == "urls_manuels":
            return "url"
    return cible_type


def ecrire_brouillon(conn, cible_type, cible_id, texte, resultat,
                     horodatage):
    """Candidat : brouillon de cas rempli par l'EXTRACTION des champs
    de la grille (extraction_grille.py), puis persisté :
      * cas : titre, description COURTE, date, structure ciblée +
        type, type d'entrave, motif, conséquence, secteur ; une valeur
        n'est reportée que si sa confiance est H ou M, sinon
        « (à préciser) » (ou vide) ; origine ; cas_avere vide (à
        valider dans NocoDB) ;
      * cas_auteurs : auteurs extraits (type, nom, orientation) de
        confiance H ou M ;
      * cas_communes : communes extraites, reliées au référentiel ;
      * cas_sources : la cible (URL de référence, média, ids) ;
      * cas_champs_auto : valeurs automatiques écrites et la cible
        qui les a fournies.

    UN SEUL cas par article : une source complète le cas créé
    par sa pre_source (et inversement). Priorité des valeurs : saisie
    manuelle > source > pre_source :
      * un champ corrigé à la main n'est jamais réécrit ;
      * une valeur fournie par la source n'est pas remplacée par
        celle de la pre_source ;
      * une valeur d'attente ne remplace jamais une valeur trouvée ;
      * cas validé avéré (cas_avere = 1) : seuls les champs encore
        vides ou « (à préciser) » sont complétés ; cas validé non
        avéré (cas_avere = 0) : rien n'est modifié.
    Auteurs et communes ajoutés à la main sont gardés (seules les
    lignes automatiques précédentes sont remplacées)."""
    cas_ids = _cas_lies(conn, cible_type, cible_id)
    if len(cas_ids) > 1:
        # un seul cas par article : les cas en trop sont fusionnés
        principal = fusionner_cas_article(conn, cas_ids, horodatage)
        if principal:
            cas_ids = [principal]
    validation = _validation(conn, cas_ids[0]) if cas_ids else None
    if validation == 0:
        return cas_ids[0]
    titre, _, date_cas, url, media_id, _ = _infos_cible(
        conn, cible_type, cible_id)
    ext = extraire_cible(conn, cible_type, cible_id, horodatage, texte)
    victimes = [v for v in (resultat.get("victimes") or "").split("; ") if v]
    valeurs, trouves = _valeurs_brouillon(ext, titre, date_cas, victimes)
    if not valeurs["titre"]:
        valeurs["titre"] = f"{cible_type} #{cible_id}"
    orientations = _ids_orientations(conn)
    auteurs = [(a["nom"], a["auteur_type"], orientations.get(a["orientation"]))
               for a in ext["auteurs"]
               if a["confiance"] in CONFIANCES_RETENUES
               and a["auteur_type"] in GRILLE.TYPES_AUTEUR]
    communes = sorted({i for c in ext["communes"] for i in c["ids"]})

    if cas_ids:
        cas_id = cas_ids[0]
        actuelles = dict(zip(CHAMPS_CAS_AUTO, conn.execute(
            f"SELECT {', '.join(CHAMPS_CAS_AUTO)} FROM cas WHERE id = ?",
            (cas_id,)).fetchone(), strict=True))
        auto = _valeurs_auto(conn, cas_id)
        origines = dict(conn.execute(
            "SELECT champ, cible_type FROM cas_champs_auto WHERE cas_id = ?",
            (cas_id,)))
        a_ecrire = {}
        for champ, valeur in valeurs.items():
            actuelle = enregistree = actuelles.get(champ)
            if (champ == "description" and actuelle
                    and EXT.meme_que_titre(actuelle, titre)
                    and not champ_modifie_a_la_main(actuelle, champ, auto)):
                actuelle = ""          # ancienne copie du titre : remplaçable
            if champ_modifie_a_la_main(actuelle, champ, auto):
                continue                       # saisie manuelle
            if validation == 1 and actuelle not in VIDES:
                continue                       # cas avéré : compléter seulement
            if (cible_type == "pre_source"
                    and origines.get(champ) == "source"
                    and actuelle not in VIDES):
                continue                       # la source prime
            if champ not in trouves and actuelle not in VIDES:
                continue                       # pas de régression
            if not valeur and enregistree and validation == 1:
                continue                       # cas avéré : jamais vidé
            if valeur != enregistree:
                a_ecrire[champ] = valeur
        complements = {}
        if cible_type == "source":
            complements["niveau_donnees"] = "source"
        if a_ecrire or complements:
            maj = dict(a_ecrire, **complements)
            conn.execute(
                "UPDATE cas SET " + ", ".join(f"{c} = ?" for c in maj)
                + ", date_modification_utc = ? WHERE id = ?",
                [*list(maj.values()), horodatage, cas_id])
    else:
        a_ecrire = dict(valeurs)
        cas_id = conn.execute(
            "INSERT INTO cas (" + ", ".join(a_ecrire)
            + ", niveau_donnees, origine, date_creation_utc) "
            "VALUES (" + ", ".join("?" * (len(a_ecrire) + 3)) + ")",
            [*list(a_ecrire.values()), cible_type, _origine_creation(conn, cible_type, cible_id), horodatage]).lastrowid
        auto = {}
    confiances = {c: ext["champs"].get(c, ("", "", ""))[1]
                  for c in CHAMPS_CAS_AUTO}
    conn.executemany(
        "INSERT OR REPLACE INTO cas_champs_auto (cas_id, champ, valeur, "
        "confiance, cible_type, cible_id, execution_id, date_utc) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [(cas_id, c, v, confiances.get(c, ""), cible_type, cible_id,
          EXECUTION_ID, horodatage) for c, v in a_ecrire.items()])

    # auteurs et communes : complétés seulement (cas avéré), sinon
    # les lignes automatiques précédentes sont remplacées
    if validation != 1 or not conn.execute(
            "SELECT 1 FROM cas_auteurs WHERE cas_id = ?", (cas_id,)).fetchone():
        _ecrire_auteurs(conn, cas_id, auteurs, auto, cible_type, cible_id,
                        horodatage)
    if validation != 1 or not conn.execute(
            "SELECT 1 FROM cas_communes WHERE cas_id = ?", (cas_id,)).fetchone():
        _ecrire_communes(conn, cas_id, communes, auto, cible_type, cible_id,
                         horodatage)
    _lier_cible(conn, cas_id, cible_type, cible_id, url, media_id)
    return cas_id


def _ecrire_auteurs(conn, cas_id, auteurs, auto, cible_type, cible_id,
                    horodatage):
    """Les lignes cas_auteurs écrites automatiquement la fois
    précédente (notées dans cas_champs_auto, champ « auteurs », une
    ligne « nom<TAB>type<TAB>orientation » par auteur) sont
    remplacées ; les autres (ajoutées ou corrigées à la main) sont
    gardées. Pour un brouillon d'avant le schéma v12, les lignes automatiques
    sont celles de type « (à préciser) ». Une source sans auteur
    trouvé ne retire pas ceux de la pre_source."""
    precedents = auto.get("auteurs")
    if not auteurs and precedents:
        return
    if precedents is None:
        conn.execute("DELETE FROM cas_auteurs WHERE cas_id = ? AND "
                     "auteur_type = ?", (cas_id, A_PRECISER))
    else:
        for ligne in filter(None, precedents.split("\n")):
            nom, typ, ori = ([*ligne.split("\t"), "", "", ""])[:3]
            conn.execute(
                "DELETE FROM cas_auteurs WHERE cas_id = ? AND "
                "COALESCE(nom, '') = ? AND auteur_type = ? AND "
                "COALESCE(CAST(orientation_id AS TEXT), '') = ?",
                (cas_id, nom, typ, ori))
    for nom, typ, ori in auteurs:
        if not conn.execute(
                "SELECT 1 FROM cas_auteurs WHERE cas_id = ? AND nom = ?",
                (cas_id, nom)).fetchone():
            conn.execute(
                "INSERT INTO cas_auteurs (cas_id, nom, auteur_type, "
                "orientation_id) VALUES (?, ?, ?, ?)",
                (cas_id, nom, typ, ori))
    conn.execute(
        "INSERT OR REPLACE INTO cas_champs_auto (cas_id, champ, valeur, "
        "confiance, cible_type, cible_id, execution_id, date_utc) "
        "VALUES (?, 'auteurs', ?, '', ?, ?, ?, ?)",
        (cas_id, "\n".join(f"{n}\t{t}\t{'' if o is None else o}"
                           for n, t, o in auteurs),
         cible_type, cible_id, EXECUTION_ID, horodatage))


def _ecrire_communes(conn, cas_id, communes, auto, cible_type, cible_id,
                     horodatage):
    """Même principe que les auteurs (ids automatiques notés,
    séparés par des virgules)."""
    precedentes = auto.get("communes")
    if not communes and precedentes:
        return
    for i in filter(None, (precedentes or "").split(",")):
        conn.execute("DELETE FROM cas_communes WHERE cas_id = ? AND "
                     "commune_id = ?", (cas_id, int(i)))
    for i in communes:
        conn.execute("INSERT OR IGNORE INTO cas_communes (cas_id, "
                     "commune_id) VALUES (?, ?)", (cas_id, i))
    conn.execute(
        "INSERT OR REPLACE INTO cas_champs_auto (cas_id, champ, valeur, "
        "confiance, cible_type, cible_id, execution_id, date_utc) "
        "VALUES (?, 'communes', ?, '', ?, ?, ?, ?)",
        (cas_id, ",".join(str(i) for i in communes), cible_type, cible_id,
         EXECUTION_ID, horodatage))


def _lier_cible(conn, cas_id, cible_type, cible_id, url, media_id):
    """Rattache la cible au cas dans cas_sources. Une seule ligne par
    URL : la source d'une pre_source déjà rattachée (même URL de
    référence) complète la ligne existante (source_id) ; une URL de
    référence changée (règles de nettoyage enrichies) met la ligne à
    jour au lieu d'en créer une seconde. Puis une seule ligne par
    article (regrouper_lignes_cas : lien Google remplacé par l'URL de
    la page, pre_source et source réunies)."""
    url_cas = url or f"{cible_type}#{cible_id}"
    colonne = "source_id" if cible_type == "source" else "pre_source_id"
    if conn.execute(f"SELECT 1 FROM cas_sources WHERE cas_id = ? "
                    f"AND {colonne} = ?", (cas_id, cible_id)).fetchone():
        conn.execute(f"UPDATE OR IGNORE cas_sources SET url = ? "
                     f"WHERE cas_id = ? AND {colonne} = ?",
                     (url_cas, cas_id, cible_id))
        maj = None
    else:
        maj = conn.execute(
            f"UPDATE cas_sources SET {colonne} = ?, "
            f"media_id = COALESCE(media_id, ?) "
            f"WHERE cas_id = ? AND url = ? AND {colonne} IS NULL",
            (cible_id, media_id, cas_id, url_cas))
    if maj is not None and maj.rowcount == 0:
        conn.execute(
            "INSERT OR IGNORE INTO cas_sources (cas_id, url, media_id, "
            "source_id, pre_source_id) VALUES (?, ?, ?, ?, ?)",
            (cas_id, url_cas, media_id,
             cible_id if cible_type == "source" else None,
             cible_id if cible_type == "pre_source" else None))
    # une ligne par article (lien Google remplacé, pre_source et source
    # d'un même article réunies)
    regrouper_lignes_cas(conn, cas_id)


def url_article(conn, source_id, pre_source_id):
    """URL de référence d'un article (commun/urls.py, url_reference) :
    celle de la page scrapée (URL canonique, og:url, URL finale, URL
    demandée) si elle est connue, sinon celle de la pre_source ; jamais
    un lien Google. '' si aucune ne convient."""
    if source_id:
        r = conn.execute("SELECT url_canonique, og_url, url_finale, url "
                         "FROM sources WHERE id = ?", (source_id,)).fetchone()
        if r and (url := URLS.url_reference(*r)):
            return url
    if pre_source_id:
        r = conn.execute("SELECT url_page FROM pre_sources WHERE id = ?",
                         (pre_source_id,)).fetchone()
        if r and (url := URLS.url_reference(url_page=r[0])):
            return url
    return ""


def cas_touche(conn, cas_id):
    """True si le cas a été validé (cas_avere renseigné) ou corrigé à
    la main (cas_affine) : il porte une décision humaine."""
    return _validation(conn, cas_id) is not None or cas_affine(conn, cas_id)


def fusionner_cas_article(conn, cas_ids, horodatage=None):
    """Plusieurs cas sur un même article (un seul cas par article) :
    fusion dans le cas principal. Arrive quand plusieurs entrées du
    même article (flux RSS, recherche Google...) ont chacune créé un
    cas avant que le lien Google soit résolu ou la page scrapée.

    Cas principal : celui qui porte une décision humaine (cas_touche),
    sinon le plus ancien. Fusion seulement si AU PLUS UN cas porte une
    décision humaine : sinon rien n'est fait (le rapport
    doublons_probables remonte la paire, indice « même article ») et
    None est retourné.
    Fusion : les articles des autres cas (cas_sources) passent au cas
    principal, une ligne par article (regrouper_lignes_cas) ; les
    autres cas sont supprimés avec leurs auteurs, communes et valeurs
    automatiques (automatiques par construction : ils ne portent pas
    de décision humaine ; le scoring de l'article les recalcule pour
    le cas principal). Retourne l'id du cas principal."""
    cas_ids = sorted(set(cas_ids))
    if len(cas_ids) < 2:
        return cas_ids[0] if cas_ids else None
    touches = [c for c in cas_ids if cas_touche(conn, c)]
    if len(touches) > 1:
        log(f"      [CAS] même article porté par plusieurs cas validés ou "
            f"corrigés ({', '.join(map(str, touches))}) : pas de fusion "
            "automatique, à trancher (rapport doublons_probables)")
        return None
    principal = touches[0] if touches else cas_ids[0]
    autres = [c for c in cas_ids if c != principal]
    for autre in autres:
        for url, media, sid, pid in conn.execute(
                "SELECT url, media_id, source_id, pre_source_id FROM "
                "cas_sources WHERE cas_id = ?", (autre,)).fetchall():
            if conn.execute("SELECT 1 FROM cas_sources WHERE cas_id = ? "
                            "AND url = ?", (principal, url)).fetchone():
                conn.execute(
                    "UPDATE cas_sources SET media_id = COALESCE(media_id, ?), "
                    "source_id = COALESCE(source_id, ?), "
                    "pre_source_id = COALESCE(pre_source_id, ?) "
                    "WHERE cas_id = ? AND url = ?", (media, sid, pid, principal, url))
            else:
                conn.execute(
                    "INSERT INTO cas_sources (cas_id, url, media_id, source_id, "
                    "pre_source_id) VALUES (?, ?, ?, ?, ?)",
                    (principal, url, media, sid, pid))
        # suppression explicite (indépendante du réglage des clés étrangères)
        for table in ("cas_sources", "cas_auteurs", "cas_communes",
                      "cas_champs_auto"):
            conn.execute(f"DELETE FROM {table} WHERE cas_id = ?", (autre,))
        if BASE.table_existe(conn, "cas_doublons"):
            conn.execute("DELETE FROM cas_doublons WHERE cas_id_1 = ? "
                         "OR cas_id_2 = ?", (autre, autre))
        conn.execute("DELETE FROM cas WHERE id = ?", (autre,))
    regrouper_lignes_cas(conn, principal)
    conn.execute("UPDATE cas SET date_modification_utc = ? WHERE id = ?",
                 (horodatage or maintenant_sql(), principal))
    log(f"      [CAS] même article : cas {', '.join(map(str, autres))} "
        f"fusionné(s) dans le cas {principal}")
    return principal


def cas_de_l_article(conn, pre_source_id=None, source_id=None):
    """Cas rattachés à un article : à sa pre_source, à sa page, ou aux
    autres pre_sources de la même page."""
    if pre_source_id and not source_id:
        r = conn.execute("SELECT source_id FROM pre_sources WHERE id = ?",
                         (pre_source_id,)).fetchone()
        source_id = r[0] if r else None
    if source_id:
        return _cas_lies(conn, "source", source_id)
    return _cas_lies(conn, "pre_source", pre_source_id) if pre_source_id else []


def regrouper_lignes_cas(conn, cas_id):
    """Une seule ligne cas_sources par article d'un cas, avec la
    meilleure URL de référence (url_article).

    Un même article peut avoir laissé plusieurs lignes : la pre_source
    rattachée quand son URL était encore un lien Google, puis sa page
    scrapée rattachée avec l'URL du média ; ou une pre_source et sa
    source rattachées séparément. Les lignes d'un même article (même
    source, ou pre_source dont la page est cette source) sont fondues
    en une : pre_source, source et média repris de l'une ou l'autre,
    URL recalculée. Une ligne seule dont l'URL est un lien Google
    reçoit l'URL de l'article si elle est connue. Retourne le nombre de
    lignes supprimées ou corrigées."""
    lignes = conn.execute(
        "SELECT url, media_id, source_id, pre_source_id FROM cas_sources "
        "WHERE cas_id = ?", (cas_id,)).fetchall()
    groupes = {}
    for url, media, sid, pid in lignes:
        if not sid and pid:
            r = conn.execute("SELECT source_id FROM pre_sources WHERE id = ?",
                             (pid,)).fetchone()
            sid_article = r[0] if r else None
        else:
            sid_article = sid
        cle = (("source", sid_article) if sid_article
               else ("pre_source", pid) if pid else ("url", url))
        groupes.setdefault(cle, []).append((url, media, sid, pid))
    corrigees = 0
    for (genre, ident), membres in groupes.items():
        sid = ident if genre == "source" else None
        pid = next((m[3] for m in membres if m[3]), None)
        media = next((m[1] for m in membres if m[1]), None)
        actuelles = [m[0] for m in membres]
        meilleure = (url_article(conn, sid, pid)
                     or next((u for u in actuelles if not URLS.est_lien_google(u)),
                             actuelles[0]))
        if len(membres) == 1 and actuelles[0] == meilleure:
            continue
        conn.executemany("DELETE FROM cas_sources WHERE cas_id = ? AND url = ?",
                         [(cas_id, u) for u in actuelles])
        # une autre ligne du cas porte déjà cette URL : elle est complétée
        if conn.execute("SELECT 1 FROM cas_sources WHERE cas_id = ? AND url = ?",
                        (cas_id, meilleure)).fetchone():
            conn.execute(
                "UPDATE cas_sources SET media_id = COALESCE(media_id, ?), "
                "source_id = COALESCE(source_id, ?), "
                "pre_source_id = COALESCE(pre_source_id, ?) "
                "WHERE cas_id = ? AND url = ?", (media, sid, pid, cas_id, meilleure))
        else:
            conn.execute(
                "INSERT INTO cas_sources (cas_id, url, media_id, source_id, "
                "pre_source_id) VALUES (?, ?, ?, ?, ?)",
                (cas_id, meilleure, media, sid, pid))
        corrigees += len(membres)
    return corrigees


def maj_candidature(conn, cible_type, cible_id, texte, resultat,
                    horodatage):
    """Cas écrit (cible retenue) ou retiré (cible écartée, voir
    retirer_brouillon). La décision elle-même se lit dans
    cas_possible (écrit par scorer_v2). En plus :
      * une pre_source retenue passe en tête de la file de
        scraping (prioritaire = 1) pour que sa source complète le
        cas au plus vite ;
      * resultat["completer"] (source sous le seuil) : la source
        complète quand même le cas existant de son article."""
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        candidat = bool(resultat.get("cas_detecte"))
        if candidat:
            if cible_type == "pre_source":
                conn.execute("UPDATE pre_sources SET prioritaire = 1 "
                             "WHERE id = ? AND source_id IS NULL",
                             (cible_id,))
            ecrire_brouillon(conn, cible_type, cible_id, texte,
                             resultat, horodatage)
        else:
            retirer_brouillon(conn, cible_type, cible_id)
            if resultat.get("completer") and _cas_lies(conn, cible_type,
                                                       cible_id):
                ecrire_brouillon(conn, cible_type, cible_id, texte,
                                 resultat, horodatage)
    except sqlite3.Error as e:
        # jamais faire échouer un scoring pour un problème de grille
        log(f"      [CAS] erreur candidate/brouillon (cible non "
            f"casée) : {type(e).__name__}: {e}")


def charger_v2(chemin=None, forcer=False):
    """Charge (une seule fois, sauf forcer) le modèle du score v2.
    Retourne le modèle ou None (message affiché une fois)."""
    global MODELE_V2, _MODELE_V2_CHARGE
    if _MODELE_V2_CHARGE and not forcer:
        return MODELE_V2
    _MODELE_V2_CHARGE = True
    try:
        MODELE_V2 = SD.charger_modele(chemin or SD.FICHIER_MODELE)
    except SD.ModeleAbsent as e:
        MODELE_V2 = None
        log(f"  [SCORE V2] modèle indisponible, score v2 ignoré : {e}")
    return MODELE_V2


def scorer_v2(conn, cible_type, cible_id, titre, corps, url=None,
              horodatage=None):
    """Score v2 d'une cible : une ligne scores (0-100) + une ligne
    scores_criteres par critère contributif (valeurs = contribution
    signée) + une ligne « décision » ; met à jour score_detection,
    cas_possible et date_detection_utc de la cible. Ne touche pas
    aux brouillons. Retourne le résultat de SD.evaluer ou None."""
    if not ACTIF:
        return None
    modele = charger_v2()
    if modele is None:
        return None
    r = SD.evaluer(modele, cible_type, titre, corps, url)
    controler_perimetre(conn, cible_type, cible_id, titre, corps, url, r)
    if conn is None:
        return r
    horodatage = horodatage or maintenant_sql()
    moteur = SD.libelle(modele)
    resume = SD.resume_criteres(r)
    if r.get("hors_perimetre"):
        # « écarter ; hors périmètre : étranger : ... ; +critère ... »
        decision_txt, _, reste = resume.partition(" ; ")
        resume = " ; ".join(x for x in (
            decision_txt, "hors périmètre : " + r["hors_perimetre"]["detail"],
            reste) if x)
    curseur = conn.execute(
        "INSERT INTO scores (cible_type, cible_id, score, criteres, "
        "moteur_version, date_score_utc, execution_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (cible_type, cible_id, r["score"], resume,
         moteur, horodatage, EXECUTION_ID))
    lignes = [("décision", r["decision"])]
    if r.get("hors_perimetre"):
        lignes.append(("hors périmètre", r["hors_perimetre"]["detail"]))
    lignes += [(critere, f"{c:+.2f}") for critere, c in r["contributions"]]
    conn.executemany(
        "INSERT INTO scores_criteres (score_id, cible_type, cible_id, "
        "critere, valeurs, moteur_version, date_score_utc) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        [(curseur.lastrowid, cible_type, cible_id, critere, valeurs,
          moteur, horodatage) for critere, valeurs in lignes])
    # dernier score et décision, recopiés sur la cible
    r["cas_possible"] = 1 if r["decision"] == DECISION_CAS else 0
    conn.execute(
        f"UPDATE {TABLE_CIBLE[cible_type]} SET score_detection = ?, "
        f"cas_possible = ?, date_detection_utc = ? WHERE id = ?",
        (r["score"], r["cas_possible"], horodatage, cible_id))
    return r


_REF_EMBARQUE = []


def controler_perimetre(conn, cible_type, cible_id, titre, corps, url, r):
    """Contrôle du périmètre d'une cible déjà scorée (r :
    résultat de SD.evaluer, modifié en place). Hors périmètre : la
    décision devient « écarter » (la décision du modèle est gardée
    dans r["decision_modele"]) et r["hors_perimetre"] = {"motif",
    "detail"}. Le domaine du média sert d'indice : sans URL passée,
    celle de la cible est relue en base (pre_sources.url_page,
    sources.url). Le texte vu est celui du score (SD.preparer)."""
    regl = PERIM.reglages()
    if not regl["activer"]:
        return r
    if url is None and conn is not None:
        colonne = "url_page" if cible_type == "pre_source" else "url"
        try:
            ligne = conn.execute(
                f"SELECT {colonne} FROM {TABLE_CIBLE[cible_type]} "
                "WHERE id = ?", (cible_id,)).fetchone()
            url = ligne[0] if ligne else None
        except sqlite3.Error:
            url = None
    if conn is not None:
        communes = referentiel_extraction(conn)
    else:
        if not _REF_EMBARQUE:
            _REF_EMBARQUE.append(EXT.ReferentielCommunes())
        communes = _REF_EMBARQUE[0]
    titre_p, corps_p = SD.preparer(cible_type, titre, corps, url)
    raison = PERIM.hors_perimetre(titre_p, corps_p, url, communes, regl)
    if raison:
        r["decision_modele"] = r["decision"]
        r["decision"] = SD.DECISIONS[cible_type][0]
        r["hors_perimetre"] = raison
    return r


def _texte_pre_source(titre, contenu_rss):
    """(titre, contenu, texte complet pour l'extraction, zone
    d'entêtes) ; texte vide si ni titre ni contenu."""
    titre = (titre or "").strip()
    contenu = (contenu_rss or "").strip()
    texte = (titre + "\n" + contenu) if titre else contenu
    return titre, contenu, texte, titre or None


def _texte_source(titre, sous_titre, contenu):
    """(titre, corps = sous-titre + contenu, texte complet, zone
    d'entêtes) ; texte vide si pas de contenu (le score v2 peut
    quand même noter la source sur son titre et son URL)."""
    titre = (titre or "").strip()
    sous_titre = (sous_titre or "").strip()
    contenu = (contenu or "").strip()
    if not contenu:
        return titre, "", "", None
    texte = (titre + "\n" + sous_titre + "\n" + contenu).strip("\n")
    zone = (titre + "\n" + sous_titre).strip() or None
    return titre, (sous_titre + "\n" + contenu).strip(), texte, zone


def decider_v2(conn, cible_type, cible_id, texte, zone, r2,
               horodatage=None):
    """Décision du score de détection : la cible est un cas possible
    si la décision est « retenir » (score au seuil). Le cas est
    rempli par l'extraction des champs de la grille (dans
    ecrire_brouillon) et par les victimes (victimes.py)."""
    candidat = r2["decision"] == DECISION_CAS
    # une source sous le seuil complète le cas existant de son article
    # (créé par sa pre_source retenue), sauf si elle est hors périmètre
    completer = (cible_type == "source" and not candidat
                 and not r2.get("hors_perimetre"))
    victimes = (VICTIMES.extraire_victimes(texte, zone)
                if (candidat or completer) and texte else "")
    resultat = {"cas_detecte": candidat, "completer": completer,
                "victimes": victimes}
    maj_candidature(conn, cible_type, cible_id, texte, resultat,
                    horodatage or maintenant_sql())
    return candidat


def scorer_cible(conn, cible_type, cible_id, titre, corps, texte, zone,
                 url=None):
    """Score v2 d'une cible puis candidature. Retourne None si rien
    n'a pu être scoré (module coupé, modèle absent, texte vide), sinon
    un dict : « cas_detecte » (cas possible), « score_v2 »,
    « decision_v2 », « cas_possible_v2 », « hors_perimetre_v2 »,
    « decision_modele_v2 » (décision du modèle avant le contrôle du
    périmètre), « victimes »."""
    if not ACTIF or not (texte or titre or url):
        return None
    r2 = scorer_v2(conn, cible_type, cible_id, titre, corps, url)
    if r2 is None:
        return None
    sortie = {"score_v2": r2["score"], "decision_v2": r2["decision"],
              "cas_possible_v2": r2.get("cas_possible"),
              "hors_perimetre_v2": r2.get("hors_perimetre"),
              "decision_modele_v2": r2.get("decision_modele", r2["decision"])}
    sortie["cas_detecte"] = decider_v2(
        conn, cible_type, cible_id, texte or titre, zone, r2)
    sortie["victimes"] = (VICTIMES.extraire_victimes(texte or titre, zone)
                          if sortie["cas_detecte"] else "")
    return sortie


def scorer_pre_source(conn, pid, titre, contenu_rss):
    """Poll d'un flux : score d'une pre-source (ou d'une cible
    pré-existante lors d'une relance), puis candidature."""
    titre, contenu, texte, zone = _texte_pre_source(titre, contenu_rss)
    if not texte:
        return None
    return scorer_cible(conn, "pre_source", pid, titre, contenu, texte, zone)


def scorer_source(conn, sid, titre, sous_titre, contenu, url=None):
    """Scrape d'une page : score d'une source (titre + sous-titre +
    contenu ; zone entêtes = titre + sous-titre), puis candidature.
    Sans contenu, le score porte sur le titre et les mots de l'URL."""
    titre_s, corps, texte, zone = _texte_source(titre, sous_titre, contenu)
    return scorer_cible(conn, "source", sid, titre_s, corps, texte, zone,
                        url=url)


# ----------------------------------------------------------------
# relance sur toute la base
# ----------------------------------------------------------------

def resoudre_chemin_base(chemin):
    """Chemin relatif résolu depuis le dossier du travail, puis depuis
    le répertoire courant (commun/chemins.py). Retourne
    (chemin_effectif, existe, essais)."""
    return CHEMINS.resoudre_chemin_base(chemin)


def version_schema(conn):
    """Version du schéma de la base (table schema_version), 0 si
    inconnue."""
    try:
        return conn.execute(
            "SELECT MAX(version) FROM schema_version").fetchone()[0] or 0
    except sqlite3.Error:
        return 0


def verifier_base(conn, chemin):
    """Refuse une base dont le schéma est antérieur à SCHEMA_MINIMAL
    (RefusBase : message, arrêt décidé par l'appelant)."""
    v = version_schema(conn)
    if v < SCHEMA_MINIMAL:
        raise RefusBase(f"{chemin} : schéma v{v or '?'} trop ancien (v"
                        f"{SCHEMA_MINIMAL} requis). Lancez "
                        "data_ref/maj_base.py.")


def relancer(conn, cible="toutes", max_cibles=0, seulement_nouvelles=False,
             taille_paquet=TAILLE_PAQUET):
    """Rescore des pré-sources et/ou sources. Retourne un dict
    {cible: {total, vide, candidat, v2}} : « vide » = rien à scorer,
    « candidat » = cible retenue (brouillon de cas), « v2 » =
    {décision: nombre}. Avec seulement_nouvelles, une cible déjà
    scorée par le modèle actuel est passée."""
    stats = {c: {"total": 0, "vide": 0, "candidat": 0, "v2": {}}
             for c in ("pre_source", "source")}
    if charger_v2() is None:
        log("[REFUS] modèle du score v2 illisible : rien à scorer.")
        return stats
    deja = set()
    if seulement_nouvelles:
        deja = {(t, i) for t, i in conn.execute(
            "SELECT DISTINCT cible_type, cible_id FROM scores "
            "WHERE moteur_version = ?", (SD.libelle(MODELE_V2),))}

    def compter(st, r):
        """Mise à jour des compteurs d'une cible traitée."""
        if r is None:
            st["vide"] += 1
            return
        if r.get("cas_detecte"):
            st["candidat"] += 1
        if r.get("decision_v2"):
            st["v2"][r["decision_v2"]] = st["v2"].get(r["decision_v2"], 0) + 1

    def resume(nom, st, reste):
        log(f"  {nom} : {st['total']} traitée(s), {st['vide']} texte vide, "
            f"{st['candidat']} cas possible(s)"
            + (f" ({reste} restante(s))" if reste else ""))
        if st["v2"]:
            log("    décisions : " + _texte_decisions(st["v2"]))

    if cible in ("toutes", "pre_sources"):
        lignes = conn.execute(
            "SELECT id, titre, contenu_rss FROM pre_sources "
            "ORDER BY id").fetchall()
        lignes = [lg for lg in lignes if ("pre_source", lg[0]) not in deja]
        reste_pre = 0
        if max_cibles:
            reste_pre = max(0, len(lignes) - max_cibles)
            lignes = lignes[:max_cibles]
        st = stats["pre_source"]
        st["total"] = len(lignes)
        suivi = JOURNAL.Progression("pre_sources", len(lignes))
        for rang, (pid, titre, contenu) in enumerate(lignes, 1):
            if taille_paquet and rang % taille_paquet == 0:
                BASE.valider(conn)
            compter(st, scorer_pre_source(conn, pid, titre, contenu))
            suivi.avancer()
        suivi.terminer()
        resume("pre_sources", st, reste_pre)
        BASE.valider(conn)

    if cible in ("toutes", "sources"):
        lignes = conn.execute(
            "SELECT id, titre, sous_titre, contenu, "
            "COALESCE(NULLIF(url_finale, ''), url) FROM sources "
            "ORDER BY id").fetchall()
        lignes = [lg for lg in lignes if ("source", lg[0]) not in deja]
        reste = 0
        if cible == "sources" and max_cibles:
            reste = max(0, len(lignes) - max_cibles)
            lignes = lignes[:max_cibles]
        st = stats["source"]
        st["total"] = len(lignes)
        suivi = JOURNAL.Progression("sources", len(lignes))
        for rang, (sid, titre, sous_titre, contenu, url) in enumerate(lignes, 1):
            if taille_paquet and rang % taille_paquet == 0:
                BASE.valider(conn)
            compter(st, scorer_source(conn, sid, titre, sous_titre, contenu,
                                      url=url))
            suivi.avancer()
        suivi.terminer()
        resume("sources", st, reste)
    return stats


def reextraire(conn, cible="toutes", taille_paquet=TAILLE_PAQUET):
    """Refait l'extraction des champs (et met à jour les brouillons,
    sans toucher aux corrections manuelles) pour les candidats
    actuels (cas_possible = 1), sans rescorer.
    Retourne le nombre de cibles traitées."""
    requetes = []
    if cible in ("toutes", "pre_sources"):
        requetes.append(("pre_source",
                         "SELECT id, titre, contenu_rss FROM pre_sources "
                         "WHERE cas_possible = 1 ORDER BY id"))
    if cible in ("toutes", "sources"):
        requetes.append(("source",
                         "SELECT id, titre, sous_titre, contenu FROM sources "
                         "WHERE cas_possible = 1 ORDER BY id"))
    nb = 0
    for cible_type, requete in requetes:
        lignes = conn.execute(requete).fetchall()
        suivi = JOURNAL.Progression(f"extraction {cible_type}s", len(lignes))
        for ligne in lignes:
            if cible_type == "pre_source":
                titre, _, texte, zone = _texte_pre_source(*ligne[1:])
            else:
                titre, _, texte, zone = _texte_source(*ligne[1:])
            texte = texte or titre
            ecrire_brouillon(conn, cible_type, ligne[0], texte,
                             {"victimes": VICTIMES.extraire_victimes(texte, zone)},
                             maintenant_sql())
            nb += 1
            suivi.avancer()
            if taille_paquet and nb % taille_paquet == 0:
                BASE.valider(conn)
        suivi.terminer()
    return nb


def _texte_decisions(decisions):
    return ", ".join(f"{n} {d}" for d, n in sorted(
        decisions.items(), key=lambda kv: -kv[1]))


# ----------------------------------------------------------------
# synthèse de fin de relance
# ----------------------------------------------------------------

def afficher_stats_base(conn):
    """[BASE] : nombre de pre_sources / sources, et combien ont
    au moins un score vs aucun."""
    for table, cible in (("pre_sources", "pre_source"),
                         ("sources", "source")):
        total = conn.execute(
            "SELECT COUNT(*) FROM " + table).fetchone()[0]
        avec = conn.execute(
            "SELECT COUNT(DISTINCT s.cible_id) FROM scores s "
            "JOIN " + table + " t ON t.id = s.cible_id "
            "WHERE s.cible_type = ?", (cible,)).fetchone()[0]
        log("  " + table + " : " + str(total) + " ligne(s) ; "
            + str(avec) + " avec au moins un score, "
            + str(total - avec) + " sans score")


def parser_arguments():
    """Options de la ligne de commande (voir --help)."""
    ap = argparse.ArgumentParser(
        description="Relancer la détection des cas (score v2, périmètre, "
                    "brouillons) sur toute la base.")
    ap.add_argument("--version", action="version",
                    version=f"nlp_scoring.py {VERSION}")
    CHEMINS.ajouter_option_db(ap)
    ap.add_argument("--cible", default="toutes",
                    choices=("toutes", "pre_sources", "sources"),
                    help="cibles à rescorer (défaut : toutes)")
    ap.add_argument("--max", type=int, default=0,
                    help="nombre max de cibles par exécution "
                         "(0 = illimité)")
    ap.add_argument("--seulement-nouvelles", action="store_true",
                    help="passer les cibles déjà scorées par le modèle "
                         "actuel (relance incrémentale)")
    ap.add_argument("--moteur", default="v2", choices=("v2",),
                    help="seul le score v2 existe depuis v3.0 (option "
                         "gardée pour les anciennes commandes)")
    ap.add_argument("--modele", default=None,
                    help="fichier du modèle du score v2 (défaut : "
                         "scoring/modele_score_v2.json)")
    ap.add_argument("--extraction-seule", action="store_true",
                    help="ne rescorer rien : refaire seulement "
                         "l'extraction des champs des cas possibles actuels "
                         "(cas_possible = 1) et mettre à jour leurs cas "
                         "(après une amélioration de l'extraction)")
    return ap.parse_args()


def ouvrir_base(chemin_demande):
    """Connexion à la base, après contrôle de son schéma ; sortie du
    programme si elle est introuvable ou trop ancienne."""
    chemin, existe, essais = resoudre_chemin_base(chemin_demande)
    if not existe:
        log("[REFUS] base introuvable. Emplacements essayés : "
            + " ; ".join(os.path.abspath(c) for c in essais))
        sys.exit(1)
    if os.path.abspath(chemin) != os.path.abspath(chemin_demande):
        log(f"[INFO] base résolue : {os.path.abspath(chemin)}")

    conn = BASE.connecter(chemin)
    try:
        verifier_base(conn, chemin)
    except RefusBase as refus:
        log(f"[REFUS] {refus}")
        conn.close()
        sys.exit(1)
    return conn, chemin


def lancer_extraction_seule(conn, cible, parametres, t0):
    """--extraction-seule : champs des candidats actuels réextraits, sans
    rescorer."""
    demarrer_execution(conn, "extraction", parametres, moteurs=EXT.LIBELLE)
    nb = reextraire(conn, cible)
    terminer_execution(conn, nb)
    BASE.valider(conn)
    log(f"[OK] extraction refaite pour {nb} candidat(s) en "
        f"{(datetime.now(UTC) - t0).total_seconds():.1f} s ; "
        "historique dans extractions_champs (comparaison : "
        "rapports_validation.py --rapport comparaison_extractions).")


def lancer_relance(conn, args, parametres, t0):
    """Relance du scoring sur la base, puis bilan (traitées, candidats,
    cibles scorées ou non)."""
    demarrer_execution(conn, "relance", parametres)
    stats = relancer(conn, args.cible, max(0, args.max),
                     args.seulement_nouvelles)
    terminer_execution(conn, sum(st["total"] for st in stats.values()))
    BASE.valider(conn)
    duree = (datetime.now(UTC) - t0).total_seconds()
    sp, ss = stats["pre_source"], stats["source"]
    log("[OK] " + str(sp["total"]) + " pre-source(s) et "
        + str(ss["total"]) + " source(s) traitée(s) en "
        + f"{duree:.1f} s ; " + str(sp["vide"] + ss["vide"])
        + " texte vide ; scores ajoutés à l'historique.")
    total_pre, total_src = (conn.execute(
        f"SELECT COUNT(*) FROM {table} WHERE cas_possible = 1").fetchone()[0]
        for table in ("pre_sources", "sources"))
    nb_cas, a_valider = conn.execute(
        "SELECT COUNT(*), SUM(cas_avere IS NULL) FROM cas").fetchone()
    log(f"[CAS POSSIBLES] {total_pre} pre-source(s) et {total_src} source(s) "
        f"retenue(s) (seuils {SD.seuil('pre_source')} / {SD.seuil('source')}) ; "
        f"{nb_cas} cas en base dont {a_valider or 0} à valider dans NocoDB "
        "(champs « (à préciser) » à compléter).")
    log("[BASE] cibles scorées vs non scorées :")
    afficher_stats_base(conn)


def main():
    """Ligne de commande : options dans --help, usage dans l'en-tête du
    module. Relance du scoring (défaut) ou --extraction-seule."""
    for flux_sortie in (sys.stdout, sys.stderr):   # Windows : accents
        try:
            flux_sortie.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    args = parser_arguments()
    JOURNAL.configurer("scoring")
    charger_v2(args.modele, forcer=True)
    conn, chemin = ouvrir_base(args.db)
    log("[RESCORING] "
        + (SD.libelle(MODELE_V2) if MODELE_V2 else "modèle v2 indisponible")
        + f" sur {chemin}")
    t0 = datetime.now(UTC)
    parametres = " ".join(sys.argv[1:])
    try:
        if args.extraction_seule:
            lancer_extraction_seule(conn, args.cible, parametres, t0)
        else:
            lancer_relance(conn, args, parametres, t0)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
