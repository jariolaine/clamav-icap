# Verification and deployment acceptance

[Back to README](../README.md)

A passing build, vulnerability scan, attestation, Docker health check or
simulated APEX test is evidence for its own scope only. None establishes that
the application's upload policy is fail-closed. Verification is specific to
the source revision, image digest, architecture, packaged module versions,
configuration and intended ORDS/APEX deployment.

## Automated validation scope

| Check | What it verifies | What it does not verify |
| --- | --- | --- |
| Python unit and repository tests | Configuration validation, ICAP verdict parsing/preview framing, freshness, health scheduling, release and security tooling, metadata/ignore rules | Actual installed daemon behavior |
| Compose model and Docker context checks | Supported file combinations, defaults, host port opt-in, restricted runtime build context | Deployed network/access policy |
| APEX Node.js regression and distribution tests | Simulated native submission and notification behavior, source/export consistency | Live APEX API behavior or ORDS enforcement |
| Native PR builds | AMD64/ARM64 image build and metadata validation | Full integration or deployed upload behavior |
| Main/manual integration tier | Healthy disposable scanner, clean/EICAR, archive and limit behavior, recovery and persistence | Application-side storage/rejection or all formats/failures |
| Security scan and release gates | Exact candidate identity, fixable HIGH/CRITICAL policy, all-severity report and SBOM | No vulnerabilities; suitability for a particular deployment |
| OCI index and provenance/SBOM attestations | Published digests, platform descriptors, metadata and source/release evidence | Complete runtime or application security |

See [testing](testing.md) for the exact commands and tier selection, and
[releasing](releasing.md) for immutable image verification. Review the
actual workflow results for the intended source and digest; this page does
not assert that any current release or deployment has passed all checks.

## Application acceptance checklist

Complete the following with the intended ORDS/APEX versions, scanner image
digest, resource limits and network configuration. Use the actual upload
path, not only direct ICAP requests. Run failure and resource-exhaustion tests
in a separate, authorized non-production deployment with representative
synthetic data. Use the official harmless EICAR test fixture, never live
malware or customer uploads. Verify that rejected data cannot be retrieved
through application storage, not merely that the UI reports an error.

| Case | Required application outcome |
| --- | --- |
| Valid clean file and supported clean archive | Accepted only after successful complete scan, if otherwise permitted by application policy |
| EICAR and EICAR-containing ZIP, nested ZIP, TAR.GZ | Rejected or inaccessible in quarantine; no accepted file or usable record |
| Generic/unknown MIME and other supported archives (including RAR) | No bypass based on MIME; confirm successful full scan or reject/quarantine |
| Password-protected archive, encrypted document, unsupported or corrupt format | Rejected/quarantined when a complete successful scan cannot be established |
| File beyond configured per-file maximum | Rejected by the application/trusted ingress before scanning; enforce the hard per-file limit |
| Excessive expanded size, recursion depth, scan file count or temporary storage | No unscanned/partially scanned object accepted; fail closed |
| Engine failure, scanner unavailable, network interruption, timeout | Rejected/quarantined; no silently accepted upload |
| Stale signatures, missing/failed self-test or unhealthy scanner | Reject/block or keep uploads inaccessible until healthy and accepted again |
| Concurrent requests and resource pressure | Correct per-upload outcome; saturation or exhaustion cannot yield acceptance without successful scanning |
| Recovery, restart, signature update and graceful shutdown | No bypass during transitions; state remains usable and signatures fresh before reopening uploads |

The scanner's tests check installed module behavior on the intended platforms.
They cannot certify every archive format, parser limitation, upstream policy,
or failure path. For example, scanner limits are not universally equivalent
to upload rejection. Review the
[mandatory upload policy](deployment.md#mandatory-upload-policy-production-release-gate)
and do not assume an upstream default is fail-closed.

## Oracle APEX integration validation

The optional components have separate verification requirements:

- Run the [Node.js regression and distribution tests](testing.md#oracle-apex-tests)
  against the corresponding source, standalone SQL and exported application.
- Validate the APEXlang export in the target APEX environment using the
  [test application guide](../apex/test-app/README.md).
- Test native submission, page-level and inline error messages, translated
  messages, ordinary validation/HTTP errors, concurrent Ajax activity and
  the plug-in showcase using the [plug-in guide](../apex/plugin/README.md).
- Test live ORDS and scanner upload acceptance and rejection. Compare
  application receipts/storage before and after each test, with scanner and
  ORDS logs. An unchanged receipt count or successful error presentation
  alone is insufficient to establish enforcement.
- Record the actual APEX and ORDS versions and the independent plug-in
  version. The distributed components target APEX 26.2; do not infer
  compatibility with other versions without testing.

## Record the verification evidence

Record evidence privately where it contains deployment details. For each
release and intended deployment, record at least:

- Stable release tag, exact Git commit, verified OCI index digest and
  platform manifest digest(s); architecture, host/Docker/Compose and
  scanner package versions (see [package inventory](deployment.md#package-inventory)).
- Main CI run, release run and scan report references, verification of
  provenance/SBOM attestations, current vulnerability database results and
  any reviewed residual risks or mitigations.
- APEX/ORDS and plug-in versions, intended environment, Compose selection,
  validated scan limits, timeout/resource/network settings and signature age.
- Date, tester, each test case's expected and observed behavior, evidence of
  blocked/clean disposition at the application, outcome (PASS, FAIL, NOT
  TESTED or NOT APPLICABLE with justification), limitations, and approval.
- Backup/recovery plan and previous reviewed digest for rollback.

Keep artifacts needed for verification beyond CI retention. Redact sensitive
details before reporting results; see [SECURITY.md](../SECURITY.md) and
[logging](logging.md#protecting-diagnostic-data).

A NOT TESTED required case is not a pass. If any mandatory case fails or has
not been validated, keep uploads blocked or inaccessible in quarantine until
the issue is addressed and acceptance repeated. Verify the intended
production settings before enabling real uploads.
