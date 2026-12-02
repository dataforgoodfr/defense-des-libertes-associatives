#!/bin/sh
# Test de restauration sur un NocoDB local jetable : sauvegarde, perte du volume,
# restauration, vérifications. Procédure et résultats : nocodb/SAUVEGARDE.md.
# Usage : sh nocodb/test-restauration.sh (Docker et python3 requis, port 8080 libre).
set -eu

# --- Réglages ---------------------------------------------------------------

REPO=$(cd "$(dirname "$0")/.." && pwd)
export COMPOSE_PROJECT_NAME=test-restauration  # aussi pour installer.py
DC="docker compose --progress quiet -p test-restauration -f $REPO/nocodb/docker-compose.yaml"
URL=http://localhost:8080
EMAIL=admin@restauration.test
PASS='Restauration-test-123!'
MARKER="test-restauration-$(date +%s)"

# --- Outils -----------------------------------------------------------------

fail() { echo "ÉCHEC : $1" >&2; exit 1; }

# api MÉTHODE CHEMIN [JSON] : appel à l'API NocoDB, authentifié par $AUTH_HEADER s'il est défini.
AUTH_HEADER=
api() {
  curl -sf -X "$1" "$URL$2" -H 'Content-Type: application/json' \
    ${AUTH_HEADER:+-H "$AUTH_HEADER"} ${3:+-d "$3"}
}

# field EXPR : lit le JSON de stdin et affiche data<EXPR>, ex. field "['token']".
# Réponse vide (appel refusé) ou champ absent : une ligne d'erreur et un code de sortie 1, sans trace Python.
field() {
  python3 -c "import json,sys
try: data = json.load(sys.stdin); print(data$1)
except (ValueError, LookupError) as e: sys.exit(f'réponse inattendue de l’API : {e!r}')"
}

# find LISTE CLÉ VALEUR : id du premier élément de la liste (JSON sur stdin) dont CLÉ vaut VALEUR.
find_id() {
  python3 -c "import json,sys; print(next(x['id'] for x in json.load(sys.stdin)[sys.argv[1]] if x.get(sys.argv[2]) == sys.argv[3]))" "$1" "$2" "$3"
}
table_id() { api GET "/api/v2/meta/bases/$BASE/$SOURCE/tables" | find_id list table_name "$1"; }
link_id() { api GET "/api/v2/meta/tables/$1" | find_id columns title "$2"; }

psql_db() { $DC exec -T postgres psql -U "$1" -d "$2" -v ON_ERROR_STOP=1 -qtA; }

# count_rows : nombre exact de lignes de chaque table des deux bases, tous schémas confondus.
count_rows() {
  for db in nocodb cas_libertes; do
    echo "SELECT '$db.' || table_schema || '.' || table_name || ' ' ||
      (xpath('/row/n/text()', query_to_xml(format('SELECT count(*) AS n FROM %I.%I', table_schema, table_name), false, true, '')))[1]
    FROM information_schema.tables
    WHERE table_type = 'BASE TABLE' AND table_schema NOT IN ('pg_catalog', 'information_schema')
    ORDER BY 1" | psql_db nocodb $db
  done
}

# dump_schema : tables, triggers et droits de la base des cas.
dump_schema() { $DC exec -T postgres pg_dump -U nocodb -d cas_libertes --schema-only | grep -vE '^.(un)?restrict '; }

# refuse RÔLE SQL MESSAGE BASE : la requête doit échouer, avec ce message.
refuse() {
  if OUT=$(echo "$2" | psql_db "$1" "$4" 2>&1); then fail "accepté pour $1 : $2"; fi
  case "$OUT" in *"$3"*) ;; *) fail "refus inattendu pour $1 : $OUT" ;; esac
}

start_nocodb() {
  $DC up -d nocodb
  for _ in $(seq 1 90); do
    curl -sf "$URL/api/v1/health" >/dev/null && return
    sleep 2
  done
  fail "NocoDB ne répond pas"
}

# --- Étapes -----------------------------------------------------------------

create_instance() {
  echo "== 1. instance neuve"
  $DC down -v 2>/dev/null || true
  $DC build nocodb  # reconstruit l'image : le test suit le Dockerfile et start-clever.sh actuels
  $DC up -d --wait postgres
  start_nocodb

  sleep 20  # au premier démarrage, une tâche de NocoDB remet les connexions externes sur le schéma public

  # compte admin (session), puis jeton d'API utilisé par les scripts et les vérifications
  SESSION=$(api POST /api/v1/auth/user/signup "{\"email\":\"$EMAIL\",\"password\":\"$PASS\"}" | field "['token']")
  AUTH_HEADER="xc-auth: $SESSION"
  TOKEN=$(api POST /api/v1/tokens '{"description":"test-restauration"}' | field "['token']")
  AUTH_HEADER="xc-token: $TOKEN"

  printf 'NOCODB_URL=%s\nNOCODB_TOKEN=%s\n' "$URL" "$TOKEN" > "$WORK/nocodb.env"
  export NOCODB_ENV="$WORK/nocodb.env"
  python3 "$REPO/nocodb/postgres/installer.py" || fail "installer.py en erreur"
  python3 "$REPO/nocodb/postgres/configure_nocodb.py" > "$WORK/configure.txt" 2>&1 || fail "configure_nocodb.py en erreur : $(tail -2 "$WORK/configure.txt")"

  # cas témoin avec une option de liste et un lien vers une table de référence
  BASE=$(api GET /api/v2/meta/bases | find_id list title "Cas SMA")
  SOURCE=$(api GET "/api/v2/meta/bases/$BASE/sources" | find_id list alias cas_libertes)
  CAS=$(table_id cas)
  MOTIFS=$(link_id "$CAS" Motifs)
  CASE_ID=$(api POST "/api/v2/tables/$CAS/records" "{\"Titre\":\"$MARKER\",\"Statut\":\"À valider\"}" | field "['id']")
  RELIGION=$(echo "SELECT id FROM motif WHERE libelle = 'Religion'" | psql_db nocodb cas_libertes)
  api POST "/api/v2/tables/$CAS/links/$MOTIFS/records/$CASE_ID" "[{\"id\":$RELIGION}]" >/dev/null
  echo "cas témoin : $MARKER (Statut À valider, motif Religion)"
}

backup() {
  echo "== 2. sauvegarde"
  $DC stop nocodb  # plus aucune écriture : les comptes et le dump voient la même base
  count_rows > "$WORK/lignes-avant.txt"
  dump_schema > "$WORK/schema-avant.sql"
  for db in nocodb cas_libertes; do
    $DC exec -T postgres pg_dump -U nocodb -d $db --format=custom --no-owner > "$WORK/$db.dump"
    echo "taille du dump $db : $(du -h "$WORK/$db.dump" | cut -f1)"
  done
  # les rôles ne sont dans aucun dump de base
  $DC exec -T postgres pg_dumpall -U nocodb --roles-only | grep -E '^(CREATE|ALTER) ROLE (sma|ola)[ ;]' > "$WORK/roles.sql"
}

destroy() {
  echo "== 3. sinistre : volume détruit"
  $DC down -v
}

restore() {
  echo "== 4. restauration dans un PostgreSQL vide, puis démarrage de NocoDB"
  $DC up -d --wait postgres
  $DC exec -T postgres pg_restore -U nocodb -d nocodb --no-owner --no-privileges --exit-on-error < "$WORK/nocodb.dump"
  psql_db nocodb nocodb < "$WORK/roles.sql"
  echo "CREATE DATABASE cas_libertes" | psql_db nocodb nocodb
  echo "REVOKE ALL ON DATABASE nocodb, postgres, cas_libertes FROM PUBLIC; GRANT CONNECT ON DATABASE cas_libertes TO sma, ola" | psql_db nocodb nocodb
  # sans --no-privileges : les droits de sma et ola font partie de la sauvegarde
  $DC exec -T postgres pg_restore -U nocodb -d cas_libertes --no-owner --exit-on-error < "$WORK/cas_libertes.dump"
  dump_schema > "$WORK/schema-apres.sql"
  count_rows > "$WORK/lignes-apres.txt"  # avant que NocoDB ne démarre et n'écrive
  start_nocodb
}

check() {
  echo "== 5. vérifications"
  diff "$WORK/lignes-avant.txt" "$WORK/lignes-apres.txt" || fail "nombre de lignes différent après restauration"
  echo "mêmes nombres de lignes dans les $(wc -l < "$WORK/lignes-avant.txt" | tr -d ' ') tables : OK"

  # avant la connexion par mot de passe, qui invalide les sessions déjà ouvertes
  ME=$(AUTH_HEADER="xc-auth: $SESSION"; api GET /api/v1/auth/user/me | field "['email']") \
    || fail "session ouverte avant la perte refusée"
  [ "$ME" = "$EMAIL" ] || fail "session ouverte avant la perte refusée"
  echo "session ouverte avant la perte toujours valide : OK"

  api POST /api/v1/auth/user/signin "{\"email\":\"$EMAIL\",\"password\":\"$PASS\"}" >/dev/null \
    || fail "connexion refusée"
  echo "connexion avec l'ancien mot de passe : OK"

  FOUND=$(api GET "/api/v2/tables/$CAS/records?where=(Titre,eq,$MARKER)" | field "['pageInfo']['totalRows']") \
    || fail "recherche du cas témoin refusée"
  [ "$FOUND" = 1 ] || fail "cas témoin absent"
  echo "cas témoin retrouvé avec l'ancien jeton : OK"

  STATUT=$(api GET "/api/v2/tables/$CAS/records/$CASE_ID" | field "['Statut']") || fail "statut du cas témoin illisible"
  MOTIF=$(api GET "/api/v2/tables/$CAS/links/$MOTIFS/records/$CASE_ID" | field "['list'][0]['Libellé']") \
    || fail "motif du cas témoin absent"
  [ "$STATUT/$MOTIF" = "À valider/Religion" ] || fail "cas témoin modifié : Statut=$STATUT, motif=$MOTIF"
  echo "option de liste et lien du cas témoin : OK"

  diff "$WORK/schema-avant.sql" "$WORK/schema-apres.sql" || fail "schéma, triggers ou droits différents après restauration"
  echo "schéma, triggers et droits identiques : OK"

  refuse ola "UPDATE cas SET titre = 'x' WHERE id = $CASE_ID" "appartient au SMA" cas_libertes
  refuse ola "UPDATE commune SET nom = 'x' WHERE id = 1" "permission denied" cas_libertes
  refuse ola "SELECT 1" "permission denied for database" nocodb
  echo "droits de l'OLA toujours appliqués : OK"
}

# --- Déroulé ----------------------------------------------------------------

curl -s -o /dev/null "$URL" && fail "le port 8080 est déjà pris (compose local lancé ?)"
WORK=$(mktemp -d)  # dump et jeton de test, hors du dépôt, effacés à la fin
trap '$DC down -v 2>/dev/null; rm -rf "$WORK"' EXIT

create_instance
backup
destroy
restore
check
echo "== restauration réussie"
