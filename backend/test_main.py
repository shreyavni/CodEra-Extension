import json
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
        main._RATE_LIMITER.reset()

    def _empty_pr_data(self):
        return {
            "pr": object(),
            "repo_name": "owner/repo",
            "pr_number": 1,
            "changed_files": [],
            "repo_files": [],
        }

    def test_root_redirects_to_docs(self):
        response = self.client.get("/", follow_redirects=False)
        self.assertIn(response.status_code, (302, 307))
        self.assertEqual(response.headers["location"], "/docs")

    def test_favicon_returns_no_content(self):
        response = self.client.get("/favicon.ico")
        self.assertEqual(response.status_code, 204)

    def test_health(self):
        with patch.dict(os.environ, {"REVLO_HOSTED_MODE": "false"}):
            response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")
        self.assertIn("ollama", response.json()["providers"])
        self.assertFalse(response.json()["hosted"])
        self.assertEqual(response.json()["verification"], "sandbox")
        self.assertEqual(response.json()["version"], main.app.version)

    def test_health_in_hosted_mode_hides_ollama_and_reports_static_verification(self):
        with patch.dict(os.environ, {"REVLO_HOSTED_MODE": "true"}):
            response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["providers"], ["gemini", "groq"])
        self.assertTrue(body["hosted"])
        self.assertEqual(body["verification"], "static")
        self.assertEqual(body["version"], "1.2.0")
        self.assertEqual(body["rag"], "vector")
        self.assertIsInstance(body["active_reviews"], int)
        self.assertGreaterEqual(body["max_concurrent_reviews"], 1)

    def test_health_reports_lexical_rag_in_lightweight_mode(self):
        with patch.dict(
            os.environ,
            {"REVLO_HOSTED_MODE": "true", "REVLO_LIGHTWEIGHT_MODE": "true"},
        ):
            response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["rag"], "lexical")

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
        self.assertEqual(body["verification"], "sandbox")
        self.assertIsInstance(body["duration_ms"], int)
        self.assertGreaterEqual(body["duration_ms"], 0)
        self.assertEqual(pipeline.call_args.kwargs["provider"], "groq")
        self.assertEqual(pipeline.call_args.kwargs["api_key"], "gsk_test")
        self.assertEqual(pipeline.call_args.kwargs["model"], "llama-test")
        fetch.assert_called_once()

    def test_review_redacts_provider_key_and_github_token_from_errors(self):
        with patch.object(
            main,
            "fetch_pr_data",
            side_effect=RuntimeError("upstream failed for secret-gemini-key and ghp_secret_token"),
        ) as fetch:
            response = self.client.post(
                "/review",
                json={
                    "pr_url": "https://github.com/owner/repo/pull/1",
                    "provider": "gemini",
                    "api_key": "secret-gemini-key",
                    "github_token": "ghp_secret_token",
                },
            )
        fetch.assert_called_once()
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("secret-gemini-key", response.text)
        self.assertNotIn("ghp_secret_token", response.text)
        self.assertIn("[redacted]", response.text)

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

    def test_hosted_mode_requires_valid_client_id_header(self):
        env = {"REVLO_HOSTED_MODE": "true"}
        with patch.dict(os.environ, env):
            missing = self.client.get("/feedback/stats")
            invalid = self.client.get("/feedback/stats", headers={"X-Revlo-Client-Id": "x"})
            invalid_chars = self.client.get(
                "/feedback/stats",
                headers={"X-Revlo-Client-Id": "client id with spaces"},
            )
        self.assertEqual(missing.status_code, 400)
        self.assertIn("X-Revlo-Client-Id", missing.json()["detail"])
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(invalid_chars.status_code, 400)

    def test_hosted_mode_rejects_ollama(self):
        with patch.dict(os.environ, {"REVLO_HOSTED_MODE": "true"}):
            response = self.client.post(
                "/review",
                headers={"X-Revlo-Client-Id": "client-hosted-1"},
                json={
                    "pr_url": "https://github.com/owner/repo/pull/1",
                    "provider": "ollama",
                },
            )
        self.assertEqual(response.status_code, 400)
        self.assertIn("Ollama", response.json()["detail"])

    def test_hosted_mode_requires_request_key_and_ignores_server_env_key(self):
        with (
            patch.dict(
                os.environ,
                {
                    "REVLO_HOSTED_MODE": "true",
                    "GEMINI_API_KEY": "server-secret-should-not-be-used",
                },
            ),
            patch.object(main, "fetch_pr_data") as fetch,
        ):
            missing_key = self.client.post(
                "/review",
                headers={"X-Revlo-Client-Id": "client-hosted-2"},
                json={
                    "pr_url": "https://github.com/owner/repo/pull/1",
                    "provider": "gemini",
                },
            )
        self.assertEqual(missing_key.status_code, 400)
        self.assertIn("API key", missing_key.json()["detail"])
        fetch.assert_not_called()

    def test_hosted_mode_review_forwards_user_byok_key(self):
        with (
            patch.dict(
                os.environ,
                {
                    "REVLO_HOSTED_MODE": "true",
                    "GEMINI_API_KEY": "server-secret-should-not-be-used",
                },
            ),
            patch.object(main, "fetch_pr_data", return_value=self._empty_pr_data()) as fetch,
            patch.object(main, "run_full_review_pipeline", return_value=[]) as pipeline,
        ):
            response = self.client.post(
                "/review",
                headers={"X-Revlo-Client-Id": "client-hosted-3"},
                json={
                    "pr_url": "https://github.com/owner/repo/pull/1",
                    "provider": "gemini",
                    "api_key": "user-gemini-key",
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(pipeline.call_args.kwargs["api_key"], "user-gemini-key")
        fetch.assert_called_once()

    def test_review_rejects_non_github_pr_urls(self):
        bad_urls = [
            "https://evil.example/owner/repo/pull/1",
            "http://github.com/owner/repo/pull/1",
            "https://github.com/owner/repo/issues/1",
            "https://github.com/owner/repo/pull/not-a-number",
        ]
        with patch.object(main, "fetch_pr_data") as fetch:
            for pr_url in bad_urls:
                response = self.client.post(
                    "/review",
                    headers={"X-Revlo-Client-Id": "client-url-check"},
                    json={"pr_url": pr_url, "provider": "gemini", "api_key": "key"},
                )
                self.assertEqual(response.status_code, 400, pr_url)
        fetch.assert_not_called()

    def test_request_size_limit_returns_413(self):
        with patch.dict(
            os.environ,
            {"REVLO_MAX_REQUEST_BYTES": "1024", "FEEDBACK_LOG_PATH": ""},
        ):
            response = self.client.post(
                "/feedback",
                json={
                    "pr_url": "https://github.com/a/b/pull/1",
                    "filename": "app.py",
                    "line": 1,
                    "decision": "accepted",
                    "comment": "x" * 2000,
                },
            )
        self.assertEqual(response.status_code, 413)
        self.assertIn("exceeds", response.json()["detail"])

    def test_feedback_rate_limit_per_client(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "preferences.jsonl"
            payload = {
                "pr_url": "https://github.com/a/b/pull/1",
                "filename": "app.py",
                "line": 1,
                "decision": "accepted",
                "comment": "Good catch",
            }
            with patch.dict(
                os.environ,
                {
                    "FEEDBACK_LOG_PATH": str(path),
                    "REVLO_RATE_LIMIT_FEEDBACK": "1",
                    "REVLO_RATE_LIMIT_WINDOW_SECONDS": "60",
                },
            ):
                headers = {"X-Revlo-Client-Id": "client-rate-limit"}
                first = self.client.post("/feedback", headers=headers, json=payload)
                second = self.client.post("/feedback", headers=headers, json=payload)
                other_client = self.client.post(
                    "/feedback",
                    headers={"X-Revlo-Client-Id": "client-rate-other"},
                    json={**payload, "line": 2, "comment": "Other finding"},
                )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 429)
        self.assertIn("Retry-After", second.headers)
        self.assertEqual(other_client.status_code, 200)

    def test_hosted_rate_limit_applies_per_ip_across_client_ids(self):
        payload = {
            "pr_url": "https://github.com/a/b/pull/1",
            "filename": "app.py",
            "line": 1,
            "decision": "accepted",
            "comment": "Good catch",
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "preferences.jsonl"
            with patch.dict(
                os.environ,
                {
                    "REVLO_HOSTED_MODE": "true",
                    "FEEDBACK_LOG_PATH": str(path),
                    "REVLO_RATE_LIMIT_FEEDBACK": "1",
                    "REVLO_RATE_LIMIT_WINDOW_SECONDS": "60",
                    "REVLO_RATE_LIMIT_IP_MULTIPLIER": "1",
                },
            ):
                first = self.client.post(
                    "/feedback",
                    headers={
                        "X-Revlo-Client-Id": "client-ip-one",
                        "X-Forwarded-For": "203.0.113.9",
                    },
                    json=payload,
                )
                second = self.client.post(
                    "/feedback",
                    headers={
                        "X-Revlo-Client-Id": "client-ip-two",
                        "X-Forwarded-For": "203.0.113.9",
                    },
                    json={**payload, "line": 2, "comment": "Second finding"},
                )
                other_ip = self.client.post(
                    "/feedback",
                    headers={
                        "X-Revlo-Client-Id": "client-ip-three",
                        "X-Forwarded-For": "203.0.113.10",
                    },
                    json={**payload, "line": 3, "comment": "Third finding"},
                )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 429)
        self.assertIn("Retry-After", second.headers)
        self.assertIn("seconds", second.json()["detail"])
        self.assertEqual(other_ip.status_code, 200)

    def test_hosted_ip_rate_limit_allows_multiple_clients_behind_shared_nat(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "preferences.jsonl"
            payload = {
                "pr_url": "https://github.com/a/b/pull/1",
                "filename": "app.py",
                "line": 1,
                "decision": "accepted",
                "comment": "Good catch",
            }
            with patch.dict(
                os.environ,
                {
                    "REVLO_HOSTED_MODE": "true",
                    "FEEDBACK_LOG_PATH": str(path),
                    "REVLO_RATE_LIMIT_FEEDBACK": "1",
                    "REVLO_RATE_LIMIT_WINDOW_SECONDS": "60",
                    "REVLO_RATE_LIMIT_IP_MULTIPLIER": "2",
                },
            ):
                first = self.client.post(
                    "/feedback",
                    headers={
                        "X-Revlo-Client-Id": "shared-nat-one",
                        "X-Forwarded-For": "198.51.100.7",
                    },
                    json=payload,
                )
                second = self.client.post(
                    "/feedback",
                    headers={
                        "X-Revlo-Client-Id": "shared-nat-two",
                        "X-Forwarded-For": "198.51.100.7",
                    },
                    json={**payload, "line": 2, "comment": "Second finding"},
                )
                third = self.client.post(
                    "/feedback",
                    headers={
                        "X-Revlo-Client-Id": "shared-nat-three",
                        "X-Forwarded-For": "198.51.100.7",
                    },
                    json={**payload, "line": 3, "comment": "Third finding"},
                )
                same_client = self.client.post(
                    "/feedback",
                    headers={
                        "X-Revlo-Client-Id": "shared-nat-one",
                        "X-Forwarded-For": "198.51.100.7",
                    },
                    json={**payload, "line": 4, "comment": "Fourth finding"},
                )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(third.status_code, 429)
        self.assertEqual(same_client.status_code, 429)

    def test_failed_review_validation_does_not_consume_rate_limit(self):
        with (
            patch.dict(
                os.environ,
                {
                    "REVLO_HOSTED_MODE": "true",
                    "REVLO_RATE_LIMIT_REVIEWS": "1",
                    "REVLO_RATE_LIMIT_WINDOW_SECONDS": "300",
                    "REVLO_RATE_LIMIT_IP_MULTIPLIER": "1",
                },
            ),
            patch.object(main, "fetch_pr_data", return_value=self._empty_pr_data()),
            patch.object(main, "run_full_review_pipeline", return_value=[]),
        ):
            headers = {
                "X-Revlo-Client-Id": "client-validation-quota",
                "X-Forwarded-For": "198.51.100.20",
            }
            payload = {
                "pr_url": "https://github.com/owner/repo/pull/1",
                "provider": "gemini",
            }
            for _ in range(3):
                missing_key = self.client.post("/review", headers=headers, json=payload)
                self.assertEqual(missing_key.status_code, 400)
            missing_token = self.client.post(
                "/review",
                headers=headers,
                json={**payload, "api_key": "user-key", "post_to_github": True},
            )
            self.assertEqual(missing_token.status_code, 400)
            valid = self.client.post(
                "/review",
                headers=headers,
                json={**payload, "api_key": "user-key"},
            )
            blocked = self.client.post(
                "/review",
                headers=headers,
                json={**payload, "api_key": "user-key"},
            )
        self.assertEqual(valid.status_code, 200)
        self.assertEqual(blocked.status_code, 429)
        self.assertIn("Retry-After", blocked.headers)
        retry_after = blocked.headers["Retry-After"]
        self.assertIn(f"wait {retry_after} seconds", blocked.json()["detail"])

    def test_concurrent_review_limit_returns_429(self):
        with (
            patch.dict(os.environ, {"REVLO_MAX_CONCURRENT_REVIEWS": "1"}),
            main._review_slot(),
            self.assertRaises(main.HTTPException) as caught,
            main._review_slot(),
        ):
            pass
        self.assertEqual(caught.exception.status_code, 429)
        self.assertEqual(caught.exception.headers["Retry-After"], "20")
        self.assertIn("busy", caught.exception.detail)
        self.assertIn("20 seconds", caught.exception.detail)

    def test_hosted_feedback_and_dpo_are_isolated_per_client(self):
        payload = {
            "pr_url": "https://github.com/a/b/pull/1",
            "filename": "app.py",
            "line": 3,
            "decision": "accepted",
            "comment": "Alpha finding",
            "suggested_code": "x = 2",
            "original_code": "x = 1",
            "severity": "high",
            "category": "logic",
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "preferences.jsonl"
            with patch.dict(
                os.environ,
                {"FEEDBACK_LOG_PATH": str(path), "REVLO_HOSTED_MODE": "true"},
            ):
                alpha = {"X-Revlo-Client-Id": "client-alpha-http"}
                beta = {"X-Revlo-Client-Id": "client-beta-http"}
                self.assertEqual(
                    self.client.post("/feedback", headers=alpha, json=payload).status_code,
                    200,
                )
                self.assertEqual(
                    self.client.post(
                        "/feedback",
                        headers=beta,
                        json={
                            **payload,
                            "line": 9,
                            "decision": "rejected",
                            "comment": "Beta finding",
                        },
                    ).status_code,
                    200,
                )

                alpha_stats = self.client.get("/feedback/stats", headers=alpha).json()
                beta_stats = self.client.get("/feedback/stats", headers=beta).json()
                alpha_overview = self.client.get("/feedback", headers=alpha).json()
                alpha_export = self.client.post("/feedback/export-dpo", headers=alpha).json()
                beta_export = self.client.post("/feedback/export-dpo", headers=beta).json()

                deleted = self.client.request(
                    "DELETE",
                    "/feedback",
                    headers=alpha,
                    json={
                        "pr_url": payload["pr_url"],
                        "filename": payload["filename"],
                        "line": payload["line"],
                        "category": payload["category"],
                        "comment": payload["comment"],
                    },
                )
                beta_after = self.client.get("/feedback/stats", headers=beta).json()

            self.assertEqual(alpha_stats["total"], 1)
            self.assertEqual(alpha_stats["accepted"], 1)
            self.assertEqual(beta_stats["total"], 1)
            self.assertEqual(beta_stats["rejected"], 1)
            self.assertEqual(alpha_overview["total_items"], 1)
            self.assertEqual(alpha_overview["items"][0]["comment"], "Alpha finding")
            self.assertEqual(alpha_export["filename"], "revlo-dpo-dataset.jsonl")
            self.assertEqual(alpha_export["exported"], 1)
            self.assertEqual(beta_export["exported"], 1)
            alpha_row = json.loads(alpha_export["content"])
            beta_row = json.loads(beta_export["content"])
            self.assertEqual(alpha_row["chosen"], "x = 2")
            self.assertEqual(beta_row["chosen"], "x = 1")
            self.assertTrue(deleted.json()["removed"])
            self.assertEqual(deleted.json()["remaining"], 0)
            self.assertEqual(beta_after["total"], 1)


if __name__ == "__main__":
    unittest.main()
