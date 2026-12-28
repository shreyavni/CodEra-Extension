# CodEra — Free & Open-Source Multi-Agent PR Review Agent

CodEra reviews GitHub Pull Requests with **AST-aware repository context**, a **3-agent LangGraph pipeline**, a **sandbox that proves suggested fixes pass tests before posting**, and a **closed-loop DPO fine-tuning workflow** from your accept/reject feedback.

Works with **free APIs** (Google Gemini free tier, Groq free tier) or **100% local Ollama** — no paid infrastructure required.

**Website & download:** [`docs/index.html`](docs/index.html) (GitHub Pages-ready landing page with a direct **Download extension** button) · live URL after enabling Pages: <https://shreyavni.github.io/CodEra-Extension/>

---

## Architecture

```mermaid
flowchart LR
    A[GitHub PR] --> B[Fetch PR diff + repo snapshot]
    B --> C[Tree-sitter AST chunks]
    C --> D[(ChromaDB persistent index\nJina code embeddings, local ONNX)]
    B --> E[Local scanners: secrets + Ruff S/B/F]
    D --> F[Agent 1: Security & Bug Hunter]
    E --> F
    F --> G[Agent 2: Context Verifier]
    D --> G
    G --> H[Agent 3: Patch Generator]
    H --> I[Sandbox verify: py_compile + pytest + ruff diff]
    I -->|failed, max 2 retries| H
    I -->|passed / not required| J[Post verified review to GitHub]
    J --> K[Developer Accept / Reject]
    K --> L[JSONL preferences -> export DPO dataset]
    L --> M[Unsloth DPO fine-tune Qwen2.5-Coder on Colab]
    M --> N[Baseline vs fine-tuned comparison chart]
```

| Step | What is implemented |
| --- | --- |
| **1. Codebase Indexing** | Tree-sitter extracts functions, classes, imports and call dependencies from 25 file extensions (18 languages). Chunks are embedded locally with `jina-embeddings-v2-base-code` (quantized ONNX, runs on CPU) and stored in **persistent ChromaDB**. Indexing is **incremental** (content hashes skip unchanged chunks) and bounded for low-RAM machines. |
| **2. Multi-Agent Pipeline (LangGraph)** | `Hunter -> Context Verifier -> Patch Generator`, with structured JSON output, retries/fallback models, diff line validation, prompt-injection guard, deterministic scanner hints, and a one-line fix generator. Supports **Gemini, Groq and Ollama**. |
| **3. Verification Sandbox** | Applies each suggested fix in an isolated temp workspace and runs `py_compile`, `pytest` and Ruff (`ruff` only fails on **newly introduced** issues, so pre-existing lint does not block fixes). Failed fixes go back to Agent 3 (max 2 retries). Non-Python files get a Tree-sitter syntax check. Unverifiable fixes are **withheld** from GitHub. |
| **4. Closed-Loop DPO** | Browser extension records Accept/Reject decisions. Export creates `prompt`/`chosen`/`rejected` JSONL. `train_dpo.py` fine-tunes Qwen2.5-Coder with Unsloth on Colab free T4. `evaluation/dpo_comparison.py` plots baseline vs fine-tuned preference accuracy. |

---

## Repository layout

```text
backend/
  main.py              FastAPI server (/review, /feedback, /feedback/stats, /feedback/export-dpo)
  cli.py               CLI runner (great for GitHub Actions)
  agents.py            LangGraph 3-agent pipeline, prompts, diff line guards, summary
  llm_client.py        Unified structured-JSON LLM client: Gemini / Groq / Ollama
  code_indexer.py      Tree-sitter AST chunking + dependency extraction + syntax check
  vector_store.py      Persistent incremental ChromaDB index
  jina_embedding.py    Local ONNX code embedding function (mini-batched)
  rag_engine.py        Overlapping text-chunk helper used by the indexer fallback
  static_analysis.py   Free local scanner hints (secret regex + Ruff bandit/bugbear rules)
  sandbox.py           Patch application + isolated venv verification
  github_client.py     PR fetch (zipball snapshot), inline review posting, summary fallback
  feedback.py          Feedback upsert/dedupe store, recent list, stats, DPO dataset export
  train_dpo.py         Unsloth DPO training script (GPU-only deps imported lazily)
  requirements.txt     Backend dependencies
  requirements-dpo.txt DPO/Colab dependencies
  test_*.py            Unit tests (including extension manifest, packaging, site tests)
evaluation/
  benchmark.py         Single Prompt vs RAG Only vs Full CodEra benchmark
  dataset.json         Labeled PR samples
  dpo_comparison.py    Baseline vs DPO fine-tuned preference accuracy + chart
extension/             Chrome Manifest V3 extension (BYOK, Gemini/Groq/Ollama)
  manifest.json        MV3 manifest with icons, service worker, minimal permissions
  background.js        Service worker: all backend calls, review port, keep-alive, cancel, feedback API
  content.js           Shadow-DOM review UI injected on GitHub PR pages
  panel.css            Isolated review panel styles (dark/light, loaded via web_accessible_resources)
  content.css          Host element reset styles
  popup.html/.css/.js  Polished Settings + Feedback/DPO popup (providers, health, decisions, export)
  icons/               16/32/48/128 px extension icons
scripts/
  package_extension.py Validates the extension, builds the Chrome Web Store zip, updates docs/downloads
docs/
  index.html/css/js    Project website (hero, features, how it works, UI showcase, FAQ, download)
  downloads/           Current extension zip served by the website download button
  DPO_COLAB.md         Step-by-step Colab DPO guide
  PRIVACY.md           Privacy policy (Markdown)
  privacy.html         Standalone privacy policy page (GitHub Pages ready)
  CHROME_WEB_STORE.md  Complete store listing, permission justifications, test plan, checklist
  store/               Store screenshots (1280x800) and promo tile (440x280)
.github/workflows/     CI tests/lint/extension packaging + optional automated PR review workflow
```

---

## Quick start

### 1. Backend

```powershell
# from the repository root
python -m venv backend\venv312
backend\venv312\Scripts\python.exe -m pip install -r backend\requirements.txt
# Linux/macOS: source backend/venv/bin/activate && pip install -r backend/requirements.txt

Copy-Item .env.example .env   # optional: add GEMINI_API_KEY / GROQ_API_KEY / GITHUB_TOKEN
cd backend
.\venv312\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Health check: `http://127.0.0.1:8000/health`

> The embedding model is downloaded once from Hugging Face and cached locally (~80–150 MB quantized). The API key is **optional server-side** because the browser extension sends keys per request (BYOK).

### 2. Chrome extension

**Option A — download the packaged extension:** open the project website ([`docs/index.html`](docs/index.html) locally, or the GitHub Pages URL once enabled), click **Download extension**, unzip the archive, then load that folder as an unpacked extension.

**Option B — load directly from source:**

1. Open `chrome://extensions` -> enable **Developer mode** -> **Load unpacked** -> select `extension/`.
2. Click the **CodEra** toolbar icon. The popup shows live backend status and lets you configure:
   - **Provider tabs**: Gemini (free tier), Groq (free tier), or Ollama (local, no key)
   - **API key** (not needed for Ollama) with show/hide toggle and sensible validation
   - Optional model override (Gemini defaults to `gemini-3.5-flash` with `gemini-3.5-flash-lite` fallback),
     GitHub token, "Post comments to GitHub", "Include code-quality suggestions"
3. Open any GitHub pull request and click **Review PR** in the bottom-right corner.
4. Open the popup's **Feedback / DPO** tab to see unique accepted/rejected totals, recent decisions, each finding's
   exact DPO preference pair, and buttons to **change**, **clear**, **refresh**, or **export**.

The review panel is fully isolated in a Shadow DOM, follows GitHub's dark/light theme, and shows severity,
confidence, filters, the summary, sandbox verification badges, copyable verified fixes (unverified fixes are
withheld), and **Accept / Reject (false positive or bad fix)** buttons that sync to the local DPO feedback log.
Accept prefers the suggested fix in DPO; Reject prefers the original code. Rejecting a sandbox-verified fix with high
confidence (80%+) asks for confirmation first. Decisions are stored once per finding, so changing Accept ↔ Reject or
clearing a decision in the popup updates both the backend and the open review panel. The panel keeps the last 8 reviews
cached per PR so you can reopen a review without paying for the same LLM call twice.

**How it works:** every backend request goes through the MV3 background service worker (not the GitHub page), so
GitHub's page CSP/CORS and mixed-content rules never interfere. Long reviews use a long-lived port with a keep-alive
ping every 15 seconds and are cancelled cleanly when you click **Cancel** or navigate away. The extension only asks
for `storage` plus host access to `github.com` and the local backend (`127.0.0.1:8000` / `localhost:8000`).

### 3. Project website

The landing page lives in [`docs/index.html`](docs/index.html) with [`docs/site.css`](docs/site.css) and
[`docs/site.js`](docs/site.js). It includes the product story, feature overview, UI showcase, FAQ, privacy link, and
a direct **Download extension** button pointing at `docs/downloads/codera-extension-v1.1.0.zip`.

Preview it locally with any static server:

```powershell
backend\venv312\Scripts\python.exe -m http.server 8080 --directory docs
# open http://127.0.0.1:8080/
```

To publish it, push the repository to GitHub and enable **Pages → Source: Deploy from a branch → `main` / `/docs`**.
The site is then available at `https://shreyavni.github.io/CodEra-Extension/` and the download button works there
with no extra hosting. The packaging script below keeps `docs/downloads/` in sync with the latest extension build.

### 4. Package and publish the extension

```powershell
# Validate manifest, icons, CSP rules, referenced files, build upload zip, and publish website download
backend\venv312\Scripts\python.exe scripts\package_extension.py

# Validate only (no zip)
backend\venv312\Scripts\python.exe scripts\package_extension.py --check-only
```

The upload artifact is written to `dist/codera-extension-v1.1.0.zip`, and the same archive is copied to
`docs/downloads/codera-extension-v1.1.0.zip` for the website (older version zips in `docs/downloads/` are removed).
The full Chrome Web Store submission kit — listing copy, permission justifications, privacy-practice answers, reviewer
test instructions, assets, and checklist — is in [`docs/CHROME_WEB_STORE.md`](docs/CHROME_WEB_STORE.md). The privacy
policy is [`docs/PRIVACY.md`](docs/PRIVACY.md) (and a standalone page at [`docs/privacy.html`](docs/privacy.html)).

Store assets in `docs/store/`:

| Asset | Size |
| --- | --- |
| `screenshot-1-review-1280x800.png` | 1280×800 review panel on a PR page |
| `screenshot-2-settings-1280x800.png` | 1280×800 settings popup overview |
| `screenshot-3-feedback-1280x800.png` | 1280×800 Accept / Reject DPO feedback state |
| `promo-tile-440x280.png` | 440×280 small promo tile |

Publishing itself requires your own Chrome Web Store developer account. The extension is BYOK and talks to the
local backend by design; the popup shows the exact uvicorn start command whenever the backend is offline.

### 5. CLI

```powershell
# Gemini (uses GEMINI_API_KEY from env or --api-key)
backend\venv312\Scripts\python.exe backend\cli.py https://github.com/owner/repo/pull/123

# Groq free tier
backend\venv312\Scripts\python.exe backend\cli.py https://github.com/owner/repo/pull/123 --provider groq

# Local Ollama (no API key, no data leaves your machine)
ollama pull qwen2.5-coder:7b
backend\venv312\Scripts\python.exe backend\cli.py https://github.com/owner/repo/pull/123 --provider ollama

# Post review to GitHub and save JSON
backend\venv312\Scripts\python.exe backend\cli.py https://github.com/owner/repo/pull/123 --post --output review.json
```

### 6. Tests, lint, and extension syntax checks

```powershell
backend\venv312\Scripts\python.exe -m pytest
backend\venv312\Scripts\python.exe -m ruff check backend evaluation scripts
node --check extension\background.js
node --check extension\content.js
node --check extension\popup.js
node --check docs\site.js
```

---

## API

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/` | Redirects to interactive API docs (`/docs`) |
| `GET` | `/health` | Status, supported providers, and API version |
| `POST` | `/review` | Run the full pipeline. Body: `pr_url`, `provider` (`gemini`/`groq`/`ollama`), `api_key` (or legacy `gemini_api_key`), `model`, `github_token`, `post_to_github`, `include_style_tips`. Returns comments, summary, post status, indexed file count, provider/model, and `duration_ms`. Fails fast with HTTP 400 if `post_to_github` is true without `github_token`; provider failures return HTTP 502 with a clean message. |
| `POST` | `/feedback` | Upsert an `accepted`/`rejected` verdict for a finding (`pr_url`, `filename`, `line`, `comment`, `category`). Changing a decision replaces the earlier row instead of appending a duplicate. Works even when no fix was generated. |
| `GET` | `/feedback` | Deduplicated stats plus recent decisions (`?limit=20`), each with its exact `dpo_pair` (`chosen`/`rejected`) when usable. |
| `DELETE` | `/feedback` | Clear the decision for one finding by `pr_url`, `filename`, `line`, `comment`, and `category`. |
| `GET` | `/feedback/stats` | Unique-finding acceptance rate, counts by category, and number of distinct findings with usable DPO pairs. |
| `POST` | `/feedback/export-dpo` | Writes `dpo_dataset.jsonl` with `prompt`/`chosen`/`rejected`, keeping only the newest decision per finding. |

---

## Configuration (`.env`)

| Variable | Default | Purpose |
| --- | --- | --- |
| `GEMINI_API_KEY` / `GROQ_API_KEY` | empty | Optional server-side default keys |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Local Ollama endpoint |
| `GITHUB_TOKEN` | empty | CLI/workflow token for private repos and posting reviews |
| `CODERA_PROVIDER` | `gemini` | Default provider for the CLI when `--provider` is omitted |
| `CHROMA_PERSIST_DIR` | `backend/chroma` | Persistent vector store location |
| `FEEDBACK_LOG_PATH` | `backend/feedback/preferences.jsonl` | Feedback JSONL |
| `SANDBOX_TIMEOUT_SECONDS` | `180` | Per-command sandbox timeout |
| `CODERA_MAX_INDEX_CHARS` | `1500000` | Cap on repo chars embedded per PR |
| `CODERA_MAX_ARCHIVE_MB` | `30` | Cap on GitHub zipball snapshot size |
| `CODERA_MAX_REPO_CHARS` | `2500000` | Cap on extracted repo chars |
| `CODERA_ALLOWED_ORIGINS` | `*` | CORS origins for the local API |
| `LLM_RETRY_SLEEP` | `2` | Backoff base seconds for transient LLM errors |

---

## Step 4: DPO fine-tuning (free Colab T4)

1. Use the extension and Accept/Reject suggestions (or change/clear them later in the popup's **Feedback / DPO** tab).
2. Export from the popup's **Export DPO dataset** button, or `POST http://127.0.0.1:8000/feedback/export-dpo` -> `backend/feedback/dpo_dataset.jsonl`. Each finding contributes at most one pair, using its latest decision; Accept prefers the suggested fix and Reject prefers the original code.
3. Follow [`docs/DPO_COLAB.md`](docs/DPO_COLAB.md) to train with Unsloth (`backend/train_dpo.py`).
4. Compare baseline vs fine-tuned model:

```powershell
python evaluation/dpo_comparison.py \
  --dataset backend/feedback/dpo_dataset.jsonl \
  --adapter backend/feedback/dpo-model \
  --output evaluation/results
```

Outputs `dpo_comparison.json` and `dpo_comparison.png`.

---

## Evaluation benchmark

```powershell
# set GEMINI_API_KEY first
backend\venv312\Scripts\python.exe evaluation\benchmark.py --limit 10
```

Compares **Single Prompt**, **RAG Only**, and **Full CodEra (Multi-Agent + Sandbox)** using precision, recall, F1, false-positive rate and latency on `evaluation/dataset.json`.

---

## How the original feature checklist was verified

- **Step 1 (AST + ChromaDB)**: Works; fixed a crash where `tree_sitter_language_pack` raised `DynamicLoadError` on Windows for JS/TS (was not caught, would crash reviews). Indexing is now incremental instead of deleting the whole collection every PR; embeddings are mini-batched to avoid RAM spikes; repo fetch uses one zipball request instead of up to 200 REST calls (avoids anonymous GitHub rate limits).
- **Step 2 (LangGraph multi-agent)**: Works; added Groq + Ollama providers (plan mentioned Groq), prompt-injection guard, unknown-file/out-of-diff comment filtering, patch-result merging so issues are not lost if Agent 3 omits one, deterministic local scanner hints, and a review summary.
- **Step 3 (Sandbox)**: Works; fixed three bugs: (a) non-Python fixes were marked `failed` and retried forever — now syntax-checked or `unavailable`; (b) pre-existing lint issues failed every fix — Ruff now only fails on newly introduced issues; (c) venv was recreated for every comment — now reused. No-op fixes are rejected. Unverifiable suggestions are withheld from GitHub.
- **Step 4 (DPO)**: Works; feedback no longer fails for comments without `suggested_code`; added `/feedback/stats` and the popup Feedback/DPO panel; decisions upsert by finding (latest wins) and stats/export deduplicate legacy rows; DPO export skips empty/identical pairs and maps Accept → suggested fix, Reject → original code; training deps import lazily; added Colab guide and comparison script.

---

## Ideas to make it even more "ultimate" (still free)

- **GitHub App / webhook mode** to trigger reviews automatically (the included `codera-review.yml` workflow does this for same-repo PRs on GitHub Actions free minutes).
- **`.codera.yml` repo config**: ignore paths, severity thresholds, per-language rules, disabled scanners.
- **Multi-language test sandbox**: run `npm test` / `go test` in the shared sandbox when toolchains exist; install deps from lockfiles.
- **More local scanners**: Semgrep OSS, Bandit, Gitleaks, `eslint`/`biome` for JS/TS.
- **SARIF export** so findings appear in GitHub Code Scanning.
- **PR summary + walkthrough agent** (what changed, risk areas, reviewer checklist).
- **Vector index caching by commit SHA** for large repos, plus call-graph expansion (index callers of changed functions explicitly).
- **Training-run history and active-learning suggestions** on top of the DPO feedback dashboard.
- **Quantized local review model** via Ollama (`qwen2.5-coder:7b` / `deepseek-coder-v2`) as default for offline use.

---

## Notes and limitations

- The sandbox executes repository tests from the PR snapshot in a local subprocess (isolated temp workspace + separate venv, but not a full container/VM). Do not run untrusted PRs with production secrets available in your environment.
- Ollama and Groq model quality varies; Gemini 3.5 Flash is the strongest default on the free tier (with Gemini 3.5 Flash-Lite as automatic fallback). If Google retires a model for your API key, set a newer model in the popup's Model override field.
- GitHub posting requires a token with `pull-requests: write`; public read-only reviews work without a token but hit anonymous rate limits.
- CORS defaults to `*` for local dev; set `CODERA_ALLOWED_ORIGINS` if you expose the backend beyond localhost.

## License

CodEra is free to use, fork, modify, and share for **non-commercial** purposes, provided you keep attribution to the original project. **You may not sell it or claim it as your own work.** See [`LICENSE`](LICENSE) for the full terms.

> Note: because of the non-commercial and attribution restrictions, this is a source-available license rather than an OSI-approved open-source license.
