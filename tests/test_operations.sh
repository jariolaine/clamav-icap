#!/bin/bash
# Destructive: run only against a disposable test deployment, never production.
set -Eeuo pipefail
cd "$(dirname "$0")/.."
if [[ ${ALLOW_DESTRUCTIVE_TESTS:-} != yes ]]; then
    echo 'Set ALLOW_DESTRUCTIVE_TESTS=yes for a disposable deployment.' >&2
    exit 2
fi
cid=$(docker compose ps -q clamav-icap)
[[ -n "$cid" ]]
wait_healthy() {
    local i state
    for ((i=0; i<180; i++)); do
        state=$(docker inspect -f '{{.State.Health.Status}}' "$1" 2>/dev/null || true)
        [[ $state != healthy ]] || return 0
        sleep 2
    done
    docker compose logs --tail=100 >&2
    return 1
}
wait_restart() {
    local id=$1 before=$2 i count
    for ((i=0; i<60; i++)); do
        count=$(docker inspect -f '{{.RestartCount}}' "$id")
        (( count > before )) && return 0
        sleep 2
    done
    echo 'Expected supervisor-triggered restart did not occur' >&2
    return 1
}
for name in clamd freshclam; do
    before=$(docker inspect -f '{{.RestartCount}}' "$cid")
    # Use /proc rather than depending on procps being installed.
    docker exec "$cid" bash -ec 'for file in /proc/[0-9]*/comm; do
        [[ $(cat "$file" 2>/dev/null || true) == "$1" ]] || continue
        pid=${file#/proc/}; pid=${pid%/comm}; kill -KILL "$pid"; exit 0
    done; exit 1' _ "$name"
    wait_restart "$cid" "$before"
    wait_healthy "$cid"
    docker exec "$cid" python3 /opt/clamav-icap/scripts/probe.py
done
# Persistence: a marker in the database volume survives container recreation.
docker exec "$cid" touch /var/lib/clamav/.persistence-test
docker compose up -d --no-build --pull never --force-recreate --wait --wait-timeout 600
cid=$(docker compose ps -q clamav-icap)
docker exec "$cid" test -f /var/lib/clamav/.persistence-test
docker exec "$cid" rm /var/lib/clamav/.persistence-test
# A bad setting should terminate before starting any services.
if docker compose run --rm --no-deps -e CLAMAV_ICAP_FRESHCLAM_CHECKS=99 clamav-icap; then
    echo 'Invalid configuration unexpectedly succeeded' >&2; exit 1
fi
echo 'Process restart, persistence and invalid settings checks passed.'
