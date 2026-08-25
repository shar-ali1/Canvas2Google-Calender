"""
Add your actual class meeting times (lecture/lab hours) as recurring
Google Calendar events. Canvas's API does NOT reliably expose official
meeting times, so this reads them from schedule.yaml instead — fill
that in once per semester from your registration/Banner schedule.

Run manually:
    python add_class_schedule.py

Idempotent: each class is tagged with a slug in extendedProperties, so
re-running (e.g. after editing schedule.yaml) updates the existing
recurring event instead of creating a duplicate.
"""
import datetime as dt
import re
import sys

import yaml

from google_auth import get_calendar_service

CONFIG_FILE = "config.yaml"
SCHEDULE_FILE = "schedule.yaml"

DAY_TO_WEEKDAY = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}


def load_yaml(path, hint):
    try:
        with open(path) as f:
            return yaml.safe_load(f)
    except FileNotFoundError:
        sys.exit(f"Missing {path}. {hint}")


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def first_occurrence(semester_start: str, days: list[str]) -> dt.date:
    start = dt.date.fromisoformat(semester_start)
    target_weekdays = {DAY_TO_WEEKDAY[d] for d in days}
    d = start
    for _ in range(7):
        if d.weekday() in target_weekdays:
            return d
        d += dt.timedelta(days=1)
    raise ValueError(f"Couldn't find a matching weekday near {semester_start}")


def build_event_body(cls: dict) -> dict:
    first_day = first_occurrence(cls["semester_start"], cls["days"])
    start_h, start_m = map(int, cls["start_time"].split(":"))
    end_h, end_m = map(int, cls["end_time"].split(":"))

    start_dt = dt.datetime.combine(first_day, dt.time(start_h, start_m))
    end_dt = dt.datetime.combine(first_day, dt.time(end_h, end_m))
    until = dt.date.fromisoformat(cls["semester_end"]).strftime("%Y%m%dT235959Z")
    byday = ",".join(cls["days"])

    return {
        "summary": cls["name"],
        "location": cls.get("location", ""),
        "start": {"dateTime": start_dt.isoformat(), "timeZone": "America/Chicago"},
        "end": {"dateTime": end_dt.isoformat(), "timeZone": "America/Chicago"},
        "recurrence": [f"RRULE:FREQ=WEEKLY;BYDAY={byday};UNTIL={until}"],
        "extendedProperties": {
            "private": {"class_schedule_id": slugify(cls["name"])}
        },
    }


def upsert_recurring_event(service, calendar_id: str, event_body: dict):
    slug = event_body["extendedProperties"]["private"]["class_schedule_id"]
    existing = service.events().list(
        calendarId=calendar_id,
        privateExtendedProperty=f"class_schedule_id={slug}",
        singleEvents=False,  # match the recurring master event, not instances
    ).execute().get("items", [])

    if existing:
        event_id = existing[0]["id"]
        service.events().update(
            calendarId=calendar_id, eventId=event_id, body=event_body
        ).execute()
        return "updated"
    else:
        service.events().insert(calendarId=calendar_id, body=event_body).execute()
        return "created"


def main():
    cfg = load_yaml(CONFIG_FILE, "Copy config.example.yaml to config.yaml and fill it in.")
    schedule = load_yaml(SCHEDULE_FILE, "Copy schedule.example.yaml to schedule.yaml and fill in your classes.")
    google_cfg = cfg["google"]

    service = get_calendar_service(google_cfg["credentials_file"], google_cfg["token_file"])

    counts = {"created": 0, "updated": 0}
    for cls in schedule["classes"]:
        body = build_event_body(cls)
        result = upsert_recurring_event(service, google_cfg["calendar_id"], body)
        counts[result] += 1
        print(f"  {result}: {cls['name']}")

    print(f"Done. Created: {counts['created']}, Updated: {counts['updated']}")


if __name__ == "__main__":
    main()
