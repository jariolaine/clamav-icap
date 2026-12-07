# Configuration reference

[Back to README](../README.md)

Copy `env.example` to `.env`. All public Compose interpolation variables are
namespaced with `CLAMAV_ICAP_` to avoid collisions in larger projects. Runtime
variables have the same names in `.env`, Compose and the container. Use the same
names with `docker run -e`; for a custom base image, use the
`CLAMAV_ICAP_BASE_IMAGE` build argument. The image, memory, CPU, tmpfs and health-check interval settings are consumed
by Compose, not by the container scripts. The base image setting applies only
to source builds with `docker-compose.build.yml`.
Changes take effect after recreation (pull a new published image or rebuild a
local image when changing its base).
Configuration templates are under `config/`; the renderer rejects invalid numeric/size/boolean settings and
replaces managed C-ICAP directives instead of appending duplicates. Size
suffixes `K`/`M` use powers of 1024, or specify an integer byte count.

| Variable | Default | Description |
|---|---|---|
| `CLAMAV_ICAP_IMAGE` | ghcr.io/jariolaine/clamav-icap:latest | Published image tag or digest (ignored by the source-build override). |
| `CLAMAV_ICAP_FRESHCLAM_CHECKS` | 24 | Update checks/day (1–24). |
| `CLAMAV_ICAP_MAX_FILE_SIZE` | 100M | File scan / stream limit (1–1024 MiB). |
| `CLAMAV_ICAP_MAX_SCAN_SIZE` | 200M | Expanded scan limit (1–2047 MiB, >= file limit). |
| `CLAMAV_ICAP_MAX_THREADS` | 8 | clamd threads (1–16). |
| `CLAMAV_ICAP_MAX_QUEUE` | 32 | Queue (2–128, >= 2 × threads). |
| `CLAMAV_ICAP_MAX_RECURSION` | 17 | Archive recursion limit (1–64). |
| `CLAMAV_ICAP_MAX_FILES` | 10000 | Files processed per scan (1–100000). |
| `CLAMAV_ICAP_MAX_SCAN_TIME` | 120000 | Milliseconds (1000–150000). |
| `CLAMAV_ICAP_LOG_CLEAN` | true | Include clean scans in clamd file log. |
| `CLAMAV_ICAP_STARTUP_TIMEOUT` | 180 | Readiness timeout per service, seconds (10–900). |
| `CLAMAV_ICAP_INITIAL_UPDATE_TIMEOUT` | 900 | Initial download timeout, seconds (30–1800). |
| `CLAMAV_ICAP_SIGNATURE_MAX_AGE_HOURS` | 48 | Maximum loaded daily database age (1–168). |
| `CLAMAV_ICAP_HEALTHCHECK_INTERVAL` | 60s | Docker Compose routine health interval. |
| `CLAMAV_ICAP_HEALTHCHECK_LOG_SUCCESS` | false | Print successful routine probe results (Docker captures probe output). |
| `CLAMAV_ICAP_SELFTEST_INTERVAL_SECONDS` | 3600 | Full test interval, seconds (60–86400). |
| `CLAMAV_ICAP_SELFTEST_MAX_AGE_SECONDS` | 3900 | Maximum successful test age, seconds (120–90000; at least interval + 60). |
| `CLAMAV_ICAP_MEMORY_LIMIT` | 6g | Docker memory limit. |
| `CLAMAV_ICAP_CPU_LIMIT` | 2.0 | Docker CPU limit. |
| `CLAMAV_ICAP_TMPFS_SIZE` | 1g | Bounded scan temporary storage. |
| `CLAMAV_ICAP_BASE_IMAGE` | ubuntu:26.04 | Base tag or verified digest for release builds. |

## Runtime and resources

ClamAV listens on a Unix socket only; native TCP access is not required for ORDS.
Use `clamdscan --ping=1` inside the container for diagnostics.
ClamAV and C-ICAP run under their service accounts; the root entrypoint needs
CHOWN, SETUID, SETGID, DAC_OVERRIDE, FOWNER and KILL for setup, privilege drop
and supervising different users. All other capabilities are dropped. No
privileged container or Docker socket is required.

The default C-ICAP worker pool is 1–2 processes with 8 threads each. All service
processes run in the foreground and are supervised; unexpected process exit
causes a container failure and restart. Graceful shutdown signals the children
and allows up to 30 seconds before a forced stop. The init shim reaps orphans.
Temporary scan storage counts against container memory. Size it for actual
concurrency, archive expansion and signature reload peaks, and benchmark your
configuration; disk exhaustion must result in rejection by the caller.

## Logging and retention

Logs stream to `docker compose logs`; Docker JSON logs rotate at 10 MiB × 5.
ClamAV rotates its own file log at 5 MiB and C-ICAP uses periodic logrotate
(copytruncate, which can lose a small number of records during rotation). Logs
are on a bounded 64 MiB tmpfs. Scan filenames/metadata can be sensitive; restrict
log access. Export to an external logging system if retention is required.
