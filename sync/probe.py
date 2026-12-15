"""Print the SHAPE of a few myUPES endpoints (status, keys, counts) - never values.
The repo is public, so its Actions logs are too: nothing personal is printed here."""
import datetime as dt
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from myupes import MyUPES  # noqa: E402


def shape(v, depth=0):
    if isinstance(v, dict):
        return "{" + ", ".join(f"{k}: {shape(x, depth + 1) if depth < 2 else type(x).__name__}" for k, x in list(v.items())[:40]) + "}"
    if isinstance(v, list):
        return f"list[{len(v)}]" + (" of " + shape(v[0], depth + 1) if v and depth < 2 else "")
    return type(v).__name__


for uid, pw in [(os.environ.get("UPES_SAP_ID", ""), os.environ.get("UPES_PASSWORD", "")),
                (os.environ.get("LMS_USERNAME", ""), os.environ.get("LMS_PASSWORD", ""))]:
    try:
        p = MyUPES(uid, pw)
        break
    except Exception:
        p = None
if not p:
    sys.exit("login failed")
sid = p.student_id
today = dt.date.today()
calls = [
    ("GET", "integratons/api/data/exam-pro", None),
    ("POST", "integratons/api/data/exam-pro", {"StudentUniqueID": sid}),
    ("POST", "integratons/api/data/exam-pro", {"StudentId": sid, "ActivityCode": "examschedule"}),
    ("GET", "api/calendarofevents", None),
    ("POST", "api/calendarofevents", {"StudentUniqueID": sid}),
    ("GET", "api/consolidatedcalendar", None),
    ("POST", "api/consolidatedcalendar", {"StudentUniqueID": sid, "StartDate": today.isoformat(),
                                         "EndDate": (today + dt.timedelta(days=30)).isoformat()}),
    ("GET", "api/calendareventlist", None),
    ("GET", "api/featureaccess/0", None),
]
for m, path, body in calls:
    try:
        r = p.s.request(m, "https://myupes-beta.upes.ac.in/apigateway/" + path, json=body, timeout=30)
        try:
            j = r.json()
        except Exception:
            j = None
        print(f"{m} {path} -> {r.status_code} {shape(j) if j is not None else len(r.content)}")
    except Exception as e:
        print(f"{m} {path} -> error {type(e).__name__}")

# Academic-calendar entries are university-wide (not personal): print type, date, name.
r = p.s.post("https://myupes-beta.upes.ac.in/apigateway/api/consolidatedcalendar",
             json={"StudentUniqueID": sid, "StartDate": (today - dt.timedelta(days=3)).isoformat(),
                   "EndDate": (today + dt.timedelta(days=45)).isoformat()}, timeout=30).json()
for e in r if isinstance(r, list) else []:
    print("CAL", str(e.get("EventDate"))[:10], "|", e.get("EventType"), "|", e.get("SubType"), "|", e.get("EventName"))
# Timetable variants for this week: count only
mon = today - dt.timedelta(days=today.weekday())
f = lambda d: f"{d.day:02d}-{['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][d.month-1]}-{d.year}"
for code in ["studentdashboard", "studenttimetable", "examtimetable", "exam"]:
    try:
        t = p.post("api/timetable", {"ActivityCode": code, "TimeTableContextDetails": {"SlotStartDate": f(mon), "SlotEndDate": f(mon + dt.timedelta(days=13)), "StudentCode": sid}})
        arr = t if isinstance(t, list) else (t or {}).get("Items") or []
        print("TT", code, len(arr), shape(arr[0]) if arr else "")
    except Exception as e:
        print("TT", code, "error", e)
