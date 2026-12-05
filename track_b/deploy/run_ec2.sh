#!/usr/bin/env bash
# Deploy a previously pulled digest or a local image built in the lab for validation.
set -euo pipefail
image=${1:?Usage: run_ec2.sh INCIDENT_IMAGE [REPORTING_NETWORK]}
name=ossa-track-b-api
network_args=()
if [[ -n "${2:-}" ]]; then
    docker network inspect "$2" >/dev/null
    network_args=(--network "$2" --network-alias api)
fi
docker image inspect "$image" >/dev/null
test -r /etc/ossa-track-b/runtime.env
test -r /etc/ossa-track-b/rds-ca.pem
if docker container inspect "$name" >/dev/null 2>&1; then
    docker rm -f "$name" >/dev/null
fi
docker run -d --name "$name" --restart unless-stopped --pull=never \
    "${network_args[@]}" \
    --env-file /etc/ossa-track-b/runtime.env \
    --mount type=bind,source=/etc/ossa-track-b/rds-ca.pem,target=/run/rds-ca.pem,readonly \
    --publish 127.0.0.1:8011:8000 "$image"
for attempt in $(seq 1 30); do
    if curl --fail --silent --max-time 3 http://127.0.0.1:8011/incidents >/dev/null; then
        exit 0
    fi
    sleep 2
done
echo "Container did not return HTTP 200 on /incidents" >&2
exit 1
