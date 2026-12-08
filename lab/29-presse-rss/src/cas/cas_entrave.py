#!/usr/bin/env python3
"""
Modèle de données (mapping) des cas du projet DFG « libertés culturelles ».

Un cas = une entrave aux libertés culturelles, décrite avec la grille
d'analyse du projet. Ce module est la RÉFÉRENCE des vocabulaires de
la grille (constantes en tête de fichier) : les contraintes CHECK de la
table cas (data_ref/init_base.py), l'extraction des champs
(scoring/extraction_grille.py) et les tests s'appuient dessus ; une
valeur ajoutée ici doit l'être aussi dans le schéma (nouvelle
migration). Il fournit aussi les classes d'un cas, la validation d'un
fichier de cas saisis à la main et l'export CSV / JSON.

Structure d'un cas (grille DFG) :
    Cas
        1 Titre
        1 Description
        1 Date
        1 Commune (ou plusieurs)
        1 Structure ciblée (Artiste ou Organisateur/ice)
        1 ou plusieurs Auteur(s) : nom + 1 type + 1 orientation politique
            types : Élu-e, Parti politique, Groupuscule/collectif,
                    Individu isolé-e, Entreprise ou association
                    tierce, État (préfecture, ministère, police...),
                    Autorité religieuse
        1 Type d'entrave parmi 4 :
            Financière et matérielle, Juridique et réglementaire,
            Symbolique et disqualification, Policière et physique
        1 Motif parmi 8 :
            Contenu ou esthétique de l'œuvre, Engagement politique,
            Contexte géopolitique, Trouble à l'ordre public /
            non-respect du CER ou de la neutralité, Religion,
            Genre et sexualités, Origines racisme, Contraintes
            budgétaires ou matérielles
        1 Conséquence parmi 7 :
            Annulation d'événement, Retrait de subvention ou de
            rémunération, Sabotage/trouble de l'événement, Diffamation
            et menaces, Déplacement d'événement (date/lieu),
            Déploiement de système de police renforcé, Retrait de locaux
        1 Secteur parmi 9 :
            Musique, Théâtre, Danse, Arts visuels, Cinéma, Livre,
            Humour, Arts de la rue, Médias
        N Sources : (média, URL)

Fichier de données (cas_donnees.py) : un dict `cas`, chaque valeur un
Cas ou un dict (clés souples : casse, accents, espaces et tirets
indifférents). Un brouillon (champs de classement vides) est valide :
la validation signale les manques, ne les rejette jamais ; seules les
valeurs NON VIDES hors vocabulaire sont des erreurs.

Usage :
    uv run python src/cas/cas_entrave.py --demo                      # exemple complet + gabarit
    uv run python src/cas/cas_entrave.py --valider cas_donnees.py   # valide le fichier de données
    uv run python src/cas/cas_entrave.py --export-csv cas_donnees.py [sortie.csv]
    uv run python src/cas/cas_entrave.py --export-json cas_donnees.py [sortie.json]
    uv run python src/cas/cas_entrave.py --from-article ARTICLES.csv \
        --url https://...                        # brouillon depuis un CSV d'articles

--from-article lit un CSV d'articles au format de l'ancien poller (retiré
du dépôt, consultable dans l'historique git) ; les brouillons des cas détectés sont, eux, écrits
directement dans la base par scoring/nlp_scoring.py.

Aucune dépendance externe : bibliothèque standard uniquement.
"""

import argparse
import csv
import dataclasses
import importlib.util
import json
import os
import sys
import unicodedata

# Lancement comme fichier (uv run python src/cas/cas_entrave.py) : le
# dossier src/ est ajouté au chemin de recherche des imports
# (« from commun import ... »). Inutile depuis src/ : uv run python -m cas.cas_entrave
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# règles d'URL partagées par tout le projet (commun/urls.py)
from commun import urls as URLS

VERSION = "v1"

# Le projet DFG travaille en « ; » (même séparateur que le poller) ;
# les champs multiples sont joints par « | » pour rester lisibles.
SEP_CSV = ";"
JOINTURE = " | "

# ===============================================================
# VOCABULAIRES DE LA GRILLE DFG (valeurs canoniques)
# À enrichir directement ici si la grille évolue : la validation
# s'adapte automatiquement.
# ===============================================================
ROLES_STRUCTURE = ("Artiste", "Organisateur/ice")

A_PRECISER = "(à préciser)"   # valeur d'attente des brouillons

TYPES_AUTEUR = ("Élu-e",
                "Parti politique",
                "Groupuscule/collectif",
                "Individu isolé-e",
                "Entreprise ou association tierce",
                "État",
                "Autorité religieuse",
                A_PRECISER)

ENTRAVES = ("Financière et matérielle",
            "Juridique et réglementaire",
            "Symbolique et disqualification",
            "Policière et physique",
            A_PRECISER)

MOTIFS = ("Contenu ou esthétique de l'œuvre",
          "Engagement politique",
          "Contexte géopolitique",
          "Trouble à l'ordre public / non-respect du CER ou de la neutralité",
          "Religion",
          "Genre et sexualités",
          "Origines, racisme",
          "Contraintes budgétaires ou matérielles",
          A_PRECISER)

CONSEQUENCES = ("Annulation d'événement",
                "Retrait de subvention ou de rémunération",
                "Sabotage/trouble de l'événement",
                "Diffamation et menaces",
                "Déplacement d'événement (date/lieu)",
                "Déploiement de système de police renforcé",
                "Retrait de locaux",
                A_PRECISER)

SECTEURS = ("Musique", "Théâtre", "Danse", "Arts visuels",
            "Cinéma", "Livre", "Humour", "Arts de la rue", "Médias",
            A_PRECISER)


# ===============================================================
# OUTILS
# ===============================================================
def _sans_accent(txt):
    return "".join(c for c in unicodedata.normalize("NFKD", txt or "")
                   if not unicodedata.combining(c))


def _norm(txt):
    """Clé de comparaison : minuscules, sans accent, sans espaces de bout."""
    return _sans_accent(txt or "").strip().lower()


def _est_a_preciser(valeur):
    """True si vide ou « (à préciser) » : champ de brouillon, à
    compléter (traité comme MANQUANT par valider, jamais comme
    une erreur de vocabulaire)."""
    return (not str(valeur or "").strip()
            or _norm(valeur) == _norm(A_PRECISER))


def _norm_cle(cle):
    """Clé de dict souple : minuscule, sans accent, sans espace/_/-/
    apostrophe/parenthèse (« Type d'entrave » -> « typedentrave »)."""
    return (_sans_accent(str(cle)).strip().lower()
            .replace(" ", "").replace("_", "").replace("-", "")
            .replace("'", "").replace("\u2019", "")
            .replace("(", "").replace(")", ""))


def valeur_canonique(valeur, autorises):
    """Valeur canonique d'un vocabulaire (casse et accents insensibles),
    ou None si hors vocabulaire (utilisé aussi pour « Etat » -> « État »
    et « financière matérielle » -> « Financière et matérielle »)."""
    n = _norm(valeur)
    for a in autorises:
        if n == _norm(a):
            return a
    return None


def normaliser_url(u):
    """URL nettoyée : mêmes règles que le poller et la colonne
    url_norm (module commun/urls.py, source unique)."""
    return URLS.normaliser_url(u)


def _j(valeurs):
    """Joint des valeurs multiples pour l'export CSV."""
    return JOINTURE.join(str(v) for v in (valeurs or []))


# ===============================================================
# CLASSES DU MODÈLE
# ===============================================================
@dataclasses.dataclass
class Auteur:
    """Auteur d'une entrave : nom, type (TYPES_AUTEUR) et orientation
    politique (texte libre, 1 par auteur)."""
    nom: str = ""
    type: str = ""
    orientation_politique: str = ""


@dataclasses.dataclass
class Source:
    """Source du cas : média + URL de l'article."""
    media: str = ""
    url: str = ""


@dataclasses.dataclass
class StructureCiblee:
    """Structure ciblée par l'entrave : nom + rôle (ROLES_STRUCTURE)."""
    nom: str = ""
    role: str = ""


@dataclasses.dataclass
class Cas:
    """Un cas complet de la grille DFG « libertés culturelles ».

    Les champs de classement (rôle de la structure, type des auteurs,
    type_entrave, motif, conséquence, secteur) peuvent rester vides
    (brouillon) : la validation les signale alors comme manquants.
    Une valeur non vide mais hors vocabulaire est une erreur.
    """
    identifiant: str = ""            # C1, C2...
    titre: str = ""
    description: str = ""
    date: str = ""                  # ISO AAAA-MM-JJ conseillé, texte accepté
    communes: list = dataclasses.field(default_factory=list)
    structure: StructureCiblee = dataclasses.field(
        default_factory=StructureCiblee)
    auteurs: list = dataclasses.field(default_factory=list)
    type_entrave: str = ""
    motif: str = ""
    consequence: str = ""
    secteur: str = ""
    sources: list = dataclasses.field(default_factory=list)

    # ------------------------------------------------- normalisation
    def normaliser(self):
        """Remplace les valeurs de classification par leur forme
        canonique du vocabulaire (ex. « Etat » -> « État ») ; les
        valeurs vides ou hors vocabulaire sont laissées telles
        quelles (signalées ensuite par valider)."""
        self.structure.role = (valeur_canonique(self.structure.role,
                                                ROLES_STRUCTURE)
                               or self.structure.role)
        for a in self.auteurs:
            if isinstance(a, Auteur):
                a.type = valeur_canonique(a.type, TYPES_AUTEUR) or a.type
        self.type_entrave = (valeur_canonique(self.type_entrave, ENTRAVES)
                             or self.type_entrave)
        self.motif = valeur_canonique(self.motif, MOTIFS) or self.motif
        self.consequence = (valeur_canonique(self.consequence, CONSEQUENCES)
                            or self.consequence)
        self.secteur = (valeur_canonique(self.secteur, SECTEURS)
                        or self.secteur)
        return self

    # ------------------------------------------------- validation
    def valider(self):
        """Retourne (erreurs, manquants) : listes de messages.

        erreurs : valeurs hors vocabulaire -> à corriger
        manquants : champs vides -> à compléter (brouillon normal)
        """
        erreurs, manquants = [], []
        for champ in ("titre", "description", "date"):
            if not str(getattr(self, champ)).strip():
                manquants.append(champ)
        if not self.communes:
            manquants.append("commune(s)")
        # structure ciblée
        st = self.structure
        if not isinstance(st, StructureCiblee):
            st = self.structure = StructureCiblee(nom=str(st or ""))
        if not st.nom:
            manquants.append("structure ciblée (nom)")
        if not st.role:
            manquants.append("structure ciblée (rôle : "
                             + JOINTURE.join(ROLES_STRUCTURE) + ")")
        elif valeur_canonique(st.role, ROLES_STRUCTURE) is None:
            erreurs.append("rôle de la structure « " + st.role
                           + " » invalide (choix : "
                           + JOINTURE.join(ROLES_STRUCTURE) + ")")
        # auteurs
        if not self.auteurs:
            manquants.append("auteur(s)")
        for i, a in enumerate(self.auteurs, 1):
            if not isinstance(a, Auteur):
                erreurs.append("auteur " + str(i)
                               + " : doit être un Auteur(nom, type, "
                                 "orientation_politique)")
                continue
            if not a.nom:
                manquants.append("auteur " + str(i) + " (nom)")
            if _est_a_preciser(a.type):
                manquants.append("auteur " + str(i) + " (type : "
                                 + JOINTURE.join(TYPES_AUTEUR) + ")")
            elif valeur_canonique(a.type, TYPES_AUTEUR) is None:
                erreurs.append("type de l'auteur " + str(i) + " « " + a.type
                               + " » invalide (choix : "
                               + JOINTURE.join(TYPES_AUTEUR) + ")")
        # classification
        for champ, vocab in (("type d'entrave", ENTRAVES),
                             ("motif", MOTIFS),
                             ("conséquence", CONSEQUENCES),
                             ("secteur", SECTEURS)):
            valeur = getattr(self, {"type d'entrave": "type_entrave",
                                    "conséquence": "consequence"}
                             .get(champ, champ))
            if _est_a_preciser(valeur):
                manquants.append(champ)
            elif valeur_canonique(valeur, vocab) is None:
                erreurs.append(champ + " « " + str(valeur)
                               + " » invalide (choix : "
                               + JOINTURE.join(vocab) + ")")
        # sources
        if not self.sources:
            manquants.append("source(s) (média, URL)")
        for i, s in enumerate(self.sources, 1):
            if not isinstance(s, Source) or not (s.url or s.media):
                erreurs.append("source " + str(i)
                               + " : doit être un Source(media, url)")
        return erreurs, manquants

    # ------------------------------------------------- exports
    def vers_dict(self):
        """Dict imbriqué (JSON-friendly), valeurs canoniques."""
        return {
            "identifiant": self.identifiant,
            "titre": self.titre,
            "description": self.description,
            "date": self.date,
            "communes": list(self.communes),
            "structure ciblée": {"nom": self.structure.nom,
                                 "rôle": self.structure.role},
            "auteurs": [dataclasses.asdict(a) if isinstance(a, Auteur)
                        else dict(a) for a in self.auteurs],
            "type d'entrave": self.type_entrave,
            "motif": self.motif,
            "conséquence": self.consequence,
            "secteur": self.secteur,
            "sources": [dataclasses.asdict(s) if isinstance(s, Source)
                        else dict(s) for s in self.sources],
        }

    def vers_json(self, indent=2):
        return json.dumps(self.vers_dict(), ensure_ascii=False, indent=indent)

    def vers_ligne(self):
        """Ligne CSV plate : champs multiples joints par « | »."""
        return [self.identifiant, self.titre, self.description, self.date,
                _j(self.communes),
                self.structure.nom, self.structure.role,
                _j(a.nom for a in self.auteurs),
                _j(a.type for a in self.auteurs),
                _j(a.orientation_politique for a in self.auteurs),
                self.type_entrave, self.motif, self.consequence,
                self.secteur,
                _j(s.media for s in self.sources),
                _j(s.url for s in self.sources)]

    def vers_code(self, indent="    "):
        """Source Python prêt à coller dans cas_donnees.py (chaînes
        échappées via json.dumps ; champs de classement vides laissés
        à compléter)."""
        def s(v):
            return json.dumps(v or "", ensure_ascii=False)
        lignes = [indent + '"C?": Cas(',
                  indent + '    identifiant=' + s(self.identifiant) + ',',
                  indent + '    titre=' + s(self.titre) + ',',
                  indent + '    description=' + s(self.description) + ',',
                  indent + '    date=' + s(self.date) + ',',
                  indent + '    communes=' + json.dumps(self.communes,
                                                        ensure_ascii=False) + ',',
                  indent + '    structure=StructureCiblee(nom='
                  + s(self.structure.nom) + ', role='
                  + s(self.structure.role) + '),'
                  + '   # TODO rôle : ' + JOINTURE.join(ROLES_STRUCTURE),
                  indent + '    auteurs=[],'
                  '   # TODO : Auteur(nom=..., type=..., orientation_politique=...)',
                  indent + '    type_entrave=' + s(self.type_entrave) + ','
                  '   # TODO : ' + JOINTURE.join(ENTRAVES),
                  indent + '    motif=' + s(self.motif) + ','
                  '   # TODO : ' + JOINTURE.join(MOTIFS),
                  indent + '    consequence=' + s(self.consequence) + ','
                  '   # TODO : ' + JOINTURE.join(CONSEQUENCES),
                  indent + '    secteur=' + s(self.secteur) + ','
                  '   # TODO : ' + JOINTURE.join(SECTEURS),
                  indent + '    sources=[']
        for src in self.sources:
            lignes.append(indent + '        Source(media=' + s(src.media)
                          + ', url=' + s(src.url) + '),')
        lignes.append(indent + '    ],')
        lignes.append(indent + '),')
        return "\n".join(lignes)

    # ------------------------------------------------- construction
    @classmethod
    def depuis_dict(cls, d):
        """Construit un cas depuis un dict (fichier de données) : les
        clés sont souples (« Type d'entrave », « type entrave »,
        « type_entrave », « Conséquence »... toutes reconnues), les
        valeurs sont normalisées vers le vocabulaire canonique."""
        k = {_norm_cle(cle): val for cle, val in d.items()}

        def pre(*libelles, defaut=""):
            """Cherche une valeur par son libellé (les libellés sont
            normalisés par la même clé souple que les clés du dict),
            ex. pre("Type d'entrave", "type entrave", "type_entrave")
            reconnaissent tous les trois « type d'entrave »."""
            for lib in libelles:
                if _norm_cle(lib) in k:
                    return k[_norm_cle(lib)]
            return defaut

        # structure ciblée
        st = pre("Structure ciblée", "structure", defaut="")
        if isinstance(st, dict):
            sk = {_norm_cle(c): v for c, v in st.items()}
            st = StructureCiblee(nom=str(sk.get("nom", "")),
                                 role=str(sk.get("role", "")
                                          or sk.get("rôle de la structure", "")))
        elif isinstance(st, StructureCiblee):
            pass
        else:
            st = StructureCiblee(nom=str(st or ""), role="")
        # auteurs
        auteurs = []
        for a in (pre("Auteurs", "Auteur", defaut=[]) or []):
            if isinstance(a, Auteur):
                auteurs.append(a)
            elif isinstance(a, dict):
                ak = {_norm_cle(c): v for c, v in a.items()}
                auteurs.append(Auteur(nom=str(ak.get("nom", "")),
                                      type=str(ak.get("type", "")),
                                      orientation_politique=str(
                                          ak.get("orientationpolitique", ""))))
            elif isinstance(a, str):
                auteurs.append(Auteur(nom=a))
        # sources
        sources = []
        for src in (pre("Sources", "Source", defaut=[]) or []):
            if isinstance(src, Source):
                sources.append(src)
            elif isinstance(src, dict):
                sk = {_norm_cle(c): v for c, v in src.items()}
                sources.append(Source(media=str(sk.get(_norm_cle("média"), "")
                                                or sk.get("medias", "")),
                                      url=str(sk.get(_norm_cle("URL"), ""))))
            elif isinstance(src, str):
                sources.append(Source(url=src))
        # communes : liste ou chaîne (; ou | acceptés)
        communes = pre("Commune(s)", "Communes", "Commune", defaut=[])
        if isinstance(communes, str):
            communes = [c.strip() for c in communes.replace("|", ";").split(";")
                        if c.strip()]
        cas = cls(identifiant=str(pre("identifiant", "cas", "id")),
                  titre=str(pre("titre")),
                  description=str(pre("description")),
                  date=str(pre("date")),
                  communes=list(communes),
                  structure=st,
                  auteurs=auteurs,
                  type_entrave=str(pre("Type d'entrave", "type entrave",
                                       "type_entrave")),
                  motif=str(pre("motif")),
                  consequence=str(pre("conséquence", "consequence")),
                  secteur=str(pre("secteur", "secteurs")),
                  sources=sources)
        return cas.normaliser()


# ===============================================================
# CHARGEMENT DU FICHIER DE DONNÉES (cas_donnees.py)
# ===============================================================
def charger_cas(chemin):
    """Charge un fichier de données Python et retourne
    {identifiant: Cas}. Le fichier contient un dict `cas` :
        from cas_entrave import Cas, Auteur, Source, StructureCiblee
        cas = {"C1": Cas(...), "C2": {...dict souple...}}
    Les dicts sont convertis, les identifiants absents pris à la
    clé. Retourne {} (avec trace) si le fichier est introuvable ou
    invalide."""
    if not os.path.exists(chemin):
        print("Fichier introuvable : " + chemin, file=sys.stderr)
        return {}
    try:
        spec = importlib.util.spec_from_file_location("cas_donnees", chemin)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except Exception as exc:  # noqa: BLE001 (fichier de cas écrit à la main : toute erreur est signalée)
        print("Fichier illisible : " + chemin + " : "
              + type(exc).__name__ + ": " + str(exc), file=sys.stderr)
        return {}
    brut = getattr(module, "cas", None)
    if not isinstance(brut, dict) or not brut:
        print("Aucun dict `cas` trouvé dans " + chemin, file=sys.stderr)
        return {}
    sortis = {}
    for identifiant, valeur in brut.items():
        if isinstance(valeur, dict):
            cas = Cas.depuis_dict(valeur)
        elif hasattr(valeur, "vers_dict"):
            # un Cas construit avec une classe chargée par un autre
            # chemin d'import : passer par vers_dict (robuste aux
            # doublons de module __main__ / cas_entrave)
            cas = Cas.depuis_dict(valeur.vers_dict())
        else:
            print("  [IGNORÉ] " + str(identifiant) + " : ni Cas, "
                  "ni dict", file=sys.stderr)
            continue
        if not cas.identifiant:
            cas.identifiant = str(identifiant)
        sortis[str(identifiant)] = cas
    return sortis


# ===============================================================
# VALIDATION / EXPORT D'UN CORPUS
# ===============================================================
ENTETES_EXPORT = ["Cas", "Titre", "Description", "Date", "Commune(s)",
                  "Structure ciblée", "Rôle structure", "Auteur(s)",
                  "Type(s) auteur", "Orientation(s) politique(s)",
                  "Type d'entrave", "Motif", "Conséquence", "Secteur",
                  "Sources (médias)", "Sources (URLs)"]


def valider_corpus(corpus):
    """Valide chaque cas ; affiche manques et erreurs par cas.
    Retourne le nombre d'erreurs (0 = tout est dans le vocabulaire,
    même si des brouillons ont des champs à compléter)."""
    nb_erreurs, nb_complets = 0, 0
    for ident in sorted(corpus):
        cas = corpus[ident]
        erreurs, manquants = cas.valider()
        if erreurs:
            nb_erreurs += len(erreurs)
        if not erreurs and not manquants:
            nb_complets += 1
        etat = ("complet" if not erreurs and not manquants
                else "brouillon" if not erreurs else "ERREURS")
        print(ident + " (" + cas.titre[:60] + ") : " + etat)
        for e in erreurs:
            print("    [ERREUR] " + e)
        if manquants:
            print("    [à compléter] " + ", ".join(manquants))
    print("\nBilan : " + str(len(corpus)) + " cas, " + str(nb_complets)
          + " complet(s), " + str(nb_erreurs) + " erreur(s) de vocabulaire")
    return nb_erreurs


def exporter_corpus_csv(corpus, chemin_sortie):
    """Exporte le corpus : 1 ligne par cas, séparateur « ; », champs
    multiples joints par « | » (chargement direct dans Excel)."""
    with open(chemin_sortie, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=SEP_CSV)
        w.writerow(ENTETES_EXPORT)
        for ident in sorted(corpus):
            w.writerow(corpus[ident].vers_ligne())
    print("-> " + str(len(corpus)) + " cas écrit(s) dans " + chemin_sortie)
    return 0


def exporter_corpus_json(corpus, chemin_sortie):
    """Exporte le corpus en JSON (structure imbriquée de la grille)."""
    data = {ident: corpus[ident].vers_dict() for ident in sorted(corpus)}
    with open(chemin_sortie, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print("-> " + str(len(corpus)) + " cas écrit(s) dans " + chemin_sortie)
    return 0


# ===============================================================
# PON AVEC LE CSV DU POLLER : brouillon depuis un article
# ===============================================================
def depuis_articles_csv(chemin_csv, url_cible=None):
    """Construit un brouillon de cas depuis articles_presources.csv
    (le CSV du poller, séparateur « ; »).

    Cherche la ligne de l'URL donnée (normalisée : www, utm...), ou,
    sans URL, la ligne au meilleur « score cas ». Remplit titre,
    description (contenu de la page scrapée si présent, sinon texte
    RSS), date, commune(s) et source (média + URL). Les champs de
    classement restent vides : brouillon à compléter à la main.
    Retourne (Cas ou None, message d'info)."""
    if not os.path.exists(chemin_csv):
        return None, "Fichier introuvable : " + chemin_csv
    try:
        with open(chemin_csv, newline="", encoding="utf-8-sig") as f:
            lecteur = list(csv.reader(f, delimiter=SEP_CSV))
    except OSError as exc:
        return None, "Lecture impossible : " + str(exc)
    if len(lecteur) < 2:
        return None, "CSV vide : rien à extraire"
    entetes = {h: i for i, h in enumerate(lecteur[0])}

    def col(ligne, nom):
        i = entetes.get(nom)
        return ligne[i] if i is not None and i < len(ligne) else ""

    cible = normaliser_url(url_cible) if url_cible else ""
    choix, meilleur = None, -1
    for ligne in lecteur[1:]:
        if cible:
            if normaliser_url(col(ligne, "URL de la page de détail")) == cible:
                choix = ligne
                break
        else:
            try:
                score = int(col(ligne, "score cas") or 0)
            except ValueError:
                score = 0
            if score > meilleur:
                choix, meilleur = ligne, score
    if choix is None:
        return None, ("Aucune ligne ne correspond à l'URL : " + str(url_cible))
    titre = col(choix, "titre (page)").strip() or col(choix, "titre").strip()
    description = (col(choix, "contenu (page)").strip()
                   or col(choix, "contenu").strip())
    communes = [c.strip() for c in col(choix, "commune(s)").split(";")
                if c.strip()]
    media = col(choix, "Média").strip()
    url_article = col(choix, "URL de la page de détail").strip()
    cas = Cas(
        titre=titre,
        description=description,
        date=col(choix, "date heure publication").strip()[:10],
        communes=communes,
        structure=StructureCiblee(nom=""),   # à compléter
        sources=[Source(media=media, url=url_article)] if url_article else [])
    info = ("score cas " + col(choix, "score cas") + " ; critères : "
            + col(choix, "critères cas"))
    return cas, info


# ===============================================================
# EXEMPLE ET GABARIT
# ===============================================================
def cas_exemple():
    """Exemple complet (fictif) montrant la grille remplie."""
    return Cas(
        identifiant="C0",
        titre="Annulation d'un concert dans une salle municipale (exemple fictif)",
        description=("Exemple fictif de structure : une municipalité "
                     "retire sa subvention puis annule la soirée prévue "
                     "dans sa salle des fêtes après des critiques locales."),
        date="2024-06-14",
        communes=["Grenoble"],
        structure=StructureCiblee(nom="Collectif Musiqu'Ensemble (exemple)",
                                  role="Organisateur/ice"),
        auteurs=[
            Auteur(nom="Mairie (exemple)", type="Élu-e",
                   orientation_politique="droite"),
            Auteur(nom="Collectif d'opposition (exemple)",
                   type="Groupuscule/collectif",
                   orientation_politique="extrême droite"),
        ],
        type_entrave="Financière et matérielle",
        motif="Engagement politique",
        consequence="Annulation d'événement",
        secteur="Musique",
        sources=[
            Source(media="Le Monde",
                   url="https://www.lemonde.fr/exemple fictif"),
            Source(media="France Info",
                   url="https://www.franceinfo.fr/exemple fictif"),
        ])


GABARIT_DONNEES = "\n".join([
    "# cas_donnees.py : les cas du projet DFG",
    "# (validation : uv run python src/cas/cas_entrave.py --valider cas_donnees.py)",
    "from cas_entrave import Cas, Auteur, Source, StructureCiblee",
    "",
    "cas = {",
    "    # \"C1\": Cas(...),",
    "    # \"C2\": Cas(...),",
    "}",
    "",
    "# Les champs acceptent aussi des dicts sans import :",
    "# cas = {",
    "#     \"C1\": {\"Titre\": \"...\", \"Date\": \"2024-05-01\",",
    "#            \"Commune\": \"Lyon\",",
    "#            \"Structure ciblée\": {\"nom\": \"...\", \"rôle\": \"Artiste\"},",
    "#            \"Auteurs\": [{\"nom\": \"...\", \"type\": \"Etat\",",
    "#                         \"orientation politique\": \"\"}],",
    "#            \"Type d'entrave\": \"Financière et matérielle\",",
    "#            \"Motif\": \"Religion\",",
    "#            \"Conséquence\": \"Retrait de subvention ou de rémunération\",",
    "#            \"Secteur\": \"Musique\",",
    "#            \"Sources\": [{\"média\": \"Le Monde\",",
    "#                         \"url\": \"https://...\"}]},",
    "# }",
])


# ===============================================================
# MAIN
# ===============================================================
def construire_parser():
    """Options de la ligne de commande (voir --help)."""
    ap = argparse.ArgumentParser(
        description="Mapping des cas DFG libertés culturelles (" + VERSION + ")")
    ap.add_argument("--version", action="version", version=VERSION,
                    help="afficher la version et sortir")
    ap.add_argument("--demo", action="store_true",
                    help="afficher un cas complet (fictif) + le gabarit "
                         "du fichier de données")
    ap.add_argument("--valider", metavar="FICHIER",
                    help="valider un fichier de données cas_donnees.py "
                         "(erreurs de vocabulaire seulement ; les "
                         "brouillons incomplets sont listés sans échec)")
    ap.add_argument("--export-csv", nargs="+", metavar="ARG",
                    help="exporter le corpus en CSV : --export-csv "
                         "cas_donnees.py [sortie.csv] (défaut cas_entrave.csv)")
    ap.add_argument("--export-json", nargs="+", metavar="ARG",
                    help="exporter le corpus en JSON : --export-json "
                         "cas_donnees.py [sortie.json] (défaut cas_entrave.json)")
    ap.add_argument("--from-article", metavar="CSV",
                    help="brouillon de cas depuis une ligne du CSV des "
                         "articles du poller (best score, ou l'URL via "
                         "--url) ; affiche le code prêt à coller dans "
                         "cas_donnees.py")
    ap.add_argument("--url", default=None, metavar="URL",
                    help="URL de l'article pour --from-article")
    return ap


def main():
    """Ligne de commande : options dans --help, usage dans l'en-tête du module."""
    ap = construire_parser()
    args = ap.parse_args()

    if args.demo:
        cas = cas_exemple()
        print("=== Exemple complet (fictif), JSON ===")
        print(cas.vers_json())
        erreurs, manquants = cas.valider()
        print("=== Validation === "
              + ("complet" if not erreurs and not manquants else "incomplet"))
        if erreurs:
            for e in erreurs:
                print("  [ERREUR] " + e)
        if manquants:
            print("  [à compléter] " + ", ".join(manquants))
        print("\n=== Gabarit cas_donnees.py ===")
        print(GABARIT_DONNEES)
        return 0

    if args.valider:
        corpus = charger_cas(args.valider)
        if not corpus:
            return 1
        return 1 if valider_corpus(corpus) else 0

    if args.export_csv:
        corpus = charger_cas(args.export_csv[0])
        if not corpus:
            return 1
        sortie = (args.export_csv[1] if len(args.export_csv) > 1
                  else "cas_entrave.csv")
        return exporter_corpus_csv(corpus, sortie)

    if args.export_json:
        corpus = charger_cas(args.export_json[0])
        if not corpus:
            return 1
        sortie = (args.export_json[1] if len(args.export_json) > 1
                  else "cas_entrave.json")
        return exporter_corpus_json(corpus, sortie)

    if args.from_article:
        cas, info = depuis_articles_csv(args.from_article, args.url)
        if cas is None:
            print(info, file=sys.stderr)
            return 1
        print("=== Brouillon depuis " + args.from_article + " ===")
        if info:
            print("Ligne du poller : " + info)
        print(cas.vers_json())
        print("\n=== Code prêt à coller dans cas_donnees.py ===")
        print(cas.vers_code())
        return 0

    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
