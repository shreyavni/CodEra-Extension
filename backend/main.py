import json
import logging
import os
import re
import threading
import time
from collections import deque
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

_BACKEND_DIR = Path(__file__).resolve().parent
load_dotenv(_BACKEND_DIR.parent / ".env")
load_dotenv(_BACKEND_DIR / ".env")

from agents import run_full_review_pipeline, summarize_comments  # noqa: E402
from feedback import (  # noqa: E402
    FeedbackKeyRequest,
    FeedbackRequest,
    export_dpo_dataset,
    feedback_overview,
    feedback_stats,
    record_feedback,
    remove_feedback,
)
from github_client import fetch_pr_data, post_pr_review  # noqa: E402
from llm_client import LLMError  # noqa: E402
from runtime_config import hosted_mode  # noqa: E402

DEBUG = os.getenv("DEBUG", "false").lower() == "true"
logging.basicConfig(
    level=logging.DEBUG if DEBUG else logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("codera.api")

app = FastAPI(title="CodEra — BYOK Multi-Agent PR Reviewer", version="1.2.0")

_allowed_origins = [
    origin.strip()
    for origin in os.getenv("CODERA_ALLOWED_ORIGINS", "*").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

_GITHUB_PR_URL_RE = re.compile(
    r"^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/pull/\d+(?:/|$)"
)
_CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9._-]{8,128}$")


class ReviewRequest(BaseModel):
    pr_url: str = Field(..., min_length=1, max_length=500)
    provider: Literal["gemini", "groq", "ollama"] = "gemini"
    api_key: str | None = Field(default=None, max_length=4096)
    gemini_api_key: str | None = Field(default=None, max_length=4096)  # legacy field name kept for backwards compatibility
    model: str | None = Field(default=None, max_length=200)
    github_token: str | None = Field(default=None, max_length=4096)
    post_to_github: bool = False
    include_style_tips: bool = False


class _SlidingWindowLimiter:
    """In-memory per-client sliding-window rate limiter (single-process deployments)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[tuple[str, str], deque[float]] = {}

    def check(
        self,
        bucket: str,
        client_key: str,
        limit: int,
        window_seconds: int,
    ) -> tuple[bool, int]:
        if limit <= 0 or window_seconds <= 0:
            return True, 0
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            key = (bucket, client_key)
            events = self._events.setdefault(key, deque())
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= limit:
                retry_after = max(1, int(window_seconds - (now - events[0])) + 1)
                return False, retry_after
            events.append(now)
            if len(self._events) > 5000:
                stale = [
                    stale_key
                    for stale_key, stale_events in self._events.items()
                    if stale_key != key
                    and (not stale_events or stale_events[-1] <= cutoff)
                ]
                for stale_key in stale:
                    self._events.pop(stale_key, None)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


_RATE_LIMITER = _SlidingWindowLimiter()
_ACTIVE_REVIEWS = 0
_REVIEW_SLOT_LOCK = threading.Lock()


def _env_int(name: str, default: int, minimum: int = 0) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        value = default
    return max(minimum, value)


def _max_request_bytes() -> int:
    return _env_int("CODERA_MAX_REQUEST_BYTES", 1_000_000, minimum=1024)


def _max_concurrent_reviews() -> int:
    return _env_int("CODERA_MAX_CONCURRENT_REVIEWS", 4, minimum=1)


def _review_rate_limit() -> int:
    return _env_int("CODERA_RATE_LIMIT_REVIEWS", 20, minimum=0)


def _feedback_rate_limit() -> int:
    return _env_int("CODERA_RATE_LIMIT_FEEDBACK", 120, minimum=0)


def _rate_window_seconds() -> int:
    return _env_int("CODERA_RATE_LIMIT_WINDOW_SECONDS", 300, minimum=1)


@app.middleware("http")
async def enforce_request_size(request: Request, call_next):
    limit = _max_request_bytes()
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            length = int(content_length)
        except ValueError:
            return JSONResponse(
                status_code=400,
                content={"detail": "Invalid Content-Length header."},
            )
        if length > limit:
            return JSONResponse(
                status_code=413,
                content={"detail": f"Request body exceeds the {limit} byte limit."},
            )
    return await call_next(request)


def _client_id(request: Request) -> str:
    raw = (request.headers.get("x-codera-client-id") or "").strip()
    if raw:
        if not _CLIENT_ID_RE.fullmatch(raw):
            raise HTTPException(
                status_code=400,
                detail="X-Codera-Client-Id must be 8-128 characters using letters, digits, '.', '_' or '-'.",
            )
        return raw
    if hosted_mode():
        raise HTTPException(
            status_code=400,
            detail="X-Codera-Client-Id header is required in hosted mode.",
        )
    return "local"


def _client_ip(request: Request | None) -> str:
    if request is None:
        return ""
    forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    if forwarded:
        return forwarded[:64]
    return (request.client.host if request.client else "")[:64] or "unknown"


def _raise_rate_limited(retry_after: int) -> None:
    raise HTTPException(
        status_code=429,
        detail="Rate limit exceeded. Please wait and try again.",
        headers={"Retry-After": str(retry_after)},
    )


def _enforce_rate_limit(bucket: str, client_id: str, request: Request | None = None) -> None:
    limit = _review_rate_limit() if bucket == "review" else _feedback_rate_limit()
    window_seconds = _rate_window_seconds()
    if hosted_mode() and request is not None:
        # Client IDs are self-generated, so hosted mode also limits by source IP.
        client_ip = _client_ip(request)
        if client_ip:
            allowed, retry_after = _RATE_LIMITER.check(
                f"ip-{bucket}",
                client_ip,
                limit,
                window_seconds,
            )
            if not allowed:
                _raise_rate_limited(retry_after)
    allowed, retry_after = _RATE_LIMITER.check(
        bucket,
        client_id,
        limit,
        window_seconds,
    )
    if not allowed:
        _raise_rate_limited(retry_after)


def _redact_secrets(text: object, *secrets: str | None) -> str:
    """Removes caller-supplied secrets from error text before logging/returning it."""
    value = str(text)
    for secret in secrets:
        if secret and len(secret) >= 4:
            value = value.replace(secret, "[redacted]")
    return value


@contextmanager
def _review_slot():
    global _ACTIVE_REVIEWS
    limit = _max_concurrent_reviews()
    with _REVIEW_SLOT_LOCK:
        if limit <= _ACTIVE_REVIEWS:
            raise HTTPException(
                status_code=429,
                detail="The review service is busy right now. Please try again shortly.",
            )
        _ACTIVE_REVIEWS += 1
    try:
        yield
    finally:
        with _REVIEW_SLOT_LOCK:
            _ACTIVE_REVIEWS = max(0, _ACTIVE_REVIEWS - 1)


def _validate_pr_url(pr_url: str) -> str:
    value = (pr_url or "").strip()
    if len(value) > 500 or not _GITHUB_PR_URL_RE.match(value):
        raise HTTPException(
            status_code=400,
            detail=(
                "pr_url must be a GitHub pull request URL like "
                "https://github.com/owner/repo/pull/123."
            ),
        )
    return value


def _resolve_api_key(req: ReviewRequest) -> str | None:
    if hosted_mode() and req.provider == "ollama":
        raise HTTPException(
            status_code=400,
            detail=(
                "Ollama is only available when running CodEra locally. "
                "Choose Gemini or Groq in hosted mode."
            ),
        )

    key = (req.api_key or req.gemini_api_key or "").strip() or None
    if not key and not hosted_mode():
        env_name = {"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY"}.get(req.provider)
        if env_name:
            key = (os.getenv(env_name) or "").strip() or None

    if req.provider in {"gemini", "groq"} and not key:
        if hosted_mode():
            detail = (
                f"An API key is required for provider '{req.provider}'. "
                "Add your own provider key in the CodEra extension popup (BYOK)."
            )
        else:
            env_name = "GEMINI_API_KEY" if req.provider == "gemini" else "GROQ_API_KEY"
            detail = (
                f"An API key is required for provider '{req.provider}'. "
                f"Send api_key in the request or set {env_name}."
            )
        raise HTTPException(status_code=400, detail=detail)
    return key


@app.get("/", include_in_schema=False)
def root():
    """Sends the browser to the interactive API docs instead of returning a 404."""
    return RedirectResponse(url="/docs")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


@app.get("/health")
def health_check():
    hosted = hosted_mode()
    return {
        "status": "ok",
        "providers": ["gemini", "groq"] if hosted else ["gemini", "groq", "ollama"],
        "version": app.version,
        "hosted": hosted,
        "verification": "static" if hosted else "sandbox",
    }


@app.post("/review")
def review_pr(req: ReviewRequest, request: Request):
    started_at = time.perf_counter()
    client_id = _client_id(request)
    pr_url = _validate_pr_url(req.pr_url)
    _enforce_rate_limit("review", client_id, request)
    api_key = _resolve_api_key(req)
    secrets = (req.api_key, req.gemini_api_key, req.github_token, api_key)
    # Fail fast before spending LLM tokens if posting was requested without a token.
    if req.post_to_github and not req.github_token:
        raise HTTPException(
            status_code=400,
            detail="github_token is required when post_to_github is true.",
        )

    with _review_slot():
        try:
            pr_data = fetch_pr_data(pr_url, github_token=req.github_token)
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail=_redact_secrets(exc, *secrets),
            ) from exc
        except Exception as exc:
            safe_error = _redact_secrets(exc, *secrets)
            logger.error("Failed to fetch PR data: %s", safe_error)
            raise HTTPException(
                status_code=502,
                detail=f"GitHub fetch failed: {safe_error}",
            ) from exc

        try:
            comments = run_full_review_pipeline(
                changed_files=pr_data["changed_files"],
                repo_files=pr_data["repo_files"],
                gemini_api_key=req.gemini_api_key or "",
                include_style_tips=req.include_style_tips,
                repo_name=pr_data["repo_name"],
                provider=req.provider,
                api_key=api_key,
                model=req.model,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail=_redact_secrets(exc, *secrets),
            ) from exc
        except LLMError as exc:
            safe_error = _redact_secrets(exc, *secrets)
            logger.warning("LLM provider error: %s", safe_error)
            raise HTTPException(
                status_code=502,
                detail=f"AI provider error: {safe_error}",
            ) from exc
        except Exception as exc:
            safe_error = _redact_secrets(exc, *secrets)
            logger.error("AI review pipeline failed: %s", safe_error)
            raise HTTPException(
                status_code=500,
                detail=f"AI review failed: {safe_error}",
            ) from exc

        post_result = {"posted": False, "mode": "skipped", "reason": None}
        if req.post_to_github:
            try:
                post_result = post_pr_review(pr_data["pr"], comments)
            except Exception as exc:
                safe_error = _redact_secrets(exc, *secrets)
                logger.error("Failed to post review to GitHub: %s", safe_error)
                raise HTTPException(
                    status_code=502,
                    detail=f"GitHub post failed: {safe_error}",
                ) from exc

    elapsed_ms = int((time.perf_counter() - started_at) * 1000)
    return {
        "comments": comments,
        "summary": summarize_comments(comments),
        "posted": post_result["posted"],
        "post_mode": post_result["mode"],
        "post_reason": post_result["reason"],
        "rag_files_indexed": len(pr_data["repo_files"]),
        "provider": req.provider,
        "model": req.model,
        "duration_ms": elapsed_ms,
        "verification": "static" if hosted_mode() else "sandbox",
    }


@app.post("/feedback")
def submit_feedback(req: FeedbackRequest, request: Request):
    client_id = _client_id(request)
    _enforce_rate_limit("feedback", client_id, request)
    try:
        return record_feedback(req, client_id=client_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        logger.exception("Failed to persist developer feedback")
        raise HTTPException(status_code=500, detail=f"Feedback storage failed: {exc}") from exc


@app.get("/feedback")
def get_feedback(request: Request, limit: int = Query(20, ge=1, le=100)):
    client_id = _client_id(request)
    _enforce_rate_limit("feedback", client_id, request)
    try:
        return feedback_overview(limit=limit, client_id=client_id)
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Feedback load failed: {exc}") from exc


@app.delete("/feedback")
def delete_feedback(req: FeedbackKeyRequest, request: Request):
    client_id = _client_id(request)
    _enforce_rate_limit("feedback", client_id, request)
    try:
        return remove_feedback(req, client_id=client_id)
    except OSError as exc:
        logger.exception("Failed to remove feedback")
        raise HTTPException(status_code=500, detail=f"Feedback removal failed: {exc}") from exc


@app.get("/feedback/stats")
def get_feedback_stats(request: Request):
    client_id = _client_id(request)
    _enforce_rate_limit("feedback", client_id, request)
    try:
        return feedback_stats(client_id=client_id)
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Feedback stats failed: {exc}") from exc


@app.post("/feedback/export-dpo")
def export_feedback_dpo(request: Request):
    client_id = _client_id(request)
    _enforce_rate_limit("feedback", client_id, request)
    try:
        return export_dpo_dataset(client_id=client_id)
    except (OSError, json.JSONDecodeError) as exc:
        logger.exception("Failed to export DPO dataset")
        raise HTTPException(status_code=500, detail=f"DPO export failed: {exc}") from exc


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
