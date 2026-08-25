"""
Sync Canvas assignments/quizzes/discussions -> Google Calendar.

Reads from Canvas's published iCalendar feed instead of requiring an API token.

Run manually:
    python sync_assignments.py

Run on a schedule (cron / Task Scheduler) for push-like sync — see README.md.

Idempotent: each Google event is tagged with the Canvas event UID in
extendedProperties.private, so re-running only creates NEW items and
updates ones whose due date changed. It never duplicates.
"""
import datetime as dt
import sys

import requests
import yaml
from icalendar import Calendar

from google_auth import get_calendar_service

CONFIG_FILE = "config.yaml"


def load_config():
    try:
        with open(CONFIG_FILE) as f:
            return yaml.safe_load(f)
    except FileNotFoundError:
        sys.exit(
            f"Missing {CONFIG_FILE}. Copy config.example.yaml to {CONFIG_FILE} "
            f"and fill in your Canvas feed URL + Google settings."
        )


def fetch_ical_events(feed_url: str, start: dt.datetime, end: dt.datetime):
    """Fetch Canvas iCalendar feed and extract events in [start, end]."""
    resp = requests.get(feed_url, timeout=30)
    resp.raise_for_status()

    cal = Calendar.from_ical(resp.content)
    events = []

    for component in cal.walk():
        if component.name == "VEVENT":
            # Extract event fields
            uid = str(component.get("uid", ""))
            summary = str(component.get("summary", ""))

            # Get due date (DTSTART for assignments)
            dtstart = component.get("dtstart")
            if dtstart is None:
                continue

            # Convert to datetime if it's a date-only object
            if isinstance(dtstart.dt, dt.date) and not isinstance(dtstart.dt, dt.datetime):
                # It's a date-only event; convert to datetime at 23:59
                due_dt = dt.datetime.combine(dtstart.dt, dt.time(23, 59, 0))
                due_dt = due_dt.replace(tzinfo=dt.timezone.utc)
            else:
                due_dt = dtstart.dt
                # Ensure it has timezone info (assume UTC if naive)
                if due_dt.tzinfo is None:
                    due_dt = due_dt.replace(tzinfo=dt.timezone.utc)
                # Convert to UTC if it has a different timezone
                elif due_dt.tzinfo != dt.timezone.utc:
                    due_dt = due_dt.astimezone(dt.timezone.utc)

            # Check if event is in the time range
            # Normalize both to aware datetimes for comparison
            if isinstance(start, dt.datetime) and start.tzinfo is None:
                start_aware = start.replace(tzinfo=dt.timezone.utc)
            else:
                start_aware = start
            if isinstance(end, dt.datetime) and end.tzinfo is None:
                end_aware = end.replace(tzinfo=dt.timezone.utc)
            else:
                end_aware = end

            if not (start_aware <= due_dt <= end_aware):
                continue

            # Get description/URL if available
            description = str(component.get("description", ""))
            url = str(component.get("url", ""))

            events.append({
                "uid": uid,
                "summary": summary,
                "due_dt": due_dt,
                "description": description or url,
            })

    return events


def build_event_body(event: dict) -> dict:
    """Build a Google Calendar event from a Canvas iCalendar event."""
    due = event["due_dt"]
    end = due + dt.timedelta(minutes=15)

    return {
        "summary": event["summary"],
        "description": event["description"],
        "start": {"dateTime": due.isoformat()},
        "end": {"dateTime": end.isoformat()},
        "extendedProperties": {
            "private": {
                "canvas_event_uid": event["uid"],
            }
        },
    }


def upsert_event(service, calendar_id: str, event_body: dict):
    canvas_uid = event_body["extendedProperties"]["private"]["canvas_event_uid"]
    existing = service.events().list(
        calendarId=calendar_id,
        privateExtendedProperty=f"canvas_event_uid={canvas_uid}",
        singleEvents=True,
    ).execute().get("items", [])

    if existing:
        event_id = existing[0]["id"]
        # Skip the write entirely if nothing changed (saves API quota)
        if existing[0].get("start") == event_body["start"]:
            return "unchanged"
        service.events().update(
            calendarId=calendar_id, eventId=event_id, body=event_body
        ).execute()
        return "updated"
    else:
        service.events().insert(calendarId=calendar_id, body=event_body).execute()
        return "created"


def main():
    cfg = load_config()
    canvas_cfg = cfg["canvas"]
    google_cfg = cfg["google"]

    now = dt.datetime.utcnow()
    start = now - dt.timedelta(days=canvas_cfg.get("lookback_days", 7))
    end = now + dt.timedelta(days=canvas_cfg.get("lookahead_days", 120))

    print(f"Fetching Canvas calendar events from {start.date()} to {end.date()}...")
    events = fetch_ical_events(canvas_cfg["feed_url"], start, end)
    print(f"Found {len(events)} events.")

    service = get_calendar_service(google_cfg["credentials_file"], google_cfg["token_file"])

    counts = {"created": 0, "updated": 0, "unchanged": 0}
    for event in events:
        body = build_event_body(event)
        result = upsert_event(service, google_cfg["calendar_id"], body)
        counts[result] += 1

    print(f"Done. Created: {counts['created']}, Updated: {counts['updated']}, "
          f"Unchanged: {counts['unchanged']}")


if __name__ == "__main__":
    main()
