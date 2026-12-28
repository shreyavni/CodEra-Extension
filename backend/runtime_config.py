import os


def hosted_mode() -> bool:
    """Returns True when the backend is running as the shared hosted BYOK service."""
    return os.getenv("CODERA_HOSTED_MODE", "false").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def lightweight_mode() -> bool:
    """Returns True when heavy local RAG (ONNX + ChromaDB) should be skipped.

    Free container tiers (such as Render's 512 MB free web service) cannot fit
    the embedding model and ChromaDB comfortably, so hosted free-tier deployments
    use the lexical repository-context fallback instead.
    """
    return os.getenv("CODERA_LIGHTWEIGHT_MODE", "false").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
