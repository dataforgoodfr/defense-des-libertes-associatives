#!/bin/sh
# Test de restauration sur un NocoDB local jetable : sauvegarde, perte du volume,
# restauration, vérifications. Procédure et résultats : nocodb/SAUVEGARDE.md.
# Usage : sh nocodb/test-restauration.sh (Docker et python3 requis, port 8080 libre).
set -eu

# --- Réglages ---------------------------------------------------------------

REPO=$(cd "$(dirname "$0")/.." && pwd)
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

# table_id TITRE / link_id ID_TABLE TITRE : identifiants NocoDB d'une table et d'un champ lien.
table_id() {
  api GET "/api/v2/meta/bases/$BASE/tables" \
    | python3 -c "import json,sys; print(next(t['id'] for t in json.load(sys.stdin)['list'] if t['title'] == sys.argv[1]))" "$1"
}
link_id() {
  api GET "/api/v2/meta/tables/$1" \
    | python3 -c "import json,sys; print(next(c['id'] for c in json.load(sys.stdin)['columns'] if c['title'] == sys.argv[1]))" "$2"
}

# count_rows : nombre exact de lignes de chaque table, tous schémas confondus (tables NocoDB et données).
count_rows() {
  $DC exec -T postgres psql -U nocodb -d nocodb -tA -c "
    SELECT table_schema || '.' || table_name || ' ' ||
      (xpath('/row/n/text()', query_to_xml(format('SELECT count(*) AS n FROM %I.%I', table_schema, table_name), false, true, '')))[1]
    FROM information_schema.tables
    WHERE table_type = 'BASE TABLE' AND table_schema NOT IN ('pg_catalog', 'information_schema')
    ORDER BY 1"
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

  # compte admin (session), base, puis jeton d'API utilisé par apply.py et les vérifications
  SESSION=$(api POST /api/v1/auth/user/signup "{\"email\":\"$EMAIL\",\"password\":\"$PASS\"}" | field "['token']")
  AUTH_HEADER="xc-auth: $SESSION"
  BASE=$(api POST /api/v2/meta/bases '{"title":"test-restauration"}' | field "['id']")
  TOKEN=$(api POST /api/v1/tokens '{"description":"test-restauration"}' | field "['token']")
  AUTH_HEADER="xc-token: $TOKEN"

  printf 'NOCODB_URL=%s\nNOCODB_TOKEN=%s\nNOCODB_BASE_ID=%s\n' "$URL" "$TOKEN" "$BASE" > "$WORK/nocodb.env"
  export NOCODB_ENV="$WORK/nocodb.env"
  python3 "$REPO/nocodb/schema/apply.py" > "$WORK/apply.txt" || fail "apply.py en erreur : $(tail -2 "$WORK/apply.txt")"
  tail -1 "$WORK/apply.txt"

  # cas témoin avec une option de liste et un lien vers une table de référence
  CAS=$(table_id cas)
  MOTIFS=$(link_id "$CAS" Motifs)
  CASE_ID=$(api POST "/api/v2/tables/$CAS/records" "{\"Titre\":\"$MARKER\",\"Statut\":\"À valider\"}" | field "['Id']")
  RELIGION=$(api GET "/api/v2/tables/$(table_id motif)/records?where=(libelle,eq,Religion)" | field "['list'][0]['Id']")
  api POST "/api/v2/tables/$CAS/links/$MOTIFS/records/$CASE_ID" "[{\"Id\":$RELIGION}]" >/dev/null
  echo "cas témoin : $MARKER (Statut À valider, motif Religion)"
}

backup() {
  echo "== 2. sauvegarde"
  $DC stop nocodb  # plus aucune écriture : les comptes et le dump voient la même base
  count_rows > "$WORK/lignes-avant.txt"
  $DC exec -T postgres pg_dump -U nocodb -d nocodb --format=custom --no-owner > "$WORK/nocodb.dump"
  echo "taille du dump : $(du -h "$WORK/nocodb.dump" | cut -f1)"
}

destroy() {
  echo "== 3. sinistre : volume détruit"
  $DC down -v
}

restore() {
  echo "== 4. restauration dans un PostgreSQL vide, puis démarrage de NocoDB"
  $DC up -d --wait postgres
  $DC exec -T postgres pg_restore -U nocodb -d nocodb --no-owner --no-privileges --exit-on-error < "$WORK/nocodb.dump"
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
  MOTIF=$(api GET "/api/v2/tables/$CAS/links/$MOTIFS/records/$CASE_ID" | field "['list'][0]['libelle']") \
    || fail "motif du cas témoin absent"
  [ "$STATUT/$MOTIF" = "À valider/Religion" ] || fail "cas témoin modifié : Statut=$STATUT, motif=$MOTIF"
  echo "option de liste et lien du cas témoin : OK"

  python3 "$REPO/nocodb/schema/apply.py" --dry-run > "$WORK/dry-run.txt" || fail "apply.py --dry-run en erreur : $(tail -2 "$WORK/dry-run.txt")"
  grep -q '^0 change(s) planned' "$WORK/dry-run.txt" || fail "le schéma restauré diffère : $(tail -1 "$WORK/dry-run.txt")"
  echo "schéma identique (apply.py --dry-run : 0 changement) : OK"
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
