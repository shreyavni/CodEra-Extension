import logging
import os
import re
from github import Github, GithubException

logger = logging.getLogger("codera.github")

SKIP_DIRS = {"node_modules", ".git", "dist", "build", "__pycache__", ".next", "venv", ".venv"}
CODE_EXTENSIONS = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".cpp", ".c", ".h",
    ".go", ".rs", ".rb", ".php", ".sql", ".yml", ".yaml", ".json",
}


def parse_pr_url(pr_url: str) -> tuple[str, int]:
    """Extracts ('owner/repo', pr_number) from any GitHub PR URL."""
    match = re.search(r"github\.com/([^/]+/[^/]+)/pull/(\d+)", pr_url)
    if not match:
        raise ValueError(f"Invalid GitHub PR URL: {pr_url}")
    return match.group(1), int(match.group(2))


def fetch_pr_data(
    pr_url: str,
    github_token: str | None = None,
    max_rag_files: int = 20,
) -> dict:
    """Fetches PR diff files and repo context at the PR's head commit (works on old/merged PRs)."""
    repo_name, pr_number = parse_pr_url(pr_url)
    gh = Github(github_token) if github_token else Github()

    repo = gh.get_repo(repo_name)
    pr = repo.get_pull(pr_number)
    head_sha = pr.head.sha

    changed_files = []
    changed_paths = set()
    for f in pr.get_files():
        if not f.patch:
            continue  # Skip binary or empty files
        changed_paths.add(f.filename)
        changed_files.append(
            {
                "filename": f.filename,
                "status": f.status,
                "patch": f.patch,
            }
        )

    # Index surrounding repo files at pr.head.sha for accurate RAG on both new and old PRs
    repo_files = []
    try:
        tree = repo.get_git_tree(head_sha, recursive=True).tree
        for item in tree:
            if len(repo_files) >= max_rag_files:
                break
            if item.type != "blob" or item.path in changed_paths:
                continue
            parts = set(item.path.split("/"))
            if parts & SKIP_DIRS:
                continue
            _, ext = os.path.splitext(item.path)
            if ext.lower() not in CODE_EXTENSIONS:
                continue
            if item.size and item.size > 40_000:
                continue  # Skip very large files

            try:
                content_obj = repo.get_contents(item.path, ref=head_sha)
                text = content_obj.decoded_content.decode("utf-8", errors="ignore")
                repo_files.append({"path": item.path, "content": text[:4000]})
            except Exception as exc:
                logger.debug("Skipping RAG file %s: %s", item.path, exc)
    except GithubException as exc:
        logger.warning("Could not fetch git tree for RAG (%s): %s", head_sha, exc)

    logger.info(
        "Fetched PR #%d (%s): %d changed files, %d RAG files indexed",
        pr_number,
        repo_name,
        len(changed_files),
        len(repo_files),
    )

    return {
        "pr": pr,
        "repo_name": repo_name,
        "pr_number": pr_number,
        "changed_files": changed_files,
        "repo_files": repo_files,
    }


def post_pr_review(pr, comments: list[dict]) -> dict:
    """Posts inline PR review comments; falls back to a summary comment on 422."""
    if not comments:
        return {"posted": False, "mode": "none", "reason": "No verified issues found."}

    review_comments = [
        {
            "path": c["filename"],
            "line": int(c["line"]),
            "side": "RIGHT",
            "body": (
                f"**[{c['severity'].upper()} | {c['category']}]** "
                f"(Confidence: {int(c['confidence'] * 100)}%)\n\n{c['comment']}"
            ),
        }
        for c in comments
    ]

    try:
        pr.create_review(
            body=f"🤖 **CodEra AI Review** — found {len(comments)} verified issue(s).",
            event="COMMENT",
            comments=review_comments,
        )
        logger.info("Posted %d inline comments to PR #%d", len(comments), pr.number)
        return {"posted": True, "mode": "inline", "reason": None}

    except GithubException as exc:
        if exc.status == 422:
            logger.warning("GitHub returned 422 for inline comments; falling back to summary comment.")
            lines = ["🤖 **CodEra AI Review (Summary Fallback)**\n"]
            for c in comments:
                lines.append(
                    f"- **`{c['filename']}:{c['line']}`** "
                    f"[{c['severity'].upper()} · {c['category']} · {int(c['confidence'] * 100)}%]: "
                    f"{c['comment']}"
                )
            pr.create_issue_comment("\n".join(lines))
            return {"posted": True, "mode": "summary_fallback", "reason": "Inline line rejected (422)."}

        if exc.status == 403:
            logger.warning("Cannot post to PR #%d (403 Forbidden — locked or archived).", pr.number)
            return {
                "posted": False,
                "mode": "blocked",
                "reason": "PR is locked, repo is archived, or token lacks write permission.",
            }

        raise
