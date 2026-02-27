"""Microsoft Outlook / Microsoft 365 calendar provider via Microsoft Graph API.

Authentication uses MSAL with Device Code Flow for interactive sign-in, which
works on any machine without requiring a redirect URI web server. The token is
cached to disk so subsequent runs don't require re-authentication.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import httpx

from mcp_calendar.models import Attendee, Calendar, CalendarEvent, FreeBusyResult, FreeBusySlot
from mcp_calendar.providers.base import CalendarProvider

try:
    import msal
except ImportError as e:
    raise ImportError(
        "Microsoft provider dependencies are not installed. Run: pip install msal httpx"
    ) from e

_GRAPH_BASE = "https://graph.microsoft.com/v1.0"
_SCOPES = ["Calendars.ReadWrite", "User.Read"]


def _parse_graph_dt(dt_str: Optional[str], tz_str: Optional[str] = None) -> datetime:
    """Parse Microsoft Graph dateTime string to a UTC-aware datetime."""
    if not dt_str:
        return datetime.now(timezone.utc)
    # Graph returns datetimes without a timezone in the dateTime field;
    # the timezone is given separately in the timeZone field.
    dt = datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _to_graph_dt(dt: datetime, all_day: bool) -> dict:
    """Convert a datetime to a Microsoft Graph dateTimeTimeZone object."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    if all_day:
        # All-day events use date strings in Graph
        return {"dateTime": dt.date().isoformat() + "T00:00:00", "timeZone": "UTC"}
    return {"dateTime": dt.strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": "UTC"}


def _event_from_graph(item: dict, calendar_id: str) -> CalendarEvent:
    """Convert a Microsoft Graph event object to a CalendarEvent."""
    start_raw = item.get("start", {})
    end_raw = item.get("end", {})

    start_dt = _parse_graph_dt(start_raw.get("dateTime"), start_raw.get("timeZone"))
    end_dt = _parse_graph_dt(end_raw.get("dateTime"), end_raw.get("timeZone"))

    all_day = item.get("isAllDay", False)

    attendees = []
    for a in item.get("attendees", []):
        ep = a.get("emailAddress", {})
        status_map = {
            "accepted": "accepted",
            "declined": "declined",
            "tentativelyAccepted": "tentative",
            "none": "needsAction",
            "notResponded": "needsAction",
        }
        attendees.append(
            Attendee(
                email=ep.get("address", ""),
                name=ep.get("name"),
                response_status=status_map.get(
                    a.get("status", {}).get("response", ""), "needsAction"
                ),
            )
        )

    recurrence = None
    if item.get("recurrence"):
        pattern = item["recurrence"].get("pattern", {})
        freq_map = {"daily": "DAILY", "weekly": "WEEKLY", "monthly": "MONTHLY", "yearly": "YEARLY"}
        freq = freq_map.get(pattern.get("type", ""), "DAILY")
        interval = pattern.get("interval", 1)
        recurrence = f"RRULE:FREQ={freq};INTERVAL={interval}"

    return CalendarEvent(
        id=item["id"],
        calendar_id=calendar_id,
        summary=item.get("subject", "(No title)"),
        description=item.get("bodyPreview"),
        location=item.get("location", {}).get("displayName"),
        start=start_dt,
        end=end_dt,
        all_day=all_day,
        attendees=attendees,
        html_link=item.get("webLink"),
        recurrence=recurrence,
        provider="microsoft",
    )


class MicrosoftCalendarProvider(CalendarProvider):
    """Microsoft Outlook / Microsoft 365 calendar backend via Graph API."""

    provider_name = "microsoft"

    def __init__(
        self,
        client_id: str,
        tenant_id: str = "common",
        client_secret: Optional[str] = None,
        token_file: str = "tokens/microsoft_token.bin",
    ) -> None:
        self._client_id = client_id
        self._tenant_id = tenant_id
        self._client_secret = client_secret
        self._token_file = Path(token_file)
        self._token_cache = msal.SerializableTokenCache()
        self._app = self._build_app()
        self._access_token: Optional[str] = None

    # ── Auth ─────────────────────────────────────────────────────────────────

    def _build_app(self) -> msal.PublicClientApplication | msal.ConfidentialClientApplication:
        if self._token_file.exists():
            self._token_cache.deserialize(self._token_file.read_text())

        authority = f"https://login.microsoftonline.com/{self._tenant_id}"

        if self._client_secret:
            return msal.ConfidentialClientApplication(
                self._client_id,
                authority=authority,
                client_credential=self._client_secret,
                token_cache=self._token_cache,
            )
        return msal.PublicClientApplication(
            self._client_id,
            authority=authority,
            token_cache=self._token_cache,
        )

    def _save_cache(self) -> None:
        if self._token_cache.has_state_changed:
            self._token_file.parent.mkdir(parents=True, exist_ok=True)
            self._token_file.write_text(self._token_cache.serialize())

    def _get_token(self) -> str:
        """Acquire a valid access token, refreshing or prompting as needed."""
        accounts = self._app.get_accounts()
        result = None

        if accounts:
            result = self._app.acquire_token_silent(_SCOPES, account=accounts[0])

        if not result:
            if isinstance(self._app, msal.ConfidentialClientApplication):
                result = self._app.acquire_token_for_client(scopes=_SCOPES)
            else:
                flow = self._app.initiate_device_flow(scopes=_SCOPES)
                if "user_code" not in flow:
                    raise RuntimeError(f"Failed to create device flow: {flow.get('error_description')}")
                # Print instructions to stderr so they appear in the terminal
                import sys
                print(flow["message"], file=sys.stderr, flush=True)
                result = self._app.acquire_token_by_device_flow(flow)

        self._save_cache()

        if "access_token" not in result:
            raise RuntimeError(
                f"Could not acquire Microsoft token: {result.get('error_description', result)}"
            )
        return result["access_token"]

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._get_token()}",
            "Content-Type": "application/json",
        }

    def _get(self, path: str, params: Optional[dict] = None) -> Any:
        resp = httpx.get(f"{_GRAPH_BASE}{path}", headers=self._headers(), params=params)
        resp.raise_for_status()
        return resp.json()

    def _post(self, path: str, body: dict) -> Any:
        resp = httpx.post(f"{_GRAPH_BASE}{path}", headers=self._headers(), json=body)
        resp.raise_for_status()
        return resp.json()

    def _patch(self, path: str, body: dict) -> Any:
        resp = httpx.patch(f"{_GRAPH_BASE}{path}", headers=self._headers(), json=body)
        resp.raise_for_status()
        return resp.json()

    def _delete(self, path: str) -> None:
        resp = httpx.delete(f"{_GRAPH_BASE}{path}", headers=self._headers())
        resp.raise_for_status()

    # ── Read operations ───────────────────────────────────────────────────────

    def list_calendars(self) -> list[Calendar]:
        data = self._get("/me/calendars")
        calendars = []
        for item in data.get("value", []):
            calendars.append(
                Calendar(
                    id=item["id"],
                    name=item.get("name", ""),
                    color=item.get("hexColor") or item.get("color"),
                    is_primary=item.get("isDefaultCalendar", False),
                    provider="microsoft",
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

        params: dict = {
            "$top": max_results,
            "$orderby": "start/dateTime",
            "startDateTime": start.isoformat(),
            "endDateTime": end.isoformat(),
        }
        if query:
            params["$search"] = f'"{query}"'

        path = f"/me/calendars/{calendar_id}/calendarView"
        data = self._get(path, params=params)
        return [_event_from_graph(item, calendar_id) for item in data.get("value", [])]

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

        # Graph free/busy is queried against the user's schedule
        body = {
            "schedules": ["me"],
            "startTime": {"dateTime": start.isoformat(), "timeZone": "UTC"},
            "endTime": {"dateTime": end.isoformat(), "timeZone": "UTC"},
            "availabilityViewInterval": 15,
        }
        data = self._post("/me/calendar/getSchedule", body)

        busy_slots: list[FreeBusySlot] = []
        for schedule in data.get("value", []):
            for item in schedule.get("scheduleItems", []):
                if item.get("status") in ("busy", "tentative", "oof"):
                    slot_start = _parse_graph_dt(item["start"]["dateTime"])
                    slot_end = _parse_graph_dt(item["end"]["dateTime"])
                    busy_slots.append(FreeBusySlot(start=slot_start, end=slot_end))

        return FreeBusyResult(
            provider="microsoft",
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
            "subject": summary,
            "start": _to_graph_dt(start, all_day),
            "end": _to_graph_dt(end, all_day),
            "isAllDay": all_day,
        }
        if description:
            body["body"] = {"contentType": "text", "content": description}
        if location:
            body["location"] = {"displayName": location}
        if attendees:
            body["attendees"] = [
                {"emailAddress": {"address": e}, "type": "required"} for e in attendees
            ]
        if recurrence:
            # Accept a raw RRULE string — parse basic FREQ and INTERVAL
            body["recurrence"] = self._parse_rrule(recurrence, start)

        created = self._post(f"/me/calendars/{calendar_id}/events", body)
        return _event_from_graph(created, calendar_id)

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
        patch: dict = {}
        if summary is not None:
            patch["subject"] = summary
        if description is not None:
            patch["body"] = {"contentType": "text", "content": description}
        if location is not None:
            patch["location"] = {"displayName": location}

        effective_all_day = all_day if all_day is not None else False
        if start is not None:
            patch["start"] = _to_graph_dt(start, effective_all_day)
        if end is not None:
            patch["end"] = _to_graph_dt(end, effective_all_day)
        if all_day is not None:
            patch["isAllDay"] = all_day
        if attendees is not None:
            patch["attendees"] = [
                {"emailAddress": {"address": e}, "type": "required"} for e in attendees
            ]
        if recurrence is not None:
            patch["recurrence"] = self._parse_rrule(recurrence, start or datetime.now(timezone.utc))

        updated = self._patch(f"/me/calendars/{calendar_id}/events/{event_id}", patch)
        return _event_from_graph(updated, calendar_id)

    def delete_event(self, calendar_id: str, event_id: str) -> None:
        self._delete(f"/me/calendars/{calendar_id}/events/{event_id}")

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _parse_rrule(rrule: str, start: datetime) -> dict:
        """Convert a basic RRULE string to a Microsoft Graph recurrence object."""
        freq = "daily"
        interval = 1
        for part in rrule.upper().replace("RRULE:", "").split(";"):
            if part.startswith("FREQ="):
                freq_map = {"DAILY": "daily", "WEEKLY": "weekly", "MONTHLY": "absoluteMonthly", "YEARLY": "absoluteYearly"}
                freq = freq_map.get(part.split("=")[1], "daily")
            elif part.startswith("INTERVAL="):
                try:
                    interval = int(part.split("=")[1])
                except ValueError:
                    pass

        return {
            "pattern": {"type": freq, "interval": interval},
            "range": {
                "type": "noEnd",
                "startDate": start.date().isoformat(),
            },
        }
