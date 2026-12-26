import logging
import re
import time
from typing import Literal
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

logger = logging.getLogger("codera.agents")

PRIMARY_MODEL = "gemini-2.5-flash"
FALLBACK_MODEL = "gemini-2.5-flash-lite"


class ReviewComment(BaseModel):
    filename: str
    line: int
    severity: Literal["critical", "high", "medium", "low"]
    category: Literal["security", "logic", "quality"]
    confidence: float = Field(..., ge=0.0, le=1.0)
    comment: str


class AgentResponse(BaseModel):
    comments: list[ReviewComment] = Field(default_factory=list)


def extract_valid_diff_lines(patch: str) -> set[int]:
    """Parses unified diff hunks to return valid RIGHT-side line numbers GitHub accepts."""
    valid_lines: set[int] = set()
    current_line = 0

    for raw in patch.splitlines():
        hunk_match = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", raw)
        if hunk_match:
            current_line = int(hunk_match.group(1))
            continue
        if raw.startswith("+") and not raw.startswith("+++"):
            valid_lines.add(current_line)
            current_line += 1
        elif raw.startswith("-") and not raw.startswith("---"):
            continue
        elif current_line > 0:
            valid_lines.add(current_line)
            current_line += 1

    return valid_lines


def annotate_patch_with_line_numbers(patch: str) -> str:
    """Adds explicit [R<line>] markers to unified diff lines so LLMs pick exact line numbers."""
    annotated = []
    current_line = 0

    for raw in patch.splitlines():
        hunk_match = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", raw)
        if hunk_match:
            current_line = int(hunk_match.group(1))
            annotated.append(raw)
            continue
        if raw.startswith("+") and not raw.startswith("+++"):
            annotated.append(f"[R{current_line}] {raw}")
            current_line += 1
        elif raw.startswith("-") and not raw.startswith("---"):
            annotated.append(f"[DEL] {raw}")
        elif current_line > 0:
            annotated.append(f"[R{current_line}] {raw}")
            current_line += 1
        else:
            annotated.append(raw)

    return "\n".join(annotated)


def _call_gemini_structured(client: genai.Client, prompt: str) -> list[dict]:
    """Calls Gemini with structured JSON output, automatic retry on 503/429, and model fallback."""
    models = [PRIMARY_MODEL, PRIMARY_MODEL, FALLBACK_MODEL]

    for attempt, model_name in enumerate(models):
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=AgentResponse,
                    temperature=0.1,
                ),
            )
            parsed = AgentResponse.model_validate_json(response.text)
            logger.debug("Model %s returned %d comments", model_name, len(parsed.comments))
            return [c.model_dump() for c in parsed.comments]
        except Exception as exc:
            err_str = str(exc)
            is_transient = any(code in err_str for code in ("503", "429", "UNAVAILABLE", "RESOURCE_EXHAUSTED"))
            logger.warning("Attempt %d (%s) failed: %s", attempt + 1, model_name, err_str[:160])
            if is_transient and attempt < len(models) - 1:
                time.sleep(2 * (attempt + 1))
                continue
            if attempt == len(models) - 1:
                raise
    return []


def build_rag_context(changed_files: list[dict], repo_files: list[dict], max_chars: int = 8000) -> str:
    """Selects the most relevant repo files via lightweight keyword overlap with the PR diff."""
    if not repo_files:
        return "No additional repository context available."

    diff_tokens = set(
        re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", " ".join(f["patch"] for f in changed_files))
    )

    scored = []
    for rf in repo_files:
        file_tokens = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", rf["content"]))
        overlap = len(diff_tokens & file_tokens)
        scored.append((overlap, rf))

    scored.sort(key=lambda x: x[0], reverse=True)

    chunks = []
    total_len = 0
    for _, rf in scored[:6]:
        snippet = f"--- FILE: {rf['path']} ---\n{rf['content'][:1500]}\n"
        if total_len + len(snippet) > max_chars:
            break
        chunks.append(snippet)
        total_len += len(snippet)

    return "\n".join(chunks) if chunks else "No additional repository context available."


def run_security_agent(client: genai.Client, diff_text: str, rag_context: str) -> list[dict]:
    prompt = f"""You are a senior application security engineer reviewing a GitHub PR diff.
Identify ONLY real security vulnerabilities (SQLi, XSS, hardcoded secrets/tokens, command injection, path traversal, broken auth, insecure deserialization).
Use the exact line number from the [R<line>] markers. If there are no security issues, return an empty list.

Repository Context:
{rag_context}

PR Diff:
{diff_text}
"""
    return _call_gemini_structured(client, prompt)


def run_logic_agent(
    client: genai.Client,
    diff_text: str,
    rag_context: str,
    include_style_tips: bool = False,
) -> list[dict]:
    style_instruction = (
        "You may also include concise, high-value code quality/readability improvements."
        if include_style_tips
        else "Do NOT report minor style nitpicks, formatting, or naming preferences. Only report actual bugs, crashes, edge cases, or broken logic."
    )

    prompt = f"""You are a senior software engineer reviewing a GitHub PR diff.
Identify logic bugs, null/None dereferences, off-by-one errors, unhandled exceptions, race conditions, or broken API contracts.
{style_instruction}
Use the exact line number from the [R<line>] markers. If the code is clean, return an empty list.

Repository Context:
{rag_context}

PR Diff:
{diff_text}
"""
    return _call_gemini_structured(client, prompt)


def run_critic_agent(
    client: genai.Client,
    diff_text: str,
    candidate_comments: list[dict],
    valid_lines_by_file: dict[str, set[int]],
    min_confidence: float = 0.7,
) -> list[dict]:
    if not candidate_comments:
        return []

    prompt = f"""You are a strict PR Review Critic.
Verify each candidate comment against the PR diff below:
1. Remove false positives, speculative complaints, or duplicate comments.
2. Keep only accurate, actionable comments with a realistic confidence score (0.0 to 1.0).
3. Ensure every line number matches a valid [R<line>] marker in the diff.

PR Diff:
{diff_text}

Candidate Comments:
{candidate_comments}
"""
    verified = _call_gemini_structured(client, prompt)

    # Deterministic guardrail: filter low-confidence comments & enforce valid diff line numbers
    final_comments = []
    seen = set()
    for c in verified:
        if c["confidence"] < min_confidence:
            continue
        valid_lines = valid_lines_by_file.get(c["filename"], set())
        if valid_lines and int(c["line"]) not in valid_lines:
            # Snap to nearest valid line within +/-2 lines, otherwise drop
            nearest = min(valid_lines, key=lambda ln: abs(ln - int(c["line"])))
            if abs(nearest - int(c["line"])) <= 2:
                c["line"] = nearest
            else:
                logger.debug("Dropping out-of-diff comment on %s:%s", c["filename"], c["line"])
                continue
        key = (c["filename"], int(c["line"]), c["category"])
        if key not in seen:
            seen.add(key)
            final_comments.append(c)

    return final_comments


def run_full_review_pipeline(
    changed_files: list[dict],
    repo_files: list[dict],
    gemini_api_key: str,
    include_style_tips: bool = False,
) -> list[dict]:
    """Orchestrates Repo-RAG -> Security Agent + Logic Agent -> Critic Verifier."""
    if not changed_files:
        return []

    client = genai.Client(api_key=gemini_api_key)
    rag_context = build_rag_context(changed_files, repo_files)

    valid_lines_by_file = {}
    annotated_diffs = []
    for f in changed_files:
        valid_lines_by_file[f["filename"]] = extract_valid_diff_lines(f["patch"])
        annotated_diffs.append(
            f"=== FILE: {f['filename']} ({f['status']}) ===\n"
            f"{annotate_patch_with_line_numbers(f['patch'])}"
        )
    diff_text = "\n\n".join(annotated_diffs)

    security_findings = run_security_agent(client, diff_text, rag_context)
    logic_findings = run_logic_agent(client, diff_text, rag_context, include_style_tips=include_style_tips)
    candidates = security_findings + logic_findings

    logger.info(
        "Candidates before Critic: %d (security=%d, logic=%d)",
        len(candidates),
        len(security_findings),
        len(logic_findings),
    )

    verified = run_critic_agent(client, diff_text, candidates, valid_lines_by_file)
    logger.info("Verified comments after Critic: %d", len(verified))
    return verified
