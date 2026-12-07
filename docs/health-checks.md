# Health checks and self-tests

[Back to README](../README.md)

## Startup and signature database

The first run downloads main, daily and bytecode signatures to the named
`clamav-db` volume. The image build does not explicitly download signatures.
On subsequent starts, clamd loads the cached database and freshclam sends reload
notifications after updates. Health checks verify the loaded daily database age,
not file modification times. An unhealthy scanner can still be listening; block
uploads at the caller until health is restored.

## Check schedule and behavior

- Startup performs a full clean/EICAR test before declaring readiness. Cached
  signatures may be refreshed by freshclam during startup; routine health still
  requires fresh loaded signatures.
- Docker runs a clean-only ICAP scan, clamd PING, signature freshness check and
  recent successful full-test check every 60 seconds by default. Successful
  health probe output is silent unless `CLAMAV_ICAP_HEALTHCHECK_LOG_SUCCESS=true`
  or `CLAMAV_ICAP_DEBUG=true`.
  Docker captures `[HEALTHCHECK]` results in `.State.Health.Log`, not the
  normal container stream. Failures are printed there regardless of this setting.
- A supervised worker performs a full EICAR test every hour by default, starting
  one interval after the startup test. A failed test invalidates the success
  record and retries after 60 seconds; Docker health fails until a new full test
  succeeds (subject to the configured Docker retry threshold). An overdue or
  missing test also fails health. State is root-owned, container-local and reset
  on startup; no old success can carry over to a restart.
- Full tests are labelled `[SELFTEST]` and use distinct `healthcheck.local` URLs.
  The ICAP access log records `check=...` alongside client IP and raw verdict.
  The check header is caller-controlled and is not authentication: never suppress
  an incident solely on that marker, source IP or EICAR signature name. ClamAV
  and C-ICAP raw detection logs are intentionally preserved, including external
  EICAR detections. Engine-level clean-scan logging is disabled by default.
  Docker output omits only exact successful IPv4 loopback routine access records
  in normal mode; the bounded raw access log retains them. Debug mode shows
  these entries as `[HEALTHCHECK-CLAIM]`. Startup/scheduled entries remain
  visible as `[SELFTEST-CLAIM]`. These labels cannot establish that the request
  was an internal probe or that the entire health check succeeded. Failures
  of the health command remain available in Docker health history regardless
  of logging mode. See [logging and retention](logging.md).
- The manual diagnostic below sends EICAR on demand. To run a routine
  clean-only check without generating a test detection, use
  `docker compose exec clamav-icap python3 /opt/clamav-icap/scripts/health.py routine`.

Docker health status is not itself an upload access control or an automatic
restart trigger. Retain the ORDS/APEX fail-closed deployment requirements in
the [deployment guide](deployment.md).

## Manual diagnostics

```bash
docker compose exec clamav-icap python3 /opt/clamav-icap/scripts/probe.py
docker compose exec clamav-icap clamdscan --ping=1
docker compose exec clamav-icap c-icap-client -i 127.0.0.1 -p 1344 -s AVSCAN
```

The functional probe uses a normal payload and the harmless EICAR test string
through the real ICAP endpoint. It demands a clean 204 only after the complete
object has been received and a positive EICAR-specific `X-Infection-Found`
header for the infected test. It sends `RESPMOD /AVSCAN?action=SCAN` with a
four-byte preview and correct encapsulated header offsets, like ORDS. `OPTIONS`
alone cannot prove malware scanning works.

## Troubleshooting

If the container stays unhealthy, inspect the last health-check results and service logs:

```bash
docker compose ps
docker inspect --format='{{json .State.Health}}' "$(docker compose ps -q clamav-icap)"
docker compose logs --tail=150 clamav-icap
```

- During initialization, allow time for signature download and loading. Do not delete the database volume to fix startup delays.
- For stale signatures, inspect freshclam logs, connectivity and CDN rate limiting.
- For a failed or overdue self-test, inspect the `[SELFTEST]` messages and raw scan verdicts. The worker retries failed tests after 60 seconds.
- For connection or configuration errors, inspect C-ICAP startup logs and verify the installed package versions.
- Keep uploads blocked or quarantined until the scanner and the actual ORDS upload path have been verified. Do not disable health checks to make the status green.

A successful manual `probe.py` diagnostic does not update the scheduled self-test state; the supervised worker records its own success.
