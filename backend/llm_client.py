import logging
import os
import time
from typing import Any

import httpx
from llm_parsing import (
    JSON_SCHEMA_INSTRUCTIONS,
    LLMError,
    is_auth_error,
    is_transient,
    parse_comments_response,
    redact_secret,
)

logger = logging.getLogger("revlo.llm")

DEFAULT_MODELS = {
    # Google now rejects legacy 2.5 Flash-Lite for new API keys. Keep a current
    # Flash + Flash-Lite pair so one over-quota/deprecated model falls back to a live one.
    "gemini": ["gemini-3.5-flash", "gemini-3.5-flash-lite"],
    "groq": ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"],
    "ollama": ["qwen2.5-coder:7b"],
}
SUPPORTED_PROVIDERS = tuple(DEFAULT_MODELS)

DEFAULT_HEADERS = {"User-Agent": "Revlo PR-PR-Reviewer/1.0"}
GEMINI_TIMEOUT_MS = int(os.getenv("GEMINI_TIMEOUT_MS", "90000"))
DEFAULT_REVIEW_TIMEOUT_SECONDS = 480.0

# Compatibility aliases for callers and tests that reach into llm_client.
_redact_secret = redact_secret
_is_transient = is_transient
_is_auth_error = is_auth_error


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
        try:
            timeout_seconds = float(
                os.getenv("REVLO_REVIEW_TIMEOUT_SECONDS", str(DEFAULT_REVIEW_TIMEOUT_SECONDS))
            )
        except (TypeError, ValueError):
            timeout_seconds = DEFAULT_REVIEW_TIMEOUT_SECONDS
        self.review_timeout_seconds = max(0.0, timeout_seconds)
        self.deadline = (
            time.monotonic() + self.review_timeout_seconds
            if self.review_timeout_seconds > 0
            else None
        )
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
            self._gemini_client = genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(timeout=GEMINI_TIMEOUT_MS),
            )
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
            if self.deadline is not None and time.monotonic() >= self.deadline:
                raise LLMError(
                    "Review exceeded the time limit of "
                    f"{int(self.review_timeout_seconds)} seconds. Try again or use a smaller PR."
                )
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
