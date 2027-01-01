/**
 * Revlo PR MV3 service worker.
 *
 * All backend traffic goes through this worker so requests are not subject to
 * GitHub's page CSP / CORS rules. Long-running reviews use a long-lived port
 * with a keep-alive ping so Chrome does not suspend the worker mid-review.
 */

importScripts("shared.js");

const { LOCAL_API_BASE, SETUP_GUIDE_URL, normalizeApiBase } = globalThis.RevloShared;
const REVIEW_TIMEOUT_MS = 12 * 60 * 1000;
const FEEDBACK_TIMEOUT_MS = 20 * 1000;
const HEALTH_TIMEOUT_MS = 6000;
const REMOTE_WAKE_TIMEOUT_MS = 75 * 1000;
const CLIENT_ID_KEY = "revloClientId";
const BACKEND_START_HINT =
  "Start it from the backend folder: .\\venv312\\Scripts\\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000";
const UNCONFIGURED_ERROR =
  "Backend not configured.\n\nOpen the Revlo PR popup, paste your own backend URL (or choose Local), and press Save settings. Setup guide: " +
  SETUP_GUIDE_URL;

function storageGet(keys) {
  return new Promise((resolve) => {
    try {
      chrome.storage.local.get(keys, (data) => resolve(data || {}));
    } catch {
      resolve({});
    }
  });
}

function storageSet(values) {
  return new Promise((resolve) => {
    try {
      chrome.storage.local.set(values, () => resolve());
    } catch {
      resolve();
    }
  });
}

async function resolveApiConfig() {
  const data = await storageGet(["apiBaseMode", "apiBaseCustom"]);
  if (data.apiBaseMode === "local") {
    return { mode: "local", apiBase: LOCAL_API_BASE, remote: false, configured: true };
  }
  if (data.apiBaseMode === "custom") {
    const custom = normalizeApiBase(data.apiBaseCustom);
    if (custom) {
      let hostname = "";
      try {
        hostname = new URL(custom).hostname;
      } catch {
        hostname = "";
      }
      const isLocalHost = hostname === "127.0.0.1" || hostname === "localhost";
      return {
        mode: "custom",
        apiBase: custom,
        remote: !isLocalHost,
        configured: true,
      };
    }
  }
  // Missing or legacy ("hosted") selections require the user to configure
  // their own backend URL.
  return { mode: "custom", apiBase: "", remote: false, configured: false };
}

function makeClientId() {
  if (globalThis.crypto && typeof globalThis.crypto.randomUUID === "function") {
    return globalThis.crypto.randomUUID();
  }
  const bytes = new Uint8Array(16);
  globalThis.crypto.getRandomValues(bytes);
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

async function getClientId() {
  const data = await storageGet([CLIENT_ID_KEY]);
  const existing = typeof data[CLIENT_ID_KEY] === "string" ? data[CLIENT_ID_KEY].trim() : "";
  if (/^[A-Za-z0-9._-]{8,128}$/.test(existing)) return existing;
  const id = makeClientId();
  await storageSet({ [CLIENT_ID_KEY]: id });
  return id;
}

function friendlyError(error, config) {
  const message = String((error && error.message) || error || "Unknown error");
  if (
    /Failed to fetch|NetworkError|Load failed|fetch failed|ERR_CONNECTION_REFUSED|ECONNREFUSED|ERR_NAME_NOT_RESOLVED|ERR_INTERNET_DISCONNECTED|ERR_FAILED/i.test(
      message
    )
  ) {
    if (config && config.mode === "local") {
      return `Cannot reach the local Revlo PR backend at ${config.apiBase}. Make sure the server is running.\n${BACKEND_START_HINT}`;
    }
    return `Cannot reach your Revlo PR backend${
      config && config.apiBase ? ` at ${config.apiBase}` : ""
    }. Check that the backend URL is correct and the server is reachable, then press Refresh in the popup. Setup guide: ${SETUP_GUIDE_URL}`;
  }
  return message;
}

function configError(error, config) {
  const wrapped = error instanceof Error ? error : new Error(String(error || "Unknown error"));
  wrapped.apiConfig = config;
  return wrapped;
}

function parseRetryAfter(value) {
  if (!value) return 0;
  const trimmed = String(value).trim();
  const seconds = Number(trimmed);
  if (Number.isFinite(seconds) && seconds > 0) return Math.ceil(seconds);
  const target = Date.parse(trimmed);
  if (Number.isFinite(target)) {
    const delta = Math.ceil((target - Date.now()) / 1000);
    return delta > 0 ? delta : 0;
  }
  return 0;
}

function startKeepAlive() {
  // MV3 workers can be suspended while waiting on a long request. Periodic
  // extension API calls keep the worker alive during a free-tier cold start.
  const timer = setInterval(() => {
    try {
      chrome.runtime.getPlatformInfo(() => {
        void chrome.runtime.lastError;
      });
    } catch {
      /* ignore */
    }
  }, 20000);
  return () => clearInterval(timer);
}

async function requestJson(path, { method = "GET", body, timeoutMs = 20000, signal } = {}) {
  const config = await resolveApiConfig();
  if (!config.configured || !config.apiBase) {
    throw configError(new Error(UNCONFIGURED_ERROR), config);
  }
  const clientId = await getClientId();
  const controller = new AbortController();
  // Self-hosted deployments on free tiers (e.g. Render) sleep when idle and
  // can take ~1 minute to wake, so remote requests get a longer timeout.
  const effectiveTimeoutMs = config.remote
    ? Math.max(timeoutMs, REMOTE_WAKE_TIMEOUT_MS)
    : timeoutMs;
  const timer = setTimeout(() => controller.abort(), effectiveTimeoutMs);
  const stopKeepAlive = startKeepAlive();
  const forwardAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) controller.abort();
    else signal.addEventListener("abort", forwardAbort, { once: true });
  }

  try {
    let response;
    try {
      const headers = {
        Accept: "application/json",
        "X-Revlo-Client-Id": clientId,
      };
      if (body) headers["Content-Type"] = "application/json";
      response = await fetch(`${config.apiBase}${path}`, {
        method,
        headers,
        body: body ? JSON.stringify(body) : undefined,
        signal: controller.signal,
      });
    } catch (error) {
      if (signal && signal.aborted) throw configError(new Error("Request cancelled."), config);
      if (controller.signal.aborted) {
        throw configError(
          new Error(
            `The Revlo PR backend did not respond within ${Math.round(effectiveTimeoutMs / 1000)} seconds.`
          ),
          config
        );
      }
      throw configError(new Error(friendlyError(error, config)), config);
    }

    const raw = await response.text();
    let data = null;
    try {
      data = raw ? JSON.parse(raw) : {};
    } catch {
      data = null;
    }

    if (!response.ok) {
      let detail = data && (data.detail || data.message);
      if (detail && typeof detail !== "string") detail = JSON.stringify(detail);
      const error = new Error(detail || `Revlo PR backend error (HTTP ${response.status}).`);
      error.status = response.status;
      error.retryAfter = parseRetryAfter(response.headers.get("Retry-After"));
      throw error;
    }
    if (data === null) {
      throw new Error("The Revlo PR backend returned an unexpected response.");
    }
    return { data, config };
  } catch (error) {
    if (error && error.apiConfig) throw error;
    throw configError(error, config);
  } finally {
    clearTimeout(timer);
    stopKeepAlive();
    if (signal) signal.removeEventListener("abort", forwardAbort);
  }
}

function responseFromError(error) {
  const message = (error && error.message) || "Request failed.";
  const config = (error && error.apiConfig) || null;
  return {
    ok: false,
    error: config ? friendlyError(new Error(message), config) : message,
    status: Number(error && error.status) || 0,
    retryAfter: Number(error && error.retryAfter) || 0,
    config,
  };
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (!message || typeof message !== "object") return undefined;

  if (message.type === "revlo:health") {
    requestJson("/health", { timeoutMs: HEALTH_TIMEOUT_MS })
      .then(({ data, config }) => sendResponse({ ok: true, data, config }))
      .catch((error) => sendResponse(responseFromError(error)));
    return true;
  }

  if (message.type === "revlo:feedback") {
    requestJson("/feedback", {
      method: "POST",
      body: message.payload,
      timeoutMs: FEEDBACK_TIMEOUT_MS,
    })
      .then(({ data, config }) => sendResponse({ ok: true, data, config }))
      .catch((error) => sendResponse(responseFromError(error)));
    return true;
  }

  if (message.type === "revlo:feedback-list") {
    requestJson("/feedback", { timeoutMs: FEEDBACK_TIMEOUT_MS })
      .then(({ data, config }) => sendResponse({ ok: true, data, config }))
      .catch((error) => sendResponse(responseFromError(error)));
    return true;
  }

  if (message.type === "revlo:feedback-remove") {
    requestJson("/feedback", {
      method: "DELETE",
      body: message.payload,
      timeoutMs: FEEDBACK_TIMEOUT_MS,
    })
      .then(({ data, config }) => sendResponse({ ok: true, data, config }))
      .catch((error) => sendResponse(responseFromError(error)));
    return true;
  }

  if (message.type === "revlo:feedback-export") {
    requestJson("/feedback/export-dpo", {
      method: "POST",
      body: {},
      timeoutMs: 30000,
    })
      .then(({ data, config }) => sendResponse({ ok: true, data, config }))
      .catch((error) => sendResponse(responseFromError(error)));
    return true;
  }

  return undefined;
});

chrome.runtime.onConnect.addListener((port) => {
  if (port.name !== "revlo-review") return;

  const controller = new AbortController();
  let finished = false;

  port.onDisconnect.addListener(() => {
    if (!finished) controller.abort();
  });

  port.onMessage.addListener((message) => {
    if (!message || typeof message !== "object") return;

    if (message.type === "ping") {
      try {
        port.postMessage({ type: "pong" });
      } catch {
        /* port closed */
      }
      return;
    }

    if (message.type === "cancel") {
      controller.abort();
      return;
    }

    if (message.type !== "review" || finished) return;
    finished = true;

    requestJson("/review", {
      method: "POST",
      body: message.payload,
      timeoutMs: REVIEW_TIMEOUT_MS,
      signal: controller.signal,
    })
      .then(({ data }) => {
        try {
          port.postMessage({ type: "result", ok: true, data });
        } catch {
          /* content script went away */
        }
      })
      .catch((error) => {
        try {
          port.postMessage({
            type: "result",
            ok: false,
            error: (error && error.message) || "Review failed.",
            status: Number(error && error.status) || 0,
            retryAfter: Number(error && error.retryAfter) || 0,
          });
        } catch {
          /* content script went away */
        }
      })
      .finally(() => {
        try {
          port.disconnect();
        } catch {
          /* already disconnected */
        }
      });
  });
});
