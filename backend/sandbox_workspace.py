"""Filesystem helpers for materializing a PR snapshot inside a temporary workspace."""

from __future__ import annotations

from pathlib import Path


def apply_suggested_code(content: str, line_number: int, suggested_code: str) -> str:
    lines = content.splitlines(keepends=True)
    if line_number < 1 or line_number > len(lines):
        raise ValueError(
            f"Suggested code line {line_number} is outside the file ({len(lines)} lines)."
        )

    original_line = lines[line_number - 1]
    newline = ""
    if original_line.endswith("\r\n"):
        newline = "\r\n"
    elif original_line.endswith("\n"):
        newline = "\n"
    lines[line_number - 1] = suggested_code + newline
    return "".join(lines)


def safe_workspace_path(root: Path, relative_path: str) -> Path:
    target = (root / relative_path).resolve()
    if target != root and root not in target.parents:
        raise ValueError(f"Unsafe workspace path: {relative_path}")
    return target


def materialize_workspace(
    root: Path,
    changed_files: list[dict],
    repo_files: list[dict],
) -> None:
    for repo_file in repo_files:
        path = repo_file.get("path") or repo_file.get("filename", "")
        content = repo_file.get("content", "")
        if not path:
            continue
        target = safe_workspace_path(root, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    for changed_file in changed_files:
        path = changed_file["filename"]
        content = changed_file.get("content", "")
        target = safe_workspace_path(root, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
