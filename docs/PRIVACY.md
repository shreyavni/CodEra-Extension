# CodEra Privacy Policy

**Effective date:** December 28, 2026  
**Applies to:** the CodEra Chrome extension (version 1.1.0) and the open-source CodEra backend that runs on your machine.

CodEra is a free, open-source, bring-your-own-key (BYOK) pull request reviewer. It is designed so that **there is no CodEra account and no CodEra-operated server**. The extension talks only to the CodEra backend running on your own computer at `127.0.0.1:8000`, and that backend talks to GitHub and to the AI provider you choose.

## 1. Data stored in your browser

The extension uses Chrome's `chrome.storage.local` API to save the following on your device:

| Data | Why it is stored |
| --- | --- |
| AI provider (`gemini`, `groq`, or `ollama`) and optional model override | To send reviews to the provider and model you selected |
| AI provider API key (not used or stored for Ollama) | To authenticate your own requests to Gemini or Groq |
| GitHub personal access token (optional) | To read private repositories and, if you enable it, post review comments to GitHub |
| "Post comments to GitHub" and "Include code-quality suggestions" preferences | To apply your review settings |
| Cached review results for up to 8 recent pull requests | To show your last review for a PR without calling the AI provider again |
| Your Accept/Reject decisions on review comments | To show prior decisions and let the local backend build a DPO training dataset |

This data stays in your Chrome profile until you clear it or uninstall the extension. API keys and tokens are **not** sent to CodEra or anyone else; they are sent only to the local backend on your machine.

## 2. Data sent to the local CodEra backend

When you start a review, the extension sends the pull request URL and your saved settings (provider, API key, model, optional GitHub token, posting and style flags) to `http://127.0.0.1:8000` (or `http://localhost:8000`) on your computer.

The local backend then:

- **Fetches the pull request** and repository snapshot from GitHub, using your GitHub token if you supplied one, and otherwise anonymously.
- **Indexes relevant code locally** using Tree-sitter, local ONNX embeddings (`jina-embeddings-v2-base-code`), and a persistent ChromaDB database on your disk.
- **Sends review prompts to the AI provider you selected.** For Gemini or Groq, the PR diff and selected repository context are sent to that provider's API using your key. For Ollama, everything stays on your machine.
- **Runs static scanners and sandbox verification locally** and may execute repository tests from the PR snapshot in a local temporary workspace.
- **Stores feedback locally** in `backend/feedback/preferences.jsonl` (or the path set in `FEEDBACK_LOG_PATH`) when you click Accept or Reject. When you open the popup's Feedback / DPO tab, the backend returns the deduplicated feedback summary to that popup, lets you clear a decision, and writes exported DPO datasets next to the feedback file when you click Export. Changing Accept ↔ Reject replaces the earlier decision for that finding.
- **Posts review comments to GitHub** only if you enable "Post comments to GitHub" and provide a token with permission to do so.

## 3. Third-party services

CodEra does not control these services. When you use them, their own privacy policies apply:

- **GitHub** — reading pull requests/repositories and posting reviews: <https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement>
- **Google Gemini API** (if selected): <https://ai.google.dev/gemini-api/terms> and <https://policies.google.com/privacy>
- **Groq API** (if selected): <https://groq.com/privacy-policy/>
- **Ollama** (if selected) runs locally on your machine: <https://ollama.com/>

Your use of a provider's free tier is also subject to that provider's quotas, terms, and data-use practices (for example, free-tier inputs may be used to improve their models). Choose Ollama if you need reviews to stay entirely offline.

## 4. What CodEra does not do

- No CodEra developer-operated servers, accounts, or sign-in.
- No analytics, telemetry, crash reporting, advertising, or tracking.
- We do not sell, rent, or share your data.
- We do not use or transfer your data for purposes unrelated to the extension's single purpose, and we do not use it to determine creditworthiness or for lending purposes.
- The extension does not collect browsing history or activity on GitHub pages other than the pull request URL needed to run a review.

## 5. Data retention and deletion

- **Browser data:** Open the CodEra popup, clear the fields you want to remove and save; or remove the extension from `chrome://extensions` (which deletes its local storage). Individual feedback decisions can be cleared from the popup's Feedback / DPO tab, which also removes the decision from the local backend.
- **Backend data:** Delete `backend/feedback/` (feedback log, exported DPO dataset) and `backend/chroma/` (local code index), or your configured `FEEDBACK_LOG_PATH` / `CHROMA_PERSIST_DIR` locations.
- **Third-party data:** Refer to GitHub, Google, or Groq for data you sent to those services.

## 6. Security

- The local backend binds to `127.0.0.1` by default. Do not expose it to untrusted networks.
- API keys and GitHub tokens are stored unencrypted in Chrome's local extension storage. Anyone with access to your browser profile can read them. Use limited-scope tokens and revoke keys you no longer need.
- Because the extension is open source, you can inspect exactly what it sends at [github.com/shreyavni/CodEra-Extension](https://github.com/shreyavni/CodEra-Extension).

## 7. Chrome Web Store Limited Use disclosure

CodEra's use of information received from Chrome APIs and from GitHub adheres to the [Chrome Web Store User Data Policy](https://developer.chrome.com/docs/webstore/program-policies/user-data-faq), including the Limited Use requirements. Data is used only to provide the extension's single purpose: reviewing GitHub pull requests and recording your review feedback.

## 8. Children's privacy

CodEra is a developer tool and is not directed to children under 13. We do not knowingly collect personal information from children.

## 9. Changes to this policy

If this policy changes, the updated version will be published in this file with a new effective date. Material changes will be noted in the extension's release notes.

## 10. Contact

Questions or privacy requests: open an issue at <https://github.com/shreyavni/CodEra-Extension/issues>.

---

**Hosting this policy:** The Chrome Web Store requires a public URL. Enable GitHub Pages for the `/docs` folder and
use `https://shreyavni.github.io/CodEra-Extension/privacy.html` (the project website is at
`https://shreyavni.github.io/CodEra-Extension/`), or use the GitHub file URL
`https://github.com/shreyavni/CodEra-Extension/blob/main/docs/PRIVACY.md`. See
[`CHROME_WEB_STORE.md`](CHROME_WEB_STORE.md) for the full publishing checklist.
