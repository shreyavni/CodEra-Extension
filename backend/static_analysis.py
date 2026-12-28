import json
import logging
import re
import subprocess
import sys

logger = logging.getLogger("codera.static_analysis")

SECRET_PATTERNS = [
    ("AWS access key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("GitHub token", re.compile(r"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,})")),
    ("API secret key", re.compile(r"(?:sk|rk)-[A-Za-z0-9_-]{20,}")),
    ("Google API key", re.compile(r"AIza[0-9A-Za-z\-_]{30,}")),
    ("Slack token", re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}")),
    (
        "hardcoded credential",
        re.compile(
            r"(?i)\b[A-Za-z0-9_]*(?:password|passwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token)"
            r"[A-Za-z0-9_]*\s*[:=]\s*[\"'][^\"']{8,}[\"']"
        ),
    ),
]

RUFF_SELECT = "S,B,F,E9"
MAX_HINTS = 30
RUFF_TIMEOUT_SECONDS = 25


def _added_lines(patch: str) -> list[tuple[int, str]]:
    lines = []
    current_line = 0
    for raw in patch.splitlines():
        hunk = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", raw)
        if hunk:
            current_line = int(hunk.group(1))
            continue
        if raw.startswith("+") and not raw.startswith("+++"):
            lines.append((current_line, raw[1:]))
            current_line += 1
        elif raw.startswith("-") and not raw.startswith("---") or raw.startswith("\\"):
            continue
        elif current_line > 0:
            current_line += 1
    return lines


def scan_patch_for_secrets(filename: str, patch: str) -> list[str]:
    hints = []
    for line_number, text in _added_lines(patch):
        for label, pattern in SECRET_PATTERNS:
            if pattern.search(text):
                hints.append(f"{filename}:R{line_number} possible {label} introduced by this PR")
    return hints


def _ruff_hints(filename: str, content: str, valid_lines: set[int]) -> list[str]:
    command = [
        sys.executable,
        "-m",
        "ruff",
        "check",
        "--no-cache",
        "--select",
        RUFF_SELECT,
        "--output-format",
        "json",
        "--stdin-filename",
        filename,
        "-",
    ]
    try:
        result = subprocess.run(
            command,
            input=content,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=RUFF_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.debug("Ruff static analysis unavailable for %s: %s", filename, exc)
        return []

    stdout = result.stdout.strip()
    if not stdout:
        return []
    try:
        diagnostics = json.loads(stdout)
    except json.JSONDecodeError:
        return []
    if not isinstance(diagnostics, list):
        return []

    hints = []
    for item in diagnostics:
        if not isinstance(item, dict):
            continue
        location = item.get("location") or {}
        row = location.get("row")
        if not isinstance(row, int):
            continue
        if valid_lines and row not in valid_lines:
            continue
        code = item.get("code") or "RUFF"
        message = item.get("message") or ""
        hints.append(f"{filename}:R{row} [{code}] {message}")
    return hints


def collect_static_hints(changed_files: list[dict], valid_lines_by_file: dict) -> str:
    """Runs free local scanners (secret regex + Ruff bandit/bugbear rules) on the PR diff."""
    hints: list[str] = []
    for changed_file in changed_files:
        filename = changed_file.get("filename", "")
        patch = changed_file.get("patch", "") or ""
        hints.extend(scan_patch_for_secrets(filename, patch))

        if filename.lower().endswith(".py"):
            content = changed_file.get("content", "")
            if content:
                hints.extend(
                    _ruff_hints(
                        filename,
                        content,
                        valid_lines_by_file.get(filename, set()),
                    )
                )
        if len(hints) >= MAX_HINTS:
            break

    hints = hints[:MAX_HINTS]
    if not hints:
        return ""
    return (
        "Deterministic local scanner hints (verify each one before reporting; "
        "ignore false positives):\n" + "\n".join(f"- {hint}" for hint in hints)
    )
