# Testing and release validation

[Back to README](../README.md)

## Common development commands

Run these commands from the repository root on native AMD64 or ARM64 Linux.
Install GNU Make, Bash, Python 3, Node.js 24 LTS, actionlint, ShellCheck,
Docker Engine with Compose v2 and Buildx, curl, tar, SHA-256 tooling and zip.
The Python and JavaScript suites have no package-manager dependencies.
The development commands never push images or modify GitHub releases.

| Command | Purpose |
| --- | --- |
| `make help` or `make` | List targets; no Docker or network activity. |
| `make lint` | actionlint, Bash syntax and ShellCheck. |
| `make test-unit` | Python unit, release-policy, security-tooling, metadata and development-runner tests. No Docker or network. |
| `make test-apex` | JavaScript behavior and distribution/export consistency (Node.js 24). |
| `make test-compose` | All Compose model combinations; no service startup. |
| `make test` | Python, APEX and Compose tests. |
| `make check` | Lint, all local non-service tests and the synthetic runtime-only build-context check. |
| `make build` | Pull/rebuild and inspect a native `clamav-icap:dev-ci` image. |
| `make smoke` | Build and start an isolated scanner; health wait and clean/EICAR probe. |
| `make integration` | Fresh isolated scanner; smoke probe plus full ICAP and destructive recovery/persistence tests. |
| `make scan` | Fresh native image, checksum-verified Trivy and the same blocking security policy as CI. |
| `make ci` | `make check` followed by `make build` (local ordinary PR tier). |

`make check` needs local Docker tooling for the model and synthetic context
checks, but does not start the scanner or pull a base image. No credentials
are needed for the mocked Python release and security-policy tests.

### Install actionlint

Use actionlint 1.7.12 to match the CI pin. If already installed on PATH, simply
run `make lint-workflows`. On native Linux AMD64, install the same archive
verified by CI into a user-owned directory (no sudo needed):

```bash
(
  set -euo pipefail
  work=$(mktemp -d)
  trap 'rm -rf -- "$work"' EXIT
  archive="$work/actionlint.tar.gz"
  curl --fail --silent --show-error --location --retry 3 \
    https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_amd64.tar.gz \
    --output "$archive"
  printf '%s  %s\n' 8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8 "$archive" | sha256sum --check
  tar -xzf "$archive" -C "$work" actionlint
  mkdir -p "$HOME/.local/bin"
  install -m 0755 "$work/actionlint" "$HOME/.local/bin/actionlint"
)
```

On ARM64, select the matching Linux ARM64 archive from the
[actionlint release](https://github.com/rhysd/actionlint/releases/tag/v1.7.12)
and independently verify its published checksum before installing it.
The AMD64 checksum above must not be used for an ARM64 archive. Update the
version and checksum in this guide and CI together.

```bash
export PATH="$HOME/.local/bin:$PATH"
make check
# Or select a specific already-installed binary:
make check ACTIONLINT="$HOME/.local/bin/actionlint"
```

### Native build and isolated scanner tests

`PLATFORM` defaults to the host's Linux architecture. Explicit values must
match the host and Docker server; no emulated build is treated as native.
For example, on an AMD64 development host:

```bash
make build PLATFORM=linux/amd64
make smoke
make integration
make scan
```

Use a dedicated **local development Docker daemon**, not a production host.
The commands reject non-Unix Docker endpoints and a mismatched native
architecture. Docker socket access is privileged. Local image metadata uses
`dev` and `unknown`; the PR build supplies the actual checked-out commit and
repository URL. Build/scan failures propagate, and no existing deployment
image tag is reused by the disposable test commands.

Smoke and integration select the base and publishing Compose files explicitly
and start a uniquely tagged image built by Buildx. They ignore the caller's
deployment-specific `.env`, Compose project/file variables and scanner/ICAP
settings. The project name, volume, test image tag and free loopback port are
chosen per invocation. Both use a fresh database and wait up to 1,500 seconds
for startup health, so allow time and network access for signature downloads.
The full integration suite also requires `zip` and sets 1 MiB file and 2 MiB
scan limits to exercise protective limit behavior. It deliberately kills and
restarts processes and recreates the disposable container.

The runner prints the disposable project, image tag and private temporary
report directory. It records Compose status and logs and runs `docker compose
down -v` for its own project on success or failure after attempting startup.
A forced kill or unavailable Docker daemon can prevent cleanup; investigate
the printed project name before removing any remaining resources. Test image
tags and reports are intentionally retained for debugging. After reviewing
them, remove the exact disposable tag with `docker image rm TAG` (replace
`TAG` with the printed development tag) and delete only its report directory.
Never use a global prune or delete production volumes as a test cleanup step.

The limit suite expects an explicit blocked ICAP response. If the installed
module instead passes the object or returns an ambiguous error, the suite must
fail; do not weaken the assertion to make it green. The operations suite kills
clamd and freshclam to verify named supervisor-triggered restarts, verifies
actual log prefixes and a blocked EICAR request claiming to be a routine
health check in both normal and debug modes. It checks routine access filtering,
raw file retention, probe success output and unmarked clean scan visibility.
It tests graceful shutdown, checks that the signature volume survives container
recreation, restores the original debug mode and rejects malformed settings.
Unit tests exercise log filtering, output forwarding, exit status, signal
handling and debug/health setting validation.
Additional acceptance testing: RAR archives, encrypted PDF, malformed archives,
scan timeouts, temporarily unresponsive engine, stale signatures, signature
reload under load, resource exhaustion, graceful shutdown, and the actual
ORDS/APEX upload outcome for every case. These require real binaries/fixtures
and are not claimed as executed.

## Repository structure and OCI metadata

The root Dockerfile uses explicit file copies and a deny-by-default
`.dockerignore`. The `config/` directory contains the runtime configuration;
`scripts/` contains both runtime programs and host-only CI/release helpers.
The Docker build context permits only the explicitly listed scanner inputs and
the Dockerfile. Tests, APEX exports, docs, local environment files, private
keys and generated reports must stay outside the runtime image. When adding a
runtime file, update the Dockerfile, allowlist and repository tests together.
APEX source and intentional distribution exports remain in Git.

The repository unit tests validate those rules, the image metadata contract and
the exact Linux AMD64/ARM64 OCI index descriptors. The separate Docker context
test builds a synthetic `FROM scratch` fixture and inspects its exported
filesystem. It uses no real secrets or external base image. A normal local
build uses `version=dev` and `revision=unknown`; the native branch/PR build
supplies the actual checked-out commit. To check a local source build:

```bash
docker compose -f docker-compose.yml -f docker-compose.build.yml build --pull
docker image inspect clamav-icap:local --format '{{json .Config.Labels}}' | \
  python3 -B scripts/image_metadata.py verify-labels --version dev --revision unknown
```

The stable release builds use the validated release version and full commit
SHA, as described in [releasing](releasing.md).

## Oracle APEX tests

From the repository root, run the dependency-free JavaScript regression and
export consistency tests using Node.js 24 LTS (the version line used in CI):

```bash
make test-apex
```

These tests cover native submission tracking, ORDS rejection matching,
page-level and inline errors, concurrent Ajax safeguards, diagnostic observer
behavior and consistency of the JavaScript, PL/SQL and key plug-in metadata
across source and exports. They simulate browser behavior; they do not run
Oracle APEX or ORDS.

Validate the APEXlang export in a development workspace and follow the live
acceptance checks in the [test application guide](../apex/test-app/README.md).
See the [plug-in guide](../apex/plugin/README.md) for component configuration
and source maintenance. Neither simulated nor presentation tests replace the
[mandatory upload policy](deployment.md#mandatory-upload-policy-production-release-gate).

## GitHub Actions

CI and security jobs use native GitHub-hosted `ubuntu-26.04` (AMD64) and
`ubuntu-26.04-arm` (ARM64) runners and read-only repository permissions.
The unit/static job runs on AMD64. The [release workflow](releasing.md) has
additional job-scoped permissions for GHCR and attestations. Action references
use full commit SHAs with release comments;
Dependabot proposes weekly GitHub Actions and Docker dependency updates.
Review those updates rather than automatically merging them. Check the
ARG-based Ubuntu image default manually if Dependabot cannot resolve it.

CI uses `make check` for Python unit, APEX regression and distribution consistency, Bash,
ShellCheck, Compose, repository and OCI metadata, Docker context, release-policy,
security-tooling and actionlint checks on branch pushes,
pull requests and manual dispatch. Tag pushes do not trigger this workflow. The APEX suite runs once in the unit/static job using Node.js 24 LTS.
The actionlint 1.7.12 archive is verified against its published SHA-256 checksum
before execution. Its temporary runner-label
exceptions are limited to the two Ubuntu 26.04 runner labels; update the
version and checksum together.
CI validates all Compose file combinations. Native integration jobs use the
source-build override, not the published image, and select the publishing
override explicitly for host-side tests. After unit checks succeed, pull
requests and non-main pushes use `make build` with the same explicit OCI Buildx exporter as the
release builds on both native architectures, checking the label values and
architecture without starting the scanner or pushing to a registry. Default-branch
pushes and manual dispatch instead build and run the full integration/operations
suite on both architectures. The stable aggregate `CI required` runs for every
CI event and requires the unit job and the intended tier to succeed, with only
the other tier intentionally skipped. Unexpected skips, failures and
cancellations do not satisfy the gate. The default branch is taken from
repository context. The old `build` check delegates to `CI required` during
branch-protection migration; require `CI required` after the transition.
A green PR check is a build gate, not evidence that the full main integration
tier has passed. Superseded runs are cancelled. Architecture-specific container diagnostics are uploaded
for seven days and the disposable deployment is removed even if a test fails
(subject to runner availability and timeouts).
Cold CI runners can hit ClamAV CDN limits. Use a compliant internal mirror or a
persistent runner/database cache if necessary.

## Container security scanning

The security workflow runs on main pushes, relevant pull requests, weekly
(Monday 04:15 UTC) and on manual dispatch. Every such run builds a fresh image
from the current source, refreshes the base image and scans native AMD64 and
ARM64 images. It does not publish images, start the scanner service, download
ClamAV signatures or use registry write credentials. The path-filtered security
workflow is separate from the always-emitted branch-protection `CI required`
check; review both security architecture jobs before merging runtime changes.

Scheduled and manually dispatched runs additionally resolve the public
`ghcr.io/jariolaine/clamav-icap:latest` index once. Each native job pulls the
corresponding immutable Linux platform manifest digest selected from that index,
verifies its architecture and scans the local image. Missing or duplicate
platforms, missing latest, and registry errors fail the published-image phase
rather than being treated as a clean scan. This project already publishes
images; no first-release skip is used. Published-image findings may differ from
freshly rebuilt images, especially when an older release contains a dependency
that has since been fixed in source.

### Scan policy

Both security and release workflows use `scripts/install-trivy.sh` (Trivy
v0.77.0) and `scripts/scan-container.sh`. The installer verifies the SHA-256
of the upstream checksums file and the matching Linux architecture archive
before executing the binary. Update the version, checksum pin, installer tests
and this documentation together when upgrading Trivy.

Each scan uses only a local Docker image and a fresh private cache. The first
scan obtains a current vulnerability database; later report and blocking scans
reuse that database, not a cross-run cache. The scanner records the image ID
and rejects a changed local image identity or missing reports.

| Report | Contents |
| --- | --- |
| `image-id.txt` | Local Docker image identity |
| `sbom.cdx.json` | CycloneDX SBOM |
| `vulnerabilities.json` | All severities, including unfixed findings |
| `fixable-high-critical.txt` | Blocking vulnerability report (HIGH/CRITICAL with fixes) |
| `registry-digests.txt` | Published index and platform digests (published scans only) |

A fixable HIGH/CRITICAL finding fails the job. Scanner or database errors,
missing expected reports and malformed JSON also fail closed. Reports are
uploaded even after failures where available and retained for 30 days:
`refreshed-image-reports-amd64`, `refreshed-image-reports-arm64` and (on
schedule/manual runs) `published-image-reports-amd64` and
`published-image-reports-arm64`. A build failure may prevent report creation.
Review unfixed findings separately; a green gate is not proof of a
vulnerability-free image. Pin the base-image digest under your release process;
the default tag is mutable.

### Local security scan

From the repository root, with a local native Docker daemon running:

```bash
make scan
```

The runner builds with `--pull`, verifies the image's platform and OCI labels,
installs checksum-verified Trivy and invokes the same scan script as CI.
Review the printed report directory's `security/` subdirectory even when
the gate fails. No scanner service or production volumes are needed.
For an already published immutable image rather than a new source build,
use the [deployed-image scan procedure](maintenance.md#scan-a-deployed-immutable-image).

## Release validation

Stable release publication first verifies the stable release tag, exact
default-branch commit ancestry and the successful full CI tier on that exact
commit. It then runs the APEX suite once against the release revision, before
either native build starts. It repeats scanner unit,
integration, recovery and vulnerability checks for each platform, with the
publishing override enabled for host-side tests (without the source-build
override). Both native builds must succeed and the pushed manifests must
match their tested local image identities before the index is assembled,
attested and promoted to release tags. Fixed aliases cannot be overwritten
with different digests. See
[releasing](releasing.md) for registry permissions and release procedures.

See also the [deployment release gate](deployment.md#mandatory-upload-policy-production-release-gate) and [verification status](verification.md).
