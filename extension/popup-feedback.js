/**
 * Popup "Feedback / DPO" panel controller.
 *
 * Isolated from popup.js so settings/backend wiring and feedback rendering can
 * evolve independently. All persistence goes through the background worker and
 * the backend is the source of truth.
 */
(function (global) {
  "use strict";

  const EMPTY_FEEDBACK_TEXT =
    "No feedback yet. Open a GitHub PR, run a review, and Accept or Reject a finding.";
  // Self-hosted deployments on free tiers sleep when idle and may need ~1 minute to wake.
  const REQUEST_TIMEOUT_MS = 90000;

  function makeNode(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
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

  function downloadTextFile(filename, content) {
    const blob = new Blob([content], { type: "application/x-ndjson" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename || "revlo-dpo-dataset.jsonl";
    anchor.style.display = "none";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function createFeedbackController({
    elements,
    storageGet,
    storageSet,
    sendRuntimeMessage,
  }) {
    const {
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
    } = elements;

    let feedbackOverview = { stats: {}, items: [] };
    let feedbackRequestSeq = 0;
    let pendingClearKey = "";
    let clearResetTimer = null;
    let feedbackOperationInFlight = false;

    function showFeedbackStatus(message, type = "") {
      feedbackStatus.textContent = message || "";
      feedbackStatus.className = "feedback-status";
      if (type === "success") feedbackStatus.classList.add("is-success");
      if (type === "error") feedbackStatus.classList.add("is-error");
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

    function renderFeedbackItem(item) {
      const decision = item.decision === "rejected" ? "rejected" : "accepted";
      const li = makeNode("li", "feedback-item");
      li.dataset.decision = decision;

      const head = makeNode("div", "feedback-item-head");
      head.appendChild(
        makeNode(
          "span",
          `feedback-badge is-${decision}`,
          decision === "accepted" ? "Accepted" : "Rejected"
        )
      );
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
      clearBtn.title = "Remove this decision from the Revlo PR backend and DPO export";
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

    async function loadFeedback() {
      const sequence = ++feedbackRequestSeq;
      refreshFeedback.disabled = true;
      refreshFeedback.textContent = "Refreshing…";

      try {
        const response = await sendRuntimeMessage(
          { type: "revlo:feedback-list" },
          REQUEST_TIMEOUT_MS
        );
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
        feedbackEmpty.textContent = "Could not load feedback. Check your connection or backend status.";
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
      showFeedbackStatus(decision === "accepted" ? "Saving acceptance…" : "Saving rejection…");

      try {
        const response = await sendRuntimeMessage({
          type: "revlo:feedback",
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
        }, REQUEST_TIMEOUT_MS);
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
          type: "revlo:feedback-remove",
          payload: {
            pr_url: item.pr_url || "",
            filename: item.filename || "",
            line: Number(item.line) || 1,
            category: item.category || "",
            comment: item.comment || "",
          },
        }, REQUEST_TIMEOUT_MS);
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
      showFeedbackStatus("Building and downloading DPO dataset…");

      try {
        const response = await sendRuntimeMessage(
          { type: "revlo:feedback-export" },
          REQUEST_TIMEOUT_MS
        );
        if (!response || !response.ok) {
          throw new Error((response && response.error) || "DPO export failed.");
        }
        const data = response.data || {};
        const count = Number(data.exported) || 0;
        const filename = data.filename || "revlo-dpo-dataset.jsonl";
        const content = typeof data.content === "string" ? data.content : "";
        downloadTextFile(filename, content);
        showFeedbackStatus(
          `Exported ${count} DPO ${count === 1 ? "pair" : "pairs"} to ${filename}.`,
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

    return { loadFeedback, renderFeedback };
  }

  global.RevloPopupFeedback = Object.freeze({ createFeedbackController });
})(globalThis);
