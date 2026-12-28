import json
import logging
import os
import time
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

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

DEBUG = os.getenv("DEBUG", "false").lower() == "true"
logging.basicConfig(
    level=logging.DEBUG if DEBUG else logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("codera.api")

app = FastAPI(title="CodEra — BYOK Multi-Agent PR Reviewer", version="1.1.0")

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


class ReviewRequest(BaseModel):
    pr_url: str
    provider: Literal["gemini", "groq", "ollama"] = "gemini"
    api_key: str | None = None
    gemini_api_key: str | None = None  # legacy field name kept for backwards compatibility
    model: str | None = None
    github_token: str | None = None
    post_to_github: bool = False
    include_style_tips: bool = False


def _resolve_api_key(req: ReviewRequest) -> str | None:
    key = req.api_key or req.gemini_api_key
    if not key:
        env_name = {"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY"}.get(req.provider)
        if env_name:
            key = os.getenv(env_name)
    if req.provider in {"gemini", "groq"} and not key:
        env_name = "GEMINI_API_KEY" if req.provider == "gemini" else "GROQ_API_KEY"
        raise HTTPException(
            status_code=400,
            detail=(
                f"An API key is required for provider '{req.provider}'. "
                f"Send api_key in the request or set {env_name}."
            ),
        )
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
    return {
        "status": "ok",
        "providers": ["gemini", "groq", "ollama"],
        "version": app.version,
    }


@app.post("/review")
def review_pr(req: ReviewRequest):
    started_at = time.perf_counter()
    api_key = _resolve_api_key(req)
    # Fail fast before spending LLM tokens if posting was requested without a token.
    if req.post_to_github and not req.github_token:
        raise HTTPException(
            status_code=400,
            detail="github_token is required when post_to_github is true.",
        )

    try:
        pr_data = fetch_pr_data(req.pr_url, github_token=req.github_token)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Failed to fetch PR data")
        raise HTTPException(status_code=502, detail=f"GitHub fetch failed: {exc}") from exc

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
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMError as exc:
        logger.warning("LLM provider error: %s", exc)
        raise HTTPException(status_code=502, detail=f"AI provider error: {exc}") from exc
    except Exception as exc:
        logger.exception("AI review pipeline failed")
        raise HTTPException(status_code=500, detail=f"AI review failed: {exc}") from exc

    post_result = {"posted": False, "mode": "skipped", "reason": None}
    if req.post_to_github:
        try:
            post_result = post_pr_review(pr_data["pr"], comments)
        except Exception as exc:
            logger.exception("Failed to post review to GitHub")
            raise HTTPException(status_code=502, detail=f"GitHub post failed: {exc}") from exc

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
    }


@app.post("/feedback")
def submit_feedback(req: FeedbackRequest):
    try:
        return record_feedback(req)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        logger.exception("Failed to persist developer feedback")
        raise HTTPException(status_code=500, detail=f"Feedback storage failed: {exc}") from exc


@app.get("/feedback")
def get_feedback(limit: int = Query(20, ge=1, le=100)):
    try:
        return feedback_overview(limit=limit)
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Feedback load failed: {exc}") from exc


@app.delete("/feedback")
def delete_feedback(req: FeedbackKeyRequest):
    try:
        return remove_feedback(req)
    except OSError as exc:
        logger.exception("Failed to remove feedback")
        raise HTTPException(status_code=500, detail=f"Feedback removal failed: {exc}") from exc


@app.get("/feedback/stats")
def get_feedback_stats():
    try:
        return feedback_stats()
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Feedback stats failed: {exc}") from exc


@app.post("/feedback/export-dpo")
def export_feedback_dpo():
    try:
        return export_dpo_dataset()
    except (OSError, json.JSONDecodeError) as exc:
        logger.exception("Failed to export DPO dataset")
        raise HTTPException(status_code=500, detail=f"DPO export failed: {exc}") from exc


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
