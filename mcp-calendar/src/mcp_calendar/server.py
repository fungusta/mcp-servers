"""MCP Calendar Server — FastMCP entry point.

Exposes 6 tools:
  - list_calendars
  - list_events
  - create_event
  - update_event
  - delete_event
  - check_free_busy

All tools accept a ``provider`` argument that routes the request to the
appropriate backend (google | microsoft | apple | caldav).
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Annotated, Optional

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from mcp_calendar.config import build_registry
from mcp_calendar.models import Calendar, CalendarEvent, FreeBusyResult

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)

# Build the provider registry at import time so auth flows (if needed) happen
# before any tool is called.
_registry = build_registry()

mcp = FastMCP(
    "mcp-calendar",
    instructions=(
        "MCP Calendar Server — manage events across Google Calendar, "
        "Microsoft Outlook, Apple iCloud, and generic CalDAV servers. "
        f"Configured providers: {_registry.names() or ['none']}."
    ),
)


# ── Helpers ────────────────────────────────────────────────────────────────────

def _parse_dt(value: str | datetime) -> datetime:
    """Accept either an ISO-8601 string or a datetime object."""
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value)


# ── Tools ──────────────────────────────────────────────────────────────────────


@mcp.tool()
def list_calendars(
    provider: Annotated[
        str,
        Field(
            description=(
                "Calendar provider to query. "
                "One of: google, microsoft, apple, caldav. "
                "Use the provider that matches your configured credentials."
            )
        ),
    ],
) -> list[dict]:
    """List all calendars available for the given provider.

    Returns a list of calendar objects, each containing id, name, description,
    color, is_primary, time_zone, and provider fields.
    """
    p = _registry.get(provider)
    return [c.model_dump() for c in p.list_calendars()]


@mcp.tool()
def list_events(
    provider: Annotated[str, Field(description="Calendar provider (google | microsoft | apple | caldav)")],
    calendar_id: Annotated[str, Field(description="Calendar identifier returned by list_calendars")],
    start: Annotated[str, Field(description="Start of time window in ISO-8601 format, e.g. '2026-02-01T00:00:00Z'")],
    end: Annotated[str, Field(description="End of time window in ISO-8601 format, e.g. '2026-02-28T23:59:59Z'")],
    query: Annotated[Optional[str], Field(description="Optional free-text search string")] = None,
    max_results: Annotated[int, Field(description="Maximum number of events to return (default 50)", ge=1, le=500)] = 50,
) -> list[dict]:
    """List or search events within a time window.

    Returns a list of event objects with id, summary, start, end, description,
    location, attendees, recurrence, html_link, and provider fields.
    All datetimes in the response are UTC ISO-8601 strings.
    """
    p = _registry.get(provider)
    start_dt = _parse_dt(start)
    end_dt = _parse_dt(end)
    events = p.list_events(calendar_id, start_dt, end_dt, query=query, max_results=max_results)
    return [e.model_dump() for e in events]


@mcp.tool()
def create_event(
    provider: Annotated[str, Field(description="Calendar provider (google | microsoft | apple | caldav)")],
    calendar_id: Annotated[str, Field(description="Calendar to create the event in")],
    summary: Annotated[str, Field(description="Event title / subject")],
    start: Annotated[str, Field(description="Event start in ISO-8601 format, e.g. '2026-03-10T14:00:00Z'")],
    end: Annotated[str, Field(description="Event end in ISO-8601 format, e.g. '2026-03-10T15:00:00Z'")],
    description: Annotated[Optional[str], Field(description="Event body / notes")] = None,
    location: Annotated[Optional[str], Field(description="Physical or virtual location")] = None,
    attendees: Annotated[
        Optional[list[str]],
        Field(description="List of attendee email addresses, e.g. ['alice@example.com']"),
    ] = None,
    all_day: Annotated[bool, Field(description="Set to true for an all-day event")] = False,
    recurrence: Annotated[
        Optional[str],
        Field(description="RRULE string for recurring events, e.g. 'RRULE:FREQ=WEEKLY;BYDAY=MO'"),
    ] = None,
) -> dict:
    """Create a new calendar event and return the created event object."""
    p = _registry.get(provider)
    event = p.create_event(
        calendar_id=calendar_id,
        summary=summary,
        start=_parse_dt(start),
        end=_parse_dt(end),
        description=description,
        location=location,
        attendees=attendees,
        all_day=all_day,
        recurrence=recurrence,
    )
    return event.model_dump()


@mcp.tool()
def update_event(
    provider: Annotated[str, Field(description="Calendar provider (google | microsoft | apple | caldav)")],
    calendar_id: Annotated[str, Field(description="Calendar that contains the event")],
    event_id: Annotated[str, Field(description="Event identifier returned by list_events or create_event")],
    summary: Annotated[Optional[str], Field(description="New event title (omit to keep unchanged)")] = None,
    start: Annotated[Optional[str], Field(description="New start in ISO-8601 format (omit to keep unchanged)")] = None,
    end: Annotated[Optional[str], Field(description="New end in ISO-8601 format (omit to keep unchanged)")] = None,
    description: Annotated[Optional[str], Field(description="New description (omit to keep unchanged)")] = None,
    location: Annotated[Optional[str], Field(description="New location (omit to keep unchanged)")] = None,
    attendees: Annotated[
        Optional[list[str]],
        Field(description="Replace attendee list with these emails (omit to keep unchanged)"),
    ] = None,
    all_day: Annotated[Optional[bool], Field(description="Change all-day flag (omit to keep unchanged)")] = None,
    recurrence: Annotated[Optional[str], Field(description="New RRULE string (omit to keep unchanged)")] = None,
) -> dict:
    """Partially update an existing event.

    Only the fields you provide will be changed; omitted fields keep their
    current values. Returns the updated event object.
    """
    p = _registry.get(provider)
    start_dt = _parse_dt(start) if start else None
    end_dt = _parse_dt(end) if end else None
    event = p.update_event(
        calendar_id=calendar_id,
        event_id=event_id,
        summary=summary,
        start=start_dt,
        end=end_dt,
        description=description,
        location=location,
        attendees=attendees,
        all_day=all_day,
        recurrence=recurrence,
    )
    return event.model_dump()


@mcp.tool()
def delete_event(
    provider: Annotated[str, Field(description="Calendar provider (google | microsoft | apple | caldav)")],
    calendar_id: Annotated[str, Field(description="Calendar that contains the event")],
    event_id: Annotated[str, Field(description="Event identifier to delete")],
) -> dict:
    """Permanently delete a calendar event.

    Returns a confirmation dict with provider, calendar_id, event_id, and
    a 'deleted' boolean.
    """
    p = _registry.get(provider)
    p.delete_event(calendar_id, event_id)
    return {"deleted": True, "provider": provider, "calendar_id": calendar_id, "event_id": event_id}


@mcp.tool()
def check_free_busy(
    provider: Annotated[str, Field(description="Calendar provider (google | microsoft | apple | caldav)")],
    start: Annotated[str, Field(description="Start of the query window in ISO-8601 format")],
    end: Annotated[str, Field(description="End of the query window in ISO-8601 format")],
    calendar_ids: Annotated[
        Optional[list[str]],
        Field(description="Limit check to specific calendar IDs (omit to check all calendars)"),
    ] = None,
) -> dict:
    """Check free/busy availability in a time window.

    Returns a FreeBusyResult with a list of busy_slots, each having start,
    end, and optional calendar_id fields. Slots NOT listed are free.
    """
    p = _registry.get(provider)
    result = p.check_free_busy(
        start=_parse_dt(start),
        end=_parse_dt(end),
        calendar_ids=calendar_ids,
    )
    return result.model_dump()


# ── Entry point ────────────────────────────────────────────────────────────────


def main() -> None:
    """Run the MCP server over stdio (default transport for Cursor / Claude Desktop)."""
    mcp.run()


if __name__ == "__main__":
    main()
