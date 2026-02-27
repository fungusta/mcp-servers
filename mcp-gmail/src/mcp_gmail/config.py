"""Load Gmail configuration from environment and build the Gmail client."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from dotenv import load_dotenv

logger = logging.getLogger(__name__)


def _load_env() -> None:
    """Load .env from the current working directory or the package's parent directory."""
    candidates = [
        Path.cwd() / ".env",
        Path(__file__).parent.parent.parent / ".env",
    ]
    for candidate in candidates:
        if candidate.exists():
            load_dotenv(candidate)
            logger.debug("Loaded .env from %s", candidate)
            return
    logger.debug("No .env file found; relying on existing environment variables.")


def get_gmail_client():
    """Build and return the Gmail API client, or None if credentials are missing.

    Uses GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, and GMAIL_TOKEN_FILE.
    Gmail uses a separate token file so the token is scoped only to gmail.readonly.
    """
    _load_env()
    client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
    token_file = os.getenv("GMAIL_TOKEN_FILE", "tokens/gmail_token.json")

    if not client_id or not client_secret:
        logger.warning(
            "Gmail provider skipped: GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET must be set in .env"
        )
        return None

    try:
        from mcp_gmail.providers.gmail import GmailProvider

        provider = GmailProvider(
            client_id=client_id,
            client_secret=client_secret,
            token_file=token_file,
        )
        return provider
    except Exception as exc:
        logger.warning("Failed to initialise Gmail provider: %s", exc)
        return None
