# Testing and release validation

[Back to README](../README.md)

Host-side tests use standard-library Python (no pip dependencies). The Compose
model suite also requires Docker Compose v2.

```bash
python3 -m unittest discover -s tests -p test_unit.py -v
python3 -B -m unittest discover -s tests -p 'test_release*.py' -v
python3 -B -m unittest discover -s tests -p test_security.py -v
python3 -B -m unittest discover -s tests -p test_repository.py -v
python3 -B tests/check_build_context.py  # requires Docker Buildx
python3 tests/test_compose.py
for script in scripts/*.sh tests/*.sh; do
  bash -n "$script"
done
shellcheck -x scripts/*.sh tests/*.sh  # if installed
```

The release policy suite verifies event-specific required CI outcomes, exact
default-branch workflow-run selection (including pagination and reruns),
platform manifest identity for both Docker image stores, and fail-closed fixed
registry alias promotion using mocked API and registry responses. It requires
no credentials, Docker or network access. The security tooling tests use
mocked Docker, Trivy and download commands; they validate architecture selection,
checksum rejection, the blocking policy, report completeness and failure
propagation without downloading a scanner or vulnerability database.

The Compose model suite checks all four file combinations, verifies that bind
variables cannot publish ports by themselves, and tests defaults and custom
settings without creating containers. For the host-side ICAP suite, start a
healthy disposable container with the publishing override selected:

```bash
python3 tests/test_integration.py  # install zip for encrypted ZIP fixture
# For a different mapped endpoint: ICAP_HOST=127.0.0.1 ICAP_PORT=2344 python3 tests/test_integration.py
```

To validate limit behavior, use a **disposable** deployment with small limits.
Do not run this against the production scanner. Use a separate Compose project
and free localhost port to avoid conflicts. Run the operations suite only with
a single disposable scanner replica and keep the same file selection for all
commands. The example uses the default localhost port and expects it to be free.

```bash
export COMPOSE_PATH_SEPARATOR=:
export COMPOSE_FILE=docker-compose.yml:docker-compose.build.yml:docker-compose.publish.yml
export COMPOSE_PROJECT_NAME=clamav-icap-test
export CLAMAV_ICAP_BIND_ADDRESS=127.0.0.1 CLAMAV_ICAP_BIND_PORT=1344
export ICAP_HOST=127.0.0.1 ICAP_PORT=1344
export CLAMAV_ICAP_RESTART_POLICY=unless-stopped
docker compose build --pull
CLAMAV_ICAP_MAX_FILE_SIZE=1M CLAMAV_ICAP_MAX_SCAN_SIZE=2M \
  docker compose up -d --no-build --pull never --force-recreate --wait --wait-timeout 1500
TEST_FILE_LIMIT_BYTES=1048576 TEST_SCAN_LIMIT_BYTES=2097152 \
  python3 tests/test_integration.py
CLAMAV_ICAP_MAX_FILE_SIZE=1M CLAMAV_ICAP_MAX_SCAN_SIZE=2M \
  ALLOW_DESTRUCTIVE_TESTS=yes bash tests/test_operations.sh
# Only for this disposable test project:
docker compose down -v
```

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
node --test apex/plugin/tests/*.test.cjs apex/test-app/tests/diagnostics.test.js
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

CI runs Python unit, APEX regression and distribution consistency, Bash,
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
requests and non-main pushes use the same explicit OCI Buildx exporter as the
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

From the repository root, with Docker running:

```bash
work=$(mktemp -d)
bash scripts/install-trivy.sh "$work/trivy-bin"
docker buildx build --pull --load --file Dockerfile --tag clamav-icap:security .
bash scripts/scan-container.sh "$work/trivy-bin/trivy" clamav-icap:security "$work/reports"
```

Review the reports under `$work/reports`, even when the last command exits
nonzero. Use a new report directory for every scan; the script refuses to
overwrite prior reports. No scanner service or production volumes are needed.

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
