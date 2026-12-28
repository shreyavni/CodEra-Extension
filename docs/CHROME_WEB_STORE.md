# Publishing CodEra on the Chrome Web Store

This is the complete submission kit for **CodEra — AI PR Review Agent v1.1.0**. Everything in the repository is
ready to upload; the only steps an automated agent cannot perform are creating a Chrome Web Store developer account
and clicking **Submit for review**.

---

## 1. Before you submit

1. **Push this repository to GitHub** (public). The manifest `homepage_url` is
   `https://shreyavni.github.io/CodEra-Extension/` and the popup links to
   `https://github.com/shreyavni/CodEra-Extension/blob/main/docs/PRIVACY.md`. If your fork uses a different URL,
   update:
   - `extension/manifest.json` → `homepage_url`
   - `extension/popup.html` → Privacy / GitHub footer links
   - `docs/index.html`, `docs/site.css`, `docs/site.js`, `docs/privacy.html` → website and download links
   - `docs/PRIVACY.md` and `docs/privacy.html` → contact and repository links
2. **Enable GitHub Pages** from the `/docs` folder on `main` (Settings → Pages → Deploy from a branch → `main` /
   `/docs`). This publishes both the project website and the privacy policy:
   - Website & download: `https://shreyavni.github.io/CodEra-Extension/`
   - Privacy policy (preferred): `https://shreyavni.github.io/CodEra-Extension/privacy.html`
   - GitHub file fallback: `https://github.com/shreyavni/CodEra-Extension/blob/main/docs/PRIVACY.md`

   The website's **Download extension** button serves `docs/downloads/codera-extension-v1.1.0.zip`, so no separate
   file host is needed.
3. **Build and validate the upload zip**:

   ```powershell
   backend\venv312\Scripts\python.exe -m pytest
   backend\venv312\Scripts\python.exe -m ruff check backend evaluation scripts
   node --check docs\site.js
   backend\venv312\Scripts\python.exe scripts\package_extension.py
   ```

   The upload artifact is `dist/codera-extension-v1.1.0.zip` (manifest at the archive root; tests, docs, and dev files
   are excluded). The packaging script also copies the archive to `docs/downloads/codera-extension-v1.1.0.zip` for the
   website and removes stale version zips there.
4. **Smoke-test unpacked** in Chrome: `chrome://extensions` → Developer mode → **Load unpacked** → select
   `extension/`. Start the backend, open any GitHub PR, and run a review. Also open `docs/index.html` (or the Pages
   URL) and verify the download button, screenshot tabs, and privacy link.

> **Account requirement:** Register at the [Chrome Web Store Developer Dashboard](https://chrome.google.com/webstore/devconsole)
> (one-time registration fee; check Google's current fee). Use your own developer contact email. The extension itself
> is free.

---

## 2. Store listing copy

### Name
`CodEra — AI PR Review Agent`

### Short description (manifest, max 132 characters)
`AI code review for GitHub PRs with repo-aware context, sandbox-verified fixes, and accept/reject feedback.`

### Category
Developer Tools

### Language
English

### Detailed description (paste into the store listing)

```text
CodEra reviews GitHub pull requests with a multi-agent AI pipeline that understands your repository, verifies its own suggested fixes, and learns from your feedback.

WHY CODERA
• Repository-aware reviews — AST-aware indexing (Tree-sitter + local code embeddings + ChromaDB) gives the agents context from the whole repo, not just the diff.
• Three cooperating agents — a Security & Bug Hunter, a Context Verifier, and a Patch Generator find issues, reject false positives, and propose exact fixes.
• Sandbox-verified fixes — every suggested fix is applied in an isolated local workspace and checked with syntax checks, your tests, and Ruff before it is shown as verified. Unverifiable fixes are clearly withheld.
• Free and private by design — bring your own key for Google Gemini's free tier or Groq's free tier, or run fully locally with Ollama. No account, no telemetry, no CodEra servers.
• Close the DPO loop — click Accept or Reject (false positive or bad fix) on each finding. Accept prefers the suggested fix and Reject prefers the original code. Review, change, or clear decisions from the popup's Feedback / DPO tab, export the dataset as a preference file, and fine-tune your own reviewer with the included Unsloth script.
• Clean review panel — severity and confidence badges, filters, one-click copy for verified fixes, and a last-review cache so you don't pay twice for the same PR.

HOW IT WORKS
1. Start the free, open-source CodEra backend on your computer (Python; instructions are shown in the popup if it is offline).
2. Open the extension popup, choose Gemini, Groq, or Ollama, and paste your own API key (not needed for Ollama). Optionally add a GitHub token to review private repositories or post comments.
3. Open any GitHub pull request and click "Review PR" in the bottom-right corner.
4. Review the findings and Accept/Reject them. Verified fixes can be copied or posted back to the PR as inline comments.
5. Open the popup's Feedback / DPO tab to inspect accepted/rejected totals, recent decisions and their exact preference pairs, change or clear a decision, and export the deduplicated DPO dataset.

PRIVACY
CodEra has no developer-operated servers. Your keys and preferences are stored only in Chrome's local extension storage. Reviews are sent to your own local backend at 127.0.0.1:8000, which calls GitHub and the AI provider you selected (or only Ollama locally). See the privacy policy for full details.

OPEN SOURCE
CodEra is free to use, fork, and share for non-commercial purposes under the CodEra Non-Commercial License (no selling, no claiming it as your own work). Source code, setup guide, and issue tracker: https://github.com/shreyavni/CodEra-Extension

NOTE: The extension is the browser UI for the CodEra backend, which runs locally on your machine. The popup includes a live backend status check and setup command.
```

### Homepage URL
`https://shreyavni.github.io/CodEra-Extension/`

### Support URL
`https://github.com/shreyavni/CodEra-Extension/issues`

### Privacy policy URL
`https://shreyavni.github.io/CodEra-Extension/privacy.html`
(or `https://github.com/shreyavni/CodEra-Extension/blob/main/docs/PRIVACY.md` as a fallback)

---

## 3. Graphic assets

All assets are in [`docs/store/`](store/) and meet Chrome Web Store size and format requirements (PNG, RGB, no alpha
for store images).

| Asset | Required size | File |
| --- | --- | --- |
| Store icon | 128×128 | `extension/icons/icon128.png` (also `docs/store/icon-128.png`) |
| Screenshot 1 — review panel | 1280×800 | `docs/store/screenshot-1-review-1280x800.png` |
| Screenshot 2 — settings popup | 1280×800 | `docs/store/screenshot-2-settings-1280x800.png` |
| Screenshot 3 — feedback loop | 1280×800 | `docs/store/screenshot-3-feedback-1280x800.png` |
| Small promo tile | 440×280 | `docs/store/promo-tile-440x280.png` |

Screenshots show realistic example data; the review panel and popup are rendered from the actual extension UI at
1280×800. The Chrome Web Store accepts up to five screenshots (1280×800 or 640×400).

---

## 4. Privacy practices tab (developer dashboard)

### Single purpose description

```text
Review GitHub pull requests with AI, display suggested code fixes verified locally in a sandbox, and record the user's Accept/Reject feedback on each finding.
```

### Permission justifications

| Permission | Justification |
| --- | --- |
| `storage` | Stores the user's provider choice, model override, AI API key, optional GitHub token, review preferences, up to 8 cached PR reviews, and Accept/Reject feedback decisions locally in the browser. No remote storage is used. |
| Host permission `https://github.com/*` | Required for the content script that adds the CodEra launcher/panel to GitHub pull request pages, reads the current PR URL, and (through the backend) accesses pull request data on the user's behalf. |
| Host permission `http://127.0.0.1:8000/*` and `http://localhost:8000/*` | Required for the MV3 service worker to call the user's own locally running CodEra backend for `/health`, `/review`, and `/feedback`. The extension does not call any developer-operated server. |

The extension does **not** request `tabs`, `activeTab`, `webRequest`, `cookies`, clipboard, management, or `<all_urls>`
permissions.

### Remote code

Select **No, I am not using remote code**. All JavaScript is packaged inside the extension zip. The extension only
sends and receives data (JSON) from the local backend; it does not load or execute scripts from any remote source.
The UI uses strict MV3 CSP with no inline scripts and no `eval`/`new Function`.

### Data usage / privacy practices answers

- **Authentication information** — Yes. The user's AI provider API key and optional GitHub token are stored locally
  and forwarded to the local backend and the selected provider. They are not sent to the developer.
- **Website content** — Yes. Pull request data and repository files from GitHub are processed by the local backend
  and sent to the AI provider the user selects (or kept local with Ollama) to produce the review.
- **Personally identifiable information, health, financial, personal communications, location, web history, user
  activity** — No. CodEra does not collect browsing history, analytics, or telemetry.
- **Do you sell or transfer user data to third parties?** No (data is sent only to the services the user explicitly
  configures and to the user's own local backend).
- **Do you use or transfer user data for purposes unrelated to the single purpose?** No.
- **Do you use or transfer user data to determine creditworthiness or for lending?** No.
- Certify that the disclosures are accurate and comply with the Chrome Web Store User Data Policy, including
  Limited Use, and link the privacy policy URL above.

> The exact checkbox wording in the dashboard can change; answer consistently with the policy in
> [`PRIVACY.md`](PRIVACY.md).

### Test instructions for reviewers

```text
CodEra is a free, open-source, BYOK extension that talks to a backend the user runs on their own computer (no CodEra servers or accounts).

SETUP (about 2 minutes, Python 3.12):
1. Clone https://github.com/shreyavni/CodEra-Extension and install the backend:
   python -m venv backend/venv
   Windows: backend\venv\Scripts\python.exe -m pip install -r backend\requirements.txt
   macOS/Linux: backend/venv/bin/pip install -r backend/requirements.txt
2. Start it from the backend folder:
   python -m uvicorn main:app --host 127.0.0.1 --port 8000
3. Click the CodEra toolbar icon. The status card should turn green ("Backend connected").
4. Select Gemini (or Groq), paste a free API key (AI Studio: https://aistudio.google.com/app/apikey, or Groq: https://console.groq.com/keys), and press "Save settings". Ollama is also supported locally with no key.
5. Open any public GitHub pull request (for example, pick one with a small diff) and click the "Review PR" button at the bottom right. A review typically takes 30–180 seconds and the panel shows the findings, sandbox-verified fixes, and Accept/Reject buttons.
6. Open the popup's "Feedback / DPO" tab to see your decisions, switch a decision, clear it, or click "Export DPO dataset" to write backend/feedback/dpo_dataset.jsonl.

No paid account or private token is needed. Posting comments back to GitHub is optional and off by default; it requires a GitHub token and can be tested with a pull request you own.

If the backend is not running, the extension still installs cleanly and the popup shows an offline status card with the exact start command.
```

> **Reviewer experience matters.** The extension installs and opens without the backend; the popup clearly explains
> how to start it. Do not bundle API keys or credentials in the extension.

### Release notes (version 1.1.0)

```text
First public Chrome Web Store release.
• Polished, accessible review panel with dark/light GitHub themes, severity filters, verified-fix badges, copy buttons, loading progress, cancel, and cached last-review results.
• Redesigned settings popup with backend health status, Gemini/Groq/Ollama tabs, key visibility toggles, validation, and clear offline guidance.
• All network calls now run through the MV3 background service worker with long-review keep-alive and request cancellation, avoiding GitHub page CSP/CORS issues.
• New extension icons, privacy policy, and packaging validation script.
• Feedback / DPO popup tab: accepted/rejected totals, recent decisions with exact chosen/rejected pairs, change or clear a decision, and deduplicated DPO export.
• Clearer feedback semantics (Accept prefers the suggested fix; Reject means false positive or bad fix and prefers the original code) with confirmation before rejecting a sandbox-verified high-confidence fix.
• New project website with feature walkthrough, screenshots, FAQ, and a direct extension download button.
```

---

## 5. Screenshots and visual QA

The review panel is injected into GitHub via a Shadow DOM root (`#codera-root-host`) and loads `panel.css` as a web
accessible resource, so GitHub's styles cannot break it and its styles cannot leak into GitHub. Theme automatically
follows GitHub's `data-color-mode` (dark/light).

Before each release, verify:

- [ ] `backend\venv312\Scripts\python.exe -m pytest` passes (includes extension manifest/package tests).
- [ ] `backend\venv312\Scripts\python.exe -m ruff check backend evaluation scripts` passes.
- [ ] `node --check extension\background.js`, `content.js`, `popup.js`, and `docs\site.js` pass.
- [ ] `backend\venv312\Scripts\python.exe scripts\package_extension.py --check-only` says `Extension is valid.`
- [ ] Website (`docs/index.html`): desktop + mobile layouts, screenshot tabs + lightbox, FAQ accordion, copy-command
      button, privacy link, and the **Download extension** button downloads the current zip.
- [ ] Popup: online + offline backend states, provider tabs, key show/hide, validation, save confirmation.
- [ ] Popup Feedback / DPO tab: totals, recent decisions, DPO mapping, change Accept ↔ Reject, two-click Clear, Export DPO dataset, Refresh, empty/offline states.
- [ ] PR page: launcher appears only on PR pages, review runs, loading timer/step animation, cancel, error with
      backend-down hint, cached review + Re-run, filters, Accept/Reject sync, Copy fix.
- [ ] Empty state, zero-comment review, and GitHub posting banner states (success/summary fallback/not posted).
- [ ] Light theme and dark theme.
- [ ] Reload unpacked extension and confirm no service-worker or content-script errors.

---

## 6. Version bump checklist

1. Update `version` in `extension/manifest.json` and the version badge in `extension/popup.html`.
2. Update the download file names/version labels in `docs/index.html` and `docs/privacy.html`, and `app = FastAPI(...,
   version=...)` in `backend/main.py` plus any hard-coded test assertions.
3. Add release notes above.
4. Run tests/lint/package; `scripts/package_extension.py` rebuilds `dist/codera-extension-v<version>.zip` and publishes
   the matching `docs/downloads/` copy for the website. Upload the new `dist` zip to the Chrome Web Store.
5. Chrome Web Store review usually takes from a few hours to several days. You will receive the result by email and
   in the developer dashboard.

---

## 7. Why the local backend is required

CodEra's repository-aware pipeline runs Tree-sitter parsing, local Jina ONNX embeddings, persistent ChromaDB,
multi-agent LangGraph pipelines, static scanners, and an isolated verification sandbox. Those need Python and a local filesystem,
so the extension is intentionally a thin, private UI over a backend on `127.0.0.1`. This keeps the extension package
small, avoids putting API keys or code on a third-party server, and lets users inspect and modify the whole pipeline.

For reviewers, the popup's **Backend offline** card always shows the exact uvicorn start command, so the extension
never fails silently when the backend is not running.
