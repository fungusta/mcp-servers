"""Abstract base class and registry for calendar providers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Optional

from mcp_calendar.models import Calendar, CalendarEvent, FreeBusyResult


class CalendarProvider(ABC):
    """Abstract interface that every calendar backend must implement."""

    # Subclasses set this to their short name, e.g. "google", "microsoft"
    provider_name: str = ""

    # ── Read operations ──────────────────────────────────────────────────────

    @abstractmethod
    def list_calendars(self) -> list[Calendar]:
        """Return all calendars visible to the authenticated user."""

    @abstractmethod
    def list_events(
        self,
        calendar_id: str,
        start: datetime,
        end: datetime,
        query: Optional[str] = None,
        max_results: int = 50,
    ) -> list[CalendarEvent]:
        """Return events in *calendar_id* between *start* and *end*.

        Args:
            calendar_id: Provider-specific calendar identifier.
            start: Inclusive lower bound (UTC-aware).
            end: Exclusive upper bound (UTC-aware).
            query: Optional free-text search string.
            max_results: Maximum number of events to return.
        """

    @abstractmethod
    def check_free_busy(
        self,
        start: datetime,
        end: datetime,
        calendar_ids: Optional[list[str]] = None,
    ) -> FreeBusyResult:
        """Return busy slots within [*start*, *end*].

        Args:
            start: Query window start (UTC-aware).
            end: Query window end (UTC-aware).
            calendar_ids: Limit the check to specific calendars; None means all.
        """

    # ── Write operations ─────────────────────────────────────────────────────

    @abstractmethod
    def create_event(
        self,
        calendar_id: str,
        summary: str,
        start: datetime,
        end: datetime,
        description: Optional[str] = None,
        location: Optional[str] = None,
        attendees: Optional[list[str]] = None,
        all_day: bool = False,
        recurrence: Optional[str] = None,
    ) -> CalendarEvent:
        """Create a new event and return the created event object.

        Args:
            calendar_id: Target calendar identifier.
            summary: Event title.
            start: Event start (UTC-aware; date component only for all-day).
            end: Event end (UTC-aware; date component only for all-day).
            description: Optional event body / notes.
            location: Optional location string.
            attendees: Optional list of attendee e-mail addresses.
            all_day: If True, treat *start*/*end* as all-day dates.
            recurrence: Optional RRULE string, e.g. 'RRULE:FREQ=WEEKLY'.
        """

    @abstractmethod
    def update_event(
        self,
        calendar_id: str,
        event_id: str,
        summary: Optional[str] = None,
        start: Optional[datetime] = None,
        end: Optional[datetime] = None,
        description: Optional[str] = None,
        location: Optional[str] = None,
        attendees: Optional[list[str]] = None,
        all_day: Optional[bool] = None,
        recurrence: Optional[str] = None,
    ) -> CalendarEvent:
        """Partially update an existing event.

        Only the fields that are not *None* will be changed.
        """

    @abstractmethod
    def delete_event(self, calendar_id: str, event_id: str) -> None:
        """Permanently delete an event."""


# ── Registry ─────────────────────────────────────────────────────────────────


class ProviderRegistry:
    """Central registry that maps provider names to their implementations."""

    def __init__(self) -> None:
        self._providers: dict[str, CalendarProvider] = {}

    def register(self, provider: CalendarProvider) -> None:
        """Register a provider instance."""
        self._providers[provider.provider_name] = provider

    def get(self, name: str) -> CalendarProvider:
        """Return the provider for *name*, raising a clear error if missing."""
        if name not in self._providers:
            available = list(self._providers.keys())
            raise ValueError(
                f"Provider '{name}' is not configured. "
                f"Available providers: {available or ['none — check your .env file']}"
            )
        return self._providers[name]

    def names(self) -> list[str]:
        """Return all registered provider names."""
        return list(self._providers.keys())
