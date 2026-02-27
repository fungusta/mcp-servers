"""Shared Pydantic models for calendar data across all providers."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class Calendar(BaseModel):
    """A calendar (or calendar list entry) returned by a provider."""

    id: str = Field(description="Provider-specific calendar identifier")
    name: str = Field(description="Human-readable calendar name")
    description: Optional[str] = Field(default=None, description="Optional calendar description")
    color: Optional[str] = Field(default=None, description="Hex color code, e.g. '#0070C0'")
    is_primary: bool = Field(default=False, description="Whether this is the primary/default calendar")
    time_zone: Optional[str] = Field(default=None, description="IANA time zone, e.g. 'America/New_York'")
    provider: str = Field(description="Provider that owns this calendar")


class Attendee(BaseModel):
    """An event attendee."""

    email: str
    name: Optional[str] = None
    response_status: Optional[str] = Field(
        default=None,
        description="accepted | declined | tentative | needsAction",
    )


class CalendarEvent(BaseModel):
    """A calendar event normalised across all providers."""

    id: str = Field(description="Provider-specific event identifier")
    calendar_id: str = Field(description="Identifier of the owning calendar")
    summary: str = Field(description="Event title / subject")
    description: Optional[str] = Field(default=None, description="Event body / notes")
    location: Optional[str] = Field(default=None, description="Physical or virtual location")
    start: datetime = Field(description="Start date-time (UTC-aware)")
    end: datetime = Field(description="End date-time (UTC-aware)")
    all_day: bool = Field(default=False, description="True for all-day events")
    attendees: list[Attendee] = Field(default_factory=list)
    html_link: Optional[str] = Field(default=None, description="URL to open the event in the provider UI")
    recurrence: Optional[str] = Field(
        default=None,
        description="RRULE string for recurring events, e.g. 'RRULE:FREQ=WEEKLY;BYDAY=MO'",
    )
    provider: str = Field(description="Provider that owns this event")


class FreeBusySlot(BaseModel):
    """A busy time block within a free/busy response."""

    start: datetime = Field(description="Start of busy period (UTC-aware)")
    end: datetime = Field(description="End of busy period (UTC-aware)")
    calendar_id: Optional[str] = Field(default=None, description="Which calendar is busy")


class FreeBusyResult(BaseModel):
    """Free/busy availability result for a time window."""

    provider: str
    query_start: datetime
    query_end: datetime
    busy_slots: list[FreeBusySlot] = Field(default_factory=list)
