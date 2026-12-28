import os
import tempfile
import unittest
import unittest.mock
import zipfile
from pathlib import Path
from unittest.mock import Mock

import github_client
from github import GithubException


class GithubClientTests(unittest.TestCase):
    def test_parse_pr_url(self):
        self.assertEqual(
            github_client.parse_pr_url("https://github.com/org/repo/pull/42/files"),
            ("org/repo", 42),
        )
        with self.assertRaises(ValueError):
            github_client.parse_pr_url("https://example.com/not-a-pr")

    def test_extract_archive_repo_files_filters_and_strips_root(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            zip_path = Path(temp_dir) / "repo.zip"
            with zipfile.ZipFile(zip_path, "w") as archive:
                archive.writestr("owner-repo-abc123/src/app.py", "print('ok')\n")
                archive.writestr("owner-repo-abc123/node_modules/pkg/index.js", "bad\n")
                archive.writestr("owner-repo-abc123/README.md", "docs\n")
                archive.writestr("owner-repo-abc123/src/changed.py", "changed\n")
                archive.writestr("owner-repo-abc123/src/big.py", "x" * 50000)
                archive.writestr("owner-repo-abc123/src/util.js", "export const x = 1;\n")

            files = github_client._extract_archive_repo_files(
                zip_path,
                changed_paths={"src/changed.py"},
                max_rag_files=10,
            )

        paths = [f["path"] for f in files]
        self.assertEqual(paths, ["src/app.py", "src/util.js"])
        self.assertEqual(files[0]["content"], "print('ok')\n")

    def test_extract_archive_respects_max_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            zip_path = Path(temp_dir) / "repo.zip"
            with zipfile.ZipFile(zip_path, "w") as archive:
                for index in range(5):
                    archive.writestr(f"root/src/file{index}.py", f"x = {index}\n")
            files = github_client._extract_archive_repo_files(zip_path, set(), max_rag_files=2)
        self.assertEqual(len(files), 2)

    def test_inline_body_only_includes_verified_suggestion(self):
        base = {
            "filename": "app.py",
            "line": 3,
            "severity": "high",
            "category": "logic",
            "confidence": 0.9,
            "comment": "Bug",
            "suggested_code": "fixed()",
        }
        passed = github_client._inline_body({**base, "verification_status": "passed"})
        withheld = github_client._inline_body({**base, "verification_status": "failed"})
        self.assertIn("```suggestion", passed)
        self.assertIn("verified", passed)
        self.assertNotIn("```suggestion", withheld)
        self.assertIn("withheld", withheld)

    def test_inline_body_notes_static_only_verification(self):
        body = github_client._inline_body(
            {
                "filename": "app.py",
                "line": 3,
                "severity": "high",
                "category": "logic",
                "confidence": 0.9,
                "comment": "Bug",
                "suggested_code": "fixed()",
                "verification_status": "passed",
                "verification_mode": "static",
            }
        )
        self.assertIn("verified with static checks", body)

    def test_hosted_archive_limit_is_lower_and_env_overridable(self):
        with unittest.mock.patch.dict(
            os.environ, {"CODERA_HOSTED_MODE": "true"}, clear=True
        ):
            self.assertEqual(
                github_client.max_archive_bytes(),
                github_client.HOSTED_MAX_ARCHIVE_MB * 1024 * 1024,
            )
        with unittest.mock.patch.dict(
            os.environ, {"CODERA_HOSTED_MODE": "false"}, clear=True
        ):
            self.assertEqual(
                github_client.max_archive_bytes(),
                github_client.LOCAL_MAX_ARCHIVE_MB * 1024 * 1024,
            )
        with unittest.mock.patch.dict(
            os.environ,
            {"CODERA_HOSTED_MODE": "true", "CODERA_MAX_ARCHIVE_MB": "7"},
            clear=True,
        ):
            self.assertEqual(github_client.max_archive_bytes(), 7 * 1024 * 1024)

    def test_summary_body_counts_severities(self):
        body = github_client._review_summary_body(
            [
                {"severity": "critical"},
                {"severity": "high"},
                {"severity": "high"},
            ]
        )
        self.assertIn("3 verified issue(s)", body)
        self.assertIn("critical: 1", body)
        self.assertIn("high: 2", body)

    def test_post_review_falls_back_to_summary_and_withholds_failed_fix(self):
        pr = Mock()
        pr.number = 7
        pr.create_review.side_effect = GithubException(422, {"message": "Validation Failed"}, {})
        comments = [
            {
                "filename": "app.py",
                "line": 2,
                "severity": "high",
                "category": "logic",
                "confidence": 0.9,
                "comment": "Off by one",
                "suggested_code": "return a + b",
                "verification_status": "failed",
            }
        ]

        result = github_client.post_pr_review(pr, comments)

        self.assertEqual(result["mode"], "summary_fallback")
        summary = pr.create_issue_comment.call_args.args[0]
        self.assertIn("app.py:2", summary)
        self.assertNotIn("```suggestion", summary)
        self.assertIn("withheld", summary)


if __name__ == "__main__":
    unittest.main()
