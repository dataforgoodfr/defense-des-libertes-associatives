"""Create the Administrateur and Partenaire projects in NocoDB and make them usable: titles, display values, hidden tables.

    python3 nocodb/postgres/configure_nocodb.py

Run after installer.py, with an admin token and the same POSTGRESQL_ADDON_URI. Each project connects to schema "cas" of
that database as its role. NOCODB_DB_HOST (host:port) replaces the URI's host where NocoDB reaches PostgreSQL by
another name: postgres:5432 in the local compose. Rerunnable: what already matches is left alone.
"""
import sys
import time

from client import ENV, Client, read_env
from installer import SCHEMA, connection

PROJECTS = {"administrateur": "Administrateur", "partenaire": "Partenaire"}
TABLE_TITLES = {
    "cas": "Cas", "cas_auteur": "Auteurs", "cas_organisation": "Recensements", "source": "Sources",
    "structure": "Structures", "commune": "Communes", "region": "Régions", "type_entrave": "Types d'entrave",
    "motif": "Motifs", "consequence": "Conséquences", "secteur": "Secteurs", "type_cible": "Types de cible",
    "type_auteur": "Types d'auteur", "echelon": "Échelons", "organisation": "Organisations",
    "orientation_politique": "Orientations politiques",
}
# Same titles as the previous version (nocodb/schema/schema_v1.py, removed): the API uses them as JSON keys.
# A (table, column) key wins over a column key.
FIELD_TITLES = {
    ("source", "titre"): "titre", "titre": "Titre", "description": "Description", "annee": "Année", "mois": "Mois", "jour": "Jour",
    "statut": "Statut", "mediatise": "Médiatisé", "detail_auteur": "Détail de l'auteur",
    "role": "Rôle", "date_recensement": "Date de recensement", "url": "url", "media": "Média",
    "date_publication": "Date de publication", "type": "type", "nom": "Nom", "est_association": "est_association",
    "code_insee": "Code INSEE", "departement": "Département", "latitude": "latitude", "longitude": "longitude",
    "libelle": "libelle", "famille": "famille",
}
LINK_TITLES = {
    ("cas", "cas_auteur"): "Auteurs", ("cas", "cas_organisation"): "Recensé par", ("cas", "commune"): "Commune",
    ("cas", "orientation_politique"): "Couleur de la mairie", ("cas", "region"): "Région", ("cas", "motif"): "Motifs",
    ("cas", "consequence"): "Conséquences", ("cas", "secteur"): "Secteurs", ("cas", "source"): "Sources",
    ("cas", "structure"): "Structures", ("cas", "type_cible"): "Cibles", ("cas", "type_entrave"): "Types d'entrave",
    ("cas_auteur", "cas"): "Cas", ("cas_auteur", "type_auteur"): "Type d'auteur", ("cas_auteur", "echelon"): "Échelon",
    ("cas_auteur", "orientation_politique"): "Orientation politique", ("cas_organisation", "cas"): "Cas",
    ("cas_organisation", "organisation"): "Organisation", ("source", "cas"): "Cas", ("structure", "cas"): "Cas",
    ("structure", "commune"): "Commune", ("commune", "region"): "Région",
}
TABLES = 16  # tables NocoDB shows; the 7 link tables are hidden


def project(c, role, secrets):
    title = PROJECTS[role]
    base = next((b for b in c.get("/api/v2/meta/bases")["list"] if b["title"] == title), None)
    if base is None:
        base = c.write("POST", "/api/v2/meta/bases", {"title": title}, f"create project {title}")
    path = f"/api/v2/meta/bases/{base['id']}"
    sources = c.get(f"{path}/sources")["list"]
    source = next((s for s in sources if s.get("alias") == SCHEMA), None)
    if source is None:
        db = connection()
        host, port = (secrets.get("NOCODB_DB_HOST") or f"{db['PGHOST']}:{db['PGPORT']}").rsplit(":", 1)
        c.write("POST", f"{path}/sources", {
            "alias": SCHEMA, "type": "pg", "is_schema_readonly": True,
            # camelize: the key is "Id", as in the previous version; NocoDB refuses to rename it later.
            "inflection_column": "camelize", "inflection_table": "none",
            "config": {"client": "pg", "searchPath": [SCHEMA], "connection": {
                "host": host, "port": port, "user": role, "database": db["PGDATABASE"],
                "password": secrets[f"CAS_{role.upper()}_PASSWORD"]}}}, f"{title}: connect as {role}")
    for _ in range(60):
        source = next((s for s in c.get(f"{path}/sources")["list"] if s.get("alias") == SCHEMA), None)
        if source:
            tables = c.get(f"{path}/{source['id']}/tables")["list"]
            if len(tables) >= TABLES:
                time.sleep(3)  # links are created after the tables
                return base["id"], {t["table_name"]: t for t in c.get(f"{path}/{source['id']}/tables")["list"]}
        time.sleep(2)
    # Seen once: the tables were all in NocoDB's metadata, but its cache listed 14 until a restart.
    sys.exit(f"{title}: NocoDB ne liste pas toutes les tables. Redémarrer NocoDB, puis relancer ce script.")


def rename(c, name, tables):
    """French titles. Fields are matched on their physical column, or on the linked table for links."""
    by_id = {t["id"]: n for n, t in tables.items()}
    for table, t in tables.items():
        if t["title"] != TABLE_TITLES[table]:
            c.write("PATCH", f"/api/v2/meta/tables/{t['id']}", {"title": TABLE_TITLES[table], "table_name": table},
                    f"{name}: table {table} -> {TABLE_TITLES[table]}")
        for col in c.columns(t["id"]):
            target = by_id.get((col.get("colOptions") or {}).get("fk_related_model_id"))
            key = (table, target) if target else col["column_name"]
            title = LINK_TITLES.get(key) if target else FIELD_TITLES.get((table, key), FIELD_TITLES.get(key))
            if title and col["title"] != title:
                c.write("PATCH", f"/api/v2/meta/columns/{col['id']}", {**col, "title": title},
                        f"{name}: {table}.{col['title']} -> {title}")
            if (table, col["column_name"]) == ("cas_organisation", "libelle") and not col.get("pv"):
                c.write("POST", f"/api/v2/meta/columns/{col['id']}/primary", {}, f"{name}: {table} shows its libelle")


def main():
    c = Client()
    secrets = read_env(ENV)
    for role, name in PROJECTS.items():
        base_id, tables = project(c, role, secrets)
        # NocoDB refuses new titles while schema edit is off. PostgreSQL still denies ALTER to both roles.
        source = f"/api/v2/meta/bases/{base_id}/sources/{next(iter(tables.values()))['source_id']}"
        c._call("PATCH", source, {"is_schema_readonly": False})
        try:
            rename(c, name, tables)
        finally:
            c._call("PATCH", source, {"is_schema_readonly": True})


if __name__ == "__main__":
    main()
