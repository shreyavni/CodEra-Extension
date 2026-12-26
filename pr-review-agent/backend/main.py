import logging
import os
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from agents import run_full_review_pipeline
from github_client import fetch_pr_data, post_pr_review

DEBUG = os.getenv("DEBUG", "false").lower() == "true"
logging.basicConfig(
    level=logging.DEBUG if DEBUG else logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("codera.api")

app = FastAPI(title="CodEra — BYOK Multi-Agent PR Reviewer", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ReviewRequest(BaseModel):
    pr_url: str
    gemini_api_key: str
    github_token: str | None = None
    post_to_github: bool = False
    include_style_tips: bool = False


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post("/review")
def review_pr(req: ReviewRequest):
    try:
        pr_data = fetch_pr_data(req.pr_url, github_token=req.github_token)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.exception("Failed to fetch PR data")
        raise HTTPException(status_code=502, detail=f"GitHub fetch failed: {exc}")

    try:
        comments = run_full_review_pipeline(
            changed_files=pr_data["changed_files"],
            repo_files=pr_data["repo_files"],
            gemini_api_key=req.gemini_api_key,
            include_style_tips=req.include_style_tips,
        )
    except Exception as exc:
        logger.exception("AI review pipeline failed")
        raise HTTPException(status_code=500, detail=f"AI review failed: {exc}")

    post_result = {"posted": False, "mode": "skipped", "reason": None}
    if req.post_to_github:
        if not req.github_token:
            raise HTTPException(
                status_code=400,
                detail="github_token is required when post_to_github is true.",
            )
        try:
            post_result = post_pr_review(pr_data["pr"], comments)
        except Exception as exc:
            logger.exception("Failed to post review to GitHub")
            raise HTTPException(status_code=502, detail=f"GitHub post failed: {exc}")

    return {
        "comments": comments,
        "posted": post_result["posted"],
        "post_mode": post_result["mode"],
        "post_reason": post_result["reason"],
        "rag_files_indexed": len(pr_data["repo_files"]),
    }

if __name__ == "__main__":
  import uvicorn

  uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
