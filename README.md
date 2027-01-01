# Revlo PR — Free, BYOK Multi-Agent PR Review Agent

  [License](https://www.google.com/search?q=LICENSE)

Revlo PR reviews GitHub Pull Requests with AST-aware repository context, a 3-agent LangGraph pipeline, verified suggested fixes, and a closed-loop DPO fine-tuning workflow driven by your Accept/Reject feedback.

It is **free and bring-your-own-key (BYOK)**: use the Chrome extension with your own free Gemini or Groq key — no account, no Python install required — or self-host the included Docker/FastAPI backend with full vector RAG and offline Ollama.

> **License note:** Free and **source-available** for personal and non-commercial use under the PolyForm Noncommercial License 1.0.0 (not an OSI-approved open-source license).

* **Website & Extension Download:** [shreyavni.github.io/Revlo-PR](https://shreyavni.github.io/Revlo-PR/) ([Privacy Policy](https://shreyavni.github.io/Revlo-PR/privacy.html))

## Screenshots

| Extension Settings (BYOK & Backend) | Closed-Loop DPO Feedback & Export |
| :--- | :--- |
| <img src="./docs/store/screenshot-2-settings-1280x800.png" alt="Revlo PR settings popup" width="100%" /> | <img src="./docs/store/screenshot-3-feedback-1280x800.png" alt="Revlo PR Accept/Reject DPO feedback state" width="100%" /> |


## How it works

```text
Chrome Extension (MV3) ──HTTPS + X-Revlo-Client-Id──▶ Revlo PR Backend (FastAPI)
  GitHub PR panel                                        ├─ Fetch PR diff + repo snapshot
  Accept/Reject feedback                                 ├─ Context: lexical (lightweight) or Tree-sitter + Jina ONNX + ChromaDB (full)
                                                         ├─ Static scanners (secret regex + Ruff)
                                                         ├─ LangGraph: Hunter → Context Verifier → Patch Generator
                                                         ├─ Fix verification: py_compile + Ruff diff + syntax (+ pytest locally)
                                                         └─ LLM provider (your Gemini / Groq key, or local Ollama)
```

| Stage | What it does |
| :--- | :--- |
| **1. Codebase Indexing** | Full/self-hosted mode parses 18 languages (25 extensions) with Tree-sitter, embeds chunks on CPU via quantized `jina-embeddings-v2-base-code` (ONNX), and stores them incrementally in ChromaDB. Lightweight hosted mode (`REVLO_LIGHTWEIGHT_MODE=true`) uses lexical keyword retrieval to fit in 512 MB RAM. |
| **2. Multi-Agent Pipeline** | LangGraph runs `Hunter → Context Verifier → Patch Generator` with structured JSON output, diff line validation, prompt-injection guards, and deterministic Ruff/secret scanner hints. |
| **3. Fix Verification** | Applies each suggested patch in an isolated temp workspace and runs `py_compile`, Ruff diff (failing only on newly introduced issues), and Tree-sitter/Node syntax checks—plus `pytest` in self-hosted mode. Failed fixes retry up to 2 times; unverifiable fixes are withheld. |
| **4. Closed-Loop DPO** | Accept/Reject clicks in the PR panel save per-installation preference pairs (`X-Revlo-Client-Id`). Export `revlo-dpo-dataset.jsonl` from the popup and fine-tune `Qwen2.5-Coder` with Unsloth on a free Colab T4. |

## Quick start (Chrome extension)

1. Visit <https://shreyavni.github.io/Revlo-PR/> and click **Download extension**.
2. Unzip the archive, open `chrome://extensions`, enable **Developer mode**, click **Load unpacked**, and select the unzipped folder (or `extension/` from this repo).
3. Click the **Revlo PR** toolbar icon → **Settings**:
   * Keep **Backend** on **Hosted (recommended)**, or switch to **Local** / **Custom URL** if self-hosting.
   * Select **Gemini** ([free key](https://aistudio.google.com/app/apikey)) or **Groq** ([free key](https://console.groq.com/keys)), paste your key, and save.
   * Optionally add a GitHub token (`pull-requests: write`) to review private repos or post inline comments directly to GitHub.
4. Open any GitHub PR and click **Review PR** in the bottom-right corner. *(The free hosted backend sleeps after 15 minutes of inactivity and takes \~1 minute to wake on the first request.)*
5. Use the **Feedback / DPO** tab in the popup to inspect decisions or export your `revlo-dpo-dataset.jsonl`.

**BYOK & Privacy:** Your API key and optional GitHub token stay in `chrome.storage.local` and are sent over HTTPS only with each request to your configured backend. The backend uses them in memory only and never writes secrets to disk or logs.

## Self-hosting & local development

### Option A — Local Python (full vector RAG + optional Ollama)

```bash
python -m venv backend\venv312
backend\venv312\Scripts\python.exe -m pip install -r backend\requirements.txt
# Linux/macOS: source backend/venv/bin/activate && pip install -r backend/requirements.txt

cp .env.example .env   # optional local defaults for CLI/local API
cd backend
uvicorn main:app --host 127.0.0.1 --port 8000
```

Set **Backend → Local** (`http://127.0.0.1:8000`) in the extension popup. Check `http://127.0.0.1:8000/health` to confirm `"rag": "vector"` and `"verification": "sandbox"`.

### Option B — Docker (full vector RAG, hosted safety mode)

```bash
docker build -t revlo-backend .
docker run --rm -p 7860:7860 revlo-backend
```

Point the extension to `http://127.0.0.1:7860` via **Backend → Custom URL** in the popup.

### Option C — Deploy your own free backend on Render

1. Fork this repository and sign in to [Render](https://dashboard.render.com/register) (no credit card required for the free tier).
2. Click **New → Blueprint**, connect your fork of `Revlo-PR`, and apply `render.yaml` (runs Python 3.12 with `backend/requirements-hosted.txt` in lightweight lexical mode to fit in 512 MB RAM). Leave provider API keys empty so users bring their own.
3. Verify `https://<your-render-service>.onrender.com/health`, then enter your URL under **Backend → Custom URL** in the extension popup (or update `DEFAULT_HOSTED_API_BASE` in `extension/shared.js`, `extension/manifest.json`, and `extension/popup.html` and rebuild the zip).

*You can also deploy the root `Dockerfile` on any container host that injects `PORT` (such as Google Cloud Run or a Hugging Face Docker Space with PRO).*

## CLI usage (local / GitHub Actions)

```bash
# Gemini (uses GEMINI_API_KEY from .env or --api-key)
python backend/cli.py https://github.com/owner/repo/pull/123

# Groq
python backend/cli.py https://github.com/owner/repo/pull/123 --provider groq

# Fully offline with Ollama
ollama pull qwen2.5-coder:7b
python backend/cli.py https://github.com/owner/repo/pull/123 --provider ollama

# Post inline comments to GitHub and save JSON output
python backend/cli.py https://github.com/owner/repo/pull/123 --post --output review.json
```

## DPO fine-tuning & evaluation

1. Accept/Reject findings in the extension, then click **Export DPO dataset** in the popup to download `revlo-dpo-dataset.jsonl`.
2. Follow [docs/DPO_COLAB.md](https://www.google.com/search?q=docs%2FDPO_COLAB.md) to fine-tune `Qwen2.5-Coder` with Unsloth (`backend/train_dpo.py`) on a free Colab T4.
3. Compare baseline vs. fine-tuned preference accuracy:

```bash
python evaluation/dpo_comparison.py \
  --dataset revlo-dpo-dataset.jsonl \
  --adapter dpo-model \
  --output evaluation/results
```

4. Run the pipeline benchmark (Single Prompt vs. RAG Only vs. Full Revlo PR):

```bash
python evaluation/benchmark.py --limit 10
```

## API & key configuration

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Returns status, `hosted` flag, available providers, `verification` (`static`/`sandbox`), and `rag` (`lexical`/`vector`) |
| `POST` | `/review` | Runs the 3-agent review pipeline (`pr_url`, `provider`, `api_key`, optional `model`, `github_token`, `post_to_github`) |
| `GET` / `POST` / `DELETE` | `/feedback` | Reads, upserts, or clears Accept/Reject decisions scoped to `X-Revlo-Client-Id` |
| `POST` | `/feedback/export-dpo` | Exports deduplicated `revlo-dpo-dataset.jsonl` pairs for the client |

Key environment variables (see `.env.example` for full list):

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `REVLO_HOSTED_MODE` | `false` (`true` in Docker/Render) | Enforces BYOK keys, `X-Revlo-Client-Id`, static-only verification, and disables Ollama |
| `REVLO_LIGHTWEIGHT_MODE` | `false` (`true` in `render.yaml`) | Skips ONNX/Jina/ChromaDB and uses lexical retrieval for 512 MB instances |
| `REVLO_RATE_LIMIT_REVIEWS` / `REVLO_RATE_LIMIT_WINDOW_SECONDS` | `20` / `300` | Per-client review quota per window (failed validation does not count) |
| `REVLO_RATE_LIMIT_IP_MULTIPLIER` | `3` | Hosted per-IP cap is this multiple of the per-client cap, so shared NATs are not locked out |
| `REVLO_MAX_CONCURRENT_REVIEWS` | `4` (`2` in `render.yaml`) | Max simultaneous review pipelines per backend process |
| `REVLO_REVIEW_TIMEOUT_SECONDS` | `480` | Hard per-review LLM time limit so a stuck provider call cannot hold a concurrency slot indefinitely |
| `GEMINI_API_KEY` / `GROQ_API_KEY` | empty | Optional local/CLI fallback keys (ignored in hosted mode) |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Local Ollama endpoint (local/self-hosted mode only) |
| `GITHUB_TOKEN` | empty | Optional CLI/workflow token for private repos and posting reviews |

## Repository layout

```text
backend/       FastAPI server, LangGraph agents, Tree-sitter/ChromaDB RAG, sandbox, DPO script, tests
extension/     Chrome MV3 extension (Shadow-DOM GitHub PR panel, settings & DPO popup)
evaluation/    Benchmark suite (Single Prompt vs RAG vs Full) and DPO comparison plotter
docs/          GitHub Pages landing site, privacy policy, Colab DPO guide, store assets
scripts/       Extension validator & zip packager (package_extension.py)
```

## Tests & packaging

```bash
pytest
ruff check backend evaluation scripts
node --check extension/background.js extension/content.js extension/popup.js docs/site.js
python scripts/package_extension.py --check-only
```

## Limitations

* **Verification boundary:** Hosted mode runs static checks only (no repo code execution). Local/self-hosted mode can run `pytest` in a temp venv, which is not a full VM/container — avoid running untrusted PRs with production secrets in your environment.
* **Free hosted tier trade-offs:** Sleeps after 15 minutes idle (\~1 minute cold start), uses lightweight lexical retrieval (`"rag": "lexical"`), and stores `/tmp` feedback ephemerally across restarts.
* **Ollama is local-only:** Switch to Local mode (or your own self-hosted backend) to use Ollama offline.
* **Browser key storage:** Like standard browser extensions, keys live in `chrome.storage.local` unencrypted — use scoped tokens and revoke keys you no longer need.

## License

Copyright (c) 2027 Avni Shukla.

Revlo PR is free to use, fork, modify, and share for non-commercial purposes only under the **PolyForm Noncommercial License 1.0.0**, provided you retain the original copyright and attribution notices. You may not sell this software, use it for commercial purposes, or claim it as your own work. See [LICENSE](https://www.google.com/search?q=LICENSE) for full terms.

*Because of the non-commercial and attribution restrictions, this is a source-available license rather than an OSI-approved open-source license.*
