import unittest
from unittest.mock import Mock, patch

import llm_client
from agents import AgentResponse


class ParseResponseTests(unittest.TestCase):
    def test_parses_fenced_json_and_normalizes_fields(self):
        text = """```json
        {"comments": [
          {"filename": "app.py", "line": "12", "severity": "HIGH", "category": "bug",
           "confidence": 92, "comment": "Null dereference", "suggested_code": "x = 1"},
          {"filename": "app.py", "line": 0, "severity": "low", "category": "logic",
           "confidence": 0.5, "comment": "invalid line"},
          {"filename": "app.py", "line": 3, "severity": "low", "category": "logic",
           "confidence": 0.5, "comment": ""}
        ]}
        ```"""
        result = llm_client.parse_comments_response(text, AgentResponse)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["line"], 12)
        self.assertEqual(result[0]["severity"], "high")
        self.assertEqual(result[0]["category"], "logic")
        self.assertAlmostEqual(result[0]["confidence"], 0.92)

    def test_parses_bare_list_and_single_comment_object(self):
        list_result = llm_client.parse_comments_response(
            '[{"filename": "a.py", "line": 1, "comment": "bug"}]',
            AgentResponse,
        )
        self.assertEqual(len(list_result), 1)
        self.assertEqual(list_result[0]["severity"], "medium")

        single_result = llm_client.parse_comments_response(
            '{"filename": "a.py", "line": 2, "comment": "bug"}',
            AgentResponse,
        )
        self.assertEqual(single_result[0]["line"], 2)

    def test_invalid_json_raises_value_error(self):
        with self.assertRaises(ValueError):
            llm_client.parse_comments_response("not json at all", AgentResponse)


class StructuredLLMTests(unittest.TestCase):
    def test_groq_requires_api_key_and_rejects_unknown_provider(self):
        with self.assertRaises(ValueError):
            llm_client.StructuredLLM(provider="groq", api_key=None)
        with self.assertRaises(ValueError):
            llm_client.StructuredLLM(provider="does-not-exist", api_key="k")

    def test_ollama_does_not_require_api_key(self):
        client = llm_client.StructuredLLM(provider="ollama", model="qwen2.5-coder:7b")
        self.assertEqual(client.models, ["qwen2.5-coder:7b"])

    def test_gemini_defaults_use_current_models_with_legacy_override_fallback(self):
        client = llm_client.StructuredLLM(provider="gemini", api_key="test")
        self.assertEqual(client.models, ["gemini-3.5-flash", "gemini-3.5-flash-lite"])

        legacy = llm_client.StructuredLLM(
            provider="gemini",
            api_key="test",
            model="gemini-2.5-flash-lite",
        )
        self.assertEqual(legacy.models[0], "gemini-2.5-flash-lite")
        self.assertEqual(
            legacy.models[1:],
            ["gemini-3.5-flash", "gemini-3.5-flash-lite"],
        )

    @patch("llm_client.httpx.post")
    def test_groq_request_and_response(self, post):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": '{"comments": [{"filename": "a.py", "line": 4, '
                        '"severity": "critical", "category": "security", '
                        '"confidence": 0.9, "comment": "SQL injection"}]}'
                    }
                }
            ]
        }
        post.return_value = response
        client = llm_client.StructuredLLM(provider="groq", api_key="gsk_test", model="llama-test")
        result = client.generate_comments("review this diff", AgentResponse)

        self.assertEqual(result[0]["comment"], "SQL injection")
        args, kwargs = post.call_args
        self.assertTrue(args[0].endswith("/chat/completions"))
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer gsk_test")
        self.assertEqual(kwargs["json"]["model"], "llama-test")
        self.assertEqual(kwargs["json"]["response_format"], {"type": "json_object"})
        self.assertIn("JSON", kwargs["json"]["messages"][1]["content"])

    @patch("llm_client.httpx.post")
    def test_ollama_request_and_response(self, post):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "message": {"content": '{"comments": []}'}
        }
        post.return_value = response
        client = llm_client.StructuredLLM(provider="ollama", model="qwen2.5-coder:7b")
        self.assertEqual(client.generate_comments("review", AgentResponse), [])
        args, kwargs = post.call_args
        self.assertTrue(args[0].endswith("/api/chat"))
        self.assertEqual(kwargs["json"]["format"], "json")

    @patch("llm_client.time.sleep")
    @patch("llm_client.httpx.post")
    def test_transient_error_retries_fallback_model(self, post, sleep):
        ok_response = Mock()
        ok_response.raise_for_status.return_value = None
        ok_response.json.return_value = {"message": {"content": '{"comments": []}'}}
        post.side_effect = [
            RuntimeError("HTTP 429 rate limit"),
            ok_response,
        ]
        client = llm_client.StructuredLLM(provider="ollama", model="m1")
        client.models = ["m1", "m2"]
        self.assertEqual(client.generate_comments("review", AgentResponse), [])
        self.assertEqual(post.call_count, 2)
        sleep.assert_called_once()

    @patch("google.genai.Client")
    def test_gemini_client_sets_explicit_request_timeout(self, client_cls):
        fake_response = Mock()
        fake_response.text = "{}"
        client_cls.return_value.models.generate_content.return_value = fake_response
        client = llm_client.StructuredLLM(
            provider="gemini", api_key="test", model="gemini-test"
        )
        result = client._call_gemini("gemini-test", "prompt", AgentResponse)
        self.assertEqual(result, "{}")
        _, kwargs = client_cls.call_args
        self.assertEqual(kwargs["http_options"].timeout, llm_client.GEMINI_TIMEOUT_MS)

    @patch("llm_client.httpx.post")
    def test_review_deadline_stops_further_model_fallbacks(self, post):
        client = llm_client.StructuredLLM(provider="groq", api_key="test", model="m1")
        client.models = ["m1", "m2"]
        client.deadline = 0.0
        with self.assertRaises(llm_client.LLMError) as caught:
            client.generate_comments("review", AgentResponse)
        self.assertIn("time limit", str(caught.exception))
        post.assert_not_called()

    @patch("llm_client.httpx.post")
    def test_auth_error_is_not_retried(self, post):
        post.side_effect = RuntimeError("401 invalid api key")
        client = llm_client.StructuredLLM(provider="groq", api_key="bad", model="m1")
        with self.assertRaises(llm_client.LLMError):
            client.generate_comments("review", AgentResponse)
        self.assertEqual(post.call_count, 1)

    @patch("llm_client.httpx.post")
    def test_auth_error_redacts_api_key_from_exception_and_logs(self, post):
        post.side_effect = RuntimeError("401 invalid api key secret-gsk-test-123")
        client = llm_client.StructuredLLM(
            provider="groq", api_key="secret-gsk-test-123", model="m1"
        )
        with (
            self.assertLogs("revlo.llm", level="WARNING") as logs,
            self.assertRaises(llm_client.LLMError) as caught,
        ):
            client.generate_comments("review", AgentResponse)
        self.assertNotIn("secret-gsk-test-123", str(caught.exception))
        self.assertIn("[redacted]", str(caught.exception))
        self.assertFalse(any("secret-gsk-test-123" in line for line in logs.output))


if __name__ == "__main__":
    unittest.main()
