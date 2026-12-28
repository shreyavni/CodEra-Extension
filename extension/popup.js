const PROVIDERS = {
  gemini: {
    label: "Gemini",
    keyLabel: "Gemini API key",
    placeholder: "AIza...",
    hint: "Google Gemini free tier · recommended default",
    modelPlaceholder: "Default: gemini-3.5-flash",
    models: ["gemini-3.5-flash", "gemini-3.5-flash-lite"],
    linkText: "Get free key ↗",
    linkHref: "https://aistudio.google.com/app/apikey",
    needsKey: true,
  },
  groq: {
    label: "Groq",
    keyLabel: "Groq API key",
    placeholder: "gsk_...",
    hint: "Groq free tier · fast Llama models",
    modelPlaceholder: "Default: llama-3.3-70b-versatile",
    models: ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"],
    linkText: "Get free key ↗",
    linkHref: "https://console.groq.com/keys",
    needsKey: true,
  },
  ollama: {
    label: "Ollama",
    keyLabel: "API key (not required)",
    placeholder: "Not required",
    hint: "Runs locally on your machine · 100% free and private",
    modelPlaceholder: "Default: qwen2.5-coder:7b",
    models: ["qwen2.5-coder:7b", "qwen2.5-coder:14b", "deepseek-coder-v2"],
    linkText: "Install Ollama ↗",
    linkHref: "https://ollama.com/download",
    needsKey: false,
  },
};

const providerTabs = Array.from(document.querySelectorAll(".provider-tab"));
const providerInput = document.getElementById("provider");
const providerHint = document.getElementById("providerHint");
const providerKeyLink = document.getElementById("providerKeyLink");
const apiKeyField = document.getElementById("apiKeyField");
const apiKeyLabel = document.getElementById("apiKeyLabel");
const apiKeyInput = document.getElementById("apiKey");
const toggleApiKey = document.getElementById("toggleApiKey");
const modelInput = document.getElementById("model");
const modelOptions = document.getElementById("modelOptions");
const githubTokenInput = document.getElementById("githubToken");
const toggleGithubToken = document.getElementById("toggleGithubToken");
const postToGithub = document.getElementById("postToGithub");
const includeStyleTips = document.getElementById("includeStyleTips");
const settingsForm = document.getElementById("settingsForm");
const statusEl = document.getElementById("status");
const saveBtn = document.getElementById("saveBtn");
const backendDot = document.getElementById("backendDot");
const backendTitle = document.getElementById("backendTitle");
const backendSub = document.getElementById("backendSub");
const backendHint = document.getElementById("backendHint");
const refreshHealth = document.getElementById("refreshHealth");
const tabSettings = document.getElementById("tabSettings");
const tabFeedback = document.getElementById("tabFeedback");
const panelSettings = document.getElementById("panelSettings");
const panelFeedback = document.getElementById("panelFeedback");
const refreshFeedback = document.getElementById("refreshFeedback");
const statAccepted = document.getElementById("statAccepted");
const statRejected = document.getElementById("statRejected");
const statRate = document.getElementById("statRate");
const statPairs = document.getElementById("statPairs");
const feedbackCount = document.getElementById("feedbackCount");
const exportDpoBtn = document.getElementById("exportDpoBtn");
const feedbackStatus = document.getElementById("feedbackStatus");
const feedbackEmpty = document.getElementById("feedbackEmpty");
const feedbackList = document.getElementById("feedbackList");

let currentProvider = "gemini";
let keys = { gemini: "", groq: "", ollama: "" };
let models = { gemini: "", groq: "", ollama: "" };
let statusTimer = null;
let healthSequence = 0;
let activeTab = "settings";
let feedbackOverview = { stats: {}, items: [] };
let feedbackRequestSeq = 0;
let pendingClearKey = "";
let clearResetTimer = null;
let feedbackOperationInFlight = false;

/* ---------------------------------------------------------------- */
/* Storage helpers                                                   */
/* ---------------------------------------------------------------- */

function storageGet(keysToRead) {
  return new Promise((resolve) => {
    try {
      chrome.storage.local.get(keysToRead, (data) => resolve(data || {}));
    } catch {
      resolve({});
    }
  });
}

function storageSet(values) {
  return new Promise((resolve, reject) => {
    try {
      chrome.storage.local.set(values, () => {
        const lastError = chrome.runtime.lastError;
        if (lastError) reject(new Error(lastError.message));
        else resolve();
      });
    } catch (error) {
      reject(error);
    }
  });
}

function sendRuntimeMessage(message, timeoutMs = 8000) {
  return new Promise((resolve, reject) => {
    let settled = false;
    const timer = setTimeout(() => {
      if (settled) return;
      settled = true;
      reject(new Error("Timed out waiting for the extension worker."));
    }, timeoutMs);

    try {
      chrome.runtime.sendMessage(message, (response) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        const lastError = chrome.runtime.lastError;
        if (lastError) reject(new Error(lastError.message));
        else resolve(response);
      });
    } catch (error) {
      settled = true;
      clearTimeout(timer);
      reject(error);
    }
  });
}

/* ---------------------------------------------------------------- */
/* Provider tabs                                                     */
/* ---------------------------------------------------------------- */

function setProvider(provider, { rememberCurrent = false } = {}) {
  if (!PROVIDERS[provider]) provider = "gemini";

  if (rememberCurrent && PROVIDERS[currentProvider]) {
    keys[currentProvider] = apiKeyInput.value.trim();
    models[currentProvider] = modelInput.value.trim();
  }

  currentProvider = provider;
  providerInput.value = provider;
  const config = PROVIDERS[provider];

  for (const tab of providerTabs) {
    const selected = tab.dataset.provider === provider;
    tab.setAttribute("aria-checked", String(selected));
    tab.tabIndex = selected ? 0 : -1;
  }

  providerHint.textContent = config.hint;
  providerKeyLink.textContent = config.linkText;
  providerKeyLink.href = config.linkHref;

  apiKeyField.hidden = !config.needsKey;
  apiKeyLabel.textContent = config.keyLabel;
  apiKeyInput.placeholder = config.placeholder;
  apiKeyInput.value = keys[provider] || "";

  modelInput.placeholder = config.modelPlaceholder;
  modelInput.value = models[provider] || "";
  modelOptions.replaceChildren();
  for (const model of config.models) {
    const option = document.createElement("option");
    option.value = model;
    modelOptions.appendChild(option);
  }
}

for (const tab of providerTabs) {
  tab.addEventListener("click", () => {
    setProvider(tab.dataset.provider, { rememberCurrent: true });
  });
  tab.addEventListener("keydown", (event) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const index = providerTabs.indexOf(tab);
    const delta = event.key === "ArrowRight" ? 1 : -1;
    const next = providerTabs[(index + delta + providerTabs.length) % providerTabs.length];
    setProvider(next.dataset.provider, { rememberCurrent: true });
    next.focus();
  });
}

/* ---------------------------------------------------------------- */
/* Password visibility                                               */
/* ---------------------------------------------------------------- */

function bindVisibilityToggle(button, input) {
  button.addEventListener("click", () => {
    const showing = input.type === "text";
    input.type = showing ? "password" : "text";
    button.textContent = showing ? "Show" : "Hide";
    button.setAttribute("aria-label", showing ? "Show password" : "Hide password");
    button.setAttribute("aria-pressed", String(!showing));
  });
}

bindVisibilityToggle(toggleApiKey, apiKeyInput);
bindVisibilityToggle(toggleGithubToken, githubTokenInput);

/* ---------------------------------------------------------------- */
/* Status + health                                                   */
/* ---------------------------------------------------------------- */

function showStatus(message, type = "") {
  statusEl.textContent = message;
  statusEl.className = "form-status";
  if (type === "success") statusEl.classList.add("is-success");
  if (type === "error") statusEl.classList.add("is-error");
  if (statusTimer) clearTimeout(statusTimer);
  if (message && type === "success") {
    statusTimer = setTimeout(() => {
      statusEl.textContent = "";
      statusEl.className = "form-status";
    }, 3500);
  }
}

async function checkHealth() {
  const sequence = ++healthSequence;
  backendDot.className = "status-dot is-checking";
  backendTitle.textContent = "Checking backend…";
  backendSub.textContent = "http://127.0.0.1:8000";
  backendHint.hidden = true;
  refreshHealth.classList.add("is-checking");

  let response;
  try {
    response = await sendRuntimeMessage({ type: "codera:health" });
  } catch (error) {
    response = { ok: false, error: error.message };
  }

  if (sequence !== healthSequence) return;
  refreshHealth.classList.remove("is-checking");

  if (response && response.ok) {
    backendDot.className = "status-dot is-online";
    backendTitle.textContent = "Backend connected";
    const providers = Array.isArray(response.data && response.data.providers)
      ? response.data.providers.length
      : 0;
    backendSub.textContent = `127.0.0.1:8000${providers ? ` · ${providers} providers ready` : ""}`;
    backendHint.hidden = true;
  } else {
    backendDot.className = "status-dot is-offline";
    backendTitle.textContent = "Backend offline";
    backendSub.textContent = "Start the local server to run reviews";
    backendHint.hidden = false;
  }
}

refreshHealth.addEventListener("click", checkHealth);

/* ---------------------------------------------------------------- */
/* Load + save                                                       */
/* ---------------------------------------------------------------- */

function asString(value) {
  return typeof value === "string" ? value : "";
}

async function loadSettings() {
  const data = await storageGet([
    "provider",
    "apiKey",
    "geminiKey",
    "apiKeys",
    "model",
    "models",
    "githubToken",
    "postToGithub",
    "includeStyleTips",
  ]);

  const savedProvider = PROVIDERS[data.provider] ? data.provider : "gemini";
  keys = { gemini: "", groq: "", ollama: "" };
  models = { gemini: "", groq: "", ollama: "" };

  if (data.apiKeys && typeof data.apiKeys === "object") {
    keys.gemini = asString(data.apiKeys.gemini);
    keys.groq = asString(data.apiKeys.groq);
  }
  const legacyGemini = asString(data.geminiKey);
  const legacyKey = asString(data.apiKey);
  if (!keys.gemini) keys.gemini = legacyGemini || (savedProvider === "gemini" ? legacyKey : "");
  if (!keys.groq && savedProvider === "groq") keys.groq = legacyKey;

  if (data.models && typeof data.models === "object") {
    models.gemini = asString(data.models.gemini);
    models.groq = asString(data.models.groq);
    models.ollama = asString(data.models.ollama);
  }
  const legacyModel = asString(data.model).trim();
  if (legacyModel && !models[savedProvider]) models[savedProvider] = legacyModel;

  githubTokenInput.value = asString(data.githubToken);
  postToGithub.checked = Boolean(data.postToGithub);
  includeStyleTips.checked = Boolean(data.includeStyleTips);

  setProvider(savedProvider);
}

settingsForm.addEventListener("submit", async (event) => {
  event.preventDefault();

  const provider = currentProvider;
  const config = PROVIDERS[provider];
  const key = apiKeyInput.value.trim();
  const model = modelInput.value.trim();
  const githubToken = githubTokenInput.value.trim();

  keys[provider] = key;
  models[provider] = model;

  if (config.needsKey && !key) {
    showStatus(`Add your ${config.label} API key, or switch to Ollama (no key needed).`, "error");
    apiKeyInput.focus();
    return;
  }
  if (postToGithub.checked && !githubToken) {
    showStatus("Add a GitHub token or turn off “Post comments to GitHub”.", "error");
    githubTokenInput.focus();
    return;
  }

  try {
    await storageSet({
      provider,
      apiKey: config.needsKey ? key : "",
      geminiKey: keys.gemini || "",
      apiKeys: { gemini: keys.gemini || "", groq: keys.groq || "" },
      model,
      models: {
        gemini: models.gemini || "",
        groq: models.groq || "",
        ollama: models.ollama || "",
      },
      githubToken,
      postToGithub: postToGithub.checked,
      includeStyleTips: includeStyleTips.checked,
    });
  } catch (error) {
    showStatus(`Could not save settings: ${error.message}`, "error");
    return;
  }

  showStatus("Settings saved ✓", "success");
  saveBtn.textContent = "Saved ✓";
  setTimeout(() => {
    saveBtn.textContent = "Save settings";
  }, 1800);
});

/* ---------------------------------------------------------------- */
/* Tabs                                                              */
/* ---------------------------------------------------------------- */

function setActiveTab(tab) {
  activeTab = tab === "feedback" ? "feedback" : "settings";
  const isSettings = activeTab === "settings";

  tabSettings.setAttribute("aria-selected", String(isSettings));
  tabSettings.tabIndex = isSettings ? 0 : -1;
  tabFeedback.setAttribute("aria-selected", String(!isSettings));
  tabFeedback.tabIndex = isSettings ? -1 : 0;
  panelSettings.hidden = !isSettings;
  panelFeedback.hidden = isSettings;

  if (!isSettings) loadFeedback();
}

tabSettings.addEventListener("click", () => setActiveTab("settings"));
tabFeedback.addEventListener("click", () => setActiveTab("feedback"));
for (const tab of [tabSettings, tabFeedback]) {
  tab.addEventListener("keydown", (event) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const next = tab === tabSettings ? tabFeedback : tabSettings;
    setActiveTab(next === tabFeedback ? "feedback" : "settings");
    next.focus();
  });
}

/* ---------------------------------------------------------------- */
/* Feedback / DPO                                                    */
/* ---------------------------------------------------------------- */

const EMPTY_FEEDBACK_TEXT =
  "No feedback yet. Open a GitHub PR, run a review, and Accept or Reject a finding.";

function makeNode(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function showFeedbackStatus(message, type = "") {
  feedbackStatus.textContent = message || "";
  feedbackStatus.className = "feedback-status";
  if (type === "success") feedbackStatus.classList.add("is-success");
  if (type === "error") feedbackStatus.classList.add("is-error");
}

function findingFeedbackKey(item) {
  return [
    item.pr_url || "",
    item.filename || "",
    Number(item.line) || 0,
    String(item.category || "").toLowerCase(),
    String(item.comment || "").trim(),
  ].join("::");
}

function decisionStorageKey(item) {
  return [item.pr_url || "", item.filename || "", item.line || "", item.category || ""].join("::");
}

async function updateStoredDecision(item, decision) {
  const data = await storageGet(["reviewDecisions"]);
  const current =
    data.reviewDecisions && typeof data.reviewDecisions === "object"
      ? { ...data.reviewDecisions }
      : {};
  const key = decisionStorageKey(item);
  if (decision) current[key] = decision;
  else delete current[key];
  try {
    await storageSet({ reviewDecisions: current });
  } catch {
    /* local sync is best-effort; backend remains the source of truth */
  }
}

function formatDecisionTime(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function setFeedbackStats(stats) {
  const safe = stats && typeof stats === "object" ? stats : {};
  const accepted = Number(safe.accepted) || 0;
  const rejected = Number(safe.rejected) || 0;
  const total = Number(safe.total) || accepted + rejected;
  const pairs = Number(safe.preference_pairs) || 0;
  const rate = Number(safe.acceptance_rate) || 0;

  statAccepted.textContent = String(accepted);
  statRejected.textContent = String(rejected);
  statRate.textContent = `${Number.isInteger(rate) ? rate : rate.toFixed(1)}%`;
  statPairs.textContent = String(pairs);

  if (!total) {
    feedbackCount.textContent = "No decisions yet";
  } else {
    feedbackCount.textContent = `${total} unique finding${total === 1 ? "" : "s"} · ${pairs} DPO pair${
      pairs === 1 ? "" : "s"
    } ready`;
  }
}

function makeDpoPairBlock(item) {
  const pair = item.dpo_pair;
  if (!pair || typeof pair !== "object") {
    return makeNode(
      "div",
      "dpo-pair is-none",
      "No DPO pair — issue-level feedback only (no suggested and original fix to compare)."
    );
  }

  const block = makeNode("div", "dpo-pair");
  block.appendChild(makeNode("div", "dpo-pair-title", "DPO preference pair"));

  const chosen = makeNode("div", "dpo-line is-chosen");
  chosen.appendChild(makeNode("span", "dpo-label", "Chosen"));
  chosen.appendChild(makeNode("code", "dpo-code", pair.chosen || ""));
  block.appendChild(chosen);

  const rejected = makeNode("div", "dpo-line is-rejected");
  rejected.appendChild(makeNode("span", "dpo-label", "Rejected"));
  rejected.appendChild(makeNode("code", "dpo-code", pair.rejected || ""));
  block.appendChild(rejected);
  return block;
}

function setPendingClear(item) {
  pendingClearKey = findingFeedbackKey(item);
  if (clearResetTimer) clearTimeout(clearResetTimer);
  clearResetTimer = setTimeout(() => {
    if (pendingClearKey) {
      pendingClearKey = "";
      renderFeedback();
    }
  }, 3500);
  renderFeedback();
}

function renderFeedbackItem(item) {
  const decision = item.decision === "rejected" ? "rejected" : "accepted";
  const li = makeNode("li", "feedback-item");
  li.dataset.decision = decision;

  const head = makeNode("div", "feedback-item-head");
  head.appendChild(makeNode("span", `feedback-badge is-${decision}`, decision === "accepted" ? "Accepted" : "Rejected"));
  head.appendChild(
    makeNode("span", "feedback-file", `${item.filename || "unknown"}:${item.line || "?"}`)
  );
  head.appendChild(makeNode("span", "feedback-time", formatDecisionTime(item.timestamp)));
  li.appendChild(head);

  const comment = makeNode("p", "feedback-comment", item.comment || "No description");
  comment.title = item.comment || "";
  li.appendChild(comment);

  const metaParts = [item.category, item.severity, item.provider].filter(Boolean);
  if (metaParts.length) {
    li.appendChild(makeNode("div", "feedback-meta", metaParts.join(" · ")));
  }

  li.appendChild(makeDpoPairBlock(item));

  const actions = makeNode("div", "feedback-item-actions");
  const acceptBtn = makeNode("button", "mini-btn accept", "Accept");
  acceptBtn.type = "button";
  acceptBtn.title = "Accept: prefer the suggested fix in DPO export";
  acceptBtn.disabled = decision === "accepted" || feedbackOperationInFlight;
  if (decision === "accepted") acceptBtn.classList.add("is-active");
  acceptBtn.addEventListener("click", () => changeDecision(item, "accepted"));

  const rejectBtn = makeNode("button", "mini-btn reject", "Reject (false positive or bad fix)");
  rejectBtn.type = "button";
  rejectBtn.title = "Reject: prefer the original code in DPO export";
  rejectBtn.disabled = decision === "rejected" || feedbackOperationInFlight;
  if (decision === "rejected") rejectBtn.classList.add("is-active");
  rejectBtn.addEventListener("click", () => changeDecision(item, "rejected"));

  const key = findingFeedbackKey(item);
  const isPendingClear = pendingClearKey === key;
  const clearBtn = makeNode(
    "button",
    `mini-btn clear${isPendingClear ? " is-confirming" : ""}`,
    isPendingClear ? "Confirm clear" : "Clear"
  );
  clearBtn.type = "button";
  clearBtn.title = "Remove this decision from the local backend and DPO export";
  clearBtn.disabled = feedbackOperationInFlight;
  clearBtn.addEventListener("click", () => {
    if (feedbackOperationInFlight) return;
    if (pendingClearKey !== key) {
      setPendingClear(item);
      return;
    }
    clearDecision(item);
  });

  actions.append(acceptBtn, rejectBtn, clearBtn);
  li.appendChild(actions);
  return li;
}

function renderFeedback() {
  const stats = feedbackOverview.stats || {};
  const items = Array.isArray(feedbackOverview.items) ? feedbackOverview.items : [];
  setFeedbackStats(stats);

  feedbackList.replaceChildren();
  if (!items.length) {
    feedbackEmpty.hidden = false;
    feedbackEmpty.textContent = EMPTY_FEEDBACK_TEXT;
    return;
  }

  feedbackEmpty.hidden = true;
  for (const item of items) {
    feedbackList.appendChild(renderFeedbackItem(item));
  }
}

async function loadFeedback() {
  const sequence = ++feedbackRequestSeq;
  refreshFeedback.disabled = true;
  refreshFeedback.textContent = "Refreshing…";

  try {
    const response = await sendRuntimeMessage({ type: "codera:feedback-list" });
    if (sequence !== feedbackRequestSeq) return;
    if (!response || !response.ok) {
      throw new Error((response && response.error) || "Could not load feedback.");
    }
    const data = response.data && typeof response.data === "object" ? response.data : {};
    feedbackOverview = {
      stats: data.stats && typeof data.stats === "object" ? data.stats : {},
      items: Array.isArray(data.items) ? data.items : [],
    };
    renderFeedback();
  } catch (error) {
    if (sequence !== feedbackRequestSeq) return;
    feedbackOverview = { stats: {}, items: [] };
    renderFeedback();
    feedbackEmpty.hidden = false;
    feedbackEmpty.textContent = "Could not load feedback. Make sure the local backend is running.";
    showFeedbackStatus(error.message || "Could not load feedback.", "error");
  } finally {
    if (sequence === feedbackRequestSeq) {
      refreshFeedback.disabled = false;
      refreshFeedback.textContent = "Refresh";
    }
  }
}

async function changeDecision(item, decision) {
  if (feedbackOperationInFlight || item.decision === decision) return;
  feedbackOperationInFlight = true;
  pendingClearKey = "";
  if (clearResetTimer) clearTimeout(clearResetTimer);
  renderFeedback();
  showFeedbackStatus(
    decision === "accepted" ? "Saving acceptance…" : "Saving rejection…"
  );

  try {
    const response = await sendRuntimeMessage({
      type: "codera:feedback",
      payload: {
        pr_url: item.pr_url || "",
        filename: item.filename || "",
        line: Number(item.line) || 1,
        decision,
        comment: item.comment || "",
        suggested_code: item.suggested_code || "",
        original_code: item.original_code || "",
        severity: item.severity || "",
        category: item.category || "",
        provider: item.provider || "",
        model: item.model || "",
        verification_status: item.verification_status || "",
      },
    });
    if (!response || !response.ok) {
      throw new Error((response && response.error) || "Could not save feedback.");
    }
    await updateStoredDecision(item, decision);
    await loadFeedback();
    const mapping = item.dpo_pair
      ? decision === "accepted"
        ? "suggested fix is now chosen in the DPO pair."
        : "original code is now chosen in the DPO pair."
      : "saved as issue-level feedback (no DPO pair).";
    showFeedbackStatus(
      `${decision === "accepted" ? "Accepted" : "Rejected"} — ${mapping}`,
      "success"
    );
  } catch (error) {
    showFeedbackStatus(error.message || "Could not save feedback.", "error");
  } finally {
    feedbackOperationInFlight = false;
    renderFeedback();
  }
}

async function clearDecision(item) {
  if (feedbackOperationInFlight) return;
  feedbackOperationInFlight = true;
  pendingClearKey = "";
  if (clearResetTimer) clearTimeout(clearResetTimer);
  renderFeedback();
  showFeedbackStatus("Clearing decision…");

  try {
    const response = await sendRuntimeMessage({
      type: "codera:feedback-remove",
      payload: {
        pr_url: item.pr_url || "",
        filename: item.filename || "",
        line: Number(item.line) || 1,
        category: item.category || "",
        comment: item.comment || "",
      },
    });
    if (!response || !response.ok) {
      throw new Error((response && response.error) || "Could not clear feedback.");
    }
    await updateStoredDecision(item, null);
    await loadFeedback();
    showFeedbackStatus(
      response.data && response.data.removed
        ? "Decision cleared — removed from the backend and future DPO exports."
        : "Decision was already cleared.",
      "success"
    );
  } catch (error) {
    showFeedbackStatus(error.message || "Could not clear feedback.", "error");
  } finally {
    feedbackOperationInFlight = false;
    renderFeedback();
  }
}

refreshFeedback.addEventListener("click", loadFeedback);

exportDpoBtn.addEventListener("click", async () => {
  if (feedbackOperationInFlight) return;
  feedbackOperationInFlight = true;
  exportDpoBtn.disabled = true;
  exportDpoBtn.textContent = "Exporting…";
  showFeedbackStatus("Building DPO dataset…");

  try {
    const response = await sendRuntimeMessage({ type: "codera:feedback-export" }, 30000);
    if (!response || !response.ok) {
      throw new Error((response && response.error) || "DPO export failed.");
    }
    const data = response.data || {};
    const count = Number(data.exported) || 0;
    showFeedbackStatus(
      `Exported ${count} DPO ${count === 1 ? "pair" : "pairs"} to ${
        data.path || "backend/feedback/dpo_dataset.jsonl"
      }.`,
      "success"
    );
  } catch (error) {
    showFeedbackStatus(error.message || "DPO export failed.", "error");
  } finally {
    feedbackOperationInFlight = false;
    exportDpoBtn.disabled = false;
    exportDpoBtn.textContent = "Export DPO dataset";
    renderFeedback();
  }
});

/* ---------------------------------------------------------------- */
/* Init                                                              */
/* ---------------------------------------------------------------- */

(async function init() {
  await loadSettings();
  checkHealth();
})();
