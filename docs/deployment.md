# Deployment and security requirements

[Back to README](../README.md)

> **Before production use:** validate the Docker image, packaged modules and
> real ORDS integration in your deployment. A healthy container is not a
> guarantee of fail-closed behavior in the calling application. See the
> [verification status](verification.md) for validation scope.

## ORDS / APEX configuration

For ORDS on the Docker host, first enable the publishing override as described
in [networking and host publishing](#networking-and-host-publishing). With the
default bind settings:

```bash
ords --config /path/to/ords/config config set icap.server 127.0.0.1
ords --config /path/to/ords/config config set icap.port 1344
```

Restart ORDS. If ORDS is a separate container, put both services on a trusted
private Docker network, leave host publishing disabled and use `clamav-icap`
as the hostname and `1344` as the port. No host port is published by default.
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
- Monitor Docker health, signature age and service restarts. With the default
  restart policy Docker restarts the container on process exit; it does
  **not** restart it solely because a health check fails. For stale definitions, investigate connectivity and
  CDN errors rather than creating a restart/download loop.

### Optional Oracle APEX integration

After configuring and verifying ORDS ICAP scanning, Oracle APEX 26.2
applications can optionally use the [ICAP Upload Error Handler plug-in](../apex/plugin/README.md)
to display native, user-friendly rejection notifications.

The [ICAP Upload Test and Diagnostics application](../apex/test-app/README.md)
provides upload diagnostics, application receipt counts and a preconfigured
plug-in showcase in a non-production environment.

Neither component changes antivirus enforcement. Successful error presentation
or an unchanged receipt count alone does not establish fail-closed behavior.
See the [Oracle APEX integration overview](../apex/README.md).

## Compose project integration

The service has no fixed `container_name`; Compose assigns a project-scoped
container name. Use `docker compose logs clamav-icap` and `docker compose exec
clamav-icap ...` rather than a fixed Docker container name. The service hostname
`clamav-icap` stays the same on the shared network. The named database volume
is scoped to the Compose project.

Compose and container runtime settings share the `CLAMAV_ICAP_` namespace; see the
[configuration reference](configuration.md). When including this service in a
larger Compose project, retain a trusted network. The base file does not
publish ports. The parent project can opt in to host publishing if needed.

This Compose configuration is intended for a single scanner replica. Host
publishing, if enabled, may cause port conflicts, and replicas would share one
database volume while each runs freshclam. Multiple replicas require a
separate port/routing and signature-update coordination design; do not scale
this configuration as-is.

## Networking and host publishing

The default service exposes TCP 1344 to its Docker network, without a host
port mapping. `expose` documents the internal port; it is not a network access
control. Connect only trusted clients to the scanner network.

For host access, select the explicit publishing override:

```bash
docker compose -f docker-compose.yml -f docker-compose.publish.yml up -d
```

Or, for a standalone Linux Compose project, set these values in `.env`:

```dotenv
COMPOSE_PATH_SEPARATOR=:
COMPOSE_FILE=docker-compose.yml:docker-compose.publish.yml
CLAMAV_ICAP_BIND_ADDRESS=127.0.0.1
CLAMAV_ICAP_BIND_PORT=2344
```

Then use `docker compose up -d`. The example maps host port 2344 to container
port 1344. Use the actual host address and port in ORDS. `COMPOSE_FILE` is a
standard Compose control variable, not a container environment variable.
`env.example` explicitly sets `COMPOSE_PATH_SEPARATOR=:` for relative file
paths on all platforms; Windows otherwise defaults to `;`. For absolute
Windows drive-letter paths, use repeated `-f` options instead. Do not select the
publishing override merely to set bind variables: they have no effect without
it. With the override selected, empty bind variables use the localhost/1344
defaults, not an unpublished or randomly assigned port. Use a valid local IP
and a fixed numeric port. Avoid wildcard bind addresses unless the network
is explicitly trusted and access restricted.

A parent Compose project can include the base file alone, or select both files
using long-form `include`:

```yaml
include:
  - path:
      - ./clamav-icap/docker-compose.yml
      - ./clamav-icap/docker-compose.publish.yml
```

Configure the bind settings in the including project's environment or the
included project's environment file. Do not define a conflicting service in
the parent. Keep the override selected for every operation in that deployment.
To disable publishing, remove the override from the file selection and
recreate the container. Check `docker compose ps` or inspect
`HostConfig.PortBindings` before reopening uploads. A host-based ORDS instance
will lose access when publishing is disabled.

## Building from source

The default Compose file pulls a published GHCR image. For local builds, use
both Compose files explicitly (or set `COMPOSE_FILE` for a development shell):

```bash
export COMPOSE_PATH_SEPARATOR=:
export COMPOSE_FILE=docker-compose.yml:docker-compose.build.yml
docker compose build --pull
docker compose up -d --no-build --pull never
```

The override uses the local image name `clamav-icap:local` and never pulls it
from a registry. It honors `CLAMAV_ICAP_BASE_IMAGE` from `.env`. Use the same
Compose files for subsequent operations in this deployment. Unset
`COMPOSE_FILE` to return to the published-image configuration. Both variants
share the service name and project-scoped database volume when launched with
the same project name. To publish a locally built image to a host port, append
`docker-compose.publish.yml` to `COMPOSE_FILE` (or supply all three `-f` flags).
This only publishes the service port; it does not push an image to a registry.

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
