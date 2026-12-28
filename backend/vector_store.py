import hashlib
import logging
import os
import uuid
from functools import lru_cache
from pathlib import Path

import chromadb
from code_indexer import extract_index_chunks
from jina_embedding import JinaCodeEmbeddingFunction

logger = logging.getLogger("codera.vector_store")

# Guardrails for low-RAM laptops / free API budgets.
MAX_DOCUMENT_CHARS = 8000
MAX_TOTAL_CHARS = int(os.getenv("CODERA_MAX_INDEX_CHARS", "1500000"))
UPSERT_BATCH_SIZE = 32


def _collection_name(repo_name: str) -> str:
    digest = hashlib.sha256(repo_name.encode("utf-8")).hexdigest()[:32]
    return f"codera_{digest}"


@lru_cache(maxsize=1)
def _embedding_function():
    return JinaCodeEmbeddingFunction()


def _content_hash(document: str) -> str:
    return hashlib.sha256(document.encode("utf-8")).hexdigest()


def prepare_index_chunks(
    repo_name: str,
    repo_files: list[dict],
    max_total_chars: int = MAX_TOTAL_CHARS,
) -> list[dict]:
    """Builds deterministic Chroma records with content hashes for incremental indexing."""
    records = []
    seen_ids: set[str] = set()
    total_chars = 0
    for doc in repo_files:
        path = doc.get("path") or doc.get("filename", "")
        content = doc.get("content", "")
        if not path or not content:
            continue
        for chunk in extract_index_chunks(path, content):
            record_id = str(
                uuid.uuid5(
                    uuid.NAMESPACE_URL,
                    f"{repo_name}:{chunk['id']}",
                )
            )
            if record_id in seen_ids:
                # Duplicate files or identical chunk coordinates must never reach Chroma's
                # upsert, which rejects repeated IDs in a single batch.
                logger.debug("Skipping duplicate chunk id %s for %s", record_id, path)
                continue
            document = chunk["document"][:MAX_DOCUMENT_CHARS]
            if total_chars + len(document) > max_total_chars:
                logger.warning(
                    "Stopping repo indexing at %d chars (CODERA_MAX_INDEX_CHARS=%d)",
                    total_chars,
                    max_total_chars,
                )
                return records
            seen_ids.add(record_id)
            total_chars += len(document)
            metadata = dict(chunk["metadata"])
            metadata["content_hash"] = _content_hash(document)
            records.append(
                {
                    "id": record_id,
                    "document": document,
                    "metadata": metadata,
                }
            )
    return records


def plan_index_updates(
    existing_hashes: dict[str, str],
    records: list[dict],
) -> tuple[list[dict], list[str]]:
    """Returns (records_to_upsert, ids_to_delete) so unchanged files are not re-embedded."""
    new_ids = {record["id"] for record in records}
    to_upsert = [
        record
        for record in records
        if existing_hashes.get(record["id"]) != record["metadata"]["content_hash"]
    ]
    to_delete = [record_id for record_id in existing_hashes if record_id not in new_ids]
    return to_upsert, to_delete


def _sync_collection(collection, records: list[dict]) -> None:
    existing = collection.get(include=["metadatas"])
    existing_hashes = {
        record_id: (metadata or {}).get("content_hash", "")
        for record_id, metadata in zip(
            existing.get("ids", []),
            existing.get("metadatas", []) or [], strict=False,
        )
    }

    to_upsert, to_delete = plan_index_updates(existing_hashes, records)
    for start in range(0, len(to_delete), 100):
        collection.delete(ids=to_delete[start : start + 100])
    for start in range(0, len(to_upsert), UPSERT_BATCH_SIZE):
        batch = to_upsert[start : start + UPSERT_BATCH_SIZE]
        collection.upsert(
            ids=[record["id"] for record in batch],
            documents=[record["document"] for record in batch],
            metadatas=[record["metadata"] for record in batch],
        )
    logger.info(
        "Chroma sync: %d total chunks, %d embedded, %d removed, %d reused",
        len(records),
        len(to_upsert),
        len(to_delete),
        len(records) - len(to_upsert),
    )


def build_vector_rag_context(
    repo_name: str,
    repo_files: list[dict],
    changed_files: list[dict],
    genai_client=None,  # kept for backwards compatibility; embeddings are local now
    top_k: int = 8,
    max_chars: int = 12000,
) -> str:
    """Indexes AST chunks in persistent ChromaDB incrementally and retrieves project context."""
    del genai_client
    if not repo_files:
        return "No additional repository context available."

    persist_dir = Path(
        os.getenv("CHROMA_PERSIST_DIR", str(Path(__file__).resolve().parent / "chroma"))
    )
    persist_dir.mkdir(parents=True, exist_ok=True)

    records = prepare_index_chunks(repo_name, repo_files)
    if not records:
        return "No additional repository context available."

    client = chromadb.PersistentClient(path=str(persist_dir))
    collection = client.get_or_create_collection(
        name=_collection_name(repo_name),
        embedding_function=_embedding_function(),
    )
    _sync_collection(collection, records)

    query = " ".join(f.get("patch", "") for f in changed_files)
    if not query.strip():
        return "No additional repository context available."
    results = collection.query(
        query_texts=[query],
        n_results=min(top_k, len(records)),
        include=["documents", "metadatas"],
    )

    chunks = []
    total_len = 0
    result_documents = results.get("documents", [[]])[0]
    result_metadatas = results.get("metadatas", [[]])[0]
    for text, metadata in zip(result_documents, result_metadatas, strict=False):
        path = metadata.get("path", "unknown")
        kind = metadata.get("kind", "chunk")
        symbol = metadata.get("symbol", "")
        label = f"{kind} {symbol}".strip()
        snippet = f"--- FILE: {path} ({label}) ---\n{text}\n"
        if total_len + len(snippet) > max_chars:
            break
        chunks.append(snippet)
        total_len += len(snippet)

    logger.info(
        "Indexed %d chunks from %d files for %s",
        len(records),
        len(repo_files),
        repo_name,
    )
    return "\n".join(chunks) if chunks else "No relevant context found."
