import logging
import os
import re
import tempfile
import zipfile
from pathlib import Path

import requests
from github import Github, GithubException
from runtime_config import hosted_mode

logger = logging.getLogger("revlo.github")

SKIP_DIRS = {"node_modules", ".git", "dist", "build", "__pycache__", ".next", "venv", ".venv"}
CODE_EXTENSIONS = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".cpp", ".c", ".h",
    ".go", ".rs", ".rb", ".php", ".sql", ".yml", ".yaml", ".json",
    ".cs", ".swift", ".kt", ".kts", ".scala",
}
MAX_FILE_BYTES = 40_000
MAX_EXTRACTED_CHARS = int(os.getenv("REVLO_MAX_REPO_CHARS", "2500000"))
HOSTED_MAX_ARCHIVE_MB = 15
LOCAL_MAX_ARCHIVE_MB = 30
ARCHIVE_DOWNLOAD_TIMEOUT = 60


def max_archive_bytes() -> int:
    """Caps the zipball download; hosted mode uses a smaller default to limit abuse."""
    default_mb = HOSTED_MAX_ARCHIVE_MB if hosted_mode() else LOCAL_MAX_ARCHIVE_MB
    try:
        megabytes = int(os.getenv("REVLO_MAX_ARCHIVE_MB", str(default_mb)))
    except (TypeError, ValueError):
        megabytes = default_mb
    return max(1, megabytes) * 1024 * 1024


# Kept for backwards compatibility with callers/tests that read the constant.
MAX_ARCHIVE_BYTES = max_archive_bytes()


def parse_pr_url(pr_url: str) -> tuple[str, int]:
    """Extracts ('owner/repo', pr_number) from any GitHub PR URL."""
    match = re.search(r"github\.com/([^/]+/[^/]+)/pull/(\d+)", pr_url)
    if not match:
        raise ValueError(f"Invalid GitHub PR URL: {pr_url}")
    return match.group(1), int(match.group(2))


def _extract_archive_repo_files(
    zip_path: Path,
    changed_paths: set[str],
    max_rag_files: int,
) -> list[dict]:
    """Extracts bounded, code-only repo context from a GitHub zipball."""
    repo_files = []
    total_chars = 0
    with zipfile.ZipFile(zip_path) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            # GitHub zipballs wrap everything in a single "<owner>-<repo>-<sha>/" folder.
            relative_path = info.filename.split("/", 1)[1] if "/" in info.filename else info.filename
            if not relative_path or relative_path in changed_paths:
                continue
            parts = set(relative_path.split("/"))
            if parts & SKIP_DIRS:
                continue
            if Path(relative_path).suffix.lower() not in CODE_EXTENSIONS:
                continue
            if info.file_size and info.file_size > MAX_FILE_BYTES:
                continue
            if len(repo_files) >= max_rag_files or total_chars >= MAX_EXTRACTED_CHARS:
                break
            try:
                text = archive.read(info).decode("utf-8", errors="ignore")
            except Exception as exc:  # noqa: BLE001
                logger.debug("Skipping archive file %s: %s", relative_path, exc)
                continue
            remaining = MAX_EXTRACTED_CHARS - total_chars
            if len(text) > remaining:
                text = text[:remaining]
            repo_files.append({"path": relative_path, "content": text})
            total_chars += len(text)
    return repo_files


def _fetch_repo_files_via_archive(
    repo_name: str,
    head_sha: str,
    github_token: str | None,
    changed_paths: set[str],
    max_rag_files: int,
) -> list[dict]:
    """Downloads the PR head snapshot in ONE request instead of 200+ REST calls."""
    url = f"https://api.github.com/repos/{repo_name}/zipball/{head_sha}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "Revlo PR-PR-Reviewer/1.0",
    }
    if github_token:
        headers["Authorization"] = f"Bearer {github_token}"

    with tempfile.TemporaryDirectory(prefix="revlo-repo-") as temp_dir:
        zip_path = Path(temp_dir) / "repo.zip"
        downloaded = 0
        archive_limit = max_archive_bytes()
        with requests.get(
            url,
            headers=headers,
            stream=True,
            allow_redirects=True,
            timeout=ARCHIVE_DOWNLOAD_TIMEOUT,
        ) as response:
            response.raise_for_status()
            with zip_path.open("wb") as archive_file:
                for chunk in response.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    downloaded += len(chunk)
                    if downloaded > archive_limit:
                        raise ValueError("Repository archive exceeded the configured size limit.")
                    archive_file.write(chunk)
        return _extract_archive_repo_files(zip_path, changed_paths, max_rag_files)


def _fetch_repo_files_via_tree(
    repo,
    head_sha: str,
    changed_paths: set[str],
    max_rag_files: int,
) -> list[dict]:
    """Fallback per-file fetch when the zipball download fails."""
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
            if item.size and item.size > MAX_FILE_BYTES:
                continue  # Skip very large files

            try:
                content_obj = repo.get_contents(item.path, ref=head_sha)
                text = content_obj.decoded_content.decode("utf-8", errors="ignore")
                repo_files.append({"path": item.path, "content": text})
            except Exception as exc:  # noqa: BLE001
                logger.debug("Skipping RAG file %s: %s", item.path, exc)
    except GithubException as exc:
        logger.warning("Could not fetch git tree for RAG (%s): %s", head_sha, exc)
    return repo_files


def fetch_pr_data(
    pr_url: str,
    github_token: str | None = None,
    max_rag_files: int = 200,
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
        content = ""
        try:
            content_obj = repo.get_contents(f.filename, ref=head_sha)
            content = content_obj.decoded_content.decode("utf-8", errors="ignore")
        except GithubException as exc:
            logger.debug("Could not fetch content for %s: %s", f.filename, exc)
        changed_files.append(
            {
                "filename": f.filename,
                "status": f.status,
                "patch": f.patch,
                "content": content,
            }
        )

    # Index surrounding repo files at pr.head.sha for accurate RAG on both new and old PRs
    repo_files: list[dict] = []
    try:
        repo_files = _fetch_repo_files_via_archive(
            repo_name,
            head_sha,
            github_token,
            changed_paths,
            max_rag_files,
        )
    except Exception as exc:  # noqa: BLE001 - fall back to REST tree if zipball fails
        logger.warning("Archive download failed for %s (%s); using REST tree fallback.", repo_name, exc)
        repo_files = _fetch_repo_files_via_tree(repo, head_sha, changed_paths, max_rag_files)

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


def _review_summary_body(comments: list[dict]) -> str:
    counts = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    for comment in comments:
        severity = comment.get("severity")
        if severity in counts:
            counts[severity] += 1
    breakdown = " · ".join(
        f"{severity}: {counts[severity]}" for severity in ("critical", "high", "medium", "low")
    )
    return f"🤖 **Revlo PR AI Review** — found {len(comments)} verified issue(s) ({breakdown})."


def _inline_body(comment: dict) -> str:
    body = (
        f"**[{comment['severity'].upper()} | {comment['category']}]** "
        f"(Confidence: {int(comment['confidence'] * 100)}%)\n\n{comment['comment']}"
    )
    suggested_code = (comment.get("suggested_code") or "").strip("\r\n")
    if suggested_code and comment.get("verification_status") == "passed":
        label = (
            "verified with static checks"
            if comment.get("verification_mode") == "static"
            else "verified"
        )
        body += f"\n\n**Suggested fix ({label}):**\n```suggestion\n{suggested_code}\n```"
    elif suggested_code:
        status = comment.get("verification_status") or "unavailable"
        body += (
            f"\n\n> ⚠️ An AI fix was generated but withheld because verification "
            f"did not pass (`{status}`)."
        )
    return body


def post_pr_review(pr, comments: list[dict]) -> dict:
    """Posts inline PR review comments; falls back to a summary comment on 422."""
    if not comments:
        return {"posted": False, "mode": "none", "reason": "No verified issues found."}

    review_comments = [
        {
            "path": comment["filename"],
            "line": int(comment["line"]),
            "side": "RIGHT",
            "body": _inline_body(comment),
        }
        for comment in comments
    ]

    try:
        pr.create_review(
            body=_review_summary_body(comments),
            event="COMMENT",
            comments=review_comments,
        )
        logger.info("Posted %d inline comments to PR #%d", len(comments), pr.number)
        return {"posted": True, "mode": "inline", "reason": None}

    except GithubException as exc:
        if exc.status == 422:
            logger.warning("GitHub returned 422 for inline comments; falling back to summary comment.")
            lines = ["🤖 **Revlo PR AI Review (Summary Fallback)**\n"]
            for comment in comments:
                lines.append(
                    f"- **`{comment['filename']}:{comment['line']}`** "
                    f"[{comment['severity'].upper()} · {comment['category']} · "
                    f"{int(comment['confidence'] * 100)}%]: {comment['comment']}"
                )
                suggested_code = (comment.get("suggested_code") or "").strip("\r\n")
                if suggested_code and comment.get("verification_status") == "passed":
                    lines.append(f"\n```suggestion\n{suggested_code}\n```")
                elif suggested_code:
                    lines.append("  \n  _AI fix withheld (verification did not pass)._")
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
