"""Check the Administrateur/Partenaire rights through NocoDB, signed in as an Editor of each project.

    python3 nocodb/postgres/test_droits.py

Needs TEST_ADMINISTRATEUR_EMAIL, TEST_ADMINISTRATEUR_PASSWORD, TEST_PARTENAIRE_EMAIL and TEST_PARTENAIRE_PASSWORD
in nocodb/.env.
Every check compares the database before and after: a refusal must also leave the data unchanged.
"""
import json
import sys
import urllib.error
import urllib.request

from client import ENV, read_env
from installer import SCHEMA, psql

MARK = "test-droits"
LINKS = ["structure", "source", "type_entrave", "motif", "consequence", "secteur", "type_cible"]
WATCHED = ["cas", "cas_auteur", "cas_organisation", "source", "structure", "region", "motif", "orientation_politique",
           *(f"cas_{t}" for t in LINKS)]
env = read_env(ENV)
URL = env["NOCODB_URL"].rstrip("/")
failures = []


class Session:
    def __init__(self, role):
        self.token = None
        _, out = self.call("POST", "/api/v1/auth/user/signin", {
            "email": env[f"TEST_{role.upper()}_EMAIL"], "password": env[f"TEST_{role.upper()}_PASSWORD"]})
        self.token = out["token"]
        _, bases = self.call("GET", "/api/v2/meta/bases")
        self.base = next(b["id"] for b in bases["list"] if b["title"] == role.capitalize())
        _, sources = self.call("GET", f"/api/v2/meta/bases/{self.base}/sources")
        source = next(s["id"] for s in sources["list"] if s.get("alias") == SCHEMA)
        _, tables = self.call("GET", f"/api/v2/meta/bases/{self.base}/{source}/tables")
        self.ids = {t["table_name"]: t["id"] for t in tables["list"]}
        self.names = {v: k for k, v in self.ids.items()}

    def call(self, method, path, body=None):
        r = urllib.request.Request(URL + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                   headers={"Content-Type": "application/json", **({"xc-auth": self.token} if self.token else {})})
        try:
            with urllib.request.urlopen(r, timeout=60) as x:
                text = x.read().decode()
                return x.status, json.loads(text) if text else None
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def rec(self, method, table, body):
        return self.call(method, f"/api/v2/tables/{self.ids[table]}/records", body)

    def link(self, method, table, target, row, target_id):
        _, meta = self.call("GET", f"/api/v2/meta/tables/{self.ids[table]}")
        col = next(c["id"] for c in meta["columns"]
                   if not c.get("system") and self.names.get((c.get("colOptions") or {}).get("fk_related_model_id")) == target)
        return self.call(method, f"/api/v2/tables/{self.ids[table]}/links/{col}/records/{row}", [{"id": target_id}])


def state():
    return psql("; ".join(f"SELECT coalesce(json_agg(t ORDER BY t::text), '[]') FROM {t} t" for t in WATCHED)
                + "; SELECT md5(string_agg(c::text, '' ORDER BY id)) FROM commune c")


def check(label, want, call):
    before = state()
    code, out = call()
    changed, ok = state() != before, code < 400
    good = (ok and changed) if want else (not ok and not changed)
    if not good:
        failures.append(label)
    print(f"{'OK   ' if good else 'ÉCHEC'} {'accepté' if want else 'refusé '} | {label}" + ("" if good else f" -> HTTP {code}, modifié={changed} {str(out)[:150]}"))
    return out


def new(table, **cols):
    names = ", ".join(cols)
    values = ", ".join(str(v) if isinstance(v, int) else f"'{v}'" for v in cols.values())
    return int(psql(f"INSERT INTO {table} ({names}) VALUES ({values}) RETURNING id"))


def cleanup():
    psql(f"""DELETE FROM cas WHERE titre LIKE '{MARK}%'; DELETE FROM source WHERE titre LIKE '{MARK}%';
             DELETE FROM structure WHERE nom LIKE '{MARK}%'; DELETE FROM cas_auteur WHERE detail_auteur LIKE '{MARK}%';
             DELETE FROM cas_organisation WHERE date_recensement = '1900-01-01'; DELETE FROM motif WHERE libelle LIKE '{MARK}%'""")


def run():
    admin, part = Session("administrateur"), Session("partenaire")
    cas = new("cas", titre=f"{MARK} admin", statut="Brouillon")  # entered by someone else: a partenaire edits it too
    aut = new("cas_auteur", detail_auteur=f"{MARK} admin", cas_id=cas)
    org = new("cas_organisation", date_recensement="1900-01-01", cas_id=cas)
    src = new("source", titre=f"{MARK} admin")
    stc = new("structure", nom=f"{MARK} admin")
    lyon = int(psql("SELECT id FROM commune WHERE code_insee = '69123'"))
    target = {t: int(psql(f"SELECT min(id) FROM {t}")) for t in LINKS if t not in ("source", "structure")}
    target |= {"source": src, "structure": stc}

    print("== Partenaire, cas et fiches liées")
    made = check("créer un cas", True, lambda: part.rec("POST", "cas", {"Titre": f"{MARK} créé"}))
    if psql(f"SELECT statut FROM cas WHERE id = {made['Id']}") != "Brouillon":
        failures.append("statut par défaut")
    check("modifier un cas saisi par un autre", True, lambda: part.rec("PATCH", "cas", {"Id": cas, "Titre": f"{MARK} admin 2"}))
    check("statut À valider", True, lambda: part.rec("PATCH", "cas", {"Id": cas, "Statut": "À valider"}))
    check("statut Archivé", True, lambda: part.rec("PATCH", "cas", {"Id": made["Id"], "Statut": "Archivé"}))
    check("choisir la commune", True, lambda: part.link("POST", "cas", "commune", cas, lyon))
    check("choisir la région", True, lambda: part.link("POST", "cas", "region", cas, 1))
    check("couleur de la mairie", True, lambda: part.link("POST", "cas", "orientation_politique", cas, 1))
    for t in LINKS:
        check(f"lier {t}", True, lambda: part.link("POST", "cas", t, cas, target[t]))
        check(f"délier {t}", True, lambda: part.link("DELETE", "cas", t, cas, target[t]))
    check("modifier un auteur", True, lambda: part.rec("PATCH", "cas_auteur", {"Id": aut, "Détail de l'auteur": f"{MARK} 2"}))
    a = check("créer un auteur", True, lambda: part.rec("POST", "cas_auteur", {"Détail de l'auteur": f"{MARK} neuf"}))
    check("rattacher l'auteur au cas", True, lambda: part.link("POST", "cas", "cas_auteur", cas, a["Id"]))
    check("supprimer un auteur", True, lambda: part.rec("DELETE", "cas_auteur", {"Id": a["Id"]}))
    check("modifier un recensement", True, lambda: part.link("POST", "cas_organisation", "organisation", org, 1))
    made_org = check("créer un recensement", True, lambda: part.rec("POST", "cas_organisation", {"Date de recensement": "1900-01-01"}))
    check("choisir l'organisation", True, lambda: part.link("POST", "cas_organisation", "organisation", made_org["Id"], 2))
    if psql(f"SELECT libelle FROM cas_organisation WHERE id = {made_org['Id']}") != "OLA":
        failures.append("libellé du recensement")
    s = check("créer une source", True, lambda: part.rec("POST", "source", {"titre": f"{MARK} neuve"}))
    check("modifier une source", True, lambda: part.rec("PATCH", "source", {"Id": src, "titre": f"{MARK} 2"}))
    check("supprimer une source", True, lambda: part.rec("DELETE", "source", {"Id": s["Id"]}))
    check("modifier une structure", True, lambda: part.rec("PATCH", "structure", {"Id": stc, "Nom": f"{MARK} 2"}))

    print("== Partenaire, validation")
    check("statut Validé", False, lambda: part.rec("PATCH", "cas", {"Id": cas, "Statut": "Validé"}))
    check("créer un cas Validé", False, lambda: part.rec("POST", "cas", {"Titre": f"{MARK} v", "Statut": "Validé"}))

    print("== Partenaire, tables de référence et accès")
    for t, f in (("commune", "Nom"), ("region", "libelle"), ("motif", "libelle"), ("organisation", "libelle"),
                 ("orientation_politique", "libelle")):
        check(f"modifier {t}", False, lambda: part.rec("PATCH", t, {"Id": 1, f: "pirate"}))
        check(f"créer {t}", False, lambda: part.rec("POST", t, {f: "pirate"}))
        check(f"supprimer {t}", False, lambda: part.rec("DELETE", t, {"Id": 1}))
    check("projet Administrateur", False, lambda: part.call("GET", f"/api/v2/meta/bases/{admin.base}/tables"))
    check("cas par l'API du projet Administrateur", False,
          lambda: part.call("PATCH", f"/api/v2/tables/{admin.ids['cas']}/records", {"Id": cas, "Statut": "Validé"}))
    check("ajouter une colonne", False, lambda: part.call("POST", f"/api/v2/meta/tables/{part.ids['cas']}/columns", {"title": "x", "column_name": "x", "uidt": "Number"}))

    print("== Administrateur")
    check("valider un cas", True, lambda: admin.rec("PATCH", "cas", {"Id": cas, "Statut": "Validé"}))
    check("créer un cas Validé", True, lambda: admin.rec("POST", "cas", {"Titre": f"{MARK} admin v", "Statut": "Validé"}))
    m = check("créer un motif", True, lambda: admin.rec("POST", "motif", {"libelle": f"{MARK} motif"}))
    check("modifier un motif", True, lambda: admin.rec("PATCH", "motif", {"Id": m["Id"], "libelle": f"{MARK} motif 2"}))
    check("supprimer un motif", True, lambda: admin.rec("DELETE", "motif", {"Id": m["Id"]}))

    print("== Partenaire, cas validé")
    check("modifier", True, lambda: part.rec("PATCH", "cas", {"Id": cas, "Titre": f"{MARK} relu"}))
    check("lier un motif", True, lambda: part.link("POST", "cas", "motif", cas, target["motif"]))
    check("repasser en brouillon", True, lambda: part.rec("PATCH", "cas", {"Id": cas, "Statut": "Brouillon"}))
    check("revalider", False, lambda: part.rec("PATCH", "cas", {"Id": cas, "Statut": "Validé"}))
    check("supprimer un cas", True, lambda: part.rec("DELETE", "cas", {"Id": made["Id"]}))


if __name__ == "__main__":
    cleanup()
    try:
        run()
    finally:
        cleanup()
    print(f"\n{len(failures)} échec(s)" + "".join(f"\n  - {f}" for f in failures))
    sys.exit(1 if failures else 0)
