import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from feedback import (
    FeedbackKeyRequest,
    FeedbackRequest,
    export_dpo_dataset,
    feedback_overview,
    feedback_stats,
    record_feedback,
    remove_feedback,
)


def _feedback_request(decision: str, **overrides) -> FeedbackRequest:
    payload = {
        "pr_url": "https://github.com/shreyavni/CodEra/pull/1",
        "filename": "test.py",
        "line": 5,
        "decision": decision,
        "comment": "calculate_area adds instead of multiplying.",
        "suggested_code": "    result = length * width",
        "original_code": "    result = length + width",
        "severity": "high",
        "category": "logic",
    }
    payload.update(overrides)
    return FeedbackRequest(**payload)


class FeedbackTests(unittest.TestCase):
    def test_export_creates_dpo_pairs(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "preferences.jsonl"
            path.write_text(
                json.dumps(
                    {
                        "pr_url": "https://github.com/a/b/pull/1",
                        "filename": "app.py",
                        "line": 10,
                        "decision": "accepted",
                        "comment": "Fix off-by-one",
                        "suggested_code": "return a + 1",
                        "original_code": "return a",
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            with patch.dict(os.environ, {"FEEDBACK_LOG_PATH": str(path)}):
                result = export_dpo_dataset()

            output = Path(result["path"])
            row = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(result["exported"], 1)
            self.assertEqual(row["chosen"], "return a + 1")
            self.assertEqual(row["rejected"], "return a")
            self.assertIn("app.py:10", row["prompt"])

    def test_record_feedback_without_suggested_code_and_stats(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "preferences.jsonl"
            with patch.dict(os.environ, {"FEEDBACK_LOG_PATH": str(path)}):
                record_feedback(
                    FeedbackRequest(
                        pr_url="https://github.com/a/b/pull/1",
                        filename="app.py",
                        line=4,
                        decision="accepted",
                        comment="Useful catch",
                        category="security",
                    )
                )
                record_feedback(
                    FeedbackRequest(
                        pr_url="https://github.com/a/b/pull/1",
                        filename="app.py",
                        line=5,
                        decision="rejected",
                        comment="False positive",
                        category="logic",
                        suggested_code="x = 1",
                        original_code="x = 2",
                    )
                )
                stats = feedback_stats()
                exported = export_dpo_dataset()

            self.assertEqual(stats["total"], 2)
            self.assertEqual(stats["accepted"], 1)
            self.assertEqual(stats["rejected"], 1)
            self.assertEqual(stats["acceptance_rate"], 50.0)
            self.assertEqual(stats["preference_pairs"], 1)
            self.assertEqual(stats["by_category"]["security"]["accepted"], 1)
            self.assertEqual(exported["exported"], 1)

    def test_export_skips_identical_and_malformed_rows(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "preferences.jsonl"
            lines = [
                "{not json",
                json.dumps(
                    {
                        "pr_url": "u",
                        "filename": "a.py",
                        "line": 1,
                        "decision": "accepted",
                        "comment": "c",
                        "suggested_code": "same",
                        "original_code": "same",
                    }
                ),
            ]
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            with patch.dict(os.environ, {"FEEDBACK_LOG_PATH": str(path)}):
                result = export_dpo_dataset()
            self.assertEqual(result["exported"], 0)
            self.assertEqual(result["skipped_malformed"], 1)


    def test_reject_then_accept_replaces_row_and_exports_suggested_fix(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "preferences.jsonl"
            with patch.dict(os.environ, {"FEEDBACK_LOG_PATH": str(path)}):
                first = record_feedback(_feedback_request("rejected"))
                second = record_feedback(_feedback_request("accepted"))
                stats = feedback_stats()
                exported = export_dpo_dataset()

            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            self.assertTrue(first["stored"])
            self.assertFalse(first["updated"])
            self.assertTrue(second["updated"])
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["decision"], "accepted")
            self.assertEqual(stats["total"], 1)
            self.assertEqual(stats["accepted"], 1)
            self.assertEqual(stats["rejected"], 0)
            self.assertEqual(stats["acceptance_rate"], 100.0)
            self.assertEqual(stats["preference_pairs"], 1)
            self.assertEqual(exported["exported"], 1)
            dpo_rows = [
                json.loads(line) for line in Path(exported["path"]).read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(len(dpo_rows), 1)
            self.assertEqual(dpo_rows[0]["chosen"], "result = length * width")
            self.assertEqual(dpo_rows[0]["rejected"], "result = length + width")

    def test_accept_then_reject_exports_original_as_chosen(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "preferences.jsonl"
            with patch.dict(os.environ, {"FEEDBACK_LOG_PATH": str(path)}):
                record_feedback(_feedback_request("accepted"))
                record_feedback(_feedback_request("rejected"))
                stats = feedback_stats()
                exported = export_dpo_dataset()

            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["decision"], "rejected")
            self.assertEqual(stats["rejected"], 1)
            self.assertEqual(stats["preference_pairs"], 1)
            self.assertEqual(exported["exported"], 1)
            dpo_rows = [
                json.loads(line) for line in Path(exported["path"]).read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(len(dpo_rows), 1)
            self.assertEqual(dpo_rows[0]["chosen"], "result = length + width")
            self.assertEqual(dpo_rows[0]["rejected"], "result = length * width")

    def test_legacy_duplicates_use_latest_timestamp_for_stats_and_export(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "preferences.jsonl"
            base = {
                "pr_url": "https://github.com/a/b/pull/1",
                "filename": "app.py",
                "line": 10,
                "comment": "Fix off-by-one",
                "suggested_code": "return a + 1",
                "original_code": "return a",
                "category": "logic",
            }
            rows = [
                {**base, "decision": "accepted", "timestamp": "2026-01-02T10:00:00+00:00"},
                {**base, "decision": "rejected", "timestamp": "2026-01-01T10:00:00+00:00"},
            ]
            path.write_text(
                "".join(json.dumps(row) + "\n" for row in rows),
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"FEEDBACK_LOG_PATH": str(path)}):
                stats = feedback_stats()
                overview = feedback_overview()
                exported = export_dpo_dataset()

            self.assertEqual(stats["total"], 1)
            self.assertEqual(stats["accepted"], 1)
            self.assertEqual(stats["rejected"], 0)
            self.assertEqual(stats["preference_pairs"], 1)
            self.assertEqual(overview["total_items"], 1)
            self.assertEqual(overview["items"][0]["decision"], "accepted")
            self.assertEqual(
                overview["items"][0]["dpo_pair"],
                {"chosen": "return a + 1", "rejected": "return a"},
            )
            self.assertEqual(exported["exported"], 1)
            dpo_row = json.loads(Path(exported["path"]).read_text(encoding="utf-8"))
            self.assertEqual(dpo_row["chosen"], "return a + 1")

    def test_feedback_overview_returns_distinct_findings_and_removal_clears_one(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "preferences.jsonl"
            with patch.dict(os.environ, {"FEEDBACK_LOG_PATH": str(path)}):
                record_feedback(_feedback_request("accepted"))
                record_feedback(
                    _feedback_request(
                        "rejected",
                        line=9,
                        comment="Different finding on line 9",
                    )
                )
                # Same line/category but a different comment is a distinct finding.
                record_feedback(
                    _feedback_request(
                        "rejected",
                        line=9,
                        comment="Another distinct finding on line 9",
                    )
                )
                overview = feedback_overview()
                removed = remove_feedback(
                    FeedbackKeyRequest(
                        pr_url="https://github.com/shreyavni/CodEra/pull/1",
                        filename="test.py",
                        line=5,
                        category="logic",
                        comment="calculate_area adds instead of multiplying.",
                    )
                )
                stats = feedback_stats()
                exported = export_dpo_dataset()

            self.assertEqual(overview["total_items"], 3)
            self.assertEqual(len(overview["items"]), 3)
            self.assertTrue(removed["removed"])
            self.assertEqual(removed["remaining"], 2)
            self.assertEqual(stats["total"], 2)
            self.assertEqual(stats["accepted"], 0)
            self.assertEqual(stats["rejected"], 2)
            self.assertEqual(exported["exported"], 2)
            remaining_text = path.read_text(encoding="utf-8")
            self.assertNotIn("calculate_area adds instead of multiplying.", remaining_text)

    def test_remove_missing_finding_is_idempotent(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "preferences.jsonl"
            with patch.dict(os.environ, {"FEEDBACK_LOG_PATH": str(path)}):
                result = remove_feedback(
                    FeedbackKeyRequest(
                        pr_url="https://github.com/a/b/pull/1",
                        filename="missing.py",
                        line=1,
                        category="logic",
                        comment="does not exist",
                    )
                )
            self.assertFalse(result["removed"])
            self.assertEqual(result["remaining"], 0)
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
