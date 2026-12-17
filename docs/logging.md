# Logging and retention

[Back to README](../README.md)

Docker output omits recognized native timestamp prefixes in both normal and
debug modes. To display Docker's own timestamps, use:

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
| `[ICAP-ACCESS]` | ICAP access verdicts and file-follower diagnostics. |
| `[HEALTHCHECK-CLAIM]` | Access request claims `routine-clean`; exact successful loopback records are shown only in debug mode. |
| `[DEBUG]` | Registered managed process names and PIDs (debug mode only). |
| `[SELFTEST-CLAIM]` | Access request claims a startup or scheduled clean/EICAR check. |
| `[MANUAL-CHECK-CLAIM]` | Access request claims a manual clean/EICAR diagnostic. |
| `[SELFTEST]` | Supervised startup and scheduled self-test progress and result. |
| `[LOGROTATE]` | Internal rotation diagnostics (normal rotation may be silent). |
| `[HEALTHCHECK]` | Routine probe result, captured by Docker health inspection. |

For example (illustrative, not an actual runtime log; the first line requires debug mode):

```text
[ICAP-ACCESS] [HEALTHCHECK-CLAIM] 127.0.0.1 RESPMOD 204 action=passed virus=- check=routine-clean
[ICAP-ACCESS] 172.18.0.5 RESPMOD 200 action=blocked virus=Eicar-Test-Signature check=-
[SELFTEST] phase=scheduled status=PASS - expected EICAR rejection verified
[SUPERVISOR] ERROR: process=clamd pid=42 exit_status=137
```

Normal mode omits only complete records matching the shipped access-log format
with source `127.0.0.1`, method `RESPMOD`, ICAP status `204`, `action=passed`,
`virus=-` and `check=routine-clean`. The raw C-ICAP access file is not filtered.
Other sources (including IPv6), unknown formats, incomplete records, blocked
verdicts, detections, errors, unmarked scans and full self-test/manual diagnostic
records are forwarded. The marker is caller-controlled (`X-ClamAV-Check`),
so even loopback plus the marker is not authentication. A local caller can
mimic this clean record; do not rely on filtered Docker output as a complete
access audit. A clean ICAP verdict alone does not prove signature freshness or
self-test recency. Native engine detections cannot reliably be correlated with
a specific ICAP request by timestamp or temporary filename alone.

## Routine health checks

Docker captures the health command's stdout/stderr separately. With
`CLAMAV_ICAP_HEALTHCHECK_LOG_SUCCESS=false` and `CLAMAV_ICAP_DEBUG=false`,
successful probe output is silent; failures still produce `[HEALTHCHECK]
status=FAIL` in Docker health history, not necessarily in `docker logs`.
Either flag set to `true` enables successful probe output as well:

```bash
docker inspect --format '{{json .State.Health}}' "$(docker compose ps -q clamav-icap)"
```

Startup and scheduled full self-tests always report progress and outcomes in
container logs. Their expected EICAR detections are deliberately retained.
See [health checks and self-tests](health-checks.md).

## Debug mode

Set `CLAMAV_ICAP_DEBUG=true` in `.env` and recreate the container using your
usual Compose files (`docker compose up -d --force-recreate`). The default is
`false`. Debug mode forwards the otherwise omitted routine access records,
prints registered process names and PIDs, and enables successful health probe
output in Docker health history. It does not change scanning, health-check
frequency, restart policy, native daemon verbosity or the clean engine logging
setting. Restore `false` and recreate the container to disable debug mode.

To inspect the unfiltered access log without enabling debug mode:

```bash
docker compose exec clamav-icap cat /var/log/c-icap/access.log
```

This file is bounded and nonpersistent; consult the retention limitations below.

## Noise and retention

`CLAMAV_ICAP_LOG_CLEAN=false` disables redundant engine-level clean scan
records by default. The raw ICAP access log remains unfiltered; Docker output
omits the exact routine records described above unless debug is enabled.
Enable `CLAMAV_ICAP_LOG_CLEAN=true` independently for additional engine
diagnostics (including clean routine scans).
ClamAV foreground output is forwarded once; its raw log is not tailed into
Docker output. Some ClamAV informational messages are file-only, so keep its
bounded native file log for troubleshooting:

```bash
docker compose exec clamav-icap cat /var/log/clamav/clamd.log
```

Raw internal log files retain native timestamps. The forwarding wrapper removes
only recognized leading timestamp prefixes, preserving message text (including
any dates within messages), component labels, ICAP verdicts and process IDs.
Unrecognized formats are retained; Docker timestamps reflect log collection
time, which may differ from the original event time. Health-check filtering
uses the original timestamped access records before formatting. Separate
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

## Protecting diagnostic data

Treat scanner logs, Docker health output, ORDS/APEX diagnostics and any saved
Compose inspection output as potentially sensitive. They may include client
addresses, filenames, URLs, request or session identifiers, package details
and application-specific context. Restrict access and retention in the
operator's logging system. Debug logging is for temporary troubleshooting;
disable it again after collecting the necessary evidence.

For public bug reports or private vulnerability reports, use synthetic
fixtures and redact file content, personal/customer data, credentials,
tokens, private network details and session identifiers. Retain the relevant
timestamp, component label, verdict, image digest and architecture where
safe. Never attach a real malicious upload or raw dump to a public issue.
Follow the [security policy](../SECURITY.md) for private reporting.
