(() => {
  "use strict";

  const CACHE_KEY = "revloReviewCache";
  const DECISIONS_KEY = "reviewDecisions";
  const MAX_CACHED_PRS = 8;
  const PANEL_CSS_URL = chrome.runtime.getURL("panel.css");

  const SEVERITY_ORDER = { critical: 0, high: 1, medium: 2, low: 3 };
  const PROVIDER_LABELS = { gemini: "Gemini", groq: "Groq", ollama: "Ollama" };
  const LOADING_STEPS = [
    "Fetching the PR diff and repository snapshot…",
    "Indexing code with AST-aware embeddings…",
    "Running the security and bug-hunter agent…",
    "Cross-checking findings against repository context…",
    "Generating fixes and checking them for syntax and lint issues…",
    "Finalizing the review (large repos can take a few minutes)…",
  ];

  const BRAND_MARK =
    '<img src="data:image/png;base64,' +
    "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" +
    '" width="22" height="24" alt="" aria-hidden="true">';
  const REFRESH_SVG =
    '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 5v6h-6"/></svg>';
  const CLOSE_SVG =
    '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">' +
    '<path d="M6 6l12 12M18 6 6 18"/></svg>';

  const state = {
    status: "idle", // idle | loading | result | error
    prUrl: null,
    prInfo: null,
    result: null,
    cachedReview: null,
    cached: false,
    error: "",
    filter: "all",
    decisions: {},
    reviewToken: 0,
    cancelReview: null,
    panelOpen: false,
    loadingStartedAt: 0,
    loadingStepIndex: 0,
    loadingTimer: null,
    loadingStepTimer: null,
    retryAt: 0,
    retryTimer: null,
    retryKind: "",
  };

  let host = null;
  let shadow = null;
  let els = {};

  /* ---------------------------------------------------------------- */
  /* Chrome API helpers                                                */
  /* ---------------------------------------------------------------- */

  function storageGet(keys) {
    return new Promise((resolve, reject) => {
      try {
        chrome.storage.local.get(keys, (data) => {
          try {
            const lastError = chrome.runtime.lastError;
            if (lastError) reject(new Error(lastError.message));
            else resolve(data || {});
          } catch {
            reject(new Error("Extension was updated. Please refresh this page."));
          }
        });
      } catch {
        reject(new Error("Extension was updated. Please refresh this page."));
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

  function sendBackgroundMessage(message, timeoutMs = 90000) {
    return new Promise((resolve, reject) => {
      let settled = false;
      const timer = setTimeout(() => {
        if (settled) return;
        settled = true;
        reject(new Error("Timed out waiting for the Revlo PR backend. Check your connection and try again."));
      }, timeoutMs);

      const finish = (callback) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        callback();
      };

      const unavailable = () =>
        new Error("Extension was updated. Please refresh this page.");

      try {
        chrome.runtime.sendMessage(message, (response) => {
          finish(() => {
            try {
              const lastError = chrome.runtime.lastError;
              if (lastError) {
                reject(unavailable());
                return;
              }
              if (!response) {
                reject(
                  new Error("No response from the extension worker. Refresh the page and retry.")
                );
                return;
              }
              resolve(response);
            } catch {
              reject(unavailable());
            }
          });
        });
      } catch {
        finish(() => reject(unavailable()));
      }
    });
  }

  function runReviewRequest(payload) {
    let port = null;
    let settled = false;
    let pingTimer = null;
    let resolvePromise;
    let rejectPromise;

    const promise = new Promise((resolve, reject) => {
      resolvePromise = resolve;
      rejectPromise = reject;
    });

    const cleanup = () => {
      if (pingTimer) clearInterval(pingTimer);
      pingTimer = null;
    };

    try {
      port = chrome.runtime.connect({ name: "revlo-review" });
    } catch {
      rejectPromise(new Error("Extension was updated. Please refresh this page."));
      return { promise, cancel: () => {} };
    }

    port.onMessage.addListener((message) => {
      if (!message || message.type !== "result" || settled) return;
      settled = true;
      cleanup();
      if (message.ok) {
        resolvePromise(message.data);
      } else {
        const error = new Error(message.error || "Review failed.");
        if (message.status) error.status = Number(message.status) || 0;
        if (message.retryAfter) error.retryAfter = Number(message.retryAfter) || 0;
        rejectPromise(error);
      }
      try {
        port.disconnect();
      } catch {
        /* already closed */
      }
    });

    port.onDisconnect.addListener(() => {
      if (settled) return;
      settled = true;
      cleanup();
      rejectPromise(
        new Error("The connection to the Revlo PR worker was interrupted. Keep the tab open and retry.")
      );
    });

    try {
      port.postMessage({ type: "review", payload });
    } catch {
      settled = true;
      cleanup();
      rejectPromise(new Error("Extension was updated. Please refresh this page."));
      return { promise, cancel: () => {} };
    }

    // Keeps the MV3 service worker alive while a long review is running.
    pingTimer = setInterval(() => {
      if (settled) return;
      try {
        port.postMessage({ type: "ping" });
      } catch {
        /* ignore */
      }
    }, 15000);

    const cancel = () => {
      if (settled) return;
      settled = true;
      cleanup();
      try {
        port.postMessage({ type: "cancel" });
      } catch {
        /* ignore */
      }
      try {
        port.disconnect();
      } catch {
        /* ignore */
      }
      rejectPromise(new Error("Review cancelled."));
    };

    return { promise, cancel };
  }

  /* ---------------------------------------------------------------- */
  /* Cache + decisions                                                 */
  /* ---------------------------------------------------------------- */

  async function readCache() {
    try {
      const data = await storageGet([CACHE_KEY]);
      const cache = data[CACHE_KEY];
      return cache && typeof cache === "object" ? cache : {};
    } catch {
      return {};
    }
  }

  async function getCachedReview(prUrl) {
    const cache = await readCache();
    return cache[prUrl] || null;
  }

  async function saveCachedReview(result) {
    const cache = await readCache();
    cache[result.prUrl] = result;
    const recent = Object.entries(cache)
      .sort((a, b) => (b[1].reviewedAt || 0) - (a[1].reviewedAt || 0))
      .slice(0, MAX_CACHED_PRS);
    await storageSet({ [CACHE_KEY]: Object.fromEntries(recent) });
  }

  async function loadDecisions() {
    const data = await storageGet([DECISIONS_KEY]);
    const decisions = data[DECISIONS_KEY];
    state.decisions = decisions && typeof decisions === "object" ? decisions : {};
  }

  function getDecisionKey(comment) {
    return [
      state.prUrl || "",
      comment.filename || "",
      comment.line || "",
      comment.category || "",
    ].join("::");
  }

  /* ---------------------------------------------------------------- */
  /* Formatting helpers                                                */
  /* ---------------------------------------------------------------- */

  function createElement(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function formatDuration(ms) {
    if (!Number.isFinite(ms) || ms <= 0) return "";
    if (ms < 1000) return `${Math.round(ms)} ms`;
    if (ms < 60000) return `${(ms / 1000).toFixed(1)} s`;
    const minutes = Math.floor(ms / 60000);
    const seconds = Math.round((ms % 60000) / 1000);
    return `${minutes}m ${seconds}s`;
  }

  function formatRetryWait(ms) {
    const totalSeconds = Math.max(1, Math.ceil(ms / 1000));
    const minutes = Math.floor(totalSeconds / 60);
    const seconds = totalSeconds % 60;
    if (minutes > 0) return `${minutes}m ${String(seconds).padStart(2, "0")}s`;
    return `${seconds}s`;
  }

  function formatRelativeTime(timestamp) {
    if (!timestamp) return "earlier";
    const seconds = Math.max(0, Math.round((Date.now() - timestamp) / 1000));
    if (seconds < 45) return "just now";
    const minutes = Math.round(seconds / 60);
    if (minutes < 60) return `${minutes} min ago`;
    const hours = Math.round(minutes / 60);
    if (hours < 24) return `${hours} hr ago`;
    return new Date(timestamp).toLocaleString();
  }

  function computeSummary(comments) {
    const bySeverity = { critical: 0, high: 0, medium: 0, low: 0 };
    const byCategory = { security: 0, logic: 0, quality: 0 };
    let verifiedFixes = 0;
    for (const comment of comments) {
      const severity = String(comment.severity || "medium").toLowerCase();
      const category = String(comment.category || "logic").toLowerCase();
      if (severity in bySeverity) bySeverity[severity] += 1;
      if (category in byCategory) byCategory[category] += 1;
      if (comment.verification_status === "passed" && comment.suggested_code) {
        verifiedFixes += 1;
      }
    }
    const highest =
      ["critical", "high", "medium", "low"].find((level) => bySeverity[level] > 0) || null;
    return {
      total: comments.length,
      by_severity: bySeverity,
      by_category: byCategory,
      verified_fixes: verifiedFixes,
      highest_severity: highest,
    };
  }

  function sortComments(comments) {
    return [...comments].sort((a, b) => {
      const severityA = SEVERITY_ORDER[String(a.severity || "").toLowerCase()] ?? 9;
      const severityB = SEVERITY_ORDER[String(b.severity || "").toLowerCase()] ?? 9;
      if (severityA !== severityB) return severityA - severityB;
      return (Number(b.confidence) || 0) - (Number(a.confidence) || 0);
    });
  }

  function commentMatchesFilter(comment, filter) {
    if (filter === "all") return true;
    if (filter === "fixes") {
      return comment.verification_status === "passed" && Boolean(comment.suggested_code);
    }
    return String(comment.category || "").toLowerCase() === filter;
  }

  function getPrInfo() {
    const match = window.location.pathname.match(/^\/([^/]+)\/([^/]+)\/pull\/(\d+)(?:\/|$)/);
    if (!match) return null;
    const [, owner, repo, number] = match;
    return {
      owner,
      repo,
      number: Number(number),
      url: `https://github.com/${owner}/${repo}/pull/${number}`,
    };
  }

  function prLabel() {
    const info = state.prInfo;
    return info ? `${info.owner}/${info.repo} #${info.number}` : "Pull request";
  }

  async function copyText(text) {
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch {
      /* fall through to legacy copy */
    }
    try {
      const area = document.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      const ok = document.execCommand("copy");
      area.remove();
      return ok;
    } catch {
      return false;
    }
  }

  /* ---------------------------------------------------------------- */
  /* Theme                                                             */
  /* ---------------------------------------------------------------- */

  function applyTheme() {
    if (!host) return;
    const html = document.documentElement;
    const mode = (html.getAttribute("data-color-mode") || "").toLowerCase();
    let theme;
    if (mode === "dark" || mode === "light") {
      theme = mode;
    } else {
      const prefersLight =
        window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches;
      theme = prefersLight ? "light" : "dark";
    }
    host.setAttribute("data-theme", theme);
  }

  /* ---------------------------------------------------------------- */
  /* DOM setup                                                         */
  /* ---------------------------------------------------------------- */

  function ensureRoot() {
    if (host && shadow && document.documentElement.contains(host)) return;
    if (host && shadow && !document.documentElement.contains(host)) {
      document.documentElement.appendChild(host);
      return;
    }

    const stale = document.getElementById("revlo-root-host");
    if (stale) stale.remove();

    host = document.createElement("div");
    host.id = "revlo-root-host";
    host.setAttribute("data-theme", "dark");
    shadow = host.attachShadow({ mode: "open" });
    shadow.innerHTML = `
      <link rel="stylesheet" href="${PANEL_CSS_URL}" />
      <button class="launcher" id="revlo-launcher" type="button" aria-label="Open Revlo PR pull request review">
        <span class="launcher-mark">${BRAND_MARK}</span>
        <span class="launcher-spinner" aria-hidden="true"></span>
        <span class="launcher-text" id="revlo-launcher-text">Review PR</span>
      </button>
      <section class="panel" id="revlo-panel" role="dialog" aria-modal="false" aria-label="Revlo PR AI review" hidden>
        <header class="panel-header">
          <div class="brand">
            <span class="brand-mark">${BRAND_MARK}</span>
            <div class="brand-text">
              <div class="brand-title">Revlo <span class="brand-pr">PR</span> Review</div>
              <div class="brand-sub" id="revlo-panel-sub">Pull request</div>
            </div>
          </div>
          <div class="panel-actions">
            <button type="button" class="icon-btn" id="revlo-rerun-btn" title="Re-run review" aria-label="Re-run review" hidden>${REFRESH_SVG}</button>
            <button type="button" class="icon-btn" id="revlo-close-btn" title="Close" aria-label="Close review panel">${CLOSE_SVG}</button>
          </div>
        </header>
        <div class="panel-body" id="revlo-panel-body">
          <div class="view-loading" id="revlo-view-loading" hidden>
            <div class="spinner" aria-hidden="true"></div>
            <div class="loading-title">Reviewing pull request…</div>
            <div class="loading-step" id="revlo-loading-step"></div>
            <div class="loading-elapsed" id="revlo-loading-elapsed">0:00 elapsed</div>
            <div class="loading-note">Large repositories can take 1–3 minutes. Keep this tab open.</div>
            <button type="button" class="btn btn-ghost" id="revlo-cancel-btn">Cancel review</button>
          </div>
          <div class="view-error" id="revlo-view-error" hidden>
            <div class="error-icon" aria-hidden="true">!</div>
            <div class="error-title">Review failed</div>
            <div class="error-message" id="revlo-error-message"></div>
            <button type="button" class="btn btn-primary" id="revlo-retry-btn">Try again</button>
          </div>
          <div class="view-result" id="revlo-view-result" hidden>
            <div class="banner" id="revlo-banner" hidden></div>
            <div class="summary" id="revlo-summary"></div>
            <div class="filters" id="revlo-filters" role="group" aria-label="Filter issues"></div>
            <div class="decision-legend" id="revlo-decision-legend" hidden>
              <strong>Your feedback trains DPO:</strong> Accept prefers the suggested fix · Reject
              (false positive or bad fix) prefers the original code.
            </div>
            <div class="issues" id="revlo-issues"></div>
            <div class="empty" id="revlo-empty" hidden></div>
          </div>
        </div>
        <footer class="panel-footer">
          <span>Revlo PR API · keys sent per request</span>
          <span>Provider keys never stored by Revlo PR</span>
        </footer>
      </section>
    `;
    document.documentElement.appendChild(host);

    const byId = (id) => shadow.getElementById(id);
    els = {
      launcher: byId("revlo-launcher"),
      launcherText: byId("revlo-launcher-text"),
      panel: byId("revlo-panel"),
      panelSub: byId("revlo-panel-sub"),
      panelBody: byId("revlo-panel-body"),
      rerunBtn: byId("revlo-rerun-btn"),
      closeBtn: byId("revlo-close-btn"),
      viewLoading: byId("revlo-view-loading"),
      viewError: byId("revlo-view-error"),
      viewResult: byId("revlo-view-result"),
      loadingStep: byId("revlo-loading-step"),
      loadingElapsed: byId("revlo-loading-elapsed"),
      cancelBtn: byId("revlo-cancel-btn"),
      errorMessage: byId("revlo-error-message"),
      retryBtn: byId("revlo-retry-btn"),
      banner: byId("revlo-banner"),
      summary: byId("revlo-summary"),
      filters: byId("revlo-filters"),
      decisionLegend: byId("revlo-decision-legend"),
      issues: byId("revlo-issues"),
      empty: byId("revlo-empty"),
    };

    els.launcher.addEventListener("click", handleLauncherClick);
    els.closeBtn.addEventListener("click", closePanel);
    els.cancelBtn.addEventListener("click", handleCancelClick);
    els.retryBtn.addEventListener("click", () => startReview());
    els.rerunBtn.addEventListener("click", () => startReview());
  }

  /* ---------------------------------------------------------------- */
  /* Launcher + panel state                                            */
  /* ---------------------------------------------------------------- */

  function setLauncher(text, loading, hasCache) {
    if (!els.launcher) return;
    els.launcherText.textContent = text;
    els.launcher.classList.toggle("is-loading", Boolean(loading));
    els.launcher.classList.toggle("has-cache", Boolean(hasCache));
    els.launcher.setAttribute("aria-busy", String(Boolean(loading)));
  }

  function openPanel() {
    ensureRoot();
    state.panelOpen = true;
    host.removeAttribute("data-ready");
    applyTheme();
    els.panel.hidden = false;
    if (els.panelBody && state.status !== "loading") els.panelBody.scrollTop = 0;
    requestAnimationFrame(() => {
      if (els.panel) els.panel.classList.add("is-open");
    });
    render();
  }

  function closePanel() {
    state.panelOpen = false;
    if (els.panel) {
      els.panel.classList.remove("is-open");
      els.panel.hidden = true;
    }
  }

  /* ---------------------------------------------------------------- */
  /* Loading timers                                                    */
  /* ---------------------------------------------------------------- */

  function stopLoadingTimers() {
    if (state.loadingTimer) clearInterval(state.loadingTimer);
    if (state.loadingStepTimer) clearInterval(state.loadingStepTimer);
    state.loadingTimer = null;
    state.loadingStepTimer = null;
  }

  function updateLoadingElapsed() {
    if (!els.loadingElapsed) return;
    const elapsedSeconds = Math.max(0, Math.floor((Date.now() - state.loadingStartedAt) / 1000));
    const minutes = Math.floor(elapsedSeconds / 60);
    const seconds = elapsedSeconds % 60;
    els.loadingElapsed.textContent = `${minutes}:${String(seconds).padStart(2, "0")} elapsed`;
  }

  function startLoadingTimers() {
    stopLoadingTimers();
    state.loadingStepIndex = 0;
    if (els.loadingStep) els.loadingStep.textContent = LOADING_STEPS[0];
    updateLoadingElapsed();
    state.loadingTimer = setInterval(updateLoadingElapsed, 500);
    state.loadingStepTimer = setInterval(() => {
      state.loadingStepIndex = Math.min(state.loadingStepIndex + 1, LOADING_STEPS.length - 1);
      if (els.loadingStep) els.loadingStep.textContent = LOADING_STEPS[state.loadingStepIndex];
    }, 5000);
  }

  /* ---------------------------------------------------------------- */
  /* Rate-limit retry countdown                                        */
  /* ---------------------------------------------------------------- */

  function clearRetryWait() {
    if (state.retryTimer) clearInterval(state.retryTimer);
    state.retryTimer = null;
    state.retryAt = 0;
    state.retryKind = "";
  }

  function retryErrorMessage(remainingMs) {
    const wait = formatRetryWait(remainingMs);
    if (state.retryKind === "busy") {
      return `The review service is busy right now. Please try again in ${wait}.`;
    }
    return `Rate limit exceeded. Please try again in ${wait}.`;
  }

  function updateRetryButton() {
    if (!els.retryBtn) return;
    const remaining = state.retryAt ? state.retryAt - Date.now() : 0;
    if (remaining > 0) {
      els.retryBtn.disabled = true;
      els.retryBtn.textContent = `Try again in ${formatRetryWait(remaining)}`;
    } else {
      els.retryBtn.disabled = false;
      els.retryBtn.textContent = "Try again";
    }
  }

  function startRetryTicker() {
    if (state.retryTimer) return;
    state.retryTimer = setInterval(() => {
      if (state.status !== "error" || !state.retryAt) {
        clearRetryWait();
        return;
      }
      const remaining = state.retryAt - Date.now();
      if (remaining <= 0) {
        const kind = state.retryKind;
        clearRetryWait();
        state.error =
          kind === "busy"
            ? "The review service is free now. You can try again."
            : "Rate limit cleared. You can try again now.";
        if (els.errorMessage) els.errorMessage.textContent = state.error;
        updateRetryButton();
        return;
      }
      if (els.errorMessage) {
        els.errorMessage.textContent = retryErrorMessage(remaining);
      }
      updateRetryButton();
    }, 1000);
  }

  /* ---------------------------------------------------------------- */
  /* Review lifecycle                                                  */
  /* ---------------------------------------------------------------- */

  function cancelActiveReview() {
    state.reviewToken += 1;
    if (state.cancelReview) {
      const cancel = state.cancelReview;
      state.cancelReview = null;
      try {
        cancel();
      } catch {
        /* ignore */
      }
    }
    stopLoadingTimers();
    if (state.status === "loading") {
      state.status = "idle";
      state.result = null;
      state.error = "";
    }
  }

  function showError(message, launcherLabel) {
    state.status = "error";
    state.error = message;
    state.result = null;
    state.cached = false;
    cancelActiveReview();
    clearRetryWait();
    state.status = "error";
    state.error = message;
    const hasCache = Boolean(state.cachedReview);
    setLauncher(launcherLabel || "Retry review", false, hasCache);
    if (state.panelOpen) render();
    else openPanel();
  }

  async function startReview() {
    const info = state.prInfo || getPrInfo();
    if (!info) return;
    if (state.prInfo && state.prInfo.url !== info.url) return;
    if (state.retryAt && state.retryAt > Date.now()) {
      if (state.panelOpen) render();
      else openPanel();
      return;
    }

    let settings;
    try {
      settings = await storageGet([
        "provider",
        "apiKey",
        "geminiKey",
        "apiKeys",
        "apiBaseMode",
        "model",
        "githubToken",
        "postToGithub",
        "includeStyleTips",
        DECISIONS_KEY,
      ]);
    } catch (error) {
      showError(error.message || "Could not read extension settings. Refresh the page and retry.");
      return;
    }

    const provider = settings.provider || "gemini";
    const backendMode = ["hosted", "local", "custom"].includes(settings.apiBaseMode)
      ? settings.apiBaseMode
      : "hosted";
    if (provider === "ollama" && backendMode !== "local") {
      showError(
        "Ollama is only available with a local backend.\n\nOpen the Revlo PR popup, choose Gemini or Groq (or switch the connection to Local), and press Save."
      );
      return;
    }
    const providerKeys =
      settings.apiKeys && typeof settings.apiKeys === "object" ? settings.apiKeys : {};
    const apiKey =
      provider === "ollama"
        ? ""
        : String(providerKeys[provider] || settings.apiKey || settings.geminiKey || "").trim();
    if (provider !== "ollama" && !apiKey) {
      showError(
        `No API key saved for ${PROVIDER_LABELS[provider] || provider}.\n\nClick the Revlo PR icon in your browser toolbar, add your API key, and press Save.`
      );
      return;
    }

    clearRetryWait();
    cancelActiveReview();
    const token = ++state.reviewToken;
    state.status = "loading";
    state.retryKind = "";
    state.error = "";
    state.cached = false;
    state.result = null;
    state.filter = "all";
    state.decisions =
      settings[DECISIONS_KEY] && typeof settings[DECISIONS_KEY] === "object"
        ? settings[DECISIONS_KEY]
        : {};
    state.loadingStartedAt = Date.now();
    startLoadingTimers();
    setLauncher("Reviewing…", true, false);
    if (!state.panelOpen) openPanel();
    else render();

    const startedAt = performance.now();
    const request = runReviewRequest({
      pr_url: info.url,
      provider,
      api_key: apiKey || null,
      gemini_api_key: provider === "gemini" ? apiKey || null : null,
      model: settings.model || null,
      github_token: settings.githubToken || null,
      post_to_github: Boolean(settings.postToGithub),
      include_style_tips: Boolean(settings.includeStyleTips),
    });
    state.cancelReview = request.cancel;

    try {
      const data = await request.promise;
      if (token !== state.reviewToken) return;

      const comments = Array.isArray(data.comments) ? data.comments : [];
      const result = {
        prUrl: info.url,
        comments,
        posted: Boolean(data.posted),
        post_mode: data.post_mode || "",
        post_reason: data.post_reason || "",
        rag_files_indexed: Number(data.rag_files_indexed) || 0,
        provider: data.provider || provider,
        model: data.model || settings.model || "",
        duration_ms:
          typeof data.duration_ms === "number"
            ? data.duration_ms
            : Math.round(performance.now() - startedAt),
        reviewedAt: Date.now(),
        post_requested: Boolean(settings.postToGithub),
      };

      state.result = result;
      state.status = "result";
      state.cached = false;
      state.error = "";
      state.cancelReview = null;
      state.cachedReview = result;
      stopLoadingTimers();
      await saveCachedReview(result);
      if (token !== state.reviewToken) return;

      if (state.panelOpen) {
        setLauncher("View review", false, true);
        if (els.panelBody) els.panelBody.scrollTop = 0;
        render();
      } else {
        host.setAttribute("data-ready", "true");
        setLauncher("Review ready", false, true);
        render();
      }
    } catch (error) {
      if (token !== state.reviewToken) return;
      state.cancelReview = null;
      stopLoadingTimers();
      const message = (error && error.message) || "Review failed.";
      if (message === "Review cancelled.") return;
      clearRetryWait();
      const status = Number(error && error.status) || 0;
      const retryAfter = status === 429 ? Math.ceil(Number(error && error.retryAfter) || 0) : 0;
      state.status = "error";
      if (retryAfter > 0) {
        state.retryAt = Date.now() + retryAfter * 1000;
        state.retryKind = /busy/i.test(message) ? "busy" : "rate";
        state.error =
          state.retryKind === "busy"
            ? "The review service is busy right now. Please try again shortly."
            : "Rate limit exceeded. Please wait a moment and try again.";
      } else {
        state.error = message;
      }
      state.result = null;
      state.cached = false;
      setLauncher("Retry review", false, Boolean(state.cachedReview));
      render();
    }
  }

  async function handleLauncherClick() {
    const info = getPrInfo();
    if (!info) return;
    if (state.status === "loading" || state.status === "result" || state.status === "error") {
      openPanel();
      return;
    }
    if (state.cachedReview) {
      const cached = state.cachedReview;
      const url = state.prUrl;
      try {
        await loadDecisions();
      } catch {
        state.decisions = {};
      }
      if (state.prUrl !== url || state.status !== "idle") return;
      state.result = cached;
      state.cached = true;
      state.status = "result";
      state.filter = "all";
      openPanel();
      setLauncher("View last review", false, true);
      return;
    }
    startReview();
  }

  function handleCancelClick() {
    const hasCache = Boolean(state.cachedReview);
    cancelActiveReview();
    clearRetryWait();
    state.status = "idle";
    state.result = null;
    state.error = "";
    closePanel();
    setLauncher(hasCache ? "View last review" : "Review PR", false, hasCache);
  }

  /* ---------------------------------------------------------------- */
  /* Rendering                                                         */
  /* ---------------------------------------------------------------- */

  function render() {
    if (!els.panel) return;
    const info = state.prInfo;
    if (!info) return;

    els.viewLoading.hidden = state.status !== "loading";
    els.viewError.hidden = state.status !== "error";
    els.viewResult.hidden = state.status !== "result";
    els.rerunBtn.hidden = state.status !== "result";
    els.panelSub.textContent = prLabel();

    if (state.status === "error") {
      const remaining = state.retryAt ? state.retryAt - Date.now() : 0;
      if (remaining > 0) {
        els.errorMessage.textContent = retryErrorMessage(remaining);
        startRetryTicker();
      } else {
        els.errorMessage.textContent = state.error || "Something went wrong.";
      }
      updateRetryButton();
    } else if (state.status === "result" && state.result) {
      renderResult();
    }
  }

  function renderBanner(result, comments) {
    els.banner.hidden = true;
    els.banner.className = "banner";
    els.banner.replaceChildren();

    let type = "";
    let text = "";
    let actionLabel = "";
    let action = null;

    if (state.cached) {
      type = "is-info";
      text = `Showing cached results from ${formatRelativeTime(
        result.reviewedAt
      )}. Re-run for a fresh review of the latest commits.`;
      actionLabel = "Re-run";
      action = () => startReview();
    } else if (result.post_requested && result.posted) {
      type = "is-success";
      text =
        result.post_mode === "summary_fallback"
          ? "Posted a summary review to GitHub (GitHub rejected inline comments)."
          : "Posted inline comments to the GitHub PR. Refresh “Files changed” to see them.";
    } else if (result.post_requested && !result.posted) {
      if (comments.length === 0) {
        type = "is-info";
        text = "No verified issues were found, so nothing was posted to GitHub.";
      } else {
        type = "is-warning";
        text = `Not posted to GitHub: ${result.post_reason || "unknown reason"}`;
      }
    }

    if (!text) return;

    els.banner.hidden = false;
    els.banner.className = `banner ${type}`;
    els.banner.appendChild(createElement("div", "banner-text", text));
    if (actionLabel && action) {
      const button = createElement("button", "btn btn-small btn-secondary", actionLabel);
      button.type = "button";
      button.addEventListener("click", action);
      els.banner.appendChild(button);
    }
  }

  function renderSummary(result, summary) {
    els.summary.replaceChildren();

    const head = createElement("div", "summary-head");
    const countWrap = createElement("div", "summary-count-wrap");
    countWrap.appendChild(createElement("span", "summary-count", summary.total));
    countWrap.appendChild(
      createElement(
        "span",
        "summary-caption",
        summary.total === 1 ? "verified issue" : "verified issues"
      )
    );
    head.appendChild(countWrap);

    const chips = createElement("div", "severity-chips");
    for (const level of ["critical", "high", "medium", "low"]) {
      const count = summary.by_severity[level];
      if (!count) continue;
      const chip = createElement("span", `sev-chip sev-${level}`, `${level} ${count}`);
      chips.appendChild(chip);
    }
    head.appendChild(chips);
    els.summary.appendChild(head);

    const meta = createElement("div", "summary-meta");
    const metaItems = [];
    metaItems.push(
      result.rag_files_indexed > 0
        ? `${result.rag_files_indexed} repo files indexed`
        : "No extra repo files indexed"
    );
    metaItems.push(
      summary.verified_fixes > 0
        ? `${summary.verified_fixes} verified ${summary.verified_fixes === 1 ? "fix" : "fixes"}`
        : "No verified fixes"
    );
    const duration = formatDuration(result.duration_ms);
    if (duration) metaItems.push(duration);
    const providerLabel = PROVIDER_LABELS[result.provider] || result.provider || "AI";
    metaItems.push(result.model ? `${providerLabel} · ${result.model}` : providerLabel);
    for (const item of metaItems) {
      meta.appendChild(createElement("span", "", item));
    }
    els.summary.appendChild(meta);
  }

  function renderFilters(comments, summary) {
    els.filters.replaceChildren();
    const counts = {
      all: comments.length,
      security: summary.by_category.security,
      logic: summary.by_category.logic,
      quality: summary.by_category.quality,
      fixes: summary.verified_fixes,
    };
    const filters = [
      { id: "all", label: "All" },
      { id: "security", label: "Security" },
      { id: "logic", label: "Logic" },
      { id: "quality", label: "Quality" },
      { id: "fixes", label: "Verified fixes" },
    ];
    els.filters.hidden = comments.length === 0;
    for (const filter of filters) {
      const button = createElement("button", "filter-btn");
      button.type = "button";
      button.setAttribute("aria-pressed", String(state.filter === filter.id));
      if (state.filter === filter.id) button.classList.add("is-active");
      button.appendChild(createElement("span", "", filter.label));
      button.appendChild(createElement("span", "filter-count", counts[filter.id]));
      button.addEventListener("click", () => {
        if (state.filter === filter.id) return;
        state.filter = filter.id;
        if (els.panelBody) els.panelBody.scrollTop = 0;
        renderResult();
      });
      els.filters.appendChild(button);
    }
  }

  function renderEmpty(comments) {
    els.empty.replaceChildren();
    els.empty.hidden = false;
    if (comments.length === 0) {
      els.empty.appendChild(createElement("div", "empty-title", "No verified bugs found"));
      els.empty.appendChild(
        createElement(
          "div",
          "empty-sub",
          "The pipeline found no actionable security or logic issues in this PR."
        )
      );
      return;
    }
    els.empty.appendChild(createElement("div", "empty-title", "No issues match this filter"));
    const clearButton = createElement("button", "btn btn-small btn-secondary empty-action", "Show all issues");
    clearButton.type = "button";
    clearButton.addEventListener("click", () => {
      state.filter = "all";
      if (els.panelBody) els.panelBody.scrollTop = 0;
      renderResult();
    });
    els.empty.appendChild(clearButton);
  }

  function renderIssueCard(comment, result) {
    const severity = String(comment.severity || "medium").toLowerCase();
    const category = String(comment.category || "logic").toLowerCase();
    const card = createElement("article", `issue sev-${severity}`);

    const head = createElement("div", "issue-head");
    head.appendChild(createElement("span", `badge severity-${severity}`, severity));
    head.appendChild(createElement("span", "badge category", category));
    const confidence = Math.round((Number(comment.confidence) || 0) * 100);
    head.appendChild(createElement("span", "confidence", `${confidence}% confidence`));
    card.appendChild(head);

    const location = createElement("div", "issue-location");
    location.appendChild(createElement("span", "file-path", comment.filename || "unknown"));
    location.appendChild(createElement("span", "line-number", `:${comment.line}`));
    card.appendChild(location);

    card.appendChild(
      createElement("p", "issue-comment", comment.comment || "No description provided.")
    );

    const suggestedCode = comment.suggested_code || "";
    if (suggestedCode && comment.verification_status === "passed") {
      const fix = createElement("div", "fix");
      const fixHead = createElement("div", "fix-head");
      const fixLabel =
        comment.verification_mode === "static"
          ? "✓ Verified fix (static checks)"
          : "✓ Verified fix";
      fixHead.appendChild(createElement("span", "fix-head-label", fixLabel));
      const copyButton = createElement("button", "copy-btn", "Copy fix");
      copyButton.type = "button";
      copyButton.addEventListener("click", async () => {
        const ok = await copyText(suggestedCode);
        copyButton.textContent = ok ? "Copied" : "Copy failed";
        setTimeout(() => {
          copyButton.textContent = "Copy fix";
        }, 1500);
      });
      fixHead.appendChild(copyButton);
      fix.appendChild(fixHead);
      const code = createElement("pre", "fix-code", suggestedCode);
      fix.appendChild(code);
      card.appendChild(fix);
    } else if (suggestedCode) {
      const withheld = createElement(
        "div",
        "withheld",
        `AI fix withheld — verification: ${comment.verification_status || "unavailable"}`
      );
      if (comment.verification_error) withheld.title = String(comment.verification_error);
      card.appendChild(withheld);
    }

    const hasDpoPair = Boolean(
      suggestedCode.trim() &&
        String(comment.original_code || "").trim() &&
        suggestedCode.trim() !== String(comment.original_code || "").trim()
    );
    const REJECT_LABEL = "✕ Reject (false positive or bad fix)";
    const decisionRow = createElement("div", "decision-row");
    const decisionButtons = createElement("div", "decision-buttons");
    const acceptButton = createElement("button", "decision-btn accept", "✓ Accept");
    const rejectButton = createElement("button", "decision-btn reject", REJECT_LABEL);
    acceptButton.type = "button";
    rejectButton.type = "button";
    acceptButton.title = "Accept: prefer the suggested fix in DPO export";
    rejectButton.title = "Reject as a false positive or bad fix: prefer the original code in DPO export";
    acceptButton.setAttribute("aria-label", acceptButton.title);
    rejectButton.setAttribute("aria-label", rejectButton.title);
    decisionButtons.append(acceptButton, rejectButton);
    decisionRow.appendChild(decisionButtons);
    const status = createElement("span", "decision-status");
    decisionRow.appendChild(status);
    card.appendChild(decisionRow);

    const decisionKey = getDecisionKey(comment);
    const savedDecision = state.decisions[decisionKey];
    const confidenceValue = Number(comment.confidence) || 0;
    const needsRejectConfirmation =
      Boolean(suggestedCode) &&
      comment.verification_status === "passed" &&
      confidenceValue >= 0.8;
    let rejectConfirmTimer = null;

    function resetRejectConfirm() {
      if (rejectConfirmTimer) {
        clearTimeout(rejectConfirmTimer);
        rejectConfirmTimer = null;
      }
      rejectButton.textContent = REJECT_LABEL;
      rejectButton.classList.remove("is-confirming");
    }

    function paintDecision(decision, fromSaved) {
      resetRejectConfirm();
      acceptButton.classList.toggle("is-selected", decision === "accepted");
      rejectButton.classList.toggle("is-selected", decision === "rejected");
      acceptButton.setAttribute("aria-pressed", String(decision === "accepted"));
      rejectButton.setAttribute("aria-pressed", String(decision === "rejected"));
      status.removeAttribute("title");
      if (decision === "accepted") {
        if (hasDpoPair) {
          status.textContent = fromSaved
            ? "Previously accepted — suggested fix preferred in DPO."
            : "Accepted — suggested fix preferred in DPO.";
        } else {
          status.textContent = fromSaved
            ? "Previously accepted — issue-level feedback (no DPO pair)."
            : "Accepted — saved as issue-level feedback (no DPO pair).";
        }
        status.className = "decision-status is-accepted";
      } else if (decision === "rejected") {
        if (hasDpoPair) {
          status.textContent = fromSaved
            ? "Previously rejected — original code preferred in DPO."
            : "Rejected — original code preferred in DPO.";
        } else {
          status.textContent = fromSaved
            ? "Previously rejected — issue-level feedback (no DPO pair)."
            : "Rejected — saved as issue-level feedback (no DPO pair).";
        }
        status.className = "decision-status is-rejected";
      } else {
        status.textContent = "";
        status.className = "decision-status";
      }
    }

    async function chooseDecision(nextDecision) {
      if (state.decisions[decisionKey] === nextDecision) return;
      resetRejectConfirm();
      state.decisions[decisionKey] = nextDecision;
      paintDecision(nextDecision, false);
      status.textContent = "Saving feedback…";
      status.className = "decision-status";
      acceptButton.disabled = true;
      rejectButton.disabled = true;
      await storageSet({ [DECISIONS_KEY]: state.decisions });
      try {
        const response = await sendBackgroundMessage({
          type: "revlo:feedback",
          payload: {
            pr_url: state.prUrl || result.prUrl,
            filename: comment.filename || "",
            line: Number(comment.line) || 1,
            decision: nextDecision,
            comment: comment.comment || "",
            suggested_code: suggestedCode,
            original_code: comment.original_code || "",
            severity,
            category,
            provider: result.provider || "",
            model: result.model || "",
            verification_status: comment.verification_status || "",
          },
        });
        if (!response.ok) throw new Error(response.error || "Feedback failed");
        paintDecision(nextDecision, false);
      } catch (error) {
        if (nextDecision === "accepted") {
          status.textContent = "Accepted in this panel · feedback sync failed.";
        } else {
          status.textContent = "Rejected in this panel · feedback sync failed.";
        }
        status.className = "decision-status is-error";
        status.title = (error && error.message) || "Could not reach the backend.";
      } finally {
        acceptButton.disabled = false;
        rejectButton.disabled = false;
      }
    }

    function handleRejectClick() {
      if (state.decisions[decisionKey] === "rejected") return;
      if (!needsRejectConfirmation) {
        chooseDecision("rejected");
        return;
      }
      if (rejectButton.classList.contains("is-confirming")) {
        chooseDecision("rejected");
        return;
      }
      rejectButton.textContent = "Confirm reject";
      rejectButton.classList.add("is-confirming");
      const confidencePct = Math.round(confidenceValue * 100);
      const dpoNote = hasDpoPair
        ? "Rejecting will prefer the original code over the verified fix in DPO export."
        : "Rejecting will be saved as issue-level feedback.";
      status.textContent = `Verified fix with ${confidencePct}% confidence. ${dpoNote} Click “Confirm reject” to continue.`;
      status.className = "decision-status is-warning";
      if (rejectConfirmTimer) clearTimeout(rejectConfirmTimer);
      rejectConfirmTimer = setTimeout(() => {
        resetRejectConfirm();
        if (state.decisions[decisionKey]) {
          paintDecision(state.decisions[decisionKey], true);
        } else {
          status.textContent = "";
          status.className = "decision-status";
        }
      }, 7000);
    }

    acceptButton.addEventListener("click", () => {
      resetRejectConfirm();
      chooseDecision("accepted");
    });
    rejectButton.addEventListener("click", handleRejectClick);
    if (savedDecision) paintDecision(savedDecision, true);

    return card;
  }

  function renderResult() {
    const result = state.result;
    if (!result) return;
    const comments = Array.isArray(result.comments) ? result.comments : [];
    const summary = computeSummary(comments);

    renderBanner(result, comments);
    renderSummary(result, summary);
    renderFilters(comments, summary);
    if (els.decisionLegend) els.decisionLegend.hidden = comments.length === 0;

    const sorted = sortComments(comments);
    const visible = sorted.filter((comment) => commentMatchesFilter(comment, state.filter));

    els.issues.replaceChildren();
    if (visible.length === 0) {
      els.issues.hidden = true;
      renderEmpty(comments);
    } else {
      els.empty.hidden = true;
      els.issues.hidden = false;
      for (const comment of visible) {
        els.issues.appendChild(renderIssueCard(comment, result));
      }
    }
  }

  /* ---------------------------------------------------------------- */
  /* Navigation sync                                                   */
  /* ---------------------------------------------------------------- */

  let syncInFlight = false;

  function scheduleSync() {
    if (syncInFlight) return;
    syncInFlight = true;
    syncPage().finally(() => {
      syncInFlight = false;
    });
  }

  async function syncPage() {
    ensureRoot();
    applyTheme();

    const info = getPrInfo();
    const url = info ? info.url : "";

    if (!document.documentElement.contains(host)) {
      document.documentElement.appendChild(host);
    }

    if (!info) {
      host.setAttribute("data-hidden", "true");
      if (state.prUrl !== "" || state.status === "loading") {
        cancelActiveReview();
        clearRetryWait();
        state.prUrl = "";
        state.prInfo = null;
        state.status = "idle";
        state.result = null;
        state.cachedReview = null;
        state.cached = false;
        state.error = "";
        closePanel();
      }
      return;
    }

    host.removeAttribute("data-hidden");

    if (state.prUrl === url) return;

    cancelActiveReview();
    clearRetryWait();
    state.prUrl = url;
    state.prInfo = info;
    state.status = "idle";
    state.result = null;
    state.cachedReview = null;
    state.cached = false;
    state.error = "";
    state.filter = "all";
    state.decisions = {};
    state.reviewToken += 1;
    closePanel();
    setLauncher("Review PR", false, false);
    render();

    const cached = await getCachedReview(url);
    if (state.prUrl !== url || state.status !== "idle") return;
    if (cached) {
      state.cachedReview = cached;
      setLauncher("View last review", false, true);
    }
  }

  /* ---------------------------------------------------------------- */
  /* Boot                                                              */
  /* ---------------------------------------------------------------- */

  function boot() {
    ensureRoot();
    applyTheme();
    scheduleSync();

    const themeObserver = new MutationObserver(applyTheme);
    themeObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-color-mode", "data-light-theme", "data-dark-theme", "class"],
    });
    if (window.matchMedia) {
      const media = window.matchMedia("(prefers-color-scheme: light)");
      if (media.addEventListener) media.addEventListener("change", applyTheme);
    }

    for (const eventName of ["turbo:load", "turbo:render", "turbo:frame-load", "pjax:end"]) {
      document.addEventListener(eventName, scheduleSync, true);
    }
    window.addEventListener("popstate", scheduleSync);
    window.addEventListener("hashchange", scheduleSync);

    document.addEventListener(
      "keydown",
      (event) => {
        if (event.key === "Escape" && state.panelOpen) closePanel();
      },
      true
    );

    if (chrome.storage && chrome.storage.onChanged) {
      chrome.storage.onChanged.addListener((changes, areaName) => {
        if (areaName !== "local" || !changes[DECISIONS_KEY]) return;
        const next = changes[DECISIONS_KEY].newValue;
        state.decisions = next && typeof next === "object" ? next : {};
        if (state.result && state.panelOpen) renderResult();
      });
    }

    // Safety net for GitHub's client-side router and DOM morphing.
    setInterval(scheduleSync, 1200);
  }

  boot();
})();
