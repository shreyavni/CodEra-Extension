const { LOCAL_API_BASE, SETUP_GUIDE_URL, normalizeApiBase } = globalThis.RevloShared;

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
    hint: "Local backend only · runs on your machine",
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
const apiBaseModeSelect = document.getElementById("apiBaseMode");
const apiBaseHint = document.getElementById("apiBaseHint");
const customApiBaseField = document.getElementById("customApiBaseField");
const apiBaseCustomInput = document.getElementById("apiBaseCustom");
const apiDocsLink = document.getElementById("apiDocsLink");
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
const ollamaTab = document.querySelector('.provider-tab[data-provider="ollama"]');

let currentProvider = "gemini";
let keys = { gemini: "", groq: "", ollama: "" };
let models = { gemini: "", groq: "", ollama: "" };
let statusTimer = null;
let healthSequence = 0;
let activeTab = "settings";
let feedbackController = null;
let backendMode = "custom";
let backendApiBase = "";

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

function asString(value) {
  return typeof value === "string" ? value : "";
}

feedbackController = globalThis.RevloPopupFeedback.createFeedbackController({
  elements: {
    refreshFeedback,
    statAccepted,
    statRejected,
    statRate,
    statPairs,
    feedbackCount,
    exportDpoBtn,
    feedbackStatus,
    feedbackEmpty,
    feedbackList,
  },
  storageGet,
  storageSet,
  sendRuntimeMessage,
});

/* ---------------------------------------------------------------- */
/* Backend configuration                                             */
/* ---------------------------------------------------------------- */

function resolveStoredApiConfig(data) {
  if (data.apiBaseMode === "local") {
    return { mode: "local", apiBase: LOCAL_API_BASE };
  }
  if (data.apiBaseMode === "custom") {
    const custom = normalizeApiBase(data.apiBaseCustom);
    if (custom) return { mode: "custom", apiBase: custom };
  }
  return { mode: "custom", apiBase: "" };
}

function requestHostPermission(origin) {
  return new Promise((resolve) => {
    if (!chrome.permissions || !chrome.permissions.request) {
      resolve(true);
      return;
    }
    try {
      chrome.permissions.request({ origins: [`${origin}/*`] }, (granted) => {
        const lastError = chrome.runtime.lastError;
        if (lastError) resolve(false);
        else resolve(Boolean(granted));
      });
    } catch {
      resolve(false);
    }
  });
}

function updateApiDocsLink() {
  const base = backendApiBase || previewApiBase();
  apiDocsLink.href = base ? `${base}/docs` : SETUP_GUIDE_URL;
  apiDocsLink.textContent = base ? "API docs" : "Backend setup guide";
}

function updateBackendUi() {
  const mode = apiBaseModeSelect.value === "local" ? "local" : "custom";
  backendMode = mode;
  customApiBaseField.hidden = mode !== "custom";

  if (mode === "local") {
    backendApiBase = LOCAL_API_BASE;
    apiBaseHint.textContent =
      "Uses the open-source Revlo PR backend running on your machine at 127.0.0.1:8000. Start it locally and save; Ollama is available in this mode.";
  } else {
    backendApiBase = normalizeApiBase(apiBaseCustomInput.value);
    apiBaseHint.textContent =
      "Paste the HTTPS URL of your own Revlo PR backend (free Render Blueprint, Docker, or another server). Local HTTP is allowed only for localhost / 127.0.0.1.";
  }

  const localBackend = mode === "local";
  if (ollamaTab) {
    ollamaTab.hidden = !localBackend;
    ollamaTab.disabled = !localBackend;
  }
  if (!localBackend && currentProvider === "ollama") {
    setProvider("gemini", { rememberCurrent: true });
  }
  updateApiDocsLink();
}

apiBaseModeSelect.addEventListener("change", updateBackendUi);
apiBaseCustomInput.addEventListener("input", updateBackendUi);

/* ---------------------------------------------------------------- */
/* Provider tabs                                                     */
/* ---------------------------------------------------------------- */

function setProvider(provider, { rememberCurrent = false } = {}) {
  if (!PROVIDERS[provider]) provider = "gemini";
  if (provider === "ollama" && backendMode !== "local") provider = "gemini";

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
    if (tab.hidden || tab.disabled) return;
    setProvider(tab.dataset.provider, { rememberCurrent: true });
  });
  tab.addEventListener("keydown", (event) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const visibleTabs = providerTabs.filter((item) => !item.hidden && !item.disabled);
    const index = visibleTabs.indexOf(tab);
    if (index === -1) return;
    const delta = event.key === "ArrowRight" ? 1 : -1;
    const next = visibleTabs[(index + delta + visibleTabs.length) % visibleTabs.length];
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

function previewApiBase() {
  const mode = apiBaseModeSelect.value === "local" ? "local" : "custom";
  if (mode === "local") return LOCAL_API_BASE;
  return normalizeApiBase(apiBaseCustomInput.value);
}

function previewIsLocal() {
  const mode = apiBaseModeSelect.value === "local" ? "local" : "custom";
  if (mode === "local") return true;
  const base = normalizeApiBase(apiBaseCustomInput.value);
  if (!base) return false;
  try {
    const hostname = new URL(base).hostname;
    return hostname === "127.0.0.1" || hostname === "localhost";
  } catch {
    return false;
  }
}

async function checkHealth() {
  const sequence = ++healthSequence;
  const previewBase = previewApiBase();
  if (!previewBase) {
    backendDot.className = "status-dot is-offline";
    backendTitle.textContent = "Backend not configured";
    backendSub.textContent = "Set your own backend URL or choose Local";
    backendHint.hidden = false;
    backendHint.textContent =
      "Deploy your own free backend (Render Blueprint, Docker, or local Python), then paste its URL above and press Save settings. Open the backend setup guide for step-by-step instructions.";
    apiDocsLink.href = SETUP_GUIDE_URL;
    apiDocsLink.textContent = "Backend setup guide";
    return;
  }
  const checkingLocal = previewIsLocal();
  backendDot.className = "status-dot is-checking";
  backendTitle.textContent = "Checking Revlo PR API…";
  backendSub.textContent = checkingLocal
    ? previewBase
    : `${previewBase} (waking self-hosted backend if asleep)`;
  backendHint.hidden = true;
  refreshHealth.classList.add("is-checking");

  let response;
  try {
    response = await sendRuntimeMessage(
      { type: "revlo:health" },
      checkingLocal ? 9000 : 90000
    );
  } catch (error) {
    response = { ok: false, error: error.message };
  }

  if (sequence !== healthSequence) return;
  refreshHealth.classList.remove("is-checking");

  const config = response && response.config ? response.config : null;
  const activeBase = (config && config.apiBase) || previewBase;
  const activeMode =
    (config && config.mode) || (apiBaseModeSelect.value === "local" ? "local" : "custom");
  apiDocsLink.href = activeBase ? `${activeBase}/docs` : SETUP_GUIDE_URL;
  apiDocsLink.textContent = activeBase ? "API docs" : "Backend setup guide";

  if (response && response.ok) {
    backendDot.className = "status-dot is-online";
    backendTitle.textContent = "Revlo PR API connected";
    const providers = Array.isArray(response.data && response.data.providers)
      ? response.data.providers.length
      : 0;
    const hostedLabel = response.data && response.data.hosted ? "hosted mode" : "local mode";
    backendSub.textContent = `${activeBase}${providers ? ` · ${hostedLabel} · ${providers} providers` : ""}`;
    backendHint.hidden = true;
  } else {
    backendDot.className = "status-dot is-offline";
    if (config && config.configured === false) {
      backendTitle.textContent = "Backend not configured";
      backendSub.textContent = "Set your own backend URL or choose Local";
      backendHint.hidden = false;
      backendHint.textContent =
        "Press Save settings to connect your backend, or open the backend setup guide to deploy one.";
      return;
    }
    backendTitle.textContent = "Revlo PR API offline";
    backendSub.textContent = activeBase || previewBase;
    backendHint.hidden = false;
    backendHint.textContent =
      activeMode === "local"
        ? "Start the backend from the repo root: cd backend, then .\\venv312\\Scripts\\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000"
        : "Check that the backend URL is correct and reachable, then press Refresh. Free Render services sleep after 15 minutes idle and can take up to a minute to wake. Open the backend setup guide if you have not deployed a backend yet.";
  }
}

refreshHealth.addEventListener("click", checkHealth);

/* ---------------------------------------------------------------- */
/* Load + save                                                       */
/* ---------------------------------------------------------------- */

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
    "apiBaseMode",
    "apiBaseCustom",
  ]);

  const storedConfig = resolveStoredApiConfig(data);
  backendMode = storedConfig.mode;
  backendApiBase = storedConfig.apiBase;
  apiBaseModeSelect.value = storedConfig.mode;
  apiBaseCustomInput.value = asString(data.apiBaseCustom);

  const savedProviderRaw = PROVIDERS[data.provider] ? data.provider : "gemini";
  const savedProvider =
    storedConfig.mode !== "local" && savedProviderRaw === "ollama" ? "gemini" : savedProviderRaw;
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

  updateBackendUi();
  setProvider(savedProvider);
}

settingsForm.addEventListener("submit", async (event) => {
  event.preventDefault();

  const mode = apiBaseModeSelect.value === "local" ? "local" : "custom";
  let customBase = "";
  if (mode === "custom") {
    const rawCustom = apiBaseCustomInput.value.trim();
    customBase = normalizeApiBase(rawCustom);
    if (rawCustom && !customBase) {
      showStatus(
        "Enter a valid HTTPS backend URL (HTTP is allowed only for localhost / 127.0.0.1), or clear the field to configure it later.",
        "error"
      );
      apiBaseCustomInput.focus();
      return;
    }
  }

  const provider = currentProvider === "ollama" && mode !== "local" ? "gemini" : currentProvider;
  const config = PROVIDERS[provider];
  const key = apiKeyInput.value.trim();
  const model = modelInput.value.trim();
  const githubToken = githubTokenInput.value.trim();

  keys[provider] = key;
  models[provider] = model;

  if (config.needsKey && !key) {
    const ollamaTip = mode === "local" ? " or switch to Ollama (no key needed)" : "";
    showStatus(`Add your ${config.label} API key${ollamaTip}.`, "error");
    apiKeyInput.focus();
    return;
  }
  if (postToGithub.checked && !githubToken) {
    showStatus("Add a GitHub token or turn off “Post comments to GitHub”.", "error");
    githubTokenInput.focus();
    return;
  }

  if (mode === "custom" && customBase) {
    const origin = new URL(customBase).origin;
    const granted = await requestHostPermission(origin);
    if (!granted) {
      showStatus("Chrome permission for that backend URL was denied.", "error");
      return;
    }
  }

  try {
    await storageSet({
      apiBaseMode: mode,
      apiBaseCustom: mode === "custom" ? customBase : normalizeApiBase(apiBaseCustomInput.value),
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

  backendMode = mode;
  backendApiBase = mode === "local" ? LOCAL_API_BASE : customBase;
  updateApiDocsLink();
  showStatus("Settings saved ✓", "success");
  saveBtn.textContent = "Saved ✓";
  setTimeout(() => {
    saveBtn.textContent = "Save settings";
  }, 1800);
  checkHealth();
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

  if (!isSettings && feedbackController) feedbackController.loadFeedback();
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
/* Init                                                              */
/* ---------------------------------------------------------------- */

(async function init() {
  await loadSettings();
  checkHealth();
})();
