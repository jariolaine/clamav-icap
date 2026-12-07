#!/bin/bash
set -Eeuo pipefail
ROOT=/opt/clamav-icap
pids=()
declare -A process_names=()
log() { printf '[INIT] %s\n' "$*"; }
supervisor_log() { printf '[SUPERVISOR] %s\n' "$*"; }
register() {
  pids+=("$1")
  process_names["$1"]=$2
  if [[ ${debug,,} == true ]]; then
    printf '[DEBUG] process=%s pid=%s\n' "$2" "$1"
  fi
}

# Called indirectly by the EXIT trap.
# shellcheck disable=SC2317,SC2329
cleanup() {
  local rc=$? pid deadline alive
  trap - EXIT
  trap '' TERM INT
  if ((${#pids[@]})); then
    supervisor_log 'Stopping managed processes'
    kill -TERM "${pids[@]}" 2>/dev/null || true
    deadline=$((SECONDS + 30))
    while (( SECONDS < deadline )); do
      alive=0
      for pid in "${pids[@]}"; do
          if kill -0 "$pid" 2>/dev/null; then alive=1; fi
      done
      (( alive )) || break
      sleep 1
    done
    kill -KILL "${pids[@]}" 2>/dev/null || true
    wait || true
  fi
  supervisor_log "Container exiting with status=$rc"
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 0' TERM INT

python3 "$ROOT/scripts/configure.py"
debug=${CLAMAV_ICAP_DEBUG:-false}
if [[ ${debug,,} == true ]]; then
  log 'Debug logging enabled (routine access records and probe success output)'
fi
CLAMAV_ICAP_STARTUP_TIMEOUT=${CLAMAV_ICAP_STARTUP_TIMEOUT:-180}
CLAMAV_ICAP_INITIAL_UPDATE_TIMEOUT=${CLAMAV_ICAP_INITIAL_UPDATE_TIMEOUT:-900}
# Force base 10 after validation (avoid Bash treating leading zeros as octal).
CLAMAV_ICAP_STARTUP_TIMEOUT=$((10#$CLAMAV_ICAP_STARTUP_TIMEOUT))
CLAMAV_ICAP_INITIAL_UPDATE_TIMEOUT=$((10#$CLAMAV_ICAP_INITIAL_UPDATE_TIMEOUT))

# Invalidate the previous self-test result on every container start.
install -d -o root -g root -m 0700 /run/clamav-icap
rm -f /run/clamav-icap/selftest.ok

install -d -o clamav -g clamav -m 0755 /run/clamav /var/lib/clamav /var/log/clamav
install -d -o c-icap -g c-icap -m 0755 /run/c-icap /var/log/c-icap
install -d -o clamav -g clamav -m 0700 /var/tmp/clamav
install -d -o c-icap -g c-icap -m 0700 /var/tmp/c-icap
# Support a reused named volume, including files created by older releases.
chown -R clamav:clamav /var/lib/clamav
rm -f /run/clamav/clamd.ctl /run/c-icap/c-icap.pid /run/c-icap/c-icap.ctl

as_clamav() { exec setpriv --reuid=clamav --regid=clamav --init-groups "$@"; }
as_icap() { exec setpriv --reuid=c-icap --regid=c-icap --init-groups "$@"; }

has_db() {
  [[ -s /var/lib/clamav/$1.cvd || -s /var/lib/clamav/$1.cld ]]
}
if ! has_db main || ! has_db daily || ! has_db bytecode; then
  log 'Initializing missing signature databases (network required)'
  as_clamav python3 "$ROOT/scripts/log_process.py" FRESHCLAM timeout --kill-after=10 "$CLAMAV_ICAP_INITIAL_UPDATE_TIMEOUT" \
    freshclam --stdout --config-file=/etc/clamav/freshclam-init.conf &
  update_pid=$!
  register "$update_pid" initial-update
  if wait "$update_pid"; then
    pids=()
    unset "process_names[$update_pid]"
  else
    rc=$?
    supervisor_log "ERROR: process=initial-update pid=$update_pid exit_status=$rc"
    exit "$rc"
  fi
  for database in main daily bytecode; do
    has_db "$database" || { log "Missing database: $database"; exit 1; }
  done
else
  log 'Existing signature databases found'
fi

touch /var/log/clamav/clamd.log
chown clamav:clamav /var/log/clamav/clamd.log
for file in /var/log/c-icap/{access,server}.log; do
  touch "$file"; chown c-icap:c-icap "$file"
done
# Keep clamd's bounded raw file for file-only messages, but do not mirror
# the same foreground detections twice to Docker.
# Separate, quiet followers preserve ICAP access and server records.
as_icap python3 "$ROOT/scripts/log_process.py" ICAP-ACCESS tail -q -n +1 -F /var/log/c-icap/access.log &
register "$!" icap-access-log
as_icap python3 "$ROOT/scripts/log_process.py" ICAP-SERVER tail -q -n +1 -F /var/log/c-icap/server.log &
register "$!" icap-server-log

log 'Starting clamd in foreground'
as_clamav python3 "$ROOT/scripts/log_process.py" CLAMD clamd --foreground &
register "$!" clamd

wait_ready() {
  local name=$1 deadline=$((SECONDS + CLAMAV_ICAP_STARTUP_TIMEOUT)) pid
  shift
  while (( SECONDS < deadline )); do
    for pid in "${pids[@]}"; do
      if ! kill -0 "$pid" 2>/dev/null; then
        local rc=0
        wait "$pid" || rc=$?
        supervisor_log "ERROR: process=${process_names[$pid]} pid=$pid exit_status=$rc during=$name-readiness"
        return 1
      fi
    done
    if "$@"; then return 0; fi
    sleep 2
  done
  log "ERROR: $name readiness timed out"
  return 1
}
# Socket creation follows signature loading.
# Called indirectly by wait_ready via "$@".
# shellcheck disable=SC2317,SC2329
clamd_ready() {
    [[ -S /run/clamav/clamd.ctl ]] || return 1
    timeout 5 clamdscan --ping=1 >/dev/null 2>&1
}

log 'Waiting for ClamAV to finish loading signatures'
wait_ready clamd clamd_ready
log 'ClamAV is ready'

log 'Starting freshclam in foreground'
as_clamav python3 "$ROOT/scripts/log_process.py" FRESHCLAM freshclam --daemon --foreground --stdout &
register "$!" freshclam
log 'Starting C-ICAP in foreground'
as_icap python3 "$ROOT/scripts/log_process.py" ICAP c-icap -N -D &
register "$!" c-icap
wait_ready ICAP timeout 25 python3 "$ROOT/scripts/health.py" startup

# Periodic full antivirus self-test; supervised alongside the other services.
python3 "$ROOT/scripts/health.py" worker &
register "$!" selftest-worker

# Internal log rotation complements Docker log rotation. A bounded tmpfs also
# limits damage if a process writes faster than the rotation interval.
log 'Starting internal C-ICAP log rotation worker'
as_icap python3 "$ROOT/scripts/log_process.py" LOGROTATE bash -e -c '
  trap "exit 0" TERM INT
  while true; do
    logrotate -s /run/c-icap/logrotate.status /opt/clamav-icap/config/logrotate.conf
    sleep 60 & wait $!
  done
' &
register "$!" logrotate

log 'All services passed startup checks'
supervisor_log 'Monitoring managed processes'
# Any managed process exit, even with status 0, is unexpected in service mode.
# Poll registered children so a process exiting before wait cannot be missed.
# Bash reaps background children and retains their status for wait.
while true; do
  for pid in "${pids[@]}"; do
    if ! kill -0 "$pid" 2>/dev/null; then
      rc=0
      wait "$pid" || rc=$?
      supervisor_log "ERROR: process=${process_names[$pid]} pid=$pid exit_status=$rc"
      supervisor_log 'Unexpected exit; restart follows Docker policy'
      exit 1
    fi
  done
  sleep 1
done
