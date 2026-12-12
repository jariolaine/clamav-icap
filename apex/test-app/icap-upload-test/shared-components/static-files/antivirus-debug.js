/* Native APEX/ORDS upload observer. No request interception or resubmission. */
(function () {
  "use strict";

  function readJson(xhr) {
    if (xhr.responseJSON && typeof xhr.responseJSON === "object" &&
      !Array.isArray(xhr.responseJSON)) {
      return xhr.responseJSON;
    }
    const type = xhr.getResponseHeader("Content-Type") || "";
    if (!/\b(?:application\/json|[^;\s]+\+json)\b/i.test(type)) {
      return null;
    }
    try {
      const parsed = JSON.parse(xhr.responseText || "");
      return parsed && typeof parsed === "object" && !Array.isArray(parsed)
        ? parsed : null;
    } catch (_) {
      return null;
    }
  }

  function requestPath(settings, base) {
    try {
      const url = new URL(settings.url, base);
      if (url.origin !== new URL(base).origin ||
        String(settings.type || settings.method || "GET").toUpperCase() !== "POST") {
        return null;
      }
      return url.pathname;
    } catch (_) {
      return null;
    }
  }

  function classify(xhr, path, config) {

    if (!config.enabled || !config.path || path !== config.path ||
      !Number.isInteger(config.status) || config.status < 400 ||
      config.status > 599 || xhr.status !== config.status ||
      !config.field || !config.value) {
      return false;
    }
    const json = readJson(xhr);
    if (!json || !Object.prototype.hasOwnProperty.call(json, config.field)) {
      return false;
    }
    const value = json[config.field];
    return typeof value === "string" && value.trim() === config.value.trim();
  }

  function summarize(xhr, includeValues) {
    const json = readJson(xhr);
    const result = {
      status: xhr.status,
      contentType: xhr.getResponseHeader("Content-Type") || "(not provided)",
      jsonFields: json ? Object.keys(json).slice(0, 30) : []
    };
    if (includeValues && json) {
      result.selectedValues = {};
      ["title", "detail", "message", "code", "errorCode", "o:errorCode", "type"].forEach(function (key) {
        if (Object.prototype.hasOwnProperty.call(json, key) && typeof json[key] === "string") {
          result.selectedValues[key] = json[key].slice(0, 300);
        }
      });
    }
    return result;
  }

  let generation = 0;

  function init() {
    const currentGeneration = ++generation;
    const $ = apex.jQuery;
    const context = apex.gPageContext$;
    const byId = (id) => document.getElementById(id);
    const output = byId("icap-diagnostic-output");
    if (!output) { return; }
    let pending = null;
    const requests = new WeakMap();
    let sequence = 0;
    let activity = 0;

    function record(message, data) {
      const entry = "[" + new Date().toISOString() + "] " + message +
        (data ? "\n" + JSON.stringify(data, null, 2) : "");

      output.textContent = (output.textContent + "\n" + entry).slice(-18000);
    }

    function configuration() {
      return {
        enabled: byId("icap-enable-matching").checked,
        path: byId("icap-match-path").value.trim(),
        status: Number(byId("icap-match-status").value),
        field: byId("icap-match-field").value.trim(),
        value: byId("icap-match-value").value.trim(),
        includeValues: byId("icap-show-values").checked
      };
    }

    $(document).off(".icapTest");

    context.off("apexpagesubmit.icapTest").on("apexpagesubmit.icapTest", function (event, request) {
      activity += 1;
      if (request !== "UPLOAD") { pending = null; sequence += 1; return; }
      const config = configuration();
      const attempt = { id: ++sequence, config, until: Date.now() + 180000, observed: 0 };
      pending = attempt;
      record("Native UPLOAD submit event", { attempt: attempt.id });
      setTimeout(function () {
        if (attempt.observed === 0 && pending === attempt) {
          record("No matching global jQuery Ajax request observed. Inspect the Network tab; the request may use normal form navigation or non-global Ajax.");
        }
      }, 4000);
    });

    $(document).on("ajaxSend.icapTest", function (event, xhr, settings) {
      activity += 1;
      if (!pending || Date.now() > pending.until) { return; }
      const path = requestPath(settings, document.baseURI);
      if (!path || (pending.config.path && path !== pending.config.path)) { return; }
      pending.observed += 1;
      requests.set(xhr, { attempt: pending, path });
      record("Candidate POST observed", { attempt: pending.id, path });
    });

    $(document).on("ajaxError.icapTest", function (event, xhr) {
      const tracked = requests.get(xhr);
      if (!tracked) { return; }
      record("HTTP/Ajax failure observed", {
        attempt: tracked.attempt.id,
        path: tracked.path,
        ...summarize(xhr, tracked.attempt.config.includeValues)
      });
      if (tracked.attempt.id === sequence &&
        classify(xhr, tracked.path, tracked.attempt.config)) {
        tracked.rejected = true;
        record("Configured rejection matched; waiting for Ajax completion.");
      } else {
        record("No configured rejection match. Original APEX/ORDS error handling is unchanged.");
      }
    });
    $(document).on("ajaxComplete.icapTest", function (event, xhr) {
      const tracked = requests.get(xhr);
      if (!tracked) { return; }
      record("Ajax completed", { attempt: tracked.attempt.id, status: xhr.status });
      requests.delete(xhr);
      if (pending === tracked.attempt && tracked.attempt.config.path) { pending = null; }
      if (!tracked.rejected || tracked.attempt.id !== sequence) { return; }
      const completedActivity = activity;
      // Allow APEX's native failure/completion handlers to render first.
      // This is a presentation-only replacement on the dedicated test page.
      setTimeout(function () {
        if (currentGeneration !== generation || tracked.attempt.id !== sequence ||
            completedActivity !== activity) { return; }
        const rendered = byId("icap-rejection-message").textContent.trim();
        const message = rendered.startsWith("&{") ? "" : rendered;
        apex.message.clearErrors();
        apex.message.showErrors([{
          type: "error",
          location: ["page", "inline"],
          pageItem: "P1_FILE",
          message: message || "The selected file was rejected by antivirus scanning.",
          unsafe: true
        }]);
        record("Replaced native error stack after matching upload completed.");
      }, 0);
    });

    $(byId("icap-submit-ajax")).off("click.icapTest").on("click.icapTest", function () {
      apex.page.submit({ request: "UPLOAD", reloadOnSubmit: "S", validate: true, showWait: true });
    });
    $(byId("icap-submit-full")).off("click.icapTest").on("click.icapTest", function () {
      apex.page.submit({ request: "UPLOAD", reloadOnSubmit: "A", validate: true, showWait: true });
    });
    $(byId("icap-clear-output")).off("click.icapTest").on("click.icapTest", function () {
      output.textContent = "Diagnostic output cleared.";
      pending = null;
      sequence += 1;
    });
    record("Observer ready. Select a test file and submit. Enable matching only after verifying the actual response.");
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { readJson, requestPath, classify, summarize };
  } else {
    globalThis.ICAP_UPLOAD_TEST = Object.freeze({ init });
  }
}());