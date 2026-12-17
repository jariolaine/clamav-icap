# Testing and release validation

[Back to README](../README.md)

Host-side tests use standard-library Python (no pip dependencies). The Compose
model suite also requires Docker Compose v2.

```bash
python3 -m unittest discover -s tests -p test_unit.py -v
python3 -B -m unittest discover -s tests -p 'test_release*.py' -v
python3 tests/test_compose.py
bash -n scripts/entrypoint.sh
bash -n tests/test_operations.sh
shellcheck scripts/entrypoint.sh tests/test_operations.sh  # if installed
```

The release policy suite verifies event-specific required CI outcomes, exact
default-branch workflow-run selection (including pagination and reruns),
platform manifest identity for both Docker image stores, and fail-closed fixed
registry alias promotion using mocked API and registry responses. It requires
no credentials, Docker or network access.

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
ShellCheck, Compose, release-policy and actionlint checks on branch pushes,
pull requests and manual dispatch. Tag pushes do not trigger this workflow. The APEX suite runs once in the unit/static job using Node.js 24 LTS.
The actionlint 1.7.12 archive is verified against its published SHA-256 checksum
before execution. Its temporary runner-label
exceptions are limited to the two Ubuntu 26.04 runner labels; update the
version and checksum together.
CI validates all Compose file combinations and uses the source-build override,
not the published image. Native integration jobs select the publishing override
explicitly for host-side tests. After unit checks succeed, pull requests and non-main
pushes build both native Docker images without starting them. Default-branch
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

The security workflow runs weekly, on main pushes and on manual dispatch. It
refreshes the base image on each architecture, exports a CycloneDX SBOM per
platform, reports all vulnerability severities including unfixed findings,
and fails on fixable high/critical
vulnerabilities. It installs Trivy once and reuses it for subsequent scans,
without cross-run Trivy caches. Reports are uploaded even when the vulnerability
gate fails and retained for 30 days. Missing reports fail the workflow. Review
unfixed findings separately; a green gate is not proof of a vulnerability-free
image. Pin the base-image digest under your release process; the default tag is
mutable.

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
