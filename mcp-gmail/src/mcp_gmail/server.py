"""MCP Gmail Server — read-only. Exposes: gmail_list_labels, gmail_list_messages, gmail_get_message."""

from __future__ import annotations

import logging
from typing import Annotated, Optional

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from mcp_gmail.config import get_gmail_client

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)

_client = get_gmail_client()

mcp = FastMCP(
    "mcp-gmail",
    instructions=(
        "MCP Gmail Server — read-only access to Gmail. "
        "Tools: gmail_list_labels, gmail_list_messages, gmail_get_message. "
        "Configured: " + ("yes" if _client else "no (set GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GMAIL_TOKEN_FILE in .env)")
    ),
)


def _require_client():
    if _client is None:
        raise ValueError(
            "Gmail is not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env, "
            "and optionally GMAIL_TOKEN_FILE (default: tokens/gmail_token.json)."
        )
    return _client


# ── Tools ────────────────────────────────────────────────────────────────────


@mcp.tool()
def gmail_list_labels() -> list[dict]:
    """List all Gmail labels (folders/categories) for the authenticated account.

    Returns a list of label objects with id, name, type, message counts, etc.
    Common system labels: INBOX, SENT, DRAFT, TRASH, SPAM, UNREAD, STARRED.
    """
    provider = _require_client()
    return [l.model_dump() for l in provider.list_labels()]


@mcp.tool()
def gmail_list_messages(
    label_ids: Annotated[
        Optional[list[str]],
        Field(
            description=(
                "Filter by label IDs, e.g. ['INBOX'], ['SENT']. "
                "Use gmail_list_labels to get IDs. Omit to list from all mail."
            )
        ),
    ] = None,
    query: Annotated[
        Optional[str],
        Field(
            description=(
                "Gmail search query, e.g. 'from:user@example.com', 'is:unread', 'newer_than:7d'. "
                "See https://support.google.com/mail/answer/7190"
            )
        ),
    ] = None,
    max_results: Annotated[
        int,
        Field(description="Maximum number of messages to return (default 50, max 500)", ge=1, le=500),
    ] = 50,
    page_token: Annotated[
        Optional[str],
        Field(description="Page token from a previous list call for pagination"),
    ] = None,
) -> dict:
    """List Gmail message IDs and thread IDs, optionally filtered by labels or search query.

    Returns a dict with 'messages' (list of {id, thread_id}) and optional 'next_page_token'
    for pagination. Use gmail_get_message with an id to fetch full message content.
    """
    provider = _require_client()
    refs, next_token = provider.list_messages(
        label_ids=label_ids,
        query=query,
        max_results=max_results,
        page_token=page_token,
    )
    return {
        "messages": [r.model_dump() for r in refs],
        "count": len(refs),
        "next_page_token": next_token,
    }


@mcp.tool()
def gmail_get_message(
    message_id: Annotated[str, Field(description="Gmail message ID from gmail_list_messages")],
) -> dict:
    """Fetch a single Gmail message by ID with full headers and body (plain and HTML).

    Returns subject, from, to, cc, date, snippet, body_plain, body_html, label_ids, etc.
    """
    provider = _require_client()
    msg = provider.get_message(message_id)
    return msg.model_dump()


# ── Entry point ────────────────────────────────────────────────────────────────


def main() -> None:
    """Run the MCP server over stdio (for Cursor / Claude Desktop)."""
    mcp.run()


if __name__ == "__main__":
    main()
