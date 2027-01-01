# Publishing Revlo PR on the Chrome Web Store

This is the complete submission kit for **Revlo PR — AI PR Review Agent v1.2.0**. Everything in the repository is ready
to upload; the only steps an automated agent cannot perform are creating a Chrome Web Store developer account and
clicking **Submit for review**.

> **Optional distribution:** Revlo PR is distributed primarily as a direct zip download from the project website
> (`docs/downloads/revlo-extension-v1.2.0.zip`) loaded unpacked in Chrome. A Chrome Web Store listing is **not
> required** and costs a one-time developer registration fee. Keep this kit for when/if you choose to submit.

---

## 1. Before you submit

1. **Deploy the hosted backend first.** The extension defaults to the hosted HTTPS API
   `https://shreyavni-codera-backend-nkw7.onrender.com` — a **Render free web service** defined by `render.yaml` (no credit
   card or paid plan; sleeps after 15 minutes idle and wakes in about a minute). Apply the Blueprint in the Render
   Dashboard (see the repository `README.md` → *Deploying the hosted backend*). Confirm
   `<hosted-url>/health` returns `"hosted": true`, `"verification": "static"`, and `"rag": "lexical"`. Hugging Face
   Docker Spaces now require a PRO subscription, and Google Cloud Run requires a billing account, so Render is the
   zero-cost/no-card option covered here. If you deploy under a different hostname, update all of:
   - `extension/shared.js` → `DEFAULT_HOSTED_API_BASE`
   - `extension/manifest.json` → `host_permissions` (and `homepage_url` if needed)
   - `extension/popup.html` → the hosted API docs link
   - `docs/index.html` → hosted request example
   - `docs/PRIVACY.md` and `docs/privacy.html` → hosted endpoint URL
   - Tests enforce that the extension constants, manifest permission, and docs link stay consistent.
2. **Push this repository to GitHub** (public). The manifest `homepage_url` is
   `https://shreyavni.github.io/CodEra-Extension/` and the popup links to
   `https://shreyavni.github.io/CodEra-Extension/privacy.html`. If your fork uses a different URL, update:
   - `extension/manifest.json` → `homepage_url`
   - `extension/popup.html` → Privacy / GitHub footer links
   - `docs/index.html`, `docs/site.css`, `docs/site.js`, `docs/privacy.html` → website and download links
   - `docs/PRIVACY.md` and `docs/privacy.html` → contact and repository links
3. **Enable GitHub Pages** from the `/docs` folder on `main` (Settings → Pages → Deploy from a branch → `main` /
   `/docs`). This publishes both the project website and the privacy policy:
   - Website & download: `https://shreyavni.github.io/CodEra-Extension/`
   - Privacy policy (preferred): `https://shreyavni.github.io/CodEra-Extension/privacy.html`
   - GitHub file fallback: `https://github.com/shreyavni/CodEra-Extension/blob/main/docs/PRIVACY.md`

   The website's **Download extension** button serves `docs/downloads/revlo-extension-v1.2.0.zip`, so no separate file
   host is needed.
4. **Build and validate the upload zip**:

   ```powershell
   backend\venv312\Scripts\python.exe -m pytest
   backend\venv312\Scripts\python.exe -m ruff check backend evaluation scripts
   node --check extension\background.js
   node --check extension\content.js
   node --check extension\popup.js
   node --check docs\site.js
   backend\venv312\Scripts\python.exe scripts\package_extension.py
   ```

   The upload artifact is `dist/revlo-extension-v1.2.0.zip` (manifest at the archive root; tests, docs, and dev files
   are excluded). The packaging script also copies the archive to `docs/downloads/revlo-extension-v1.2.0.zip` for the
   website and removes stale version zips there.
5. **Smoke-test unpacked** in Chrome: `chrome://extensions` → Developer mode → **Load unpacked** → select
   `extension/`. With **Backend → Hosted (recommended)** and a free Gemini or Groq key, open any public GitHub PR and
   run a review. Also test **Backend → Local** against a local backend if available, and verify the website download
   button, screenshot tabs, and privacy link.

> **Account requirement:** Register at the [Chrome Web Store Developer Dashboard](https://chrome.google.com/webstore/devconsole)
> (one-time registration fee; check Google's current fee). Use your own developer contact email. The extension itself
> is free.

---

## 2. Store listing copy

### Name
`Revlo PR — AI PR Review Agent`

### Short description (manifest, max 132 characters)
`AI code review for GitHub PRs with repo-aware context, verified fixes, and accept/reject feedback.`

### Category
Developer Tools

### Language
English

### Detailed description (paste into the store listing)

```text
Revlo PR reviews GitHub pull requests with a multi-agent AI pipeline that understands your repository, verifies its own suggested fixes, and learns from your feedback.

WHY REVLO PR
• Works right away — download, load unpacked, paste your own free Gemini or Groq API key, and review PRs. No localhost, no Python install, no account. The default hosted API runs on Render's free web tier (no credit card or paid plan); it sleeps after 15 minutes idle, so the first request may take about a minute to wake.
• Repository-aware reviews — the free hosted tier retrieves repo context with lightweight lexical keyword matching to fit a 512 MB free instance; self-hosted mode adds AST-aware indexing (Tree-sitter + Jina code embeddings + ChromaDB) for full vector RAG over the whole repo.
• Three cooperating agents — a Security & Bug Hunter, a Context Verifier, and a Patch Generator find issues, reject false positives, and propose exact fixes.
• Verified fixes — every suggested fix is applied in an isolated workspace and checked with compile/syntax checks and a Ruff diff before it is shown as verified. Unverifiable fixes are clearly withheld.
• Bring your own key — use Google Gemini's free tier or Groq's free tier. Your key stays in Chrome and is sent over HTTPS only with each review request; the hosted API uses it in memory and never stores it. No account, no telemetry, no analytics.
• Close the DPO loop — click Accept or Reject (false positive or bad fix) on each finding. Accept prefers the suggested fix and Reject prefers the original code. Review, change, or clear decisions from the popup's Feedback / DPO tab, export the dataset as a preference file, and fine-tune your own reviewer with the included Unsloth script.
• Clean review panel — severity and confidence badges, filters, one-click copy for verified fixes, and a last-review cache so you don't pay twice for the same PR.
• Self-host if you want — the open-source backend ships with a Dockerfile. Switch the popup to Local or Custom URL to run it yourself, including fully offline Ollama.

HOW IT WORKS
1. Open the extension popup. Keep Backend on "Hosted (recommended)" (or choose Local/Custom for your own backend), choose Gemini or Groq, and paste your own API key. Optionally add a GitHub token to review private repositories or post comments.
2. Open any GitHub pull request and click "Review PR" in the bottom-right corner.
3. Review the findings and Accept/Reject them. Verified fixes can be copied or posted back to the PR as inline comments.
4. Open the popup's Feedback / DPO tab to inspect accepted/rejected totals, recent decisions and their exact preference pairs, change or clear a decision, and download the deduplicated DPO dataset.

PRIVACY
Revlo PR has no accounts and no analytics. Your keys and preferences are stored in Chrome's local extension storage. Reviews go over HTTPS to the hosted Revlo PR API, which fetches the PR from GitHub, indexes code in an ephemeral workspace, and calls the AI provider you selected with your key. Your provider key and GitHub token are used in memory for that request and are never written to disk by Revlo PR. Accept/Reject feedback is stored under a random per-installation ID so it stays separate from other installations. A self-hosted or local backend sends data only where you configure it. See the privacy policy for full details.

LICENSE
Revlo PR is free to use, fork, and share for non-commercial purposes under the Revlo PR Non-Commercial License (no selling, no claiming it as your own work). Source code, setup guide, and issue tracker: https://github.com/shreyavni/CodEra-Extension

NOTE: Hosted mode performs static fix verification only (compile, syntax, Ruff diff) and does not execute repository tests. Self-hosted/local mode can also run pytest in a sandboxed workspace. The popup includes a live backend status check and lets you switch between Hosted, Local, and Custom URL connections.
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
for store images). They use the same warm yellow/ink/cream palette as the website — yellow `#ffd21f`, ink `#101012`,
and cream `#fbf7ec` — with the Revlo PR mark inked in black on a yellow rounded tile and the `PR` wordmark pill in
yellow with ink text.

| Asset | Required size | File |
| --- | --- | --- |
| Revlo PR mark (ink glyph, transparent) | transparent source | `docs/store/revlo-mark.png` (used on the website, privacy page, review panel and launcher) |
| App tile source (yellow tile + ink mark) | 512×512 | `docs/store/revlo-icon.png` |
| Store icon (yellow tile + ink mark) | 128×128 | `extension/icons/icon128.png` (also `docs/store/icon-128.png`) |
| Website favicon | 64×64 | `docs/store/revlo-favicon.png` |
| Screenshot 1 — review panel | 1280×800 | `docs/store/screenshot-1-review-1280x800.png` |
| Screenshot 2 — settings popup | 1280×800 | `docs/store/screenshot-2-settings-1280x800.png` |
| Screenshot 3 — feedback loop | 1280×800 | `docs/store/screenshot-3-feedback-1280x800.png` |
| Small promo tile (yellow/cream/ink) | 440×280 | `docs/store/promo-tile-440x280.png` |

Screenshots show realistic example data; the review panel and popup are rendered from the actual extension UI at
1280×800 on the same yellow/ink/cream theme as the site. The Chrome Web Store accepts up to five screenshots
(1280×800 or 640×400).

---

## 4. Privacy practices tab (developer dashboard)

### Single purpose description

```text
Review GitHub pull requests with AI, display suggested code fixes verified before being shown, and record the user's Accept/Reject feedback on each finding.
```

### Permission justifications

| Permission | Justification |
| --- | --- |
| `storage` | Stores the user's backend connection choice, random installation ID, provider choice, model override, AI API key, optional GitHub token, review preferences, up to 8 cached PR reviews, and Accept/Reject feedback decisions locally in the browser. |
| Host permission `https://github.com/*` | Required for the content script that adds the Revlo PR launcher/panel to GitHub pull request pages and reads the current PR URL. |
| Host permission `https://shreyavni-codera-backend-nkw7.onrender.com/*` | Required for the MV3 service worker to call the hosted Revlo PR BYOK API for `/health`, `/review`, and `/feedback` (the default backend configured in the extension). |
| Host permission `http://127.0.0.1:8000/*` and `http://localhost:8000/*` | Required for the MV3 service worker to call the user's own locally running Revlo PR backend when they switch the Backend setting to Local. |
| Optional host permission (requested at runtime for Custom URL) | Only requested if the user chooses **Backend → Custom URL** and enters their own HTTPS self-hosted backend; needed to call that endpoint. Not granted by default. |

The extension does **not** request `tabs`, `activeTab`, `webRequest`, `cookies`, clipboard, management, or `<all_urls>`
permissions.

### Remote code

Select **No, I am not using remote code**. All JavaScript is packaged inside the extension zip. The extension only
sends and receives data (JSON) from the configured backend; it does not load or execute scripts from any remote
source. The UI uses strict MV3 CSP with no inline scripts and no `eval`/`new Function`.

### Data usage / privacy practices answers

- **Authentication information** — Yes. The user's AI provider API key and optional GitHub token are stored in Chrome
  local storage and forwarded over HTTPS to the configured Revlo PR backend (hosted by default, or a local/custom backend
  the user chooses) and to the selected AI provider / GitHub. The hosted backend uses them per request and does not
  store them on disk or log them.
- **Website content** — Yes. Pull request data and repository files from GitHub are processed by the configured Revlo PR
  backend and sent to the AI provider the user selects to produce the review.
- **Personally identifiable information, health, financial, personal communications, location, web history, user
  activity** — No. Revlo PR has no accounts, analytics, telemetry, or tracking.
- **Do you sell or transfer user data to third parties?** No (data is sent only to the services the user explicitly
  configures: the Revlo PR backend, GitHub, and the selected AI provider).
- **Do you use or transfer user data for purposes unrelated to the single purpose?** No.
- **Do you use or transfer user data to determine creditworthiness or for lending?** No.
- Certify that the disclosures are accurate and comply with the Chrome Web Store User Data Policy, including
  Limited Use, and link the privacy policy URL above.

> The exact checkbox wording in the dashboard can change; answer consistently with the policy in
> [`PRIVACY.md`](PRIVACY.md).

### Test instructions for reviewers

```text
Revlo PR is a free, BYOK (bring-your-own-key) extension. By default it calls a hosted HTTPS API, so no local setup is needed; it also supports a self-hosted/local backend.

HOSTED SETUP (about 1 minute):
1. Click the Revlo PR toolbar icon. Confirm the Settings tab shows Backend = "Hosted (recommended)" and the status card turns green ("Hosted API" connected, 2 providers). The free Render API may need up to a minute to wake after 15 minutes idle; the popup shows a waking status while it waits.
2. Select Gemini (or Groq), paste a free API key (Google AI Studio: https://aistudio.google.com/app/apikey, or Groq: https://console.groq.com/keys), and press "Save settings".
3. Open any public GitHub pull request (for example, pick one with a small diff) and click the "Review PR" button at the bottom right. A review typically takes 30-180 seconds and the panel shows the findings, verified fixes, and Accept/Reject buttons.
4. Open the popup's "Feedback / DPO" tab to see your decisions, switch a decision, clear it, or click "Export DPO dataset" to download revlo-dpo-dataset.jsonl to your browser.

OPTIONAL LOCAL SETUP:
- To test the local/custom backend path, switch Backend to Local or Custom URL and run the open-source FastAPI backend (or the included Dockerfile, which runs in hosted mode on port 7860). See https://github.com/shreyavni/CodEra-Extension for commands. Local mode additionally supports Ollama (no key) and pytest-based fix verification.

No paid account or private token is needed. The hosted API uses your own provider key only for the request that carried it and does not store it. Accept/Reject feedback is stored per random installation ID. Posting comments back to GitHub is optional and off by default; it requires a GitHub token and can be tested with a pull request you own.

If the network or hosted API is unavailable, the extension still installs cleanly and the popup shows an offline/error status card with guidance.
```

> **Reviewer experience matters.** The extension installs and opens without any local setup; a free Gemini or Groq key
> is enough to run a real review against the hosted API. Do not bundle API keys or credentials in the extension.

### Release notes (version 1.2.0)

```text
Hosted BYOK release — no localhost required.
• New hosted HTTPS API on Render's free web service (Blueprint in render.yaml; FastAPI Docker image also included) so users can run reviews without installing Python, starting uvicorn, or paying for hosting.
• Bring-your-own-key Gemini and Groq requests: keys are sent per request over HTTPS, used in memory by the hosted API, and never written to disk or logged.
• New Backend connection setting in the popup: Hosted (recommended), Local (127.0.0.1:8000 / localhost:8000), or a Custom HTTPS URL (optional permission requested only when used).
• Free-tier hosted mode uses lightweight lexical repository retrieval (no ONNX/ChromaDB) to fit 512 MB; self-hosted mode keeps full Jina + ChromaDB vector RAG.
• Ollama remains available for local/self-hosted use and is hidden/disabled in hosted mode; the hosted API rejects it.
• Hosted safety: required per-install X-Revlo-Client-Id header, per-client feedback isolation, per-client and per-IP rate limits, concurrency cap, request-size limit, strict GitHub PR URL validation, and static-only fix verification (compile, syntax, Ruff diff; no pytest or venv creation).
• DPO export returns JSONL content and downloads revlo-dpo-dataset.jsonl directly in the browser; no server-side export file is written.
• Updated website, privacy policy, README, and deployment files for the hosted BYOK architecture.

Version 1.1.0 (earlier):
• Polished, accessible review panel with dark/light GitHub themes, severity filters, verified-fix badges, copy buttons, loading progress, cancel, and cached last-review results.
• Redesigned settings popup with backend health status, Gemini/Groq/Ollama tabs, key visibility toggles, validation, and clear offline guidance.
• All network calls run through the MV3 background service worker with long-review keep-alive and request cancellation.
• Feedback / DPO popup tab with deduplicated decisions and export.
• Project website with feature walkthrough, screenshots, FAQ, and direct extension download.
```

---

## 5. Screenshots and visual QA

The review panel is injected into GitHub via a Shadow DOM root (`#revlo-root-host`) and loads `panel.css` as a web
accessible resource, so GitHub's styles cannot break it and its styles cannot leak into GitHub. Theme automatically
follows GitHub's `data-color-mode` (dark/light).

Before each release, verify:

- [ ] `backend\venv312\Scripts\python.exe -m pytest` passes (includes hosted API, feedback isolation, sandbox, extension manifest/package, and site tests).
- [ ] `backend\venv312\Scripts\python.exe -m ruff check backend evaluation scripts` passes.
- [ ] `node --check extension\background.js`, `content.js`, `popup.js`, and `docs\site.js` pass.
- [ ] `backend\venv312\Scripts\python.exe scripts\package_extension.py --check-only` says `Extension is valid.`
- [ ] Hosted `/health` returns `"hosted": true`, `"verification": "static"`, and `"rag": "lexical"`; a real review works with a Gemini or Groq key from the unpacked extension.
- [ ] Website (`docs/index.html`): desktop + mobile layouts, screenshot tabs + lightbox, FAQ accordion, copy-command button, privacy link, hosted copy (no "no servers"/"local-first" claims), and the **Download extension** button downloads the current v1.2.0 zip.
- [ ] Popup: Backend Hosted/Local/Custom selector, custom URL permission prompt, hosted online/offline states, provider tabs (Ollama hidden unless Local), key show/hide, validation, save confirmation.
- [ ] Popup Feedback / DPO tab: totals, recent decisions, DPO mapping, change Accept ↔ Reject, two-click Clear, Export DPO dataset (browser download of `revlo-dpo-dataset.jsonl`), Refresh, empty/offline states.
- [ ] PR page: launcher appears only on PR pages, review runs, loading timer/step animation, cancel, error with connection hint, cached review + Re-run, filters, Accept/Reject sync, Copy fix.
- [ ] Empty state, zero-comment review, and GitHub posting banner states (success/summary fallback/not posted).
- [ ] Light theme and dark theme.
- [ ] Reload unpacked extension and confirm no service-worker or content-script errors.

---

## 6. Version bump checklist

1. Update `version` in `extension/manifest.json` and the version badge in `extension/popup.html`.
2. Update the download file names/version labels in `docs/index.html` and `docs/privacy.html`, and `app = FastAPI(...,
   version=...)` in `backend/main.py` plus any hard-coded test assertions.
3. Add release notes above and update copy in `README.md` and the privacy policy if data handling changed.
4. Run tests/lint/package; `scripts/package_extension.py` rebuilds `dist/revlo-extension-v<version>.zip` and publishes
   the matching `docs/downloads/` copy for the website. Upload the new `dist` zip to the Chrome Web Store only if you
   are publishing there.
5. Chrome Web Store review usually takes from a few hours to several days. You will receive the result by email and
   in the developer dashboard.

---

## 7. Why a backend is required (hosted or self-hosted)

Revlo PR's repository-aware pipeline runs Tree-sitter parsing, repository retrieval (lexical keyword matching on the
free hosted tier; Jina ONNX code embeddings + ChromaDB when self-hosted), multi-agent LangGraph orchestration, static
scanners, and fix verification. Those need Python and a writable filesystem, so the extension is intentionally a thin,
inspectable UI over a Revlo PR backend.

- **Hosted mode (default):** the backend runs on Render's free web service (`render.yaml`) behind HTTPS. It accepts
  only user-supplied BYOK keys, keeps no accounts, stores feedback keyed by a random per-installation ID, uses
  `REVLO_LIGHTWEIGHT_MODE=true` (lexical retrieval, no ONNX/ChromaDB) to fit 512 MB, and performs static verification
  only (no repository code execution). The free tier sleeps after 15 minutes idle and wakes in about a minute. Users
  need no localhost or Python.
- **Local/self-hosted mode:** users can run the same backend with `uvicorn` or the included `Dockerfile` and point the
  extension at it (Local or Custom URL). This enables Ollama offline, full Jina + ChromaDB vector RAG, and full
  pytest-based sandbox verification, and gives the user full control over `CHROMA_PERSIST_DIR` and
  `FEEDBACK_LOG_PATH`.

The extension package stays small, uses strict MV3 CSP with no remote code, and sends provider keys only to the backend
endpoint the user configured. The popup's connection status card always explains whether it reached the Hosted API,
Local backend, or Custom URL, and how to recover if it did not.
