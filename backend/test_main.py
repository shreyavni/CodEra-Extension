import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import main
from fastapi.testclient import TestClient


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)

    def test_root_redirects_to_docs(self):
        response = self.client.get("/", follow_redirects=False)
        self.assertIn(response.status_code, (302, 307))
        self.assertEqual(response.headers["location"], "/docs")

    def test_favicon_returns_no_content(self):
        response = self.client.get("/favicon.ico")
        self.assertEqual(response.status_code, 204)

    def test_health(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")
        self.assertIn("ollama", response.json()["providers"])
        self.assertEqual(response.json()["version"], main.app.version)

    def test_review_requires_api_key_for_gemini_and_groq(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": ""}):
            for provider in ("gemini", "groq"):
                response = self.client.post(
                    "/review",
                    json={"pr_url": "https://github.com/a/b/pull/1", "provider": provider},
                )
                self.assertEqual(response.status_code, 400)
                self.assertIn("API key", response.json()["detail"])

    def test_review_success_returns_summary_and_forwards_provider(self):
        comments = [
            {
                "filename": "app.py",
                "line": 4,
                "severity": "high",
                "category": "security",
                "confidence": 0.9,
                "comment": "SQL injection",
                "suggested_code": "",
                "verification_status": "not_required",
            }
        ]
        pr_data = {
            "pr": object(),
            "repo_name": "owner/repo",
            "pr_number": 1,
            "changed_files": [{"filename": "app.py", "status": "modified", "patch": "", "content": ""}],
            "repo_files": [],
        }
        with (
            patch.object(main, "fetch_pr_data", return_value=pr_data) as fetch,
            patch.object(main, "run_full_review_pipeline", return_value=comments) as pipeline,
        ):
            response = self.client.post(
                "/review",
                json={
                    "pr_url": "https://github.com/owner/repo/pull/1",
                    "provider": "groq",
                    "api_key": "gsk_test",
                    "model": "llama-test",
                },
            )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["summary"]["total"], 1)
        self.assertEqual(body["summary"]["by_severity"]["high"], 1)
        self.assertEqual(body["provider"], "groq")
        self.assertIsInstance(body["duration_ms"], int)
        self.assertGreaterEqual(body["duration_ms"], 0)
        self.assertEqual(pipeline.call_args.kwargs["provider"], "groq")
        self.assertEqual(pipeline.call_args.kwargs["api_key"], "gsk_test")
        self.assertEqual(pipeline.call_args.kwargs["model"], "llama-test")
        fetch.assert_called_once()

    def test_review_maps_llm_error_to_502(self):
        pr_data = {
            "pr": object(),
            "repo_name": "owner/repo",
            "pr_number": 1,
            "changed_files": [],
            "repo_files": [],
        }
        with (
            patch.object(main, "fetch_pr_data", return_value=pr_data),
            patch.object(
                main,
                "run_full_review_pipeline",
                side_effect=main.LLMError("gemini authentication failed"),
            ),
        ):
            response = self.client.post(
                "/review",
                json={
                    "pr_url": "https://github.com/owner/repo/pull/1",
                    "provider": "gemini",
                    "api_key": "bad-key",
                },
            )
        self.assertEqual(response.status_code, 502)
        self.assertIn("AI provider error", response.json()["detail"])
        self.assertIn("authentication failed", response.json()["detail"])

    def test_review_allows_ollama_without_key(self):
        pr_data = {
            "pr": object(),
            "repo_name": "owner/repo",
            "pr_number": 1,
            "changed_files": [],
            "repo_files": [],
        }
        with (
            patch.object(main, "fetch_pr_data", return_value=pr_data),
            patch.object(main, "run_full_review_pipeline", return_value=[]) as pipeline,
        ):
            response = self.client.post(
                "/review",
                json={"pr_url": "https://github.com/owner/repo/pull/1", "provider": "ollama"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(pipeline.call_args.kwargs["api_key"])

    def test_review_post_requires_github_token(self):
        pr_data = {
            "pr": object(),
            "repo_name": "owner/repo",
            "pr_number": 1,
            "changed_files": [],
            "repo_files": [],
        }
        with (
            patch.object(main, "fetch_pr_data", return_value=pr_data) as fetch,
            patch.object(main, "run_full_review_pipeline", return_value=[]) as pipeline,
        ):
            response = self.client.post(
                "/review",
                json={
                    "pr_url": "https://github.com/owner/repo/pull/1",
                    "api_key": "k",
                    "post_to_github": True,
                },
            )
        self.assertEqual(response.status_code, 400)
        fetch.assert_not_called()
        pipeline.assert_not_called()

    def test_feedback_accepts_issue_only_feedback_and_stats(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "preferences.jsonl"
            with patch.dict(os.environ, {"FEEDBACK_LOG_PATH": str(path)}):
                response = self.client.post(
                    "/feedback",
                    json={
                        "pr_url": "https://github.com/a/b/pull/1",
                        "filename": "app.py",
                        "line": 3,
                        "decision": "accepted",
                        "comment": "Good catch",
                        "severity": "high",
                        "category": "logic",
                    },
                )
                self.assertEqual(response.status_code, 200)
                stats = self.client.get("/feedback/stats").json()
                self.assertEqual(stats["total"], 1)
                self.assertEqual(stats["accepted"], 1)
                self.assertEqual(stats["acceptance_rate"], 100.0)
                self.assertEqual(stats["by_category"]["logic"]["accepted"], 1)

    def test_feedback_overview_delete_and_upsert_endpoints(self):
        payload = {
            "pr_url": "https://github.com/a/b/pull/1",
            "filename": "app.py",
            "line": 3,
            "decision": "rejected",
            "comment": "Bug finding",
            "suggested_code": "x = 2",
            "original_code": "x = 1",
            "severity": "high",
            "category": "logic",
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "preferences.jsonl"
            with patch.dict(os.environ, {"FEEDBACK_LOG_PATH": str(path)}):
                self.assertEqual(self.client.post("/feedback", json=payload).status_code, 200)
                changed = {**payload, "decision": "accepted"}
                response = self.client.post("/feedback", json=changed)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.json()["updated"])

                overview = self.client.get("/feedback").json()
                self.assertEqual(overview["stats"]["total"], 1)
                self.assertEqual(overview["stats"]["accepted"], 1)
                self.assertEqual(overview["items"][0]["decision"], "accepted")
                self.assertEqual(
                    overview["items"][0]["dpo_pair"],
                    {"chosen": "x = 2", "rejected": "x = 1"},
                )

                deleted = self.client.request(
                    "DELETE",
                    "/feedback",
                    json={
                        "pr_url": payload["pr_url"],
                        "filename": payload["filename"],
                        "line": payload["line"],
                        "category": payload["category"],
                        "comment": payload["comment"],
                    },
                )
                self.assertEqual(deleted.status_code, 200)
                self.assertTrue(deleted.json()["removed"])
                self.assertEqual(self.client.get("/feedback/stats").json()["total"], 0)


if __name__ == "__main__":
    unittest.main()
