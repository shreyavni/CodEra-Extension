import unittest
from unittest.mock import patch

import code_indexer

TreeSitterPackError = code_indexer.TreeSitterPackError
requires_tree_sitter = unittest.skipUnless(
    code_indexer.TREE_SITTER_AVAILABLE,
    "tree_sitter_language_pack native library is unavailable on this machine",
)


class CodeIndexerTests(unittest.TestCase):
    def setUp(self):
        code_indexer._get_parser.cache_clear()

    def tearDown(self):
        code_indexer._get_parser.cache_clear()

    @requires_tree_sitter
    def test_python_ast_chunks_include_dependencies_and_imports(self):
        source = (
            "import os\n"
            "\n"
            "def helper(x):\n"
            "    return os.path.join(x, 'a')\n"
            "\n"
            "class Service:\n"
            "    def run(self):\n"
            "        return helper('b')\n"
        )
        chunks = code_indexer.extract_ast_chunks("service.py", source)
        by_symbol = {(c["metadata"]["kind"], c["metadata"]["symbol"]): c for c in chunks}

        self.assertIn(("function", "helper"), by_symbol)
        self.assertIn(("class", "Service"), by_symbol)
        self.assertIn(("import", "import os"), by_symbol)
        helper = by_symbol[("function", "helper")]
        self.assertIn("join", helper["metadata"]["calls"])
        self.assertIn("import os", helper["metadata"]["imports"])
        self.assertEqual(helper["metadata"]["start_line"], 3)
        self.assertIn("Code:", helper["document"])

    def test_parser_load_error_falls_back_instead_of_crashing(self):
        with patch.object(
            code_indexer,
            "get_language",
            side_effect=TreeSitterPackError("DLL load failed"),
        ):
            chunks = code_indexer.extract_index_chunks("app.js", "function f() { return 1; }")

        self.assertTrue(chunks)
        self.assertEqual(chunks[0]["metadata"]["kind"], "fallback")
        self.assertIn("function f()", chunks[0]["document"])

    @requires_tree_sitter
    def test_lambdas_on_same_line_get_unique_chunk_ids(self):
        chunks = code_indexer.extract_ast_chunks(
            "handlers.py",
            "handlers = [lambda v: v + 1, lambda v: v - 1]\n",
        )
        lambdas = [chunk for chunk in chunks if chunk["metadata"]["symbol"] == "lambda"]
        self.assertEqual(len(lambdas), 2)
        self.assertEqual(len({chunk["id"] for chunk in lambdas}), 2)
        self.assertNotEqual(lambdas[0]["document"], lambdas[1]["document"])

    def test_has_syntax_errors_returns_none_when_parser_unavailable(self):
        with patch.object(
            code_indexer,
            "get_language",
            side_effect=TreeSitterPackError("DLL load failed"),
        ):
            self.assertIsNone(code_indexer.has_syntax_errors("app.js", "function f() {}"))

    @requires_tree_sitter
    def test_has_syntax_errors_detects_python_syntax_error(self):
        self.assertFalse(code_indexer.has_syntax_errors("ok.py", "def f():\n    return 1\n"))
        self.assertTrue(code_indexer.has_syntax_errors("bad.py", "def f(:\n"))


if __name__ == "__main__":
    unittest.main()
