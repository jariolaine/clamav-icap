# Verification status

[Back to README](../README.md)

## Local validation

The unit suite covers configuration validation and environment isolation,
ICAP verdict parsing and preview framing, signature freshness, and health-check
scheduling and failure handling. Run the unit suite, Bash syntax checks and
other static checks using the [testing guide](testing.md).

## Oracle APEX integration validation

The optional APEX components have separate verification requirements:

| Validation | Scope |
| --- | --- |
| Node.js regression tests | Simulated browser behavior and rejection handling |
| Distribution consistency tests | Source, standalone SQL and APEXlang export consistency |
| APEXlang validation | Export validity for the target APEX environment |
| Live APEX testing | Actual native API, item and notification behavior |
| Live ORDS and scanner testing | Actual upload acceptance and rejection |

Use the [testing guide](testing.md#oracle-apex-tests), [plug-in guide](../apex/plugin/README.md)
and [test application guide](../apex/test-app/README.md). Record the tested
APEX and ORDS versions and live acceptance results for each release. Passing
simulated tests or displaying an error is not proof of antivirus enforcement.

## Deployment validation

The full Docker integration and operations suites, CI/security workflows and
actual ORDS/APEX upload acceptance tests must be validated for the release and
intended deployment. Static checks do not validate Docker Compose runtime
semantics or the behavior of the installed scanner binaries. Upstream
configuration documentation may differ from packaged C-ICAP modules.

Review GitHub Actions results and security reports for both architectures,
plus the published index digest, child manifest digests and attestations for
the release revision. See [releasing](releasing.md).
Validate the scanner on each supported platform, including archive and
size-limit cases, service recovery, signature freshness and resource usage.
Test the actual
ORDS/APEX upload outcome when the scanner is healthy, unavailable or unable to
complete a scan. See the [mandatory upload policy](deployment.md#mandatory-upload-policy-production-release-gate).

A successful self-test or CI run is not proof of complete fail-closed behavior
or production readiness. Keep uploads blocked or quarantined until the
application-level acceptance policy is verified.
