import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import vector_store
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings


class FakeEmbeddingFunction(EmbeddingFunction[Documents]):
    def __init__(self):
        pass

    def __call__(self, input: Documents) -> Embeddings:
        return [[float(len(text) % 7) + 1.0, 0.5, 0.25] for text in input]

    @staticmethod
    def name() -> str:
        return "codera_fake_test_embedding"

    def get_config(self) -> dict:
        return {}

    @staticmethod
    def build_from_config(config: dict) -> "FakeEmbeddingFunction":
        return FakeEmbeddingFunction()


class VectorStoreTests(unittest.TestCase):
    def test_prepare_chunks_is_deterministic_and_capped(self):
        repo_files = [
            {"path": "a.py", "content": "def f():\n    return 1\n"},
            {"path": "b.py", "content": "def g():\n    return 2\n"},
        ]
        first = vector_store.prepare_index_chunks("owner/repo", repo_files)
        second = vector_store.prepare_index_chunks("owner/repo", repo_files)
        self.assertEqual([r["id"] for r in first], [r["id"] for r in second])
        self.assertTrue(all(r["metadata"]["content_hash"] for r in first))

        capped = vector_store.prepare_index_chunks(
            "owner/repo",
            repo_files,
            max_total_chars=len(first[0]["document"]),
        )
        self.assertEqual(len(capped), 1)

    def test_prepare_chunks_never_returns_duplicate_ids(self):
        source = "handlers = [lambda v: v + 1, lambda v: v - 1]\n"
        single = vector_store.prepare_index_chunks(
            "owner/repo",
            [{"path": "handlers.py", "content": source}],
        )
        duplicated = vector_store.prepare_index_chunks(
            "owner/repo",
            [
                {"path": "handlers.py", "content": source},
                {"path": "handlers.py", "content": source},
            ],
        )
        self.assertEqual(len({r["id"] for r in single}), len(single))
        self.assertEqual([r["id"] for r in duplicated], [r["id"] for r in single])

    def test_plan_index_updates_only_embeds_changed_chunks(self):
        records = vector_store.prepare_index_chunks(
            "owner/repo",
            [
                {"path": "a.py", "content": "def f():\n    return 1\n"},
                {"path": "b.py", "content": "def g():\n    return 2\n"},
            ],
        )
        existing = {r["id"]: r["metadata"]["content_hash"] for r in records}
        upserts, deletes = vector_store.plan_index_updates(existing, records)
        self.assertEqual(upserts, [])
        self.assertEqual(deletes, [])

        changed = vector_store.prepare_index_chunks(
            "owner/repo",
            [{"path": "a.py", "content": "def f():\n    return 99\n"}],
        )
        upserts, deletes = vector_store.plan_index_updates(existing, changed)
        self.assertEqual(len(upserts), 1)
        self.assertTrue(deletes)

    def test_incremental_index_sync_and_query(self):
        repo_files = [
            {"path": "a.py", "content": "def helper(x):\n    return x + 1\n"},
            {"path": "b.py", "content": "def main():\n    return helper(2)\n"},
        ]
        changed_files = [
            {
                "filename": "a.py",
                "patch": "@@ -1,2 +1,2 @@\n def helper(x):\n-    return x - 1\n+    return x + 2",
            }
        ]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
            fake_ef = FakeEmbeddingFunction()
            with (
                patch.dict(os.environ, {"CHROMA_PERSIST_DIR": temp_dir}),
                patch.object(vector_store, "_embedding_function", return_value=fake_ef),
            ):
                first = vector_store.build_vector_rag_context(
                    "owner/test-repo", repo_files, changed_files, top_k=2
                )
                second = vector_store.build_vector_rag_context(
                    "owner/test-repo", repo_files, changed_files, top_k=2
                )

            self.assertIn("--- FILE:", first)
            self.assertIn("--- FILE:", second)
            persist_dir = Path(temp_dir)
            self.assertTrue((persist_dir / "chroma.sqlite3").exists())


if __name__ == "__main__":
    unittest.main()
