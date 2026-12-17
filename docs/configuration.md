# Configuration reference

[Back to README](../README.md)

Copy `env.example` to `.env`. All public Compose interpolation variables are
namespaced with `CLAMAV_ICAP_` to avoid collisions in larger projects. Runtime
variables have the same names in `.env`, Compose and the container. Use the same
names with `docker run -e`; for a custom base image, use the
`CLAMAV_ICAP_BASE_IMAGE` build argument. Image selection, resource limits,
health-check interval, host bindings, restart policy, stop grace period and
Docker logging settings are consumed by Compose, not by container scripts.
The base image setting applies only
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
| `CLAMAV_ICAP_DEBUG` | false | Show successful routine loopback ICAP access records, managed process PIDs and successful probe results in Docker health history. Does not enable native daemon verbosity. |
| `CLAMAV_ICAP_LOG_CLEAN` | false | Also include clean scans in clamd foreground and file logs. |
| `CLAMAV_ICAP_STARTUP_TIMEOUT` | 180 | Readiness timeout per service, seconds (10–900). |
| `CLAMAV_ICAP_INITIAL_UPDATE_TIMEOUT` | 900 | Initial download timeout, seconds (30–1800). |
| `CLAMAV_ICAP_SIGNATURE_MAX_AGE_HOURS` | 48 | Maximum loaded daily database age (1–168). |
| `CLAMAV_ICAP_HEALTHCHECK_INTERVAL` | 60s | Docker Compose routine health interval. |
| `CLAMAV_ICAP_HEALTHCHECK_LOG_SUCCESS` | false | Print successful routine probe results (Docker captures probe output). Debug mode also enables this output. |
| `CLAMAV_ICAP_SELFTEST_INTERVAL_SECONDS` | 3600 | Full test interval, seconds (60–86400). |
| `CLAMAV_ICAP_SELFTEST_MAX_AGE_SECONDS` | 3900 | Maximum successful test age, seconds (120–90000; at least interval + 60). |
| `CLAMAV_ICAP_MEMORY_LIMIT` | 6g | Docker memory limit. |
| `CLAMAV_ICAP_CPU_LIMIT` | 2.0 | Docker CPU limit. |
| `CLAMAV_ICAP_TMPFS_SIZE` | 1g | Bounded scan temporary storage. |
| `CLAMAV_ICAP_LOG_TMPFS_SIZE` | 64m | Bounded in-container `/var/log` tmpfs. |
| `CLAMAV_ICAP_RESTART_POLICY` | unless-stopped | Docker restart policy; prefer `unless-stopped` for supervised services. |
| `CLAMAV_ICAP_STOP_GRACE_PERIOD` | 60s | Docker shutdown grace period; keep at least 45s, preferably 60s. |
| `CLAMAV_ICAP_PIDS_LIMIT` | 256 | Container process and thread limit; tune with workload testing. |
| `CLAMAV_ICAP_LOG_MAX_SIZE` | 10m | Positive Docker JSON log rotation size (`k`, `m`, `g`). |
| `CLAMAV_ICAP_LOG_MAX_FILES` | 5 | Positive number of retained Docker JSON log files. |
| `CLAMAV_ICAP_BIND_ADDRESS` | 127.0.0.1 | Host IP; used only by the publishing override. |
| `CLAMAV_ICAP_BIND_PORT` | 1344 | Host TCP port (1–65535; use a fixed port). Used only by the publishing override. |
| `CLAMAV_ICAP_BASE_IMAGE` | ubuntu:26.04 | Base tag or verified digest for release builds. |

The standalone `env.example` also sets the standard Compose control variable
`COMPOSE_PATH_SEPARATOR=:` and includes commented `COMPOSE_FILE` examples.
These are not passed into the scanner container. Use relative file paths or
explicit `-f` options, especially with Windows drive-letter paths.

## Precedence and value formats

No application setting is mandatory for a default local deployment; the
defaults are not a guarantee of production suitability. Compose interpolates
the selected environment file (normally `.env`, or explicit `--env-file`)
and shell environment. Exported shell variables take precedence over values
from the environment file; the selected Compose files can also override
settings (for example the build override forces `clamav-icap:local`).
Unset or empty values select the listed defaults via the `:-` expressions
and the runtime renderer. See
[Compose interpolation](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation).

The runtime renderer accepts decimal integers in the documented ranges,
positive integer byte counts or K/M suffixes (case-insensitive) for scanner
sizes, and `true`/`false` (case-insensitive) for booleans. Compose consumes
resource sizes, durations, port, restart policy and logging options in Docker's
own formats; these are not validated by the scanner renderer. Inspect the
effective model locally before recreating the scanner:

```bash
docker compose config --quiet
docker compose config --images clamav-icap
```

For example, the following synthetic settings provide a tighter upload scan
limit and retain the normal self-test interval and corresponding maximum age:

```dotenv
CLAMAV_ICAP_MAX_FILE_SIZE=50M
CLAMAV_ICAP_MAX_SCAN_SIZE=100M
CLAMAV_ICAP_SELFTEST_INTERVAL_SECONDS=3600
CLAMAV_ICAP_SELFTEST_MAX_AGE_SECONDS=3900
```

The example keeps the normal hourly self-test and age; enforce a caller
per-file maximum of at most 50 MiB and validate failure cases. Never publish
an unredacted effective Compose configuration containing private environment
values.

Bind variables alone never publish a port: explicitly select
`docker-compose.publish.yml`. See
[networking and host publishing](deployment.md#networking-and-host-publishing).
Compose and Docker validate their settings separately from the runtime renderer.

## Runtime and resources

ClamAV listens on a Unix socket only; native TCP access is not required for ORDS.
Use `clamdscan --ping=1` inside the container for diagnostics.
ClamAV and C-ICAP run under their service accounts; the root entrypoint needs
CHOWN, SETUID, SETGID, DAC_OVERRIDE, FOWNER and KILL for setup, privilege drop
and supervising different users. All other capabilities are dropped. No
privileged container or Docker socket is required.

The default C-ICAP worker pool is 1–2 processes with 8 threads each. All service
processes run in the foreground, under signal-forwarding log wrappers where
applicable, and are supervised; unexpected process exit
causes a container failure; restart behavior follows the Docker restart
policy. Graceful shutdown signals the children and allows up to 30 seconds
before a forced stop. Keep Docker's stop grace period longer than this deadline
(60s recommended); increasing it does not extend the internal deadline. The
init shim reaps orphans. The PID limit counts threads as well as processes;
review it with scanner concurrency and avoid unlimited PID limits.
Temporary scan storage counts against container memory. Size it for actual
concurrency, archive expansion and signature reload peaks, and benchmark your
configuration; disk exhaustion must result in rejection by the caller.

## Logging and retention

Docker JSON logs rotate at 10 MiB x 5 by default. The `LOG_MAX_SIZE` and
`LOG_MAX_FILES` settings (with the `CLAMAV_ICAP_` prefix) control host-side
retention. ClamAV retains its own bounded raw file log, but its file is no
longer followed into Docker logs. C-ICAP retains bounded raw access/server
files, followed separately. See [logging and retention](logging.md) for
component labels, health output, rotation limitations and audit guidance.
