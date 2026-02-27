"""Google Calendar provider using google-api-python-client with OAuth2."""

from __future__ import annotations

import json
import os
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

from mcp_calendar.models import Attendee, Calendar, CalendarEvent, FreeBusyResult, FreeBusySlot
from mcp_calendar.providers.base import CalendarProvider

try:
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
except ImportError as e:
    raise ImportError(
        "Google Calendar dependencies are not installed. "
        "Run: pip install google-api-python-client google-auth-oauthlib google-auth-httplib2"
    ) from e

# Scopes needed for full read/write calendar access
_SCOPES = ["https://www.googleapis.com/auth/calendar"]


def _parse_dt(dt_obj: dict) -> tuple[datetime, bool]:
    """Parse a Google Calendar dateTime or date dict into (datetime, all_day)."""
    if "dateTime" in dt_obj:
        raw = dt_obj["dateTime"]
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt, False
    # all-day event uses "date"
    raw_date = dt_obj["date"]
    d = date.fromisoformat(raw_date)
    dt = datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
    return dt, True


def _to_google_dt(dt: datetime, all_day: bool) -> dict:
    """Convert a datetime to the Google Calendar dateTime or date format."""
    if all_day:
        return {"date": dt.date().isoformat()}
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return {"dateTime": dt.isoformat(), "timeZone": "UTC"}


def _event_from_google(item: dict, calendar_id: str) -> CalendarEvent:
    """Convert a Google Calendar events resource dict to a CalendarEvent."""
    start_dt, all_day = _parse_dt(item.get("start", {}))
    end_dt, _ = _parse_dt(item.get("end", {}))

    attendees = [
        Attendee(
            email=a["email"],
            name=a.get("displayName"),
            response_status=a.get("responseStatus"),
        )
        for a in item.get("attendees", [])
    ]

    recurrence = None
    if item.get("recurrence"):
        recurrence = "\n".join(item["recurrence"])

    return CalendarEvent(
        id=item["id"],
        calendar_id=calendar_id,
        summary=item.get("summary", "(No title)"),
        description=item.get("description"),
        location=item.get("location"),
        start=start_dt,
        end=end_dt,
        all_day=all_day,
        attendees=attendees,
        html_link=item.get("htmlLink"),
        recurrence=recurrence,
        provider="google",
    )


class GoogleCalendarProvider(CalendarProvider):
    """Google Calendar backend."""

    provider_name = "google"

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        token_file: str = "tokens/google_token.json",
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._token_file = Path(token_file)
        self._service = self._authenticate()

    # ── Auth ─────────────────────────────────────────────────────────────────

    def _authenticate(self):
        creds: Optional[Credentials] = None

        if self._token_file.exists():
            creds = Credentials.from_authorized_user_file(str(self._token_file), _SCOPES)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                # Build a minimal client config dict from individual env vars
                client_config = {
                    "installed": {
                        "client_id": self._client_id,
                        "client_secret": self._client_secret,
                        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                        "token_uri": "https://oauth2.googleapis.com/token",
                        "redirect_uris": ["urn:ietf:wg:oauth:2.0:oob", "http://localhost"],
                    }
                }
                flow = InstalledAppFlow.from_client_config(client_config, _SCOPES)
                creds = flow.run_local_server(port=0)

            self._token_file.parent.mkdir(parents=True, exist_ok=True)
            self._token_file.write_text(creds.to_json())

        return build("calendar", "v3", credentials=creds)

    # ── Read operations ───────────────────────────────────────────────────────

    def list_calendars(self) -> list[Calendar]:
        result = self._service.calendarList().list().execute()
        calendars = []
        for item in result.get("items", []):
            calendars.append(
                Calendar(
                    id=item["id"],
                    name=item.get("summary", ""),
                    description=item.get("description"),
                    color=item.get("backgroundColor"),
                    is_primary=item.get("primary", False),
                    time_zone=item.get("timeZone"),
                    provider="google",
                )
            )
        return calendars

    def list_events(
        self,
        calendar_id: str,
        start: datetime,
        end: datetime,
        query: Optional[str] = None,
        max_results: int = 50,
    ) -> list[CalendarEvent]:
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)

        kwargs: dict = {
            "calendarId": calendar_id,
            "timeMin": start.isoformat(),
            "timeMax": end.isoformat(),
            "maxResults": max_results,
            "singleEvents": True,
            "orderBy": "startTime",
        }
        if query:
            kwargs["q"] = query

        result = self._service.events().list(**kwargs).execute()
        return [_event_from_google(item, calendar_id) for item in result.get("items", [])]

    def check_free_busy(
        self,
        start: datetime,
        end: datetime,
        calendar_ids: Optional[list[str]] = None,
    ) -> FreeBusyResult:
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)

        if calendar_ids is None:
            calendars = self.list_calendars()
            calendar_ids = [c.id for c in calendars]

        body = {
            "timeMin": start.isoformat(),
            "timeMax": end.isoformat(),
            "items": [{"id": cid} for cid in calendar_ids],
        }
        result = self._service.freebusy().query(body=body).execute()

        busy_slots: list[FreeBusySlot] = []
        for cid, cal_data in result.get("calendars", {}).items():
            for slot in cal_data.get("busy", []):
                busy_slots.append(
                    FreeBusySlot(
                        start=datetime.fromisoformat(slot["start"]),
                        end=datetime.fromisoformat(slot["end"]),
                        calendar_id=cid,
                    )
                )

        return FreeBusyResult(
            provider="google",
            query_start=start,
            query_end=end,
            busy_slots=busy_slots,
        )

    # ── Write operations ──────────────────────────────────────────────────────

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
        body: dict = {
            "summary": summary,
            "start": _to_google_dt(start, all_day),
            "end": _to_google_dt(end, all_day),
        }
        if description:
            body["description"] = description
        if location:
            body["location"] = location
        if attendees:
            body["attendees"] = [{"email": e} for e in attendees]
        if recurrence:
            body["recurrence"] = [recurrence]

        created = self._service.events().insert(calendarId=calendar_id, body=body).execute()
        return _event_from_google(created, calendar_id)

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
        # Fetch current event first (patch only changed fields)
        existing = self._service.events().get(calendarId=calendar_id, eventId=event_id).execute()
        current_all_day = "date" in existing.get("start", {})
        effective_all_day = all_day if all_day is not None else current_all_day

        patch: dict = {}
        if summary is not None:
            patch["summary"] = summary
        if description is not None:
            patch["description"] = description
        if location is not None:
            patch["location"] = location
        if start is not None:
            patch["start"] = _to_google_dt(start, effective_all_day)
        if end is not None:
            patch["end"] = _to_google_dt(end, effective_all_day)
        if attendees is not None:
            patch["attendees"] = [{"email": e} for e in attendees]
        if recurrence is not None:
            patch["recurrence"] = [recurrence]

        updated = (
            self._service.events()
            .patch(calendarId=calendar_id, eventId=event_id, body=patch)
            .execute()
        )
        return _event_from_google(updated, calendar_id)

    def delete_event(self, calendar_id: str, event_id: str) -> None:
        self._service.events().delete(calendarId=calendar_id, eventId=event_id).execute()
