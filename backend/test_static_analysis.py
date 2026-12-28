import json
import subprocess
import unittest
from unittest.mock import patch

import static_analysis


class StaticAnalysisTests(unittest.TestCase):
    def test_scan_patch_detects_secrets_only_on_added_lines(self):
        patch = (
            "@@ -1,3 +1,4 @@\n"
            " import os\n"
            "-AWS_KEY = \"AKIAIOSFODNN7EXAMPLE\"\n"
            "+STRIPE_SECRET_KEY = \"sk_live_1234567890abcdefghij\"\n"
            "+print('hello')\n"
            "\\ No newline at end of file\n"
        )
        hints = static_analysis.scan_patch_for_secrets("config.py", patch)
        self.assertTrue(any("config.py:R2" in hint for hint in hints))
        self.assertTrue(any("hardcoded credential" in hint for hint in hints))
        self.assertFalse(any("R3" in hint for hint in hints))

    @patch("static_analysis.subprocess.run")
    def test_ruff_hints_filter_to_diff_lines(self, run):
        run.return_value = subprocess.CompletedProcess(
            args=[],
            returncode=1,
            stdout=json.dumps(
                [
                    {
                        "code": "S105",
                        "message": "Possible hardcoded password",
                        "location": {"row": 2, "column": 1},
                    },
                    {
                        "code": "F401",
                        "message": "Unused import",
                        "location": {"row": 10, "column": 1},
                    },
                ]
            ),
            stderr="",
        )
        changed_files = [
            {
                "filename": "app.py",
                "content": "import os\nsecret = 'x'\nprint(os)\n",
                "patch": "@@ -1,2 +1,3 @@\n import os\n+secret = 'x'\n print(os)\n",
            }
        ]
        hints = static_analysis.collect_static_hints(
            changed_files,
            {"app.py": {1, 2, 3}},
        )
        self.assertIn("app.py:R2 [S105]", hints)
        self.assertNotIn("app.py:R10", hints)

    @patch("static_analysis.subprocess.run", side_effect=OSError("ruff missing"))
    def test_missing_ruff_is_ignored(self, _run):
        hints = static_analysis._ruff_hints("app.py", "x = 1\n", {1})
        self.assertEqual(hints, [])


if __name__ == "__main__":
    unittest.main()
