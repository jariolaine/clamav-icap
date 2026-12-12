/* ICAP Upload Error Handler 1.0.0 - APEX 26.2 Dynamic Action plug-in. */
(function (apex) {
  "use strict";

  if (!apex || !apex.jQuery || window.ICAP_UPLOAD_ERRORS) {
    return;
  }

  const $ = apex.jQuery;
  const ns = ".icapUploadErrors";
  let message;
  let initialized = false;
  let pending = null;
  let revision = 0;
  let activity = 0;
  let inlineElement = null;
  const tracked = new WeakMap();
  const active = new Set();

  function submitRequest(settings) {
    try {
      const url = new URL(settings.url, document.baseURI);
      return url.origin === window.location.origin &&
        String(settings.type || settings.method || "GET").toUpperCase() === "POST" &&
        /\/wwv_flow\.accept$/.test(url.pathname);
    } catch (_) {
      return false;
    }
  }

  function isRejection(xhr) {
    if (xhr.status !== 400 ||
      !/^application\/problem\+json(?:\s*;|\s*$)/i.test(xhr.getResponseHeader("Content-Type") || "")) {
      return false;
    }
    try {
      const body = xhr.responseJSON || JSON.parse(xhr.responseText || "");
      return body && body.code === "BadRequest" &&
        body.type === "tag:oracle.com,2020:error/BadRequest" &&
        body.message === "File Infected.";
    } catch (_) {
      return false;
    }
  }

  function getInlineItem(element) {
    // Native File Upload widgets use an a-file-upload host with an inner
    // input[type="file"]. Inline errors must target the item's host ID.
    if (!element || !element.isConnected) {
      return null;
    }
    const owner = element.closest("a-file-upload") || element;
    if (!owner.isConnected || !owner.id || !apex.item.isItem(owner.id)) {
      return null;
    }
    const item = apex.item(owner.id);
    // The item interface may represent the host or a node within it.
    return item.node && item.node.isConnected &&
      (item.node === owner || owner.contains(item.node)) ? owner.id : null;
  }

  function init(settings, daConfig) {
    // A Page Load action on Page 0 should run once per document. Repeated
    // initialization must not install duplicate listeners.
    if (initialized || typeof settings?.message !== "string" || !settings.message.trim()) {
      return;
    }
    message = settings.message;
    // Procedure-interface Dynamic Action callbacks receive their context as
    // the second argument (APEX 26.1+), not as the legacy `this` object.
    const elements = daConfig?.affectedElements;
    if (elements?.length === 1 && getInlineItem(elements[0])) {
      inlineElement = elements[0];
    }
    initialized = true;

    // Any native submit request name is supported (SAVE, CREATE, UPLOAD, etc.).
    apex.gPageContext$.on("apexpagesubmit" + ns, function () {
      revision += 1;
      activity += 1;
      pending = { revision: revision, until: Date.now() + 10000 };
    });

    $(document).on("ajaxSend" + ns, function (event, xhr, settings) {
      activity += 1;
      const otherActive = active.size > 0;
      active.add(xhr);
      if (pending && Date.now() <= pending.until && submitRequest(settings)) {
        tracked.set(xhr, { revision: pending.revision, activity: activity, isolated: !otherActive });
        pending = null;
      }
    });

    $(document).on("ajaxError" + ns, function (event, xhr) {
      const attempt = tracked.get(xhr);
      if (attempt) {
        attempt.rejected = isRejection(xhr);
      }
    });

    $(document).on("ajaxComplete" + ns, function (event, xhr) {
      active.delete(xhr);
      const attempt = tracked.get(xhr);
      tracked.delete(xhr);
      const unchanged = attempt && attempt.activity === activity;
      activity += 1;
      // Avoid replacing other errors when another observed Ajax request overlaps.
      if (!attempt || !attempt.rejected || !attempt.isolated || !unchanged ||
        attempt.revision !== revision || active.size !== 0) {
        return;
      }
      const completedActivity = activity;
      setTimeout(function () {
        if (completedActivity !== activity || attempt.revision !== revision || active.size !== 0) {
          return;
        }
        const error = { type: "error", location: "page", message: message, unsafe: true };
        const inlineItem = getInlineItem(inlineElement);
        if (inlineItem) {
          error.location = ["page", "inline"];
          error.pageItem = inlineItem;
        }
        apex.message.clearErrors();
        apex.message.showErrors([error]);
      }, 0);
    });
  }

  window.ICAP_UPLOAD_ERRORS = Object.freeze({ init: init });
}(window.apex));
