"""Deploy your own Revlo PR backend to a Hugging Face Docker Space.

Usage:
    set HF_TOKEN=hf_xxx          # or put HF_TOKEN=hf_xxx in .env
    python scripts/deploy_hf_space.py --repo-id <your-user>/revlo-backend

    # Preview the staged files without uploading:
    python scripts/deploy_hf_space.py --dry-run
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
DEFAULT_REPO_ID = os.getenv("HF_SPACE_REPO_ID", "").strip()
EXCLUDED_BACKEND_PREFIXES = ("test_",)
EXCLUDED_BACKEND_FILES = {"train_dpo.py", "cli.py", "requirements-dpo.txt"}

SPACE_README = """---
title: Revlo PR Backend
emoji: 🤖
colorFrom: yellow
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
---

# Revlo PR Backend

FastAPI backend for the Revlo PR Chrome extension (BYOK multi-agent PR review).

- Hosted mode is enabled by default (`REVLO_HOSTED_MODE=true`, static-only fix verification).
- Users supply their own Gemini/Groq key with each request; no server-side provider keys are needed.
- Health check: `/health`
- API docs: `/docs`
"""


def _backend_runtime_files() -> list[Path]:
    files = []
    for path in sorted(BACKEND_DIR.iterdir()):
        if not path.is_file():
            continue
        if path.suffix not in {".py", ".txt"}:
            continue
        if path.name.startswith(EXCLUDED_BACKEND_PREFIXES) or path.name in EXCLUDED_BACKEND_FILES:
            continue
        files.append(path)
    return files


def stage_space(target_dir: Path) -> list[str]:
    """Copies only the files needed to build/run the hosted Space into target_dir."""
    target_dir = Path(target_dir)
    staged: list[str] = []

    for name in ("Dockerfile", ".dockerignore"):
        source = ROOT / name
        if not source.is_file():
            raise FileNotFoundError(f"Missing required file: {source}")
        shutil.copy2(source, target_dir / name)
        staged.append(name)

    backend_target = target_dir / "backend"
    backend_target.mkdir(parents=True, exist_ok=True)
    for source in _backend_runtime_files():
        shutil.copy2(source, backend_target / source.name)
        staged.append(f"backend/{source.name}")

    (target_dir / "README.md").write_text(SPACE_README, encoding="utf-8", newline="\n")
    staged.append("README.md")
    return staged


def space_urls(repo_id: str) -> tuple[str, str]:
    slug = repo_id.replace("/", "-").replace("_", "-").lower()
    return (
        f"https://huggingface.co/spaces/{repo_id}",
        f"https://{slug}.hf.space/health",
    )


def wait_for_health(url: str, timeout_seconds: int) -> bool:
    deadline = time.monotonic() + max(0, timeout_seconds)
    while True:
        try:
            with urllib.request.urlopen(url, timeout=20) as response:
                body = response.read().decode("utf-8", errors="replace")
                if response.status == 200 and '"status":"ok"' in body.replace(" ", ""):
                    return True
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(5)


def deploy(repo_id: str, token: str, private: bool = False) -> str:
    from huggingface_hub import HfApi

    api = HfApi(token=token)
    api.create_repo(
        repo_id=repo_id,
        repo_type="space",
        space_sdk="docker",
        private=private,
        exist_ok=True,
    )
    with tempfile.TemporaryDirectory(prefix="revlo-hf-space-") as temp_dir:
        stage_dir = Path(temp_dir)
        stage_space(stage_dir)
        commit = api.upload_folder(
            folder_path=str(stage_dir),
            repo_id=repo_id,
            repo_type="space",
            commit_message="Deploy Revlo PR hosted backend",
        )
    return getattr(commit, "oid", str(commit))


def _load_env_files() -> None:
    """Loads local .env files without overriding already-set environment variables."""
    load_dotenv(ROOT / ".env")
    load_dotenv(BACKEND_DIR / ".env")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--repo-id",
        default=DEFAULT_REPO_ID or None,
        help="HF Space id, e.g. <user>/revlo-backend (or set HF_SPACE_REPO_ID).",
    )
    parser.add_argument("--private", action="store_true", help="Create the Space as private (not reachable by the extension).")
    parser.add_argument("--dry-run", action="store_true", help="Stage files locally and print them without uploading.")
    parser.add_argument("--wait", type=int, default=0, metavar="SECONDS", help="Poll the public /health URL after upload.")
    args = parser.parse_args(argv)
    if not args.repo_id:
        parser.error("--repo-id is required (or set HF_SPACE_REPO_ID).")

    if args.dry_run:
        with tempfile.TemporaryDirectory(prefix="revlo-hf-space-") as temp_dir:
            staged = stage_space(Path(temp_dir))
        print(f"Would upload {len(staged)} files to {args.repo_id}:")
        for path in staged:
            print(f" - {path}")
        return 0

    _load_env_files()
    token = (os.getenv("HF_TOKEN") or os.getenv("HUGGING_FACE_HUB_TOKEN") or "").strip()
    if not token:
        print(
            "Missing HF_TOKEN. Create a write token at https://huggingface.co/settings/tokens "
            "and set it in your environment or in the repo-root .env file (HF_TOKEN=hf_...).\n"
            "For a free no-card deployment, apply render.yaml in Render instead (see README.md).",
            file=sys.stderr,
        )
        return 1

    try:
        revision = deploy(args.repo_id, token, private=args.private)
    except Exception as exc:  # noqa: BLE001 - surface actionable deployment errors
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status == 402:
            print(
                "Hugging Face returned HTTP 402 Payment Required: Docker Spaces now require a "
                "Hugging Face PRO subscription (Static Spaces are still free, but cannot run "
                "this FastAPI backend).\n"
                "Options:\n"
                "  1. Use the free Render Blueprint (render.yaml) - no credit card or paid plan:\n"
                "     see README.md -> Self-hosting -> Option A (Render).\n"
                "  2. Subscribe to Hugging Face PRO, then rerun this command.\n"
                "  3. Deploy the same Dockerfile to another container host (for example "
                "Google Cloud Run, which requires a billing account).\n"
                "Your token itself is valid; this is an account billing/hardware restriction.",
                file=sys.stderr,
            )
            return 2
        if status in (401, 403):
            print(
                f"Hugging Face rejected the token (HTTP {status}). Check that HF_TOKEN is a "
                "current Write token from https://huggingface.co/settings/tokens.",
                file=sys.stderr,
            )
            return 2
        print(f"Hugging Face deployment failed: {exc}", file=sys.stderr)
        return 1

    space_page, health_url = space_urls(args.repo_id)
    print(f"Uploaded to {space_page} (revision {revision})")
    print(f"Waiting for build? Check: {health_url}")

    if args.wait > 0:
        print(f"Polling {health_url} for up to {args.wait}s...")
        if not wait_for_health(health_url, args.wait):
            print("Backend did not report healthy within the timeout; check the Space build logs.", file=sys.stderr)
            return 1
        print("Backend is healthy.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
