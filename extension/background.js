/**
 * CodEra MV3 service worker.
 *
 * All backend traffic goes through this worker so requests are not subject to
 * GitHub's page CSP / CORS rules. Long-running reviews use a long-lived port
 * with a keep-alive ping so Chrome does not suspend the worker mid-review.
 */

const API_BASE = "http://127.0.0.1:8000";
const REVIEW_TIMEOUT_MS = 12 * 60 * 1000;
const FEEDBACK_TIMEOUT_MS = 20 * 1000;
const HEALTH_TIMEOUT_MS = 4000;
const BACKEND_START_HINT =
  "Start it from the backend folder: .\\venv312\\Scripts\\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000";

function friendlyError(error) {
  const message = String((error && error.message) || error || "Unknown error");
  if (
    /Failed to fetch|NetworkError|Load failed|fetch failed|ERR_CONNECTION_REFUSED|ECONNREFUSED/i.test(
      message
    )
  ) {
    return `Cannot reach the CodEra backend at ${API_BASE}. Make sure the server is running.\n${BACKEND_START_HINT}`;
  }
  return message;
}

async function requestJson(path, { method = "GET", body, timeoutMs = 20000, signal } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const forwardAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) controller.abort();
    else signal.addEventListener("abort", forwardAbort, { once: true });
  }

  try {
    let response;
    try {
      response = await fetch(`${API_BASE}${path}`, {
        method,
        headers: body
          ? { "Content-Type": "application/json", Accept: "application/json" }
          : { Accept: "application/json" },
        body: body ? JSON.stringify(body) : undefined,
        signal: controller.signal,
      });
    } catch (error) {
      if (signal && signal.aborted) throw new Error("Request cancelled.");
      if (controller.signal.aborted) {
        throw new Error(
          `The backend did not respond within ${Math.round(timeoutMs / 1000)} seconds.`
        );
      }
      throw new Error(friendlyError(error));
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
      throw new Error(detail || `Backend error (HTTP ${response.status}).`);
    }
    if (data === null) {
      throw new Error("Backend returned an unexpected response. Check the backend terminal.");
    }
    return data;
  } finally {
    clearTimeout(timer);
    if (signal) signal.removeEventListener("abort", forwardAbort);
  }
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (!message || typeof message !== "object") return undefined;

  if (message.type === "codera:health") {
    requestJson("/health", { timeoutMs: HEALTH_TIMEOUT_MS })
      .then((data) => sendResponse({ ok: true, data }))
      .catch((error) => sendResponse({ ok: false, error: friendlyError(error) }));
    return true;
  }

  if (message.type === "codera:feedback") {
    requestJson("/feedback", {
      method: "POST",
      body: message.payload,
      timeoutMs: FEEDBACK_TIMEOUT_MS,
    })
      .then((data) => sendResponse({ ok: true, data }))
      .catch((error) => sendResponse({ ok: false, error: friendlyError(error) }));
    return true;
  }

  if (message.type === "codera:feedback-list") {
    requestJson("/feedback", { timeoutMs: FEEDBACK_TIMEOUT_MS })
      .then((data) => sendResponse({ ok: true, data }))
      .catch((error) => sendResponse({ ok: false, error: friendlyError(error) }));
    return true;
  }

  if (message.type === "codera:feedback-remove") {
    requestJson("/feedback", {
      method: "DELETE",
      body: message.payload,
      timeoutMs: FEEDBACK_TIMEOUT_MS,
    })
      .then((data) => sendResponse({ ok: true, data }))
      .catch((error) => sendResponse({ ok: false, error: friendlyError(error) }));
    return true;
  }

  if (message.type === "codera:feedback-export") {
    requestJson("/feedback/export-dpo", {
      method: "POST",
      body: {},
      timeoutMs: 30000,
    })
      .then((data) => sendResponse({ ok: true, data }))
      .catch((error) => sendResponse({ ok: false, error: friendlyError(error) }));
    return true;
  }

  return undefined;
});

chrome.runtime.onConnect.addListener((port) => {
  if (port.name !== "codera-review") return;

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
      .then((data) => {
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
            error: friendlyError(error),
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
