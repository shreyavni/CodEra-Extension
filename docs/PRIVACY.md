# Revlo PR Privacy Policy

**Effective date:** January 1, 2027<br>
**Applies to:** the Revlo PR Chrome extension (version 1.3.0) and the self-hosted Revlo PR backend you deploy or run yourself.

Revlo PR is a free, bring-your-own-key (BYOK) pull request reviewer. There are no Revlo PR accounts and no analytics. The extension stores your settings in Chrome, sends reviews over HTTPS to the backend you configure (a self-hosted HTTPS URL or a local backend), and that backend talks to GitHub and to the AI provider you select.

Revlo PR does not operate a shared public backend. You deploy or run your own instance (for example with the included Render Blueprint, Dockerfile, or local Python server), and no request is sent anywhere until you configure its URL.

## 1. Data stored in your browser

The extension uses Chrome's `chrome.storage.local` API to save the following on your device:

| Data | Why it is stored |
| --- | --- |
| Connection setting (Self-hosted URL or Local) | To remember which Revlo PR backend the extension calls |
| Random installation ID (`X-Revlo-Client-Id`) | To keep your feedback separate from other installations on the backend |
| AI provider (`gemini`, `groq`, or `ollama`) and optional model override | To send reviews to the provider and model you selected |
| AI provider API key (not used or stored for Ollama) | To authenticate your own requests to Gemini or Groq |
| GitHub personal access token (optional) | To read private repositories and, if you enable it, post review comments to GitHub |
| "Post comments to GitHub" and "Include code-quality suggestions" preferences | To apply your review settings |
| Cached review results for up to 8 recent pull requests | To show your last review for a PR without calling the AI provider again |
| Your Accept/Reject decisions on review comments | To show prior decisions and let the backend build your DPO training dataset |

This data stays in your Chrome profile until you clear it or uninstall the extension. Keys and tokens are sent only to the Revlo PR backend endpoint you configured (a self-hosted HTTPS URL or a local backend) and, for reviews, to the AI provider and GitHub as described below. They are not sent to any other party.

## 2. Data sent to the Revlo PR backend

When you start a review, the extension sends the pull request URL, your saved settings (provider, API key, model, optional GitHub token, posting and style flags), and your anonymous installation ID over HTTPS to the backend you configured. The backend then:

- **Fetches the pull request** and repository snapshot from GitHub, using your GitHub token if you supplied one, and otherwise anonymously.
- **Retrieves repository review context.** The Render Blueprint starts in lightweight hosted mode with lexical keyword-overlap retrieval (no embedding model) and ephemeral storage (`/tmp`). A local/full deployment may instead use Tree-sitter chunks, Jina ONNX code embeddings (`jina-embeddings-v2-base-code`), and ChromaDB in ephemeral storage.
- **Sends review prompts to the AI provider you selected.** For Gemini or Groq, the PR diff and selected repository context are sent to that provider's API using your key. Ollama is available only with a local backend or a self-hosted deployment running with hosted mode disabled; hosted-safety mode rejects it.
- **Verifies suggested fixes.** In hosted-safety mode (the default for the Docker and Render deployments), the backend runs static checks only — `py_compile`, a Ruff comparison against the original line, and Tree-sitter or Node syntax checks. It does not create virtual environments or execute repository tests. A local backend may additionally execute repository tests from the PR snapshot in a temporary workspace.
- **Stores Accept/Reject feedback per installation** in a server-side JSONL log keyed by your anonymous installation ID. Opening the popup's Feedback / DPO tab returns only your own deduplicated summary; clearing a decision removes that finding for your installation. Export returns your JSONL dataset as content that the extension downloads in the browser — no server-side export file is created. Changing Accept ↔ Reject replaces the earlier decision for that finding.
- **Posts review comments to GitHub** only if you enable "Post comments to GitHub" and provide a token with permission to do so.

**API key handling:** your provider key and GitHub token are used in memory to process the request that carried them. The backend does not write them to disk or into feedback records, and in hosted-safety mode it leaves its own server-side provider key variables empty. The backend does not build a user account or profile.

**Self-hosted/local control:** you choose and operate the backend, and you control its files (`FEEDBACK_LOG_PATH`, `CHROMA_PERSIST_DIR`) and deployment configuration.

## 3. Third-party services

Revlo PR does not control these services. When you use them, their own privacy policies apply:

- **GitHub** — reading pull requests/repositories and posting reviews: <https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement>
- **Google Gemini API** (if selected): <https://ai.google.dev/gemini-api/terms> and <https://policies.google.com/privacy>
- **Groq API** (if selected): <https://groq.com/privacy-policy/>
- **Render** — optional cloud hosting provider if you deploy the Render Blueprint: <https://render.com/privacy>
- **Ollama** (local/self-hosted only): runs on your machine: <https://ollama.com/>

Your use of a provider's free tier is also subject to that provider's quotas, terms, and data-use practices (for example, free-tier inputs may be used to improve their models). Choose local Ollama if you need reviews to stay entirely offline.

## 4. What Revlo PR does not do

- No Revlo PR accounts, sign-in, advertising, analytics, telemetry, crash reporting, or tracking.
- We do not sell, rent, or share your data.
- The backend does not store provider API keys or GitHub tokens in hosted-safety mode.
- We do not use or transfer your data for purposes unrelated to the extension's single purpose, and we do not use it to determine creditworthiness or for lending purposes.
- The extension does not collect browsing history or activity on GitHub pages other than the pull request URL needed to run a review.

## 5. Data retention and deletion

- **Browser data:** Open the Revlo PR popup, clear the fields you want to remove and save; or remove the extension from `chrome://extensions` (which deletes its local storage). Individual feedback decisions can be cleared from the popup's Feedback / DPO tab, which also removes the decision from the backend for your installation.
- **Backend feedback:** stored on your backend and keyed only by your anonymous installation ID. Clear decisions in the Feedback / DPO tab to remove them; backend storage may also be reset on redeploy, restart, or Render free-tier spin-down (the free service spins down after 15 minutes idle). DPO exports are downloaded directly to your browser.
- **Backend data files:** Delete `backend/feedback/` and `backend/chroma/`, or your configured `FEEDBACK_LOG_PATH` / `CHROMA_PERSIST_DIR` locations.
- **Third-party data:** Refer to GitHub, Google, or Groq for data you sent to those services.

## 6. Security

- Remote backend URLs must use HTTPS. Local HTTP endpoints are allowed only for `localhost` / `127.0.0.1`. Put any public deployment behind HTTPS and do not expose unauthenticated development servers to untrusted networks.
- Hosted-safety mode validates GitHub PR URLs, enforces request-size, concurrency and rate limits, and disables pytest execution. Keep it enabled for any backend reachable by other people.
- API keys and GitHub tokens are stored unencrypted in Chrome's local extension storage. Anyone with access to your browser profile can read them. Use limited-scope tokens and revoke keys you no longer need.
- The extension source is available at [github.com/shreyavni/Revlo-PR](https://github.com/shreyavni/Revlo-PR).

## 7. Chrome Web Store Limited Use disclosure

Revlo PR's use of information received from Chrome APIs and from GitHub adheres to the [Chrome Web Store User Data Policy](https://developer.chrome.com/docs/webstore/program-policies/user-data-faq), including the Limited Use requirements. Data is used only to provide the extension's single purpose: reviewing GitHub pull requests and recording your review feedback.

## 8. Children's privacy

Revlo PR is a developer tool and is not directed to children under 13. We do not knowingly collect personal information from children.

## 9. Changes to this policy

If this policy changes, the updated version will be published in this file with a new effective date. Material changes will be noted in the extension's release notes.

## 10. Contact

Questions or privacy requests: open an issue at <https://github.com/shreyavni/Revlo-PR/issues>.

---

**Hosting this policy:** The Chrome Web Store requires a public URL. Enable GitHub Pages for the `/docs` folder and
use `https://shreyavni.github.io/Revlo-PR/privacy.html` (the project website is at
`https://shreyavni.github.io/Revlo-PR/`), or use the GitHub file URL
`https://github.com/shreyavni/Revlo-PR/blob/main/docs/PRIVACY.md`. See
[`CHROME_WEB_STORE.md`](CHROME_WEB_STORE.md) for the full publishing checklist.
