import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

_BACKEND_DIR = Path(__file__).resolve().parent
load_dotenv(_BACKEND_DIR.parent / ".env")
load_dotenv(_BACKEND_DIR / ".env")

from agents import run_full_review_pipeline, summarize_comments  # noqa: E402
from github_client import fetch_pr_data, post_pr_review  # noqa: E402
from llm_client import SUPPORTED_PROVIDERS  # noqa: E402


def _print_markdown(pr_url: str, comments: list[dict], summary: dict, post_result: dict) -> None:
    print(f"## Revlo PR review — {pr_url}\n")
    print(
        f"**{summary['total']} verified issue(s)** · "
        f"critical: {summary['by_severity']['critical']} · "
        f"high: {summary['by_severity']['high']} · "
        f"medium: {summary['by_severity']['medium']} · "
        f"low: {summary['by_severity']['low']}"
    )
    if post_result.get("posted"):
        print(f"\nPosted to GitHub (`{post_result.get('mode')}`).")
    print()
    for comment in comments:
        print(
            f"### `{comment['filename']}:{comment['line']}` "
            f"[{comment['severity'].upper()} · {comment['category']} · "
            f"{int(comment['confidence'] * 100)}%]\n"
        )
        print(comment["comment"])
        suggested = (comment.get("suggested_code") or "").strip()
        status = comment.get("verification_status")
        if suggested and status == "passed":
            print(f"\n**Sandbox-verified fix:**\n```python\n{suggested}\n```")
        elif suggested:
            print(f"\n_Suggested fix withheld (verification: {status})._")
        print()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run Revlo PR multi-agent PR review from the command line (free/local providers supported)."
    )
    parser.add_argument("pr_url", help="GitHub PR URL, e.g. https://github.com/org/repo/pull/1")
    parser.add_argument("--provider", choices=SUPPORTED_PROVIDERS, default=os.getenv("REVLO_PROVIDER", "gemini"))
    parser.add_argument("--api-key", default=None, help="LLM API key (or use GEMINI_API_KEY / GROQ_API_KEY env)")
    parser.add_argument("--model", default=None, help="Override the provider's default model")
    parser.add_argument("--github-token", default=os.getenv("GITHUB_TOKEN"))
    parser.add_argument("--post", action="store_true", help="Post the review to GitHub (needs a token with write access)")
    parser.add_argument("--include-style-tips", action="store_true")
    parser.add_argument("--output", type=Path, default=None, help="Write full JSON result to this file")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of Markdown")
    args = parser.parse_args(argv)

    try:
        pr_data = fetch_pr_data(args.pr_url, github_token=args.github_token)
        comments = run_full_review_pipeline(
            changed_files=pr_data["changed_files"],
            repo_files=pr_data["repo_files"],
            gemini_api_key="",
            include_style_tips=args.include_style_tips,
            repo_name=pr_data["repo_name"],
            provider=args.provider,
            api_key=args.api_key,
            model=args.model,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"Review failed: {exc}", file=sys.stderr)
        return 1

    post_result = {"posted": False, "mode": "skipped", "reason": None}
    if args.post:
        if not args.github_token:
            print("--post requires --github-token or GITHUB_TOKEN.", file=sys.stderr)
            return 2
        post_result = post_pr_review(pr_data["pr"], comments)

    summary = summarize_comments(comments)
    result = {
        "pr_url": args.pr_url,
        "provider": args.provider,
        "summary": summary,
        "comments": comments,
        "posted": post_result["posted"],
        "post_mode": post_result["mode"],
        "rag_files_indexed": len(pr_data["repo_files"]),
    }

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        _print_markdown(args.pr_url, comments, summary, post_result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
