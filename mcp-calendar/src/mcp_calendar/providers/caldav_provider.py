"""CalDAV provider — works with Apple iCloud, Nextcloud, Fastmail, Radicale, etc.

Apple iCloud CalDAV URL: https://caldav.icloud.com
Use an app-specific password (not your Apple ID password):
  https://appleid.apple.com → Security → App-Specific Passwords
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Optional
from uuid import uuid4

from mcp_calendar.models import Attendee, Calendar, CalendarEvent, FreeBusyResult, FreeBusySlot
from mcp_calendar.providers.base import CalendarProvider

try:
    import caldav
    from caldav.elements import dav
    from icalendar import Calendar as ICalCalendar
    from icalendar import Event as ICalEvent
    from icalendar import vDatetime, vText
except ImportError as e:
    raise ImportError(
        "CalDAV dependencies are not installed. Run: pip install caldav icalendar"
    ) from e


# Apple iCloud well-known CalDAV URL
_ICLOUD_URL = "https://caldav.icloud.com"


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _ical_dt(val) -> Optional[datetime]:
    """Convert an icalendar date/datetime value to a UTC-aware datetime."""
    if val is None:
        return None
    if isinstance(val, datetime):
        if val.tzinfo is None:
            return val.replace(tzinfo=timezone.utc)
        return val.astimezone(timezone.utc)
    if isinstance(val, date):
        return datetime(val.year, val.month, val.day, tzinfo=timezone.utc)
    return None


def _event_from_ical(
    ical_event: ICalEvent,
    calendar_id: str,
    provider_name: str,
    event_url: str,
) -> CalendarEvent:
    """Convert an icalendar VEVENT component to a CalendarEvent."""
    uid = str(ical_event.get("UID", event_url))
    summary = str(ical_event.get("SUMMARY", "(No title)"))
    description = str(ical_event.get("DESCRIPTION", "")) or None
    location = str(ical_event.get("LOCATION", "")) or None

    dtstart = ical_event.get("DTSTART")
    dtend = ical_event.get("DTEND") or ical_event.get("DUE")

    start_val = dtstart.dt if dtstart else datetime.now(timezone.utc)
    end_val = dtend.dt if dtend else (start_val + timedelta(hours=1))

    all_day = isinstance(start_val, date) and not isinstance(start_val, datetime)

    start_dt = _ical_dt(start_val) or datetime.now(timezone.utc)
    end_dt = _ical_dt(end_val) or (start_dt + timedelta(hours=1))

    # Parse attendees
    attendees = []
    for attendee_prop in ical_event.get("ATTENDEE", []) or []:
        email = str(attendee_prop).replace("mailto:", "").replace("MAILTO:", "")
        cn = attendee_prop.params.get("CN", None) if hasattr(attendee_prop, "params") else None
        part_stat = (
            attendee_prop.params.get("PARTSTAT", "NEEDS-ACTION")
            if hasattr(attendee_prop, "params")
            else "NEEDS-ACTION"
        )
        status_map = {
            "ACCEPTED": "accepted",
            "DECLINED": "declined",
            "TENTATIVE": "tentative",
            "NEEDS-ACTION": "needsAction",
        }
        attendees.append(
            Attendee(
                email=email,
                name=cn,
                response_status=status_map.get(str(part_stat).upper(), "needsAction"),
            )
        )

    recurrence = None
    rrule = ical_event.get("RRULE")
    if rrule:
        recurrence = "RRULE:" + rrule.to_ical().decode()

    return CalendarEvent(
        id=uid,
        calendar_id=calendar_id,
        summary=summary,
        description=description,
        location=location,
        start=start_dt,
        end=end_dt,
        all_day=all_day,
        attendees=attendees,
        recurrence=recurrence,
        provider=provider_name,
    )


def _build_vevent(
    uid: str,
    summary: str,
    start: datetime,
    end: datetime,
    description: Optional[str] = None,
    location: Optional[str] = None,
    attendees: Optional[list[str]] = None,
    all_day: bool = False,
    recurrence: Optional[str] = None,
) -> bytes:
    """Build a VCALENDAR/VEVENT iCalendar bytestring."""
    cal = ICalCalendar()
    cal.add("prodid", "-//MCP Calendar Server//EN")
    cal.add("version", "2.0")

    event = ICalEvent()
    event.add("uid", uid)
    event.add("summary", summary)

    if all_day:
        event.add("dtstart", start.date())
        event.add("dtend", end.date())
    else:
        event.add("dtstart", _to_utc(start))
        event.add("dtend", _to_utc(end))

    event.add("dtstamp", datetime.now(timezone.utc))

    if description:
        event.add("description", description)
    if location:
        event.add("location", location)
    if attendees:
        for email in attendees:
            from icalendar import vCalAddress, vText as vT
            attendee = vCalAddress(f"mailto:{email}")
            attendee.params["cn"] = vT(email)
            attendee.params["ROLE"] = vT("REQ-PARTICIPANT")
            event.add("attendee", attendee, encode=0)
    if recurrence:
        # Strip the "RRULE:" prefix if present; icalendar adds it automatically
        rrule_str = recurrence.replace("RRULE:", "")
        from icalendar import vRecur
        event.add("rrule", vRecur.from_ical(rrule_str))

    cal.add_component(event)
    return cal.to_ical()


class CalDAVProvider(CalendarProvider):
    """CalDAV calendar backend supporting Apple iCloud and any CalDAV server."""

    def __init__(
        self,
        url: str,
        username: str,
        password: str,
        provider_name: str = "caldav",
    ) -> None:
        self.provider_name = provider_name
        self._url = url
        self._username = username
        self._password = password
        self._client = caldav.DAVClient(url=url, username=username, password=password)
        self._principal: Optional[caldav.Principal] = None

    def _get_principal(self) -> caldav.Principal:
        if self._principal is None:
            self._principal = self._client.principal()
        return self._principal

    def _get_caldav_calendar(self, calendar_id: str) -> caldav.Calendar:
        """Return the caldav Calendar object for a given calendar_id (URL or display name)."""
        principal = self._get_principal()
        calendars = principal.calendars()
        # calendar_id may be a URL or a display name
        for cal in calendars:
            cal_url = str(cal.url)
            cal_name = cal.name or ""
            if cal_url == calendar_id or cal_name == calendar_id or cal_url.rstrip("/").endswith(calendar_id.rstrip("/")):
                return cal
        raise ValueError(f"Calendar '{calendar_id}' not found. Use list_calendars() to get valid IDs.")

    # ── Read operations ───────────────────────────────────────────────────────

    def list_calendars(self) -> list[Calendar]:
        principal = self._get_principal()
        calendars = []
        for cal in principal.calendars():
            cal_url = str(cal.url)
            props = {}
            try:
                props = cal.get_properties([dav.DisplayName()])
            except Exception:
                pass
            name = props.get("{DAV:}displayname") or cal.name or cal_url.rstrip("/").split("/")[-1]
            calendars.append(
                Calendar(
                    id=cal_url,
                    name=name,
                    provider=self.provider_name,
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
        cal = self._get_caldav_calendar(calendar_id)
        results = cal.date_search(start=_to_utc(start), end=_to_utc(end), expand=True)

        events = []
        for caldav_event in results:
            try:
                ical_data = ICalCalendar.from_ical(caldav_event.data)
                for component in ical_data.walk():
                    if component.name == "VEVENT":
                        ev = _event_from_ical(
                            component, calendar_id, self.provider_name, str(caldav_event.url)
                        )
                        if query and query.lower() not in (ev.summary or "").lower():
                            if query.lower() not in (ev.description or "").lower():
                                continue
                        events.append(ev)
                        if len(events) >= max_results:
                            return events
            except Exception:
                continue
        return events

    def check_free_busy(
        self,
        start: datetime,
        end: datetime,
        calendar_ids: Optional[list[str]] = None,
    ) -> FreeBusyResult:
        if calendar_ids is None:
            calendar_ids = [c.id for c in self.list_calendars()]

        busy_slots: list[FreeBusySlot] = []
        for cid in calendar_ids:
            try:
                events = self.list_events(cid, start, end)
                for ev in events:
                    busy_slots.append(
                        FreeBusySlot(start=ev.start, end=ev.end, calendar_id=cid)
                    )
            except Exception:
                continue

        return FreeBusyResult(
            provider=self.provider_name,
            query_start=_to_utc(start),
            query_end=_to_utc(end),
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
        cal = self._get_caldav_calendar(calendar_id)
        uid = str(uuid4())
        ical_bytes = _build_vevent(
            uid=uid,
            summary=summary,
            start=start,
            end=end,
            description=description,
            location=location,
            attendees=attendees,
            all_day=all_day,
            recurrence=recurrence,
        )
        caldav_event = cal.save_event(ical_bytes)

        # Parse and return the saved event
        ical_data = ICalCalendar.from_ical(caldav_event.data)
        for component in ical_data.walk():
            if component.name == "VEVENT":
                return _event_from_ical(
                    component, calendar_id, self.provider_name, str(caldav_event.url)
                )

        raise RuntimeError("Event was saved but could not be retrieved.")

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
        cal = self._get_caldav_calendar(calendar_id)

        # Find the event by UID (event_id) within the calendar
        caldav_event = self._find_event_by_uid(cal, event_id)

        ical_data = ICalCalendar.from_ical(caldav_event.data)
        vevent = None
        for component in ical_data.walk():
            if component.name == "VEVENT":
                vevent = component
                break

        if vevent is None:
            raise ValueError(f"Event '{event_id}' not found in calendar '{calendar_id}'.")

        current_start_val = vevent.get("DTSTART").dt
        current_all_day = isinstance(current_start_val, date) and not isinstance(current_start_val, datetime)
        effective_all_day = all_day if all_day is not None else current_all_day
        effective_start = _ical_dt(current_start_val) or datetime.now(timezone.utc)
        current_end_val = vevent.get("DTEND") or vevent.get("DUE")
        effective_end = _ical_dt(current_end_val.dt if current_end_val else None) or (effective_start + timedelta(hours=1))

        new_ical = _build_vevent(
            uid=str(vevent.get("UID", event_id)),
            summary=summary if summary is not None else str(vevent.get("SUMMARY", "")),
            start=start if start is not None else effective_start,
            end=end if end is not None else effective_end,
            description=description if description is not None else (str(vevent.get("DESCRIPTION", "")) or None),
            location=location if location is not None else (str(vevent.get("LOCATION", "")) or None),
            attendees=attendees,
            all_day=effective_all_day,
            recurrence=recurrence,
        )
        caldav_event.data = new_ical
        caldav_event.save()

        updated_data = ICalCalendar.from_ical(caldav_event.data)
        for component in updated_data.walk():
            if component.name == "VEVENT":
                return _event_from_ical(
                    component, calendar_id, self.provider_name, str(caldav_event.url)
                )
        raise RuntimeError("Event was updated but could not be retrieved.")

    def delete_event(self, calendar_id: str, event_id: str) -> None:
        cal = self._get_caldav_calendar(calendar_id)
        caldav_event = self._find_event_by_uid(cal, event_id)
        caldav_event.delete()

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _find_event_by_uid(self, cal: caldav.Calendar, uid: str) -> caldav.Event:
        """Locate an event by its UID string."""
        try:
            # Some servers support direct URL lookup when uid is a URL
            return cal.event_by_url(uid)
        except Exception:
            pass

        # Fall back to iterating all events and matching UID
        for caldav_event in cal.events():
            try:
                ical_data = ICalCalendar.from_ical(caldav_event.data)
                for component in ical_data.walk():
                    if component.name == "VEVENT":
                        if str(component.get("UID", "")) == uid:
                            return caldav_event
            except Exception:
                continue
        raise ValueError(f"Event with UID '{uid}' not found.")
