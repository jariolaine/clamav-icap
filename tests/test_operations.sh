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
# Use a bounded wait because file followers may deliver records asynchronously.
wait_log() {
    local i logs
    for ((i=0; i<20; i++)); do
        logs=$(docker logs "$cid" 2>&1)
        if grep -Eq "$1" <<< "$logs"; then return 0; fi
        sleep 1
    done
    echo "Expected log pattern not found: $1" >&2
    return 1
}
# Determine the running container's actual mode, not the caller's shell settings.
read_debug_mode() {
    docker exec "$cid" python3 -c 'import os,sys; sys.path.insert(0, "/opt/clamav-icap/scripts"); from configure import debug_enabled; print(str(debug_enabled(os.environ)).lower())'
}
check_logging() {
    local mode=$1 output logs
    local routine_pattern='^\[ICAP-ACCESS\] \[HEALTHCHECK-CLAIM\] 127\.0\.0\.1 RESPMOD 204 action=passed virus=- check=routine-clean$'
    # Explicitly disable the independent success flag to verify debug's effect.
    output=$(docker exec -e CLAMAV_ICAP_HEALTHCHECK_LOG_SUCCESS=false "$cid" python3 /opt/clamav-icap/scripts/health.py routine)
    if [[ $mode == true ]]; then
        [[ $output == *'[HEALTHCHECK] status=PASS'* ]]
    else
        [[ -z $output ]]
    fi
    # The raw log retains a clean routine record in either mode. Allow the
    # server to finish writing the access record after sending its response.
    local i raw_found=false
    for ((i=0; i<20; i++)); do
        if docker exec "$cid" grep -Eq '^[0-9]{2}/[A-Za-z]{3}/[0-9]{4}:[0-9:]{8} [+-][0-9]{4} 127\.0\.0\.1 RESPMOD 204 action=passed virus=- check=routine-clean$' /var/log/c-icap/access.log; then
            raw_found=true
            break
        fi
        sleep 1
    done
    [[ $raw_found == true ]]
    docker exec "$cid" python3 /opt/clamav-icap/scripts/probe.py
    docker exec "$cid" python3 -c 'import sys; sys.path.insert(0, "/opt/clamav-icap/scripts"); import probe; probe.require_blocked(probe.scan(probe.EICAR, check_kind="routine-clean"), "eicar"); probe.require_clean(probe.scan(probe.CLEAN))'
    wait_log '^\[CLAMD\].*Eicar.*FOUND'
    wait_log '^\[ICAP-ACCESS\] \[HEALTHCHECK-CLAIM\] 127\.0\.0\.1 RESPMOD 200 action=blocked virus=.*Eicar.* check=routine-clean'
    wait_log '^\[SELFTEST\] phase=startup status=PASS'
    wait_log '^\[ICAP-ACCESS\] \[MANUAL-CHECK-CLAIM\] 127\.0\.0\.1 RESPMOD 200 action=blocked virus=.*Eicar.* check=manual-eicar'
    # This later, unmarked access record also serves as a file-follower barrier.
    wait_log '^\[ICAP-ACCESS\] 127\.0\.0\.1 RESPMOD 204 action=passed virus=- check=-$'
    if [[ $mode == true ]]; then
        wait_log "$routine_pattern"
        wait_log '^\[DEBUG\] process=clamd pid=[0-9]+$'
    else
        logs=$(docker logs "$cid" 2>&1)
        if grep -Eq "$routine_pattern|^\[DEBUG\]" <<< "$logs"; then
            echo 'Unexpected routine health access or debug output in normal mode' >&2
            return 1
        fi
    fi
    # Docker's own timestamps are optional; native leading timestamps must not
    # appear in either mode. The raw access file was checked separately above.
    logs=$(docker logs "$cid" 2>&1)
    if grep -Eq '^\[(CLAMD|FRESHCLAM|ICAP|ICAP-SERVER)\] (Mon|Tue|Wed|Thu|Fri|Sat|Sun) [A-Za-z]{3} +[0-9]{1,2} [0-9:]{8} [0-9]{4}( -> |, )|^\[ICAP-ACCESS\]( \[[A-Z-]+\])? [0-9]{2}/[A-Za-z]{3}/[0-9]{4}:' <<< "$logs"; then
        echo 'Unexpected native timestamp prefix in Docker output' >&2
        return 1
    fi
    printf 'Logging checks passed (debug=%s)\n' "$mode"
}
original_debug=$(read_debug_mode)
check_logging "$original_debug"
for name in clamd freshclam; do
    before=$(docker inspect -f '{{.RestartCount}}' "$cid")
    # Use /proc rather than depending on procps being installed.
    docker exec "$cid" bash -ec 'for file in /proc/[0-9]*/comm; do
        [[ $(cat "$file" 2>/dev/null || true) == "$1" ]] || continue
        pid=${file#/proc/}; pid=${pid%/comm}; kill -KILL "$pid"; exit 0
    done; exit 1' _ "$name"
    wait_restart "$cid" "$before"
    wait_log "^\\[SUPERVISOR\\] ERROR: process=$name pid=[0-9]+ exit_status=137"
    wait_healthy "$cid"
    docker exec "$cid" python3 /opt/clamav-icap/scripts/probe.py
done
# Persistence: a marker in the database volume survives container recreation.
docker exec "$cid" touch /var/lib/clamav/.persistence-test
# Graceful shutdown must remain successful with the log forwarding processes.
docker compose stop
[[ $(docker inspect -f '{{.State.ExitCode}}' "$cid") == 0 ]]
# Recreate using the opposite mode to exercise both paths on the real image.
if [[ $original_debug == true ]]; then alternate_debug=false; else alternate_debug=true; fi
CLAMAV_ICAP_DEBUG="$alternate_debug" docker compose up -d --no-build --pull never --force-recreate --wait --wait-timeout 600
cid=$(docker compose ps -q clamav-icap)
[[ $(read_debug_mode) == "$alternate_debug" ]]
docker exec "$cid" test -f /var/lib/clamav/.persistence-test
docker exec "$cid" rm /var/lib/clamav/.persistence-test
check_logging "$alternate_debug"
# Restore the original mode before returning to the caller.
CLAMAV_ICAP_DEBUG="$original_debug" docker compose up -d --no-build --pull never --wait --wait-timeout 600
# A bad setting should terminate before starting any services.
if docker compose run --rm --no-deps -e CLAMAV_ICAP_FRESHCLAM_CHECKS=99 clamav-icap; then
    echo 'Invalid configuration unexpectedly succeeded' >&2; exit 1
fi
echo 'Normal/debug logging, process restart, graceful shutdown, persistence and invalid settings checks passed.'
