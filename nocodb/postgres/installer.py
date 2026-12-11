"""Create the case schema "cas" in NocoDB's PostgreSQL database: the data model (schema.sql), then the users and their
permissions (permissions.sql), in one transaction, then every commune of the 18 regions (public API geo.api.gouv.fr).

    read -rs POSTGRESQL_ADDON_URI && export POSTGRESQL_ADDON_URI   # paste the add-on's URI, nothing is echoed
    python3 nocodb/postgres/installer.py
    python3 nocodb/postgres/installer.py --droits   # after a restore with --no-privileges: permissions.sql only

Connects from outside like any client, with the add-on's credentials: the user that owns NocoDB's database, with the
CREATEROLE attribute. POSTGRESQL_ADDON_URI comes from the environment, or else from the env file (see client.py).
Needs psql. Stops if the schema already exists: it never overwrites data. The roles' passwords come from the env file,
CAS_ADMINISTRATEUR_PASSWORD and CAS_PARTENAIRE_PASSWORD, generated there on the first run.
"""
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from client import ENV, norm, read_env

SCHEMA = "cas"
HERE = Path(__file__).parent
GEO_URL = "https://geo.api.gouv.fr/communes?fields=nom,code,departement,region,centre&format=json"


def connection():
    """libpq variables from the add-on's URI: the password never shows on a command line."""
    uri = os.environ.get("POSTGRESQL_ADDON_URI") or read_env(ENV).get("POSTGRESQL_ADDON_URI")
    if not uri:
        sys.exit("POSTGRESQL_ADDON_URI manquant (environnement ou fichier d'environnement).")
    u = urlsplit(uri)
    env = {"PGHOST": u.hostname, "PGPORT": str(u.port or 5432), "PGUSER": unquote(u.username or ""),
           "PGPASSWORD": unquote(u.password or ""), "PGDATABASE": u.path.lstrip("/"),
           "PGOPTIONS": f"-c search_path={SCHEMA}"}
    if "sslmode" in parse_qs(u.query):
        env["PGSSLMODE"] = parse_qs(u.query)["sslmode"][0]
    return env


def psql(sql):
    p = subprocess.run(["psql", "-X", "-qtA", "-v", "ON_ERROR_STOP=1"], input=sql, text=True, capture_output=True,
                       env={**os.environ, **connection()})
    if p.returncode:
        sys.exit(f"psql: {p.stderr.strip()[:800]}")
    return p.stdout.strip()


def password(key):
    value = read_env(ENV).get(key)
    if not value:
        value = secrets.token_hex(24)
        with open(ENV, "a") as f:
            f.write(f"\n{key}={value}\n")
        os.chmod(ENV, 0o600)
    return value


def q(value):
    return "NULL" if value is None else "'" + str(value).replace("'", "''") + "'"


def communes():
    regions = {norm(r["libelle"]): r["id"] for r in json.loads(psql("SELECT json_agg(r) FROM region r"))}
    rows = []
    out = subprocess.run(["curl", "-sf", GEO_URL], capture_output=True, text=True, check=True).stdout
    for c in json.loads(out):
        region = regions.get(norm(c.get("region", {}).get("nom")))
        if region:
            lon, lat = c["centre"]["coordinates"]
            rows.append(f"({q(c['nom'])}, {q(c['code'])}, {q(c['departement']['nom'])}, {lat}, {lon}, {region})")
    return "INSERT INTO commune (nom, code_insee, departement, latitude, longitude, region_id) VALUES\n" + ",\n".join(rows)


def permissions():
    """permissions.sql, with the users' passwords as psql variables: sent on stdin, never on a command line."""
    variables = ""
    for role in ("administrateur", "partenaire"):
        quoted = password(f"CAS_{role.upper()}_PASSWORD").replace("'", "''")
        variables += f"\\set {role}_password '{quoted}'\n"
    return variables + (HERE / "permissions.sql").read_text()


def main():
    exists = psql(f"SELECT 1 FROM pg_namespace WHERE nspname = '{SCHEMA}'")
    if "--droits" in sys.argv:
        if not exists:
            sys.exit(f"Le schéma {SCHEMA} n'existe pas : restaurer le dump d'abord.")
        psql("BEGIN;\n" + permissions() + "COMMIT;")
        print("utilisateurs et droits appliqués (permissions.sql)")
        return
    if exists:
        sys.exit(f"Le schéma {SCHEMA} existe déjà, rien n'a été modifié.")
    psql("BEGIN;\n" + (HERE / "schema.sql").read_text() + permissions() + "COMMIT;")
    psql(communes())
    print(psql("SELECT count(*) || ' communes, ' || (SELECT count(*) FROM region) || ' régions' FROM commune"))


if __name__ == "__main__":
    main()
