# Maintenance and security reviews

[Back to README](../README.md)

This guide covers ongoing maintenance of the repository, published images and
deployed scanner. See [contributing](../CONTRIBUTING.md) for development
checks and [releasing](releasing.md) for the controlled release procedure.

## Review cadence

| When | Review |
| --- | --- |
| Continuously / during operations | Scanner health, signature age, update failures, scan errors, resource use and application upload enforcement. |
| Weekly | Dependabot proposals, scheduled vulnerability reports for freshly rebuilt and published images, upstream security advisories and unresolved findings. |
| Before every release | Exact main CI, native candidate integration and security gates, release version/metadata, APEX distribution consistency, and tag/attestation verification. |
| Before every deployment or rollback | Intended image digest, compatible Compose/configuration, current security findings, backups, actual ORDS/APEX acceptance and safe recovery. |
| Periodically and after access changes | Repository/tag protection, package access, Actions permissions, reporting channel, secrets and artifact retention. |

The existing security workflow runs every Monday at 04:15 UTC (subject to
GitHub scheduling delays), on main pushes, relevant pull requests and manual
dispatch. The [testing guide](testing.md#container-security-scanning) explains
which runs scan the public latest image by immutable digest and how to inspect
the 30-day report artifacts. A passing fresh build scan does not clear
findings in an older deployed image. Review the digest actually running in
each deployment, not just `latest`.

## Dependency and tool updates

- Review weekly Dependabot PRs for GitHub Actions and the root Dockerfile.
  Confirm the action release and full commit pin; do not merge on a version
  comment alone.
- Verify the ARG-based Ubuntu base image manually if Dependabot cannot resolve
  it. A mutable base tag is not a reproducible snapshot; pin a reviewed
  digest when the release process requires reproducibility and refresh it
  deliberately. Review packaged ClamAV/C-ICAP compatibility as well as security.
- Update the pinned actionlint (CI and local installation instructions) and Trivy
  version, upstream checksum, related
  tests and documentation together. Review Node/Python and runner updates for
  actual compatibility. Do not fetch unverified scripts or binaries in CI.
- Run `make check` and `make build` for routine changes; run `make integration`
  and `make scan` for runtime/dependency changes on dedicated native development
  hosts. Confirm the full CI tier and scan on both architectures. Do not treat
  a local single-platform result as release approval.
- Rebuild, test and scan both architectures with the current source. Update
  upstream packages rather than deleting used functionality or weakening
  policy merely to hide findings. The removed Pebble utility is not used by
  this scanner's supervisor.
- For APEX changes, follow the [plug-in export instructions](../apex/plugin/README.md)
  and [test application guide](../apex/test-app/README.md). Verify independent
  component versions, exported SQL, JavaScript and APEXlang copies.

## Responding to vulnerability findings

1. Identify the affected platform, package/library, installed version,
   vulnerability, fix availability and exact image digest. Distinguish the
   refreshed-build report from the published-image report.
2. Review upstream advisories and exposure in the actual deployment.
   Prioritize all fixable HIGH and CRITICAL findings (the automated gate)
   and review unfixed findings and other severities for operational risk.
3. If a fix exists, prepare a focused PR, test both architectures and publish
   a new validated release; never move a fixed tag or silently replace an
   existing release digest.
4. If there is no fix or a finding is disputed, record the finding-specific
   rationale, affected digest, exposure, mitigation, owner, approval and
   expiration/review date. No blanket ignore rules. A documented review does
   not bypass the automated gate; changes to policy require a separately
   reviewed change. Consider keeping upload access blocked if no safe
   deployment or mitigation exists.
5. For a deployed pinned image that is not the public latest, pull and scan
   its exact platform or index reference separately in a development
   environment using the [local security scan](testing.md#local-security-scan)
   tooling and a new report directory. Verify the architecture and digest;
   do not start a production scanner for this check.
6. Coordinate disclosure through [SECURITY.md](../SECURITY.md). For
   compromised credentials, revoke or rotate and investigate exposure;
   retiring a tag or deleting a file does not revoke a credential.

### Scan a deployed immutable image

For an older pinned deployment that is not covered by the public latest scan,
select the platform manifest digest from the verified index using
[release verification](releasing.md#image-tags-and-verification). On a matching
native development host, use the existing scanner scripts without rebuilding
or starting the service:

```bash
PLATFORM=linux/amd64  # use linux/arm64 on a native ARM64 host
IMAGE=ghcr.io/jariolaine/clamav-icap@sha256:REPLACE_WITH_VERIFIED_PLATFORM_DIGEST
# Replace the digest placeholder and verify it against the release index first.
docker pull --platform "$PLATFORM" "$IMAGE"
docker image inspect "$IMAGE" --format '{{.Os}}/{{.Architecture}}'
# Confirm the displayed platform matches the intended platform before scanning.
work=$(mktemp -d)
bash scripts/install-trivy.sh "$work/trivy-bin"
bash scripts/scan-container.sh "$work/trivy-bin/trivy" "$IMAGE" "$work/reports"
```

Record the index and child digest with the scan evidence, retain the reports
even if the gate fails, and repeat on the other architecture when that platform
is deployed. Do not copy real credentials or raw deployment data into reports.

## Registry and repository hygiene

- Review local disposable test reports and image tags after each maintenance
  session. Remove only the printed, no-longer-needed unique development tags
  and report directories; do not prune shared Docker resources or production
  signature volumes. Retain approved evidence when needed for a review.

- Retain validated release index digests, child manifests and associated
  attestations for supported and deployed versions. Keep rollback references
  until their deployments have migrated or retention has been approved.
- Review candidate tags left by release runs. Multiple tags can reference the
  same package version or manifests; deleting a GHCR package version can
  remove more than an obsolete candidate tag. Inspect references, dependencies
  and active deployments before any cleanup. Do not delete release versions
  or tags as part of normal branch cleanup.
- Preserve public read access for the intended GHCR package and ensure
  publication permission is limited to trusted workflows. Review tag rules,
  immutable releases, main branch protection and the `CI required` check,
  default read-only Actions permissions and full-SHA action restrictions.
- Enable Dependabot alerts/security updates, secret scanning and push
  protection, and private vulnerability reporting where available. Review
  relevant security alerts and evaluate code scanning as appropriate. These
  are repository settings, not enabled by committing documentation.
- Archive approved, redacted release verification evidence and required
  diagnostics before CI artifacts expire; do not rely on a future rolling
  tag or short-lived artifact to identify a deployed release.

## Operating the scanner

Keep the same Compose project and signature volume across routine upgrades;
use the [digest-pinned upgrade and rollback procedure](deployment.md#upgrading-and-rolling-back).
Do not delete the database volume to work around an update error. Monitor the
loaded daily signature age and self-test status using
[health diagnostics](health-checks.md); investigate CDN or upstream update
errors and avoid restart/download loops.

Protect raw scanner logs, audit exports and diagnostic recordings. Follow
[logging and retention](logging.md) for the limits of local records and
redaction guidance. Keep the host, container engine, network controls and
ORDS/APEX installation patched independently of the scanner image. Review
memory, temporary disk, concurrency and PID limits against measured workload
and test degraded conditions in a disposable environment. Keep uploads blocked
or inaccessible in quarantine whenever required acceptance checks fail.
