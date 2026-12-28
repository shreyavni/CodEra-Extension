import json
import logging
import os
import re
import time
from typing import Any

import httpx

logger = logging.getLogger("codera.llm")

DEFAULT_MODELS = {
    # Google now rejects legacy 2.5 Flash-Lite for new API keys. Keep a current
    # Flash + Flash-Lite pair so one over-quota/deprecated model falls back to a live one.
    "gemini": ["gemini-3.5-flash", "gemini-3.5-flash-lite"],
    "groq": ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"],
    "ollama": ["qwen2.5-coder:7b"],
}
SUPPORTED_PROVIDERS = tuple(DEFAULT_MODELS)

JSON_SCHEMA_INSTRUCTIONS = """
Respond with ONLY a valid JSON object (no Markdown fences, no prose) in this exact shape:
{"comments": [{"filename": "path/to/file", "line": 12, "severity": "critical|high|medium|low",
"category": "security|logic|quality", "confidence": 0.0, "comment": "explanation",
"suggested_code": "", "patch": ""}]}
If there are no issues, return {"comments": []}.
"""

DEFAULT_HEADERS = {"User-Agent": "CodEra-PR-Reviewer/1.0"}


class LLMError(RuntimeError):
    pass


def _redact_secret(text: object, secret: str | None) -> str:
    value = str(text)
    if secret and len(secret) >= 4:
        value = value.replace(secret, "[redacted]")
    return value


def _is_transient(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(
        marker in text
        for marker in (
            "429",
            "500",
            "502",
            "503",
            "504",
            "unavailable",
            "resource_exhausted",
            "rate limit",
            "ratelimit",
            "timed out",
            "timeout",
            "temporarily",
        )
    )


def _is_auth_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(
        marker in text
        for marker in (
            "401",
            "invalid_api_key",
            "invalid api key",
            "api_key_invalid",
            "api key not valid",
            "unauthorized",
            "authentication",
        )
    )


def _strip_code_fences(text: str) -> str:
    cleaned = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*(.*?)\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    return cleaned


def _extract_json_payload(text: str) -> Any:
    cleaned = _strip_code_fences(text)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    starts = [idx for idx in (cleaned.find("{"), cleaned.find("[")) if idx != -1]
    if not starts:
        raise ValueError("LLM response did not contain JSON.")
    start = min(starts)
    end = max(cleaned.rfind("}"), cleaned.rfind("]"))
    if end <= start:
        raise ValueError("LLM response contained incomplete JSON.")
    return json.loads(cleaned[start : end + 1])


def _normalize_comment(raw: Any) -> dict | None:
    if not isinstance(raw, dict):
        return None
    comment_text = str(raw.get("comment") or "").strip()
    if not comment_text:
        return None
    try:
        line = int(raw.get("line"))
    except (TypeError, ValueError):
        return None
    if line < 1:
        return None

    severity = str(raw.get("severity") or "medium").strip().lower()
    if severity not in {"critical", "high", "medium", "low"}:
        severity = "medium"

    category = str(raw.get("category") or "logic").strip().lower()
    if category in {"bug", "correctness"}:
        category = "logic"
    elif category in {"style", "maintainability", "performance", "readability"}:
        category = "quality"
    if category not in {"security", "logic", "quality"}:
        category = "logic"

    try:
        confidence = float(raw.get("confidence", 0.7))
    except (TypeError, ValueError):
        confidence = 0.7
    if confidence > 1.0:
        confidence = confidence / 100.0 if confidence <= 100.0 else 1.0
    confidence = max(0.0, min(1.0, confidence))

    filename = str(raw.get("filename") or raw.get("file") or "").strip()
    if not filename:
        return None

    return {
        "filename": filename,
        "line": line,
        "severity": severity,
        "category": category,
        "confidence": confidence,
        "comment": comment_text,
        "suggested_code": str(raw.get("suggested_code") or ""),
        "patch": str(raw.get("patch") or ""),
    }


def parse_comments_response(text: str, response_model: Any) -> list[dict]:
    data = _extract_json_payload(text)
    if isinstance(data, list):
        data = {"comments": data}
    if isinstance(data, dict) and "comments" not in data:
        data = {"comments": [data]} if "filename" in data and "line" in data else {"comments": []}
    if not isinstance(data, dict) or not isinstance(data.get("comments"), list):
        raise ValueError("LLM response JSON must contain a comments list.")

    normalized_comments = []
    for raw in data["comments"]:
        normalized = _normalize_comment(raw)
        if normalized is not None:
            normalized_comments.append(normalized)

    parsed = response_model.model_validate({"comments": normalized_comments})
    comments = getattr(parsed, "comments", parsed)
    return [comment.model_dump() for comment in comments]


class StructuredLLM:
    """Unified structured-JSON LLM client for Gemini, Groq (free tier) and local Ollama."""

    def __init__(
        self,
        provider: str = "gemini",
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
    ) -> None:
        self.provider = (provider or "gemini").strip().lower()
        if self.provider not in DEFAULT_MODELS:
            raise ValueError(
                f"Unsupported provider '{provider}'. Choose one of: {', '.join(SUPPORTED_PROVIDERS)}."
            )
        if self.provider in {"gemini", "groq"} and not api_key:
            env_name = "GEMINI_API_KEY" if self.provider == "gemini" else "GROQ_API_KEY"
            raise ValueError(f"An API key is required for {self.provider} (or set {env_name}).")

        self.api_key = api_key
        self.base_url = base_url or self._default_base_url()
        defaults = list(DEFAULT_MODELS[self.provider])
        if model:
            self.models = [model] + [m for m in defaults if m != model]
            if self.provider == "ollama":
                self.models = [model]
        else:
            self.models = defaults
        self._gemini_client = None

    def _default_base_url(self) -> str:
        if self.provider == "groq":
            return os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
        if self.provider == "ollama":
            return os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
        return ""

    def _call_gemini(self, model_name: str, prompt: str, response_model: Any) -> str:
        from google import genai
        from google.genai import types

        if self._gemini_client is None:
            self._gemini_client = genai.Client(api_key=self.api_key)
        response = self._gemini_client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=response_model,
                temperature=0.1,
            ),
        )
        return response.text or ""

    def _call_groq(self, model_name: str, prompt: str) -> str:
        url = f"{self.base_url.rstrip('/')}/chat/completions"
        response = httpx.post(
            url,
            headers={
                **DEFAULT_HEADERS,
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model_name,
                "messages": [
                    {
                        "role": "system",
                        "content": "You are a precise code review assistant. Output valid JSON only.",
                    },
                    {"role": "user", "content": f"{prompt}\n{JSON_SCHEMA_INSTRUCTIONS}"},
                ],
                "temperature": 0.1,
                "response_format": {"type": "json_object"},
            },
            timeout=90,
        )
        response.raise_for_status()
        payload = response.json()
        return payload["choices"][0]["message"]["content"] or ""

    def _call_ollama(self, model_name: str, prompt: str) -> str:
        url = f"{self.base_url.rstrip('/')}/api/chat"
        response = httpx.post(
            url,
            headers={**DEFAULT_HEADERS, "Content-Type": "application/json"},
            json={
                "model": model_name,
                "messages": [
                    {
                        "role": "system",
                        "content": "You are a precise code review assistant. Output valid JSON only.",
                    },
                    {"role": "user", "content": f"{prompt}\n{JSON_SCHEMA_INSTRUCTIONS}"},
                ],
                "stream": False,
                "format": "json",
                "options": {"temperature": 0.1},
            },
            timeout=180,
        )
        response.raise_for_status()
        return response.json()["message"]["content"] or ""

    def _call_model(self, model_name: str, prompt: str, response_model: Any) -> str:
        if self.provider == "gemini":
            return self._call_gemini(model_name, prompt, response_model)
        if self.provider == "groq":
            return self._call_groq(model_name, prompt)
        return self._call_ollama(model_name, prompt)

    def generate_comments(self, prompt: str, response_model: Any) -> list[dict]:
        last_error: Exception | None = None
        for attempt, model_name in enumerate(self.models):
            try:
                text = self._call_model(model_name, prompt, response_model)
                comments = parse_comments_response(text, response_model)
                logger.debug(
                    "Provider %s model %s returned %d comments",
                    self.provider,
                    model_name,
                    len(comments),
                )
                return comments
            except Exception as exc:  # noqa: BLE001 - retried/fallback across models
                last_error = exc
                safe_error = _redact_secret(exc, self.api_key)[:200]
                logger.warning(
                    "Attempt %d (%s/%s) failed: %s",
                    attempt + 1,
                    self.provider,
                    model_name,
                    safe_error,
                )
                if _is_auth_error(exc):
                    raise LLMError(
                        f"{self.provider} authentication failed: "
                        f"{_redact_secret(exc, self.api_key)}"
                    ) from exc
                if attempt < len(self.models) - 1:
                    if _is_transient(exc):
                        delay = float(os.getenv("LLM_RETRY_SLEEP", "2")) * (attempt + 1)
                        time.sleep(delay)
                    continue
        raise LLMError(
            f"All {self.provider} models failed. Last error: "
            f"{_redact_secret(last_error, self.api_key)}"
        ) from last_error


def build_llm_client(
    provider: str = "gemini",
    api_key: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
) -> StructuredLLM:
    if provider == "groq" and not api_key:
        api_key = os.getenv("GROQ_API_KEY")
    if provider == "gemini" and not api_key:
        api_key = os.getenv("GEMINI_API_KEY")
    return StructuredLLM(provider=provider, api_key=api_key, model=model, base_url=base_url)


def _call_legacy_gemini(client: Any, prompt: str, response_model: Any) -> list[dict]:
    """Backwards-compatible path for callers that still pass a google.genai.Client."""
    from google.genai import types

    models = DEFAULT_MODELS["gemini"]
    last_error: Exception | None = None
    for attempt, model_name in enumerate(models):
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=response_model,
                    temperature=0.1,
                ),
            )
            return parse_comments_response(response.text or "", response_model)
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            logger.warning("Legacy Gemini attempt %d failed: %s", attempt + 1, str(exc)[:200])
            if _is_auth_error(exc):
                raise
            if attempt < len(models) - 1 and _is_transient(exc):
                time.sleep(float(os.getenv("LLM_RETRY_SLEEP", "2")) * (attempt + 1))
                continue
            if attempt == len(models) - 1:
                raise
    raise LLMError(f"Gemini call failed: {last_error}") from last_error


def call_structured(client: Any, prompt: str, response_model: Any) -> list[dict]:
    if isinstance(client, StructuredLLM):
        return client.generate_comments(prompt, response_model)
    return _call_legacy_gemini(client, prompt, response_model)
