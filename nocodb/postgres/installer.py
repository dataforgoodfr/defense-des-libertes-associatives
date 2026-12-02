"""Create the case database in the local compose PostgreSQL: roles, schema.sql, then every commune of the 18 regions
(public API geo.api.gouv.fr).

    python3 nocodb/postgres/installer.py

Stops if the database already exists: it never overwrites data. Passwords come from the env file (see client.py):
CAS_SMA_PASSWORD and CAS_OLA_PASSWORD, generated there on the first run.
"""
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path

from client import ENV, NOCODB, norm, read_env

DB = "cas_libertes"
GEO_URL = "https://geo.api.gouv.fr/communes?fields=nom,code,departement,region,centre&format=json"


def psql(sql, db=DB):
    p = subprocess.run(["docker", "compose", "-f", str(NOCODB / "docker-compose.yaml"), "exec", "-T", "postgres",
                        "psql", "-U", "nocodb", "-d", db, "-qtA", "-v", "ON_ERROR_STOP=1"],
                       input=sql, text=True, capture_output=True)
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


def main():
    if psql(f"SELECT 1 FROM pg_database WHERE datname = '{DB}'", "nocodb"):
        sys.exit(f"La base {DB} existe déjà, rien n'a été modifié.")
    roles = "".join(
        f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{r}') THEN CREATE ROLE {r}; END IF; END $$;\n"
        f"ALTER ROLE {r} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '{password(f'CAS_{r.upper()}_PASSWORD')}';\n"
        for r in ("sma", "ola"))
    psql(roles, "nocodb")
    psql(f"CREATE DATABASE {DB}", "nocodb")
    # NocoDB's own database (accounts, tokens) is out of reach of both roles.
    psql(f"REVOKE ALL ON DATABASE nocodb, postgres, {DB} FROM PUBLIC; GRANT CONNECT ON DATABASE {DB} TO sma, ola", "nocodb")
    psql("BEGIN;\n" + (Path(__file__).parent / "schema.sql").read_text() + "COMMIT;")
    psql(communes())
    print(psql("SELECT count(*) || ' communes, ' || (SELECT count(*) FROM region) || ' régions' FROM commune"))


if __name__ == "__main__":
    main()
