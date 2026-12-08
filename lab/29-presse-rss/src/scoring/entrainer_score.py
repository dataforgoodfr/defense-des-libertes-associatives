"""
entrainer_score.py v1.2 — apprentissage des poids du score v2
=============================================================

DFG libertés culturelles. Outil de DÉVELOPPEMENT : calcule les poids
de score_detection.py à partir d'articles étiquetés (cas / non cas)
et écrit le modèle JSON lu en production. Nécessite numpy et scipy
(sans les déclarer dans le projet :
`uv run --with numpy --with scipy python src/scoring/entrainer_score.py`) ;
le reste du projet n'en a pas besoin.

Le modèle a deux parties (pre_source, source) : --cible pre_source|source
ne remplace QUE cette partie d'un modèle existant, l'autre est gardée
telle quelle. Chaque écriture incrémente le numéro du modèle et ajoute
une ligne à son historique (le numéro apparaît dans
scores.moteur_version : deux modèles du même jour se distinguent).
Refus si la cible demandée n'a pas à la fois des cas et des non-cas
étiquetés.

Données
-------
Textes, au choix :
  --db base.sqlite : pre_sources (titre + contenu_rss) et sources
      (titre + sous-titre + contenu) de la base ;
  --csv scoring_details.csv : export de rapports_validation.py
      (colonnes type, id, titre, description (pre_source), URL ;
      les sources n'y ont pas de texte, seuls leur titre et les mots
      de leur URL sont utilisés : préférer --db pour le modèle source).
Étiquettes, au choix (sinon celles de la base) :
  --etiquettes fichier.csv : colonnes type ; id ; etiquette
      [; groupe] — etiquette 1/0, oui/non, avéré/probable/non
      (avéré et probable = cas) ; groupe = identifiant du cas réel,
      pour que les articles d'un même cas restent dans le même pli ;
  base : cas_flag_reel = 1 ou cas_sma = 1 -> cas ; cas_flag_reel = 0
      -> non cas ; les autres lignes ne sont pas utilisées.

Méthode
-------
- Régression logistique pénalisée (L2), résolue par L-BFGS-B, avec
  des SIGNES IMPOSÉS pour garder un score explicable : un critère
  d'entrave, de culture, d'auteur ou de co-occurrence ne peut pas
  faire baisser le score, un critère négatif ou « seul:... » ne peut
  pas le faire monter ; les critères de réaction sont libres.
- Modèle pre_source appris sur les pre_sources ; modèle source appris
  sur tout, les sources pesant --poids-sources fois plus (elles sont
  peu nombreuses), avec une colonne « est une source » libre : sa
  valeur s'ajoute à la constante du modèle source, pour que le score
  d'une source reste une probabilité réaliste alors que la part de
  cas parmi les sources est bien plus forte que parmi les
  pre_sources.
- Validation croisée en 5 plis GROUPÉS (un cas réel, ou à défaut un
  titre, ne se retrouve jamais à la fois en apprentissage et en
  test) : les scores hors pli servent à l'évaluation et aux seuils.
- Seuil de création des cas : celui de config/parametres.toml
  ([detection] seuil_pre_source / seuil_source), choisi par
  l'exploitation et non par l'entraînement. L'entraînement affiche,
  pour ce seuil, le nombre d'articles retenus, la précision (part de
  vrais cas parmi les retenus) et le rappel (part des vrais cas
  retenus), ainsi qu'un tableau par seuil de 5 en 5 pour le régler.
  Repères gardés dans le modèle, à titre indicatif : bas = plus haut
  seuil qui garde --rappel des cas (défaut 95 %) ; haut = plus bas
  seuil dont la précision atteint --precision (défaut 90 %, au moins
  10 articles retenus).

Sorties
-------
  --modele (défaut src/scoring/modele_score_v2.json) : poids, constantes,
      seuils, évaluation ;
  <modele>_poids.csv : poids par critère et par modèle ;
  <modele>_simulation.csv : par article, étiquette, ancien score
      (dernier score de détection en base, ou « score actuel » du CSV)
      et nouveau score hors pli, décision.

Usage :
  uv run python src/scoring/entrainer_score.py
  uv run python src/scoring/entrainer_score.py --db ... --cible source
  uv run python src/scoring/entrainer_score.py --csv scoring_details.csv \\
      --etiquettes etiquettes.csv
"""

import argparse
import csv
import json
import os
import sys
from datetime import UTC, datetime

# Lancement comme fichier (uv run python src/scoring/entrainer_score.py) : le
# dossier src/ est ajouté au chemin de recherche des imports
# (« from commun import ... »). Inutile depuis src/ : uv run python -m scoring.entrainer_score
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from commun import base as BASE
from commun import chemins as CHEMINS
from commun import journal as JOURNAL
from scoring import score_detection as SD

VERSION = "v1.2"
POSITIFS = {"1", "oui", "vrai", "true", "avéré", "avere", "probable", "cas"}
NEGATIFS = {"0", "non", "faux", "false"}


def log(*args, **kwargs):
    """Trace horodatée : console + fichier de l'opération en cours
    (monitoring/<opération>_AAAA-MM.log, commun/journal.py)."""
    JOURNAL.log(*args, **kwargs)


def importer_numpy():
    try:
        import numpy as np
        from scipy.optimize import minimize
    except ImportError:
        log("[REFUS] numpy et scipy sont nécessaires à l'entraînement "
            "(uv run --with numpy --with scipy python "
            "src/scoring/entrainer_score.py ...).")
        sys.exit(1)
    return np, minimize


# ------------------------------------------------------------------
# lecture des données -> liste de dict {type, id, titre, corps, url,
# etiquette (1/0/None), groupe, ancien}
# ------------------------------------------------------------------

def lire_csv(chemin):
    with open(chemin, encoding="utf-8-sig", newline="") as f:
        lecteur = csv.DictReader(f, delimiter=";")
        lignes = []
        for r in lecteur:
            try:
                ancien = float(r.get("score actuel") or "")
            except ValueError:
                ancien = None
            lignes.append({"type": r["type"], "id": int(r["id"]),
                           "titre": r.get("titre", ""),
                           "corps": r.get("description (pre_source)", "")
                           if r["type"] == "pre_source" else "",
                           "url": r.get("URL", ""), "etiquette": None,
                           "groupe": "", "ancien": ancien})
    return lignes


def lire_base(chemin):
    """Articles de la base (pre_sources : titre + résumé ; sources :
    titre + sous-titre + texte), étiquetés par cas_flag_reel / cas_sma,
    avec leur dernier score de détection (« ancien »)."""
    conn = BASE.connecter(chemin)
    try:
        # ancien score = dernier score de détection de chaque cible
        # (modèle en service), pour comparer au nouveau modèle
        anciens = {}
        for t, i, score in conn.execute(
                "SELECT s.cible_type, s.cible_id, s.score FROM scores s "
                "JOIN (SELECT MAX(id) AS id FROM scores "
                "      WHERE moteur_version LIKE 'score_detection%' "
                "      GROUP BY cible_type, cible_id) d ON d.id = s.id"):
            anciens[(t, i)] = score
        lignes = []
        for i, titre, corps, url, flag in conn.execute(
                "SELECT id, titre, contenu_rss, url_page, cas_flag_reel "
                "FROM pre_sources"):
            lignes.append({"type": "pre_source", "id": i, "titre": titre or "",
                           "corps": corps or "", "url": url or "",
                           "etiquette": flag, "groupe": "",
                           "ancien": anciens.get(("pre_source", i))})
        for i, titre, st, corps, url, flag, sma in conn.execute(
                "SELECT id, titre, sous_titre, contenu, url, cas_flag_reel, "
                "cas_sma FROM sources"):
            etiquette = 1 if 1 in (flag, sma) else flag
            lignes.append({"type": "source", "id": i, "titre": titre or "",
                           "corps": " ".join(x for x in (st, corps) if x),
                           "url": url or "", "etiquette": etiquette,
                           "groupe": "", "ancien": anciens.get(("source", i))})
        return lignes
    finally:
        conn.close()


def appliquer_etiquettes(lignes, chemin):
    par_cle = {}
    with open(chemin, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f, delimiter=";"):
            v = (r.get("etiquette") or "").strip().lower()
            e = 1 if v in POSITIFS else 0 if v in NEGATIFS else None
            par_cle[(r["type"], int(r["id"]))] = (e, (r.get("groupe") or "").strip())
    for ligne in lignes:
        e, g = par_cle.get((ligne["type"], ligne["id"]), (None, ""))
        ligne["etiquette"], ligne["groupe"] = e, g


# ------------------------------------------------------------------
# apprentissage
# ------------------------------------------------------------------

def bornes(colonnes):
    """Signes imposés par critère (voir docstring)."""
    famille = {f"mot:{nom}": fam for fam, nom, _ in SD.LEXIQUE}
    out = []
    for c in colonnes:
        fam = famille.get(c)
        if (fam in ("culture", "entrave", "auteur")
                or c.startswith(("cooc:", "nb familles", "titre:culture",
                                 "titre:entrave", "titre:auteur"))):
            out.append((0, None))
        elif fam == "negatif" or c.startswith(("seul:", "titre:negatif", "texte vide")):
            out.append((None, 0))
        else:
            out.append((None, None))
    return out


def ajuster(np, minimize, X, y, l2, poids=None, limites=None):
    """Régression logistique L2 pondérée ; retourne (beta, constante).
    Perte = Σ w·[log(1 + e^z) - y·z] + l2/2·|beta|² ; le gradient est
    fourni à L-BFGS-B (bornes = signes imposés)."""
    n, p = X.shape
    w = np.ones(n) if poids is None else np.asarray(poids, float)
    w = w / w.mean()

    def perte(theta):
        beta, b0 = theta[:-1], theta[-1]
        z = X @ beta + b0
        pr = 1 / (1 + np.exp(-z))
        g = np.append(X.T @ (w * (pr - y)) + l2 * beta, (w * (pr - y)).sum())
        return (w * (np.logaddexp(0, z) - y * z)).sum() + 0.5 * l2 * beta @ beta, g
    b = (limites or [(None, None)] * p) + [(None, None)]
    res = minimize(perte, np.zeros(p + 1), jac=True, method="L-BFGS-B",
                   bounds=b, options={"maxiter": 3000})
    return res.x[:-1], float(res.x[-1])


def auc(np, s, y):
    """Aire sous la courbe ROC (probabilité qu'un cas ait un score
    plus haut qu'un non-cas), ex æquo comptés pour moitié."""
    s, y = np.asarray(s, float), np.asarray(y, int)
    n1, n0 = int(y.sum()), int(len(y) - y.sum())
    if not n1 or not n0:
        return None
    ordre = np.argsort(s, kind="mergesort")
    rangs = np.empty(len(s))
    s_tries = s[ordre]
    i = 0
    while i < len(s):                      # rangs moyens des ex æquo
        j = i
        while j + 1 < len(s) and s_tries[j + 1] == s_tries[i]:
            j += 1
        rangs[ordre[i:j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return round(float((rangs[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)), 3)


def seuil_rappel(np, score, y, cible):
    for s in sorted(set(score.tolist()), reverse=True):
        if y[score >= s].sum() >= cible * y.sum():
            return int(s)
    return 0


def seuil_precision(np, score, y, cible, minimum=10):
    for s in sorted(set(score.tolist())):
        sel = score >= s
        if sel.sum() >= minimum and y[sel].mean() >= cible:
            return int(s)
    return None


def tableau(np, score, y, seuils):
    lignes = []
    for s in seuils:
        sel = score >= s
        lignes.append({"seuil": s, "retenus": int(sel.sum()),
                       "precision": round(100 * float(y[sel].mean())) if sel.sum() else None,
                       "rappel": round(100 * float(y[sel].sum() / y.sum())) if y.sum() else None})
    return lignes


NB_PLIS = 5


def parser_arguments():
    """Options de la ligne de commande (voir --help)."""
    ap = argparse.ArgumentParser(description="Apprentissage des poids du score v2.")
    ap.add_argument("--version", action="version", version=f"entrainer_score.py {VERSION}")
    source = ap.add_mutually_exclusive_group(required=True)
    source.add_argument("--db", help="base SQLite (textes + étiquettes)")
    source.add_argument("--csv", help="export scoring_details.csv")
    ap.add_argument("--etiquettes", help="CSV type;id;etiquette[;groupe]")
    ap.add_argument("--modele", default=SD.FICHIER_MODELE)
    ap.add_argument("--l2", type=float, default=2.0, help="pénalisation (défaut 2)")
    ap.add_argument("--poids-sources", type=float, default=10.0)
    ap.add_argument("--rappel", type=float, default=0.95)
    ap.add_argument("--precision", type=float, default=0.90)
    ap.add_argument("--graine", type=int, default=0, help="tirage des plis")
    ap.add_argument("--cible", default="toutes",
                    choices=("toutes", "pre_source", "source"),
                    help="partie du modèle à remplacer (défaut : toutes ; "
                         "pre_source ou source : l'autre partie du modèle "
                         "existant est conservée)")
    return ap.parse_args()


def charger_articles(args):
    """Articles étiquetés (0 ou 1) de la base ou du CSV, étiquettes
    éventuellement remplacées par --etiquettes. Sortie du programme si
    la base est introuvable ou s'il n'y a aucun article étiqueté."""
    if args.db:
        args.db, existe, essais = CHEMINS.resoudre_chemin_base(args.db)
        if not existe:
            log("[REFUS] base introuvable : " + " ; ".join(essais))
            sys.exit(1)
    lignes = lire_base(args.db) if args.db else lire_csv(args.csv)
    if args.etiquettes:
        appliquer_etiquettes(lignes, args.etiquettes)
    lignes = [ligne for ligne in lignes if ligne["etiquette"] in (0, 1)]
    if not lignes:
        log("[REFUS] aucune ligne étiquetée.")
        sys.exit(1)
    return lignes


def matrice_criteres(np, lignes, colonnes):
    """(X, y, est_source) : valeur de chaque critère par article,
    étiquette, et masque des sources."""
    X = np.zeros((len(lignes), len(colonnes)))
    rang = {c: j for j, c in enumerate(colonnes)}
    for i, ligne in enumerate(lignes):
        titre, corps = SD.preparer(ligne["type"], ligne["titre"], ligne["corps"],
                                   ligne["url"])
        for c, v in SD.caracteristiques(titre, corps)[0].items():
            X[i, rang[c]] = v
    y = np.array([ligne["etiquette"] for ligne in lignes], float)
    est_src = np.array([ligne["type"] == "source" for ligne in lignes])
    return X, y, est_src


def plis_groupes(np, lignes, graine):
    """Numéro de pli (0 à NB_PLIS - 1) de chaque article. Les articles
    d'un même groupe (même cas réel, sinon même début de titre : la
    pre_source et sa source, ou deux médias reprenant la même dépêche)
    vont dans le même pli, pour ne pas évaluer le modèle sur un quasi
    doublon de ses données d'apprentissage."""
    groupes = [ligne["groupe"] or " ".join(SD.titre_sans_media(ligne["titre"]).lower().split())[:60]
               for ligne in lignes]
    code = {g: k for k, g in enumerate(dict.fromkeys(groupes))}
    tirage = np.random.RandomState(graine).randint(0, NB_PLIS, len(code))
    return np.array([tirage[code[g]] for g in groupes])


def ajuster_deux_modeles(np, minimize, X, y, est_src, masque, args, limites):
    """Ajuste les deux parties du modèle sur les articles du masque :
    pre_source sur les seules pre_sources ; source sur tous les articles
    (les sources pèsent --poids-sources fois plus), avec une colonne
    supplémentaire « est une source » de poids libre.
    Retourne ((beta_p, b0_p), (beta_s, b0_s)), beta_s avec sa colonne
    supplémentaire en dernier."""
    Xs = np.hstack([X, est_src[:, None].astype(float)])
    poids_src = np.where(est_src, args.poids_sources, 1.0)
    pre = ajuster(np, minimize, X[masque & ~est_src], y[masque & ~est_src], args.l2,
                  limites=limites)
    src = ajuster(np, minimize, Xs[masque], y[masque], args.l2, poids_src[masque],
                  [*limites, (None, None)])
    return pre, src


def scores_hors_pli(np, minimize, X, y, est_src, pli, args, limites):
    """Score 0-100 de chaque article par un modèle entraîné SANS son pli
    (validation croisée) : estimation honnête des performances."""
    Xs = np.hstack([X, est_src[:, None].astype(float)])
    hors_pli = np.zeros(len(y))
    for k in range(NB_PLIS):
        log(f"  [VALIDATION CROISÉE] pli {k + 1}/{NB_PLIS}")
        (b, c), (bs, cs) = ajuster_deux_modeles(np, minimize, X, y, est_src, pli != k,
                                                args, limites)
        m = (pli == k) & ~est_src
        hors_pli[m] = 1 / (1 + np.exp(-(X[m] @ b + c)))
        m = (pli == k) & est_src
        hors_pli[m] = 1 / (1 + np.exp(-(Xs[m] @ bs + cs)))
    return np.round(100 * hors_pli).astype(int)


def evaluer(np, y, est_src, nouveau, ancien, args):
    """Seuils (bas : rappel visé, haut : précision visée) et mesures par
    partie (AUC nouveau / ancien score, précision et rappel au seuil
    haut, tableau par seuil). Retourne (evaluation, seuils) ; une partie
    sans cas étiqueté a des seuils par défaut et pas d'évaluation."""
    evaluation, seuils = {}, {}
    for nom, masque in (("pre_source", ~est_src), ("source", est_src)):
        ym, nm = y[masque], nouveau[masque]
        if not masque.any() or not ym.sum():
            log(f"[ATTENTION] {nom} : pas de cas étiqueté, seuils par défaut")
            seuils[nom] = {"bas": 5, "haut": 90}
            continue
        bas = seuil_rappel(np, nm, ym, args.rappel)
        haut = seuil_precision(np, nm, ym, args.precision)
        haut = max(haut if haut is not None else 90, bas)
        seuils[nom] = {"bas": bas, "haut": haut}
        a_conn = masque & ~np.isnan(ancien)
        evaluation[nom] = {
            "articles": int(masque.sum()), "cas": int(ym.sum()),
            "auc_nouveau": auc(np, nm, ym),
            "auc_ancien": auc(np, ancien[a_conn], y[a_conn]) if a_conn.any() else None,
            "seuils": seuils[nom],
            "a_relire_au_seuil_bas": int((nm >= bas).sum()),
            "precision_au_seuil_haut": round(100 * float(ym[nm >= haut].mean()))
            if (nm >= haut).any() else None,
            "rappel_au_seuil_haut": round(100 * float(ym[nm >= haut].sum() / ym.sum())),
            "tableau": tableau(np, nm, ym, list(range(5, 100, 5)))}
        # seuil d'exploitation (config/parametres.toml) : ce que
        # donnerait ce modèle sur les articles étiquetés
        s_expl = SD.seuil(nom)
        retenus = nm >= s_expl
        evaluation[nom]["seuil_exploitation"] = {
            "seuil": s_expl, "retenus": int(retenus.sum()),
            "precision": round(100 * float(ym[retenus].mean())) if retenus.any() else None,
            "rappel": round(100 * float(ym[retenus].sum() / ym.sum()))}
        e = evaluation[nom]
        x = e["seuil_exploitation"]
        log(f"[{nom}] AUC nouveau {e['auc_nouveau']} (ancien {e['auc_ancien']}) ; "
            f"au seuil d'exploitation {x['seuil']} : {x['retenus']} retenu(s), "
            f"précision {x['precision']} %, rappel {x['rappel']} % "
            f"(repères : bas={bas}, haut={haut})")
    return evaluation, seuils


def mettre_a_jour_modele(args, colonnes, finaux, evaluation, seuils):
    """Modèle existant (ou neuf) mis à jour avec les parties entraînées,
    numéro incrémenté, ligne d'historique ajoutée. Retourne
    (modele, numero, cibles). Sortie du programme si --cible demande une
    partie sans étiquettes exploitables ou sans modèle complet à
    compléter."""
    if args.cible != "toutes" and args.cible not in evaluation:
        log(f"[REFUS] {args.cible} : il faut des cas ET des non-cas "
            "étiquetés pour entraîner cette partie ; modèle non écrit.")
        sys.exit(1)
    (beta_p, b0_p), (beta_s, b0_s) = finaux
    date = datetime.now(UTC).strftime("%Y-%m-%d")
    donnees = {"origine": os.path.basename(args.db or args.csv),
               "etiquettes": os.path.basename(args.etiquettes) if args.etiquettes
               else "base (cas_flag_reel, cas_sma)",
               "l2": args.l2, "poids_sources": args.poids_sources}
    nouveau_jeu = {
        "pre_source": {"constante": round(b0_p, 4), "seuils": seuils["pre_source"],
                       "poids": {c: round(float(w), 4)
                                 for c, w in zip(colonnes, beta_p, strict=True) if w}},
        "source": {"constante": round(b0_s, 4), "seuils": seuils["source"],
                   "poids": {c: round(float(w), 4)
                             for c, w in zip(colonnes, beta_s, strict=True) if w}}}
    # modèle existant : base de départ (numéro, historique, et partie
    # non entraînée si --cible) ; absent ou illisible : modèle neuf
    try:
        with open(args.modele, encoding="utf-8") as f:
            modele = json.load(f)
    except (OSError, ValueError):
        modele = {}
    if args.cible != "toutes" and not all(c in modele for c in ("pre_source", "source")):
        log(f"[REFUS] --cible {args.cible} : {args.modele} absent ou incomplet "
            "(il faut un modèle complet dont garder l'autre partie).")
        sys.exit(1)
    if args.cible == "toutes":
        # une partie sans étiquettes exploitables garde la version du
        # modèle existant ; sans modèle existant, elle est écrite
        # quand même (seuils par défaut, à réentraîner)
        cibles = tuple(n for n in ("pre_source", "source")
                       if n in evaluation or n not in modele)
    else:
        cibles = (args.cible,)
    modele.setdefault("evaluation", {})
    for nom in cibles:
        modele[nom] = nouveau_jeu[nom]
        modele[nom]["donnees"] = dict(donnees, date=date)
        if nom in evaluation:
            modele["evaluation"][nom] = evaluation[nom]
    numero = int(modele.get("numero", 0)) + 1
    modele.update({"version": SD.VERSION, "date_entrainement": date,
                   "numero": numero})
    modele.pop("donnees", None)          # remplacé par donnees par partie
    modele.setdefault("historique", []).append(
        {"numero": numero, "date": date, "cible": args.cible,
         "donnees": donnees,
         "auc": {n: evaluation[n]["auc_nouveau"] for n in cibles
                 if n in evaluation},
         "seuils": {n: seuils[n] for n in cibles}})
    return modele, numero, cibles


def ecrire_sorties(args, modele, colonnes, finaux, lignes, nouveau):
    """Modèle JSON, poids par critère (_poids.csv) et simulation par
    article (_simulation.csv : ancien score, nouveau score hors pli,
    décision)."""
    (beta_p, _), (beta_s, _) = finaux
    with open(args.modele, "w", encoding="utf-8") as f:
        json.dump(modele, f, ensure_ascii=False, indent=1)
    base = os.path.splitext(args.modele)[0]
    with open(base + "_poids.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["critère", "poids pre_source", "poids source"])
        for c, bp, bs in sorted(zip(colonnes, beta_p, beta_s, strict=True), key=lambda t: -t[1]):
            w.writerow([c, round(float(bp), 3), round(float(bs), 3)])
    with open(base + "_simulation.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["type", "id", "etiquette", "score ancien", "score nouveau (hors pli)",
                    "décision"])
        for ligne, s in zip(lignes, nouveau, strict=True):
            w.writerow([ligne["type"], ligne["id"], ligne["etiquette"],
                        "" if ligne["ancien"] is None else int(ligne["ancien"]), int(s),
                        SD.decision(ligne["type"], int(s))])


def main():
    """Étapes : articles étiquetés -> critères -> validation croisée
    (scores hors pli) -> modèle final sur tous les articles -> seuils et
    évaluation -> modèle JSON et fichiers CSV."""
    for flux_sortie in (sys.stdout, sys.stderr):
        try:
            flux_sortie.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    args = parser_arguments()
    JOURNAL.configurer("scoring")
    np, minimize = importer_numpy()

    lignes = charger_articles(args)
    colonnes = SD.liste_criteres()
    X, y, est_src = matrice_criteres(np, lignes, colonnes)
    log(f"[DONNÉES] {int((~est_src).sum())} pre_source(s) dont "
        f"{int(y[~est_src].sum())} cas, {int(est_src.sum())} source(s) dont "
        f"{int(y[est_src].sum())} cas ; {len(colonnes)} critères")
    limites = bornes(colonnes)
    nouveau = scores_hors_pli(np, minimize, X, y, est_src,
                              plis_groupes(np, lignes, args.graine), args, limites)
    ancien = np.array([ligne["ancien"] if ligne["ancien"] is not None else np.nan
                       for ligne in lignes])

    # modèle final : tous les articles
    tous = np.ones(len(y), bool)
    pre, (beta_s, b0_s) = ajuster_deux_modeles(np, minimize, X, y, est_src, tous,
                                               args, limites)
    b0_s += float(beta_s[-1])          # décalage propre aux sources
    finaux = (pre, (beta_s[:-1], b0_s))

    evaluation, seuils = evaluer(np, y, est_src, nouveau, ancien, args)
    modele, numero, cibles = mettre_a_jour_modele(args, colonnes, finaux,
                                                  evaluation, seuils)
    ecrire_sorties(args, modele, colonnes, finaux, lignes, nouveau)
    log(f"[OK] modèle n°{numero} écrit : {args.modele} (partie(s) : "
        f"{', '.join(cibles)} ; + _poids.csv, _simulation.csv)")


if __name__ == "__main__":
    main()
