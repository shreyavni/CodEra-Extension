"""Provider-agnostic LLM response parsing, error classes, and secret redaction."""

from __future__ import annotations

import json
import re
from typing import Any

JSON_SCHEMA_INSTRUCTIONS = """
Respond with ONLY a valid JSON object (no Markdown fences, no prose) in this exact shape:
{"comments": [{"filename": "path/to/file", "line": 12, "severity": "critical|high|medium|low",
"category": "security|logic|quality", "confidence": 0.0, "comment": "explanation",
"suggested_code": "", "patch": ""}]}
If there are no issues, return {"comments": []}.
"""


class LLMError(RuntimeError):
    pass


def redact_secret(text: object, secret: str | None) -> str:
    value = str(text)
    if secret and len(secret) >= 4:
        value = value.replace(secret, "[redacted]")
    return value


def is_transient(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(
        marker in text
        for marker in (
            "429",
            "500",
            "502",
            "503",
            "504",
            "unavailable",
            "resource_exhausted",
            "rate limit",
            "ratelimit",
            "timed out",
            "timeout",
            "temporarily",
        )
    )


def is_auth_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(
        marker in text
        for marker in (
            "401",
            "invalid_api_key",
            "invalid api key",
            "api_key_invalid",
            "api key not valid",
            "unauthorized",
            "authentication",
        )
    )


def strip_code_fences(text: str) -> str:
    cleaned = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*(.*?)\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    return cleaned


def extract_json_payload(text: str) -> Any:
    cleaned = strip_code_fences(text)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    starts = [idx for idx in (cleaned.find("{"), cleaned.find("[")) if idx != -1]
    if not starts:
        raise ValueError("LLM response did not contain JSON.")
    start = min(starts)
    end = max(cleaned.rfind("}"), cleaned.rfind("]"))
    if end <= start:
        raise ValueError("LLM response contained incomplete JSON.")
    return json.loads(cleaned[start : end + 1])


def normalize_comment(raw: Any) -> dict | None:
    if not isinstance(raw, dict):
        return None
    comment_text = str(raw.get("comment") or "").strip()
    if not comment_text:
        return None
    try:
        line = int(raw.get("line"))
    except (TypeError, ValueError):
        return None
    if line < 1:
        return None

    severity = str(raw.get("severity") or "medium").strip().lower()
    if severity not in {"critical", "high", "medium", "low"}:
        severity = "medium"

    category = str(raw.get("category") or "logic").strip().lower()
    if category in {"bug", "correctness"}:
        category = "logic"
    elif category in {"style", "maintainability", "performance", "readability"}:
        category = "quality"
    if category not in {"security", "logic", "quality"}:
        category = "logic"

    try:
        confidence = float(raw.get("confidence", 0.7))
    except (TypeError, ValueError):
        confidence = 0.7
    if confidence > 1.0:
        confidence = confidence / 100.0 if confidence <= 100.0 else 1.0
    confidence = max(0.0, min(1.0, confidence))

    filename = str(raw.get("filename") or raw.get("file") or "").strip()
    if not filename:
        return None

    return {
        "filename": filename,
        "line": line,
        "severity": severity,
        "category": category,
        "confidence": confidence,
        "comment": comment_text,
        "suggested_code": str(raw.get("suggested_code") or ""),
        "patch": str(raw.get("patch") or ""),
    }


def parse_comments_response(text: str, response_model: Any) -> list[dict]:
    data = extract_json_payload(text)
    if isinstance(data, list):
        data = {"comments": data}
    if isinstance(data, dict) and "comments" not in data:
        data = {"comments": [data]} if "filename" in data and "line" in data else {"comments": []}
    if not isinstance(data, dict) or not isinstance(data.get("comments"), list):
        raise ValueError("LLM response JSON must contain a comments list.")

    normalized_comments = []
    for raw in data["comments"]:
        normalized = normalize_comment(raw)
        if normalized is not None:
            normalized_comments.append(normalized)

    parsed = response_model.model_validate({"comments": normalized_comments})
    comments = getattr(parsed, "comments", parsed)
    return [comment.model_dump() for comment in comments]
