def chunk_code(
    filename: str, content: str, chunk_size: int = 800, overlap: int = 120
) -> list[str]:
  """Splits source text into overlapping chunks tagged with their filename."""
  chunks = []
  step = chunk_size - overlap
  for i in range(0, len(content), step):
    snippet = content[i : i + chunk_size]
    if snippet.strip():
      chunks.append(f"File: {filename}\n{snippet}")
  return chunks
