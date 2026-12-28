from functools import cached_property
from typing import Any

import numpy as np
import onnxruntime
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings, Space
from chromadb.utils.embedding_functions import register_embedding_function
from huggingface_hub import hf_hub_download
from tokenizers import Tokenizer


@register_embedding_function
class JinaCodeEmbeddingFunction(EmbeddingFunction[Documents]):
    MODEL_ID = "jinaai/jina-embeddings-v2-base-code"
    MODEL_REVISION = "516f4baf13dec4ddddda8631e019b5737c8bc250"
    MODEL_FILENAME = "onnx/model_quantized.onnx"
    TOKENIZER_FILENAME = "tokenizer.json"
    MAX_TOKENS = 8192

    def __init__(self, preferred_providers: list[str] | None = None) -> None:
        self._preferred_providers = preferred_providers or ["CPUExecutionProvider"]

    @cached_property
    def tokenizer(self) -> Tokenizer:
        tokenizer_path = hf_hub_download(
            repo_id=self.MODEL_ID,
            filename=self.TOKENIZER_FILENAME,
            revision=self.MODEL_REVISION,
        )
        tokenizer = Tokenizer.from_file(tokenizer_path)
        tokenizer.enable_truncation(max_length=self.MAX_TOKENS)
        return tokenizer

    @cached_property
    def model(self) -> Any:
        model_path = hf_hub_download(
            repo_id=self.MODEL_ID,
            filename=self.MODEL_FILENAME,
            revision=self.MODEL_REVISION,
        )
        session_options = onnxruntime.SessionOptions()
        session_options.graph_optimization_level = (
            onnxruntime.GraphOptimizationLevel.ORT_ENABLE_ALL
        )
        session_options.log_severity_level = 3
        return onnxruntime.InferenceSession(
            model_path,
            sess_options=session_options,
            providers=self._preferred_providers,
        )

    # Mini-batches keep RAM usage low on 8GB laptops: padding is per mini-batch and
    # texts are sorted by length inside each batch to minimise wasted padding tokens.
    MINI_BATCH_SIZE = 8

    def _embed_batch(self, encoded: list[Any], pad_id: int) -> np.ndarray:
        batch_length = max(len(item.ids) for item in encoded)
        input_ids = np.full(
            (len(encoded), batch_length),
            pad_id,
            dtype=np.int64,
        )
        attention_mask = np.zeros(
            (len(encoded), batch_length),
            dtype=np.int64,
        )
        for row, item in enumerate(encoded):
            length = len(item.ids)
            input_ids[row, :length] = item.ids
            attention_mask[row, :length] = item.attention_mask

        output = self.model.run(
            None,
            {
                "input_ids": input_ids,
                "attention_mask": attention_mask,
            },
        )[0]

        mask = np.expand_dims(attention_mask, axis=-1)
        pooled = np.sum(output * mask, axis=1) / np.clip(
            mask.sum(axis=1),
            a_min=1e-9,
            a_max=None,
        )
        return pooled / np.clip(
            np.linalg.norm(pooled, axis=1, keepdims=True),
            a_min=1e-12,
            a_max=None,
        )

    def __call__(self, input: Documents) -> Embeddings:
        if not input:
            return []

        encoded = [self.tokenizer.encode(text) for text in input]
        pad_id = self.tokenizer.token_to_id("<pad>")
        if pad_id is None:
            raise ValueError("Jina tokenizer does not define a <pad> token.")

        vectors: list[np.ndarray] = [np.empty(0, dtype=np.float32)] * len(encoded)
        order = sorted(range(len(encoded)), key=lambda idx: len(encoded[idx].ids))
        for start in range(0, len(order), self.MINI_BATCH_SIZE):
            batch_indices = order[start : start + self.MINI_BATCH_SIZE]
            batch = [encoded[idx] for idx in batch_indices]
            normalized = self._embed_batch(batch, pad_id)
            for row, original_idx in enumerate(batch_indices):
                vectors[original_idx] = np.asarray(normalized[row], dtype=np.float32)
        return vectors

    @staticmethod
    def name() -> str:
        return "jina_code_embedding"

    def default_space(self) -> Space:
        return "cosine"

    def supported_spaces(self) -> list[Space]:
        return ["cosine", "l2", "ip"]

    def max_tokens(self) -> int:
        return self.MAX_TOKENS

    @staticmethod
    def build_from_config(config: dict[str, Any]) -> "JinaCodeEmbeddingFunction":
        return JinaCodeEmbeddingFunction(
            preferred_providers=config.get("preferred_providers"),
        )

    def get_config(self) -> dict[str, Any]:
        return {"preferred_providers": self._preferred_providers}

    def validate_config_update(
        self,
        old_config: dict[str, Any],
        new_config: dict[str, Any],
    ) -> None:
        pass

    @staticmethod
    def validate_config(config: dict[str, Any]) -> None:
        preferred_providers = config.get("preferred_providers")
        if preferred_providers is not None and not isinstance(
            preferred_providers,
            list,
        ):
            raise ValueError("preferred_providers must be a list.")
