"""LMS (Moodle, lms.upes.ac.in) deadlines from your personal calendar export link.

In the LMS: Calendar -> Export calendar -> "All events" + "Recent and next 60 days"
-> "Get calendar URL". That URL (it contains a private token) goes in the
LMS_ICAL_URL secret. It is Moodle's built-in feature, so no password is needed.
"""
from __future__ import annotations

import datetime as dt
import re
from zoneinfo import ZoneInfo

import requests
from icalendar import Calendar

IST = ZoneInfo("Asia/Kolkata")


def kind_of(summary: str) -> str:
    s = summary.lower()
    if "quiz" in s or "test" in s:
        return "quiz"
    if "project" in s:
        return "project"
    if "assign" in s or "submission" in s or "due" in s or "lab" in s:
        return "assign"
    return "event"


def deadlines(url: str, days_ahead: int = 60) -> list[dict]:
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    cal = Calendar.from_ical(r.content)
    now = dt.datetime.now(IST)
    out = []
    for ev in cal.walk("VEVENT"):
        start = ev.decoded("DTSTART", None)
        if start is None:
            continue
        if isinstance(start, dt.date) and not isinstance(start, dt.datetime):
            start = dt.datetime.combine(start, dt.time(23, 59), IST)
        elif start.tzinfo is None:
            start = start.replace(tzinfo=IST)
        start = start.astimezone(IST)
        if start < now - dt.timedelta(days=1) or start > now + dt.timedelta(days=days_ahead):
            continue
        summary = str(ev.get("SUMMARY", "")).strip()
        # Moodle names events like "Assignment 3 is due" / "Quiz 2 closes"
        title = re.sub(r"\s+(is due|closes|opens|due)$", "", summary, flags=re.I) or summary
        cats = ev.get("CATEGORIES")
        course = ""
        if cats is not None:
            vals = cats.cats if hasattr(cats, "cats") else (cats[0].cats if isinstance(cats, list) else [])
            course = str(vals[0]) if vals else ""
        if summary.lower().endswith("opens"):
            continue  # only care about deadlines
        out.append({
            "uid": str(ev.get("UID", summary + start.isoformat())),
            "title": title,
            "course": course,
            "due": start.isoformat(),
            "kind": kind_of(summary),
            "url": str(ev.get("URL", "")) or None,
        })
    return sorted(out, key=lambda x: x["due"])


SITE = "https://lms.upes.ac.in"


def deadlines_with_login(username: str, password: str, limit: int = 50) -> list[dict]:
    """Same deadlines, using your own LMS username and password (Moodle mobile web service).

    Only works if the LMS accepts a normal password login (not a Microsoft-only sign-in).
    """
    s = requests.Session()
    r = s.post(f"{SITE}/login/token.php",
               data={"username": username.strip(), "password": password, "service": "moodle_mobile_app"}, timeout=30)
    j = r.json() if r.content else {}
    tok = j.get("token")
    if not tok:
        raise RuntimeError(f"LMS login failed: {j.get('error') or r.status_code}")

    def call(fn, **params):
        data = {"wstoken": tok, "wsfunction": fn, "moodlewsrestformat": "json", **params}
        res = s.post(f"{SITE}/webservice/rest/server.php", data=data, timeout=30).json()
        if isinstance(res, dict) and res.get("exception"):
            raise RuntimeError(f"LMS {fn}: {res.get('message')}")
        return res

    now = int(dt.datetime.now(IST).timestamp())
    res = call("core_calendar_get_action_events_by_timesort",
               timesortfrom=now - 86400, limitnum=limit)
    out = []
    for e in res.get("events", []):
        when = dt.datetime.fromtimestamp(e.get("timesort") or e.get("timestart"), IST)
        name = re.sub(r"\s+(is due|closes|due)$", "", e.get("name", ""), flags=re.I)
        mod = (e.get("modulename") or "").lower()
        out.append({
            "uid": f"lms-{e.get('id')}",
            "title": name,
            "course": (e.get("course") or {}).get("fullname", ""),
            "due": when.isoformat(),
            "kind": "quiz" if mod == "quiz" else kind_of(name) if mod != "assign" else "assign",
            "url": e.get("url"),
        })
    return sorted(out, key=lambda x: x["due"])
