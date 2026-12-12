# Security policy

This project is a malware-scanning component, not a complete upload-security
boundary. A clean antivirus response does not prove a file is safe. Use
application-level authorization, size and type policies, quarantine and
sandboxing as appropriate. Never treat errors, unscanned objects or missing
verdicts as clean. Do not expose unauthenticated ICAP to untrusted networks.

Before deploying, run the tests and verify actual ORDS/APEX handling of clean,
malicious, oversized, encrypted, unsupported and partially scanned objects,
unavailable scanner, stale definitions and timeouts.
Review the [deployment release gate](docs/deployment.md#mandatory-upload-policy-production-release-gate).
Keep the image, signatures  and host patched; monitor unhealthy states.

The optional [Oracle APEX plug-in](apex/plugin/README.md) changes error
presentation only; it does not enforce antivirus scanning or upload
authorization. Use the [diagnostic application](apex/test-app/README.md) only
in a controlled non-production environment. Redact sensitive upload content,
session identifiers and other private data before sharing diagnostic reports.

For vulnerabilities in this repository, use GitHub's private vulnerability
reporting feature if enabled, or contact the repository maintainer privately.
Do not disclose live customer data, files or credentials in issue reports.
