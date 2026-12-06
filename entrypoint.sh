#!/bin/bash
set -e

CHECKS="${FRESHCLAM_CHECKS:-24}"
MAX_SCAN_SIZE="${CLAMAV_MAX_SCAN_SIZE:-200M}"
MAX_FILE_SIZE="${CLAMAV_MAX_FILE_SIZE:-100M}"

# Apply ClamAV size limits
sed -i "s|^#\?MaxScanSize .*|MaxScanSize ${MAX_SCAN_SIZE}|" \
  /etc/clamav/clamd.conf
grep -q '^MaxScanSize ' /etc/clamav/clamd.conf || \
  echo "MaxScanSize ${MAX_SCAN_SIZE}" \
  >> /etc/clamav/clamd.conf

sed -i "s|^#\?MaxFileSize .*|MaxFileSize ${MAX_FILE_SIZE}|" \
  /etc/clamav/clamd.conf
grep -q '^MaxFileSize ' /etc/clamav/clamd.conf || \
  echo "MaxFileSize ${MAX_FILE_SIZE}" \
  >> /etc/clamav/clamd.conf

# Keep C-ICAP MaxObjectSize in sync with MaxFileSize
sed -i "s|^#\?virus_scan.MaxObjectSize .*|virus_scan.MaxObjectSize ${MAX_FILE_SIZE}|" \
  /etc/c-icap/virus_scan.conf
grep -q '^virus_scan.MaxObjectSize ' /etc/c-icap/virus_scan.conf || \
  echo "virus_scan.MaxObjectSize ${MAX_FILE_SIZE}" \
  >> /etc/c-icap/virus_scan.conf

# Ensure volume and runtime directory permissions are correct
chown -R clamav:clamav /var/lib/clamav /var/run/clamav /var/log/clamav
chmod 755 /var/run/clamav

# Download initial virus definitions if the volume is empty (without notifying clamd yet)
if [ ! -f /var/lib/clamav/main.cvd ] && [ ! -f /var/lib/clamav/main.cld ]; then
  echo "[Init] No virus definitions found. Running initial freshclam update..."
  grep -v '^NotifyClamd' /etc/clamav/freshclam.conf > /tmp/freshclam-init.conf
  freshclam --stdout --config-file=/tmp/freshclam-init.conf
  rm -f /tmp/freshclam-init.conf
fi

# Start ClamAV daemon
echo "[Init] Starting clamd..."
clamd

# Wait for ClamAV socket before starting freshclam daemon and C-ICAP
echo "[Init] Waiting for clamd socket..."
for i in $(seq 1 60); do
  if [ -S /var/run/clamav/clamd.ctl ]; then
    break
  fi
  sleep 2
done

# Start freshclam in daemon mode now that clamd is listening for RELOAD notifications
echo "[Init] Starting freshclam daemon (checks=${CHECKS}/day)..."
freshclam -d --checks="$CHECKS"

# Ensure log files exist with correct ownership and stream them to docker logs
touch /var/log/clamav/clamav.log /var/log/c-icap/access.log
chown clamav:clamav /var/log/clamav/clamav.log
chown c-icap:c-icap /var/log/c-icap/access.log
tail -F /var/log/clamav/clamav.log /var/log/c-icap/access.log &

# Start C-ICAP in the foreground
echo "[Init] Starting c-icap..."
exec c-icap -N -D
