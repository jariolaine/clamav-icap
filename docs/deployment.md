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
The shipped ICAP service does not provide authentication or TLS, and the
native clamd protocol is confined to a container-local Unix socket. Do not
publish this service to the internet or allow untrusted clients to access it.
See [architecture and trust boundaries](architecture.md).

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

## Production prerequisites and resources

- Use a supported Linux AMD64 or ARM64 Docker host with Compose v2, working
  DNS and outbound access for the image and signature updates.
- Keep the scanner on a trusted network; select host publishing only when
  needed. Verify the actual port mapping, routing and restrictions.
- The Compose file uses `init: true`, `no-new-privileges:true`, drops all
  capabilities and adds CHOWN, SETUID, SETGID, DAC_OVERRIDE, FOWNER and KILL
  for setup and process supervision. No privileged mode, host network or
  Docker socket mount is required. The supervisor uses root and the scanner
  services run under their service accounts.
- Defaults are 6 GiB RAM, 2 CPUs, 256 PIDs, 1 GiB scanner temporary tmpfs and
  64 MiB log tmpfs. Allow host overhead and benchmark concurrent scanning,
  expanded archives, signature load/reload, PID usage and tmpfs exhaustion.
  Temporary storage is charged to memory. Do not treat these defaults as a
  sizing guarantee; review [configuration](configuration.md#runtime-and-resources).
- A single project-scoped `clamav-db` volume holds signatures. Keep the
  same project identity for upgrades. Raw logs are nonpersistent and their
  rotation is not a durable audit mechanism; see [logging](logging.md).
- Verify image origin, exact digest, security findings, signature freshness
  and the full [acceptance checklist](verification.md) before allowing
  production uploads. Preserve compatible backups for recovery.

## Operational maintenance

Review the [maintenance guide](maintenance.md) for the ongoing operational,
dependency and security review schedule. Use the procedure below for changes
to a published scanner image.

## Upgrading and rolling back

Use this procedure for a published-image deployment; do not select
`docker-compose.build.yml` for a digest-pinned release. For a scanner included
in a parent Compose project, run operations from that project's directory and
use its existing file selection and actual service name. The examples below
assume the service is named `clamav-icap`.

### Prepare the upgrade

1. Verify the new successful stable release, platform and shared index digest
   using [releasing](releasing.md#image-tags-and-verification). Review its security
   findings and compatibility. Use the matching released Compose files, not
   an arbitrary checkout from main.
2. Record the current running image, release digest, Compose project name,
   selected Compose files and effective settings. For example, with the
   existing published-image deployment selected:

   ```bash
   docker compose config --images clamav-icap
   docker compose ps clamav-icap
   docker inspect --format '{{.Config.Image}} {{.Image}}' "$(docker compose ps -q clamav-icap)"
   docker image inspect "$(docker inspect --format '{{.Image}}' "$(docker compose ps -q clamav-icap)")" \
     --format '{{json .RepoDigests}}'
   ```

   The local image ID is not necessarily the published index digest. Record
   the verified previous index reference separately; if the currently running
   image cannot be identified and verified, establish a recovery plan before
   proceeding. Do not resolve a moved `latest` tag and assume it identifies
   the previously running image.
3. Back up the Compose files, private environment configuration, network
   settings and relevant application/state data; protect backups and
   verify recovery. Plan a consistent backup or snapshot of signature
   data if compatibility or recovery requires it. Do not restore stale
   signatures just to pass startup.
4. Block uploads or retain them inaccessible in quarantine for the
   maintenance period, and validate changes on a separate test deployment
   first.

### Apply and verify the new release

In the existing deployment configuration set `CLAMAV_ICAP_IMAGE` to the
verified immutable index reference (replace the placeholder):

```dotenv
CLAMAV_ICAP_IMAGE=ghcr.io/jariolaine/clamav-icap@sha256:REPLACE_WITH_VERIFIED_INDEX_DIGEST
```

Check any exported shell variables or parent configuration that could override
the environment file. Keep the same Compose project, network and host-publish
selection (host-based ORDS still requires its mapping). Run:

```bash
docker compose config --images clamav-icap
# Confirm the resolved reference is exactly the approved new digest before continuing.
docker compose pull clamav-icap
docker compose up -d --no-deps --no-build --pull never --force-recreate \
  --wait --wait-timeout 1800 clamav-icap
docker compose ps clamav-icap
docker compose logs --tail=150 clamav-icap
```

Use a supported Compose version; allow a longer wait if configured startup and
download limits require it. This recreates only the selected scanner service
and preserves its named volume. If a pull or readiness check fails, stop and
investigate rather than continuing to reopen uploads.

Check the running image reference/ID, loaded signature age, self-test and
actual clean/rejected upload behavior, including scanner failure policy, in an
authorized acceptance environment. Verify the intended production configuration
and confirm the acceptance criteria in [verification](verification.md) before
allowing uploads.

### Rollback

If a release cannot be accepted, keep uploads blocked or inaccessible.
Determine whether reverting is safe: the previous image must still be reviewed
against current security findings and compatible with the signature data.
Restore the previous compatible Compose files, settings and the recorded
verified previous digest instead of a moving tag; repeat the pull and
service-only recreation commands above. If an incompatible state change
requires restoration, follow the tested backup/recovery plan. Verify health,
fresh signatures, and actual application acceptance again. If recovery does
not meet the security gate, leave uploads blocked and investigate.

Do not run `docker compose down -v` during routine maintenance or rollback;
it deletes the signature volume (and may delete other project volumes).

### Package inventory

Inspect package versions with:

```bash
docker compose exec clamav-icap cat /opt/clamav-icap/packages.tsv
```

See [maintenance and security reviews](maintenance.md) for recurring
operational and dependency review.

## References

- [ClamAV configuration](https://docs.clamav.net/manual/Usage/Configuration.html)
- [Ubuntu 26.04 clamd.conf manual](https://manpages.ubuntu.com/manpages/resolute/man5/clamd.conf.5.html)
- [C-ICAP virus_scan configuration](https://github.com/c-icap/c-icap-modules/blob/master/services/virus_scan/virus_scan.conf)
- [C-ICAP clamd module configuration](https://github.com/c-icap/c-icap-modules/blob/master/services/virus_scan/clamd_mod.conf)
- [Oracle ORDS documentation](https://docs.oracle.com/en/database/oracle/oracle-rest-data-services/)

The upstream development branch may differ from Ubuntu's packaged module;
live integration tests are the compatibility gate.
