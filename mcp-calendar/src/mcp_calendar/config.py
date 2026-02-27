"""Load provider configuration from environment variables and populate the registry.

Providers are opt-in: a provider is only registered if its required credentials
are present in the environment (or .env file). Missing providers are skipped
with an informational log message.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from dotenv import load_dotenv

from mcp_calendar.providers.base import CalendarProvider, ProviderRegistry

logger = logging.getLogger(__name__)


def _load_env() -> None:
    """Load .env from the current working directory or the package's parent directory."""
    # Try cwd/.env first, then the repo root (two levels up from this file)
    candidates = [
        Path.cwd() / ".env",
        Path(__file__).parent.parent.parent.parent / ".env",
    ]
    for candidate in candidates:
        if candidate.exists():
            load_dotenv(candidate)
            logger.debug("Loaded .env from %s", candidate)
            return
    logger.debug("No .env file found; relying on existing environment variables.")


def build_registry() -> ProviderRegistry:
    """Build and return a ProviderRegistry populated from environment variables.

    Only providers whose required env vars are set will be registered.
    """
    _load_env()
    registry = ProviderRegistry()

    # ── Google Calendar ───────────────────────────────────────────────────────
    google_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    google_secret = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
    if google_id and google_secret:
        try:
            from mcp_calendar.providers.google import GoogleCalendarProvider

            token_file = os.getenv("GOOGLE_TOKEN_FILE", "tokens/google_token.json")
            provider = GoogleCalendarProvider(
                client_id=google_id,
                client_secret=google_secret,
                token_file=token_file,
            )
            registry.register(provider)
            logger.info("Registered Google Calendar provider.")
        except Exception as exc:
            logger.warning("Failed to initialise Google Calendar provider: %s", exc)
    else:
        logger.debug(
            "Google Calendar provider skipped (GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET not set)."
        )

    # ── Microsoft Outlook / Microsoft 365 ─────────────────────────────────────
    ms_client_id = os.getenv("MICROSOFT_CLIENT_ID", "").strip()
    if ms_client_id:
        try:
            from mcp_calendar.providers.microsoft import MicrosoftCalendarProvider

            provider = MicrosoftCalendarProvider(
                client_id=ms_client_id,
                tenant_id=os.getenv("MICROSOFT_TENANT_ID", "common"),
                client_secret=os.getenv("MICROSOFT_CLIENT_SECRET") or None,
                token_file=os.getenv("MICROSOFT_TOKEN_FILE", "tokens/microsoft_token.bin"),
            )
            registry.register(provider)
            logger.info("Registered Microsoft Calendar provider.")
        except Exception as exc:
            logger.warning("Failed to initialise Microsoft Calendar provider: %s", exc)
    else:
        logger.debug("Microsoft Calendar provider skipped (MICROSOFT_CLIENT_ID not set).")

    # ── Apple iCloud ──────────────────────────────────────────────────────────
    apple_user = os.getenv("APPLE_CALDAV_USERNAME", "").strip()
    apple_pass = os.getenv("APPLE_CALDAV_PASSWORD", "").strip()
    if apple_user and apple_pass:
        try:
            from mcp_calendar.providers.caldav_provider import CalDAVProvider

            provider = CalDAVProvider(
                url="https://caldav.icloud.com",
                username=apple_user,
                password=apple_pass,
                provider_name="apple",
            )
            registry.register(provider)
            logger.info("Registered Apple iCloud Calendar provider.")
        except Exception as exc:
            logger.warning("Failed to initialise Apple iCloud provider: %s", exc)
    else:
        logger.debug(
            "Apple iCloud provider skipped (APPLE_CALDAV_USERNAME / APPLE_CALDAV_PASSWORD not set)."
        )

    # ── Generic CalDAV ────────────────────────────────────────────────────────
    caldav_url = os.getenv("CALDAV_URL", "").strip()
    caldav_user = os.getenv("CALDAV_USERNAME", "").strip()
    caldav_pass = os.getenv("CALDAV_PASSWORD", "").strip()
    if caldav_url and caldav_user:
        try:
            from mcp_calendar.providers.caldav_provider import CalDAVProvider

            provider = CalDAVProvider(
                url=caldav_url,
                username=caldav_user,
                password=caldav_pass,
                provider_name="caldav",
            )
            registry.register(provider)
            logger.info("Registered generic CalDAV provider (%s).", caldav_url)
        except Exception as exc:
            logger.warning("Failed to initialise generic CalDAV provider: %s", exc)
    else:
        logger.debug(
            "Generic CalDAV provider skipped (CALDAV_URL / CALDAV_USERNAME not set)."
        )

    if not registry.names():
        logger.warning(
            "No calendar providers are configured. "
            "Copy .env.example to .env and fill in credentials for at least one provider."
        )

    return registry
