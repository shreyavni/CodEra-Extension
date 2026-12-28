import os


def hosted_mode() -> bool:
    """Returns True when the backend is running as the shared hosted BYOK service."""
    return os.getenv("CODERA_HOSTED_MODE", "false").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
