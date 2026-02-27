"""Pydantic models for Gmail read-only data."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class GmailLabel(BaseModel):
    """A Gmail label (folder/category)."""

    id: str = Field(description="Label ID, e.g. INBOX, SENT, or custom ID")
    name: str = Field(description="Human-readable label name")
    type: str = Field(
        default="user",
        description="Label type: system, user, or (internal)",
    )
    message_list_visibility: Optional[str] = Field(
        default=None,
        description="Visibility of messages with this label in the list view",
    )
    message_count_total: Optional[int] = Field(default=None, description="Total messages with this label")
    message_count_unread: Optional[int] = Field(default=None, description="Unread message count")


class GmailMessageRef(BaseModel):
    """Lightweight reference to a message (from list)."""

    id: str = Field(description="Gmail message ID")
    thread_id: str = Field(description="Gmail thread ID")
    label_ids: list[str] = Field(default_factory=list, description="Label IDs for this message")
    snippet: Optional[str] = Field(default=None, description="Short preview snippet")
    internal_date: Optional[datetime] = Field(default=None, description="Internal timestamp (when received)")


class GmailMessage(BaseModel):
    """Full Gmail message with headers and body."""

    id: str = Field(description="Gmail message ID")
    thread_id: str = Field(description="Gmail thread ID")
    label_ids: list[str] = Field(default_factory=list, description="Label IDs")
    snippet: Optional[str] = Field(default=None, description="Short preview snippet")
    internal_date: Optional[datetime] = Field(default=None, description="When the message was received (internal)")
    subject: Optional[str] = Field(default=None, description="From Subject header")
    from_address: Optional[str] = Field(default=None, description="From address (value)")
    to_addresses: list[str] = Field(default_factory=list, description="To recipients")
    cc_addresses: list[str] = Field(default_factory=list, description="CC recipients")
    date_header: Optional[str] = Field(default=None, description="Raw Date header string")
    body_plain: Optional[str] = Field(default=None, description="Plain-text body")
    body_html: Optional[str] = Field(default=None, description="HTML body if present")
