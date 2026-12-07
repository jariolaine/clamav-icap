# Deployment and security requirements

[Back to README](../README.md)

> **Before production use:** validate the Docker image, packaged modules and
> real ORDS integration in your deployment. A healthy container is not a
> guarantee of fail-closed behavior in the calling application. See the
> [verification status](verification.md) for validation scope.

## ORDS / APEX configuration

For ORDS on the Docker host:

```bash
ords --config /path/to/ords/config config set icap.server 127.0.0.1
ords --config /path/to/ords/config config set icap.port 1344
```

Restart ORDS. If ORDS is a separate container, put both services on a trusted
private Docker network, remove the host port mapping if not needed and use
`clamav-icap` as the hostname. The only published port is `127.0.0.1:1344`.
Neither ICAP nor the native clamd protocol provides authentication. Do not
publish this service to the internet or allow untrusted clients to access it.

### Mandatory upload policy (production release gate)

- Enforce a **hard per-file upload limit** in the application or trusted ingress
  no larger than `CLAMAV_ICAP_MAX_FILE_SIZE` (100 MiB = 104857600 bytes by default).
  A reverse-proxy request limit alone is not a per-file check for multipart
  requests; enforce both where applicable. Reject oversized requests before
  sending data to the scanner.
- Confirm with your deployed ORDS/APEX version that upload acceptance requires
  a successful clean verdict and that timeouts, missing/invalid verdicts,
  scanner errors and unavailable or unhealthy scanner status block storage or
  leave the file inaccessible in quarantine. Set timeouts appropriate to the
  configured ClamAV and ICAP limits. Do not assume ORDS's default failure policy.
- The AVSCAN alias deliberately retains `sizelimit=off`. Enabling the C-ICAP
  module size limit can cause large objects to be passed unscanned. ClamAV
  `AlertExceedsMax yes` alerts on certain scan size and recursion limits; it does
  not prove every parser limit, corrupt file, unsupported format or timeout
  produces an infection header. `MaxFileSize`, `MaxScanSize` and `StreamMaxLength`
  are scanner limits, not guaranteed ICAP request-body rejection limits.
- `force=on`, `SendPercentData 0` and `PassOnError off` are configured.
  `ReportVirusOnFailure` is not supported by the packaged C-ICAP 0.5.7
  module and is intentionally omitted. These settings reduce bypass risks, but
  behavior is dependent on the installed C-ICAP version. Check both clean and
  blocked responses, including an unavailable engine. Test the ORDS upload
  outcome, not only ICAP headers. Do not rely on unrestricted direct ICAP usage.
- Reject password-protected archives and supported encrypted documents as a
  policy. Not every encrypted or unsupported file format is detectable.
- Monitor Docker health, signature age and service restarts. Docker restarts
  the container on process exit; it does **not** restart it solely because a
  health check fails. For stale definitions, investigate connectivity and
  CDN errors rather than creating a restart/download loop.

## Compose project integration

The service has no fixed `container_name`; Compose assigns a project-scoped
container name. Use `docker compose logs clamav-icap` and `docker compose exec
clamav-icap ...` rather than a fixed Docker container name. The service hostname
`clamav-icap` stays the same on the shared network. The named database volume
is scoped to the Compose project.

Compose and container runtime settings share the `CLAMAV_ICAP_` namespace; see the
[configuration reference](configuration.md). When including this service in a
larger Compose project, retain a trusted network and remove host publishing in
your deployment configuration if it is unnecessary.

This Compose configuration is intended for a single scanner replica. The
published host port is fixed at `127.0.0.1:1344`, and replicas would share
one database volume while each runs freshclam. Multiple replicas require a
separate port/routing and signature-update coordination design; do not scale
this configuration as-is.

## Building from source

The default Compose file pulls a published GHCR image. For local builds, use
both Compose files explicitly (or set `COMPOSE_FILE` for a development shell):

```bash
export COMPOSE_FILE=docker-compose.yml:docker-compose.build.yml
# Windows uses a semicolon as its default COMPOSE_FILE path separator.
docker compose build --pull
docker compose up -d --no-build --pull never
```

The override uses the local image name `clamav-icap:local` and never pulls it
from a registry. It honors `CLAMAV_ICAP_BASE_IMAGE` from `.env`. Use the same
Compose files for subsequent operations in this deployment. Unset
`COMPOSE_FILE` to return to the published-image configuration. Both variants
share the service name and project-scoped database volume when launched with
the same project name.

## Operational maintenance

Keep the same Compose project name to retain the signature volume. Back up
configuration and block or quarantine uploads during maintenance. Verify health
and the actual ORDS upload path before reopening uploads.

`docker compose down` preserves the database volume; `docker compose down -v`
**deletes** it. Do not run `down -v` during routine maintenance.

Inspect package versions with:

```bash
docker compose exec clamav-icap cat /opt/clamav-icap/packages.tsv
```

## References

- [ClamAV configuration](https://docs.clamav.net/manual/Usage/Configuration.html)
- [Ubuntu 26.04 clamd.conf manual](https://manpages.ubuntu.com/manpages/resolute/man5/clamd.conf.5.html)
- [C-ICAP virus_scan configuration](https://github.com/c-icap/c-icap-modules/blob/master/services/virus_scan/virus_scan.conf)
- [C-ICAP clamd module configuration](https://github.com/c-icap/c-icap-modules/blob/master/services/virus_scan/clamd_mod.conf)
- [Oracle ORDS documentation](https://docs.oracle.com/en/database/oracle/oracle-rest-data-services/)

The upstream development branch may differ from Ubuntu's packaged module;
live integration tests are the compatibility gate.
