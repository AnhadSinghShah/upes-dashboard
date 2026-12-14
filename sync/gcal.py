"""Put classes and deadlines into Google Calendar with a service account.

Setup (once): create a service account in Google Cloud, enable the Calendar API,
then in Google Calendar share your calendar with the service account's email
("Make changes to events"). Secrets: GCAL_SERVICE_ACCOUNT (the JSON key) and
GCAL_CALENDAR_ID (usually your Gmail address, or a dedicated calendar's ID).
Events are keyed by a stable ID, so re-running updates instead of duplicating.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

TZ = "Asia/Kolkata"
TAG = "upesjarvis"


def _id(key: str) -> str:
    return "uj" + hashlib.sha1(key.encode()).hexdigest()  # base32hex-safe


class GCal:
    def __init__(self, sa_json: str, calendar_id: str):
        creds = service_account.Credentials.from_service_account_info(
            json.loads(sa_json), scopes=["https://www.googleapis.com/auth/calendar.events"])
        self.api = build("calendar", "v3", credentials=creds, cache_discovery=False)
        self.cal = calendar_id
        self.seen: set[str] = set()

    def upsert(self, key: str, body: dict) -> None:
        eid = _id(key)
        self.seen.add(eid)
        body = {**body, "id": eid, "status": "confirmed",
                "extendedProperties": {"private": {TAG: "1"}}}
        ev = self.api.events()
        try:
            ev.insert(calendarId=self.cal, body=body).execute()
        except HttpError as e:
            if e.resp.status != 409:
                raise
            ev.update(calendarId=self.cal, eventId=eid, body=body).execute()

    def add_class(self, c: dict) -> None:
        self.upsert(f"class|{c['date']}|{c['start']}|{c['name']}", {
            "summary": c["name"],
            "location": c.get("room") or None,
            "description": f"Faculty: {c['faculty']}" if c.get("faculty") else None,
            "start": {"dateTime": f"{c['date']}T{c['start']}:00", "timeZone": TZ},
            "end": {"dateTime": f"{c['date']}T{c['end']}:00", "timeZone": TZ},
            "colorId": "7",
            "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": 10}]},
        })

    def add_deadline(self, d: dict) -> None:
        due = dt.datetime.fromisoformat(d["due"])
        start = due - dt.timedelta(minutes=30)
        self.upsert(f"deadline|{d['uid']}", {
            "summary": f"⚑ {d['title']}",
            "description": "\n".join(x for x in [d.get("course"), d.get("url")] if x) or None,
            "start": {"dateTime": start.isoformat(), "timeZone": TZ},
            "end": {"dateTime": due.isoformat(), "timeZone": TZ},
            "colorId": "11",
            "reminders": {"useDefault": False, "overrides": [
                {"method": "popup", "minutes": 24 * 60},
                {"method": "popup", "minutes": 3 * 60},
            ]},
        })

    def prune(self, time_min: dt.datetime, time_max: dt.datetime) -> int:
        """Delete our own future events that no longer exist on the portal/LMS."""
        removed, token = 0, None
        while True:
            res = self.api.events().list(
                calendarId=self.cal, privateExtendedProperty=f"{TAG}=1",
                timeMin=time_min.isoformat(), timeMax=time_max.isoformat(),
                singleEvents=True, pageToken=token, maxResults=250).execute()
            for e in res.get("items", []):
                if e["id"] not in self.seen:
                    self.api.events().delete(calendarId=self.cal, eventId=e["id"]).execute()
                    removed += 1
            token = res.get("nextPageToken")
            if not token:
                return removed
