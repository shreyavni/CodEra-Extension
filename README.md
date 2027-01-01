# Revlo PR — Free, BYOK Multi-Agent PR Review Agent

Revlo PR reviews GitHub Pull Requests with **AST-aware repository context**, a **3-agent LangGraph pipeline**, **verified suggested fixes**, and a **closed-loop DPO fine-tuning workflow** from your accept/reject feedback.

It is **free and bring-your-own-key (BYOK)**: use the hosted HTTPS API with your own free Gemini or Groq key — no localhost, no Python install, no account. You can also self-host the included Docker/FastAPI backend for local development or fully offline Ollama.

**Website & download:** [`docs/index.html`](docs/index.html) — live at <https://shreyavni.github.io/Revlo-PR/> (GitHub Pages, `main` / `/docs`), with a direct **Download extension** button, self-hosted fonts, responsive layout, and a matching privacy page at <https://shreyavni.github.io/Revlo-PR/privacy.html>.

> **Hosted API URL:** the extension defaults to `https://shreyavni-codera-backend-nkw7.onrender.com`, a **Render free web service** defined by [`render.yaml`](render.yaml) (no credit card or paid plan) and already live and verified at `/health`. Render free services sleep after 15 minutes idle and take about a minute to wake, so the first request may be slower. To run your own copy, deploy the blueprint or point the extension at your own HTTPS instance via **Custom URL** in the popup — see [Deploying the hosted backend](#deploying-the-hosted-backend).

---

## How it works

```text
Chrome extension (MV3)  ──HTTPS + X-Revlo-Client-Id──▶  Revlo PR backend (hosted or local)
  popup settings                                            FastAPI: /health /review /feedback
  GitHub PR panel                                           │
  Accept/Reject feedback                                    ├─ GitHub: fetch PR + repo snapshot
                                                            ├─ Repo snapshot → lexical keyword retrieval (free hosted)
                                                            ├─   or Tree-sitter AST → Jina embeddings → ChromaDB (full/self-hosted)
                                                            ├─ Static scanners (secrets + Ruff)
                                                            ├─ LangGraph: Hunter → Verifier → Patch Generator
                                                            ├─ Fix verification:
                                                            │    hosted = py_compile + Ruff diff + syntax (static only)
                                                            │    self-hosted = same + pytest in isolated workspace
                                                            └─ LLM provider (your Gemini or Groq key; Ollama local only)
```

```mermaid
flowchart LR
    A[GitHub PR] --> B[Fetch PR diff + repo snapshot]
    B --> C[Tree-sitter AST chunks]
    C --> D[(Full/self-hosted:\nChromaDB + Jina ONNX)]
    B --> R[Free hosted tier:\nlexical keyword retrieval]
    B --> E[Local scanners: secrets + Ruff S/B/F]
    D --> F[Agent 1: Security & Bug Hunter]
    R --> F
    E --> F
    F --> G[Agent 2: Context Verifier]
    D --> G
    R --> G
    G --> H[Agent 3: Patch Generator]
    H --> I{Verify fix}
    I -->|hosted: py_compile + ruff diff + syntax| J[Review result]
    I -->|self-hosted: + pytest| J
    I -->|failed, max 2 retries| H
    J --> K[Show in GitHub panel / optional post to GitHub]
    K --> L[Developer Accept / Reject]
    L --> M[Per-client JSONL feedback -> download DPO dataset]
    M --> N[Unsloth DPO fine-tune Qwen2.5-Coder on Colab]
    N --> O[Baseline vs fine-tuned comparison chart]
```

| Step | What is implemented |
| --- | --- |
| **1. Codebase Indexing** | Full/self-hosted mode uses Tree-sitter to extract functions, classes, imports and call dependencies from 25 file extensions (18 languages), embeds chunks with `jina-embeddings-v2-base-code` (quantized ONNX, runs on CPU), and stores them in **ChromaDB** (incremental via content hashes, bounded for low-RAM machines; `/tmp/chroma` in Docker). The **free hosted Render tier** sets `REVLO_LIGHTWEIGHT_MODE=true` and skips ONNX/Jina/ChromaDB entirely, using the lexical keyword-overlap repository retrieval fallback so it fits in 512 MB RAM. `/health` reports `"rag": "lexical"` for the free tier and `"vector"` for the full build. |
| **2. Multi-Agent Pipeline (LangGraph)** | `Hunter -> Context Verifier -> Patch Generator`, with structured JSON output, retries/fallback models, diff line validation, prompt-injection guard, deterministic scanner hints, and a one-line fix generator. Supports **Gemini and Groq** with user-supplied keys; **Ollama** is supported only in local/self-hosted mode. |
| **3. Fix Verification** | Applies each suggested fix in an isolated temp workspace. **Hosted mode** runs static checks only: `py_compile`, Ruff (`ruff` only fails on **newly introduced** issues), and Tree-sitter or Node syntax checks for non-Python files. **Self-hosted mode** additionally runs `pytest` in a reusable venv. Failed fixes go back to Agent 3 (max 2 retries); unverifiable fixes are **withheld**. |
| **4. Closed-Loop DPO** | Browser extension records Accept/Reject decisions. Feedback is stored per anonymous installation ID (`X-Revlo-Client-Id`). Export downloads `revlo-dpo-dataset.jsonl` with `prompt`/`chosen`/`rejected` pairs. `backend/train_dpo.py` fine-tunes Qwen2.5-Coder with Unsloth on Colab free T4. `evaluation/dpo_comparison.py` plots baseline vs fine-tuned preference accuracy. |

---

## Repository layout

```text
backend/
  main.py              FastAPI server (/review, /feedback, /health), hosted safety limits
  runtime_config.py    REVLO_HOSTED_MODE / REVLO_LIGHTWEIGHT_MODE switches
  cli.py               CLI runner (great for GitHub Actions)
  agents.py            LangGraph 3-agent pipeline, prompts, diff line guards, summary
  llm_client.py        Unified structured-JSON LLM client: Gemini / Groq / Ollama
  code_indexer.py      Tree-sitter AST chunking + dependency extraction + syntax check
  vector_store.py      Incremental ChromaDB index (persistent locally, /tmp hosted)
  jina_embedding.py    ONNX code embedding function (mini-batched)
  rag_engine.py        Overlapping text-chunk helper used by the indexer fallback
  static_analysis.py   Free scanner hints (secret regex + Ruff bandit/bugbear rules)
  sandbox.py           Patch application + verification (static-only in hosted mode)
  github_client.py     PR fetch (zipball snapshot), inline review posting, summary fallback
  feedback.py          Per-installation feedback store, stats, DPO dataset export
  train_dpo.py         Unsloth DPO training script (GPU-only deps imported lazily)
  requirements.txt     Full backend dependencies (vector RAG: ChromaDB + ONNX + Jina)
  requirements-hosted.txt Minimal free-tier hosted dependencies (no ChromaDB/ONNX)
  requirements-dpo.txt DPO/Colab dependencies
  test_*.py            Unit tests (API, sandbox, feedback, extension, packaging, site)
evaluation/
  benchmark.py         Single Prompt vs RAG Only vs Full Revlo PR benchmark
  dataset.json         Labeled PR samples
  dpo_comparison.py    Baseline vs DPO fine-tuned preference accuracy + chart
extension/             Chrome Manifest V3 extension (hosted BYOK by default; local/custom optional)
  manifest.json        MV3 manifest with icons, service worker, minimal permissions
  background.js        Service worker: API base resolution, client ID, review port, feedback API
  content.js           Shadow-DOM review UI injected on GitHub PR pages
  panel.css            Isolated review panel styles (dark/light, loaded via web_accessible_resources)
  content.css          Host element reset styles
  popup.html/.css/.js  Settings (backend connection, providers, keys) + Feedback/DPO popup
  icons/               16/32/48/128 px extension icons
scripts/
  package_extension.py Validates the extension, builds the zip, updates docs/downloads
docs/
  index.html/css/js    Project website (hero card deck, features, how it works, showcase, FAQ, download)
  fonts/              Self-hosted Manrope, Space Grotesk, JetBrains Mono (woff2 + OFL licenses)
  downloads/           Current extension zip served by the website download button
  DPO_COLAB.md         Step-by-step Colab DPO guide
  PRIVACY.md           Privacy policy (Markdown)
  privacy.html         Standalone privacy policy page styled to match the site (GitHub Pages ready)
  CHROME_WEB_STORE.md  Complete store listing, permission justifications, test plan, checklist
  store/               Store screenshots (1280x800), promo tile (440x280), and Revlo PR logo assets
Dockerfile              Full hosted backend image (python:3.12-slim, port ${PORT:-7860})
render.yaml             Render free web service Blueprint ($0, no credit card, lightweight mode)
.dockerignore
.env.example            Local + hosted environment template (copy to .env; never commit .env)
.github/workflows/      CI tests/lint/extension packaging + optional automated PR review workflow
```

---

## Quick start (users — hosted extension)

1. Open the live project website at <https://shreyavni.github.io/CodEra-Extension/> (or [`docs/index.html`](docs/index.html) locally) and click **Download extension**.
2. Unzip the archive, open `chrome://extensions`, enable **Developer mode**, click **Load unpacked**, and select the unzipped folder (or the `extension/` folder from source).
3. Click the **Revlo PR** toolbar icon. On the **Settings** tab:
   - Keep **Backend** set to **Hosted (recommended)** (calls the HTTPS Revlo PR API — no localhost or Python needed).
   - Choose **Gemini** or **Groq**, paste your own free API key, and press **Save settings**.
     - Gemini free key: <https://aistudio.google.com/app/apikey>
     - Groq free key: <https://console.groq.com/keys>
   - Optionally add a GitHub token (needed for private repos or posting comments) and enable **Post comments to GitHub**.
4. Open any GitHub pull request and click **Review PR** in the bottom-right corner. The first request after 15 minutes of inactivity wakes the free hosted API (about a minute); the popup shows a "waking free hosted API if asleep" status and the extension waits for it.
5. Open the popup's **Feedback / DPO** tab to see your own accepted/rejected totals, recent decisions, each finding's exact DPO preference pair, and buttons to **change**, **clear**, **refresh**, or **export**.

The review panel is isolated in a Shadow DOM, follows GitHub's dark/light theme, and shows severity, confidence, filters, the summary, verification badges, copyable verified fixes (unverified fixes are withheld), and **Accept / Reject (false positive or bad fix)** buttons that sync to your per-installation feedback on the backend. Accept prefers the suggested fix in DPO; Reject prefers the original code. Rejecting a verified fix with high confidence (80%+) asks for confirmation first. Decisions are stored once per finding, so changing Accept ↔ Reject or clearing a decision updates both the backend and the open review panel. The panel keeps the last 8 reviews cached per PR so you can reopen a review without paying for the same LLM call twice.

**BYOK and privacy:** your provider key and optional GitHub token stay in `chrome.storage.local` and are sent over HTTPS only with each request to the Revlo PR API endpoint you configured. The hosted backend uses them in memory for that request and never writes them to disk or logs. It leaves its server-side provider key variables empty. Ollama is hidden and rejected in hosted mode; switch **Backend** to **Local** (or **Custom URL** for your own self-hosted HTTPS backend) to use it.

**How the extension talks to the API:** every backend request goes through the MV3 background service worker (not the GitHub page), so GitHub's page CSP/CORS and mixed-content rules never interfere. The extension generates a random installation ID once (`crypto.randomUUID()`, stored as `revloClientId`) and sends it as `X-Revlo-Client-Id`, which the hosted API requires to isolate feedback per installation. Long reviews use a long-lived port with a keep-alive ping every 15 seconds and are cancelled cleanly when you click **Cancel** or navigate away. Permissions are `storage`, host access to `github.com`, the hosted API and localhost, plus optional host permissions requested only when you add a custom HTTPS URL.

### Project website

The landing page lives in [`docs/index.html`](docs/index.html) with [`docs/site.css`](docs/site.css), [`docs/site.js`](docs/site.js), and self-hosted fonts in [`docs/fonts/`](docs/fonts/). It is live at <https://shreyavni.github.io/CodEra-Extension/> (GitHub Pages, `main` / `/docs`), and the privacy policy at [`docs/privacy.html`](docs/privacy.html) shares the same design system.

The site is a zero-build static page with no analytics or third-party CDN requests:

- **Typography:** Manrope for text, Space Grotesk for display headings, and JetBrains Mono for code, self-hosted as `woff2` with their OFL licenses.
- **Header and navigation:** sticky header with a scroll-progress bar, an animated active-section nav pill, and a mobile menu with animated hamburger lines, Escape/outside-click close, and focus return.
- **Hero and feature cards:** a staged card deck with auto-rotation, previous/next controls, swipe/pointer support, a progress meter, and a linked feature index; bento cards have a pointer-follow spotlight.
- **Showcase and FAQ:** accessible screenshot tabs with a lightbox (Escape/focus return), an exclusive FAQ accordion with a sticky two-column desktop layout, and a copy-button for the install command.
- **Motion and accessibility:** `prefers-reduced-motion` support, visible focus outlines on light and dark surfaces, skip link, balanced/pretty text wrapping, and responsive layouts verified at 390, 768, 1024, and 1440 px.
- **Download:** the **Download extension** button points at `docs/downloads/revlo-extension-v1.2.0.zip`, kept in sync with `extension/` by `scripts/package_extension.py`.

Preview it locally with any static server:

```powershell
backend\venv312\Scripts\python.exe -m http.server 8080 --directory docs
# open http://127.0.0.1:8080/
```

GitHub Pages is already enabled (**Source: Deploy from a branch → `main` / `/docs`**). To publish updates, commit and push `docs/` to `main`; no extra hosting is needed.

---

## Self-hosting / local development

### Option A — run the backend locally (Python, optional Ollama)

```powershell
# from the repository root
python -m venv backend\venv312
backend\venv312\Scripts\python.exe -m pip install -r backend\requirements.txt
# Linux/macOS: source backend/venv/bin/activate && pip install -r backend/requirements.txt

Copy-Item .env.example .env   # optional: server-side GEMINI_API_KEY / GROQ_API_KEY for CLI/local API
cd backend
.\venv312\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Health check: `http://127.0.0.1:8000/health` returns `"hosted": false`, `"verification": "sandbox"`, `"rag": "vector"`, and providers `gemini`, `groq`, `ollama`.

To run the same lightweight mode used by the free Render tier locally, install `backend/requirements-hosted.txt` instead of `requirements.txt` and set `REVLO_HOSTED_MODE=true` and `REVLO_LIGHTWEIGHT_MODE=true`; this skips ChromaDB/ONNX and uses lexical repository retrieval.

Then in the extension popup choose **Backend → Local** (`http://127.0.0.1:8000`). Local mode keeps the older fallback behavior: if the request omits `api_key`, the local server may use `GEMINI_API_KEY` / `GROQ_API_KEY` from `.env`, and `/feedback` defaults to the `"local"` client when no client header is sent.

> The embedding model is downloaded once from Hugging Face and cached locally (~80–150 MB quantized). In local mode the verification sandbox can execute repository tests from the PR snapshot in a temporary workspace — only run untrusted PRs in an environment where that is acceptable.

### Option B — run the hosted container locally

```powershell
docker build -t revlo-backend .
docker run --rm -p 7860:7860 revlo-backend
# open http://127.0.0.1:7860/health
```

The image enables hosted mode by default (`REVLO_HOSTED_MODE=true`, static-only verification, no server key fallback, `X-Revlo-Client-Id` required). Add an optional custom URL such as `http://127.0.0.1:7860` in the popup to test against it.

---

## Deploying the hosted backend

The repository supports three hosted deployment options. **Render** is the recommended one because its free web service requires **no credit card, no PRO subscription, and no billing account**. The root [`Dockerfile`](Dockerfile) (full RAG) works on any container host that injects `PORT` (defaults to `7860`); Render's Blueprint uses the lighter native Python runtime instead.

### Render (recommended — genuinely free, no credit card)

The root [`render.yaml`](render.yaml) Blueprint creates a **free** Render web service named `shreyavni-codera-backend` at `https://shreyavni-codera-backend.onrender.com` (the extension's default hosted URL). It runs `uvicorn` on Render's native Python 3.12 runtime and installs the minimal [`backend/requirements-hosted.txt`](backend/requirements-hosted.txt) (no ChromaDB, ONNX, or embedding model).

1. Create a free Render account at <https://dashboard.render.com/register> using GitHub sign-in. **Do not add a payment method** — the free plan needs none.
2. In the Render Dashboard choose **New → Blueprint**, connect the `shreyavni/CodEra-Extension` repository, and apply `render.yaml`. Render creates the free web service and deploys it automatically. If you prefer manual setup, choose **New → Web Service** with:
   - Runtime: **Python 3.12** (`PYTHON_VERSION=3.12.8`)
   - Build command: `pip install -r backend/requirements-hosted.txt`
   - Start command: `uvicorn main:app --app-dir backend --host 0.0.0.0 --port $PORT`
   - Plan: **Free**
   - Health check path: `/health`
   - Environment variables: `REVLO_HOSTED_MODE=true`, `REVLO_LIGHTWEIGHT_MODE=true`, `REVLO_ALLOWED_ORIGINS=*`, `REVLO_MAX_CONCURRENT_REVIEWS=1`, `REVLO_MAX_ARCHIVE_MB=10`, `REVLO_MAX_REQUEST_BYTES=1000000`, `REVLO_RATE_LIMIT_REVIEWS=10`, `REVLO_RATE_LIMIT_FEEDBACK=60`, `REVLO_RATE_LIMIT_WINDOW_SECONDS=300`, `CHROMA_PERSIST_DIR=/tmp/chroma`, `FEEDBACK_LOG_PATH=/tmp/feedback/preferences.jsonl`, `HF_HOME=/tmp/hf`, `ANONYMIZED_TELEMETRY=false`, `DEBUG=false`. Leave all provider keys empty; users bring their own.
   - Service name: `shreyavni-codera-backend` (this determines the `onrender.com` URL the extension expects).
3. Open `https://shreyavni-codera-backend.onrender.com/health` and confirm `"hosted": true`, `"verification": "static"`, `"rag": "lexical"`, and providers `["gemini", "groq"]`. The first load after deploying or waking can take about a minute.
4. If Render assigns a different URL (for example, the service name was already taken), update `DEFAULT_HOSTED_API_BASE` in `extension/shared.js`, the matching `host_permissions` entry in `extension/manifest.json`, the `/docs` link in `extension/popup.html`, the docs/site URLs, and rebuild the zip with `scripts/package_extension.py` (tests enforce consistency).

**Render free-plan notes (verified against Render docs):** 512 MB RAM / 0.1 CPU; spins down after 15 minutes without inbound traffic and takes about one minute to wake (the extension waits up to 75 seconds and keeps the MV3 worker alive during wake-up); 750 instance hours per calendar month; ephemeral filesystem, so `/tmp` feedback and RAG data reset on spin-down/restart/redeploy; 5 GB/month included outbound bandwidth. If you add no payment method and exceed a monthly limit, Render suspends the free service until the limit resets instead of billing you. The free tier uses **lightweight lexical repository retrieval** instead of Jina ONNX embeddings + ChromaDB so it fits in 512 MB; full RAG remains available on local/self-hosted or larger containers. Hosted verification is static-only (no repository code execution), and the `JSONL` feedback log is ephemeral.

### Hugging Face Docker Space (optional — requires PRO for Docker Spaces)

1. Create a Hugging Face account, a **Write** token at <https://huggingface.co/settings/tokens>, and make sure the account has an active PRO subscription if you want a Docker Space.
2. Put `HF_TOKEN=hf_...` in the repo-root `.env` (loaded by the script) or set `$env:HF_TOKEN`, then deploy with the helper script. It creates/updates the Docker Space, stages only the backend runtime files, and writes the required HF `README.md` front matter with `app_port: 7860`:
   ```powershell
   # option A: HF_TOKEN=hf_... is already in .env
   backend\venv312\Scripts\python.exe scripts\deploy_hf_space.py --repo-id shreyavni/revlo-backend --wait 600
   # option B: set it for this shell only
   $env:HF_TOKEN = "hf_..."   # never commit this
   backend\venv312\Scripts\python.exe scripts\deploy_hf_space.py --repo-id shreyavni/revlo-backend --wait 600
   ```
   Or preview the staged files first with `--dry-run`. The Space builds the root `Dockerfile` automatically. If the script prints HTTP 402, the token is valid but the account lacks the PRO/Docker Space entitlement - use a PRO account or deploy the same Dockerfile elsewhere (such as Render or Cloud Run).
   The extension defaults to the Render URL; if you use a Hugging Face Space instead, update `DEFAULT_HOSTED_API_BASE` in `extension/shared.js`, and the matching `host_permissions` + `/docs` link in `extension/manifest.json` and `extension/popup.html` (the tests enforce they stay consistent).
   Manual alternative: create a **Docker / Blank** Space, then upload `Dockerfile`, `.dockerignore`, and only the runtime files in `backend/` plus a `README.md` whose YAML front matter includes `sdk: docker` and `app_port: 7860`. Do not push the whole repo into the Space, because the root `README.md` is not a Space config and `docs/`/`extension/` are not needed.
3. Optional Space variables/secret settings (leave provider keys **empty** — users bring their own):
   - `REVLO_HOSTED_MODE=true` (already set in the image)
   - `REVLO_ALLOWED_ORIGINS=*` (or restrict to your extension origins; credentials are never accepted)
   - `REVLO_MAX_CONCURRENT_REVIEWS=3`, `REVLO_RATE_LIMIT_REVIEWS=20`, `REVLO_RATE_LIMIT_FEEDBACK=120`, `REVLO_RATE_LIMIT_WINDOW_SECONDS=300`, `REVLO_MAX_REQUEST_BYTES=1000000`, `REVLO_MAX_ARCHIVE_MB=15`
   - `DEBUG=false`
4. Open `https://<owner>-revlo-backend.hf.space/health` and confirm `"hosted": true`, `"verification": "static"`, `"rag": "vector"` (the Dockerfile uses full RAG), and providers `["gemini", "groq"]`.
5. Rebuild/publish the extension zip with `scripts/package_extension.py` and verify a review end-to-end from the unpacked extension.

Notes for Spaces: Spaces can sleep after inactivity, so the first request may take several seconds to wake; the popup explains this in its connection error. Container filesystem writes (`/tmp/chroma`, `/tmp/feedback/preferences.jsonl`) are ephemeral and can reset on restart/redeploy. Only static verification runs in hosted mode, so no repository code is executed.

### Google Cloud Run (alternative container host)

```bash
gcloud run deploy revlo-backend \
  --source . \
  --port 7860 \
  --allow-unauthenticated \
  --memory 1Gi \
  --cpu 1 \
  --max-instances 1 \
  --set-env-vars REVLO_HOSTED_MODE=true,REVLO_ALLOWED_ORIGINS=*,DEBUG=false,CHROMA_PERSIST_DIR=/tmp/chroma,FEEDBACK_LOG_PATH=/tmp/feedback/preferences.jsonl
```

Cloud Run has a free monthly usage tier (it **requires a Google Cloud billing account**, so it is not a no-card option), supports the root `Dockerfile` via `--source .`, and serves HTTPS. Then either update `DEFAULT_HOSTED_API_BASE` in `extension/shared.js`/`extension/manifest.json`/`extension/popup.html` to your `https://<service>-<hash>.<region>.run.app` URL or use **Backend → Custom URL** in the popup (the extension requests optional host permission for custom URLs). Keep `--max-instances=1` so the in-memory rate limiter/concurrency cap covers the whole service; feedback stored on `/tmp` is per-instance/ephemeral unless you mount storage.

### Hosted safety model

When `REVLO_HOSTED_MODE=true`:

- **Static-only verification:** `sandbox.py` never creates a venv or runs `pytest`; it runs `py_compile`, Ruff comparison against the original line, and Tree-sitter/Node syntax checks only.
- **BYOK only:** the server ignores `GEMINI_API_KEY` / `GROQ_API_KEY` environment variables and requires `api_key` in each request for Gemini/Groq. Ollama is rejected with HTTP 400.
- **Per-installation feedback:** `/feedback*` endpoints require a valid `X-Revlo-Client-Id` header (8–128 chars, `[A-Za-z0-9._-]`); stats, overview, delete, and DPO export are scoped to that client.
- **Input limits:** PR URLs must match `https://github.com/<owner>/<repo>/pull/<number>`; request fields have length limits; request bodies over `REVLO_MAX_REQUEST_BYTES` return HTTP 413.
- **Abuse limits:** sliding-window rate limits for reviews and feedback return HTTP 429 with `Retry-After`; hosted mode enforces them per client **and per source IP**, uses a smaller 15 MB zipball cap, and a concurrency semaphore caps simultaneous reviews.
- **No secrets persisted or logged:** provider keys and GitHub tokens are only passed in memory to the request; never written to feedback rows, Chroma, or logs. Keep `.env` empty of provider keys in hosted mode and never commit `.env`.
- **Lightweight free tier:** `REVLO_LIGHTWEIGHT_MODE=true` skips ONNX/Jina embeddings and ChromaDB (they are lazily imported only when vector RAG runs), using lexical repository retrieval so the service fits in Render's 512 MB free instance. This is disclosed on the website, privacy policy, README, and in `/health` (`"rag": "lexical"` vs `"vector"`).
- `/health` reports `hosted: true`, `providers: ["gemini", "groq"]`, `verification: "static"`, and `rag` (`"lexical"` on the free Render tier, `"vector"` otherwise).

---

## Package and publish the extension

```powershell
# Validate manifest, icons, CSP rules, referenced files, build zip, and publish website download
backend\venv312\Scripts\python.exe scripts\package_extension.py

# Validate only (no zip)
backend\venv312\Scripts\python.exe scripts\package_extension.py --check-only
```

The upload artifact is written to `dist/revlo-extension-v1.2.0.zip`, and the same archive is copied to `docs/downloads/revlo-extension-v1.2.0.zip` for the website (older version zips in `docs/downloads/` are removed).

The full Chrome Web Store submission kit — listing copy, permission justifications, privacy-practice answers, reviewer test instructions, assets, and checklist — is in [`docs/CHROME_WEB_STORE.md`](docs/CHROME_WEB_STORE.md). The privacy policy is [`docs/PRIVACY.md`](docs/PRIVACY.md) (and a standalone page at [`docs/privacy.html`](docs/privacy.html)).

Store assets in `docs/store/`:

| Asset | Size |
| --- | --- |
| `revlo-mark.png` | 189×208 transparent ink Revlo PR logo mark placed on yellow tiles across the website, privacy page, extension panel/launcher, and store art |
| `revlo-icon.png` | 512×512 yellow app tile with the ink Revlo PR mark (source for the extension and store icons) |
| `icon-128.png` | 128×128 Revlo PR store icon |
| `revlo-favicon.png` | 64×64 website favicon |
| `screenshot-1-review-1280x800.png` | 1280×800 review panel on a PR page |
| `screenshot-2-settings-1280x800.png` | 1280×800 settings popup overview |
| `screenshot-3-feedback-1280x800.png` | 1280×800 Accept / Reject DPO feedback state |
| `promo-tile-440x280.png` | 440×280 small promo tile |

Publishing to the Chrome Web Store is **not required** and requires a paid developer account. The supported distribution path is the website download zip loaded unpacked in Chrome (`chrome://extensions` → Developer mode → Load unpacked). The store kit is kept for anyone who chooses to submit later.

---

## CLI

```powershell
# Gemini (uses GEMINI_API_KEY from env or --api-key)
backend\venv312\Scripts\python.exe backend\cli.py https://github.com/owner/repo/pull/123

# Groq free tier
backend\venv312\Scripts\python.exe backend\cli.py https://github.com/owner/repo/pull/123 --provider groq

# Local Ollama (no API key, no data leaves your machine; local/self-hosted only)
ollama pull qwen2.5-coder:7b
backend\venv312\Scripts\python.exe backend\cli.py https://github.com/owner/repo/pull/123 --provider ollama

# Post review to GitHub and save JSON
backend\venv312\Scripts\python.exe backend\cli.py https://github.com/owner/repo/pull/123 --post --output review.json
```

The CLI is intended for local/self-hosted runs (`REVLO_HOSTED_MODE=false`); the hosted API only accepts Gemini/Groq with user-supplied keys.

---

## Tests, lint, and extension checks

```powershell
backend\venv312\Scripts\python.exe -m pytest
backend\venv312\Scripts\python.exe -m ruff check backend evaluation scripts
node --check extension\background.js
node --check extension\content.js
node --check extension\popup.js
node --check docs\site.js
backend\venv312\Scripts\python.exe scripts\package_extension.py --check-only
```

Tests cover the API (local + hosted mode: client ID enforcement, Ollama rejection, BYOK key handling, secret redaction, URL validation, request-size/per-IP/per-client rate and concurrency limits, per-client feedback isolation and export), sandbox verification (hosted static-only path and `verification_mode`), feedback store/DPO export, plus extension manifest, hosted API URL consistency, packaging, and website download checks.

---

## API

Base URL: hosted `https://shreyavni-codera-backend.onrender.com` (Render free blueprint; or your own deployment); local `http://127.0.0.1:8000`.

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/` | Redirects to interactive API docs (`/docs`) |
| `GET` | `/health` | Status, version, `hosted` flag, providers (`gemini`/`groq` hosted; plus `ollama` local), `verification` (`"static"` hosted / `"sandbox"` local), and `rag` (`"lexical"` lightweight hosted / `"vector"` full mode) |
| `POST` | `/review` | Run the full pipeline. Body: `pr_url` (must be a GitHub PR URL), `provider` (`gemini`/`groq`; `ollama` local only), `api_key` (required for Gemini/Groq in hosted mode; legacy `gemini_api_key` accepted), `model`, `github_token`, `post_to_github`, `include_style_tips`. Returns comments (each with `verification_mode`: `"static"` or `"sandbox"`), summary, post status, indexed file count, provider/model, `verification`, and `duration_ms`. Fails fast with HTTP 400 if `post_to_github` is true without `github_token`; provider failures return HTTP 502 with a clean, secret-redacted message. |
| `POST` | `/feedback` | Upsert an `accepted`/`rejected` verdict for one finding (`pr_url`, `filename`, `line`, `comment`, `category`), scoped to the `X-Revlo-Client-Id` header (`"local"` default in local mode). Changing a decision replaces the earlier row for that finding. |
| `GET` | `/feedback` | Deduplicated stats plus recent decisions (`?limit=20`), scoped to the client, each with its exact `dpo_pair` (`chosen`/`rejected`) when usable. |
| `DELETE` | `/feedback` | Clear the client's decision for one finding by `pr_url`, `filename`, `line`, `comment`, and `category`. |
| `GET` | `/feedback/stats` | Unique-finding acceptance rate, counts by category, and number of distinct findings with usable DPO pairs, scoped to the client. |
| `POST` | `/feedback/export-dpo` | Returns the client's deduplicated DPO dataset as JSON: `{exported, skipped_malformed, filename: "revlo-dpo-dataset.jsonl", content}`. Keeps only the newest decision per finding; no server-side file is written. The popup downloads `content` as a JSONL file. |

Hosted requests must include `X-Revlo-Client-Id: <8–128 chars [A-Za-z0-9._-]>` (the extension generates it once per install). Local requests may omit it and default to `"local"`.

Errors: `400` validation/BYOK errors, `413` request too large, `429` rate/concurrency limit (with `Retry-After`), `502` provider/GitHub errors.

---

## Configuration (`.env` / environment variables)

| Variable | Default | Purpose |
| --- | --- | --- |
| `REVLO_HOSTED_MODE` | `false` (Dockerfile sets `true`) | Enables hosted safety rules: required client ID, static-only verification, no env-key fallback, Ollama rejected |
| `REVLO_LIGHTWEIGHT_MODE` | `false` (Render Blueprint sets `true`) | Skips ChromaDB/ONNX/Jina and uses lexical repo retrieval so the backend fits in 512 MB free instances |
| `GEMINI_API_KEY` / `GROQ_API_KEY` | empty | Optional **local-mode** server-side default keys; ignored in hosted mode (leave empty for hosted) |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Local Ollama endpoint (local mode only) |
| `GITHUB_TOKEN` | empty | CLI/workflow token for private repos and posting reviews |
| `REVLO_PROVIDER` | `gemini` | Default provider for the CLI when `--provider` is omitted |
| `CHROMA_PERSIST_DIR` | `backend/chroma` | Vector store location (`/tmp/chroma` in Docker) |
| `FEEDBACK_LOG_PATH` | `backend/feedback/preferences.jsonl` | Feedback JSONL (`/tmp/feedback/preferences.jsonl` in Docker) |
| `REVLO_ALLOWED_ORIGINS` | `*` | Comma-separated CORS origins (credentials are never accepted) |
| `REVLO_MAX_REQUEST_BYTES` | `1000000` | Max HTTP request body size (HTTP 413 over limit) |
| `REVLO_MAX_CONCURRENT_REVIEWS` | `4` | Simultaneous `/review` executions per process (HTTP 429 when full) |
| `REVLO_RATE_LIMIT_REVIEWS` | `20` | Reviews allowed per client per window in local mode, and per client **and source IP** in hosted mode (0 disables) |
| `REVLO_RATE_LIMIT_FEEDBACK` | `120` | Feedback writes per client (and source IP in hosted mode) per window (0 disables) |
| `REVLO_RATE_LIMIT_WINDOW_SECONDS` | `300` | Sliding window length for rate limits |
| `DEBUG` | `false` | Verbose logging (never logs secrets) |
| `SANDBOX_TIMEOUT_SECONDS` | `180` | Per-command sandbox timeout (self-hosted test runs) |
| `REVLO_MAX_INDEX_CHARS` | `1500000` | Cap on repo chars embedded per PR |
| `REVLO_MAX_ARCHIVE_MB` | `30` local / `15` hosted (Dockerfile sets `15`; Render Blueprint sets `10`) | Cap on GitHub zipball snapshot size |
| `REVLO_MAX_REPO_CHARS` | `2500000` | Cap on extracted repo chars |
| `LLM_RETRY_SLEEP` | `2` | Backoff base seconds for transient LLM errors |

Keep `.env` ignored and never commit secrets. In hosted deployments, set provider keys empty so users always bring their own.

---

## Step 4: DPO fine-tuning (free Colab T4)

1. Use the extension and Accept/Reject suggestions (or change/clear them later in the popup's **Feedback / DPO** tab).
2. Export from the popup's **Export DPO dataset** button — it downloads `revlo-dpo-dataset.jsonl` from your per-installation feedback. Each finding contributes at most one pair, using its latest decision; Accept prefers the suggested fix and Reject prefers the original code.
   - API equivalent: `POST /feedback/export-dpo` with your `X-Revlo-Client-Id` header in hosted mode (or no header locally). The response JSON contains `filename` and `content` (the JSONL text); no server-side file is created.
3. Follow [`docs/DPO_COLAB.md`](docs/DPO_COLAB.md) to train with Unsloth (`backend/train_dpo.py`).
4. Compare baseline vs fine-tuned model:

```powershell
python evaluation/dpo_comparison.py \
  --dataset revlo-dpo-dataset.jsonl \
  --adapter dpo-model \
  --output evaluation/results
```

Outputs `dpo_comparison.json` and `dpo_comparison.png`.

---

## Evaluation benchmark

```powershell
# set GEMINI_API_KEY first
backend\venv312\Scripts\python.exe evaluation\benchmark.py --limit 10
```

Compares **Single Prompt**, **RAG Only**, and **Full Revlo PR (Multi-Agent + verification)** using precision, recall, F1, false-positive rate and latency on `evaluation/dataset.json`.

---

## Notes and limitations

- **Hosted verification is static-only.** The hosted service runs `py_compile`, Ruff diff, and syntax checks; it never executes repository tests. A self-hosted/local backend can additionally run `pytest` in an isolated temp workspace with a separate venv, which is not a full container/VM — do not run untrusted PRs with production secrets available in your environment.
- **The default hosted URL is live on Render's free plan.** `https://shreyavni-codera-backend.onrender.com` responds at `/health` with `hosted: true`, `verification: "static"`, and `rag: "lexical"`; because it is a free service, it sleeps after 15 minutes idle and can take up to a minute to wake. If you fork or deploy under a different hostname, update `extension/shared.js`, `extension/manifest.json`, `extension/popup.html`, README/docs/site/tests together, then rebuild the ZIP.
- **Free hosted tier sleeps and is lightweight.** Render free services spin down after 15 minutes of inactivity and wake in about a minute (the popup/extension waits and explains this); the free tier uses lexical repository retrieval instead of Jina/ChromaDB to fit 512 MB RAM, with `/health` reporting `"rag": "lexical"`.
- **Hosted feedback is ephemeral and single-process.** Free container filesystems reset on spin-down/restart/redeploy; rate limits and the concurrency cap are in-memory per process (set one instance or use external limits when scaling).
- **Ollama is local-only.** It is hidden in the popup unless the extension is in Local mode (or a localhost Custom URL) and is rejected by the hosted API. Self-hosters can still use Ollama fully offline.
- Ollama and Groq model quality varies; Gemini 3.5 Flash is the strongest default on the free tier (with Gemini 3.5 Flash-Lite as automatic fallback). If Google retires a model for your API key, set a newer model in the popup's Model override field.
- GitHub posting requires a token with `pull-requests: write`; public read-only reviews work without a token but hit anonymous rate limits.
- **Extension keys live in Chrome's local storage unencrypted** (like any browser extension setting). Use limited-scope tokens and revoke keys you no longer need.

## License

Copyright (c) 2027 Avni Shukla.

**Revlo PR** is free to use, fork, modify, and share for **non-commercial purposes only** under the [PolyForm Noncommercial License 1.0.0](LICENSE), provided you retain the original copyright and attribution notices. **You may not sell this software, use it for commercial purposes, or claim it as your own work.**

See the [`LICENSE`](LICENSE) file for full terms and conditions.


> Note: because of the non-commercial and attribution restrictions, this is a source-available license rather than an OSI-approved open-source license.
