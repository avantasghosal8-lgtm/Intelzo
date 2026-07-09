(function () {
  "use strict";

  // Intelzo embeddable voice widget loader (document/Phases/phase-3-portal-and-embed.md §2/§4).
  // Hand-written, no build step, no framework — keeps this file at a few KB,
  // trivially inside the doc's <150kB gz budget.
  //
  // Structurally complete but not live-connectable this session: no
  // self-hosted LiveKit server exists yet (Backend/api/app/settings.py's
  // livekit_url/api_key/secret are blank by default), so POST /embed-tokens
  // currently returns 501 past the allowlist/rate-limit checks. That's
  // expected — see HANDOVER.md.

  var currentScript = document.currentScript;
  if (!currentScript) return;

  var embedKey = currentScript.getAttribute("data-intelzo-key");
  if (!embedKey) {
    console.error("[intelzo-widget] missing data-intelzo-key attribute");
    return;
  }

  // Both overridable per-install (data-backend-url / data-widget-base) —
  // default to the local dev stack so the seeded demo tenant works with
  // zero configuration (HANDOVER.md's cold-start instructions).
  var backendUrl = currentScript.getAttribute("data-backend-url") || "http://127.0.0.1:8000";
  var widgetBase = currentScript.getAttribute("data-widget-base") || "http://localhost:3200";

  var STATE = { idle: "idle", connecting: "connecting", open: "open", error: "error" };
  var state = STATE.idle;
  var iframeEl = null;
  var pendingToken = null;

  var button = document.createElement("button");
  button.type = "button";
  button.setAttribute("aria-label", "Talk to us");
  button.textContent = "🎙️"; // microphone emoji, no icon font dependency
  Object.assign(button.style, {
    position: "fixed",
    right: "24px",
    bottom: "24px",
    width: "56px",
    height: "56px",
    borderRadius: "50%",
    border: "none",
    background: "#2a78d6",
    color: "#fff",
    fontSize: "22px",
    cursor: "pointer",
    boxShadow: "0 2px 10px rgba(0,0,0,0.25)",
    zIndex: "2147483000",
  });
  document.body.appendChild(button);

  var statusEl = document.createElement("div");
  Object.assign(statusEl.style, {
    position: "fixed",
    right: "24px",
    bottom: "88px",
    maxWidth: "260px",
    padding: "8px 12px",
    borderRadius: "8px",
    background: "#1a1a19",
    color: "#fff",
    fontSize: "13px",
    fontFamily: "system-ui, -apple-system, sans-serif",
    display: "none",
    zIndex: "2147483000",
  });
  document.body.appendChild(statusEl);

  function showStatus(text) {
    statusEl.textContent = text;
    statusEl.style.display = "block";
  }

  function hideStatus() {
    statusEl.style.display = "none";
  }

  button.addEventListener("click", function () {
    if (state === STATE.open) {
      closeSession();
      return;
    }
    startSession();
  });

  function startSession() {
    state = STATE.connecting;
    showStatus("Connecting…");

    // Runs in the host page's own JS context, so this fetch's Origin header
    // is the tenant's real site — that's exactly what the backend's
    // per-tenant embed_allowed_origins allowlist checks against. Doing this
    // fetch from inside the iframe instead would carry the iframe's own
    // origin (this widget's host) and defeat the check entirely.
    fetch(backendUrl + "/embed-tokens", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ embed_key: embedKey }),
    })
      .then(function (resp) {
        if (!resp.ok) {
          return resp.json().catch(function () {
            return {};
          }).then(function (body) {
            throw new Error(body.detail || "Could not start a session (" + resp.status + ")");
          });
        }
        return resp.json();
      })
      .then(function (token) {
        pendingToken = token;
        openIframe();
      })
      .catch(function (err) {
        state = STATE.error;
        showStatus(err.message || "Unable to connect right now.");
      });
  }

  function openIframe() {
    iframeEl = document.createElement("iframe");
    iframeEl.src = widgetBase + "/session";
    iframeEl.title = "Voice assistant";
    iframeEl.allow = "microphone; autoplay";
    Object.assign(iframeEl.style, {
      position: "fixed",
      right: "24px",
      bottom: "88px",
      width: "320px",
      height: "420px",
      border: "none",
      borderRadius: "12px",
      boxShadow: "0 4px 24px rgba(0,0,0,0.3)",
      zIndex: "2147483000",
    });
    document.body.appendChild(iframeEl);

    window.addEventListener("message", onIframeMessage);
  }

  function onIframeMessage(event) {
    if (!iframeEl || event.source !== iframeEl.contentWindow) return;
    var data = event.data || {};

    if (data.type === "intelzo:ready" && pendingToken) {
      // Handed over via postMessage, not a URL query string — a query
      // string would leak the (short-lived, but still real) LiveKit token
      // into browser history, the Referer header, and server access logs.
      iframeEl.contentWindow.postMessage({ type: "intelzo:token", payload: pendingToken }, "*");
      pendingToken = null;
      state = STATE.open;
      hideStatus();
    } else if (data.type === "intelzo:disconnected") {
      closeSession();
    }
  }

  function closeSession() {
    state = STATE.idle;
    hideStatus();
    window.removeEventListener("message", onIframeMessage);
    if (iframeEl) {
      iframeEl.remove();
      iframeEl = null;
    }
  }
})();
