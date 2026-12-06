"""Check the SMA/OLA rights on the local instance, through NocoDB, signed in as an Editor of each project.

    python3 nocodb/postgres/test_droits.py

Needs TEST_SMA_EMAIL, TEST_SMA_PASSWORD, TEST_OLA_EMAIL and TEST_OLA_PASSWORD in nocodb/.env.
Every check compares the database before and after: a refusal must also leave the data unchanged.
"""
import json
import sys
import urllib.error
import urllib.request

from client import ENV, read_env
from installer import psql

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
        self.base = next(b["id"] for b in bases["list"] if b["title"] == f"Cas {role.upper()}")
        _, sources = self.call("GET", f"/api/v2/meta/bases/{self.base}/sources")
        source = next(s["id"] for s in sources["list"] if s.get("alias") == "cas_libertes")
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


def new(table, owner, **cols):
    cols["proprietaire"] = owner
    names = ", ".join(cols)
    values = ", ".join(str(v) if isinstance(v, int) else f"'{v}'" for v in cols.values())
    return int(psql(f"INSERT INTO {table} ({names}) VALUES ({values}) RETURNING id"))


def cleanup():
    psql(f"""DELETE FROM cas WHERE titre LIKE '{MARK}%'; DELETE FROM source WHERE titre LIKE '{MARK}%';
             DELETE FROM structure WHERE nom LIKE '{MARK}%'; DELETE FROM cas_auteur WHERE detail_auteur LIKE '{MARK}%';
             DELETE FROM cas_organisation WHERE date_recensement = '1900-01-01'""")


def run():
    sma, ola = Session("sma"), Session("ola")
    s_cas, o_cas = (new("cas", o, titre=f"{MARK} {o}", statut="Brouillon") for o in ("sma", "ola"))
    s_aut, o_aut = (new("cas_auteur", o, detail_auteur=f"{MARK} {o}", cas_id=i) for o, i in (("sma", s_cas), ("ola", o_cas)))
    s_org, o_org = (new("cas_organisation", o, date_recensement="1900-01-01", cas_id=i) for o, i in (("sma", s_cas), ("ola", o_cas)))
    s_src, o_src = (new("source", o, titre=f"{MARK} {o}") for o in ("sma", "ola"))
    s_str, o_str = (new("structure", o, nom=f"{MARK} {o}") for o in ("sma", "ola"))
    orphan = new("cas_auteur", "sma", detail_auteur=f"{MARK} orphelin")
    lyon = int(psql("SELECT id FROM commune WHERE code_insee = '69123'"))
    target = {t: int(psql(f"SELECT min(id) FROM {t}")) for t in LINKS if t not in ("source", "structure")}
    target |= {"source": s_src, "structure": s_str}

    print("== OLA, ses cas")
    made = check("créer un cas", True, lambda: ola.rec("POST", "cas", {"Titre": f"{MARK} créé"}))
    row = psql(f"SELECT proprietaire || '/' || statut FROM cas WHERE id = {made['id']}")
    if row != "ola/Brouillon":
        failures.append(f"valeurs par défaut : {row}")
    check("modifier le titre", True, lambda: ola.rec("PATCH", "cas", {"id": o_cas, "Titre": f"{MARK} ola 2"}))
    check("statut À valider", True, lambda: ola.rec("PATCH", "cas", {"id": o_cas, "Statut": "À valider"}))
    check("statut Validé", False, lambda: ola.rec("PATCH", "cas", {"id": o_cas, "Statut": "Validé"}))
    check("créer un cas Validé", False, lambda: ola.rec("POST", "cas", {"Titre": f"{MARK} v", "Statut": "Validé"}))
    check("donner son cas au SMA", False, lambda: ola.rec("PATCH", "cas", {"id": o_cas, "Propriétaire": "sma"}))
    check("choisir la commune", True, lambda: ola.link("POST", "cas", "commune", o_cas, lyon))
    check("choisir la région", True, lambda: ola.link("POST", "cas", "region", o_cas, 1))
    check("couleur de la mairie", True, lambda: ola.link("POST", "cas", "orientation_politique", o_cas, 1))
    for t in LINKS:
        check(f"lier {t}", True, lambda: ola.link("POST", "cas", t, o_cas, target[t]))
        check(f"délier {t}", True, lambda: ola.link("DELETE", "cas", t, o_cas, target[t]))
    check("modifier son auteur", True, lambda: ola.rec("PATCH", "cas_auteur", {"id": o_aut, "Détail de l'auteur": f"{MARK} ola 2"}))
    a = check("créer un auteur", True, lambda: ola.rec("POST", "cas_auteur", {"Détail de l'auteur": f"{MARK} neuf"}))
    check("rattacher l'auteur à son cas", True, lambda: ola.link("POST", "cas", "cas_auteur", o_cas, a["id"]))
    check("créer une source", True, lambda: ola.rec("POST", "source", {"Titre": f"{MARK} neuve"}))
    check("modifier sa source", True, lambda: ola.rec("PATCH", "source", {"id": o_src, "Titre": f"{MARK} ola 2"}))
    check("modifier sa structure", True, lambda: ola.rec("PATCH", "structure", {"id": o_str, "Nom": f"{MARK} ola 2"}))

    made_org = check("créer un recensement", True, lambda: ola.rec("POST", "cas_organisation", {"Date de recensement": "1900-01-01"}))
    check("choisir l'organisation", True, lambda: ola.link("POST", "cas_organisation", "organisation", made_org["id"], 2))
    if psql(f"SELECT libelle FROM cas_organisation WHERE id = {made_org['id']}") != "OLA":
        failures.append("libellé du recensement")
    print("== OLA, fiches du SMA")
    for t, i, f in (("cas", s_cas, "Titre"), ("cas_auteur", s_aut, "Détail de l'auteur"), ("cas_auteur", orphan, "Détail de l'auteur"),
                    ("source", s_src, "Titre"), ("structure", s_str, "Nom")):
        check(f"modifier {t} {i}", False, lambda: ola.rec("PATCH", t, {"id": i, f: f"{MARK} pirate"}))
        check(f"supprimer {t} {i}", False, lambda: ola.rec("DELETE", t, {"id": i}))
    check("modifier recensement", False, lambda: ola.rec("PATCH", "cas_organisation", {"id": s_org, "Date de recensement": "1900-01-02"}))
    check("s'approprier un cas", False, lambda: ola.rec("PATCH", "cas", {"id": s_cas, "Propriétaire": "ola"}))
    check("changer la commune", False, lambda: ola.link("POST", "cas", "commune", s_cas, lyon))
    check("rattacher un auteur à un cas du SMA", False, lambda: ola.link("POST", "cas", "cas_auteur", s_cas, o_aut))
    check("prendre un auteur du SMA", False, lambda: ola.link("POST", "cas", "cas_auteur", o_cas, s_aut))
    for t in LINKS:
        check(f"lier {t}", False, lambda: ola.link("POST", "cas", t, s_cas, target[t]))
        psql(f"INSERT INTO cas_{t} (cas_id, {t}_id) VALUES ({s_cas}, {target[t]})")
        check(f"délier {t}", False, lambda: ola.link("DELETE", "cas", t, s_cas, target[t]))
    check("lier depuis la source", False, lambda: ola.link("POST", "source", "cas", o_src, s_cas))

    print("== OLA, tables de référence et accès")
    for t, f in (("commune", "Nom"), ("region", "Libellé"), ("motif", "Libellé"), ("orientation_politique", "Libellé")):
        check(f"modifier {t}", False, lambda: ola.rec("PATCH", t, {"id": 1, f: "pirate"}))
        check(f"créer {t}", False, lambda: ola.rec("POST", t, {f: "pirate"}))
        check(f"supprimer {t}", False, lambda: ola.rec("DELETE", t, {"id": 1}))
    check("projet SMA", False, lambda: ola.call("GET", f"/api/v2/meta/bases/{sma.base}/tables"))
    check("cas par l'API du projet SMA", False, lambda: ola.call("PATCH", f"/api/v2/tables/{sma.ids['cas']}/records", {"id": s_cas, "Titre": "pirate"}))
    check("ajouter une colonne", False, lambda: ola.call("POST", f"/api/v2/meta/tables/{ola.ids['cas']}/columns", {"title": "x", "column_name": "x", "uidt": "Number"}))

    print("== SMA")
    check("modifier un cas de l'OLA", True, lambda: sma.rec("PATCH", "cas", {"id": o_cas, "Description": "relu"}))
    check("valider un cas de l'OLA", True, lambda: sma.rec("PATCH", "cas", {"id": o_cas, "Statut": "Validé"}))
    check("valider son cas", True, lambda: sma.rec("PATCH", "cas", {"id": s_cas, "Statut": "Validé"}))
    check("modifier un auteur de l'OLA", True, lambda: sma.rec("PATCH", "cas_auteur", {"id": o_aut, "Détail de l'auteur": f"{MARK} relu"}))
    check("lier une source de l'OLA", True, lambda: sma.link("POST", "cas", "source", o_cas, o_src))
    check("créer un cas", True, lambda: sma.rec("POST", "cas", {"Titre": f"{MARK} sma 2"}))

    print("== OLA, son cas validé")
    check("modifier", False, lambda: ola.rec("PATCH", "cas", {"id": o_cas, "Titre": f"{MARK} tard"}))
    check("repasser en brouillon", False, lambda: ola.rec("PATCH", "cas", {"id": o_cas, "Statut": "Brouillon"}))
    check("supprimer", False, lambda: ola.rec("DELETE", "cas", {"id": o_cas}))
    check("lier un motif", False, lambda: ola.link("POST", "cas", "motif", o_cas, target["motif"]))
    check("modifier son auteur", False, lambda: ola.rec("PATCH", "cas_auteur", {"id": o_aut, "Détail de l'auteur": f"{MARK} tard"}))
    check("modifier sa source liée", False, lambda: ola.rec("PATCH", "source", {"id": o_src, "Titre": f"{MARK} tard"}))
    check("modifier le recensement", False, lambda: ola.rec("PATCH", "cas_organisation", {"id": o_org, "Date de recensement": "1900-01-02"}))
    check("supprimer un cas non validé", True, lambda: ola.rec("DELETE", "cas", {"id": made["id"]}))


if __name__ == "__main__":
    cleanup()
    try:
        run()
    finally:
        cleanup()
    print(f"\n{len(failures)} échec(s)" + "".join(f"\n  - {f}" for f in failures))
    sys.exit(1 if failures else 0)
