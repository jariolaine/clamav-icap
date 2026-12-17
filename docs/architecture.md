# Architecture and trust boundaries

[Back to README](../README.md)

ClamAV ICAP packages a C-ICAP server, the ClamAV scanning engine, its signature
updater and a process supervisor in a single Linux container. The primary
image is built from Ubuntu 26.04 for AMD64 and ARM64. It exposes the uppercase
`AVSCAN` ICAP service to trusted clients; it does not host ORDS, Oracle APEX,
an application database or an upload quarantine service.

## Request and verdict path

```mermaid
flowchart LR
    Client["Browser / upload client"] --> ORDS["ORDS / application upload policy"]
    ORDS -->|"ICAP / TCP 1344"| ICAP["C-ICAP AVSCAN"]
    ICAP -->|"Unix socket"| CLAMD["clamd engine"]
    CLAMD -->|"scan result"| ICAP
    ICAP -->|"ICAP verdict"| ORDS
    ORDS -->|"Only verified clean uploads"| STORE["Application storage"]
    ORDS -->|"Rejected upload"| APEX["Optional APEX error handler"]
    FRESH["freshclam"] -->|"Signature updates"| DB[("clamav-db volume")]
    DB -->|"Load signatures"| CLAMD
    FRESH -->|"Notify/reload"| CLAMD
    HEALTH["Health / self-test worker"] -->|"Loopback probes"| ICAP
    HEALTH -->|"PING / VERSION"| CLAMD
```

1. ORDS (or another trusted ICAP client) submits the upload for scanning.
   The application or trusted ingress must enforce per-file size and upload
   policy independently of the scanner.
2. C-ICAP receives the request through the `AVSCAN` service. The virus-scan
   module uses the clamd module over `/run/clamav/clamd.ctl`; it does not
   connect to an externally published clamd TCP port.
3. ClamAV scans the content and supported archives using loaded signatures and
   the configured size, recursion, file-count and time limits. It returns a
   result to the ICAP module.
4. The test client expects ICAP 204 for a successfully processed clean object
   and 200 with a matching infection header for the EICAR block test. A raw
   status code or missing infection header by itself does not prove a complete
   clean scan. Actual verdict interpretation and disposition belong to the
   client/application.
5. Only after the application's successful clean-verdict policy is satisfied
   may the upload become available. Errors, ambiguous or incomplete scans and
   unavailable services must cause rejection or inaccessible quarantine.

The optional APEX Dynamic Action plug-in displays rejection messages using
native APEX APIs. It does not sit on the scanner data path, change the ICAP
verdict, enforce authorization or prevent storage. The separate APEXlang test
application assists non-production acceptance testing; neither APEX component
is needed for an ordinary ICAP deployment.

## Components and runtime state

| Component | Responsibility |
| --- | --- |
| `scripts/configure.py` | Validates runtime settings and renders native daemon configuration. Preserves package-specific C-ICAP paths while replacing managed directives. |
| `scripts/entrypoint.sh` | Prepares paths and permissions, initializes missing signatures, starts services, tests readiness, supervises managed children and handles shutdown. |
| `clamd` | Scans objects using a local Unix socket under the ClamAV account. |
| `freshclam` | Downloads and persists database updates; notifies clamd of new signatures. |
| C-ICAP | Listens on TCP 1344 and invokes the ClamAV engine through the virus-scan module under the C-ICAP account. |
| `scripts/probe.py`, `scripts/health.py` | Functional clean/EICAR probes, loaded-signature freshness and recent self-test validation. |
| `scripts/log_process.py`, logrotate | Forward component output, selectively filter exact routine success records, and manage bounded raw logs. |
| Docker init and restart policy | Reap orphan processes; restart after unexpected supervised process exit according to the policy. |

The only persistent service volume defined by Compose is `clamav-db` at
`/var/lib/clamav`. It holds main, daily and bytecode signatures and is scoped
to the Compose project. Temporary scanner storage (`/var/tmp`) and raw logs
(`/var/log`) use bounded tmpfs mounts. The root-owned self-test state under
`/run/clamav-icap` is invalidated on every startup. Raw logs and test state
are not durable records of application upload outcomes.

## Startup, health and shutdown

1. Render configuration and reset the self-test success record.
2. If required databases are missing, initialize them with freshclam;
   network/download failure stops startup. Otherwise reuse the persisted data.
3. Start clamd and wait until the Unix socket responds. Start scheduled
   freshclam and C-ICAP, then run the startup clean/EICAR readiness probe.
4. Run scheduled EICAR self-tests (hourly by default), log followers and
   rotation. Docker periodically checks the clean scan path, loaded daily
   signature age and recent successful full test.
5. The supervisor treats unexpected managed-process exit as a container
   failure. Shutdown sends signals to children, waits up to 30 seconds, then
   force-stops remaining children. Compose defaults to a 60-second grace
   period.

Health may fail after startup without causing an exit; health status is not a
network firewall, upload gate or automatic restart mechanism. See
[health checks](health-checks.md) and [logging](logging.md).

## Trust boundaries and operational controls

| Boundary | Required control |
| --- | --- |
| Browser/client to ORDS/application | Authentication, authorization, ingress and file-size/type policy, verified storage/quarantine behavior. |
| ORDS/application to ICAP | Trusted private network. The shipped ICAP service has no authentication or TLS. No host port is published by default; the optional mapping defaults to localhost. |
| ICAP to clamd | Container-local Unix socket, service-account group access, no native TCP listener or host socket mount. |
| Signature updates | Network access to the configured signature infrastructure; monitor loaded definition age and do not bypass freshness checks. |
| Container to Docker host | No privileged mode, host network, Docker socket or added host mounts required. Compose enables no-new-privileges and drops all capabilities except the six needed for setup and supervision. |
| Scanner to logs and monitoring | Protect diagnostic data, understand filtering and rotation limitations, and export to a trusted audit system if required. |
| Source/release to operator | Review tests and security reports, verify release and OCI attestations, pin a known digest and verify the actual deployment. |

The supervisor initially runs as root to initialize and supervise services
under different service accounts; the scanner is not an entirely rootless
container. Bounded memory, temporary storage, PIDs and CPU mitigate resource
exhaustion but must be sized and validated under actual workload. The
configuration is for one scanner replica; multiple replicas require separate
signature-update, storage and routing coordination.

## Repository and build boundaries

`config/` holds runtime templates; `scripts/` holds runtime programs and
host-side validation/release tooling; `tests/` holds test fixtures and suites;
`docs/` contains operator guidance. The root Dockerfile and deny-by-default
`.dockerignore` admit only explicit runtime inputs. `apex/` contains optional
source, distributables and tests, none of which enter the scanner image.
The base Compose file deploys a published image; build and host-publish
overrides are explicit and independent.

CI builds native images. Stable release builds apply and validate OCI labels,
test and scan exact local candidates, then verify registry manifests and
attest those digests. The final OCI index includes both platform digests and
matching annotations before attestation; fixed release tags cannot be
overwritten with a different digest. This establishes supply-chain evidence,
not application-level acceptance.

See [configuration](configuration.md), [deployment](deployment.md),
[testing](testing.md), [verification](verification.md) and
[releasing](releasing.md).
