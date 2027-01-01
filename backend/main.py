import json
import logging
import os
import re
import time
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
from http_safety import (  # noqa: E402
    ReviewLimitExceeded,
    SlidingWindowLimiter,
    active_reviews,
    client_ip,
    feedback_rate_limit,
    max_concurrent_reviews,
    max_request_bytes,
    rate_limit_ip_multiplier,
    rate_window_seconds,
    redact_secrets,
    review_rate_limit,
    review_slot,
)
from llm_client import LLMError  # noqa: E402
from runtime_config import hosted_mode, lightweight_mode  # noqa: E402

DEBUG = os.getenv("DEBUG", "false").lower() == "true"
logging.basicConfig(
    level=logging.DEBUG if DEBUG else logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("revlo.api")

app = FastAPI(title="Revlo PR — BYOK Multi-Agent PR Reviewer", version="1.3.0")

_allowed_origins = [
    origin.strip()
    for origin in os.getenv("REVLO_ALLOWED_ORIGINS", "*").split(",")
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


_SlidingWindowLimiter = SlidingWindowLimiter
_RATE_LIMITER = SlidingWindowLimiter()

# Compatibility aliases used by tests/older imports.
_max_request_bytes = max_request_bytes
_max_concurrent_reviews = max_concurrent_reviews
_review_rate_limit = review_rate_limit
_feedback_rate_limit = feedback_rate_limit
_rate_window_seconds = rate_window_seconds
_rate_limit_ip_multiplier = rate_limit_ip_multiplier
_active_reviews = active_reviews
_client_ip = client_ip
_redact_secrets = redact_secrets

BUSY_RETRY_AFTER_SECONDS = 20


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
    raw = (request.headers.get("x-revlo-client-id") or "").strip()
    if raw:
        if not _CLIENT_ID_RE.fullmatch(raw):
            raise HTTPException(
                status_code=400,
                detail="X-Revlo-Client-Id must be 8-128 characters using letters, digits, '.', '_' or '-'.",
            )
        return raw
    if hosted_mode():
        raise HTTPException(
            status_code=400,
            detail="X-Revlo-Client-Id header is required in hosted mode.",
        )
    return "local"


def _raise_rate_limited(retry_after: int) -> None:
    wait_seconds = max(1, int(retry_after))
    unit = "second" if wait_seconds == 1 else "seconds"
    raise HTTPException(
        status_code=429,
        detail=f"Rate limit exceeded. Please wait {wait_seconds} {unit} and try again.",
        headers={"Retry-After": str(wait_seconds)},
    )


def _enforce_rate_limit(bucket: str, client_id: str, request: Request | None = None) -> None:
    limit = _review_rate_limit() if bucket == "review" else _feedback_rate_limit()
    window_seconds = _rate_window_seconds()
    allowed, retry_after = _RATE_LIMITER.check(
        bucket,
        client_id,
        limit,
        window_seconds,
    )
    if not allowed:
        _raise_rate_limited(retry_after)
    if hosted_mode() and request is not None:
        # Client IDs are self-generated, so hosted mode also limits by source IP.
        # The per-IP cap is intentionally higher so shared NATs are not locked out.
        client_ip = _client_ip(request)
        if client_ip:
            ip_limit = limit * _rate_limit_ip_multiplier() if limit > 0 else 0
            allowed, retry_after = _RATE_LIMITER.check(
                f"ip-{bucket}",
                client_ip,
                ip_limit,
                window_seconds,
            )
            if not allowed:
                _raise_rate_limited(retry_after)


@contextmanager
def _review_slot():
    """Maps the shared concurrency guard to the API's HTTP 429 response."""
    slot = review_slot()
    try:
        slot.__enter__()
    except ReviewLimitExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail=(
                "The review service is busy right now. "
                f"Please try again in about {BUSY_RETRY_AFTER_SECONDS} seconds."
            ),
            headers={"Retry-After": str(BUSY_RETRY_AFTER_SECONDS)},
        ) from exc
    try:
        yield
    finally:
        slot.__exit__(None, None, None)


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
                "Ollama is only available when running Revlo PR locally. "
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
                "Add your own provider key in the Revlo PR extension popup (BYOK)."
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
        "rag": "lexical" if lightweight_mode() else "vector",
        "active_reviews": active_reviews(),
        "max_concurrent_reviews": max_concurrent_reviews(),
    }


@app.post("/review")
def review_pr(req: ReviewRequest, request: Request):
    started_at = time.perf_counter()
    client_id = _client_id(request)
    pr_url = _validate_pr_url(req.pr_url)
    api_key = _resolve_api_key(req)
    secrets = (req.api_key, req.gemini_api_key, req.github_token, api_key)
    # Fail fast before spending LLM tokens if posting was requested without a token.
    if req.post_to_github and not req.github_token:
        raise HTTPException(
            status_code=400,
            detail="github_token is required when post_to_github is true.",
        )
    # Only count requests that passed cheap validation so misconfigured attempts
    # (missing API key or GitHub token) do not consume the user's review quota.
    _enforce_rate_limit("review", client_id, request)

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
