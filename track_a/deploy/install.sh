#!/usr/bin/env bash
set -euo pipefail

if [[ "$(id -u)" != 0 || $# != 1 ]]; then
    echo 'Run as root with the RDS DNS endpoint and the migration password on stdin.' >&2
    exit 2
fi

db_host=$1
if [[ ! "$db_host" =~ ^[a-z0-9.-]+\.rds\.amazonaws\.com$ ]]; then
    echo 'Invalid RDS DNS endpoint.' >&2
    exit 2
fi
IFS= read -r migration_password
if [[ -z "$migration_password" ]]; then
    echo 'The migration password is required.' >&2
    exit 2
fi

repo=$(cd "$(dirname "$0")/../.." && pwd)
dnf install -y python3.12
id -u ossa-track-a >/dev/null 2>&1 || useradd --system --no-create-home --shell /sbin/nologin ossa-track-a
install -d -m 0755 /opt/ossa-track-a /etc/ossa-track-a
cp -r "$repo/track_a" /opt/ossa-track-a/
python3.12 -m venv /opt/ossa-track-a/.venv
python=/opt/ossa-track-a/.venv/bin/python
"$python" -m pip install -r /opt/ossa-track-a/track_a/requirements.txt

ca=/etc/ossa-track-a/us-east-1-bundle.pem
curl --fail --silent --show-error --output "$ca" \
    https://truststore.pki.rds.amazonaws.com/us-east-1/us-east-1-bundle.pem
chmod 0644 "$ca"

umask 077
runtime_password=$(openssl rand -hex 20)
runtime_config=$(mktemp /etc/ossa-track-a/runtime.XXXXXX)
trap 'rm -f "$runtime_config"' EXIT
printf '%s\n' \
    "OSSA_DB_HOST=$db_host" \
    'OSSA_DB_NAME=ossa_track_a' \
    'OSSA_DB_USER=ossa_runtime' \
    "OSSA_DB_PASSWORD=$runtime_password" \
    "OSSA_DB_CA=$ca" \
    'OSSA_PROBE_ENABLED=1' > "$runtime_config"

cd /opt/ossa-track-a
. "$runtime_config"
export OSSA_DB_HOST OSSA_DB_NAME OSSA_DB_USER OSSA_DB_PASSWORD OSSA_DB_CA
OSSA_DB_USER=ossamigrate OSSA_DB_PASSWORD="$migration_password" OSSA_RUNTIME_PASSWORD="$runtime_password" "$python" - <<'PYTHON'
import os
from pathlib import Path

from track_a.db import Database

with Database().cursor(write=True) as cursor:
    cursor.execute(Path("track_a/migrations/001_probe.sql").read_text(encoding="utf-8"))
    password = os.environ["OSSA_RUNTIME_PASSWORD"]
    cursor.execute("CREATE USER IF NOT EXISTS %s@%s IDENTIFIED BY %s REQUIRE SSL", ("ossa_runtime", "%", password))
    cursor.execute("ALTER USER %s@%s IDENTIFIED BY %s REQUIRE SSL", ("ossa_runtime", "%", password))
    cursor.execute("GRANT SELECT, INSERT ON ossa_track_a.connectivity_probe TO 'ossa_runtime'@'%'")
PYTHON

install -m 0600 "$runtime_config" /etc/ossa-track-a/runtime.env
install -m 0644 track_a/deploy/ossa-track-a.service /etc/systemd/system/ossa-track-a.service
systemctl daemon-reload
systemctl enable ossa-track-a
systemctl restart ossa-track-a
