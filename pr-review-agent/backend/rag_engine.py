import re


def chunk_code(
    filename: str, content: str, chunk_size: int = 800, overlap: int = 120
) -> list[str]:
  chunks = []
  step = chunk_size - overlap
  for i in range(0, len(content), step):
    snippet = content[i : i + chunk_size]
    if snippet.strip():
      chunks.append(f"File: {filename}\n{snippet}")
  return chunks


def _tokenize(text: str) -> set[str]:
  return set(re.findall(r"[a-zA-Z_][a-zA-Z0-9_]{2,}", text.lower()))


def retrieve_repo_context(
    repo_docs: list[dict], diff_queries: list[str], top_k: int = 4
) -> str:
  """Lightweight keyword-overlap retriever (no ChromaDB/PyTorch needed)."""
  if not repo_docs or not diff_queries:
    return "No additional repository context available."

  query_tokens = _tokenize(" ".join(diff_queries))
  scored_chunks = []

  for doc in repo_docs:
    for chunk in chunk_code(doc["filename"], doc["content"]):
      score = len(query_tokens & _tokenize(chunk))
      if score > 0:
        scored_chunks.append((score, chunk))

  scored_chunks.sort(key=lambda x: x[0], reverse=True)
  top_chunks = [chunk for _, chunk in scored_chunks[:top_k]]

  return (
      "\n\n---\n\n".join(top_chunks)
      if top_chunks
      else "No relevant context found."
  )
