#!/bin/bash
set -Eeuo pipefail
ROOT=/opt/clamav-icap
pids=()
log() { printf '[init] %s\n' "$*"; }

# Called indirectly by the EXIT trap.
# shellcheck disable=SC2317,SC2329
cleanup() {
  local rc=$? pid deadline alive
  trap - EXIT
  trap '' TERM INT
  if ((${#pids[@]})); then
    log 'Stopping managed processes'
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
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 0' TERM INT

python3 "$ROOT/scripts/configure.py"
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
  as_clamav timeout --kill-after=10 "$CLAMAV_ICAP_INITIAL_UPDATE_TIMEOUT" \
    freshclam --stdout --config-file=/etc/clamav/freshclam-init.conf &
  update_pid=$!
  pids+=("$update_pid")
  wait "$update_pid"
  pids=()
  for database in main daily bytecode; do
    has_db "$database" || { log "Missing database: $database"; exit 1; }
  done
fi

touch /var/log/clamav/clamd.log
chown clamav:clamav /var/log/clamav/clamd.log
for file in /var/log/c-icap/{access,server}.log; do
  touch "$file"; chown c-icap:c-icap "$file"
done
as_clamav tail -n 0 -F /var/log/clamav/clamd.log &
pids+=("$!")
as_icap tail -n 0 -F /var/log/c-icap/{access,server}.log &
pids+=("$!")

log 'Starting clamd in foreground'
as_clamav clamd --foreground &
clamd_pid=$!
pids+=("$clamd_pid")

wait_ready() {
  local name=$1 deadline=$((SECONDS + CLAMAV_ICAP_STARTUP_TIMEOUT)) pid
  shift
  while (( SECONDS < deadline )); do
    for pid in "${pids[@]}"; do
      kill -0 "$pid" 2>/dev/null || { log "A managed process exited during $name readiness"; return 1; }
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
as_clamav freshclam --daemon --foreground --stdout &
pids+=("$!")
log 'Starting C-ICAP in foreground'
as_icap c-icap -N -D &
pids+=("$!")
wait_ready ICAP timeout 25 python3 "$ROOT/scripts/health.py" startup

# Periodic full antivirus self-test; supervised alongside the other services.
python3 "$ROOT/scripts/health.py" worker &
pids+=("$!")

# Internal log rotation complements Docker log rotation. A bounded tmpfs also
# limits damage if a process writes faster than the rotation interval.
as_icap bash -e -c '
  trap "exit 0" TERM INT
  while true; do
    logrotate -s /run/c-icap/logrotate.status /opt/clamav-icap/config/logrotate.conf
    sleep 60 & wait $!
  done
' &
pids+=("$!")

log 'All services passed startup checks; monitoring processes'
# Any managed process exit, even with status 0, is unexpected in service mode.
set +e
wait -n "${pids[@]}"
rc=$?
set -e
log "ERROR: managed process exited (status $rc); restarting container via Docker policy"
exit 1
