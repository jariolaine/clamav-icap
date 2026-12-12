# ICAP Upload Error Handler

[APEX integration overview](../README.md)

Oracle APEX 26.2 Dynamic Action plug-in that displays a friendly native APEX
error when ORDS rejects an uploaded file during antivirus scanning.

## Requirements

- Oracle APEX 26.2 (export format 26.2.2).
- ORDS PL/SQL Gateway with working ICAP antivirus scanning.
- Upload pages using Ajax page submission: **Reload on Submit: Only for Success**.

See the [deployment and security requirements](../../docs/deployment.md) for
ORDS scanner configuration and the production release gate.

## Installation

1. In App Builder, open the target application and import
   [`dist/dynamic_action_plugin_fi_jaris_icap_upload_error_handler.sql`](dist/dynamic_action_plugin_fi_jaris_icap_upload_error_handler.sql)
   as a plug-in. The JavaScript files are included.
2. Open **Shared Components > Component Settings > ICAP Upload Error Handler**.
   Configure **Error Message**, or retain its default value.
3. In Page Designer, open the Global Page (Page 0). Create a Dynamic Action with
   event **Page Load** and add a True action of type **ICAP Upload Error Handler
   [Plug-in]**. Enable **Fire on Initialization** if displayed. Leave
   **Affected Elements** empty for page-level errors, or configure the optional
   inline error below.
4. Remove any previous ICAP error-handler JavaScript references or initialization
   actions. Save and run the application.

For an existing installation, replace the plug-in, verify the component setting,
and retain the existing Page 0 action. Configure Affected Elements if desired.
No separate database procedure, JavaScript File URL, or Ajax callback is required.
Test dialog pages separately if they do not render the Global Page.

## Error Message

The plug-in has one required application-level attribute. It accepts either plain
text or the name of an APEX Text Message.

**Literal text (default):**

```text
The selected file was rejected by antivirus scanning. Please select another file.
```

**Text Message name:**

```text
ICAP_UPLOAD_REJECTED
```

To translate the message, create `ICAP_UPLOAD_REJECTED` in **Shared Components >
Text Messages** and add the required language versions. Set Error Message to that
name. **Used in JavaScript** does not need to be enabled: the render procedure
resolves the message with `APEX_LANG.GET_MESSAGE` in the current application
language. When the result matches the HTML-escaped, upper-case attribute value,
the original attribute is used as literal text, preserving its case and special
characters. Otherwise, the resolved Text Message is used. A missing message
key is therefore displayed literally. Use a distinct Text Message name to avoid
ambiguity when a translation equals the escaped, upper-case name.

## Optional inline error

Use the native **Affected Elements** property of the plug-in True action to
configure inline errors. No custom JavaScript is needed.

| Configuration | Selection Type | Value |
| --- | --- | --- |
| Page-level only (default) | None | Leave empty |
| Global Page (Page 0) | jQuery Selector | `a-file-upload` |
| Individual upload page | Item(s) | `P10_FILE` (your File Upload item) |

For Page 0, the selector is evaluated by APEX when the Page Load action runs.
The native File Upload host (`a-file-upload`) is preferred over its internal
file input. `input[type="file"]` is also supported when it selects a single
input inside a registered File Upload host. The plug-in uses the procedure API's
Dynamic Action context (the second JavaScript callback argument) to resolve
Affected Elements and targets the registered APEX item ID, not the inner input ID.

If exactly one selected element resolves to a valid, live APEX item, the error
appears both on the page and inline. If zero or multiple elements match, the
item is not registered, or the selected element or its item is no longer valid,
only the page-level notification is shown. ORDS does not identify which file
item was rejected. Verify the selector against the actual markup used by your
application. For pages whose upload items change dynamically after Page Load,
prefer page-level notifications. The selection is not re-evaluated after refresh.

For page-specific configuration, ensure the Global Page action does not also
run on that page (for example, use a server-side condition). Use only one
initialization action per document.

## Reuse and testing

Use APEX plug-in copy/subscription to maintain a master plug-in across
applications. Configure each application's Error Message in Component Settings
and add one initialization action per page (typically on Page 0).

The separate [ICAP Upload Test and Diagnostics](../test-app/README.md)
application can be imported directly from its full APEXlang export to inspect
ORDS responses. It also provides a dedicated **Plugin Showcase** page (page 2).
The export includes the plug-in and a Page Load action on page 2 targeting
`P2_FILE`. No additional installation or configuration is required. Page 1
retains its separate diagnostic handler.

In a test environment, verify that a clean file uploads normally, an official
EICAR test file is rejected with one custom error, and ordinary validation and
unrelated HTTP failures behave normally. Test pages with background Ajax requests
and confirm rejected files are not stored. Test both a literal message and a
translated Text Message containing quotes, angle brackets and an ampersand;
verify the rendered text has neither visible HTML entities nor interpreted HTML.
Repeat after APEX or ORDS upgrades.

The handler matches tracked same-origin POSTs to `wwv_flow.accept` returning
HTTP 400, `application/problem+json`, `BadRequest`,
`tag:oracle.com,2020:error/BadRequest` and `File Infected.`. Full-page submissions
and other upload transports are not handled. Replacement is skipped when observed
Ajax activity overlaps. `apex.message.clearErrors()` clears the entire visible
error stack; verify compatibility with independent error handlers before global
use. This plug-in changes presentation only; ORDS enforces antivirus policy.

## Source

- `src/database/render-icap-upload-errors.sql`: render procedure source.
- `src/js/icap-upload-errors.js`: JavaScript source.
- `src/js/icap-upload-errors.min.js`: compact JavaScript bundled for `#MIN#`.
- `dist/`: plug-in component SQL based on the APEX 26.2.2 export.

The source procedure includes a standalone `CREATE OR REPLACE PROCEDURE` wrapper
for development; the plug-in contains the corresponding local procedure. The
distribution SQL is a native component export. After changing the plug-in,
validate it in APEX and re-export it from App Builder. Update the copy in the
showcase application and re-export that application in APEXlang as well.

Run the simulated browser regression tests and distribution consistency tests
from the plug-in directory (Node.js 18+):

```bash
node --test tests/*.test.cjs
```

The consistency tests compare both JavaScript variants in `src/js/`, the
standalone SQL export and the APEXlang showcase export. They also check the
render procedure and key plug-in metadata. Live APEX validation is still required.

### Refreshing the compact JavaScript

For future JavaScript changes, use a pinned Terser CLI version from this directory:

```bash
npx --yes --package=terser@5.44.1 terser src/js/icap-upload-errors.js --compress --mangle --output src/js/icap-upload-errors.min.js
```

The existing compact file was generated with a different tool; the first use of
this command will change its bytes even if the source is unchanged. Review the
output and run the handler tests. Replace both JavaScript files in the master
plug-in in App Builder, export the component SQL, update the showcase plug-in,
and export the complete showcase application. Run the full test suite again.
The consistency checks require no npm dependencies; the minification command
requires access to the npm registry (or a cached Terser package).
