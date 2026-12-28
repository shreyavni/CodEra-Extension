import unittest
from unittest.mock import patch

import agents


class Step2PipelineTests(unittest.TestCase):
    def test_graph_runs_hunter_verifier_and_patch_in_order(self):
        hunter_result = [{"filename": "app.py", "line": 10}]
        verifier_result = [{**hunter_result[0], "confidence": 0.9}]
        patch_result = [{**verifier_result[0], "suggested_code": "fixed"}]

        with (
            patch.object(
                agents,
                "run_hunter_agent",
                return_value=hunter_result,
            ) as hunter,
            patch.object(
                agents,
                "run_context_verifier",
                return_value=verifier_result,
            ) as verifier,
            patch.object(
                agents,
                "run_patch_agent",
                return_value=patch_result,
            ) as patch_generator,
        ):
            client = object()
            state = {
                "client": client,
                "diff_text": "PR diff",
                "rag_context": "Repository context",
                "valid_lines_by_file": {"app.py": {10}},
                "include_style_tips": False,
                "candidate_comments": [],
                "verified_comments": [],
                "patched_comments": [],
            }

            result = agents.build_review_graph().invoke(state)

        hunter.assert_called_once_with(
            client,
            "PR diff",
            "Repository context",
            include_style_tips=False,
        )
        verifier.assert_called_once_with(
            client,
            "PR diff",
            hunter_result,
            "Repository context",
            {"app.py": {10}},
        )
        patch_generator.assert_called_once_with(
            client,
            "PR diff",
            verifier_result,
        )
        self.assertEqual(result["patched_comments"], patch_result)

    @patch.object(agents, "_call_gemini_structured")
    def test_context_verifier_filters_low_confidence(self, call_structured):
        call_structured.return_value = [
            {
                "filename": "app.py",
                "line": 10,
                "category": "logic",
                "confidence": 0.9,
                "suggested_code": "",
            },
            {
                "filename": "app.py",
                "line": 11,
                "category": "logic",
                "confidence": 0.4,
                "suggested_code": "",
            },
        ]

        result = agents.run_context_verifier(
            object(),
            "PR diff",
            [{"filename": "app.py", "line": 10}],
            "Repository context",
            {"app.py": {10}},
        )

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["line"], 10)

    @patch.object(agents, "run_patch_agent")
    @patch.object(agents, "verify_suggested_comments")
    def test_failed_patch_is_retried_once(
        self,
        verify_suggested_comments,
        run_patch_agent,
    ):
        verify_suggested_comments.side_effect = [
            [
                {
                    "filename": "app.py",
                    "line": 10,
                    "category": "logic",
                    "verification_status": "failed",
                    "verification_error": "SyntaxError",
                }
            ],
            [
                {
                    "filename": "app.py",
                    "line": 10,
                    "category": "logic",
                    "verification_status": "passed",
                    "verification_error": "",
                }
            ],
        ]
        run_patch_agent.return_value = [
            {
                "filename": "app.py",
                "line": 10,
                "category": "logic",
                "suggested_code": "fixed",
            }
        ]

        result = agents._verify_and_retry_patches(
            object(),
            "PR diff",
            [{"filename": "app.py", "line": 10, "category": "logic"}],
            [{"filename": "app.py", "content": "bad code"}],
            [],
            max_retries=2,
        )

        self.assertEqual(result[0]["verification_status"], "passed")
        run_patch_agent.assert_called_once()
        self.assertIn(
            "verification_feedback",
            run_patch_agent.call_args.kwargs,
        )

    @patch.object(agents, "_call_gemini_structured")
    def test_patch_agent_keeps_only_valid_diff_hunks(self, call_structured):
        call_structured.return_value = [
            {
                "filename": "app.py",
                "line": 10,
                "suggested_code": "fixed",
                "patch": "@@ -10 +10 @@\n-old\n+fixed",
            },
            {
                "filename": "app.py",
                "line": 11,
                "suggested_code": "other",
                "patch": "not a unified diff",
            },
        ]

        result = agents.run_patch_agent(
            object(),
            "PR diff",
            [{"filename": "app.py", "line": 10}],
        )

        self.assertEqual(result[0]["patch"], "@@ -10 +10 @@\n-old\n+fixed")
        self.assertEqual(result[1]["patch"], "")

    def test_diff_line_markers_ignore_no_newline_marker(self):
        patch = "@@ -1 +1 @@\n-old\n+new\n\\ No newline at end of file"
        self.assertEqual(agents.extract_valid_diff_lines(patch), {1})
        annotated = agents.annotate_patch_with_line_numbers(patch)
        self.assertIn("[R1] +new", annotated)
        self.assertNotIn("[R2]", annotated)
        self.assertIn("\\ No newline at end of file", annotated)

    @patch.object(agents, "_call_gemini_structured")
    def test_context_verifier_drops_files_outside_diff(self, call_structured):
        call_structured.return_value = [
            {
                "filename": "other.py",
                "line": 1,
                "category": "logic",
                "confidence": 0.95,
                "comment": "not in diff",
            },
            {
                "filename": "app.py",
                "line": 10,
                "category": "logic",
                "confidence": 0.95,
                "comment": "valid",
            },
        ]
        result = agents.run_context_verifier(
            object(),
            "PR diff",
            [{"filename": "other.py", "line": 1}],
            "context",
            {"app.py": {10}},
        )
        self.assertEqual([(c["filename"], c["line"]) for c in result], [("app.py", 10)])

    def test_merge_patch_results_keeps_comments_omitted_by_patch_agent(self):
        verified = [
            {"filename": "app.py", "line": 1, "category": "logic", "comment": "keep me"},
            {"filename": "app.py", "line": 2, "category": "security", "suggested_code": "fix()"},
        ]
        patched = [
            {"filename": "app.py", "line": 2, "category": "security", "suggested_code": "fix()"},
        ]
        merged = agents._merge_patch_results(verified, patched)
        self.assertEqual(len(merged), 2)
        self.assertEqual(merged[0]["comment"], "keep me")
        self.assertEqual(merged[1]["suggested_code"], "fix()")

    def test_full_pipeline_forwards_provider_and_keeps_omitted_comment(self):
        client = object()
        hunter_result = [
            {
                "filename": "app.py",
                "line": 2,
                "severity": "medium",
                "category": "logic",
                "confidence": 0.9,
                "comment": "Possible bug",
            }
        ]
        verified_result = [
            {
                "filename": "app.py",
                "line": 2,
                "severity": "medium",
                "category": "logic",
                "confidence": 0.9,
                "comment": "Possible bug",
            }
        ]
        changed_files = [
            {
                "filename": "app.py",
                "status": "modified",
                "patch": "@@ -1,2 +1,2 @@\n def f():\n-    x = 0\n+    x = 1",
                "content": "def f():\n    x = 1\n",
            }
        ]

        def fake_verify(comments, _changed, _repo):
            return [
                {
                    **comment,
                    "verification_status": "not_required",
                    "verification_error": "",
                }
                for comment in comments
            ]

        with (
            patch.object(agents, "build_llm_client", return_value=client) as builder,
            patch.object(agents, "build_rag_context", return_value="ctx"),
            patch.object(agents, "collect_static_hints", return_value=""),
            patch.object(agents, "run_hunter_agent", return_value=hunter_result),
            patch.object(agents, "run_context_verifier", return_value=verified_result),
            patch.object(agents, "run_patch_agent", return_value=[]),
            patch.object(agents, "verify_suggested_comments", side_effect=fake_verify),
        ):
            result = agents.run_full_review_pipeline(
                changed_files=changed_files,
                repo_files=[],
                gemini_api_key="",
                repo_name="unknown",
                provider="groq",
                api_key="gsk_test",
                model="llama-test",
            )

        builder.assert_called_once_with(
            provider="groq",
            api_key="gsk_test",
            model="llama-test",
        )
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["original_code"], "    x = 1")

    def test_lightweight_mode_uses_lexical_rag_for_named_repo(self):
        with (
            patch.object(agents, "lightweight_mode", return_value=True),
            patch.object(agents, "build_rag_context", return_value="lexical context") as lexical,
            patch.object(agents, "build_vector_rag_context") as vector,
        ):
            context = agents._resolve_rag_context("owner/repo", [{"path": "a.py"}], [], object())
        self.assertEqual(context, "lexical context")
        lexical.assert_called_once()
        vector.assert_not_called()

    def test_default_mode_uses_vector_rag_for_named_repo(self):
        with (
            patch.object(agents, "lightweight_mode", return_value=False),
            patch.object(agents, "build_rag_context") as lexical,
            patch.object(agents, "build_vector_rag_context", return_value="vector context") as vector,
        ):
            context = agents._resolve_rag_context("owner/repo", [{"path": "a.py"}], [], object())
        self.assertEqual(context, "vector context")
        lexical.assert_not_called()
        vector.assert_called_once()

    def test_summarize_comments(self):
        summary = agents.summarize_comments(
            [
                {
                    "severity": "critical",
                    "category": "security",
                    "verification_status": "passed",
                },
                {"severity": "low", "category": "quality", "verification_status": "not_required"},
            ]
        )
        self.assertEqual(summary["total"], 2)
        self.assertEqual(summary["by_severity"]["critical"], 1)
        self.assertEqual(summary["by_category"]["quality"], 1)
        self.assertEqual(summary["verified_fixes"], 1)
        self.assertEqual(summary["highest_severity"], "critical")


if __name__ == "__main__":
    unittest.main()
