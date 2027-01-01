/**
 * Shared configuration helpers loaded by both the MV3 background worker
 * (via importScripts) and the popup (via a classic <script> tag).
 */
(function (global) {
  "use strict";

  const DEFAULT_HOSTED_API_BASE = "https://shreyavni-codera-backend-nkw7.onrender.com";
  const LOCAL_API_BASE = "http://127.0.0.1:8000";

  function normalizeApiBase(value) {
    if (typeof value !== "string") return "";
    const trimmed = value.trim().replace(/\/+$/, "");
    if (!trimmed) return "";
    try {
      const url = new URL(trimmed);
      if (url.username || url.password) return "";
      if (url.pathname && url.pathname !== "/") return "";
      if (url.protocol === "https:") return url.origin;
      if (url.protocol === "http:" && ["127.0.0.1", "localhost"].includes(url.hostname)) {
        return url.origin;
      }
    } catch {
      return "";
    }
    return "";
  }

  global.RevloShared = Object.freeze({
    DEFAULT_HOSTED_API_BASE,
    LOCAL_API_BASE,
    normalizeApiBase,
  });
})(globalThis);
