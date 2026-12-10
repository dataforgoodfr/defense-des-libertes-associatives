"""Rapport « communes_a_verifier » : cas dont les communes reliées sont
douteuses, à relire et corriger dans NocoDB. Rien n'est modifié.

L'extraction (scoring/extraction_grille.py) relie au cas jusqu'à trois
noms de lieux trouvés dans ses articles, et chaque nom à TOUTES les
communes de ce nom quand le texte ne permet pas de les départager
(pas de département cité). Trois signaux de doute, calculés par cas :

  * homonymes : un même nom relié à plusieurs communes (Saint-Denis de
    l'Aude, du Gard, de Seine-Saint-Denis, de La Réunion) ; il faut
    garder la bonne ;
  * nom suspect : un nom qui est aussi un prénom ou un mot courant
    (Marie, François, Dieudonné, Saône...) et a sans doute été pris
    pour un lieu ; liste NOMS_SUSPECTS ci-dessous, à compléter ;
  * commune isolée : les autres communes du cas sont dans un même
    département et celle-ci non (lieu cité au passage, plutôt que lieu
    du cas) ;
  * lieu du titre absent : le titre généré « Type : structure (Lieu) »
    cite un lieu qui n'est pas parmi les communes du cas (lieu principal
    à l'étranger, ou commune principale différente du titre).

À rejouer après chaque rescorage ou chaque amélioration de
l'extraction : les nombres affichés en console mesurent la qualité des
communes ; un cas validé (cas_avere = 1) garde ses communes au
rescorage, ses corrections faites à la main aussi.
"""

import csv
import os
import re
import unicodedata
from collections import Counter, defaultdict

from scoring.extraction_grille import NOMS_AMBIGUS

# prénoms et mots courants qui sont aussi des noms de communes (casse
# et accents ignorés) : liste unique, tenue dans l'extraction (qui ne
# les retient que derrière « à », « maire de »...) ; ici signalés,
# jamais retirés automatiquement. Orange, Lens... sont de vraies villes
# souvent concernées : non listées.
NOMS_SUSPECTS = NOMS_AMBIGUS

ENTETE = ["a_verifier", "cas_id", "titre", "validation", "nb_communes", "communes",
          "homonymes", "noms_suspects", "communes_isolees", "lieu_titre_absent",
          "url"]

SQL = """
SELECT c.id, c.titre, c.cas_avere, co.nom, co.code_insee,
       (SELECT cs.url FROM cas_sources cs WHERE cs.cas_id = c.id
        ORDER BY cs.rowid LIMIT 1)
FROM cas c
JOIN cas_communes cc ON cc.cas_id = c.id
JOIN communes co ON co.id = cc.commune_id
ORDER BY c.id, co.code_insee
"""


def _cle(nom):
    """Nom comparable : minuscules sans accents."""
    nom = unicodedata.normalize("NFKD", nom or "")
    return "".join(c for c in nom if not unicodedata.combining(c)).lower()


def _departement(code):
    code = code or ""
    return code[:3] if code.startswith("97") else code[:2]


def analyser(communes):
    """Signaux de doute d'un cas, à partir de [(nom, code INSEE)] :
    (homonymes, noms suspects, communes isolées), listes de noms."""
    par_nom = defaultdict(list)
    for nom, code in communes:
        par_nom[nom].append(code)
    homonymes = sorted(n for n, codes in par_nom.items() if len(codes) > 1)
    suspects = sorted(n for n in par_nom if _cle(n) in NOMS_SUSPECTS)
    # département majoritaire (au moins deux communes distinctes, hors
    # homonymes) : une commune d'un autre département est isolée
    isolees = []
    distinctes = [(n, c) for n, c in communes if n not in homonymes]
    deps = Counter(_departement(c) for _, c in distinctes)
    if deps and deps.most_common(1)[0][1] >= 2:
        principal = deps.most_common(1)[0][0]
        isolees = sorted(f"{n} ({c})" for n, c in distinctes
                         if _departement(c) != principal)
    return homonymes, suspects, isolees


def lieu_titre_absent(titre, communes):
    """Lieu du titre généré « Type : structure (Lieu) » s'il n'est pas
    parmi les communes [(nom, code)] du cas ; "" sinon (ou titre sans
    lieu entre parenthèses, comme les titres bruts d'articles)."""
    m = re.search(r"\(([^()]+)\)\s*$", titre or "")
    if not m:
        return ""
    lieu = m.group(1).strip()
    noms = {_cle(n).replace("-", " ") for n, _ in communes}
    return "" if _cle(lieu).replace("-", " ") in noms else lieu


def rapport_communes(conn, chemin_sortie, log=print):
    """Écrit communes_a_verifier.csv : un cas par ligne, tous les cas
    qui ont au moins une commune ; colonne a_verifier (oui / non), les
    cas à vérifier d'abord, les plus chargés en communes en tête.
    Retourne (cas à vérifier, autres cas avec communes, lignes)."""
    cas = {}
    for cid, titre, avere, nom, code, url in conn.execute(SQL):
        c = cas.setdefault(cid, {"titre": titre or "", "avere": avere,
                                 "communes": [], "url": url or ""})
        c["communes"].append((nom, code))
    lignes = []
    compte_homonymes, compte_suspects = Counter(), Counter()
    nb_isoles = nb_lieu_titre = 0
    for cid, c in cas.items():
        homonymes, suspects, isolees = analyser(c["communes"])
        lieu_titre = lieu_titre_absent(c["titre"], c["communes"])
        compte_homonymes.update(homonymes)
        compte_suspects.update(suspects)
        nb_isoles += bool(isolees)
        nb_lieu_titre += bool(lieu_titre)
        lignes.append([
            "oui" if (homonymes or suspects or isolees or lieu_titre) else "non",
            cid, c["titre"], {1: "avéré", 0: "pas un cas"}.get(c["avere"], "à valider"),
            len(c["communes"]),
            ", ".join(f"{n} ({code})" for n, code in c["communes"]),
            ", ".join(homonymes), ", ".join(suspects), ", ".join(isolees),
            lieu_titre, c["url"]])
    lignes.sort(key=lambda lg: (lg[0] != "oui", -lg[4], lg[1]))
    a_verifier = sum(1 for lg in lignes if lg[0] == "oui")

    os.makedirs(os.path.dirname(os.path.abspath(chemin_sortie)), exist_ok=True)
    with open(chemin_sortie, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(ENTETE)
        w.writerows(lignes)

    nb_cas = conn.execute("SELECT COUNT(*) FROM cas").fetchone()[0]
    repartition = Counter(len(c["communes"]) for c in cas.values())
    log(f"[COMMUNES] {len(cas)} cas sur {nb_cas} ont au moins une commune ; "
        "communes par cas : " + ", ".join(
            f"{n} cas à {k}" for k, n in sorted(repartition.items())))
    log(f"      cas à vérifier : {a_verifier} (homonymes : "
        f"{sum(1 for lg in lignes if lg[6])}, noms suspects : "
        f"{sum(1 for lg in lignes if lg[7])}, commune isolée : {nb_isoles}, "
        f"lieu du titre absent : {nb_lieu_titre})")
    if compte_homonymes:
        log("      homonymes les plus fréquents : " + ", ".join(
            f"{n} ({k})" for n, k in compte_homonymes.most_common(8)))
    if compte_suspects:
        log("      noms suspects : " + ", ".join(
            f"{n} ({k})" for n, k in compte_suspects.most_common(8)))
    return a_verifier, len(lignes) - a_verifier, len(lignes)
