#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
source /etc/ossa-track-b/runtime.env

result=$(mktemp)
trap 'rm -f "$result"' EXIT
status=$(curl --silent --show-error --max-time 10 --output "$result" \
    --write-out '%{http_code}' http://127.0.0.1:8011/incidents)
echo "GET /incidents -> HTTP $status"
[[ "$status" = 200 ]]
http_ids=$(python3 -c 'import json, sys; print(*sorted(row["id"] for row in json.load(open(sys.argv[1]))["items"]), sep="\n")' "$result")
sql_result=$(MYSQL_PWD="$OSSA_DB_PASSWORD" mysql --host="$OSSA_DB_HOST" \
    --user="$OSSA_DB_USER" --database="$OSSA_DB_NAME" \
    --ssl-ca=/etc/ossa-track-b/rds-ca.pem --ssl-verify-server-cert \
    --batch --skip-column-names \
    --execute="SELECT id FROM incidents ORDER BY id; SHOW SESSION STATUS LIKE 'Ssl_cipher';")
db_ids=$(printf '%s\n' "$sql_result" | sed '$d')
cipher=$(printf '%s\n' "$sql_result" | tail -n 1 | cut -f 2)
sample_ids=$(cd "$root/samples" && printf '%s\n' *.json | sed 's/\.json$//')
printf 'HTTP IDs\n%s\nMySQL IDs\n%s\nTLS cipher %s\n' "$http_ids" "$db_ids" "$cipher"
[[ -n "$cipher" && "$cipher" != "Ssl_cipher" && "$http_ids" = "$db_ids" && "$db_ids" = "$sample_ids" ]]
docker inspect ossa-track-b-api --format 'Container reference {{.Config.Image}} | image ID {{.Image}}'
echo "PASS: API reads both sample IDs from the private MySQL database"
