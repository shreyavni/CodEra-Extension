import json
import logging
import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

logger = logging.getLogger("codera.feedback")

DEFAULT_CLIENT_ID = "local"
DPO_FILENAME = "codera-dpo-dataset.jsonl"


class FeedbackRequest(BaseModel):
    pr_url: str = Field(..., min_length=1, max_length=500)
    filename: str = Field(..., min_length=1, max_length=1000)
    line: int = Field(..., ge=1)
    decision: Literal["accepted", "rejected"]
    comment: str = Field(..., min_length=1, max_length=10_000)
    suggested_code: str = Field(default="", max_length=20_000)
    original_code: str = Field(default="", max_length=20_000)
    severity: str = Field(default="", max_length=40)
    category: str = Field(default="", max_length=40)
    provider: str = Field(default="", max_length=40)
    model: str = Field(default="", max_length=200)
    verification_status: str = Field(default="", max_length=40)


class FeedbackKeyRequest(BaseModel):
    """Identifies one review finding for clearing/changing feedback."""

    pr_url: str = Field(..., min_length=1, max_length=500)
    filename: str = Field(..., min_length=1, max_length=1000)
    line: int = Field(..., ge=1)
    category: str = Field(default="", max_length=40)
    comment: str = Field(default="", max_length=10_000)


_FEEDBACK_LOCK = threading.Lock()
_MIN_TIMESTAMP = datetime.min.replace(tzinfo=UTC)


def _feedback_path() -> Path:
    return Path(
        os.getenv(
            "FEEDBACK_LOG_PATH",
            str(Path(__file__).resolve().parent / "feedback" / "preferences.jsonl"),
        )
    )


def _row_client_id(row: dict) -> str:
    return str(row.get("client_id") or DEFAULT_CLIENT_ID)


def _finding_key(row: dict) -> tuple[str, str, str, int, str, str]:
    """Stable identity for one finding, scoped to one extension installation."""
    try:
        line = int(row.get("line") or 0)
    except (TypeError, ValueError):
        line = 0
    return (
        _row_client_id(row),
        str(row.get("pr_url") or "").strip(),
        str(row.get("filename") or "").strip(),
        line,
        str(row.get("category") or "").strip().lower(),
        str(row.get("comment") or "").strip(),
    )


def _rows_for_client(rows: list[dict], client_id: str) -> list[dict]:
    return [row for row in rows if _row_client_id(row) == (client_id or DEFAULT_CLIENT_ID)]


def _parse_timestamp(value: object) -> datetime:
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=UTC)
            return parsed.astimezone(UTC)
        except ValueError:
            pass
    return _MIN_TIMESTAMP


def _dedupe_latest(rows: list[dict]) -> list[dict]:
    """Keeps only the newest decision for each finding, oldest first."""
    latest: dict[tuple[str, str, str, int, str, str], tuple[datetime, int, dict]] = {}
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        key = _finding_key(row)
        candidate = (_parse_timestamp(row.get("timestamp")), index, row)
        current = latest.get(key)
        if current is None or candidate[:2] >= current[:2]:
            latest[key] = candidate
    return [item[2] for item in sorted(latest.values(), key=lambda item: (item[0], item[1]))]


def _dpo_pair(row: dict) -> dict[str, str] | None:
    """Maps a decision to its DPO preference pair, or None when unusable.

    Accepting prefers the suggested fix over the original code. Rejecting a
    finding (false positive or bad fix) prefers the original code over the
    suggested fix.
    """
    decision = row.get("decision")
    if decision not in {"accepted", "rejected"}:
        return None
    suggested = str(row.get("suggested_code") or "").strip()
    original = str(row.get("original_code") or "").strip()
    if not suggested or not original or suggested == original:
        return None
    if decision == "accepted":
        return {"chosen": suggested, "rejected": original}
    return {"chosen": original, "rejected": suggested}


def _read_rows() -> tuple[list[dict], int]:
    source = _feedback_path()
    if not source.exists():
        return [], 0
    rows = []
    malformed = 0
    with source.open("r", encoding="utf-8") as feedback_file:
        for raw_line in feedback_file:
            if raw_line.strip():
                try:
                    row = json.loads(raw_line)
                except json.JSONDecodeError:
                    malformed += 1
                    logger.warning("Skipping malformed feedback row.")
                    continue
                if isinstance(row, dict):
                    rows.append(row)
                else:
                    malformed += 1
                    logger.warning("Skipping malformed feedback row.")
    return rows, malformed


def _write_rows(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(
        f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    )
    try:
        with temp_path.open("w", encoding="utf-8", newline="\n") as feedback_file:
            for row in rows:
                feedback_file.write(json.dumps(row, ensure_ascii=False) + "\n")
        os.replace(temp_path, path)
    finally:
        if temp_path.exists():
            temp_path.unlink(missing_ok=True)


def record_feedback(req: FeedbackRequest, client_id: str = DEFAULT_CLIENT_ID) -> dict:
    """Upserts feedback by finding so changing a decision never duplicates rows."""
    path = _feedback_path()
    client_id = client_id or DEFAULT_CLIENT_ID
    with _FEEDBACK_LOCK:
        rows, malformed = _read_rows()
        record = {
            **req.model_dump(),
            "client_id": client_id,
            "timestamp": datetime.now(UTC).isoformat(),
        }
        key = _finding_key(record)
        updated = any(_finding_key(row) == key for row in rows)
        rows = [row for row in rows if _finding_key(row) != key]
        rows.append(record)
        _write_rows(path, _dedupe_latest(rows))
    if malformed:
        logger.warning("Dropped %d malformed feedback row(s) while saving.", malformed)
    return {"stored": True, "decision": req.decision, "updated": updated}


def remove_feedback(req: FeedbackKeyRequest, client_id: str = DEFAULT_CLIENT_ID) -> dict:
    """Removes the feedback decision for one finding (used by Clear/Undo)."""
    path = _feedback_path()
    client_id = client_id or DEFAULT_CLIENT_ID
    with _FEEDBACK_LOCK:
        rows, malformed = _read_rows()
        key = _finding_key({**req.model_dump(), "client_id": client_id})
        kept = [row for row in rows if _finding_key(row) != key]
        removed = len(kept) != len(rows)
        deduped = _dedupe_latest(kept)
        if removed or len(deduped) != len(rows):
            _write_rows(path, deduped)
        remaining = len(_rows_for_client(deduped, client_id))
    if malformed:
        logger.warning("Dropped %d malformed feedback row(s) while removing.", malformed)
    return {"removed": removed, "remaining": remaining}


def _compute_stats(rows: list[dict], malformed: int) -> dict:
    accepted = sum(1 for row in rows if row.get("decision") == "accepted")
    rejected = sum(1 for row in rows if row.get("decision") == "rejected")
    total = accepted + rejected
    by_category: dict[str, dict[str, int]] = {}
    for row in rows:
        category = row.get("category") or "unknown"
        bucket = by_category.setdefault(category, {"accepted": 0, "rejected": 0})
        if row.get("decision") == "accepted":
            bucket["accepted"] += 1
        elif row.get("decision") == "rejected":
            bucket["rejected"] += 1
    return {
        "total": total,
        "accepted": accepted,
        "rejected": rejected,
        "acceptance_rate": round(accepted / total * 100, 1) if total else 0.0,
        "preference_pairs": sum(1 for row in rows if _dpo_pair(row) is not None),
        "by_category": by_category,
        "skipped_malformed": malformed,
    }


def feedback_stats(client_id: str = DEFAULT_CLIENT_ID) -> dict:
    rows, malformed = _read_rows()
    latest = _dedupe_latest(_rows_for_client(rows, client_id or DEFAULT_CLIENT_ID))
    return _compute_stats(latest, malformed)


def feedback_overview(limit: int = 20, client_id: str = DEFAULT_CLIENT_ID) -> dict:
    """Returns deduplicated stats and recent decisions with their exact DPO pairs."""
    rows, malformed = _read_rows()
    latest = _dedupe_latest(_rows_for_client(rows, client_id or DEFAULT_CLIENT_ID))
    stats = _compute_stats(latest, malformed)
    items = []
    for row in reversed(latest):
        item = {key: value for key, value in row.items() if key != "client_id"}
        item["dpo_pair"] = _dpo_pair(row)
        items.append(item)
    return {
        "stats": stats,
        "items": items[: max(0, limit)],
        "total_items": len(latest),
    }


def export_dpo_dataset(client_id: str = DEFAULT_CLIENT_ID) -> dict:
    """Builds a client-scoped JSONL preference dataset and returns it as text."""
    rows, malformed = _read_rows()
    latest = _dedupe_latest(_rows_for_client(rows, client_id or DEFAULT_CLIENT_ID))
    lines: list[str] = []

    for row in latest:
        pair = _dpo_pair(row)
        if pair is None:
            continue
        original = str(row.get("original_code") or "").strip()
        prompt = (
            f"PR: {row.get('pr_url', '')}\n"
            f"File: {row.get('filename', '')}:{row.get('line', '')}\n"
            f"Issue: {row.get('comment', '')}\n"
            f"Original code: {original}\n"
            "Return the preferred corrected line."
        )
        lines.append(
            json.dumps(
                {
                    "prompt": prompt,
                    "chosen": pair["chosen"],
                    "rejected": pair["rejected"],
                },
                ensure_ascii=False,
            )
        )

    content = "\n".join(lines) + ("\n" if lines else "")
    return {
        "exported": len(lines),
        "skipped_malformed": malformed,
        "filename": DPO_FILENAME,
        "content": content,
    }
