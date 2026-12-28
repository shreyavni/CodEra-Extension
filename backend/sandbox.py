import logging
import os
import subprocess
import sys
import sysconfig
import tempfile
import threading
from collections import Counter
from pathlib import Path

from runtime_config import hosted_mode

logger = logging.getLogger("codera.sandbox")

SANDBOX_TIMEOUT_SECONDS = int(os.getenv("SANDBOX_TIMEOUT_SECONDS", "180"))
_VENV_LOCK = threading.Lock()
_SHARED_VENV_PYTHON: Path | None = None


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


def _safe_workspace_path(root: Path, relative_path: str) -> Path:
    target = (root / relative_path).resolve()
    if target != root and root not in target.parents:
        raise ValueError(f"Unsafe workspace path: {relative_path}")
    return target


def _materialize_workspace(
    root: Path,
    changed_files: list[dict],
    repo_files: list[dict],
) -> None:
    for repo_file in repo_files:
        path = repo_file.get("path") or repo_file.get("filename", "")
        content = repo_file.get("content", "")
        if not path:
            continue
        target = _safe_workspace_path(root, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    for changed_file in changed_files:
        path = changed_file["filename"]
        content = changed_file.get("content", "")
        target = _safe_workspace_path(root, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def _venv_python(venv_dir: Path) -> Path:
    return venv_dir / ("Scripts" if sys.platform == "win32" else "bin") / (
        "python.exe" if sys.platform == "win32" else "python"
    )


def _create_venv(workspace: Path) -> Path:
    venv_dir = workspace / ".codera-venv"
    workspace.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "venv",
            "--system-site-packages",
            str(venv_dir),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Could not create temporary verification venv: "
            f"{result.stderr.strip() or result.stdout.strip()}"
        )
    return _venv_python(venv_dir)


def _get_shared_python_executable() -> Path:
    """Creates one reusable verification venv per Python version (much faster than per patch)."""
    global _SHARED_VENV_PYTHON
    with _VENV_LOCK:
        if _SHARED_VENV_PYTHON and _SHARED_VENV_PYTHON.exists():
            return _SHARED_VENV_PYTHON
        version_tag = f"{sys.version_info.major}.{sys.version_info.minor}"
        base_dir = Path(tempfile.gettempdir()) / f"codera-sandbox-venv-{version_tag}"
        existing_python = _venv_python(base_dir / ".codera-venv")
        if existing_python.exists():
            _SHARED_VENV_PYTHON = existing_python
            return existing_python
        python_executable = _create_venv(base_dir)
        _SHARED_VENV_PYTHON = python_executable
        return python_executable


def _run_command(
    command: list[str],
    workspace: Path,
    timeout: int = SANDBOX_TIMEOUT_SECONDS,
    input_text: str | None = None,
) -> subprocess.CompletedProcess:
    environment = os.environ.copy()
    try:
        parent_site_packages = sysconfig.get_paths().get("purelib") or str(
            Path(sys.prefix) / "Lib" / "site-packages"
        )
    except Exception:  # noqa: BLE001
        parent_site_packages = str(Path(sys.prefix) / "Lib" / "site-packages")
    existing_python_path = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = os.pathsep.join(
        value
        for value in (
            parent_site_packages,
            existing_python_path,
        )
        if value
    )
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        command,
        cwd=workspace,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=environment,
        input=input_text,
    )


def _ruff_diagnostics(
    python_executable: Path,
    filename: str,
    source: str,
    workspace: Path,
) -> list[dict] | None:
    result = _run_command(
        [
            str(python_executable),
            "-m",
            "ruff",
            "check",
            "--no-cache",
            "--output-format",
            "json",
            "--stdin-filename",
            filename,
            "-",
        ],
        workspace,
        timeout=60,
        input_text=source,
    )
    stdout = (result.stdout or "").strip()
    if not stdout:
        return [] if result.returncode in (0, 1) else None
    try:
        import json

        parsed = json.loads(stdout)
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(parsed, list):
        return None
    return parsed


def _ruff_key(item: dict) -> tuple[str, str]:
    return (
        str(item.get("code") or "RUFF"),
        str(item.get("message") or ""),
    )


def _ruff_new_issues(
    python_executable: Path,
    filename: str,
    workspace: Path,
    original_content: str,
) -> tuple[bool, str]:
    """Fails only when the AI patch introduces new Ruff findings (ignores pre-existing lint)."""
    patched_path = _safe_workspace_path(workspace, filename)
    try:
        patched_content = patched_path.read_text(encoding="utf-8")
    except OSError:
        return False, ""

    baseline = _ruff_diagnostics(python_executable, filename, original_content, workspace)
    patched = _ruff_diagnostics(python_executable, filename, patched_content, workspace)
    if baseline is None or patched is None:
        logger.warning("Ruff unavailable in sandbox; skipping lint comparison for %s", filename)
        return False, ""

    baseline_counts = Counter(_ruff_key(item) for item in baseline)
    patched_counts = Counter(_ruff_key(item) for item in patched)
    new_items = []
    for item in patched:
        key = _ruff_key(item)
        if patched_counts[key] > baseline_counts[key]:
            baseline_counts[key] += 1
            row = (item.get("location") or {}).get("row", "?")
            new_items.append(f"[{key[0]}] line {row}: {key[1]}")

    if not new_items:
        return False, ""
    return True, "Ruff reported new issues introduced by the patch:\n" + "\n".join(new_items[:10])


def _verify_python_workspace(
    workspace: Path,
    filename: str,
    python_executable: Path,
    original_content: str | None = None,
    run_tests: bool = True,
) -> dict:
    verification_mode = "sandbox" if run_tests else "static"
    commands = [
        [str(python_executable), "-m", "py_compile", filename],
    ]
    if run_tests:
        commands.append([str(python_executable), "-m", "pytest", "-q", "."])
    outputs = []
    for command in commands:
        result = _run_command(command, workspace)
        output = (result.stdout + result.stderr).strip()
        if output:
            outputs.append(output)

        if command[2] == "pytest" and result.returncode == 5:
            continue
        if result.returncode != 0:
            return {
                "verification_status": "failed",
                "verification_error": "\n".join(outputs)[-2000:] or (
                    f"Verification exited with code {result.returncode}."
                ),
                "verification_mode": verification_mode,
            }

    if original_content is not None:
        introduced, lint_error = _ruff_new_issues(
            python_executable,
            filename,
            workspace,
            original_content,
        )
        if introduced:
            return {
                "verification_status": "failed",
                "verification_error": lint_error,
                "verification_mode": verification_mode,
            }
        return {
            "verification_status": "passed",
            "verification_error": "",
            "verification_mode": verification_mode,
        }

    # Legacy single-pass lint (kept for backwards-compatible direct callers/tests).
    result = _run_command(
        [str(python_executable), "-m", "ruff", "check", filename],
        workspace,
    )
    output = (result.stdout + result.stderr).strip()
    if output:
        outputs.append(output)
    if result.returncode != 0:
        return {
            "verification_status": "failed",
            "verification_error": "\n".join(outputs)[-2000:] or (
                f"Verification exited with code {result.returncode}."
            ),
            "verification_mode": verification_mode,
        }
    return {
        "verification_status": "passed",
        "verification_error": "",
        "verification_mode": verification_mode,
    }


def _node_syntax_check(filename: str, patched_content: str) -> dict | None:
    """Free fallback for JS files when Tree-sitter cannot load on this machine."""
    import shutil

    suffix = Path(filename).suffix.lower()
    if suffix not in {".js", ".mjs", ".cjs"} or shutil.which("node") is None:
        return None
    with tempfile.TemporaryDirectory(prefix="codera-node-") as temp_dir:
        target = Path(temp_dir) / Path(filename).name
        target.write_text(patched_content, encoding="utf-8")
        try:
            result = subprocess.run(
                ["node", "--check", str(target)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            logger.debug("Node syntax check unavailable for %s: %s", filename, exc)
            return None
    if result.returncode == 0:
        return {
            "verification_status": "passed",
            "verification_error": "",
            "verification_mode": "static",
        }
    error = (result.stderr or result.stdout or "Node reported a syntax error.").strip()
    return {
        "verification_status": "failed",
        "verification_error": f"Node syntax check failed for {filename}:\n{error[-1500:]}",
        "verification_mode": "static",
    }


def _verify_non_python_syntax(filename: str, patched_content: str) -> dict:
    from code_indexer import has_syntax_errors

    has_errors = has_syntax_errors(filename, patched_content)
    if has_errors is None:
        node_result = _node_syntax_check(filename, patched_content)
        if node_result is not None:
            return node_result
        return {
            "verification_status": "unavailable",
            "verification_error": (
                f"No syntax verifier is available for {filename} on this machine "
                "(only Python supports pytest execution)."
            ),
            "verification_mode": "static",
        }
    if has_errors:
        return {
            "verification_status": "failed",
            "verification_error": f"Tree-sitter reported a syntax error in the patched {filename}.",
            "verification_mode": "static",
        }
    return {
        "verification_status": "passed",
        "verification_error": "",
        "verification_mode": "static",
    }


def verify_suggested_code(
    filename: str,
    original_content: str,
    line_number: int,
    suggested_code: str,
    changed_files: list[dict],
    repo_files: list[dict],
) -> dict:
    if not suggested_code:
        return {
            "verification_status": "not_required",
            "verification_error": "",
            "verification_mode": "none",
        }

    original_lines = original_content.splitlines()
    if (
        1 <= line_number <= len(original_lines)
        and suggested_code.strip() == original_lines[line_number - 1].strip()
    ):
        return {
            "verification_status": "failed",
            "verification_error": "Suggested code is identical to the original line (no-op fix).",
            "verification_mode": "none",
        }

    try:
        patched_content = apply_suggested_code(
            original_content, line_number, suggested_code
        )
    except ValueError as exc:
        return {
            "verification_status": "failed",
            "verification_error": str(exc),
            "verification_mode": "none",
        }

    patched_files = [
        {
            **changed_file,
            "content": (
                patched_content
                if changed_file["filename"] == filename
                else changed_file.get("content", "")
            ),
        }
        for changed_file in changed_files
    ]

    suffix = Path(filename).suffix.lower()
    if suffix != ".py":
        return _verify_non_python_syntax(filename, patched_content)

    with tempfile.TemporaryDirectory(prefix="codera-sandbox-") as temp_dir:
        workspace = Path(temp_dir)
        try:
            _materialize_workspace(workspace, patched_files, repo_files)
            if hosted_mode():
                # Hosted mode only runs static checks (compile + Ruff diff); it
                # never creates a venv or executes repository tests.
                return _verify_python_workspace(
                    workspace,
                    filename,
                    Path(sys.executable),
                    original_content=original_content,
                    run_tests=False,
                )
            python_executable = _get_shared_python_executable()
            return _verify_python_workspace(
                workspace,
                filename,
                python_executable,
                original_content=original_content,
            )
        except FileNotFoundError:
            return {
                "verification_status": "unavailable",
                "verification_error": "Python executable was not found.",
                "verification_mode": "static" if hosted_mode() else "sandbox",
            }
        except subprocess.TimeoutExpired:
            return {
                "verification_status": "timeout",
                "verification_error": (
                    f"Sandbox verification exceeded {SANDBOX_TIMEOUT_SECONDS} seconds."
                ),
                "verification_mode": "static" if hosted_mode() else "sandbox",
            }
        except RuntimeError as exc:
            return {
                "verification_status": "unavailable",
                "verification_error": str(exc),
                "verification_mode": "static" if hosted_mode() else "sandbox",
            }
        except ValueError as exc:
            return {
                "verification_status": "failed",
                "verification_error": str(exc),
                "verification_mode": "static" if hosted_mode() else "sandbox",
            }


def verify_suggested_comments(
    comments: list[dict],
    changed_files: list[dict],
    repo_files: list[dict],
) -> list[dict]:
    changed_by_filename = {
        changed_file["filename"]: changed_file for changed_file in changed_files
    }
    verified_comments = []

    for comment in comments:
        updated = dict(comment)
        suggested_code = updated.get("suggested_code", "")
        if not suggested_code:
            updated["verification_status"] = "not_required"
            updated["verification_error"] = ""
            updated["verification_mode"] = "none"
            verified_comments.append(updated)
            continue

        changed_file = changed_by_filename.get(updated["filename"])
        original_content = changed_file.get("content", "") if changed_file else ""
        if not original_content:
            updated["verification_status"] = "unavailable"
            updated["verification_error"] = (
                f"Original content was unavailable for {updated['filename']}; "
                "suggestion could not be verified."
            )
            updated["verification_mode"] = "static" if hosted_mode() else "sandbox"
            verified_comments.append(updated)
            continue

        result = verify_suggested_code(
            filename=updated["filename"],
            original_content=original_content,
            line_number=int(updated["line"]),
            suggested_code=suggested_code,
            changed_files=changed_files,
            repo_files=repo_files,
        )
        updated.update(result)
        verified_comments.append(updated)

    return verified_comments
