# Logging and retention

[Back to README](../README.md)

View container output with Docker's timestamps:

```bash
docker compose logs --timestamps -f clamav-icap
```

## Component labels

| Label | Meaning |
|---|---|
| `[INIT]` | Startup, signature initialization and readiness. |
| `[SUPERVISOR]` | Monitoring, named process exits and shutdown. |
| `[CLAMD]` | ClamAV foreground engine output, including detections and errors. |
| `[FRESHCLAM]` | Initial and scheduled signature updates. |
| `[ICAP]` | C-ICAP foreground output. |
| `[ICAP-SERVER]` | C-ICAP server file records. |
| `[ICAP-ACCESS]` | Raw ICAP access verdicts and file-follower diagnostics. |
| `[HEALTHCHECK-CLAIM]` | Access request claims `routine-clean`. |
| `[SELFTEST-CLAIM]` | Access request claims a startup or scheduled clean/EICAR check. |
| `[MANUAL-CHECK-CLAIM]` | Access request claims a manual clean/EICAR diagnostic. |
| `[SELFTEST]` | Supervised startup and scheduled self-test progress and result. |
| `[LOGROTATE]` | Internal rotation diagnostics (normal rotation may be silent). |
| `[HEALTHCHECK]` | Routine probe result, captured by Docker health inspection. |

For example (illustrative, not an actual runtime log):

```text
[ICAP-ACCESS] [HEALTHCHECK-CLAIM] 07/Dec/2026:04:35:23 +0000 127.0.0.1 RESPMOD 204 action=passed virus=- check=routine-clean
[ICAP-ACCESS] 07/Dec/2026:04:35:24 +0000 172.18.0.5 RESPMOD 200 action=blocked virus=Eicar-Test-Signature check=-
[SELFTEST] phase=scheduled status=PASS - expected EICAR rejection verified
[SUPERVISOR] ERROR: process=clamd pid=42 exit_status=137
```

Every ICAP access record is forwarded regardless of its marker or verdict.
The marker comes from the caller-controlled `X-ClamAV-Check` header and can
be spoofed. Never suppress blocked requests, detections or errors based on
this label. A routine clean ICAP verdict is only one part of the full health
check; it does not prove signature freshness or self-test recency. Native
engine detections cannot reliably be correlated with a specific ICAP request
by timestamp or temporary filename alone. Preserve the native message text.

## Routine health checks

Docker captures the health command's stdout/stderr separately. With
`CLAMAV_ICAP_HEALTHCHECK_LOG_SUCCESS=false`, successful probe output is silent;
failures still produce `[HEALTHCHECK] status=FAIL` in Docker health history.
Set it to `true` for detailed success output as well:

```bash
docker inspect --format '{{json .State.Health}}' "$(docker compose ps -q clamav-icap)"
```

Startup and scheduled full self-tests always report progress and outcomes in
container logs. Their expected EICAR detections are deliberately retained.
See [health checks and self-tests](health-checks.md).

## Noise and retention

`CLAMAV_ICAP_LOG_CLEAN=false` disables redundant engine-level clean scan
records by default. All ICAP access verdicts, including clean scans, remain
logged. Enable `CLAMAV_ICAP_LOG_CLEAN=true` for additional engine diagnostics.
ClamAV foreground output is forwarded once; its raw log is not tailed into
Docker output. Some ClamAV informational messages are file-only, so keep its
bounded native file log for troubleshooting:

```bash
docker compose exec clamav-icap cat /var/log/clamav/clamd.log
```

Native timestamps are preserved; Docker can add its own timestamps. Separate
C-ICAP access and server followers avoid file-switch headings. Followers and
foreground log wrappers are supervised; native child exit statuses and signals
are propagated. The PID in a supervisor failure message identifies its
registered managed process (the forwarding wrapper for wrapped services).

Docker JSON-file rotation is controlled by `CLAMAV_ICAP_LOG_MAX_SIZE` (10m)
and `CLAMAV_ICAP_LOG_MAX_FILES` (5). In-container `/var/log` is a bounded tmpfs
(`CLAMAV_ICAP_LOG_TMPFS_SIZE`, 64m by default). ClamAV retains its native 5 MiB
rotation and C-ICAP files use 5 MiB x 3 rotated copies with copytruncate.
File following is best-effort: copytruncate, shutdown, restart, abrupt process
failure and full storage can lose or replay records. Raw tmpfs files are not
persistent. Log output and rotation are not a durable audit trail; export to
an external logging system with appropriate access controls and retention if
required. Do not treat log delivery as a security verdict. Review disk and
memory limits under real workloads.
