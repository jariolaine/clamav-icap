# Security policy

ClamAV ICAP is a malware-scanning component for Oracle ORDS, APEX and other
trusted ICAP clients. It is not a complete upload-security boundary, and a
clean antivirus verdict cannot prove that a file is safe.

## Supported versions

| Component or version | Security support |
| --- | --- |
| Latest successfully published stable container release | Best-effort security fixes and dependency updates in new releases |
| Older container releases | No routine backports; upgrade to a reviewed, verified release |
| Default branch, development builds and pre-releases | Development and validation only; not supported production release images |
| Oracle APEX plug-in and test application | Best-effort fixes for the current distributed components targeting APEX 26.2; component versions are independent of container versions |

See the [release history](https://github.com/jariolaine/clamav-icap/releases) and
[release verification guide](docs/releasing.md#image-tags-and-verification).
A release being marked Latest does not establish that its image was published,
that it is current against today's vulnerability database, or that it is
suitable for your deployment. Existing immutable releases will not be rebuilt
in place to fix vulnerabilities. A fix is distributed in a new reviewed release.

## Reporting a vulnerability

Report suspected security vulnerabilities privately, including scanner bypasses,
misleading clean verdicts, fail-open upload behavior attributable to this
project, privilege-boundary failures, unsafe logging, compromised images or
release automation, and vulnerabilities in the distributed APEX components.

1. Use [GitHub private vulnerability reporting](https://github.com/jariolaine/clamav-icap/security/advisories)
   (repository **Security → Advisories → Report a vulnerability**), when enabled.
   See [GitHub's reporting instructions](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately).
2. If private reporting is unavailable, contact the repository maintainer
   privately using an available contact method on the GitHub profile. If no
   private channel is available, open a **non-sensitive** issue requesting a
   private reporting channel; do not describe the vulnerability publicly.
3. Include the affected release, image digest and architecture, relevant
   package or APEX component version, synthetic reproduction steps, expected
   and actual outcome, impact and any known mitigation. Include only sanitized
   logs or minimal harmless fixtures. Do not send live customer data, actual
   malicious files, credentials, signing keys, tokens, private URLs, session
   identifiers or unredacted diagnostics.
4. Test only systems you own or are authorized to assess. Coordinate disclosure
   with the maintainer; avoid public exploit details while a fix is being
   investigated.

Ordinary non-security bugs and feature requests can be reported in
[GitHub Issues](https://github.com/jariolaine/clamav-icap/issues). Reports
of upstream ClamAV, C-ICAP, Ubuntu, ORDS or APEX vulnerabilities may also need
to go to the corresponding upstream maintainer; identify the affected
component without exposing private data.

### Response expectations

This is a best-effort open-source maintenance policy, not a support contract.
The maintainer aims to acknowledge private reports within seven calendar days,
triage affected versions and impact, communicate the next steps, and coordinate
a fix or mitigation and disclosure when practical. Response and resolution
times depend on severity, available information, upstream fixes and maintainer
availability; there is no guaranteed service-level agreement.

## Deployment security and limitations

- Apply application-level authorization, file-type and hard per-file size
  policies, quarantine and isolation as appropriate. Never treat errors,
  unscanned objects, stale signatures or missing/ambiguous verdicts as clean.
- ICAP has no authentication or encrypted transport in the shipped
  configuration. Keep TCP 1344 on a trusted private network; publish only to
  the required trusted interface if a host port is necessary. Do not expose
  the native ClamAV socket to external clients.
- The supervised scanner and health checks reduce some failure risks; Docker
  health is not an upload-access control. An unhealthy scanner can still
  accept connections, and Docker does not restart a container solely because
  it becomes unhealthy.
- The optional [Oracle APEX plug-in](apex/plugin/README.md) changes error
  presentation only. It does not enforce antivirus scanning, authorization or
  rejection. Use the [diagnostic application](apex/test-app/README.md) only in
  a controlled non-production environment.
- Before deployment, verify real ORDS/APEX handling of clean, infected,
  oversized, encrypted, unsupported and partially scanned objects, unavailable
  scanner, stale definitions and timeouts. Follow the
  [mandatory upload policy](docs/deployment.md#mandatory-upload-policy-production-release-gate)
  and [acceptance checklist](docs/verification.md).

## Container and supply-chain security

The [testing guide](docs/testing.md#container-security-scanning) defines the
current vulnerability gate: fixable HIGH and CRITICAL findings fail the scan;
all severities and unfixed findings are reported. Scanner, database and report
failures also fail the gate. Review unfixed high-severity risks separately;
lack of an upstream fix does not imply acceptability. Do not suppress findings
to obtain a passing check. Any justified exception must identify the finding,
exposure, mitigation, owner, approval and expiration/review date.

Stable releases test and scan the exact platform candidates, verify the
registry digests, and publish provenance/SBOM attestations and an attested OCI
index. Verify the intended release and pin its digest. An attestation or
successful scan does not establish the absence of vulnerabilities or
application-level fail-closed behavior.

Keep the image, signatures, Docker host and ORDS/APEX patched; review the
[maintenance guide](docs/maintenance.md). If a credential or signing key is
exposed, revoke or rotate it promptly, review access and distribution, and
investigate the incident. Removing the value from the latest Git revision alone
does not revoke it. Keep sensitive operational details out of public reports.
