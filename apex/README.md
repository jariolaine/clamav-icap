# Oracle APEX Integration

[Back to project README](../README.md)

This directory contains optional Oracle APEX components for applications using
native ORDS ICAP antivirus scanning.

## Components

| Component | Description |
| --- | --- |
| [ICAP Upload Error Handler](plugin/README.md) | Reusable Dynamic Action plug-in providing user-friendly native APEX error notifications when ORDS rejects an uploaded file. |
| [ICAP Upload Test and Diagnostics](test-app/README.md) | Self-contained APEXlang application with a diagnostic page and a preconfigured plug-in showcase. |

## Requirements

- Oracle APEX 26.2.
- Oracle REST Data Services with ICAP antivirus scanning configured.
- A working ICAP antivirus scanning service.

The plug-in can be installed independently; the test application includes a
preconfigured showcase page and a separate diagnostics page. No additional
plug-in installation is required in the test application. Neither component is
required to deploy or operate ClamAV–ICAP.

See the [deployment and security requirements](../docs/deployment.md) for ORDS
and scanner setup and the [testing guide](../docs/testing.md#oracle-apex-tests)
for automated and live validation.
