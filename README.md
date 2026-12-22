# ClamAV & C-ICAP Docker for Oracle ORDS

A Docker setup based on **Ubuntu 26.04**, running **ClamAV** (`clamd` +
`freshclam`) and **C-ICAP**, pre-configured with the uppercase `AVSCAN` service
for **Oracle REST Data Services (ORDS)** file upload scanning.

> Before production use, validate the actual ORDS/APEX upload path. See
> [deployment and security requirements](docs/deployment.md).

## Features

- **Oracle ORDS ready:** ICAP service `AVSCAN` on port `1344`.
- **Automatic virus definition updates:** Downloads signatures on first startup,
  checks for updates hourly by default and stores them in a persistent volume.
- **Archive inspection:** Scans supported ZIP, RAR and other archives, with
  configurable scan limits and alerts for supported encrypted archives and documents.
- **Automatic health checks:** Checks scanner availability, signature freshness
  and clean-file scanning every minute; verifies EICAR rejection at startup and
  hourly by default.
- **Docker logging and recovery:** View scan results using `docker compose logs`;
  supervised service failures trigger container restart.
- **Oracle APEX integration:** Optional Dynamic Action plug-in providing native
  error notifications when ORDS rejects an uploaded file.
- **APEX test application:** Complete APEXlang application for upload diagnostics
  and demonstrating the plug-in.

## Prerequisites

- Docker Engine and Docker Compose v2 with a Linux container backend.
- Internet access for downloading the published image and virus definition updates.
- Published multi-platform releases support Linux AMD64 (x86-64) and ARM64
  (AArch64). Docker selects the native platform automatically.
- Enough available RAM for the default **6 GiB container limit** plus the host.
  The default CPU limit is 2 CPUs. Adjust resources for your workload.

## Quick Start

1. Download the source archive for the intended successful stable release from
   [GitHub Releases](https://github.com/jariolaine/clamav-icap/releases) and
   extract it, or clone the repository and check out that release tag:

   ```bash
   git clone https://github.com/jariolaine/clamav-icap.git
   cd clamav-icap
   # Check out the selected release tag (replace vX.Y.Z first).
   git switch --detach vX.Y.Z
   ```

2. Copy the example configuration and edit `.env` (do not overwrite an existing
   deployment configuration). For a real deployment, replace the default
   rolling image reference with the verified index digest for the matching
   release, using the [release verification guide](docs/releasing.md#image-tags-and-verification):

   ```bash
   test -e .env || cp env.example .env
   ```

3. Download the prebuilt image from GitHub Container Registry and start the container:

   ```bash
   docker compose pull clamav-icap
   docker compose up -d --no-build --pull never clamav-icap
   ```

   Public images require no registry login. The first startup downloads virus definitions.
   Later starts reuse the `clamav-db` volume, including after normal container recreation.

4. Check container health:

   ```bash
   docker compose ps
   ```

   Wait until the container changes from `starting` to `healthy`.
   No host port is published by default. Keep uploads blocked or inaccessible
   until the real ORDS/APEX acceptance tests pass.

5. Watch scan logs in real time:

   ```bash
   docker compose logs -f clamav-icap
   ```

## Configuration

Copy `env.example` to `.env` to override the defaults. Recreate the container
with `docker compose up -d` after changing environment settings.

The principal operator settings are:

- `CLAMAV_ICAP_IMAGE`: published image reference (default rolling `latest`;
  pin the verified release digest for a controlled deployment).
- `CLAMAV_ICAP_MAX_FILE_SIZE` and `CLAMAV_ICAP_MAX_SCAN_SIZE`: file and expanded
  data limits (100 MiB and 200 MiB by default); enforce a hard per-file limit at
  the caller as well.
- `CLAMAV_ICAP_MEMORY_LIMIT` and `CLAMAV_ICAP_CPU_LIMIT`: container resources
  (6 GiB and 2 CPUs by default).
- `CLAMAV_ICAP_DEBUG`: temporary extra diagnostics, disabled by default.

See the definitive [configuration reference](docs/configuration.md) for all
settings, valid ranges, precedence and examples.

### Ports

| Port | Service | Notes |
|---|---|---|
| `1344` | C-ICAP (`AVSCAN`) | ICAP endpoint for Oracle ORDS. |

No ports are published to the host by default. Containers on the same trusted
Docker network can reach `clamav-icap:1344`. To enable host access, select
`docker-compose.publish.yml`; its default mapping is `127.0.0.1:1344`.
ICAP has no built-in authentication; never expose it to the internet. ClamAV
uses a Unix socket internally and does not expose a native TCP listener.

## Oracle ORDS Integration

For ORDS running on the Docker host, first enable host publishing. In `.env`,
set (or uncomment) the following lines for standalone deployments:

```dotenv
COMPOSE_PATH_SEPARATOR=:
COMPOSE_FILE=docker-compose.yml:docker-compose.publish.yml
```

Then run `docker compose up -d` and configure the ICAP server:

```bash
ords --config /path/to/ords/config config set icap.server 127.0.0.1
ords --config /path/to/ords/config config set icap.port 1344
```

Restart ORDS. If ORDS runs in another container, connect both services to the
same trusted private Docker network and use `clamav-icap` as the hostname and
`1344` as the port. Leave the publishing override disabled for this deployment.
See [networking and host publishing](docs/deployment.md#networking-and-host-publishing)
for custom bind addresses, ports and parent Compose projects.

> **Before production use:** Enforce a hard per-file upload limit no greater
> than `CLAMAV_ICAP_MAX_FILE_SIZE` (100 MiB by default). Verify that ORDS/APEX accepts
> only successfully scanned clean files and rejects or quarantines infected,
> unscanned or failed uploads, including when the scanner is unhealthy or
> unavailable. A healthy Docker container alone does not guarantee this.
> Follow the [deployment release gate](docs/deployment.md#mandatory-upload-policy-production-release-gate)
> and validate your actual ORDS/APEX integration.

## Oracle APEX Integration

Optional components for Oracle APEX 26.2 applications using native ORDS ICAP
antivirus scanning:

- [ICAP Upload Error Handler](apex/plugin/README.md): reusable Dynamic Action
  plug-in for native page-level and optional inline rejection messages.
- [ICAP Upload Test and Diagnostics](apex/test-app/README.md): self-contained
  APEXlang application with upload diagnostics and a preconfigured plug-in
  showcase.

The plug-in uses native APEX page submission and error notification APIs;
no custom upload transport or additional REST endpoint is required. Neither
component is required to deploy or operate the scanner. ORDS remains
responsible for antivirus enforcement.

See the [Oracle APEX integration overview](apex/README.md) for requirements
and component documentation.

## Testing & Verification

### 1. Check the ICAP service

```bash
docker compose exec clamav-icap c-icap-client -i 127.0.0.1 -p 1344 -s AVSCAN
```

Expected: `ICAP/1.0 200 OK`.

### 2. Check ClamAV

```bash
docker compose exec clamav-icap clamdscan --ping=1
```

Expected: `PONG`.

### 3. Test malware detection (EICAR)

```bash
docker compose exec clamav-icap python3 /opt/clamav-icap/scripts/probe.py
```

Expected: `clamd, clean ICAP verdict and EICAR rejection verified`.
The diagnostic sends a clean file and the harmless EICAR antivirus test file.
An EICAR detection in the logs is expected during this test.

### 4. Test archive scanning

With a healthy disposable container and the publishing override enabled,
run from the project directory (requires Python 3 and the `zip` utility on
the host). For a nondefault host endpoint, set `ICAP_HOST` and `ICAP_PORT`:

```bash
python3 tests/test_integration.py
```

This also verifies clean and EICAR-containing archives, including nested ZIP
and TAR.GZ archives. Run the suite in a test environment, not as routine
production monitoring. See [testing documentation](docs/testing.md) for more.

## Understanding Health Checks

Routine health checks run every minute without EICAR. Startup and hourly
self-tests deliberately submit EICAR, so an expected detection can appear in
the logs alongside `[SELFTEST]` messages. Successful routine loopback access
records are omitted from Docker logs by default, but retained in the bounded
raw C-ICAP log. Set `CLAMAV_ICAP_DEBUG=true` and recreate the container to show
these records with a `[HEALTHCHECK-CLAIM]` label and enable successful probe
output in Docker health history. This marker is not authentication or proof
that the complete health check passed. Blocked requests, other access verdicts
and detections remain visible. See the [logging reference](docs/logging.md).

If the container stays unhealthy, inspect `docker compose logs --tail=150 clamav-icap`
and follow the [health-check troubleshooting guide](docs/health-checks.md).
Do not disable health checks or ignore unexpected detections.

## Updating

Use the [digest-pinned upgrade and rollback procedure](docs/deployment.md#upgrading-and-rolling-back).
Back up configuration, use the same Compose project and file selection, block
or quarantine uploads during the change, and verify health and application
acceptance before reopening uploads. Never use `docker compose down -v` for
a routine update: it deletes the signature volume.

See [maintenance and security reviews](docs/maintenance.md) for ongoing
dependency, vulnerability, registry and operational reviews.

## Development

From the repository root on a native Linux development host:

```bash
make help
make check
make build
```

Use `make ci` for the local PR tier, `make smoke` and `make integration` for
disposable scanner tests, and `make scan` for the vulnerability gate.
See [contributing](CONTRIBUTING.md) and [testing](docs/testing.md) for
prerequisites, isolation, diagnostics and the complete command reference.

## Documentation

### Deployment and operations

- [Architecture and trust boundaries](docs/architecture.md)
- [Deployment and security requirements](docs/deployment.md)
- [Configuration reference](docs/configuration.md)
- [Health checks and troubleshooting](docs/health-checks.md)
- [Logging and retention](docs/logging.md)

### Oracle APEX

- [Integration overview](apex/README.md)
- [ICAP Upload Error Handler plug-in](apex/plugin/README.md)
- [Test and diagnostics application](apex/test-app/README.md)

### Testing and maintenance

- [Testing and release validation](docs/testing.md)
- [Verification status](docs/verification.md)
- [Releasing the project](docs/releasing.md)
- [Maintenance and security reviews](docs/maintenance.md)

### Project information

- [Contributing](CONTRIBUTING.md)
- [Release notes](https://github.com/jariolaine/clamav-icap/releases) · [Security policy](SECURITY.md)

## License

The ClamAV-ICAP project source code is licensed under the [MIT License](LICENSE).
The container image includes Ubuntu, ClamAV, C-ICAP and other third-party software
distributed under their respective licenses.
