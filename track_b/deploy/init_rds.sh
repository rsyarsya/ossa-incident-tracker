#!/usr/bin/env bash
# Run as root with the RDS migration password on stdin.
set -euo pipefail
umask 077
endpoint=${1:?Usage: init_rds.sh RDS_ENDPOINT INCIDENT_IMAGE}
image=${2:?Incident image reference required}
[[ "$endpoint" =~ ^[a-z0-9.-]+$ ]]
: "${OSSA_B2_MIGRATION_USER:=ossamigrate}"
state_dir=/etc/ossa-track-b
install -d -m 0700 "$state_dir"
runtime_path=$state_dir/runtime.env
exec 9> "$state_dir/init.lock"
flock 9
if [[ -f "$runtime_path" ]]; then
    echo "Runtime credentials already exist at $runtime_path. Verify them before attempting another bootstrap." >&2
    exit 1
fi
IFS= read -r migration_password
[[ -n "$migration_password" ]]

ca_path=$state_dir/rds-ca.pem
staging=$(mktemp -d "$state_dir/.init.XXXXXXXX")
trap 'rm -f -- "$staging/ca.pem" "$staging/migration.env" "$staging/runtime.env"; rmdir -- "$staging"' EXIT
curl --fail --silent --show-error --output "$staging/ca.pem" \
    https://truststore.pki.rds.amazonaws.com/us-east-1/us-east-1-bundle.pem
test -s "$staging/ca.pem"
openssl x509 -in "$staging/ca.pem" -noout
chmod 0644 "$staging/ca.pem"
mv -- "$staging/ca.pem" "$ca_path"

migration_env=$staging/migration.env
{
    printf 'OSSA_DB_HOST=%s\n' "$endpoint"
    printf 'OSSA_DB_NAME=ossa_track_b\n'
    printf 'OSSA_DB_USER=%s\n' "$OSSA_B2_MIGRATION_USER"
    printf 'OSSA_DB_PASSWORD=%s\n' "$migration_password"
    printf 'OSSA_DB_CA=/run/rds-ca.pem\n'
} > "$migration_env"

docker run --rm --pull=never --env-file "$migration_env" \
    --mount "type=bind,source=$ca_path,target=/run/rds-ca.pem,readonly" "$image" python -m track_b.seed

runtime_password=$(openssl rand -hex 18)
MYSQL_PWD="$migration_password" mysql --host="$endpoint" --user="$OSSA_B2_MIGRATION_USER" \
    --ssl-ca="$ca_path" --ssl-verify-server-cert <<SQL
CREATE USER IF NOT EXISTS 'ossa_track_b_api'@'%' IDENTIFIED BY '${runtime_password}' REQUIRE SSL;
ALTER USER 'ossa_track_b_api'@'%' IDENTIFIED BY '${runtime_password}' REQUIRE SSL;
GRANT SELECT, INSERT, UPDATE, DELETE ON ossa_track_b.incidents TO 'ossa_track_b_api'@'%';
SQL
{
    printf 'OSSA_DB_HOST=%s\n' "$endpoint"
    printf 'OSSA_DB_NAME=ossa_track_b\n'
    printf 'OSSA_DB_USER=ossa_track_b_api\n'
    printf 'OSSA_DB_PASSWORD=%s\n' "$runtime_password"
    printf 'OSSA_DB_CA=/run/rds-ca.pem\n'
} > "$staging/runtime.env"
mv -- "$staging/runtime.env" "$runtime_path"
