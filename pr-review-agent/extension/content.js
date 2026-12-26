const API_URL = "http://127.0.0.1:8000/review";

function isPrPage() {
  return /^\/[^/]+\/[^/]+\/pull\/\d+/.test(window.location.pathname);
}

function getCleanPrUrl() {
  const match = window.location.href.match(
    /^https:\/\/github\.com\/[^/]+\/[^/]+\/pull\/\d+/
  );
  return match ? match[0] : window.location.href;
}

function renderPanel(comments, posted, ragCount) {
  let panel = document.getElementById("ai-pr-review-panel");
  if (!panel) {
    panel = document.createElement("div");
    panel.id = "ai-pr-review-panel";
    panel.style.cssText =
      "position:fixed;top:60px;right:20px;width:360px;max-height:80vh;overflow-y:auto;" +
      "background:#0d1117;color:#c9d1d9;border:1px solid #30363d;border-radius:8px;" +
      "padding:14px;z-index:99999;font-family:system-ui,sans-serif;box-shadow:0 8px 24px rgba(0,0,0,0.4);";
    document.body.appendChild(panel);
  }

  const header = `<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
    <strong>🤖 AI Review (${comments.length} issues | ${ragCount} files indexed)</strong>
    <button id="ai-panel-close" style="background:none;border:none;color:#8b949e;cursor:pointer;font-size:16px;">✕</button>
  </div>
  ${posted ? '<div style="color:#3fb950;font-size:12px;margin-bottom:8px;">✅ Inline comments posted to PR. Refresh Files changed to view.</div>' : ""}`;

  const items = comments.length
    ? comments
      .map(
        (c) => `<div style="border-top:1px solid #30363d;padding:8px 0;font-size:12px;">
            <div><strong>${c.filename}:${c.line}</strong> · <span style="color:#f85149;">${c.severity.toUpperCase()}</span> · ${c.category} (${Math.round(c.confidence * 100)}%)</div>
            <div style="margin-top:4px;line-height:1.4;">${c.comment}</div>
          </div>`
      )
      .join("")
    : `<div style="font-size:13px;color:#8b949e;">No verified bugs or vulnerabilities found.</div>`;

  panel.innerHTML = header + items;
  document.getElementById("ai-panel-close").onclick = () => panel.remove();
}

function injectButton() {
  const existing = document.getElementById("ai-pr-review-btn");

  // Remove button if user navigated away from a PR page
  if (!isPrPage()) {
    if (existing) existing.remove();
    return;
  }
  if (existing) return;

  const btn = document.createElement("button");
  btn.id = "ai-pr-review-btn";
  btn.innerText = "🤖 AI Review PR";

  btn.onclick = async () => {
    const { geminiKey, githubToken, postToGithub } = await chrome.storage.local.get([
      "geminiKey",
      "githubToken",
      "postToGithub",
    ]);
    if (!geminiKey) {
      alert("Open the extension popup and save your Gemini API key first.");
      return;
    }

    btn.innerText = "Reviewing...";
    btn.disabled = true;

    try {
      const res = await fetch(API_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          pr_url: getCleanPrUrl(),
          gemini_api_key: geminiKey,
          github_token: githubToken || null,
          post_to_github: Boolean(postToGithub),
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Request failed");
      renderPanel(data.comments || [], data.posted, data.rag_files_indexed || 0);
    } catch (err) {
      alert("AI Review failed: " + err.message);
    } finally {
      btn.innerText = "🤖 AI Review PR";
      btn.disabled = false;
    }
  };

  // Try GitHub's PR header first; otherwise float at bottom-right
  const header =
    document.querySelector(".gh-header-actions") ||
    document.querySelector("[class*='PageHeader-Actions']");

  if (header) {
    btn.className = "btn btn-sm btn-primary";
    btn.style.marginLeft = "8px";
    header.prepend(btn);
  } else {
    btn.style.cssText =
      "position:fixed;bottom:24px;right:24px;z-index:99998;padding:10px 16px;" +
      "background:#238636;color:#ffffff;border:1px solid rgba(240,246,252,0.1);" +
      "border-radius:8px;font-weight:600;font-size:13px;cursor:pointer;" +
      "box-shadow:0 4px 16px rgba(0,0,0,0.4);";
    document.body.appendChild(btn);
  }
}

new MutationObserver(injectButton).observe(document.body, {
  childList: true,
  subtree: true,
});
injectButton();
