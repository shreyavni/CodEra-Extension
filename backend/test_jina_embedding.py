import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from jina_embedding import JinaCodeEmbeddingFunction


class JinaCodeEmbeddingTests(unittest.TestCase):
    def test_mean_pooling_produces_normalized_embeddings(self):
        embedding = JinaCodeEmbeddingFunction()
        embedding.__dict__["tokenizer"] = SimpleNamespace(
            token_to_id=lambda _: 1,
            encode=lambda text: SimpleNamespace(
                ids=[0, 10, 11],
                attention_mask=[1, 1, 1],
            ),
        )
        embedding.__dict__["model"] = Mock()
        embedding.model.run.return_value = [
            [
                [[1.0, 0.0], [0.0, 2.0], [0.0, 0.0]],
            ]
        ]

        result = embedding(["def example():"])

        self.assertEqual(result[0].shape, (2,))
        self.assertAlmostEqual(float(result[0][0]), 0.4472136)
        self.assertAlmostEqual(float(result[0][1]), 0.8944272)


if __name__ == "__main__":
    unittest.main()
